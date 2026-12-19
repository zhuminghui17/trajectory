"""Agent decision logic without a browser or network."""

import pytest

from trajectory.agents.decision import RandomAgent, render_user_prompt
from trajectory.browsers.base import host_allowed
from trajectory.environments.base import Observation
from trajectory.models.jev import JEV_MAX_CHOICES, _chunks


def obs(cands, path=("Start",), target="Target"):
    return Observation(current_page=path[-1], target_page=target, path=list(path), candidates=list(cands))


async def test_random_agent_takes_target_when_visible():
    d = await RandomAgent("r", {"seed": 1}).decide(obs(["A", "Target", "B"]))
    assert d.title == "Target"


async def test_random_agent_is_seeded_and_avoids_visited():
    a = RandomAgent("r", {"seed": 42})
    b = RandomAgent("r", {"seed": 42})
    o = obs(["Start", "A", "B", "C"], path=("Start",))
    picks_a = [(await a.decide(o)).title for _ in range(10)]
    picks_b = [(await b.decide(o)).title for _ in range(10)]
    assert picks_a == picks_b
    assert "Start" not in picks_a


def test_prompt_lists_numbered_candidates():
    p = render_user_prompt(obs(["Alpha", "Beta"], path=("Start", "Mid")))
    assert "0. Alpha" in p and "1. Beta" in p and "Start → Mid" in p


def test_jev_chunking_respects_limit():
    items = [str(i) for i in range(600)]
    chunks = _chunks(items, JEV_MAX_CHOICES)
    assert [len(c) for c in chunks] == [255, 255, 90]


@pytest.mark.parametrize("url,ok", [
    ("https://arcade.weidnerluke.com/wiki-race", True),
    ("https://en.wikipedia.org/w/api.php?x", True),
    ("https://evil.example.com/", False),
    ("https://en.wikipedia.org.evil.com/", False),
    ("data:image/png;base64,xx", True),
])
def test_domain_guard(url, ok):
    assert host_allowed(url, ("arcade.weidnerluke.com", "en.wikipedia.org")) is ok
