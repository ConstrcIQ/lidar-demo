"""Spot checks of what counts as footsteps. The statistics are in evaluate.py."""
import pytest

from scenarios import play


@pytest.mark.parametrize("name", ["walk_up", "slow_walk_up", "run_up", "child_walks_up",
                                  "long_skirt_walks_up", "waits_then_comes", "one_of_a_crowd_comes"])
def test_locks_before_they_arrive(name):
    r = [play(name, s) for s in range(500, 508)]
    assert all(x["in_time"] for x in r), [x for x in r if not x["in_time"]]


@pytest.mark.parametrize("name", ["walks_past", "runs_past", "crowd_walks_past",
                                  "parent_steps_away", "nobody_there"])
def test_stays_free(name):
    r = [play(name, s) for s in range(500, 508)]
    assert not any(x["locked"] for x in r), [x for x in r if x["locked"]]


def test_a_ball_is_never_mistaken_for_footsteps():
    assert all(play("ball_rolls_up", s)["reason"] != "footsteps" for s in range(500, 520))


@pytest.mark.parametrize("name", ["walk_up", "run_up", "child_walks_up"])
def test_locks_through_falling_snow(name):
    r = [play(name, s, winter=True) for s in range(500, 516)]
    assert sum(x["in_time"] for x in r) >= 15, [x for x in r if not x["in_time"]]


@pytest.mark.parametrize("name", ["walks_past", "crowd_walks_past", "nobody_there"])
def test_snowflakes_are_nobody(name):
    r = [play(name, s, winter=True) for s in range(500, 516)]
    assert sum(not x["locked"] for x in r) >= 15, [x for x in r if x["locked"]]
