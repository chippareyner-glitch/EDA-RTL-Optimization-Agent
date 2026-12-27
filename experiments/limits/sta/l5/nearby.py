"""Probe individual changes and a fixed sample of pairs around a measured leader."""

from itertools import combinations
from random import Random


def neighbors(center, options, limit, seed):
    changes = [(i, v) for i, values in enumerate(options) for v in values if center[i] != v]
    pairs = [(x, y) for x, y in combinations(changes, 2) if x[0] != y[0]]
    rng = Random(seed)
    rng.shuffle(pairs)
    for updates in [[v] for v in changes] + pairs[:limit]:
        args = list(center)
        for i, v in updates:
            args[i] = v
        yield tuple(args)
