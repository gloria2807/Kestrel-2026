"""Scenario pools for training.

The pool is built from the failures the search actually found, plus their
nearby variants and a few nominal cases. Training on a hand-written list would
make the improvement meaningless.
"""
from __future__ import annotations

import random
from typing import Iterable

from ..sim.scenario import Push, Scenario


def perturb(scenario: Scenario, rng: random.Random) -> Scenario:
    data = scenario.to_dict()
    data["seed"] = rng.randrange(1_000_000)
    data["label"] = f"{scenario.label}_v"
    if data["pushes"]:
        push = data["pushes"][0]
        push["magnitude_n"] = max(0.0, push["magnitude_n"] * rng.uniform(0.85, 1.15))
        push["direction_deg"] = (push["direction_deg"] + rng.uniform(-20, 20)) % 360
        push["start_s"] = min(6.5, max(0.6, push["start_s"] + rng.uniform(-0.4, 0.4)))
        data["pushes"] = [push]
    data["friction"] = max(0.05, min(2.0, data["friction"] * rng.uniform(0.9, 1.1)))
    data["terrain_roughness_m"] = max(0.0, min(0.08, data["terrain_roughness_m"] * rng.uniform(0.8, 1.2)))
    data["obstacle_height_m"] = max(0.0, min(0.15, data["obstacle_height_m"] * rng.uniform(0.85, 1.15)))
    data["payload_kg"] = max(0.0, min(10.0, data["payload_kg"] * rng.uniform(0.85, 1.15)))
    data["motor_strength"] = max(0.3, min(1.3, data["motor_strength"] * rng.uniform(0.95, 1.05)))
    return Scenario.from_dict(data)


def build_pool(failures: Iterable[Scenario], passes: Iterable[Scenario],
               size: int = 32, seed: int = 0) -> list[Scenario]:
    rng = random.Random(seed)
    failures = list(failures)
    passes = list(passes)
    pool: list[Scenario] = []
    if failures:
        pool.extend(failures)
        while len(pool) < size:
            pool.append(perturb(rng.choice(failures), rng))
    if passes:
        for i in range(max(1, size // 4)):
            base = passes[i % len(passes)]
            pool.append(perturb(base, rng) if rng.random() < 0.5 else base)
    if not pool:
        pool = [Scenario(seed=rng.randrange(1_000_000), label="nominal") for _ in range(size)]
    rng.shuffle(pool)
    return pool[:size]
