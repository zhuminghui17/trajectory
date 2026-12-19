"""Deterministic example paths for every metric."""

import pytest

from trajectory.analytics import metrics as m

A = ["Start", "Animal", "Bee", "Target"]
B = ["Start", "Animal", "Plant", "Flower", "Bee", "Target"]
C = ["Start", "Rock", "Start", "Rock", "Mineral", "Target"]


def test_path_length():
    pl = m.path_length(C, action_count=7)
    assert pl.transitions == 5
    assert pl.unique_pages == 4
    assert pl.actions == 7


def test_observed_efficiency():
    assert m.observed_path_efficiency(3, 3) == 1.0
    assert m.observed_path_efficiency(5, 3) == pytest.approx(0.6)
    assert m.observed_path_efficiency(5, None) is None
    assert m.observed_path_efficiency(0, 3) is None


def test_revisits_and_cycles():
    r = m.revisit_metrics(C)
    assert r.revisit_count == 2
    assert r.revisit_rate == pytest.approx(2 / 6)
    assert r.cycles == [["Start", "Rock", "Start"], ["Rock", "Start", "Rock"]]
    assert r.repeated_edges == [("Start", "Rock", 2)]
    clean = m.revisit_metrics(A)
    assert clean.revisit_count == 0 and clean.cycles == []


def test_semantic_metrics():
    s = m.semantic_metrics([0.1, 0.3, 0.2, 0.9])
    assert s.deltas == pytest.approx([0.2, -0.1, 0.7])
    assert s.regressions == 1
    assert s.max_similarity == 0.9
    assert s.final_similarity == 0.9
    assert s.avg_progress_per_hop == pytest.approx(0.8 / 3)
    assert m.semantic_metrics([]).max_similarity is None
    assert m.semantic_metrics([0.5]).avg_progress_per_hop is None


def test_cosine():
    assert m.cosine([1, 0], [1, 0]) == pytest.approx(1)
    assert m.cosine([1, 0], [0, 1]) == pytest.approx(0)
    assert m.cosine([0, 0], [1, 0]) == 0


def test_lcs():
    assert m.lcs_length(A, B) == 4
    assert m.lcs_length([], B) == 0
    assert m.lcs_length(["x", "y", "z"], ["y", "x", "z"]) == 2


def test_path_similarity_full():
    s = m.path_similarity(A, B)
    assert s.jaccard == pytest.approx(4 / 6)
    assert s.lcs_normalized == pytest.approx(4 / 6)
    assert s.shared_nodes == ["Animal", "Bee", "Start", "Target"]
    assert s.shared_edges == [("Bee", "Target"), ("Start", "Animal")]
    assert s.divergence_page == "Animal"
    assert s.divergence_index == 1
    assert s.convergence_pages == ["Bee", "Target"]


def test_path_similarity_excluding_endpoints():
    s = m.path_similarity(A, B, exclude_endpoints=True, endpoints=("Start", "Target"))
    assert s.jaccard == pytest.approx(2 / 4)
    assert s.lcs_normalized == pytest.approx(2 / 4)
    assert s.shared_edges == []
    assert s.convergence_pages == ["Bee"]


def test_identical_paths():
    s = m.path_similarity(A, list(A))
    assert s.jaccard == 1 and s.lcs_normalized == 1
    assert s.divergence_page is None and s.convergence_pages == []


def test_temporal():
    actions = [
        {"inference_ms": 100, "browser_ms": 400, "result": "navigated"},
        {"inference_ms": 300, "browser_ms": 0, "result": "invalid_choice"},
        {"inference_ms": 200, "browser_ms": 600, "result": "navigated"},
    ]
    t = m.temporal_metrics(2000, actions, hops=2)
    assert t.inference_ms == 600
    assert t.browser_ms == 1000
    assert t.overhead_ms == 400
    assert t.avg_decision_latency_ms == 200
    assert t.avg_navigation_latency_ms == 500
    assert t.time_per_hop_ms == 1000
    assert m.temporal_metrics(None, [], 0).time_per_hop_ms is None
