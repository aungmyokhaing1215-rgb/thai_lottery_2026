"""Genetic algorithm for combining four experts' log-probability forecasts."""

import math
import random

_NUM_EXPERTS = 4
_UNIFORM = (0.25, 0.25, 0.25, 0.25)
_POP_SIZE = 16
_GENERATIONS = 12
_ELITES = 2
_TOURNAMENT = 3
_L2_STRENGTH = 5.0


def _normalize(weights):
    """Clamp negatives to zero and rescale weights to sum to one."""
    clipped = [w if w > 0.0 else 0.0 for w in weights]
    total = math.fsum(clipped)
    if total <= 0.0 or not math.isfinite(total):
        return list(_UNIFORM)
    return [w / total for w in clipped]


def _logsumexp(values):
    """Numerically stable log(sum(exp(v))) that tolerates -inf terms."""
    maximum = max(values)
    if maximum == -math.inf:
        return -math.inf
    summed = math.fsum(math.exp(v - maximum) for v in values if v != -math.inf)
    return maximum + math.log(summed)


def _fitness(weights, log_rows):
    """Summed log mixture likelihood minus the L2 penalty toward uniform."""
    log_weights = [math.log(w) if w > 0.0 else -math.inf for w in weights]
    score = 0.0
    for row in log_rows:
        score += _logsumexp(
            [row[i] + log_weights[i] for i in range(_NUM_EXPERTS)]
        )
    penalty = _L2_STRENGTH * math.fsum((w - 0.25) ** 2 for w in weights)
    return score - penalty


def _random_weights(rng):
    """Draw a random normalized weight vector."""
    return _normalize([rng.random() for _ in range(_NUM_EXPERTS)])


def _tournament(scored, rng):
    """Pick the fittest of a few random candidates."""
    best = scored[rng.randrange(len(scored))]
    for _ in range(_TOURNAMENT - 1):
        candidate = scored[rng.randrange(len(scored))]
        if candidate[0] > best[0]:
            best = candidate
    return best[1]


def _crossover(parent_a, parent_b, rng):
    """Blend two weight vectors with a random mixing fraction."""
    alpha = rng.random()
    return [
        alpha * parent_a[i] + (1.0 - alpha) * parent_b[i]
        for i in range(_NUM_EXPERTS)
    ]


def _mutate(weights, rng, scale):
    """Add Gaussian noise, clamp to nonnegative, and normalise."""
    mutated = [max(0.0, w + rng.gauss(0.0, scale)) for w in weights]
    return _normalize(mutated)


def evolve(log_rows, seed):
    """Fit four mixture weights to past expert forecasts with a genetic search.

    ``log_rows`` is a list of rows, each containing four finite natural-log
    probabilities of the realised outcome under the four experts.  The
    objective is the sum of log mixture likelihoods over the rows minus
    ``5 * sum((w_i - 0.25) ** 2)``.  A local ``random.Random(seed)`` drives a
    population of 16 (including the uniform weights) for 12 generations of
    elitist tournament selection, blended crossover, and Gaussian mutation.
    Returns four nonnegative weights summing to one, or the uniform weights
    when ``log_rows`` is empty.  The module has no side effects.
    """
    if not log_rows:
        return list(_UNIFORM)

    rng = random.Random(seed)
    population = [list(_UNIFORM)]
    population.extend(_random_weights(rng) for _ in range(_POP_SIZE - 1))

    for generation in range(_GENERATIONS):
        scored = sorted(
            ((_fitness(w, log_rows), w) for w in population),
            key=lambda item: item[0],
            reverse=True,
        )
        next_population = [list(w) for _, w in scored[:_ELITES]]
        scale = 0.01 + 0.15 * (1.0 - generation / _GENERATIONS)
        while len(next_population) < _POP_SIZE:
            parent_a = _tournament(scored, rng)
            parent_b = _tournament(scored, rng)
            child = _crossover(parent_a, parent_b, rng)
            child = _mutate(child, rng, scale)
            next_population.append(child)
        population = next_population

    scored = sorted(
        ((_fitness(w, log_rows), w) for w in population),
        key=lambda item: item[0],
        reverse=True,
    )
    return _normalize(scored[0][1])
