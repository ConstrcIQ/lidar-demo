"""The lock rules that must hold whatever the LiDAR says."""
import math

import numpy as np
import pytest

from gait import Path, Walker
from guard import REASONS, STATES, Guard
from lidar import Lidar

EMPTY = Lidar(np.random.default_rng(0)).scan(0, [], [])          # nothing but its own frame legs


class Bench:
    """A stroller on the bench: brakes that take 150 ms, and a scripted world."""

    def __init__(self, actors=(), cams_work=True, **cfg):
        self.g, self.t, self.actors = Guard(**cfg), 0, list(actors)
        self.lidar, self.cams_work = Lidar(np.random.default_rng(5)), cams_work
        self.cmd_t, self.on, self.log, self.scanning, self.held = None, False, [], True, []

    def run(self, seconds, **inputs):
        for _ in range(round(seconds * 50)):
            self.t += 20
            if self.scanning and self.t % 100 == 0:
                a, r = self.lidar.scan(self.t / 1000, self.actors, [])
                self.g.scan(a, r, self.t)
            o = self.g.tick(self.t, brakes_on=2 * self.on, brakes_off=2 * (not self.on), **inputs)
            self.held.append(o.hold)
            if o.hold:
                pass
            elif not o.lock:
                self.cmd_t, self.on = None, False
            else:
                self.cmd_t = self.cmd_t or self.t
                self.on = self.cams_work and self.t - self.cmd_t >= 150
            self.log.append((self.t, STATES[o.state], REASONS[o.reason], o.lock, o.buzzer))
        return self

    @property
    def state(self):
        return self.log[-1][1]

    @property
    def reason(self):
        return self.log[-1][2]

    @property
    def ever_locked(self):
        return any(e[3] for e in self.log)


def visitor(delay=3.0, v=1.3, angle=2.0):
    p = Path([(6 * math.cos(angle), 6 * math.sin(angle)), (0, 0)], v, delay=delay)
    return Walker(p, phase=0.4)


def test_parks_then_locks_on_footsteps_and_stays_locked():
    b = Bench([visitor()]).run(2.5)
    assert b.state == "WATCH" and not b.ever_locked
    b.run(6)
    assert (b.state, b.reason) == ("LOCKED", "footsteps")
    b.actors = []
    b.run(60)
    assert b.state == "LOCKED", "must never let go by itself"


def test_release_takes_hand_key_and_a_long_press():
    b = Bench([visitor()]).run(8.5)
    assert b.state == "LOCKED"
    for kw in (dict(grip=True), dict(grip=True, key_near=True), dict(key_near=True, button=True),
               dict(grip=True, button=True)):
        b.run(3, **kw).run(1)
        assert b.state == "LOCKED", f"{kw} must not be enough"
    b.run(0.5, grip=True, key_near=True).run(0.3, grip=True, key_near=True, button=True)
    assert b.state == "LOCKED", "a knock on the button is not a press"
    b.run(0.3, grip=True, key_near=True, button=True)
    assert b.state == "DRIVE"
    b.run(3, grip=True, key_near=True, button=True)
    assert b.state == "DRIVE", "the press that freed it must not lock it again"


def test_button_locks_with_the_hand_still_on():
    b = Bench().run(1, grip=True, key_near=True).run(0.3, grip=True, key_near=True, button=True)
    assert (b.state, b.reason) == ("LOCKED", "button")
    b.run(3, grip=True, key_near=True, button=True)
    assert b.state == "LOCKED", "the press that locked it must not free it again"
    b.run(1, grip=True, key_near=True).run(10)
    assert b.state == "LOCKED", "letting go must not free it"


def test_button_brakes_at_walking_speed_too():
    b = Bench().run(1, grip=True, key_near=True).run(1, grip=True, key_near=True, wheel_speed=1.2)
    b.run(0.2, grip=True, key_near=True, button=True, wheel_speed=1.2)
    assert b.ever_locked and b.reason == "button" and b.log[-1][4], "beeps while it brakes"
    b.run(1.5, grip=True, key_near=True)
    assert b.state == "LOCKED" and not b.log[-1][4]


def test_without_the_key_it_takes_ten_loud_seconds():
    b = Bench().run(1).run(1, button=True)
    b.run(1, grip=True)
    n = len(b.log)
    b.run(9.8, grip=True, button=True)
    assert b.state == "LOCKED" and all(e[4] for e in b.log[n + 60:])
    b.run(0.4, grip=True, button=True)
    assert b.state == "DRIVE" and not b.log[-1][4]


def test_a_stuck_grip_sensor_does_not_leave_it_unlocked():
    b = Bench().run(1, grip=True, key_near=True).run(13, grip=True, key_near=False)
    assert not b.ever_locked, "the parent's phone may just have dropped out"
    b.run(3, grip=True, key_near=False)
    assert (b.state, b.reason) == ("LOCKED", "tamper")
    b = Bench().run(55, grip=True, key_near=True)
    assert not b.ever_locked
    b.run(10, grip=True, key_near=True)
    assert (b.state, b.reason) == ("LOCKED", "idle")
    b = Bench().run(1, grip=True, key_near=True).run(90, grip=True, key_near=False, wheel_speed=1.0)
    assert not b.ever_locked, "pushing with a flat phone"


def test_power_coming_back_leaves_the_brakes_as_they_are():
    b = Bench()
    b.cmd_t, b.on = -1000, True
    b.run(2)
    assert (b.state, b.reason) == ("LOCKED", "restart")
    assert all(e[3] or b.held[i] for i, e in enumerate(b.log)), "the motor may not take the brakes off"
    b = Bench().run(5, grip=True, key_near=False, wheel_speed=1.2, wheel_travel=6.0)
    assert not b.ever_locked and b.state == "DRIVE", "restarted while being pushed"
    b = Bench()
    for i in range(50):                                           # the same, slowly
        b.run(0.02, grip=True, wheel_speed=0.35, wheel_travel=0.007 * i)
    assert not b.ever_locked and b.state == "DRIVE"


@pytest.mark.parametrize("extra", [{}, {"battery_low": True}, {"remote_lock": True}])
def test_never_locks_while_the_parent_is_pushing(extra):
    b = Bench([visitor(delay=1, angle=math.pi / 2)])
    b.run(1, grip=True, key_near=True)
    b.run(10, grip=True, key_near=True, wheel_speed=1.3, **extra)
    b.scanning = False
    b.run(3, grip=True, key_near=False, wheel_speed=1.3, **extra)      # phone and LiDAR die
    assert not b.ever_locked


@pytest.mark.parametrize("cause", ["footsteps", "remote", "sensor", "battery"])
def test_with_no_hand_on_it_every_reason_brakes_at_once(cause):
    b = Bench([visitor(delay=0.5)] if cause == "footsteps" else [])
    b.run(1, grip=True, key_near=True)
    if cause == "sensor":
        b.scanning = False
    kw = {"remote": {"remote_lock": True}, "battery": {"battery_low": True}}.get(cause, {})
    b.run(5.5 if cause == "footsteps" else 0.8, wheel_speed=0.9, **kw)
    assert b.ever_locked and b.reason == cause


def test_other_reasons_to_lock_when_parked():
    for kw, why in (({"grip": True}, "tamper"), ({"wheel_travel": 0.039}, "moved"),
                    ({"battery_low": True}, "battery"), ({"remote_lock": True}, "remote")):
        b = Bench().run(2)
        assert b.state == "WATCH"
        b.run(1, **kw)
        assert b.ever_locked and b.reason == why


def test_silent_lidar_locks_a_parked_stroller():
    b = Bench().run(2)
    b.scanning = False
    b.run(0.3)
    assert not b.ever_locked
    b.run(0.3)
    assert b.reason == "sensor" and b.ever_locked


def test_stuck_brakes_raise_a_fault_and_keep_trying():
    b = Bench(cams_work=False).run(2).run(3, remote_lock=True)
    assert b.state == "FAULT" and b.log[-1][3] and b.log[-1][4]
    b.cams_work = True
    b.run(0.5)
    assert b.state == "LOCKED" and not b.log[-1][4]


def test_brakes_knocked_off_are_put_back_on():
    b = Bench().run(2).run(1, remote_lock=True)
    assert b.state == "LOCKED"
    b.cmd_t, b.on = None, False
    b.run(0.04)
    assert b.state == "LOCKING"
    b.run(0.5)
    assert b.state == "LOCKED"


def test_one_bad_brake_sensor_at_power_on_does_not_lock_at_speed():
    b = Bench()
    b.cmd_t, b.on = -1000, True                                 # says "in" while the wheels turn
    b.run(3, grip=True, wheel_speed=1.3)
    assert not b.ever_locked


@pytest.mark.parametrize("cover", ["dark", "echo"])
def test_a_covered_window_locks_a_parked_stroller(cover):
    b = Bench().run(3)
    assert b.state == "WATCH"
    a, r = EMPTY
    blank = np.zeros(500) if cover == "dark" else np.where(np.arange(500) < 40, 0.04, r)
    b.lidar.scan = lambda *_, **__: (a, blank)
    b.run(0.8)
    assert not b.ever_locked, "one flake on the glass is not a cover"
    b.run(0.6)
    assert b.ever_locked and b.reason == "sensor"


def test_clock_wraps_without_a_glitch():
    b = Bench()
    b.lidar.scan = lambda t, *a, **k: EMPTY
    b.t = 2 ** 32 - 3000 - (2 ** 32 - 3000) % 100          # 3 s before 32 bits run out
    b.run(8)
    assert not b.ever_locked and b.state == "WATCH"


def test_the_light_tells_standing_still_from_still_rolling():
    b = Bench().run(1, grip=True, key_near=True, wheel_speed=1.0)
    seen = []
    for i in range(200):
        b.t += 20
        if b.t % 100 == 0:
            b.g.scan(*EMPTY, b.t)
        on = i > 25
        o = b.g.tick(b.t, wheel_speed=1.0 if i < 60 else 0.0, wheel_travel=min(i, 60) * 0.02,
                     brakes_on=2 * on, brakes_off=2 * (not on))
        seen.append((i, o.lock, o.stopped))
    assert not any(st for i, _, st in seen if i < 80)
    assert all(lk and st for i, lk, st in seen if i > 90)


def test_the_light_warns_while_pushing_without_locking():
    for trouble in ("low battery", "covered window", "brake sensor"):
        b = Bench().run(1, grip=True, key_near=True, wheel_speed=1.0)
        seen = []
        blank = (EMPTY[0], np.zeros(500))
        for i in range(150):
            b.t += 20
            if b.t % 100 == 0:
                b.g.scan(*(blank if trouble == "covered window" else EMPTY), b.t)
            o = b.g.tick(b.t, grip=True, key_near=True, wheel_speed=1.0, battery_low=trouble == "low battery",
                         brakes_off=1 if trouble == "brake sensor" else 2)
            seen.append(o.attention)
            assert not o.lock
        assert seen[-1], trouble


def test_after_locking_in_their_hands_the_usual_press_does_not_free_it():
    b = Bench().run(62, grip=True, key_near=True)
    assert (b.state, b.reason) == ("LOCKED", "idle")
    b.run(1.2, grip=True, key_near=True, button=True).run(0.2, grip=True, key_near=True)
    assert b.state == "LOCKED", "meant to lock it, so it must stay locked"
    b.run(1.7, grip=True, key_near=True, button=True)
    assert b.state == "LOCKED", "the grip has not read empty yet, so it may be stuck"
    b.run(0.5).run(0.5, grip=True, key_near=True).run(1.7, grip=True, key_near=True, button=True)
    assert b.state == "DRIVE"


def test_people_passing_do_not_look_like_a_moving_street():
    crowd = [Walker(Path([(-6, y), (6, y + 0.4)], 1.3, delay=d), phase=d) for y, d in
             ((1.6, 1), (2.2, 3), (-2.0, 4), (1.8, 7), (-1.7, 9), (2.6, 11))]
    b = Bench(crowd)
    room = [(-7, -7, 7, -7), (7, -7, 7, 7), (7, 7, -7, 7), (-7, 7, -7, -7)]
    scan = b.lidar.scan
    b.lidar.scan = lambda t, actors, walls: scan(t, actors, room)
    b.run(20, grip=True, key_near=True)
    assert b.state == "DRIVE" and not any(e[4] for e in b.log)


@pytest.mark.parametrize("hand", [dict(), dict(grip=True, key_near=True)])
def test_the_pedal_counts_as_locked(hand):
    """The pedal pulls the brakes on by itself. The motor must leave them on."""
    b = Bench().run(3, **hand)
    assert not b.ever_locked and not any(b.held[50:])
    b.on = True                                          # a foot on the pedal
    b.held.clear()
    for _ in range(5):                                   # until it is sure, it leaves the motor alone
        b.t += 20
        o = b.g.tick(b.t, brakes_on=2, brakes_off=0, **hand)
        assert o.lock or o.hold
    b.run(0.2, **hand)
    assert (b.state, b.reason) == ("LOCKED", "pedal")
    b.run(30, **hand)
    assert b.state == "LOCKED"
    b.run(0.5).run(0.5, grip=True, key_near=True).run(0.7, grip=True, key_near=True, button=True)
    assert b.state == "DRIVE"
    b.run(3, grip=True, key_near=True)
    assert b.state == "DRIVE", "the usual press frees it, and it stays free"


def test_one_bad_brake_switch_does_not_look_like_the_pedal():
    g = Guard()
    for ms in range(20, 20000, 20):
        o = g.tick(ms, grip=True, key_near=True, brakes_on=ms > 2000, brakes_off=2 - (ms > 2000), wheel_speed=1.2,
                   wheel_travel=1.2e-3 * ms)
        assert not o.lock
    assert o.attention


@pytest.mark.parametrize("seconds", [0.6, 1.8, None])
def test_a_slow_motor_may_take_its_time_to_let_go(seconds):
    """In the cold it is slow. If it never manages, that must not look unlocked."""
    g, freed, on = Guard(), None, False
    for ms in range(20, 14000, 20):
        t = ms / 1000
        o = g.tick(ms, grip=t < 5 or t > 7, key_near=True, button=3 < t < 3.3 or 8 < t < 8.7,
                   brakes_on=2 * on, brakes_off=2 * (not on))
        if o.lock:
            on, freed = True, None
        elif on:
            freed = freed or t
            on = seconds is None or t - freed < seconds
        if t > 13:
            assert o.lock == (seconds is None)


def test_a_battery_that_dies_while_pushing_is_heard_at_once():
    """Once the reserve is empty nothing brakes by itself, so the parent has to know before that."""
    b = Bench().run(2, grip=True, key_near=True, wheel_speed=1.0)
    n = len(b.log)
    b.run(9, grip=True, key_near=True, wheel_speed=1.0, battery_low=True, on_reserve=True)
    assert all(e[4] and not e[3] for e in b.log[n:])
    b.run(0.7, battery_low=True, on_reserve=True)
    assert (b.state, b.reason) == ("LOCKED", "battery")


def test_the_pedal_wins_over_a_motor_that_is_letting_go():
    """Between on and off both switches are quiet. If they say on again, that is a foot."""
    g = Guard()
    say = lambda ms: (2, 0) if ms < 6000 else (0, 0) if ms < 6200 else (2, 0)
    for ms in range(20, 8000, 20):
        on, off = say(ms)
        o = g.tick(ms, grip=ms > 5000, key_near=True, button=5400 < ms < 6000, brakes_on=on, brakes_off=off)
        if 6000 <= ms < 6200:
            assert not o.lock and not o.hold
        if ms >= 6200:
            assert o.lock or o.hold, "the motor must stop, and then put the brakes on for good"
    assert o.lock and REASONS[o.reason] == "pedal"


def test_whatever_happens_only_a_hand_and_a_long_press_let_it_go():
    """Random hands, fobs, buttons, feet, failures and restarts, for five hours."""
    rng, freed = np.random.default_rng(8), 0
    for run in range(150):
        g, cmd, on, was, pressed, travel, left = Guard(), None, False, False, 0, 0.0, [0] * 8
        grip = key = button = pedal = reserve = cut = moving = False
        for i in range(6000):
            left = [n - 1 for n in left]
            if left[0] < 0: grip, left[0] = rng.random() < .5, rng.integers(5, 400)
            if left[1] < 0: key, left[1] = rng.random() < .7, rng.integers(5, 900)
            if left[2] < 0: button, left[2] = rng.random() < .4, rng.integers(1, 120)
            if left[3] < 0: pedal, left[3] = rng.random() < .1, rng.integers(5, 300)
            if left[4] < 0: reserve, left[4] = rng.random() < .1, rng.integers(50, 600)
            if left[5] < 0: cut, left[5] = rng.random() < .1, rng.integers(20, 600)
            if left[6] < 0: moving, left[6] = rng.random() < .4, rng.integers(20, 400)
            if rng.random() < 2e-4:
                g, was = Guard(), False                       # it restarted: the brakes stay where they are
            on = on or pedal
            travel += 0.02 if moving and not on else 0.0
            ms = (i + 1) * 20
            o = g.tick(ms, grip=grip, key_near=key, button=button, on_reserve=reserve, wheel_travel=travel,
                       wheel_speed=1.0 if moving and not on else 0.0,
                       brakes_on=0 if cut else 2 * on, brakes_off=0 if cut else 2 * (not on))
            pressed = pressed + 20 if button else 0
            if was and not o.lock:
                assert grip and pressed >= 480 and not reserve, (run, i)
                freed += 1
            if on and not o.lock and not o.hold and not cut:      # the motor lets go
                on = pedal
            if o.lock and not cut:
                cmd = cmd or ms
                on = on or ms - cmd >= 150
            else:
                cmd = None
            was = o.lock
    assert freed > 100
