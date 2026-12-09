"""DwoLens live state (DwoStateMonitor) on the command line: record what a running game streams, without the window.

A game with DwoStateMonitor connects to a viewer on 127.0.0.1:47731 (another port with -StateMonitorPort=N on the
game's command line). The dwookit window is that viewer; this recorder takes its place for agents and scripts: it
listens, turns auto-observe on when a game connects and writes every message as JSON Lines with the receive time in
"rt", the same file the window's 녹화 저장 writes (the window's 녹화 열기 replays it).

    python lens_statemonitor.py record [--port 47731] [--out <file.jsonl>] [--seconds 30] [--wait 120]
                                       [--interval 0.25] [--engine]
    python lens_statemonitor.py holder [--port 47731] [--json]     which process listens on the port

record exit codes: 0 recorded, 2 no game connected in --wait seconds, 3 the port is held by another process.
"""
from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

DEFAULT_PORT = 47731


# ----------------------------------------------------------------------------------------------- the port

def port_holder(port: int) -> dict | None:
    """{"pid", "name"} of the process listening on TCP <port> (any local address), None when none does.
    netstat's state column is translated (LISTENING, 수신 대기), so a listener is found by its foreign address 0."""
    if sys.platform != "win32":
        return None
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, timeout=20).stdout.decode("mbcs", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    pid = None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[0].upper() != "TCP":
            continue
        local, foreign = parts[1], parts[2]
        if local.rsplit(":", 1)[-1] == str(port) and foreign.rsplit(":", 1)[-1] == "0" and parts[-1].isdigit():
            pid = int(parts[-1])
            break
    if pid is None:
        return None
    name = ""
    try:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, timeout=20)
        first = r.stdout.decode("mbcs", "replace").strip().splitlines()
        if first and first[0].startswith('"'):
            name = first[0].split('","')[0].strip('"')
    except (OSError, subprocess.SubprocessError):
        pass
    return {"pid": pid, "name": name or "unknown"}


def held_message(port: int, holder: dict | None, who: str) -> str:
    owner = f"{holder['name']} (pid {holder['pid']})" if holder else "another process"
    other = 47740 if port != 47740 else 47741
    return (f"127.0.0.1:{port} is held by {owner}: a game started now streams its state there"
            f"{' (the dwookit window keeps listening while it is open)' if holder and 'dwookit' in holder['name'].lower() else ''}. "
            f"{who}Use another port: __dwookit.bat sm-record --port {other}, and start the game with "
            f"-StateMonitorPort={other} (__dwookit.bat play <map> -- -StateMonitorPort={other}).")


def listen(port: int) -> socket.socket:
    """A listening socket on 127.0.0.1:<port> that no other process shares (SO_REUSEADDR on Windows would let two
    listeners bind the same port, and the game would reach either). Raises OSError when the port is taken."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        server.bind(("127.0.0.1", port))
        server.listen(4)
    except OSError:
        server.close()
        raise
    return server


def send(conn: socket.socket, message: dict) -> None:
    conn.sendall((json.dumps(message) + "\n").encode("utf-8"))


# ----------------------------------------------------------------------------------------------- record

def record(port: int, out: Path, seconds: float, wait: float, interval: float, engine: bool) -> int:
    try:
        server = listen(port)
    except OSError:
        print("[dwookit] sm-record: " + held_message(port, port_holder(port), ""), flush=True)
        return 3
    print(f"[dwookit] sm-record: listening on 127.0.0.1:{port}; start the game (__dwookit.bat play"
          f"{'' if port == DEFAULT_PORT else f' <map> -- -StateMonitorPort={port}'}). Waiting up to {wait:.0f} s.", flush=True)
    server.settimeout(max(wait, 0.1))
    try:
        conn, peer = server.accept()
    except socket.timeout:
        server.close()
        print(f"[dwookit] sm-record: no game connected within {wait:.0f} s. Is DwoStateMonitor in the game and the port the same?",
              flush=True)
        return 2
    except KeyboardInterrupt:
        server.close()
        return 2
    server.close()   # one game per recording; a second game would otherwise wait on this port
    print(f"[dwookit] sm-record: game connected from {peer[0]}:{peer[1]}; recording "
          f"{'until the game closes' if seconds <= 0 else f'{seconds:.0f} s'} (Ctrl+C stops) -> {out}", flush=True)
    send(conn, {"t": "auto", "on": True, "interval": interval, "engine": engine})
    out.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    sources: set[str] = set()
    hello = None
    bad = 0
    closed = False
    buffer = b""
    deadline = time.monotonic() + seconds if seconds > 0 else None
    conn.settimeout(0.2)
    with out.open("w", encoding="utf-8", newline="\n") as f:
        try:
            while not closed and (deadline is None or time.monotonic() < deadline):
                try:
                    chunk = conn.recv(65536)
                    if not chunk:
                        closed = True
                    buffer += chunk
                except socket.timeout:
                    pass
                except OSError:
                    closed = True
                while b"\n" in buffer:
                    raw, buffer = buffer.split(b"\n", 1)
                    if not raw.strip():
                        continue
                    try:
                        message = json.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, ValueError):
                        bad += 1
                        continue
                    if not isinstance(message, dict):
                        bad += 1
                        continue
                    kind = str(message.get("t", "?"))
                    counts[kind] = counts.get(kind, 0) + 1
                    if kind == "hello" and hello is None:
                        hello = message
                    if kind == "snap" and message.get("id"):
                        sources.add(str(message["id"]))
                    message["rt"] = time.time()
                    f.write(json.dumps(message, ensure_ascii=False) + "\n")
                f.flush()
        except KeyboardInterrupt:
            pass
    try:
        conn.close()
    except OSError:
        pass
    total = sum(counts.values())
    kinds = ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
    print(f"[dwookit] sm-record: {total} message(s) ({kinds or 'none'}), {len(sources)} source(s)"
          f"{f', {bad} unreadable' if bad else ''}{', the game closed the connection' if closed else ''}.", flush=True)
    if hello:
        print(f"[dwookit] sm-record: game {hello.get('project', '?')} world {hello.get('world', '?')} "
              f"netMode {hello.get('netMode', '?')} pid {hello.get('pid', '?')}", flush=True)
    print(f"[dwookit] sm-record: saved {out} (open it in the dwookit window: DwoStateMonitor > 녹화 열기)", flush=True)
    return 0


def default_out(folder: Path | None = None) -> Path:
    return (folder or Path.cwd()) / f"state-{datetime.now().strftime('%Y%m%d-%H%M%S')}.jsonl"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--port", type=int, default=DEFAULT_PORT)
    r.add_argument("--out", type=Path)
    r.add_argument("--dir", type=Path, help="folder for the default file name (state-<time>.jsonl)")
    r.add_argument("--seconds", type=float, default=30.0, help="record this long after the game connects; 0: until it closes")
    r.add_argument("--wait", type=float, default=120.0, help="give up when no game connects within this time")
    r.add_argument("--interval", type=float, default=0.25, help="auto-observe interval asked of the game (s)")
    r.add_argument("--engine", action="store_true", help="engine-declared properties too")
    h = sub.add_parser("holder")
    h.add_argument("--port", type=int, default=DEFAULT_PORT)
    h.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "holder":
        holder = port_holder(args.port)
        if args.json:
            print(json.dumps({"port": args.port, "holder": holder}))
        elif holder:
            print(f"{holder['name']} {holder['pid']}")
        return 0
    out = args.out or default_out(args.dir)
    return record(args.port, out, args.seconds, args.wait, args.interval, args.engine)


if __name__ == "__main__":
    sys.exit(main())
