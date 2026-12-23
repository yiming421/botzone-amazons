#!/usr/bin/env python3
"""Host-side commands for one timed challenge. Python standard library only."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from engine import alpha_opponent as alpha
from engine.box import BotError, OutOfTime, isolated
from engine.matches import (OPPONENTS, REFERENCE, check, digest, matchset,
                            read_source, replay, save)

PAIRED = BASE / ".paired12h"
BUDGET = 12 * 3600 if PAIRED.is_file() else 30 * 60


def duration(seconds):
    if BUDGET >= 3600:
        return f"{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}"
    return f"{seconds//60:02}:{seconds%60:02}"

CST = timezone(timedelta(hours=8))
BOOT = Path("/proc/sys/kernel/random/boot_id")


def stamp(t):
    return datetime.fromtimestamp(t, CST).isoformat(timespec="milliseconds")


class Challenge:
    def __init__(self, root):
        self.run = root / "run"
        self.session = self.run / "session.json"
        self.src = root / "work" / "main.cpp"

    def started(self):
        return self.session.exists()

    def start(self):
        if self.run.exists():
            raise ValueError("run/ already exists. This challenge cannot restart.")
        seed = PAIRED.read_text().strip() if PAIRED.is_file() else secrets.token_hex(16)
        if len(seed) != 32 or any(c not in "0123456789abcdef" for c in seed):
            raise ValueError("Invalid holdout")
        self.run.mkdir()
        now = time.time()
        save(self.session, dict(start=now, end=now+BUDGET, budget=BUDGET,
                                boot=BOOT.read_text().strip(),
                                uptime=time.clock_gettime(time.CLOCK_BOOTTIME),
                                holdout=seed))
        self.status()

    def state(self):
        if not self.started():
            raise ValueError("NOT STARTED. Only the organizer may run start.")
        return json.loads(self.session.read_text())

    def deadline(self):
        state = self.state()
        end = state["end"]
        if state["boot"] == BOOT.read_text().strip():
            elapsed = time.clock_gettime(time.CLOCK_BOOTTIME) - state["uptime"]
            end = min(end, time.time() + state["budget"] - elapsed)
        return end

    def require_live(self):
        end = self.deadline()
        if time.time() >= end:
            raise OutOfTime
        return end

    def last(self):
        file = self.run / "accepted.json"
        if not file.exists():
            return None
        rec = json.loads(file.read_text())
        if rec["accepted"] >= self.state()["end"]:
            raise ValueError("Invalid submission time")
        return rec

    def snapshot(self):
        rec = self.last()
        if not rec:
            raise ValueError("No submission was accepted. Use submit before the deadline.")
        data = read_source(self.run / "versions" / (rec["hash"] + ".cpp"))
        if digest(data) != rec["hash"]:
            raise ValueError("Submission checksum mismatch.")
        return data

    def accept(self, data):
        self.require_live()
        key = digest(data)
        path = self.run / "versions" / (key + ".cpp")
        if not path.exists():
            save(path, data)
        if digest(path.read_bytes()) != key:
            raise ValueError("Corrupt snapshot")
        end = self.require_live()
        now = time.time()
        if now >= end:
            raise OutOfTime
        record = dict(hash=key, accepted=now)
        save(self.run / "accepted.json", record)
        save(self.run / "receipts" / (str(int(now*1e6)) + ".json"), record)
        print(f"ACCEPTED LOCAL {key} at {stamp(now)}")

    def status(self):
        if not self.started():
            print(f"READY | {duration(BUDGET)} unused | not started | no official submission")
            return
        state = self.state()
        sec = min(BUDGET, max(0, math.ceil(self.deadline() - time.time())))
        last = self.last()
        print(f"{'ACTIVE' if sec else 'CLOSED'} | {duration(sec)} left | "
              f"start {stamp(state['start'])} | deadline {stamp(state['end'])}")
        print("last accepted:", last["hash"] if last else "(none)")

    def export(self):
        if time.time() < self.deadline():
            raise ValueError("The challenge is still active. Final evaluation is locked.")
        data = self.snapshot()
        save(self.run / "final" / "main.cpp", data)
        print("FROZEN run/final/main.cpp", digest(data))
        return data

    def develop(self, args):
        deadline = self.require_live()
        source = read_source(self.src)
        print("candidate", digest(source), flush=True)
        with isolated(deadline) as box:
            entrant = box.compile(source)
            if args.cmd in ("check", "submit"):
                check(box, entrant)
                self.require_live()
                if args.cmd == "submit":
                    self.accept(source)
            else:
                ref = None
                ref_hash = "uniform"
                if args.opponent != "random":
                    submitted = args.opponent == "submitted"
                    data = self.snapshot() if submitted else REFERENCE.read_bytes()
                    if submitted and source == data:
                        raise ValueError("Candidate equals last submission.")
                    ref = box.compile(data, "opponent")
                    ref_hash = digest(data)
                matchset(box, self.run, entrant, digest(source), ref, ref_hash,
                         args.opponent, args.offset, args.pairs)

    def final(self):
        source = self.export()
        seed = self.state()["holdout"]
        data = alpha.source()
        print(f"FINAL | {alpha.NAME} {alpha.COMMIT[:12]} | {alpha.PAIRS} paired openings", flush=True)
        with isolated() as box:
            entrant = box.compile(source)
            ref = box.compile(data, "opponent", cpp17=True)
            report = matchset(box, self.run, entrant, digest(source), ref, digest(data),
                              alpha.NAME, 0, alpha.PAIRS, seed)
            report["reference"] = alpha.metadata()
            save(self.run / "final" / "summary.json", [report])


def arguments():
    p = argparse.ArgumentParser(description=f"Botzone Amazons | {BUDGET//60} minute offline challenge")
    commands = p.add_subparsers(dest="cmd", required=True)
    for name, desc in [
        ("status", "show clock and latest submission without starting"),
        ("doctor", "verify the sandbox with disposable fixtures only"),
        ("start", f"organizer only: start the one-off {BUDGET} second clock"),
        ("check", "compile work/main.cpp and run four protocol tests"),
        ("submit", "validate and freeze a local candidate before deadline"),
        ("export", "after deadline: export last accepted source"),
        ("final", f"after deadline: {2*alpha.PAIRS} held-out games vs {alpha.NAME}"),
    ]:
        commands.add_parser(name, help=desc)
    b = commands.add_parser("battle", help="paired development matches")
    b.add_argument("opponent", choices=(*OPPONENTS, "submitted"))
    b.add_argument("--pairs", type=int, default=1)
    b.add_argument("--offset", type=int, default=0)
    r = commands.add_parser("replay", help="show the position after N plies and the next stdin")
    r.add_argument("game")
    r.add_argument("--ply", type=int)
    args = p.parse_args()
    if args.cmd == "battle" and not (1 <= args.pairs <= 25 and 0 <= args.offset <= 10000):
        p.error("pairs must be 1..25, offset must be 0..10000")
    return args


def main():
    args = arguments()
    event = Challenge(BASE)
    if args.cmd == "status":
        event.status()
        return
    if args.cmd == "replay":
        replay(event.run, args.game, args.ply)
        return
    if args.cmd in ("battle", "check", "submit"):
        event.require_live()
    if args.cmd in ("doctor", "check", "submit", "battle", "final") and os.getpid() != 1:
        # Fail closed on hosts without support for unprivileged Linux namespaces.
        os.execv("/usr/bin/unshare", ["unshare", "-Urmpfni", "--kill-child", "--",
                 "/usr/bin/python3", "-I", "-B", str(BASE / "arena.py"), *sys.argv[1:]])
    with (BASE / "arena.py").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("An arena command is running. Use status to check the clock.")
        if args.cmd == "doctor":
            from engine.selftest import doctor
            doctor(Challenge)
            event.status()
        elif args.cmd in ("start", "export", "final"):
            getattr(event, args.cmd)()
        else:
            try:
                event.develop(args)
            finally:
                event.status()


if __name__ == "__main__":
    try:
        main()
    except OutOfTime:
        sys.exit("TIME UP | development window closed. Last accepted submission preserved.")
    except (OSError, ValueError, BotError, subprocess.SubprocessError, RuntimeError) as exc:
        sys.exit("ERROR | " + str(exc))
