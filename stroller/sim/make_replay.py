"""Writes one simulated visit as the serial bytes a real STL-19P would send, for
the emulated board, and the decisions the PC build makes on the same bytes."""
import struct
import sys

import numpy as np

from gait import Path, Walker
from guard import REASONS, STATES, Guard
from lidar import BEAMS, Lidar


def crc(b):
    c = 0
    for x in b:
        c ^= x
        for _ in range(8):
            c = ((c << 1) ^ 0x4D if c & 0x80 else c << 1) & 0xFF
    return c


def packets(ranges_mm):
    """One long run of points, 12 to a packet, starting at the zero mark."""
    out, step = b"", 360 / BEAMS
    for k in range(0, len(ranges_mm) - 11, 12):
        b = struct.pack("<BBHH", 0x54, 0x2C, 3600, round((k * step % 360) * 100) % 36000)
        b += b"".join(struct.pack("<HB", d, 200) for d in ranges_mm[k:k + 12])
        b += struct.pack("<HH", round(((k + 11) * step % 360) * 100) % 36000, (k // 5) % 30000)
        out += b + bytes([crc(b)])
    return out


def visit():
    rng = np.random.default_rng(7)
    who = Walker(Path([(3.2, 6.0), (0.1, 0.45)], 1.35, delay=2.5), phase=0.3)
    lidar, walls = Lidar(rng), [(-6, 7.5, 6, 7.5), (-3, -4, -3, 3)]
    scans = [lidar.scan(0.1 * i, [who], walls, [(-1.5, -2.0, 0.06, 0.06, 0)])[1] for i in range(1, 76)]
    return (np.concatenate(scans) * 1000).astype(int)


def host_decisions(mm):
    """What the PC build decides on the same points, for comparison."""
    ang = (270 - np.arange(BEAMS) * 360 / BEAMS) % 360 * np.pi / 180
    g, lock, last, out = Guard(), None, None, []
    for k in range(len(mm) // BEAMS - 1):
        ms = (k + 1) * 100
        g.scan(ang, mm[k * BEAMS:(k + 1) * BEAMS] / 1000, ms)
        for j in range(5):
            t = ms + 20 * j
            moved = lock is not None and t - lock >= 150
            o = g.tick(t, brakes_on=2 * moved, brakes_off=2 * (not moved))
            if o.lock and lock is None:
                lock = t
            if o.state != last:
                last = o.state
                out.append(f"t={t} {STATES[o.state]} {REASONS[o.reason] or '-'}")
    return out


if __name__ == "__main__":
    mm = visit()
    data = packets(mm)
    with open(sys.argv[1], "w") as f:
        f.write("const unsigned char replay_bytes[] = {\n")
        for i in range(0, len(data), 24):
            f.write(",".join(str(x) for x in data[i:i + 24]) + ",\n")
        f.write(f"}};\nconst unsigned int replay_len = {len(data)}u;\n")
        f.write("".join(f"/* pc: {d} */\n" for d in host_decisions(mm)))
