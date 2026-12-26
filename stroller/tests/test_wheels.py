"""The lock on a stroller that can really roll: a slope, the slot sensor's coarse
pulses, and pins that only go in where the disc has a slot."""
import ctypes as C
import math

import numpy as np
import pytest

from guard import REASONS, STATES, Guard, Wheel, lib
from lidar import Lidar

FRAME = Lidar(np.random.default_rng(0)).scan(0, [], [])     # nothing in sight but its own legs
PITCH = math.pi * 0.250 / 20                # roll from one slot to the next
WINDOW = (0.010 - 0.008) * 0.125 / 0.050    # roll over which a slot takes the pin
PIN_TIME = 0.15                             # motor lets the pin go, assumed
GRAB = 0.21                                 # deceleration with both wheels held, in g: wet ground


class Rolling:
    """One stroller on a slope. `hand` is the paired hand on the handle."""

    def __init__(self, slope=0.0, seed=0, v=0.0, pins_catch=True, grab=GRAB):
        self.grab = grab
        self.r = np.random.default_rng(seed)
        self.g, self.t, self.x, self.v, self.slope = Guard(), 0.0, 0.0, v, slope
        self.phase = self.r.uniform(0, PITCH, 2)                 # where each disc stands
        self.edge = self.r.uniform(0, PITCH, 2)                  # where each sensor stands
        self.wheels, self.cmd, self.inside = [Wheel(), Wheel()], None, [False, False]
        self.pins_catch, self.log, self.remote, self.button = pins_catch, [], False, False

    def step(self, hand, push=None, dt=0.002):
        old = self.x
        if any(self.inside):
            a = 9.81 * (self.slope - self.grab / (1 if all(self.inside) else 2))
        else:
            a = 9.81 * (self.slope - 0.015 * (self.v > 0 or self.slope > 0.015))
        self.v = push if push is not None else max(0.0, self.v + a * dt)
        self.x += self.v * dt
        self.t += dt
        ms = C.c_uint32(round(self.t * 1000))
        for i, w in enumerate(self.wheels):
            if math.floor((self.x + self.edge[i]) / PITCH) != math.floor((old + self.edge[i]) / PITCH):
                lib().fg_wheel_pulse(C.byref(w), ms)
        free = self.cmd is not None and self.t - self.cmd >= PIN_TIME
        for i in range(2):
            into = (self.x + self.phase[i]) % PITCH
            # Above about 1 m/s the slot is gone before the spring has moved the pin.
            if free and self.pins_catch and into < WINDOW and self.v < 1.0:
                self.inside[i] = True
        if round(self.t / dt) % 10 == 0:                          # 50 Hz
            speed = max(lib().fg_wheel_speed(C.byref(w), ms) for w in self.wheels)
            travel = max(lib().fg_wheel_travel(C.byref(w)) for w in self.wheels)
            if round(self.t / dt) % 50 == 0:
                self.g.scan(*FRAME, ms.value)
            o = self.g.tick(ms.value, grip=hand, key_near=hand, remote_lock=self.remote, button=self.button,
                            wheel_speed=speed, wheel_travel=travel,
                            pins_in=sum(self.inside), pins_out=0 if free else 2)
            self.cmd = (self.cmd if self.cmd is not None else self.t) if o.lock else None
            if not o.lock:
                self.inside = [False, False]
            self.log.append((STATES[o.state], REASONS[o.reason], o.lock, o.buzzer))

    def run(self, seconds, hand=False, push=None):
        for _ in range(round(seconds / 0.002)):
            self.step(hand, push)
        return self


@pytest.mark.parametrize("slope", [0.02, 0.03, 0.05, 0.08, 0.10, 0.12, 0.15])
def test_let_go_on_a_slope_it_stops_itself(slope):
    far = []
    for seed in range(40):
        b = Rolling(slope, seed)
        b.run(1, hand=True, push=0.0).run(6)
        assert b.v == 0 and b.log[-1][:2] == ("LOCKED", "moved"), (seed, b.x, b.v)
        far.append(b.x)
    assert max(far) < 0.7, f"rolled {max(far):.2f} m"


@pytest.mark.parametrize("slope", [0.02, 0.05, 0.08])
def test_let_go_while_strolling_downhill_it_stops_itself(slope):
    for seed in range(20):
        b = Rolling(slope, seed, v=0.3).run(1, hand=True, push=0.3)
        x0 = b.x
        b.run(6)
        assert b.v == 0 and b.x - x0 < 0.8, (seed, b.x - x0, b.v)


@pytest.mark.parametrize("slope", [0.02, 0.05])
def test_packed_snow_still_holds_a_gentle_slope(slope):
    for seed in range(20):
        b = Rolling(slope, seed, grab=0.12).run(1, hand=True, push=0.0).run(6)
        assert b.v == 0 and b.x < 0.4, (seed, b.x, b.v)


def test_a_pin_resting_on_the_disc_is_locked_not_a_fault():
    resting = 0
    for seed in range(40):
        b = Rolling(0, seed).run(1, hand=True)
        b.remote = True
        b.run(4)
        assert b.log[-1][0] == "LOCKED" and not b.log[-1][3]
        resting += not all(b.inside)
        for _ in range(3000):                                     # somebody leans on it
            b.step(False, None if all(b.inside) else 0.1)
        assert all(b.inside) and b.x <= PITCH + 1e-3 and b.log[-1][0] == "LOCKED"
    assert resting > 30, "the usual case, so it has to be a normal one"


def test_pins_that_never_find_a_slot_raise_the_alarm():
    b = Rolling(0.05, 3, pins_catch=False).run(1, hand=True, push=0.0).run(3)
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
        assert not any(e[3] for e in b.log)


@pytest.mark.parametrize("slope,grab", [(0.05, GRAB), (0.10, GRAB), (0.12, 0.30), (0.15, 0.30)])
def test_locked_with_the_button_first_it_hardly_moves(slope, grab):
    for seed in range(20):
        b = Rolling(slope, seed, grab=grab).run(1, hand=True, push=0.0)
        b.button = True
        b.run(0.5, hand=True, push=0.0)
        b.button = False
        b.run(4)
        assert b.v == 0 and b.x < PITCH + 0.03, (seed, b.x)


def test_a_missed_hand_never_grabs_above_a_metre_a_second():
    for seed in range(20):                                        # gloves: the grip feels nothing
        b = Rolling(0, seed).run(1, hand=True, push=0.7)
        for i in range(4000):
            before = b.v
            b.step(False, None if any(b.inside) else 0.45 + 1.0 * min(1, i / 2000))
            if b.log[-1][2]:
                assert before <= 1.02
                break


def test_a_glide_on_the_flat_locks_once_it_is_slow():
    b = Rolling(0, 1, v=0.9).run(1, hand=True, push=0.9)
    locked_at = None
    for _ in range(5000):
        b.step(False)
        if b.log[-1][2] and locked_at is None:
            locked_at = b.v
    assert locked_at is not None and 0.2 < locked_at < 0.45 and b.v == 0


def test_letting_go_at_walking_speed_warns_but_does_not_grab():
    b = Rolling(0, 2, v=1.3).run(1, hand=True, push=1.3).run(1.5, push=1.3)
    assert not any(e[2] for e in b.log) and b.log[-1][3]


@pytest.mark.parametrize("pace", [0.2, 0.35, 0.9])
def test_a_hand_that_is_not_felt_gets_a_warning_first(pace):
    """Mittens beside the pad: the parent still pushes at an uneven, steady pace."""
    for seed in range(10):
        b = Rolling(0, seed, v=pace).run(1, hand=True, push=pace)
        buzzed = 0
        for i in range(2500):
            b.step(False, pace + 0.08 * math.sin(i * 0.002 * 2 * math.pi * 1.8))
            if b.log[-1][2]:
                break
            buzzed += b.log[-1][3]
        assert buzzed * 0.002 > 1.0, (seed, buzzed)
        assert not b.log[-1][2] or pace < 0.45, "and never at walking pace"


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
        o = g.tick(ms, grip=t < 95, key_near=True, pins_out=2)
        if t < 92:
            assert not o.lock, f"locked after {t:.1f} s of walking"
        seen.append((t, o.attention, o.buzzer, o.lock))
    assert all(a and b for t, a, b, _ in seen if 15 < t < 90), "red light and buzzer"
    assert next(t for t, *_, lock in seen if lock) < 97.5, "let go while standing, it locks at once"
