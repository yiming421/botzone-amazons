"""No access to the actual session. All fixtures live under a new /tmp directory."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import time

from . import alpha_opponent as alpha
from .box import BotError, OutOfTime, isolated
from .game import (BLACK, WHITE, initial, legal_moves, valid, encode, decode,
                   restore, opening)
from .matches import OPPONENTS, REFERENCE, check, digest, matchset, play, replay, save, turn

PROBE = rb"""
#include <bits/stdc++.h>
#include <sys/socket.h>
#include <sys/resource.h>
#include <sched.h>
#include <unistd.h>
using namespace std;
int main(int n, char** argv) {
    string mode = n>1 ? argv[1] : "";
    if(mode=="hang") {for(;;) pause();}
    if(mode=="crash") return 7;
    if(mode=="flood") {for(int k=0;k<40000;k++) putchar('a');return 0;}
    if(mode=="illegal") {cout<<"0 2 0 5 0 2\n";return 0;}
    if(mode=="format") {cout<<"move 1\n";return 0;}
    rlimit lim{};
    if(getrlimit(RLIMIT_AS,&lim) || lim.rlim_max!=256*1024*1024) return 11;
    cpu_set_t mask;
    if(sched_getaffinity(0,sizeof(mask),&mask) || CPU_COUNT(&mask)!=1) return 12;
    if(ifstream("/etc/passwd") || ifstream("/etc/hostname")
         || ifstream("/proc/self/status") || ofstream("/writable")) return 13;
    if(socket(AF_INET,SOCK_STREAM,0)!=-1 || errno!=EPERM) return 14;
    if(fork()!=-1 || errno!=EPERM) return 15;
    cout<<"isolated\n";
}
"""


def must_fail(fn, kind, message=None):
    try:
        fn()
    except kind as e:
        if message:
            assert message in str(e), (message, str(e))
    else:
        raise AssertionError(f"Expected {kind} {message}")


def check_rules():
    b = initial()
    a = list(legal_moves(b, BLACK))
    assert len(a) == len(set(a)) == len(list(legal_moves(b, WHITE))) == 1232
    assert sum(m[:2] == m[4:] for m in a) == 60
    assert valid(b, BLACK, (0, 2, 0, 3, 0, 2))
    assert valid(b, BLACK, (0, 2, 0, 3, 0, 0))
    for wrong in [(0, 5, 1, 5, 2, 5), (0, 2, 0, 2, 0, 1), (0, 2, 0, 6, 0, 2),
                  (0, 2, 0, 3, 0, 6), (0, 2, 0, 3, 0, 3), (0, 2, 1, 4, 0, 2),
                  (0, 2, 2, 2, 8, 2), (0, 2, 1, 2, 3, 3)]:
        assert not valid(b, BLACK, wrong), wrong
    assert encode([]) == b"1\n-1 -1 -1 -1 -1 -1\n"
    assert encode([(0, 2, 0, 3, 0, 2)]) == b"1\n0 2 0 3 0 2\n"
    h = [(5, 0, 3, 2, 6, 5), (0, 5, 4, 5, 3, 4),
         (0, 2, 0, 3, 3, 0), (2, 7, 2, 5, 1, 4)]
    assert encode(h) == (b"3\n-1 -1 -1 -1 -1 -1\n5 0 3 2 6 5\n0 5 4 5 3 4\n"
                         b"0 2 0 3 3 0\n2 7 2 5 1 4\n")
    assert restore(h)[1] == BLACK
    assert decode(b"0 2 0 3 0 2\r\n") == (0, 2, 0, 3, 0, 2)
    for bad in [b"", b"x y", b"0 2 0 3 0", b"0 2 0 3 0 2\njunk\n"]:
        must_fail(lambda: decode(bad), ValueError)
    h = opening("terminal", 56)
    board, side = restore(h)
    assert not list(legal_moves(board, side)) and len(board) == 8 + len(h)
    print("PASS rules | 1232 initial moves, 60 returns, rays, terminal, both colors and I/O")


def check_clock(event, source):
    assert not event.started()
    must_fail(event.require_live, ValueError)
    with redirect_stdout(StringIO()):
        event.start()
    must_fail(event.start, ValueError)
    state = event.state()
    budget = state["budget"]
    assert budget in (1800, 43200) and state["end"] - state["start"] == budget
    assert budget - 5 < event.require_live() - time.time() <= budget
    must_fail(event.export, ValueError)
    with redirect_stdout(StringIO()):
        event.accept(source)
    assert event.snapshot() == source
    # Simulate real elapsed time without waiting or changing any machine clock.
    state["uptime"] -= budget + 1
    save(event.session, state)
    must_fail(event.require_live, OutOfTime)
    must_fail(lambda: event.accept(b"too late"), OutOfTime)
    with redirect_stdout(StringIO()):
        event.export()
    assert (event.run / "final" / "main.cpp").read_bytes() == source
    print(f"PASS disposable clock | {budget}s, no restart, late write rejected, snapshot exported")


def doctor(Challenge):
    if not __debug__:
        raise RuntimeError("self-tests require assertions")
    check_rules()
    data = REFERENCE.read_bytes()
    with tempfile.TemporaryDirectory(prefix="amazons-test-", dir="/tmp") as d:
        event = Challenge(Path(d))
        check_clock(event, data)
        with isolated() as box:
            assert os.statvfs(box.compiler/"usr/bin").f_flag & os.ST_RDONLY
            must_fail(lambda: box.compile(b'#include "/etc/hostname"\nint main(){}'),
                      BotError, "No such file")
            probe = box.compile(PROBE, "probe")
            assert os.statvfs(probe).f_flag & os.ST_RDONLY
            assert box.run(probe, b"")[0] == b"isolated\n"
            for mode, what in [("hang", "timeout"), ("crash", "crash"), ("flood", "output-limit")]:
                must_fail(lambda: box.run(probe, b"", extra=(mode,), wall=.12), BotError, what)
            box.deadline = time.time() + .06
            must_fail(lambda: box.run(probe, b"", extra=("hang",)), OutOfTime)
            box.deadline = None
            print("PASS isolation | compiler paths, read-only bot, 1 CPU, 256 MiB, no socket/fork")
            print("PASS limits | hang, crash, output flood, interrupted at development deadline")
            ref = box.compile(data, "reference")
            check(box, ref)
            for mode in ("illegal", "format"):
                class Fixture:
                    deadline = None
                    def run(self, *args):
                        return box.run(probe, b"", extra=(mode,))
                g = play(Fixture(), probe, ref, "greedy", BLACK, [], "forfeit")
                assert g["reason"] == mode and not g["win"] and g["moves"] == []
            with redirect_stdout(StringIO()):
                args = (box, event.run, ref, digest(data), ref, digest(data), "territory", 0, 2)
                report = matchset(*args)
                assert report["summary"]["endings"] == {"blocked": 4}
                assert len(set(report["games"])) == 4
                assert report == matchset(*args)
                for i, gid in enumerate(report["games"]):
                    game = json.loads((event.run / "dev" / "games" / (gid+".json")).read_text())
                    assert game["candidate"] == ("black" if i%2 == 0 else "white")
                    board, side = restore(game["moves"])
                    assert not list(legal_moves(board, side))
                    replay(event.run, gid, 1)
            print("PASS matches | 4 complete games, paired colors, replay, cache, forfeits")
            assert alpha.NAME not in OPPONENTS
            unit = alpha.source()
            opponent = box.compile(unit, "alpha", cpp17=True)
            for n in (6, 7):
                h = opening("alpha-adapter-qa", n)
                turn(box, opponent, h, *restore(h))
            # An illegal entrant forfeits both games, including one where Alpha moves first.
            with redirect_stdout(StringIO()):
                final = matchset(box, event.run, probe, digest(PROBE), opponent, digest(unit),
                                 alpha.NAME, 0, 1, event.state()["holdout"])
                assert final["summary"]["endings"] == {"format": 2}
                assert final["summary"]["opponent_decisions"] == 1
                assert final["summary"]["wins"] == 0
                assert set(final["games"]).isdisjoint(report["games"])
            print(f"PASS {alpha.NAME} | pinned source, both colors, hidden match, forfeit scoring")
    print("DOCTOR OK | disposable fixtures removed", flush=True)
