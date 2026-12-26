"""Runs the real firmware core (compiled from ../firmware/core) from Python."""
import ctypes as C
import pathlib
import subprocess
import tempfile

import numpy as np

CORE = pathlib.Path(__file__).resolve().parent.parent / "firmware" / "core"
STATES = ["DRIVE", "SETTLE", "WATCH", "LOCKING", "LOCKED", "FAULT"]
REASONS = ["", "footsteps", "collision", "touch", "tamper", "moved", "sensor", "battery", "remote",
           "button", "restart", "idle", "fast", "pedal"]


class Point(C.Structure):
    _fields_ = [("angle", C.c_float), ("range", C.c_float)]


class Vec(C.Structure):
    _fields_ = [("x", C.c_float), ("y", C.c_float)]


class Config(C.Structure):
    _fields_ = [(n, C.c_float) for n in (
        "half_width", "y_front", "y_rear", "max_range", "beam_pitch", "accel",
        "body_move", "foot_still", "min_step")] + [
        ("steps_walk", C.c_int), ("steps_run", C.c_int)] + [(n, C.c_float) for n in (
            "run_speed", "min_speed", "miss_distance", "arrive_time", "near_distance",
            "touch_distance", "collide_time", "aim_spread", "snow_on")] + [("blocked_max", C.c_int)] + [
        (n, C.c_float) for n in (
            "still_speed", "turning_speed", "creep_distance", "slip_distance", "buzz_speed", "too_fast", "far_too_fast")] + [
        (n, C.c_uint32) for n in ("grip_on_ms", "grip_off_ms", "settle_ms",
                                  "button_lock_ms", "button_free_ms", "override_ms",
                                  "idle_free_ms", "start_ms", "alone_ms", "idle_ms",
                                  "stop_ms", "pace_ms", "scan_timeout_ms", "brake_timeout_ms", "pedal_ms", "key_gone_ms", "key_lost_ms", "mute_ms")]


class Inputs(C.Structure):
    _fields_ = [(n, C.c_bool) for n in ("grip", "key_near", "button", "remote_lock", "battery_low")] + [
        ("brakes_on", C.c_uint8), ("brakes_off", C.c_uint8), ("wheel_speed", C.c_float), ("wheel_travel", C.c_float),
        ("wheel_least", C.c_float),
        ("wheel_silent", C.c_bool), ("on_reserve", C.c_bool)]


class Wheel(C.Structure):
    _fields_ = [(n, C.c_uint32) for n in ("count", "last_ms", "gap_ms", "seen", "other")]


class Outputs(C.Structure):
    _fields_ = [("state", C.c_int), ("reason", C.c_int)] + [
        (n, C.c_bool) for n in ("lock", "hold", "buzzer", "stopped", "attention")]


class Track(C.Structure):
    _fields_ = [("live", C.c_bool), ("id", C.c_uint16), ("pos", Vec), ("vel", Vec), ("origin", Vec),
                ("p00", C.c_float), ("p01", C.c_float), ("p11", C.c_float),
                ("age", C.c_uint16), ("hits", C.c_uint16), ("misses", C.c_uint16), ("presence", C.c_float),
                ("legs", (Vec * 4) * 9), ("leg_count", C.c_uint8 * 9),
                ("foot", Vec * 6), ("foot_ms", C.c_uint32 * 6), ("foot_n", C.c_uint8),
                ("steps", C.c_uint16), ("closing_steps", C.c_uint16),
                ("last_foot_dist", C.c_float), ("dist", C.c_float), ("miss", C.c_float),
                ("arrive", C.c_float), ("threat_scans", C.c_uint8), ("idle_scans", C.c_uint8), ("threat", C.c_bool)]


SHIM = """
#include "footguard.h"
unsigned shim_size(void) { return sizeof(fg_t); }
unsigned shim_config_size(void) { return sizeof(fg_config); }
unsigned shim_track_size(void) { return sizeof(fg_track); }
const fg_track *shim_tracks(const fg_t *g) { return g->track; }
int shim_alarm(const fg_t *g) { return (int)g->alarm; }
"""


def build():
    out = pathlib.Path(tempfile.mkdtemp(prefix="footguard-")) / "libfootguard.so"
    shim = out.with_name("shim.c")
    shim.write_text(SHIM)
    subprocess.run(["gcc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    f"-I{CORE}", "-o", out, CORE / "footguard.c", CORE / "stl19p.c", CORE / "wheel.c", shim, "-lm"],
                   check=True)
    lib = C.CDLL(str(out))
    lib.fg_tick.restype = Outputs
    lib.stl19p_crc.restype = C.c_uint8
    lib.fg_wheel_speed.restype = lib.fg_wheel_travel.restype = C.c_float
    lib.fg_wheel_silent.restype = C.c_bool
    lib.shim_tracks.restype = C.POINTER(Track)
    lib.fg_outline_distance.restype = C.c_float
    lib.fg_outline_distance.argtypes = [C.POINTER(Config), Vec]
    assert lib.shim_track_size() == C.sizeof(Track), "Track layout is out of date"
    assert lib.shim_config_size() == C.sizeof(Config), "Config layout is out of date"
    return lib


_lib = None


def lib():
    global _lib
    _lib = _lib or build()
    return _lib


class Guard:
    def __init__(self, **overrides):
        self.l = lib()
        self.cfg = Config()
        self.l.fg_default_config(C.byref(self.cfg))
        for k, v in overrides.items():
            assert hasattr(self.cfg, k), k
            setattr(self.cfg, k, v)
        self.mem = C.create_string_buffer(self.l.shim_size())
        self.l.fg_init(self.mem, C.byref(self.cfg))

    def scan(self, ang, rng, ms):
        a = np.empty((len(ang), 2), np.float32)
        a[:, 0], a[:, 1] = ang, rng
        self.l.fg_scan(self.mem, a.ctypes.data_as(C.POINTER(Point)), len(a), C.c_uint32(int(ms)))

    def tick(self, ms, grip=False, key_near=False, button=False, remote_lock=False, battery_low=False,
             brakes_on=0, brakes_off=2, wheel_speed=0.0, wheel_travel=0.0, wheel_silent=False, on_reserve=False,
             wheel_least=None):
        i = Inputs(grip, key_near, button, remote_lock, battery_low, brakes_on, brakes_off, wheel_speed, wheel_travel,
                   wheel_travel if wheel_least is None else wheel_least,
                   wheel_silent, on_reserve)
        return self.l.fg_tick(self.mem, C.byref(i), C.c_uint32(int(ms)))

    @property
    def tracks(self):
        t = self.l.shim_tracks(self.mem)
        return [t[i] for i in range(12) if t[i].live]

    @property
    def alarm(self):
        return REASONS[self.l.shim_alarm(self.mem)]

    def distance(self, x, y):
        return self.l.fg_outline_distance(C.byref(self.cfg), Vec(x, y))
