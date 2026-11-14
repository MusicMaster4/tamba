"""Render benchmark: python bench.py [runs] [name-filter] [--workers N]  -> best-of-N wall time per example."""
import glob
import os
import subprocess
import sys
import time

args = [a for a in sys.argv[1:] if not a.startswith("--")]
runs = int(args[0]) if args else 3
flt = args[1] if len(args) > 1 else ""
extra = ["--workers", sys.argv[sys.argv.index("--workers") + 1]] if "--workers" in sys.argv else []
total = 0.0
for f in sorted(glob.glob(os.path.join("examples", "[01]*.py"))):
    if flt not in f:
        continue
    best = 1e9
    for _ in range(runs):
        t = time.perf_counter()
        r = subprocess.run([sys.executable, "-m", "tamba", "render", f, "-o", os.path.join("out", "_bench.mp4"), *extra],
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-400:])
        best = min(best, time.perf_counter() - t)
    total += best
    print(f"{os.path.basename(f):28s} {best:5.2f}s")
print(f"{'total':28s} {total:5.2f}s   (wall clock incl. start-up, best of {runs})")
