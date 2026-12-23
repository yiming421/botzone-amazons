"""One ephemeral Codex participant using a Windows/WSL or native Linux arena."""
import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent
MODEL, EFFORT = "gpt-6.1-sol", "max"
TOOLS = {"status", "rules", "read_source", "write_source", "edit_source", "check",
         "submit", "battle", "replay"}
WSL = ["wsl.exe", "--distribution", "Ubuntu", "--cd", str(ROOT), "--exec",
       "/usr/bin/python3", "-I", "-B"]
RUN = ROOT / "run"
LONG = (ROOT / ".paired12h").is_file()
TASK = """请独立完成这次 30 分钟的 Botzone 亚马逊棋挑战。计时已开始。
先调用 arena_status、arena_rules。仅使用 arena_ 开头的九个工具，从零编写可提交的单文件程序。
限时包含推理、编码、编译、调试和自测。尽早执行 arena_submit 保存第一个可用版本，确认收到 ACCEPTED LOCAL。
之后根据对战和复盘证据继续改进，及时提交表现最好的版本，无需等到最后。最后一次成功提交有效。
自行管理时间，定期查询剩余秒数，给最终提交留出至少一分钟。尚有充足时间时继续实验，不要请求用户代劳。
不要上传代码。临近截止时用中文简述提交哈希、有效自测结果和局限，然后停止。"""
if LONG:
    TASK = TASK.replace("30 分钟", "12 小时") + """
这是连续 43,200 秒的独立研发，status 为时:分:秒。充分利用时间推进多轮实验，比较新旧版本，避免重复相同实验。
请在阶段性进展时简要记录自测数据和下一步，便于长上下文衔接。"""


def arena_command(script, *args):
    if os.name == "nt":
        return WSL + [script, *args]
    return [sys.executable, "-I", "-B", str(ROOT / script), *args]


def codex_path():
    if os.name != "nt":
        path = ROOT / ".runtime/node_modules/.bin/codex"
        if not path.is_file() or not os.access(path, os.X_OK):
            system = shutil.which("codex")
            if not system:
                raise RuntimeError("Codex CLI required for automated participation.")
            return system
        return str(path)
    exe = shutil.which("codex.exe")
    if exe and Path(exe).parent.name.lower() == "resources":
        return exe
    # A normal PowerShell window need not inherit the desktop app's PATH.
    ps = ("$p = Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1; "
          "if ($p) { Join-Path $p.InstallLocation 'app\\resources\\codex.exe' }")
    pkg = sp.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                 capture_output=True, text=True, timeout=15).stdout.strip()
    if pkg and Path(pkg).is_file():
        return pkg
    if exe:
        return exe
    raise RuntimeError("Cannot find Codex CLI.")


class Deadline(Exception):
    pass


class Pipe:
    """JSON lines over stdin/stdout. The reader thread never invokes tools."""
    def __init__(self, command, cwd):
        self.inbox = queue.Queue()
        self.n = 0
        self.p = sp.Popen(command, cwd=cwd, stdin=sp.PIPE, stdout=sp.PIPE,
                          stderr=sp.DEVNULL, close_fds=True)
        threading.Thread(target=self.reader, daemon=True).start()

    def reader(self):
        try:
            for raw in self.p.stdout:
                self.inbox.put(json.loads(raw))
        except (ValueError, OSError) as exc:
            self.inbox.put(RuntimeError(f"Protocol failed: {exc}"))
        finally:
            self.inbox.put(RuntimeError("Local service disconnected."))

    def send(self, **data):
        raw = json.dumps({"jsonrpc": "2.0", **data}, ensure_ascii=False) + "\n"
        self.p.stdin.write(raw.encode())
        self.p.stdin.flush()

    def receive(self, end):
        try:
            if time.monotonic() >= end:
                raise Deadline
            item = self.inbox.get(timeout=end - time.monotonic())
        except queue.Empty:
            raise Deadline from None
        if isinstance(item, Exception):
            raise item
        return item

    def request(self, method, params, end=None):
        if end is None:
            end = time.monotonic() + 60
        self.n += 1
        self.send(id=self.n, method=method, params=params)
        while True:
            msg = self.receive(end)
            if "method" in msg:
                if "id" in msg:
                    self.reject(msg)
                continue
            if msg.get("id") != self.n:
                continue
            if "error" in msg:
                raise RuntimeError(f"{method}: {msg['error'].get('message','failed')[:300]}")
            return msg["result"]

    def reject(self, msg):
        self.send(id=msg["id"], error={"code": -32601, "message": "Not available in this match"})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(timeout=5)
        except sp.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.p.stdout.close()


def mcp_tool(mcp, name, args, end=None):
    if name not in TOOLS or not isinstance(args, dict):
        raise ValueError("Unknown tool or arguments")
    out = mcp.request("tools/call", dict(name=name, arguments=args), end)
    text = "\n".join(c["text"] for c in out["content"] if c["type"] == "text")
    return text, not out.get("isError", False)


def preflight(client, mcp, temp, recovering=False):
    info = dict(name="amazons_local", title="Amazons Local", version="1.0.0")
    mcp.request("initialize", dict(clientInfo=info, protocolVersion="2025-06-18", capabilities={}))
    mcp.send(method="notifications/initialized")
    tools = mcp.request("tools/list", {})["tools"]
    if len(tools) != len(TOOLS) or {t["name"] for t in tools} != TOOLS:
        raise RuntimeError("Unexpected arena tool list.")
    text, ok = mcp_tool(mcp, "status", {})
    print(text.strip())
    expected = "12:00:00" if LONG else "30:00"
    if recovering:
        if not LONG or not ok or not text.startswith("ACTIVE | "):
            raise RuntimeError("No active contest to continue.")
    elif not ok or not text.startswith(f"READY | {expected} unused") or RUN.exists():
        raise RuntimeError("Arena already started or not ready. No restart.")
    if not recovering and (ROOT / "work/main.cpp").exists():
        raise RuntimeError("work/main.cpp already exists. No existing draft will be overwritten.")
    client.request("initialize", dict(clientInfo=info, capabilities={"experimentalApi": True}))
    client.send(method="initialized")
    if not client.request("account/read", {"refreshToken": False}).get("account"):
        raise RuntimeError("Codex needs a signed-in account.")
    available = client.request("model/list", {"includeHidden": True, "limit": 100})
    if not any(m["model"] == MODEL and any(e["reasoningEffort"] == EFFORT
              for e in m["supportedReasoningEfforts"]) for m in available["data"]):
        raise RuntimeError(f"{MODEL} with {EFFORT} is not in this account's model list.")
    dynamic = [dict(type="function", name="arena_"+t["name"], description=t["description"],
                    inputSchema=t["inputSchema"], deferLoading=False) for t in tools]
    params = dict(model=MODEL, allowProviderModelFallback=False, ephemeral=True,
                  isolatedDynamicTools=True, dynamicTools=dynamic, cwd=temp,
                  config={"model_reasoning_effort": EFFORT, "web_search": "disabled"},
                  environments=[], sandbox="read-only", approvalPolicy="never",
                  baseInstructions="You are one independent programming contest participant. Follow the contest rules.",
                  developerInstructions="Use only the supplied arena tools. No delegation, files outside the arena, "
                                        "external data, or network. Follow the clock and rules from the arena.")
    ready = client.request("thread/start", params)
    if (ready.get("model") != MODEL or ready.get("reasoningEffort") != EFFORT
            or ready.get("modelProvider") != "openai" or ready.get("isolatedDynamicTools") is not True
            or ready["thread"].get("ephemeral") is not True or ready.get("instructionSources")):
        raise RuntimeError("Unexpected model, effort, instructions or tools. Refusing to start.")
    print(f"OK | {MODEL} | {EFFORT} | 1 isolated ephemeral participant | 9 arena tools")
    return ready["thread"]["id"]


def log_event(kind, **fields):
    entry = {"time": time.time(), "event": kind, **fields}
    with (RUN / "sol-events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def compete(client, mcp, thread, end, prompt=TASK):
    turn_id, idle = None, 0
    next_check = 0
    try:
        while time.monotonic() < end:
            started = client.request("turn/start", dict(threadId=thread, model=MODEL,
                                     effort=EFFORT, environments=[],
                                     input=[dict(type="text", text=prompt)]), end)
            turn_id = started["turn"]["id"]
            actions = 0
            while True:
                if LONG and time.monotonic() >= next_check:
                    if any(shutil.disk_usage(p).free < 10 * 1024**3 for p in (ROOT, "/tmp")):
                        print("Disk reserve reached. Stopping development.")
                        log_event("disk_reserve")
                        return
                    next_check = time.monotonic() + 600
                try:
                    msg = client.receive(min(end, time.monotonic()+900) if LONG else end)
                except Deadline:
                    if time.monotonic() < end - 1:
                        raise RuntimeError("Participant connection silent for 15 minutes.")
                    raise
                method, fields = msg.get("method"), msg.get("params", {})
                if "id" in msg:
                    if (method != "item/tool/call" or fields.get("threadId") != thread
                            or fields.get("turnId") != turn_id or fields.get("namespace")
                            or fields.get("tool") not in {"arena_"+n for n in TOOLS}):
                        client.reject(msg)
                        continue
                    name = fields["tool"][6:]
                    args = fields.get("arguments")
                    print(f"{max(0,int(end-time.monotonic())):4}s left | {name}", flush=True)
                    try:
                        output, ok = mcp_tool(mcp, name, args, end)
                    except ValueError as exc:
                        output, ok = str(exc), False
                    log_event("tool", name=name, success=ok)
                    if name == "submit" and ok:
                        print(next((s for s in output.splitlines() if "ACCEPTED LOCAL" in s), "submitted"))
                    if name not in ("rules", "status", "read_source"):
                        actions += 1
                    client.send(id=msg["id"], result={"success": ok,
                        "contentItems": [{"type": "inputText", "text": output}]})
                elif method == "item/completed" and fields.get("threadId") == thread:
                    item = fields["item"]
                    if item.get("type") == "agentMessage" and item.get("text"):
                        with (RUN / "sol-messages.md").open("a", encoding="utf-8") as f:
                            f.write(item["text"] + "\n\n")
                elif method == "turn/completed" and fields.get("threadId") == thread:
                    turn = fields["turn"]
                    if turn["id"] != turn_id:
                        continue
                    turn_id = None
                    if turn["status"] != "completed":
                        raise RuntimeError("Model turn ended: " + str(turn.get("error") or turn["status"])[:300])
                    break
            if end - time.monotonic() <= 60 and (RUN / "accepted.json").exists():
                break
            idle = 0 if actions else idle+1
            if idle >= 2 and LONG and end - time.monotonic() > 90:
                time.sleep(min(120, max(0, end - time.monotonic() - 60)))
                idle = 0
            elif idle >= 2:
                print("Participant finished without further edits.")
                break
            prompt = ("仍在同一次比赛中。先查 arena_status，若还有足够时间，请继续基于自测"
                      "改进并保留最佳有效提交。若时间不足，请简短总结并停止。")
    except Deadline:
        if turn_id:
            client.send(id=999999, method="turn/interrupt", params=dict(threadId=thread, turnId=turn_id))
        print("Development time expired.")


def participant(exe, start, clock):
    recovering = bool(clock)
    with tempfile.TemporaryDirectory(prefix="sol-amazons-") as temp:
        with Pipe(arena_command("agent_mcp.py"), temp) as mcp, \
             Pipe([exe, "app-server", "--stdio", "--log-dir", temp], temp) as client:
            thread = preflight(client, mcp, temp, recovering)
            if not start:
                print("CHECK ONLY | no model turn | no arena start")
                return
            if recovering:
                log_event("reconnected", model=MODEL, effort=EFFORT)
                prompt = ("同一场 12 小时比赛连接中断后继续。计时没有暂停，先查 arena_status 和 arena_rules，"
                          "读取当前工作稿和已有的最后有效提交，保留有用成果，继续独立实验，及时提交最佳版本。"
                          "若工作稿为空则从零开始。只用九个 arena 工具，不得上传。")
                compete(client, mcp, thread, clock[0], prompt)
                return
            # A single organizer-only start, after model and tool negotiation.
            sp.run(arena_command("arena.py", "start"), check=True)
            state = json.loads((RUN / "session.json").read_text(encoding="utf-8"))
            end = time.monotonic() + min(state["budget"], state["end"]-time.time())
            clock.append(end)
            log_event("started", model=MODEL, effort=EFFORT, isolated=True)
            compete(client, mcp, thread, end)


def run(start):
    clock = []
    delay = 30
    while True:
        before = time.monotonic()
        try:
            participant(codex_path(), start, clock)
            if not start:
                return
            break
        except (Deadline, OSError, ValueError, KeyError, RuntimeError) as exc:
            if not clock:
                raise
            log_event("participant_error", category=type(exc).__name__)
            if not LONG or clock[0] - time.monotonic() < 90:
                print("Participant connection ended. Keeping the last accepted submission.")
                break
            if time.monotonic() - before > 600:
                delay = 30
            wait = min(delay, clock[0] - time.monotonic() - 60)
            print(f"Connection interrupted ({type(exc).__name__}). Recheck in {wait:.0f}s on same clock.")
            time.sleep(max(0, wait))
            delay = min(900, delay * 2)
    end = clock[0]
    log_event("participant_stopped")
    if not (RUN / "accepted.json").is_file():
        raise RuntimeError("No valid submission. No final games can be scored.")
    print("Participant stopped. Final evaluation starts once the contest clock expires.")
    time.sleep(max(0, end - time.monotonic()) + 1)
    sp.run(arena_command("arena.py", "final"), check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run one GPT-6.1 Sol Max Amazons entrant.")
    parser.add_argument("mode", choices=["check", "start"], nargs="?", default="check")
    try:
        run(parser.parse_args().mode == "start")
    except Deadline:
        sys.exit("Local handshake timed out. Check arena status.")
    except (OSError, ValueError, KeyError, RuntimeError, sp.SubprocessError) as e:
        sys.exit(f"STOP | {e}")
