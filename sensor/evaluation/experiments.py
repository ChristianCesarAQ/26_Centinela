"""Experimentos con los que se eligieron el modelo y sus atributos.

Uso: scripts/evaluate-detector.sh --experiments

Todos aprenden de ``train`` y se miden en ``validation``. Cada configuración se repite para
distinguir una mejora de la variación propia del azar.
"""

import random
from collections import defaultdict
from statistics import mean, pstdev

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.mixture import GaussianMixture
from sklearn.neighbors import LocalOutlierFactor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.svm import OneClassSVM

from evaluation import replay
from evaluation.metrics import evaluate
from train_model import ATTRIBUTES

SEEDS = range(5)
RESAMPLES = 20
RESAMPLED_FRACTION = 0.7
ORIGINAL = (
    "dst_ports_distinct",
    "dst_ips_distinct",
    "syn_count",
    "syn_ack_ratio",
    "pkt_count",
    "mean_pkt_size",
)


class Experiments:
    def __init__(self):
        self.training = replay.load("train")
        self.validation = replay.load("validation")

    @staticmethod
    def _matrix(windows, attributes):
        return np.array([[w.vector[name] for name in attributes] for w in windows], dtype=float)

    def _evaluate(self, anomalous):
        results = [
            {"prediction": -1 if flag else 1, "score": float(flag)} for flag in anomalous.tolist()
        ]
        return evaluate(self.validation, results)

    def _resampled_hosts(self):
        """Subconjuntos de equipos que conservan la proporción de perfiles."""
        profiles = defaultdict(list)
        for ip, host in self.training.hosts.items():
            profiles[host.profile].append(ip)
        for seed in range(RESAMPLES):
            rng = random.Random(seed)
            yield {
                ip
                for ips in profiles.values()
                for ip in rng.sample(ips, max(1, round(len(ips) * RESAMPLED_FRACTION)))
            }

    def model(self, name, build, attributes, atypical, log=True, resample=False):
        def run(seed, hosts):
            windows = [w for w in self.training.windows if hosts is None or w.src_ip in hosts]
            steps = [FunctionTransformer(np.log1p)] if log else []
            model = make_pipeline(*steps, StandardScaler(), build(seed))
            samples = self._matrix(windows, attributes)
            limit = np.quantile(model.fit(samples).score_samples(samples), atypical)
            scores = model.score_samples(self._matrix(self.validation.windows, attributes))
            return self._evaluate(scores < limit)

        runs = [(0, h) for h in self._resampled_hosts()] if resample else [(s, None) for s in SEEDS]
        self.report(name, [run(*arguments) for arguments in runs])

    def rule(self, name, attributes, quantile):
        limits = np.quantile(self._matrix(self.training.windows, attributes), quantile, axis=0)
        values = self._matrix(self.validation.windows, attributes)
        self.report(name, [self._evaluate((values > limits).any(axis=1))])

    @staticmethod
    def report(name, runs):
        f1 = [run["windows"]["f1"] or 0 for run in runs]
        detected = [
            f"{mean(run['attacks'][kind]['detected'] for run in runs):.1f}"
            for kind in ("fast_scan", "slow_scan", "sweep")
        ]
        false_alerts = mean(run["false_alerts"]["per_host_hour"] for run in runs)
        cells = [name, f"{mean(f1):.2f} ± {pstdev(f1):.2f}", *detected, f"{false_alerts:.1f}"]
        print("| " + " | ".join(cells) + " |", flush=True)


def forest(seed):
    return IsolationForest(random_state=seed)


def mixture(components):
    return lambda seed: GaussianMixture(components, reg_covar=1e-2, random_state=seed)


def main():
    experiments = Experiments()
    print("| Experimento | F1 | Rápidos | Lentos | Barridos | Falsas alarmas |")
    print("|---|---|---|---|---|---|")

    reach = ATTRIBUTES[:2]
    experiments.rule("Regla: puertos y destinos, máximo", reach, 1)
    experiments.rule("Regla: con conexiones fallidas, máximo", ATTRIBUTES, 1)
    experiments.rule("Regla: con conexiones fallidas, percentil 99", ATTRIBUTES, 0.99)

    experiments.model("Isolation Forest", forest, ORIGINAL, 0.01, log=False)
    experiments.model("Isolation Forest, logaritmo", forest, ORIGINAL, 0.01)
    experiments.model("Isolation Forest, atributos elegidos", forest, ATTRIBUTES, 0.01)

    experiments.model("LOF", lambda _: LocalOutlierFactor(50, novelty=True), ATTRIBUTES, 0.01)
    experiments.model("One-Class SVM", lambda _: OneClassSVM(nu=0.001), ATTRIBUTES, 0.001)
    experiments.model("**Mezcla gaussiana, 3 componentes**", mixture(3), ATTRIBUTES, 0.001)

    for components in (1, 2, 4, 6):
        name = f"Mezcla, componentes: {components}"
        experiments.model(name, mixture(components), ATTRIBUTES, 0.001)
    experiments.model("Mezcla, 0,5 % atípico", mixture(3), ATTRIBUTES, 0.005)
    for removed in ATTRIBUTES:
        kept = [name for name in ATTRIBUTES if name != removed]
        experiments.model(f"Mezcla, sin `{removed}`", mixture(3), kept, 0.001)
    for added in ("syn_count", "syn_ack_ratio", "pkt_count", "mean_pkt_size"):
        experiments.model(f"Mezcla, con `{added}`", mixture(3), [*ATTRIBUTES, added], 0.001)
    experiments.model("Mezcla, 70 % de los equipos", mixture(3), ATTRIBUTES, 0.001, resample=True)


if __name__ == "__main__":
    main()
