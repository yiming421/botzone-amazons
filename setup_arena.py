"""Organizer-only setup. The arena and participant do not fetch code."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
import urllib.request

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from engine import alpha_opponent as alpha


def prepare_alpha():
    target = alpha.DIRECTORY / "merged.cpp"
    if not target.exists():
        url = f"https://raw.githubusercontent.com/sjj118/AlphaAmazons/{alpha.COMMIT}/merged.cpp"
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read(1024 * 1024)
        if hashlib.sha256(data).hexdigest() != alpha.SHA256:
            raise ValueError("Upstream checksum mismatch")
        with target.open("xb") as f:
            f.write(data)
    alpha.source()
    print("AlphaAmazons verified", alpha.COMMIT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long", action="store_true", help="Set up 12 hours instead of 30 minutes")
    parser.add_argument("--paired-with", type=Path, help="Prior run/session.json to reuse openings with --long")
    args = parser.parse_args()
    if args.paired_with and not args.long:
        parser.error("--paired-with requires --long")
    marker = ROOT / ".paired12h"
    if args.long and (ROOT / "run").exists():
        parser.error("Cannot change the clock after start")
    prepare_alpha()
    if args.long:
        if args.paired_with:
            seed = json.loads(args.paired_with.read_bytes())["holdout"]
        else:
            seed = marker.read_text().strip() if marker.exists() else secrets.token_hex(16)
        if not re.fullmatch("[a-f0-9]{32}", seed):
            raise ValueError("Invalid seed")
        if not marker.exists():
            with marker.open("x") as f:
                f.write(seed)
        elif marker.read_text().strip() != seed:
            raise ValueError("Refusing to overwrite an existing seed")
    print("Configured budget:", "12 hours" if marker.exists() else "30 minutes")


if __name__ == "__main__":
    main()
