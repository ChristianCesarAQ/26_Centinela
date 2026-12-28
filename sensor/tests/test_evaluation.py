import unittest

from scapy.all import IP, TCP

from evaluation.detectors import threshold_rule
from evaluation.metrics import evaluate
from evaluation.replay import Attack, Host, replay

ATTACKER, CLIENT, SERVER = "10.0.0.66", "10.0.0.5", "10.0.0.10"
START = 1000.0


def syn(src, dst, port):
    return IP(src=src, dst=dst) / TCP(dport=port, flags="S")


def traffic():
    """Un minuto de uso normal y un escaneo de 50 puertos en el segundo 30."""
    packets = [(START + second, syn(CLIENT, SERVER, 80)) for second in range(60)]
    packets += [(START + 30 + port / 100, syn(ATTACKER, CLIENT, port)) for port in range(50)]
    return sorted(packets, key=lambda item: item[0])


HOSTS = {
    CLIENT: Host("office"),
    ATTACKER: Host("fast_scan", (Attack("fast_scan", START + 30, START + 30.5),)),
}


def results(windows, anomalous, score=0.9):
    return [
        {"prediction": -1 if anomalous(window) else 1, "score": score if anomalous(window) else 0.1}
        for window in windows
    ]


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.recording = replay(traffic(), HOSTS)

    def test_attack_labels_only_the_windows_that_contain_it(self):
        labelled = [window for window in self.recording.windows if window.attack]
        self.assertEqual({window.src_ip for window in labelled}, {ATTACKER})
        self.assertEqual({window.vector["dst_ports_distinct"] for window in labelled}, {50})

    def test_untracked_addresses_are_ignored(self):
        recording = replay(traffic(), {CLIENT: Host("office")})
        self.assertEqual({window.src_ip for window in recording.windows}, {CLIENT})

    def test_truncated_packets_keep_their_original_size(self):
        packet = syn(CLIENT, SERVER, 80)
        packet.wirelen = 1500
        window = replay([(START, packet)], HOSTS).windows[0]
        self.assertEqual(window.vector["mean_pkt_size"], 1500)


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.recording = replay(traffic(), HOSTS)

    def _evaluate(self, anomalous, score=0.9):
        return evaluate(self.recording, results(self.recording.windows, anomalous, score))

    def test_perfect_detector(self):
        metrics = self._evaluate(lambda window: window.attack is not None)
        self.assertEqual(metrics["windows"]["f1"], 1)
        self.assertEqual(metrics["false_alerts"]["total"], 0)
        attack = metrics["attacks"]["fast_scan"]
        self.assertEqual((attack["detected"], attack["total"]), (1, 1))
        # La alerta espera a reunir evidencia; véase SETTLE_SECONDS.
        self.assertEqual(attack["median_delay_s"], 4)

    def test_silent_detector(self):
        metrics = self._evaluate(lambda window: False)
        self.assertEqual(metrics["windows"]["recall"], 0)
        self.assertIsNone(metrics["windows"]["precision"])
        self.assertEqual(metrics["attacks"]["fast_scan"]["detected"], 0)

    def test_false_alerts_are_attributed_to_the_affected_profile(self):
        metrics = self._evaluate(lambda window: window.src_ip == CLIENT)
        false_alerts = metrics["false_alerts"]
        self.assertEqual((false_alerts["total"], false_alerts["autonomous"]), (1, 1))
        self.assertEqual(false_alerts["by_profile"]["office"], {"hosts": 1, "affected": 1})
        self.assertEqual(metrics["attacks"]["fast_scan"]["detected"], 0)

    def test_low_scores_do_not_count_as_autonomous(self):
        metrics = self._evaluate(lambda window: window.src_ip == CLIENT, score=0.69)
        self.assertEqual(metrics["false_alerts"]["autonomous"], 0)


class ThresholdRuleTests(unittest.TestCase):
    def test_limits_are_the_maximum_of_the_normal_traffic(self):
        def window(ports, targets):
            return {
                "dst_ports_distinct": ports,
                "dst_ips_distinct": targets,
                "failed_connections": 0,
            }

        detect = threshold_rule([window(3, 1), window(1, 8)])
        vectors = [window(3, 8), window(4, 1), window(1, 9)]
        self.assertEqual([r["prediction"] for r in detect(vectors)], [1, -1, -1])


if __name__ == "__main__":
    unittest.main()
