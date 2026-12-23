"""Independent 8x8 referee. A move is (x0, y0, x1, y1, x2, y2)."""
from itertools import product
from random import Random
import re

BLACK, WHITE, WALL = 1, -1, 2
SENTINEL = (-1,) * 6
DIRECTIONS = tuple(d for d in product((-1, 0, 1), repeat=2) if d != (0, 0))


def initial():
    return {(0, 2): BLACK, (2, 0): BLACK, (5, 0): BLACK, (7, 2): BLACK,
            (0, 5): WHITE, (2, 7): WHITE, (5, 7): WHITE, (7, 5): WHITE}


def rays(board, square, vacated=None):
    for dx, dy in DIRECTIONS:
        x, y = square
        while True:
            x, y = x + dx, y + dy
            if not (0 <= x < 8 and 0 <= y < 8):
                break
            if (x, y) in board and (x, y) != vacated:
                break
            yield x, y


def legal_moves(board, side):
    for a, who in board.items():
        if who == side:
            for b in rays(board, a):
                for c in rays(board, b, a):
                    yield a + b + c


def valid(board, side, m):
    a, b, c = m[:2], m[2:4], m[4:]
    return (board.get(a) == side and b in rays(board, a)
            and c in rays(board, b, a))


def push(board, m):
    a, b, c = m[:2], m[2:4], m[4:]
    board[b] = board.pop(a)
    board[c] = WALL


def restore(history):
    board, side = initial(), BLACK
    for i, m in enumerate(history):
        if not valid(board, side, tuple(m)):
            raise ValueError(f"invalid history at ply {i+1}")
        push(board, tuple(m))
        side = -side
    return board, side


def encode(history):
    rows = ([SENTINEL] if len(history) % 2 == 0 else []) + list(history)
    n = len(history) // 2 + 1
    return (str(n) + "\n" + "".join(" ".join(map(str, m)) + "\n" for m in rows)).encode()


def decode(stdout):
    # Submission profile deliberately uses one line with no debug/data.
    if not re.fullmatch(rb"[ \t]*[+-]?[0-9]{1,10}(?:[ \t]+[+-]?[0-9]{1,10}){5}[ \t]*(?:\r?\n)?", stdout):
        raise ValueError("format")
    return tuple(map(int, stdout.split()))


def opening(key, plies):
    rng = Random(key)
    board, side, history = initial(), BLACK, []
    for _ in range(plies):
        choices = list(legal_moves(board, side))
        if not choices:
            break
        m = rng.choice(choices)
        history.append(m)
        push(board, m)
        side = -side
    return history


def render(history):
    board, side = restore(history)
    rows = ["  0 1 2 3 4 5 6 7"]
    for y in range(8):
        rows.append(str(y) + " " + " ".join(
            {BLACK: "B", WHITE: "W", WALL: "#", None: "."}[board.get((x, y))]
            for x in range(8)))
    rows.append("to move: " + ("black" if side == BLACK else "white"))
    return "\n".join(rows)
