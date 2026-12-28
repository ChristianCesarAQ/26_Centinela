"""Pruebas de la extracción de atributos y de la emisión de alertas."""

import unittest
from unittest import mock

from scapy.all import ICMP, IP, TCP, UDP

from episodes import EpisodeTracker
from features import FlowAggregator, FlowWindow
from sensor import SETTLE_SECONDS, Detector

ATTACKER = "172.30.0.66"
VICTIM = "172.30.0.12"
BYSTANDER = "172.30.0.13"
ANOMALY = {"prediction": -1, "score": 0.7}
USUAL = {"dst_ports_distinct": 4}
NORMAL = {"prediction": 1, "score": 0.4}


def packet(src, dst, flags, port=80):
    return IP(src=src, dst=dst) / TCP(sport=40000, dport=port, flags=flags)


def window(*packets):
    result = FlowWindow()
    for index, item in enumerate(packets):
        result.add_packet(item, timestamp=index)
    return result


class FlowWindowTests(unittest.TestCase):
    def test_scan_counts_every_probed_port(self):
        for flags in ("S", "F", "", "FPU"):
            with self.subTest(flags=flags):
                scan = window(*(packet(ATTACKER, VICTIM, flags, port) for port in range(1, 101)))
                self.assertEqual(scan.to_vector()["dst_ports_distinct"], 100)

    def test_replies_to_a_scan_are_not_activity_of_the_victim(self):
        rejected = [packet(VICTIM, ATTACKER, "RA", port) for port in range(40000, 40100)]
        self.assertEqual(window(*rejected).pkt_count, 0)
        unreachable = [IP(src=VICTIM, dst=ATTACKER) / ICMP(type=3, code=3) for _ in range(100)]
        self.assertEqual(window(*unreachable).pkt_count, 0)
        accepted = [packet(VICTIM, ATTACKER, "SA", port) for port in range(40000, 40100)]
        self.assertEqual(window(*accepted).to_vector()["dst_ports_distinct"], 0)

    def test_ping_is_activity_of_the_sender_only(self):
        request = IP(src=ATTACKER, dst=VICTIM) / ICMP(type=8)
        reply = IP(src=VICTIM, dst=ATTACKER) / ICMP(type=0)
        self.assertEqual(window(request).pkt_count, 1)
        self.assertEqual(window(reply).pkt_count, 0)

    def test_main_target_is_the_scanned_host_and_not_the_busiest(self):
        scan = [packet(ATTACKER, VICTIM, "S", port) for port in range(1, 11)]
        other = [packet(ATTACKER, BYSTANDER, flags, 443) for flags in ["S"] + ["A"] * 50]
        activity = window(*other, *scan)
        self.assertEqual(activity.main_target(), VICTIM)
        self.assertEqual(activity.to_vector()["dst_ips_distinct"], 2)

    def test_replies_of_a_server_are_not_destinations(self):
        clients = [f"172.30.0.{number}" for number in range(100, 130)]
        http = [IP(src=VICTIM, dst=ip) / TCP(sport=80, dport=40000, flags="A") for ip in clients]
        dns = [IP(src=VICTIM, dst=ip) / UDP(sport=53, dport=40000) for ip in clients]
        self.assertEqual(window(*http, *dns).to_vector()["dst_ips_distinct"], 0)
        query = IP(src=ATTACKER, dst=VICTIM) / UDP(sport=40000, dport=53)
        self.assertEqual(window(query).to_vector()["dst_ips_distinct"], 1)

    def test_expired_packets_leave_no_trace(self):
        activity = window(
            packet(ATTACKER, VICTIM, "S", 22),
            packet(ATTACKER, VICTIM, "S", 22),
            packet(ATTACKER, BYSTANDER, "S", 80),
        )
        activity.expire_before(1)
        self.assertEqual(activity.to_vector()["dst_ports_distinct"], 2)
        activity.expire_before(2)
        self.assertEqual(activity.main_target(), BYSTANDER)
        self.assertEqual(activity.to_vector()["dst_ports_distinct"], 1)
        activity.expire_before(3)
        self.assertEqual(set(activity.to_vector().values()), {0})


class ConnectionOutcomeTests(unittest.TestCase):
    """Relaciona cada intento de conexión con la respuesta del destino."""

    def setUp(self):
        self.aggregator = FlowAggregator(on_window_update=None)

    def _exchange(self, port, reply, now=0):
        self.aggregator.handle_packet(packet(ATTACKER, VICTIM, "S", port), now)
        if reply:
            answer = IP(src=VICTIM, dst=ATTACKER) / TCP(sport=port, dport=40000, flags=reply)
            self.aggregator.handle_packet(answer, now)

    def _vector(self, now):
        return {ip: vector for ip, vector, _ in self.aggregator.snapshot(now)}[ATTACKER]

    def test_refused_and_unanswered_connections_have_failed(self):
        for port, reply in ((80, "SA"), (443, "SA"), (22, "RA"), (23, None)):
            self._exchange(port, reply)
        vector = self._vector(1)
        self.assertEqual(vector["failed_connections"], 2)
        self.assertEqual(vector["syn_ack_ratio"], 2)

    def test_replies_expire_with_their_window(self):
        self._exchange(80, "SA", now=0)
        self._exchange(80, None, now=5)
        self.assertEqual(self._vector(10)["failed_connections"], 0)
        self.assertEqual(self._vector(11)["failed_connections"], 1)

    def test_accepting_connections_does_not_create_activity(self):
        answer = IP(src=VICTIM, dst=BYSTANDER) / TCP(sport=80, dport=40000, flags="SA")
        self.aggregator.handle_packet(answer, 0)
        self.assertEqual([ip for ip, *_ in self.aggregator.snapshot(1)], [VICTIM])


class EpisodeTests(unittest.TestCase):
    def _alerts(self, observations):
        """Instantes en los que se alerta, dadas parejas ``(instante, alcance)``."""
        episodes = EpisodeTracker(inactivity_s=10, settle_s=3, reminder_s=100, growth=3)
        return [now for now, reach in observations if episodes.should_alert(ATTACKER, reach, now)]

    def test_first_alert_waits_for_the_evidence(self):
        self.assertEqual(self._alerts([(0, 10), (1, 90), (3, 900), (4, 1000)]), [3])

    def test_new_episode_starts_after_a_period_without_anomalies(self):
        self.assertEqual(self._alerts([(0, 5), (3, 5), (12, 5), (22, 5), (25, 5)]), [3, 25])

    def test_growing_attack_is_notified_again(self):
        self.assertEqual(self._alerts([(0, 5), (3, 10), (5, 29), (7, 30), (9, 80)]), [3, 7])

    def test_activity_without_reach_is_not_a_growing_attack(self):
        self.assertEqual(self._alerts([(now, 0) for now in range(10)]), [3])

    def test_long_episode_is_reminded(self):
        self.assertEqual(self._alerts([(now, 5) for now in range(0, 250, 5)]), [5, 105, 205])

    def test_each_origin_has_its_own_episode(self):
        episodes = EpisodeTracker(inactivity_s=10, settle_s=3, reminder_s=100, growth=3)
        for origin in (ATTACKER, BYSTANDER):
            self.assertFalse(episodes.should_alert(origin, 5, 0))
        for origin in (ATTACKER, BYSTANDER):
            self.assertTrue(episodes.should_alert(origin, 5, 3))


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.now = 0
        self.result = ANOMALY
        patcher = mock.patch("sensor.print", create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.detector = Detector(
            self,
            score=lambda vector: self.result,
            clock=lambda: self.now,
            usual=lambda vector: USUAL,
        )

    def send(self, *alert):
        self.sent.append(alert)

    def _observe(self, ports, target):
        vector = {"dst_ports_distinct": ports, "dst_ips_distinct": 2}
        self.detector.on_window_update(ATTACKER, vector, target)
        return vector

    def test_origin_with_several_targets_generates_one_complete_alert(self):
        self._observe(10, BYSTANDER)
        self.now = SETTLE_SECONDS
        complete = self._observe(1000, VICTIM)
        self.now += 1
        self._observe(1000, BYSTANDER)
        self.assertEqual(self.sent, [(ATTACKER, VICTIM, complete, 0.7, USUAL)])

    def test_slow_scan_is_notified_again_with_more_evidence(self):
        for self.now in range(10):  # un puerto nuevo por segundo
            self._observe(self.now + 1, VICTIM)
        self.assertEqual([alert[2]["dst_ports_distinct"] for alert in self.sent], [4, 7])

    def test_normal_traffic_generates_no_alert(self):
        self.result = NORMAL
        for self.now in (0, SETTLE_SECONDS):
            self._observe(1, VICTIM)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
