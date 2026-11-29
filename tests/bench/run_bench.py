"""Blueprint analysis benchmark: the same questions answered by Claude Code (headless) under three conditions and
several models, repeated, graded by two other model runs, with tokens, cost and time taken from the client's own
report. Questions and answer key: bp_accuracy.json (the key was derived from the raw export before any run).

    none   the project without any dwookit process: Content (.uasset), Source, Config, the .uproject
    json   only the raw export, one <Name>.json per Blueprint
    md     'none' plus what dwookit leaves in a connected project: __dwookit/blueprints, context/AGENT.md,
           CLAUDE.local.md, __dwookit.bat (ctx queries)

    python run_bench.py prepare --project <connected project> [--work <dir>]
    python run_bench.py run     [--models haiku,sonnet,opus=<model id>] [--conditions none,json,md] [--reps 3] [--jobs 3]
    python run_bench.py grade   [--graders sonnet,opus]
    python run_bench.py report  [--out <file.md>]      every condition, every token column
    python run_bench.py summary [--out <file.md>]      the table for the report: 'none' against 'md', per model

The work folder (default %LOCALAPPDATA%\\dwookit\\bench) must be outside any repository: Claude Code reads CLAUDE.md
files of parent folders. Every run keeps its full event stream in <work>/runs/raw. 'run' and 'grade' skip what is
already done, so they can be stopped and started again. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = "Read,Grep,Glob,Bash,PowerShell"
RULES = ("Answer one question about the Unreal Engine project in the current folder. Read-only task: do not create "
         "or modify any file, and do not launch Unreal Editor or any engine tool. Use only files under the current "
         "folder.")
ABOUT = {
    "none": "Blueprints are the .uasset files under Content.",
    "json": "The folder holds raw exports of the project's Blueprints: one <Name>.json per Blueprint (every node, pin, "
            "default and link), in folders that mirror /Game.",
    "md": "The only command you may run from dwookit is the read-only query `.\\__dwookit.bat ctx ...` (PowerShell, "
          "in this folder); run no other dwookit command.",
}
REPLY = "Reply with the answer only: at most 8 lines, facts only, no preamble."
NOOP = "Reply with the single word OK. Do not use any tool."
# What the short names mean here. The client's own aliases follow its version, so the exact ids are fixed.
MODEL_IDS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
LOCK = threading.Lock()


def model_specs(text: str) -> list[tuple[str, str]]:
    """'haiku,opus=claude-opus-4-8' -> [(label, model id)]: a label alone takes its id from MODEL_IDS."""
    out = []
    for part in [p for p in text.split(",") if p]:
        label, _, mid = part.partition("=")
        out.append((label, mid or MODEL_IDS.get(label, label)))
    return out


def default_work() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "dwookit" / "bench"


def questions() -> list[dict]:
    doc = json.loads((HERE / "bp_accuracy.json").read_text(encoding="utf-8"))
    return doc["questions"] + doc["large"]["questions"]


def read_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def append(path: Path, row: dict):
    with LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------------------------------------ prepare

def copy_tree(src: Path, dst: Path, skip: tuple[str, ...] = ()):
    """Copies with file times kept: ctx compares the .uasset time with the export's stamp."""
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in skip]
        rel = Path(root).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for name in files:
            shutil.copy2(Path(root) / name, dst / rel / name)


def prepare(project: Path, work: Path) -> int:
    forge = project / "__dwookit"
    if not (forge / "blueprints" / "facts.json").exists():
        print(f"No Blueprint export in {project}. Run: __dwookit.bat bp export", file=sys.stderr)
        return 1
    if any((p / ".git").exists() or (p / "CLAUDE.md").exists() for p in [work, *work.parents]):
        print(f"{work} is inside a repository or under a CLAUDE.md: choose a folder outside.", file=sys.stderr)
        return 1
    for name in ("none", "json", "md"):
        shutil.rmtree(work / name, ignore_errors=True)
    for cond in ("none", "md"):
        for part in ("Content", "Config"):
            copy_tree(project / part, work / cond / part)
        # DwoNative is what DwoConvert wrote (C++ translated from Blueprints, notes): another tool's output.
        copy_tree(project / "Source", work / cond / "Source", skip=("DwoNative",))
        for up in project.glob("*.uproject"):
            shutil.copy2(up, work / cond / up.name)
    md = work / "md"
    for part in ("blueprints", "context"):
        copy_tree(forge / part, md / "__dwookit" / part)
    for name in ("home.txt", "state.json", "bp-track.txt", "agent.json"):
        if (forge / name).exists():
            shutil.copy2(forge / name, md / "__dwookit" / name)
    for name in ("__dwookit.bat", "CLAUDE.local.md"):
        shutil.copy2(project / name, md / name)
    if (project / ".github" / "instructions").exists():
        copy_tree(project / ".github" / "instructions", md / ".github" / "instructions")
    count = 0
    for stamp in (forge / "blueprints").rglob("*.stamp"):
        folder = stamp.parent
        src = folder / f"{folder.name}.json"
        if src.exists():
            target = work / "json" / folder.parent.relative_to(forge / "blueprints") / src.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            count += 1
    commit = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    export = json.loads((forge / "blueprints" / "export.json").read_text(encoding="utf-8-sig"))
    info = {"project": str(project), "dwookit": commit, "blueprints": count,
            "exportedAtUtc": export.get("exportedAtUtc"), "engine": export.get("engineVersion")}
    (work / "prepared.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"prepared {work}: {count} Blueprint(s), dwookit {commit}")
    return 0


# ------------------------------------------------------------------------------------------------ run

def claude(prompt: str, model: str, cwd: Path, tools: str, timeout: int, budget: float) -> tuple[list[dict], str]:
    """One headless Claude Code run. Returns its events and '' or why it did not finish."""
    exe = shutil.which("claude")
    if not exe:
        raise SystemExit("claude (Claude Code) is not on PATH")
    cmd = [exe, "-p", "--model", model, "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
           "--no-session-persistence", "--max-budget-usd", str(budget), "--tools", tools]
    if tools:
        cmd += ["--allowedTools", tools]
    events: list[dict] = []
    got_result = threading.Event()
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as err:
        proc = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                text=True, encoding="utf-8", errors="replace")

        def read():
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                events.append(event)
                if event.get("type") == "result":
                    got_result.set()
            got_result.set()

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        proc.stdin.write(prompt)
        proc.stdin.close()
        in_time = got_result.wait(timeout)
        # The client can stay alive long after its result (a tool's child process holds it): the result is what
        # counts, so whatever is left is stopped a moment later.
        try:
            proc.wait(timeout=15 if in_time else 0.1)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.kill()
        reader.join(10)
        err.seek(0)
        err_text = err.read()
    has_result = any(e.get("type") == "result" for e in events)
    why = ""
    if not has_result:
        why = f"timeout after {timeout}s" if not in_time else f"no result (exit {proc.returncode}): {err_text.strip()[-300:]}"
    return events, why


def summarize(events: list[dict]) -> dict:
    tools: list[str] = []
    for e in events:
        if e.get("type") == "assistant":
            for block in (e.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tools.append(block.get("name", "?"))
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    usage = result.get("usage") or {}
    return {
        "answer": result.get("result") or "",
        "subtype": result.get("subtype"), "isError": bool(result.get("is_error")),
        "wallMs": result.get("duration_ms"), "apiMs": result.get("duration_api_ms"), "turns": result.get("num_turns"),
        "costUsd": result.get("total_cost_usd"),
        "input": usage.get("input_tokens", 0), "cacheWrite": usage.get("cache_creation_input_tokens", 0),
        "cacheRead": usage.get("cache_read_input_tokens", 0), "output": usage.get("output_tokens", 0),
        "models": sorted((result.get("modelUsage") or {}).keys()),
        "toolCalls": len(tools), "tools": {t: tools.count(t) for t in sorted(set(tools))},
    }


def run(work: Path, models: list[tuple[str, str]], conditions: list[str], reps: int, jobs: int, only: list[str],
        timeout: int, budget: float, seed: int) -> int:
    runs = work / "runs"
    (runs / "raw").mkdir(parents=True, exist_ok=True)
    results = runs / "results.jsonl"
    done = {r["cell"] for r in read_lines(results) if not r.get("failed")}
    qs = {q["id"]: q for q in questions()}
    ids = [i for i in ["noop", *qs] if not only or i in only]
    model_id = dict(models)
    cells = [(m, c, i, r) for m, _ in models for c in conditions for i in ids for r in range(1, reps + 1)]
    cells = [x for x in cells if "-".join(map(str, x)) not in done]
    random.Random(seed).shuffle(cells)       # conditions and models interleaved: no order or time-of-day effect
    print(f"{len(cells)} run(s) to do, {len(done)} done, {jobs} at a time", flush=True)

    def one(cell):
        model, cond, qid, rep = cell
        name = "-".join(map(str, cell))
        prompt = NOOP if qid == "noop" else f"{RULES} {ABOUT[cond]}\n\nQuestion: {qs[qid]['question']}\n\n{REPLY}"
        started = time.time()
        events, why = claude(prompt, model_id[model], work / cond, TOOLS, timeout, budget)
        (runs / "raw" / f"{name}.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events), encoding="utf-8")
        row = {"cell": name, "model": model, "condition": cond, "question": qid, "rep": rep,
               "seconds": round(time.time() - started, 1), **summarize(events)}
        if why:
            row["stopped"] = why
        if why.startswith("no result") or (row["isError"] and not row["models"]):
            row["failed"] = True             # the client did not run (not signed in, rate limit ...): tried again next time
            why = why or row["answer"][:80]
        append(results, row)
        print(f"  {name}: {row['seconds']}s, {row['toolCalls']} tool call(s){' - ' + why if why else ''}", flush=True)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(one, cells))
    return 0


# ------------------------------------------------------------------------------------------------ grade

GRADE = """You grade an answer against an answer key. Judge only what the answer says.

Question:
{question}

Key items (each is one fact):
{items}

Answer to grade:
<answer>
{answer}
</answer>

For each key item decide true or false:
- true: the answer states that fact, specifically and correctly, as its answer. Hedging words ("likely", "inferred") do
  not matter when the fact itself is stated.
- false: the answer does not state it, says it could not determine or verify it, gives only part of it, or contradicts it.
An item that names several things (two components, two events, a condition with two parts) needs all of them.

Reply with one JSON array of {n} booleans, in key order, and nothing else."""


def grade(work: Path, graders: list[tuple[str, str]]) -> int:
    runs = work / "runs"
    grades = runs / "grades.jsonl"
    done = {(g["cell"], g["grader"]) for g in read_lines(grades)}
    qs = {q["id"]: q for q in questions()}
    empty = work / "grader"
    empty.mkdir(exist_ok=True)
    grader_id = dict(graders)
    todo = [(r, g) for r in read_lines(runs / "results.jsonl") for g, _ in graders
            if r["question"] in qs and not r.get("failed") and (r["cell"], g) not in done]
    print(f"{len(todo)} grading(s) to do", flush=True)

    def one(item):
        row, grader = item
        key = qs[row["question"]]["key"]
        if not row["answer"].strip():
            append(grades, {"cell": row["cell"], "grader": grader, "items": [False] * len(key), "note": "no answer"})
            return
        prompt = GRADE.format(question=qs[row["question"]]["question"], n=len(key), answer=row["answer"],
                              items="\n".join(f"{i + 1}. {k}" for i, k in enumerate(key)))
        for _ in range(2):
            events, why = claude(prompt, grader_id[grader], empty, "", 300, 1.0)
            text = summarize(events)["answer"]
            try:
                items = json.loads(text[text.index("["):text.rindex("]") + 1])
            except ValueError:
                continue
            if len(items) == len(key) and all(isinstance(i, bool) for i in items):
                append(grades, {"cell": row["cell"], "grader": grader, "items": items})
                return
        print(f"  {row['cell']} / {grader}: no usable grade ({why})", flush=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, todo))
    return 0


# ------------------------------------------------------------------------------------------------ report

def final_items(work: Path) -> tuple[dict[str, list[bool]], dict]:
    """Per run: an item counts when every grader says true. adjudicated.json ({cell: [bool, ...]}) overrides."""
    by: dict[str, dict[str, list[bool]]] = {}
    for g in read_lines(work / "runs" / "grades.jsonl"):
        by.setdefault(g["cell"], {})[g["grader"]] = g["items"]
    fixed_path = work / "runs" / "adjudicated.json"
    fixed = json.loads(fixed_path.read_text(encoding="utf-8")) if fixed_path.exists() else {}
    out, items, agree, disputed = {}, 0, 0, []
    for cell, per in by.items():
        lists = list(per.values())
        n = len(lists[0])
        if len(lists) > 1:
            for i in range(n):
                items += 1
                if len({l[i] for l in lists}) == 1:
                    agree += 1
                else:
                    disputed.append(f"{cell}#{i + 1}")
        out[cell] = fixed.get(cell) or [all(l[i] for l in lists) for i in range(n)]
    return out, {"items": items, "agree": agree, "disputed": disputed, "adjudicated": len(fixed)}


def finished_rows(work: Path) -> list[dict]:
    """The latest row of every run. A run stopped by the time limit has no report from the client: its time is
    the limit and its tokens are added up from the messages in its event stream (cost stays unknown)."""
    rows = list({r["cell"]: r for r in read_lines(work / "runs" / "results.jsonl") if not r.get("failed")}.values())
    for r in rows:
        if r.get("wallMs") is not None:
            r.pop("stopped", None)       # the client had reported its result and only failed to exit in time
            continue
        r["wallMs"] = r["apiMs"] = r["seconds"] * 1000
        last: dict[str, dict] = {}
        raw = work / "runs" / "raw" / f"{r['cell']}.jsonl"
        for e in read_lines(raw) if raw.exists() else []:
            message = e.get("message") or {}
            if e.get("type") == "assistant" and message.get("usage"):
                last[message.get("id") or str(len(last))] = message["usage"]
        for field, key in (("input", "input_tokens"), ("cacheWrite", "cache_creation_input_tokens"),
                           ("cacheRead", "cache_read_input_tokens"), ("output", "output_tokens")):
            r[field] = sum(u.get(key) or 0 for u in last.values())
        r["costUsd"] = None
    return rows


def mean(values) -> float:
    values = [v for v in values if v is not None]
    return statistics.mean(values) if values else 0.0


def report(work: Path, out: Path | None) -> int:
    rows = finished_rows(work)
    items, agreement = final_items(work)
    qs = {q["id"]: q for q in questions()}
    large = {q["id"] for q in json.loads((HERE / "bp_accuracy.json").read_text(encoding="utf-8"))["large"]["questions"]}
    order = ["haiku", "sonnet", "opus"]
    models = sorted({r["model"] for r in rows}, key=lambda m: (order.index(m) if m in order else len(order), m))
    conds = [c for c in ("none", "json", "md") if any(r["condition"] == c for r in rows)]
    noop = {(m, c): mean(r["input"] + r["cacheWrite"] + r["cacheRead"] + r["output"] for r in rows
                         if r["model"] == m and r["condition"] == c and r["question"] == "noop") for m in models for c in conds}
    lines = []

    def table(title: str, keep):
        lines.append(f"### {title}\n")
        lines.append("| model | condition | runs | accuracy (mean of reps) | per rep | wall s | API s | tool calls | tokens: new input | cache write | cache read | output | total | total - idle run | cost $ | stopped |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for m in models:
            for c in conds:
                sel = [r for r in rows if r["model"] == m and r["condition"] == c and r["question"] in qs and keep(r)]
                if not sel:
                    continue
                reps = sorted({r["rep"] for r in sel})
                acc = []
                for rep in reps:
                    got = total = 0
                    for r in sel:
                        if r["rep"] == rep:
                            marks = items.get(r["cell"])
                            total += len(qs[r["question"]]["key"])
                            got += sum(marks) if marks else 0
                    acc.append(100 * got / total if total else 0)
                tot = [r["input"] + r["cacheWrite"] + r["cacheRead"] + r["output"] for r in sel]
                sd = f" ± {statistics.pstdev(acc):.1f}" if len(acc) > 1 else ""
                lines.append(
                    f"| {m} | {c} | {len(sel)} | {mean(acc):.1f}%{sd} | {' / '.join(f'{a:.0f}' for a in acc)} | "
                    f"{mean(r['wallMs'] for r in sel) / 1000:.1f} | {mean(r['apiMs'] for r in sel) / 1000:.1f} | "
                    f"{mean(r['toolCalls'] for r in sel):.1f} | {mean(r['input'] for r in sel):,.0f} | "
                    f"{mean(r['cacheWrite'] for r in sel):,.0f} | {mean(r['cacheRead'] for r in sel):,.0f} | "
                    f"{mean(r['output'] for r in sel):,.0f} | {mean(tot):,.0f} | {mean(tot) - noop.get((m, c), 0):,.0f} | "
                    f"{mean(r['costUsd'] for r in sel):.3f} | {sum(1 for r in sel if r.get('stopped') or r.get('isError'))} |")
        lines.append("")

    table("All 14 questions", lambda r: True)
    table("Small Blueprints (Q1-Q8)", lambda r: r["question"] not in large)
    table("Large Blueprint (S1-S6)", lambda r: r["question"] in large)
    graded = sum(1 for r in rows if r["question"] in qs and r["cell"] in items)
    lines.append(f"Graded runs: {graded} of {sum(1 for r in rows if r['question'] in qs)}. Graders agreed on "
                 f"{agreement['agree']} of {agreement['items']} key items"
                 + (f" ({100 * agreement['agree'] / agreement['items']:.1f}%)" if agreement["items"] else "")
                 + f"; {len(agreement['disputed'])} disputed (counted as not met unless adjudicated; "
                 f"{agreement['adjudicated']} run(s) adjudicated).")
    ids = sorted({i for r in rows for i in r.get("models") or []})
    lines.append("Models that answered: " + ", ".join(ids))
    lines.append("Idle run (the client answering 'OK' with no tool call), total tokens: "
                 + ", ".join(f"{m}/{c} {v:,.0f}" for (m, c), v in noop.items() if v))
    text = "\n".join(lines)
    if out:
        out.write_text(text + "\n", encoding="utf-8")
    print(text)
    if agreement["disputed"]:
        (work / "runs" / "disputed.json").write_text(json.dumps(agreement["disputed"], indent=1), encoding="utf-8")
    return 0


NAMES = {"none": "일반 추론", "md": "최적화된 추론"}


def pretty(model_id: str) -> str:
    """'claude-haiku-5-5' -> 'Haiku 5.5'."""
    parts = model_id.replace("claude-", "").split("-")
    return parts[0].capitalize() + (" " + ".".join(parts[1:3]) if len(parts) > 2 else "")


def subject(work: Path, rows: list[dict]) -> dict:
    """What the numbers were measured on, for the table titles."""
    doc = json.loads((HERE / "bp_accuracy.json").read_text(encoding="utf-8"))
    info = json.loads((work / "prepared.json").read_text(encoding="utf-8")) if (work / "prepared.json").exists() else {}
    names = []
    for q in doc["questions"] + doc["large"]["questions"]:
        name = q.get("blueprint") or "BP_StrategyPlayerController"
        if name.startswith("BP_") or name.startswith("ABP_") or name.startswith("UI_"):
            if name not in names:
                names.append(name)
    asked = [r for r in rows if r["question"] != "noop"]
    stamps = sorted(f.stat().st_mtime for f in (work / "runs" / "raw").glob("*.jsonl"))
    day = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
    return {
        "project": Path(info.get("project", "")).name and next(iter(Path(info["project"]).glob("*.uproject")), Path("project")).stem,
        "engine": (info.get("engine") or "").split("-")[0], "tracked": info.get("blueprints"), "dwookit": info.get("dwookit"),
        "blueprints": names, "questions": len({r["question"] for r in asked}), "keyItems": sum(len(q["key"]) for q in doc["questions"] + doc["large"]["questions"]),
        "reps": max((r["rep"] for r in asked), default=0), "runs": len(asked),
        "when": f"{day(stamps[0])} ~ {day(stamps[-1])}" if stamps else "",
    }


def summary(work: Path, out: Path | None) -> int:
    """The table for the report: per model, plain analysis ('none') against the dwookit process ('md': pseudocode
    first, the JSON beside it for one exact detail, ctx queries, AGENT.md). The JSON-only runs are an ablation and
    stay in 'report'."""
    rows = finished_rows(work)
    items, agreement = final_items(work)
    qs = {q["id"]: q for q in questions()}
    order = ["haiku", "sonnet", "opus"]
    models = sorted({r["model"] for r in rows}, key=lambda m: (order.index(m) if m in order else len(order), m))
    total = lambda r: r["input"] + r["cacheWrite"] + r["cacheRead"] + r["output"]
    sub = subject(work, [r for r in rows if r["condition"] in NAMES])
    what = f"블루프린트 분석 질문 {sub['questions']}문항"
    lines = [f"### 표 1. {what}의 모델별 정확도, 평균 시간, 소모 토큰 (일반 추론과 최적화된 추론)", "",
             f"- 측정 대상: 블루프린트 {len(sub['blueprints'])}개 ({', '.join(sub['blueprints'])})",
             f"- 측정 방법: 질문 {sub['questions']}문항(정답 항목 {sub['keyItems']}개)을 모델과 추론 방식마다 {sub['reps']}회 반복",
             f"- 측정 일자: {sub['when'][:10]}", "",
             "| 모델 | 추론 방식 | 정확도 | 평균 시간 | 평균 소모 토큰 |", "|---|---|---|---|---|"]
    change = [f"### 표 2. {what}의 모델별 개선 폭 (일반 추론 대비 최적화된 추론)", "",
              "| 모델 | 정확도 | 평균 시간 | 평균 소모 토큰 |", "|---|---|---|---|"]
    cut = 0
    for m in models:
        stat = {}
        for c in ("none", "md"):
            sel = [r for r in rows if r["model"] == m and r["condition"] == c and r["question"] in qs]
            if not sel:
                continue
            idle = mean(total(r) for r in rows if r["model"] == m and r["condition"] == c and r["question"] == "noop")
            acc = []
            for rep_ in sorted({r["rep"] for r in sel}):
                one = [r for r in sel if r["rep"] == rep_ and r["cell"] in items]
                if one:
                    acc.append(100 * sum(sum(items[r["cell"]]) for r in one) / sum(len(qs[r["question"]]["key"]) for r in one))
            name = pretty(next((i for r in sel for i in r.get("models") or []), m))
            st = stat[c] = {"acc": mean(acc) if acc else None, "sec": mean(r["wallMs"] for r in sel) / 1000,
                            "tok": mean(total(r) for r in sel), "net": mean(total(r) for r in sel) - idle,
                            "usd": mean(r["costUsd"] for r in sel)}
            acc_text = "채점 전" if st["acc"] is None else f"{st['acc']:.1f}%" + (f" ± {statistics.pstdev(acc):.1f}" if len(acc) > 1 else "")
            lines.append(f"| {name} | {NAMES[c]} | {acc_text} | {st['sec']:.1f}초 | {st['tok']:,.0f} |")
            cut += sum(1 for r in sel if r.get("stopped"))
        if len(stat) == 2:
            a, b = stat["none"], stat["md"]
            pct = lambda k: f"{100 * (b[k] / a[k] - 1):+.0f}%" if a[k] else "-"
            gain = "채점 전" if a["acc"] is None or b["acc"] is None else f"{b['acc'] - a['acc']:+.1f}%p"
            change.append(f"| {name} | {gain} | {pct('sec')} | {pct('tok')} |")
    text = "\n".join(lines) + "\n\n" + "\n".join(change)
    if agreement["items"]:
        text += (f"\n\n채점자 일치: 정답 항목 {agreement['items']}개 중 {agreement['agree']}개 "
                 f"({100 * agreement['agree'] / agreement['items']:.1f}%), 엇갈림 {len(agreement['disputed'])}개.")
    if out:
        out.write_text(text + "\n", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "run", "grade", "report", "summary"])
    ap.add_argument("--work", type=Path, default=default_work())
    ap.add_argument("--project", type=Path)
    ap.add_argument("--models", default="haiku,sonnet,opus")
    ap.add_argument("--conditions", default="none,json,md")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--only", default="", help="question ids (Q1,S2,noop) to run")
    ap.add_argument("--timeout", type=int, default=1200, help="seconds per run")
    ap.add_argument("--budget", type=float, default=5.0, help="USD per run (the client stops the run above it)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--graders", default="sonnet,opus")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if a.command == "prepare":
        if not a.project:
            ap.error("prepare needs --project")
        return prepare(a.project.resolve(), a.work)
    if a.command == "run":
        return run(a.work, model_specs(a.models), a.conditions.split(","), a.reps, a.jobs,
                   [x for x in a.only.split(",") if x], a.timeout, a.budget, a.seed)
    if a.command == "grade":
        return grade(a.work, model_specs(a.graders))
    if a.command == "summary":
        return summary(a.work, a.out)
    return report(a.work, a.out)


if __name__ == "__main__":
    sys.exit(main())
