"""Pure, deterministic trajectory metrics. No I/O, so every function is unit-testable."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from statistics import mean
from typing import Any, Iterable, Sequence


def _mean(values: Iterable[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return mean(vals) if vals else None


# ---------------------------------------------------------------- temporal
@dataclass
class Temporal:
    completion_ms: float | None
    inference_ms: float
    browser_ms: float
    overhead_ms: float | None
    avg_decision_latency_ms: float | None
    avg_navigation_latency_ms: float | None
    time_per_hop_ms: float | None


def temporal_metrics(wall_ms: float | None, actions: Sequence[dict[str, Any]], hops: int) -> Temporal:
    """`actions` are action events with inference_ms / browser_ms / result."""
    inference = sum(a.get("inference_ms") or 0 for a in actions)
    browser = sum(a.get("browser_ms") or 0 for a in actions)
    overhead = max(0.0, wall_ms - inference - browser) if wall_ms is not None else None
    decision_lat = _mean(a.get("inference_ms") for a in actions if a.get("inference_ms"))
    nav_lat = _mean(a.get("browser_ms") for a in actions if a.get("result") == "navigated")
    per_hop = wall_ms / hops if wall_ms is not None and hops > 0 else None
    return Temporal(wall_ms, inference, browser, overhead, decision_lat, nav_lat, per_hop)


# ---------------------------------------------------------------- path length / efficiency
@dataclass
class PathLength:
    transitions: int
    unique_pages: int
    actions: int


def path_length(path: Sequence[str], action_count: int) -> PathLength:
    return PathLength(max(0, len(path) - 1), len(set(path)), action_count)


def observed_path_efficiency(transitions: int, best_observed: int | None) -> float | None:
    """best observed successful path length / this path length. Only for successful runs.

    This is *observed* efficiency, relative to the best successful run recorded for the challenge.
    It is not the theoretical shortest path through Wikipedia.
    """
    if not best_observed or transitions <= 0:
        return None
    return best_observed / transitions


# ---------------------------------------------------------------- revisits and cycles
@dataclass
class RevisitStats:
    revisit_count: int
    revisit_rate: float
    cycles: list[list[str]] = field(default_factory=list)
    repeated_edges: list[tuple[str, str, int]] = field(default_factory=list)


def revisit_metrics(path: Sequence[str]) -> RevisitStats:
    revisits = len(path) - len(set(path))
    rate = revisits / len(path) if path else 0.0
    last_seen: dict[str, int] = {}
    cycles: list[list[str]] = []
    for i, page in enumerate(path):
        if page in last_seen:
            cycles.append(list(path[last_seen[page] : i + 1]))
        last_seen[page] = i
    edges = Counter(zip(path, path[1:]))
    repeated = [(a, b, n) for (a, b), n in edges.items() if n > 1]
    return RevisitStats(revisits, rate, cycles, repeated)


# ---------------------------------------------------------------- semantic progress
@dataclass
class SemanticStats:
    similarities: list[float]
    deltas: list[float]
    max_similarity: float | None
    final_similarity: float | None
    regressions: int
    avg_progress_per_hop: float | None


def semantic_metrics(similarities: Sequence[float]) -> SemanticStats:
    """`similarities[i]` = cosine(page_i, target). Proxy for topical relevance, not graph distance."""
    sims = list(similarities)
    deltas = [b - a for a, b in zip(sims, sims[1:])]
    return SemanticStats(
        similarities=sims,
        deltas=deltas,
        max_similarity=max(sims) if sims else None,
        final_similarity=sims[-1] if sims else None,
        regressions=sum(1 for d in deltas if d < 0),
        avg_progress_per_hop=(sims[-1] - sims[0]) / (len(sims) - 1) if len(sims) > 1 else None,
    )


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


# ---------------------------------------------------------------- path similarity
def _strip(path: Sequence[str], exclude: set[str]) -> list[str]:
    return [p for p in path if p not in exclude]


def lcs_length(a: Sequence[str], b: Sequence[str]) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1]


@dataclass
class PairSimilarity:
    jaccard: float | None
    lcs_normalized: float | None
    shared_nodes: list[str]
    shared_edges: list[tuple[str, str]]
    divergence_page: str | None  # last page of the common prefix (where paths split)
    divergence_index: int | None
    convergence_pages: list[str]  # pages both reach again after having diverged


def path_similarity(a: Sequence[str], b: Sequence[str], exclude_endpoints: bool = False,
                    endpoints: tuple[str, str] | None = None) -> PairSimilarity:
    exclude = set(endpoints) if exclude_endpoints and endpoints else set()
    pa, pb = _strip(a, exclude), _strip(b, exclude)
    sa, sb = set(pa), set(pb)
    union = sa | sb
    jaccard = len(sa & sb) / len(union) if union else None
    longest = max(len(pa), len(pb))
    lcs_n = lcs_length(pa, pb) / longest if longest else None
    ea, eb = set(zip(a, a[1:])), set(zip(b, b[1:]))
    shared_edges = sorted(e for e in ea & eb if not (exclude & set(e)))

    # Divergence and convergence are computed on the full paths.
    prefix = 0
    while prefix < min(len(a), len(b)) and a[prefix] == b[prefix]:
        prefix += 1
    diverged = prefix < max(len(a), len(b))
    div_page = a[prefix - 1] if diverged and prefix > 0 else None
    common_prefix = set(a[:prefix])
    convergence = [p for p in dict.fromkeys(a[prefix:]) if p in set(b[prefix:]) and p not in common_prefix and p not in exclude] if diverged else []
    return PairSimilarity(jaccard, lcs_n, sorted(sa & sb), shared_edges, div_page, prefix - 1 if diverged and prefix > 0 else None, convergence)


def to_dict(obj: Any) -> Any:
    return asdict(obj)
