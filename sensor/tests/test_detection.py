"""Pruebas de la extracción de atributos y de la emisión de alertas."""

import unittest
from unittest import mock

from scapy.all import ICMP, IP, TCP

from episodes import EpisodeTracker
from features import FlowWindow
from sensor import SETTLE_SECONDS, Detector

ATTACKER = "172.30.0.66"
VICTIM = "172.30.0.12"
BYSTANDER = "172.30.0.13"
ANOMALY = {"prediction": -1, "score": 0.7}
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
        other = [packet(ATTACKER, BYSTANDER, "A", 443) for _ in range(50)]
        activity = window(*other, *scan)
        self.assertEqual(activity.main_target(), VICTIM)
        self.assertEqual(activity.to_vector()["dst_ips_distinct"], 2)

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
        self.detector = Detector(self, score=lambda vector: self.result, clock=lambda: self.now)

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
        self.assertEqual(self.sent, [(ATTACKER, VICTIM, complete, 0.7)])

    def test_normal_traffic_generates_no_alert(self):
        self.result = NORMAL
        for self.now in (0, SETTLE_SECONDS):
            self._observe(1, VICTIM)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
