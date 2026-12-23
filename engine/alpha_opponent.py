"""Pinned, offline AlphaAmazons reference. Not offered through the development API."""
from hashlib import sha256
from pathlib import Path

NAME = "AlphaAmazons"
COMMIT = "fa999113bc7a97c8fa71455a6b47f50ea657cf67"
UPSTREAM = "https://github.com/sjj118/AlphaAmazons/blob/" + COMMIT + "/merged.cpp"
SHA256 = "f259e3b66a6cd108acead6b1ba91aefd0305036ed7111a57f17780a8cecac762"
DIRECTORY = Path(__file__).with_name("alpha")
PAIRS = 30


def source():
    raw = (DIRECTORY / "merged.cpp").read_bytes()
    if sha256(raw).hexdigest() != SHA256:
        raise ValueError(f"{NAME} source checksum mismatch. Restore {UPSTREAM} (LF).")
    driver = (DIRECTORY / "driver.cpp").read_bytes().replace(b"\r\n", b"\n")
    include = b'#include "merged.cpp"'
    if driver.count(include) != 1:
        raise ValueError("Invalid AlphaAmazons adapter")
    # Hand the existing isolated single-file compiler a self-contained translation unit.
    return driver.replace(include, raw)


def metadata():
    return dict(upstream=UPSTREAM, commit=COMMIT, upstream_sha256=SHA256,
                mode="simple-io-single-turn", standard="c++17", optimized="-O2",
                search_clock="steady-clock", startup_margin_ms=90)
