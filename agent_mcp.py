"""Optional stdio MCP adapter. Only the organizer's CLI can start/export/final."""
import fcntl
import json
from pathlib import Path
import re
import subprocess as sp
import sys
from contextlib import redirect_stdout
from io import StringIO

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from arena import Challenge, OutOfTime, OPPONENTS, read_source, save, digest
from engine.box import MAX_SOURCE

EVENT = Challenge(ROOT)
TEXT = {"type": "string"}


def spec(name, desc, fields=None, required=()):
    return dict(name=name, description=desc, inputSchema=dict(
        type="object", properties=fields or {}, required=list(required), additionalProperties=False))


TOOLS = [
    spec("status", "Check remaining development time and the last accepted hash. Does not start the clock."),
    spec("rules", "Read the participant brief and game protocol once the clock is running."),
    spec("read_source", "Read your current work/main.cpp or your most recent accepted local submission.",
         {"submitted": {"type": "boolean"}}),
    spec("write_source", "Replace work/main.cpp with this C++ source. Does not submit.",
         {"source": TEXT}, ["source"]),
    spec("edit_source", "Replace one unique literal substring of work/main.cpp.",
         {"old": TEXT, "new": TEXT}, ["old", "new"]),
    spec("check", "Compile and check 4 legal positions without submitting."),
    spec("submit", "Compile, check and snapshot before time runs out. Local only."),
    spec("battle", "Play a paired development match, exchanging colors. Default 1 pair, offset 0.",
         {"opponent": {"type": "string", "enum": [*OPPONENTS, "submitted"]},
          "pairs": {"type": "integer", "minimum": 1, "maximum": 4},
          "offset": {"type": "integer", "minimum": 0, "maximum": 10000}}, ["opponent"]),
    spec("replay", "Show a development game at the specified ply and its next stdin.",
         {"game": {"type": "string", "pattern": "^[0-9a-f]{24}$"},
          "ply": {"type": "integer", "minimum": 0, "maximum": 56}}, ["game"]),
]


def validate(name, args):
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if not tool or not isinstance(args, dict):
        raise ValueError("Unrecognized tool or arguments")
    schema = tool["inputSchema"]
    if not set(schema["required"]) <= set(args) <= set(schema["properties"]):
        raise ValueError("Missing or unexpected arguments")
    for k, v in args.items():
        field = schema["properties"][k]
        typ = {"string": str, "integer": int, "boolean": bool}[field["type"]]
        if type(v) is not typ or ("enum" in field and v not in field["enum"]):
            raise ValueError(f"Bad {k}")
        if typ is int and not field["minimum"] <= v <= field["maximum"]:
            raise ValueError(f"Out of range: {k}")
        if "pattern" in field and not re.fullmatch(field["pattern"], v):
            raise ValueError(f"Bad {k}")


def call(name, args):
    validate(name, args)
    if name == "status":
        out = StringIO()
        with redirect_stdout(out):
            EVENT.status()
        return out.getvalue()
    EVENT.require_live()
    if name == "rules":
        brief = "\n\n".join((ROOT / "work" / f).read_text() for f in ("AGENTS.md", "RULES.md"))
        if EVENT.state()["budget"] == 43200:
            return brief.replace("30 分钟挑战", "12 小时挑战").replace("1,800 秒", "43,200 秒")
        return brief
    if name == "read_source":
        if args.get("submitted"):
            return EVENT.snapshot().decode()
        return read_source(EVENT.src).decode() if EVENT.src.exists() else "(empty)"
    if name in ("edit_source", "write_source"):
        with (ROOT / "arena.py").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if name == "edit_source":
                text, old = read_source(EVENT.src).decode(), args["old"]
                if not old or text.count(old) != 1:
                    raise ValueError("Old text must match exactly once")
                data = text.replace(old, args["new"], 1).encode()
            else:
                data = args["source"].encode()
            if not 0 < len(data) <= MAX_SOURCE or b"\x00" in data:
                raise ValueError("Enter 1 byte to 4 MiB of UTF-8 text without NUL")
            EVENT.require_live()
            save(EVENT.src, data)
            return f"Saved {len(data)} bytes, sha256={digest(data)}. Not submitted."
    cmd = ["/usr/bin/python3", "-I", "-B", str(ROOT / "arena.py"), name]
    if name == "battle":
        cmd += [args["opponent"], "--pairs", str(args.get("pairs", 1)),
                "--offset", str(args.get("offset", 0))]
    elif name == "replay":
        if not (EVENT.run / "dev" / "games" / (args["game"] + ".json")).is_file():
            raise ValueError("Unknown development game")
        cmd += [args["game"]]
        if "ply" in args:
            cmd += ["--ply", str(args["ply"])]
    elif name not in ("check", "submit"):
        raise ValueError("Unsupported operation")
    result = sp.run(cmd, stdin=sp.DEVNULL, capture_output=True, text=True, errors="replace")
    if result.returncode:
        raise ValueError(result.stdout + result.stderr)
    return result.stdout


def respond(req):
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0":
        return dict(jsonrpc="2.0", id=None, error=dict(code=-32600, message="Invalid request"))
    if "id" not in req:
        return None
    response = dict(jsonrpc="2.0", id=req["id"])
    method = req.get("method")
    params = req.get("params", {})
    if not isinstance(params, dict):
        response["error"] = dict(code=-32602, message="Invalid parameters")
    elif method == "initialize":
        response["result"] = dict(protocolVersion="2025-06-18", capabilities={"tools": {}},
                                  serverInfo={"name": "amazons-arena", "version": "1.0.0"})
    elif method == "ping":
        response["result"] = {}
    elif method == "tools/list":
        response["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            text = call(params.get("name"), params.get("arguments", {}))
            failed = False
        except OutOfTime:
            text, failed = "TIME UP. No further edits or submissions.", True
        except (OSError, ValueError, TypeError) as e:
            text, failed = str(e), True
        response["result"] = dict(content=[dict(type="text", text=text)], isError=failed)
    else:
        response["error"] = dict(code=-32601, message="Unknown method")
    return response


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        try:
            response = respond(json.loads(line))
        except (ValueError, RecursionError):
            response = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))
        if response is not None:
            print(json.dumps(response), flush=True)
