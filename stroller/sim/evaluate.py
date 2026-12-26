"""Plays every situation many times and prints how often the firmware got it
right.  python evaluate.py --runs 300 --seed0 100000 [--set steps_walk=3]"""
import argparse
import json
import math
from multiprocessing import Pool

import numpy as np

import guard
from scenarios import SCENARIOS, play

CFG = {}


def job(a):
    return play(*a, **CFG)


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 1.0
    p = k / n
    m, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (m - h) / (1 + z * z / n)), min(1.0, (m + h) / (1 + z * z / n))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--seed0", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--winter", action="store_true", help="snow, slush, boots and slippery steps")
    ap.add_argument("--json")
    ap.add_argument("--fails", action="store_true")
    ap.add_argument("--set", nargs="*", default=[])
    o = ap.parse_args()
    for kv in o.set:
        k, v = kv.split("=")
        CFG[k] = int(v) if v.isdigit() else float(v)
    if o.winter:
        CFG["winter"] = True
    guard.lib()
    names = [f.__name__ for f in SCENARIOS if not o.only or f.__name__ in o.only]
    with Pool(o.jobs) as p:
        res = p.map(job, [(n, o.seed0 + s) for n in names for s in range(o.runs)], chunksize=10)
    rows = []
    print(f"{'situation':22}{'expected':>10}{'right':>8}{'95% range':>15}   {'locked at (m): 5% / median':28}why")
    for n in names:
        r = [x for x in res if x["name"] == n]
        must = r[0]["must"]
        k = sum(bool(x["ok"]) for x in r) if must is not None else sum(x["in_time"] for x in r)
        lo, hi = wilson(k, len(r))
        d = [x["dist"] for x in r if x["dist"] is not None and x["dist"] < 90]
        why = {}
        for x in r:
            if x["locked"]:
                why[x["reason"]] = why.get(x["reason"], 0) + 1
        row = dict(name=n, must=must, runs=len(r), right=k, lo=lo, hi=hi, why=why,
                   p5=float(np.percentile(d, 5)) if d else None, median=float(np.median(d)) if d else None)
        rows.append(row)
        ex = {True: "lock", False: "stay free", None: "(either)"}[must]
        ds = f"{row['p5']:.2f} / {row['median']:.2f}" if d and must is not False else ""
        print(f"{n:22}{ex:>10}{100*k/len(r):>7.1f}%{f'{100*lo:.1f}-{100*hi:.1f}%':>15}   {ds:28}"
              + ", ".join(f"{a} {b}" for a, b in sorted(why.items(), key=lambda q: -q[1])))
        if o.fails:
            print("     failed seeds:", [x["seed"] for x in r if x["ok"] is False][:20])
    if o.json:
        json.dump(rows, open(o.json, "w"), indent=1)


if __name__ == "__main__":
    main()
