"""The LiDAR packet parser, fed packets built here byte by byte."""
import ctypes as C
import math
import struct

import numpy as np

import guard


class Parser(C.Structure):
    _fields_ = [("buf", C.c_uint8 * 47), ("len", C.c_int), ("pts", guard.Point * 720),
                ("n", C.c_int), ("prev_deg", C.c_float), ("bad_crc", C.c_uint32)]


def packet(start_deg, mm):
    end = (start_deg + 0.72 * 11) % 360
    b = struct.pack("<BBHH", 0x54, 0x2C, 3600, round(start_deg * 100) % 36000)
    b += b"".join(struct.pack("<HB", d, 200) for d in mm)
    b += struct.pack("<HH", round(end * 100) % 36000, 0)
    crc = 0
    for x in b:
        crc ^= x
        for _ in range(8):
            crc = ((crc << 1) ^ 0x4D if crc & 0x80 else crc << 1) & 0xFF
    return b + bytes([crc])


def feed(p, data):
    out, scans = (guard.Point * 720)(), []
    for x in data:
        n = guard.lib().stl19p_feed(C.byref(p), C.c_uint8(x), out, 720)
        if n:
            scans.append([(out[i].angle, out[i].range) for i in range(n)])
    return scans


def stream(turns=3):
    data = b""
    for k in range(125 * turns // 3):                     # 125 packets = 3 turns
        deg = k * 0.72 * 12
        data += packet(deg % 360, [1000 + int((deg + 0.72 * i) % 360) for i in range(12)])
    return data


def test_crc_matches_the_vendor_table():
    # First entries of CrcTable in LDROBOT's published driver.
    for i, want in enumerate([0x00, 0x4D, 0x9A, 0xD7, 0x79, 0x34, 0xE3, 0xAE]):
        assert guard.lib().stl19p_crc(bytes([i]), 1) == want


def test_revolutions_and_directions():
    scans = feed(Parser(), stream())
    assert len(scans) == 2 and all(498 <= len(s) <= 502 for s in scans)
    for a, r in scans[1]:
        deg = (270 - math.degrees(a)) % 360
        assert abs(r * 1000 - 1000 - deg) < 1.6 or deg > 359
    a = np.array(scans[1])[:, 0]
    assert a.min() >= 0 and a.max() < 2 * math.pi + 1e-3


def test_noise_and_broken_packets_are_dropped_and_it_recovers():
    p, data = Parser(), bytearray(stream(4))
    data[100] ^= 0xFF
    noise = bytes(np.random.default_rng(0).integers(0, 256, 5000, dtype=np.uint8))
    scans = feed(p, noise + bytes(data))
    assert p.bad_crc >= 1 and len(scans) >= 3
    assert all(0 <= r <= 65.535 for s in scans for _, r in s)
