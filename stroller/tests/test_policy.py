"""The lock rules that must hold whatever the LiDAR says."""
import math

import numpy as np
import pytest

from gait import Path, Walker
from guard import REASONS, STATES, Guard
from lidar import Lidar

EMPTY = Lidar(np.random.default_rng(0)).scan(0, [], [])          # nothing but its own frame legs


class Bench:
    """A stroller on the bench: pins that take 150 ms, and a scripted world."""

    def __init__(self, actors=(), pins_work=True, **cfg):
        self.g, self.t, self.actors = Guard(**cfg), 0, list(actors)
        self.lidar, self.pins_work = Lidar(np.random.default_rng(5)), pins_work
        self.cmd_t, self.pins, self.log, self.scanning, self.held = None, False, [], True, []

    def run(self, seconds, **inputs):
        for _ in range(round(seconds * 50)):
            self.t += 20
            if self.scanning and self.t % 100 == 0:
                a, r = self.lidar.scan(self.t / 1000, self.actors, [])
                self.g.scan(a, r, self.t)
            o = self.g.tick(self.t, pins_in=2 * self.pins, pins_out=2 * (not self.pins), **inputs)
            self.held.append(o.hold)
            if o.hold:
                pass
            elif not o.lock:
                self.cmd_t, self.pins = None, False
            else:
                self.cmd_t = self.cmd_t or self.t
                self.pins = self.pins_work and self.t - self.cmd_t >= 150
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


def test_button_does_not_grab_at_walking_speed():
    b = Bench().run(1, grip=True, key_near=True)
    b.run(1, grip=True, key_near=True, button=True, wheel_speed=1.2)
    assert not b.ever_locked and b.log[-1][4]
    b.run(1, grip=True, key_near=True, wheel_speed=1.2)
    assert not b.ever_locked and not b.log[-1][4]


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


def test_power_coming_back_leaves_the_pins_where_they_are():
    b = Bench()
    b.cmd_t, b.pins = -1000, True
    b.run(2)
    assert (b.state, b.reason) == ("LOCKED", "restart")
    assert all(e[3] or b.held[i] for i, e in enumerate(b.log)), "the motors may not pull the pins out"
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


def test_a_hand_slipping_off_for_a_moment_changes_nothing():
    b = Bench().run(1, grip=True, key_near=True)
    for _ in range(20):
        b.run(0.4, grip=False, key_near=True, wheel_speed=1.2).run(0.3, grip=True, key_near=True, wheel_speed=1.2)
    assert not b.ever_locked and b.state == "DRIVE"


@pytest.mark.parametrize("cause", ["footsteps", "remote", "sensor"])
def test_pins_wait_until_the_wheels_are_slow(cause):
    b = Bench([visitor(delay=0.5)] if cause == "footsteps" else [])
    b.run(1, grip=True, key_near=True)
    if cause == "sensor":
        b.scanning = False
    kw = {"remote_lock": True} if cause == "remote" else {}
    b.run(5.5, wheel_speed=0.9, **kw)
    assert not b.ever_locked, "locked at 0.9 m/s"
    assert b.log[-1][4], "should be sounding the buzzer instead"
    b.run(0.2, wheel_speed=0.39, **kw)
    assert b.ever_locked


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


def test_stuck_pins_raise_a_fault_and_keep_trying():
    b = Bench(pins_work=False).run(2).run(3, remote_lock=True)
    assert b.state == "FAULT" and b.log[-1][3] and b.log[-1][4]
    b.pins_work = True
    b.run(0.5)
    assert b.state == "LOCKED" and not b.log[-1][4]


def test_pins_knocked_out_are_driven_back_in():
    b = Bench().run(2).run(1, remote_lock=True)
    assert b.state == "LOCKED"
    b.cmd_t, b.pins = None, False
    b.run(0.04)
    assert b.state == "LOCKING"
    b.run(0.5)
    assert b.state == "LOCKED"


def test_one_bad_pin_sensor_at_power_on_does_not_lock_at_speed():
    b = Bench()
    b.cmd_t, b.pins = -1000, True                                 # says "in" while the wheels turn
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


def test_the_light_tells_a_seated_pin_from_one_still_on_the_disc():
    g = Guard()

    def tick(ms, **kw):
        if ms % 100 == 0:
            g.scan(*EMPTY, ms)
        return g.tick(ms, **kw)
    for ms in range(0, 3000, 20):
        o = tick(ms, pins_out=2)
    assert not (o.lock or o.seated or o.attention)
    for ms in range(3000, 6000, 20):
        o = tick(ms, pins_out=2 * (ms < 3150), remote_lock=ms < 3100)       # both pins rest on the disc
    assert o.lock and not o.seated and not o.buzzer
    o = tick(6000, pins_in=1)
    assert o.lock and o.seated


def test_the_light_warns_while_pushing_without_locking():
    for trouble in ("low battery", "covered window", "pin sensor"):
        b = Bench().run(1, grip=True, key_near=True, wheel_speed=1.0)
        seen = []
        blank = (EMPTY[0], np.zeros(500))
        for i in range(150):
            b.t += 20
            if b.t % 100 == 0:
                b.g.scan(*(blank if trouble == "covered window" else EMPTY), b.t)
            o = b.g.tick(b.t, grip=True, key_near=True, wheel_speed=1.0, battery_low=trouble == "low battery",
                         pins_out=1 if trouble == "pin sensor" else 2)
            seen.append(o.attention)
            assert not o.lock
        assert seen[-1], trouble


def test_after_locking_in_their_hands_the_usual_press_does_not_free_it():
    b = Bench().run(62, grip=True, key_near=True)
    assert (b.state, b.reason) == ("LOCKED", "idle")
    b.run(1.2, grip=True, key_near=True, button=True).run(0.2, grip=True, key_near=True)
    assert b.state == "LOCKED", "meant to lock it, so it must stay locked"
    b.run(1.7, grip=True, key_near=True, button=True)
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
