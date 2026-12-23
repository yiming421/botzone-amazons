"""Paired matches, fixed openings, bounded output and replay records."""
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from random import Random
import tempfile
import time

from .box import BotError, OutOfTime, MAX_SOURCE
from .game import (BLACK, WHITE, initial, encode, decode, legal_moves,
                   valid, push, restore, opening, render)

REFERENCE = Path(__file__).with_name("baseline.cpp")
SIDES = {BLACK: "black", WHITE: "white"}
OPPONENTS = ("random", "greedy", "territory")
RULESET = "amazons-simple-v1"


def digest(source):
    return sha256(source).hexdigest()


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        if isinstance(obj, bytes):
            tmp.write(obj)
        else:
            tmp.write((json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
    os.replace(tmp.name, path)


def read_source(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_SOURCE:
        raise ValueError("Expected a regular work/main.cpp of 1 byte to 4 MiB.")
    with path.open("rb") as f:
        data = f.read(MAX_SOURCE + 1)
    if len(data) > MAX_SOURCE:
        raise ValueError("Source exceeds 4 MiB.")
    return data


def turn(box, player, history, board, side, extra=()):
    stdout, seconds = box.run(player, encode(history), len(history) < 2, extra)
    try:
        m = decode(stdout)
    except ValueError:
        raise BotError("format", repr(stdout[:160]), seconds) from None
    if not valid(board, side, m):
        raise BotError("illegal", str(m), seconds)
    return m, round(seconds * 1000, 3)


def check(box, player):
    # Black first, white first, and both colours with a longer history.
    cases = [[], [(0, 2, 0, 3, 0, 2)], opening("smoke-a", 16), opening("smoke-b", 31)]
    for h in cases:
        board, side = restore(h)
        try:
            m, ms = turn(box, player, h, board, side)
        except BotError as e:
            raise BotError(e.kind, e.detail + "\nstdin:\n" + encode(h).decode(), e.elapsed) from None
        print(f"  ply {len(h)+1:2} {SIDES[side]:5}  {ms:8.2f} ms   {m}", flush=True)


def play(box, entrant, ref, opponent, color, start, key):
    board, side = restore(start)
    history, timing, ref_timing = list(start), [], []
    rng = Random("moves-" + key)
    extra = ("territory",) if opponent == "territory" else ()
    reason, detail = "blocked", ""
    while next(legal_moves(board, side), None) is not None:
        if box.deadline is not None and time.time() >= box.deadline:
            raise OutOfTime
        if side == color:
            try:
                move, ms = turn(box, entrant, history, board, side)
                timing.append(ms)
            except BotError as e:
                reason, detail = e.kind, e.detail
                timing.append(round(e.elapsed * 1000, 3))
                break
        elif opponent == "random":
            move = rng.choice(list(legal_moves(board, side)))
        else:
            try:
                move, ms = turn(box, ref, history, board, side, extra)
                ref_timing.append(ms)
            except BotError as e:
                if opponent != "submitted":
                    raise RuntimeError(f"{opponent} failed at ply {len(history)+1}: {e}. "
                                       "Game not scored. Completed games are cached.") from e
                reason, detail = "opponent-" + e.kind, e.detail
                break
        history.append(move)
        push(board, move)
        side = -side
    return dict(candidate=SIDES[color], winner=SIDES[-side], win=side != color,
                reason=reason, detail=detail, prefix=len(start), moves=history, ms=timing,
                opponent_ms=ref_timing)


def summarize(games):
    total = len(games)
    times = sorted(t for g in games for t in g["ms"])
    scores = [int(g["win"]) for g in games]
    pairs = Counter(sum(scores[i:i+2]) for i in range(0, total-1, 2))
    other = [t for g in games for t in g.get("opponent_ms", [])]
    return dict(games=total, wins=sum(scores), losses=total-sum(scores),
                win_rate=sum(scores)/total if total else None,
                opponent_decisions=len(other), opponent_max_ms=max(other, default=None),
                black_wins=sum(scores[::2]), white_wins=sum(scores[1::2]),
                pairs_2_1_0=[pairs[i] for i in (2, 1, 0)],
                endings=dict(Counter(g["reason"] for g in games)),
                decisions=len(times), max_ms=max(times, default=0),
                p99_ms=times[math.ceil(.99*len(times))-1] if times else 0)


def matchset(box, run, binary, source_hash, ref, ref_hash, opponent, offset, pairs, holdout=None):
    stage = "final" if holdout is not None else "dev"
    folder = run / stage
    keys, games = [], []
    for i in range(offset, offset+pairs):
        key = f"{stage}-{holdout or 'open'}-{i}"
        # Separate 4-ply development and 6-ply held-out openings. Dev 0 is standard.
        start = opening(key, 6 if holdout else (4 if i else 0))
        for side in (BLACK, WHITE):
            spec = [RULESET, source_hash, ref_hash, opponent, key, side]
            gid = digest(json.dumps(spec).encode())[:24]
            path = folder / "games" / (gid + ".json")
            if path.exists():
                g = json.loads(path.read_text())
                cached = " cached"
            else:
                g = play(box, binary, ref, opponent, side, start, key)
                g.update(id=gid, spec=spec, pair=i)
                save(path, g)
                cached = ""
            keys.append(gid)
            games.append(g)
            print(f"{opponent:10} pair {i:2} {g['candidate']:5} "
                  f"{'W' if g['win'] else 'L'} {g['reason']:12} "
                  f"{len(g['moves']):2} plies  {gid}{cached}", flush=True)
            if g["reason"] != "blocked":
                print("  " + repr(g["detail"])[:300], flush=True)
    summary = summarize(games)
    report = dict(opponent=opponent, opponent_source=ref_hash, source=source_hash,
                  games=keys, summary=summary)
    save(folder / ("report-" + digest(json.dumps(keys).encode())[:16] + ".json"), report)
    print(json.dumps(summary), flush=True)
    return report


def replay(run, gid, ply):
    if len(gid) != 24 or any(c not in "0123456789abcdef" for c in gid):
        raise ValueError("Use the 24-digit game ID printed by battle or final.")
    path = next((p for stage in ("dev", "final")
                 if (p := run / stage / "games" / (gid + ".json")).is_file()), None)
    if path is None:
        raise ValueError("Unknown game ID.")
    g = json.loads(path.read_text())
    n = len(g["moves"]) if ply is None else ply
    if not 0 <= n <= len(g["moves"]):
        raise ValueError("ply out of range")
    h = g["moves"][:n]
    print(f"candidate={g['candidate']} winner={g['winner']} reason={g['reason']}",
          repr(g["detail"]) if g["detail"] else "")
    print(f"after {n}/{len(g['moves'])} plies, prefix={g['prefix']}")
    print(render(h))
    print("next move:", g["moves"][n] if n < len(g["moves"]) else "(end)")
    if n < len(g["moves"]) or g["reason"] != "blocked":
        print("stdin:\n" + encode(h).decode(), end="")
