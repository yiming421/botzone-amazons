"""Check or benchmark a standalone C++14 player without touching the contest."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from engine import alpha_opponent as alpha
from engine.box import isolated
from engine.matches import check, digest, matchset, read_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=ROOT / "submissions/30min/main.cpp")
    parser.add_argument("--pairs", type=int, default=0, help="0 for smoke tests only, 1–30 to play AlphaAmazons")
    args = parser.parse_args()
    if not 0 <= args.pairs <= 30:
        parser.error("Expected 0 to 30 pairs")
    if os.getpid() != 1:
        os.execv("/usr/bin/unshare", ["unshare", "-Urmpfni", "--kill-child", "--",
                 "/usr/bin/python3", "-I", "-B", str(ROOT / "benchmark.py"), *sys.argv[1:]])
    source = read_source(args.source)
    print("SHA-256", digest(source), flush=True)
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp, isolated() as box:
        bot = box.compile(source)
        check(box, bot)
        if args.pairs:
            other = alpha.source()
            ref = box.compile(other, "opponent", cpp17=True)
            matchset(box, Path(tmp), bot, digest(source), ref, digest(other),
                     alpha.NAME, 0, args.pairs, holdout="public-demo-v1")


if __name__ == "__main__":
    main()
