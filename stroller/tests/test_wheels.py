"""The brakes on a stroller that can really roll: a slope, the slot sensor's coarse
pulses, cams that take time, and tyres that only grip so well."""
import ctypes as C
import math

import numpy as np
import pytest

from guard import REASONS, STATES, Guard, Wheel, lib
from lidar import Lidar

FRAME = Lidar(np.random.default_rng(0)).scan(0, [], [])     # nothing in sight but its own legs
WHEEL, SLOTS, MASS = 0.312, 36, 42.0
PITCH = math.pi * WHEEL / SLOTS             # roll from one slot of the ring to the next
CAM_TIME = 0.15                             # from the command to the shoes pressing, assumed
TORQUE = 7.0                                # N m each, what the brake springs are set to
HOLD = 2 * TORQUE / (WHEEL / 2) / MASS / 9.81               # in g, both brakes: 0.22
WET, SNOW = 0.21, 0.12                      # what the tyres give, in g: wet ground, packed snow
DRAG = 0.015


class Rolling:
    """One stroller on a slope. `hand` is the paired hand on the handle."""

    def __init__(self, slope=0.0, seed=0, v=0.0, grab=WET, works=(True, True), torque=1.0):
        self.r = np.random.default_rng(seed)
        self.g, self.t, self.x, self.v, self.slope = Guard(), 0.0, 0.0, v, slope
        self.edge = self.r.uniform(0, PITCH, 2)                  # where each sensor stands
        self.wheels, self.cmd, self.works = [Wheel(), Wheel()], None, works
        self.each = min(HOLD * torque, grab) / 2                 # g per braked wheel
        self.log, self.remote, self.button, self.key = [], False, False, True
        self.stuck, self.sensors = False, (True, True)           # a grip strip that always feels a hand
        self.stays = None                                        # where the parent with the fob was left behind
        self.cut, self.reserve = False, False                    # the cable to the brake unit, the battery

    @property
    def on(self):
        done = self.cmd is not None and self.t - self.cmd >= CAM_TIME and not self.cut
        return [done and w for w in self.works]

    def step(self, hand, push=None, dt=0.002):
        old, held = self.x, sum(self.on) * self.each + DRAG
        if push is not None:
            self.v = push
        elif self.v > 0 or self.slope > held:
            self.v = max(0.0, self.v + 9.81 * (self.slope - held) * dt)
        self.x += self.v * dt
        self.t += dt
        ms = C.c_uint32(round(self.t * 1000))
        for i, w in enumerate(self.wheels):
            if self.sensors[i] and not self.cut and math.floor((self.x + self.edge[i]) / PITCH) != math.floor((old + self.edge[i]) / PITCH):
                lib().fg_wheel_pulse(C.byref(w), ms)
        if round(self.t / dt) % 10 == 0:                          # 50 Hz
            speed = max(lib().fg_wheel_speed(C.byref(w), ms) for w in self.wheels)
            travel = [lib().fg_wheel_travel(C.byref(w)) for w in self.wheels]
            if round(self.t / dt) % 50 == 0:
                self.g.scan(*FRAME, ms.value)
            on = sum(self.on)
            silent = lib().fg_wheel_silent(C.byref(self.wheels[0]), C.byref(self.wheels[1]))
            o = self.g.tick(ms.value, grip=hand or self.stuck, wheel_silent=silent, 
                            key_near=self.key and (hand or self.stays is not None and self.x - self.stays < 2.0), remote_lock=self.remote,
                            button=self.button, wheel_speed=speed, wheel_travel=max(travel),
                            wheel_least=min(travel), brakes_on=on, brakes_off=0 if on or self.cut else 2,
                            on_reserve=self.reserve, battery_low=self.reserve)
            self.cmd = (self.cmd if self.cmd is not None else self.t) if o.lock else None
            self.out = o
            self.log.append((STATES[o.state], REASONS[o.reason], o.lock, o.buzzer, o.stopped, o.attention))

    def run(self, seconds, hand=False, push=None):
        for _ in range(round(seconds / 0.002)):
            self.step(hand, push)
        return self


def let_go(slope, seed, v, seconds=8, **kw):
    b = Rolling(slope, seed, v=v, **kw).run(1, hand=True, push=v)
    x0 = b.x
    b.run(seconds)
    return b, b.x - x0


@pytest.mark.parametrize("slope", [0.02, 0.03, 0.05, 0.08, 0.10, 0.12, 0.15])
def test_let_go_on_a_slope_it_stops_itself(slope):
    for seed in range(40):
        b, far = let_go(slope, seed, 0.0)
        assert b.v == 0 and b.log[-1][:2] == ("LOCKED", "moved") and b.log[-1][4], (seed, far, b.v)
        # 6 cm of roll or 0.3 s, a tick or two, the cam, then braking on wet ground
        v1 = math.sqrt(2 * 9.81 * slope * 0.09) + 9.81 * slope * 0.2
        assert far < 0.09 + v1 * 0.2 + v1 ** 2 / (2 * 9.81 * (WET + DRAG - slope)) + 0.03, (seed, far)


@pytest.mark.parametrize("pace", [0.3, 0.6, 1.2, 1.8, 2.8])
@pytest.mark.parametrize("slope,grab", [(0.0, WET), (0.05, WET), (0.10, WET), (0.10, 0.3), (0.05, SNOW)])
def test_let_go_while_walking_or_running_it_stops_itself(pace, slope, grab):
    for seed in range(8):
        b, far = let_go(slope, seed, pace, grab=grab)
        react = 0.5
        v1 = pace + 9.81 * slope * react
        reach = v1 * react + v1 ** 2 / (2 * 9.81 * (min(grab, HOLD) + DRAG - slope)) + 0.1
        assert b.v == 0 and far <= reach, (seed, far, reach)
        assert b.log[-1][0] == "LOCKED" and b.log[-1][4] and not b.log[-1][3]


def test_it_beeps_and_blinks_until_it_stands_still():
    b = Rolling(0, 1, v=1.3).run(1, hand=True, push=1.3)
    n = len(b.log)
    b.run(6)
    rolling = [e for e in b.log[n:] if e[2] and not e[4]]
    assert sum(e[3] for e in rolling) > 20
    assert b.log[-1][4] and not b.log[-1][3]


@pytest.mark.parametrize("slope", [0.02, 0.05])
def test_packed_snow_still_holds_a_gentle_slope(slope):
    for seed in range(20):
        b, far = let_go(slope, seed, 0.0, grab=SNOW)
        assert b.v == 0 and far < 0.4, (seed, far, b.v)


@pytest.mark.parametrize("slope,grab", [(0.05, WET), (0.10, WET), (0.12, 0.30), (0.15, 0.30)])
def test_locked_with_the_button_first_it_hardly_moves(slope, grab):
    for seed in range(20):
        b = Rolling(slope, seed, grab=grab).run(1, hand=True, push=0.0)
        b.button = True
        b.run(0.5, hand=True, push=0.0)
        b.button = False
        b.run(4)
        assert b.v == 0 and b.x < 0.01, (seed, b.x)


def test_the_button_brakes_while_walking():
    for seed in range(10):
        b = Rolling(0.05, seed, v=1.2).run(1, hand=True, push=1.2)
        b.button, x0 = True, b.x
        b.run(0.3, hand=True)
        b.button = False
        b.run(4, hand=True)
        assert b.v == 0 and b.x - x0 < 1.2 and b.log[-1][:2] == ("LOCKED", "button")


def test_one_dead_brake_still_brakes_and_says_so():
    for seed in range(10):
        b, far = let_go(0.05, seed, 1.2, works=(True, False))
        assert b.v == 0 and far < 2.8, (seed, far)
        assert b.log[-1][0] == "FAULT" and b.log[-1][3] and not b.log[-1][4]


def test_worn_brakes_that_let_it_roll_on_raise_the_alarm():
    b, _ = let_go(0.08, 3, 0.5, torque=0.2)
    assert b.v > 0 and b.log[-1][0] == "FAULT" and b.log[-1][3]


def test_brakes_that_give_way_later_raise_the_alarm():
    b, _ = let_go(0.05, 3, 0.0)
    assert b.log[-1][0] == "LOCKED"
    b.each = 0.01                                                 # ice in the drum
    b.run(3)
    assert b.log[-1][0] == "FAULT" and b.log[-1][3]


def test_a_child_rocking_a_parked_stroller_is_not_a_fault():
    b = Rolling(0, 4).run(1, hand=True)
    b.remote = True
    b.run(2)
    for _ in range(12):                                           # a slot edge jitters past the sensor
        for _ in range(4):
            lib().fg_wheel_pulse(C.byref(b.wheels[0]), C.c_uint32(round(b.t * 1000)))
            b.run(0.3)
        b.run(2.0)
        assert b.log[-1][0] == "LOCKED" and not any(e[3] for e in b.log)


def test_a_hand_that_slips_for_a_fifth_of_a_second_changes_nothing():
    b = Rolling(0, 5, v=1.2).run(1, hand=True, push=1.2)
    for _ in range(20):
        b.run(0.2, hand=False, push=1.2).run(0.4, hand=True, push=1.2)
    assert not any(e[2] for e in b.log)


@pytest.mark.parametrize("slope,grab", [(0.03, WET), (0.05, WET), (0.10, WET), (0.05, SNOW)])
def test_a_grip_strip_that_always_feels_a_hand_cannot_let_it_run_away(slope, grab):
    """Shrunken leather, ice or a muff on the handle. Letting go is not noticed, so speed has to tell."""
    for seed in range(8):
        b = Rolling(slope, seed, v=1.2, grab=grab)
        b.stuck = True
        b.run(1, hand=True, push=1.2)
        b.stays, top = b.x, 0
        for _ in range(1200):
            b.run(0.02)
            top = max(top, b.v)
        assert top < 4.0 and b.v == 0, (seed, top, b.v)
        assert any(e[1] == "fast" for e in b.log) and b.log[-1][4]


def test_a_stuck_grip_is_only_freed_the_loud_way_and_stays_red():
    b = Rolling(0.05, 1).run(1, hand=True, push=0.0)
    b.stuck = b.button = True
    b.run(0.3, hand=True, push=0.0)
    b.button = False
    b.run(30, hand=True)
    assert b.log[-1][0] == "LOCKED" and not b.log[-1][5]
    b.run(32)
    assert b.log[-1][5], "red a minute after it locked"
    b.button = True
    b.run(2, hand=True)
    assert b.log[-1][0] == "LOCKED" and b.log[-1][3], "the usual press only buzzes"
    b.run(8.5, hand=True, push=0.0)
    b.button = False
    b.run(3, hand=True, push=1.0)
    assert b.log[-1][0] == "DRIVE" and b.log[-1][3] and b.log[-1][5]
    b.stuck = False                                               # it dried
    b.run(0.4, push=1.0)
    n = len(b.log)
    b.run(4)
    assert b.log[-1][0] == "LOCKED" and not b.log[-1][5]


def test_jogging_with_it_only_buzzes():
    for seed in range(6):
        b = Rolling(0, seed, v=2.3).run(6, hand=True, push=2.3)
        assert not any(e[2] or e[3] for e in b.log)
        b.run(6, hand=True, push=2.75)
        assert b.log[-1][3]
        b.run(20, hand=True, push=4.0)
        assert not any(e[2] for e in b.log) and b.log[-1][3]
        b.run(1, hand=True, push=5.5)
        assert b.log[-1][1] == "fast" and b.log[-1][2]


def test_running_without_the_fob_brakes_above_three_metres_a_second():
    for seed in range(6):
        b = Rolling(0, seed, v=2.3).run(2, hand=True, push=2.3)
        b.key = False
        b.run(6, hand=True, push=2.75)
        assert not any(e[2] for e in b.log) and b.log[-1][3]
        b.run(1, hand=True, push=3.3)
        assert b.log[-1][1] == "fast" and b.log[-1][2]


def test_one_noisy_sensor_does_not_brake_it_at_walking_pace():
    b = Rolling(0, 3, v=1.2).run(1, hand=True, push=1.2)
    for _ in range(400):                                          # a loose wire: 250 pulses a second
        for k in range(5):
            lib().fg_wheel_pulse(C.byref(b.wheels[0]), C.c_uint32(round(b.t * 1000) + 4 * k))
        b.run(0.02, hand=True, push=1.2)
    assert not any(e[2] for e in b.log)


def test_on_the_reserve_a_parked_stroller_stays_locked():
    """Released then, nothing could brake it again a few seconds later."""
    b, _ = let_go(0.05, 1, 0.0)
    b.reserve, n = True, len(b.log)
    for seconds in (0.8, 3.0, 12.0):
        b.run(0.5).run(0.5, hand=True)
        b.button = True
        b.run(seconds, hand=True)
        b.button = False
        assert b.log[-1][0] == "LOCKED" and all(e[2] for e in b.log[n:])


@pytest.mark.parametrize("v", [0.0, 1.2])
def test_a_cut_cable_to_the_brakes_is_loud(v):
    """The brakes can't go on then, so all that is left is to say so."""
    b = Rolling(0.02, 1, v=v).run(1, hand=True, push=v)
    b.cut = True
    b.run(1.4, hand=True, push=v)
    assert not b.log[-1][3], "a brake on its way says nothing for a moment either"
    b.run(0.3, hand=True, push=v)
    assert b.log[-1][3] and b.log[-1][5] and not b.log[-1][2]
    b.run(4)
    assert b.log[-1][0] == "FAULT" and b.log[-1][3] and b.log[-1][5]


@pytest.mark.parametrize("slope", [0.02, 0.05])
def test_rolling_away_from_the_fob_is_heard_although_the_grip_feels_a_hand(slope):
    b = Rolling(slope, 2, v=1.0)
    b.stuck = True
    b.run(1, hand=True, push=1.0)
    b.stays = b.x
    b.run(5.5)
    assert b.log[-1][3]


@pytest.mark.parametrize("dead", [0, 1])
def test_one_dead_wheel_sensor_is_told_and_brakes_once_let_go(dead):
    b = Rolling(0, 2, v=1.0)
    b.sensors = (dead == 1, dead == 0)
    b.run(2.8, hand=True, push=1.0)
    assert not any(e[5] or e[3] for e in b.log)
    b.run(1, hand=True, push=1.0)
    assert b.log[-1][5] and b.log[-1][3] and not b.log[-1][2]
    b.run(3)
    assert b.v == 0 and b.log[-1][0] == "LOCKED"


def test_turning_on_the_spot_is_not_a_dead_sensor():
    b = Rolling(0, 2, v=0.5)
    for i in range(6):                                            # one wheel stands, the other goes 2.6 m round it
        b.sensors = (i % 2 == 0, i % 2 == 1)
        b.run(5.2, hand=True, push=0.5)
    assert not any(e[5] or e[3] for e in b.log)


@pytest.mark.parametrize("hand", [False, True])
def test_after_a_crash_the_program_picks_up_where_the_watchdog_left_it(hand):
    """The watchdog has put the brakes on and restarted the controller while it rolls."""
    b = Rolling(0.05, 3, v=1.2).run(1, hand=True, push=1.2)
    b.g, b.cmd = Guard(), b.t - 1
    b.wheels = [Wheel(), Wheel()]
    b.run(4, hand=hand)
    if hand:
        assert b.log[-1][0] in ("DRIVE", "LOCKED")
    else:
        assert b.v == 0 and b.log[-1][0] == "LOCKED"


def street(t):
    """What the LiDAR sees `t` metres along a street full of doorways."""
    rng = np.random.default_rng(4)
    doors = [(s * rng.uniform(2.5, 4), -5 + 1.7 * i, 0.3, 0.2, 0.0) for i in range(80) for s in (-1, 1)]
    return [(-4.5, -20, -4.5, 20), (4.5, -20, 4.5, 20)], [(a, b - t, c, d, e) for a, b, c, d, e in doors
                                                         if abs(b - t) < 12]


@pytest.mark.parametrize("glide", [0.0, 0.3, 0.8])
def test_sliding_on_ice_with_held_wheels_raises_the_alarm(glide):
    """The wheels stand still, so only the LiDAR can tell that it moves."""
    lidar, g, cmd, seen = Lidar(np.random.default_rng(4)), Guard(), None, []
    for i in range(12 * 50):
        ms, t = i * 20, i * 0.02
        if i % 5 == 0:
            g.scan(*lidar.scan(t, [], *street(glide * max(0.0, t - 5))), ms)
        on = cmd is not None and t - cmd > CAM_TIME
        o = g.tick(ms, remote_lock=3 < t < 3.2, brakes_on=2 * on, brakes_off=2 * (not on))
        cmd = (cmd if cmd is not None else t) if o.lock else None
        seen.append((t, o.buzzer, o.attention, o.stopped))
    assert not any(b or a for t, b, a, _ in seen if 1 < t < 5)
    if glide:
        assert all(b and a and not s for t, b, a, s in seen if t > 8.5)
    else:
        assert not any(b for _, b, *_ in seen) and seen[-1][3]


def test_dead_wheel_sensors_do_not_lock_a_stroller_being_pushed():
    """Both sensors silent, one metre a second along a street, for a minute and a half."""
    rng = np.random.default_rng(4)
    lidar = Lidar(rng)
    doors = [(s * rng.uniform(2.5, 4), -5 + 1.7 * i, 0.3, 0.2, 0.0) for i in range(80) for s in (-1, 1)]
    g, seen = Guard(), []
    for i in range(int(100 * 50)):
        ms, t = i * 20, i * 0.02
        y = min(max(t - 2, 0), 90) * 1.0
        if i % 5 == 0:
            near = [(a, b - y, c, d, e) for a, b, c, d, e in doors if abs(b - y) < 12]
            g.scan(*lidar.scan(t, [], [(-4.5, -20, -4.5, 20), (4.5, -20, 4.5, 20)], near), ms)
        o = g.tick(ms, grip=t < 95, key_near=True, brakes_off=2)
        if t < 92:
            assert not o.lock, f"locked after {t:.1f} s of walking"
        seen.append((t, o.attention, o.buzzer, o.lock))
    assert all(a and b for t, a, b, _ in seen if 15 < t < 90), "red light and buzzer"
    assert next(t for t, *_, lock in seen if lock) < 97.5, "let go while standing, it locks at once"
