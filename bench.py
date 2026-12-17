"""Render benchmark: python bench.py [runs] [name-filter] [--workers N] [--encoder E] [-q Q]
-> best-of-N wall time per numbered example; files with several scenes are rendered as one video (--join)."""
import glob
import os
import subprocess
import sys
import time

from tamba.cli import load_scenes

argv, extra = sys.argv[1:], []
for flag in ("--workers", "--encoder", "-q"):
    if flag in argv:
        k = argv.index(flag)
        extra += argv[k:k + 2]
        argv = argv[:k] + argv[k + 2:]
args = [a for a in argv if not a.startswith("-")]
runs = int(args[0]) if args else 3
flt = args[1] if len(args) > 1 else ""
total = 0.0
for f in sorted(glob.glob(os.path.join("examples", "[0-9]*.py"))):
    if flt not in f:
        continue
    join = ["--join"] if len(load_scenes(f)) > 1 else []
    best = 1e9
    for _ in range(runs):
        t = time.perf_counter()
        r = subprocess.run([sys.executable, "-m", "tamba", "render", f, "-o", os.path.join("out", "_bench.mp4"), *join,
                            *extra], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-400:])
        best = min(best, time.perf_counter() - t)
    total += best
    print(f"{os.path.basename(f):28s} {best:5.2f}s{'  (joined)' if join else ''}")
print(f"{'total':28s} {total:5.2f}s   (wall clock incl. start-up, best of {runs})")
