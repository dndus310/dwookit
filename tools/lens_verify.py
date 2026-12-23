"""dwookit DwoLens verify (ST-3) and logs (ST-4) lines: turn wrapped tool outputs into one verdict and report.

    python lens_verify.py verify --run <run dir> [--baseline <previous logs.json>]
    python lens_verify.py logs   --run <run dir> --files <log files...> [--crashes <dir>] [--baseline <json>]
    python lens_verify.py filters --project <dir> --out <json> [--no-auto] --filters <filter...>

verify expects in <run dir>: compile.log, datavalidation.log, automation.log, automation/index.json (any may be missing),
automation-filters.json (written by 'filters': the filters V3 ran with and the project's own tests found),
automation-render.txt ('nullrhi' or 'window': how V3 ran, from verify.nullrhi).
"""
from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lens_logs  # noqa: E402
from lens_analyze import REPORT_CSS  # noqa: E402

ORDER = {"fail": 0, "warn": 1, "info": 2, "pass": 3}
RENDER_LABEL = {"nullrhi": "렌더링 없이 실행 (-nullrhi)", "window": "렌더링하며 실행 (에디터 창)"}


def worst(verdicts: list[str]) -> str:
    present = [v for v in verdicts if v in ORDER and v != "info"]
    return min(present, key=lambda v: ORDER[v]) if present else "pass"


def parse_automation(folder: Path) -> dict | None:
    index = folder / "index.json"
    if not index.exists():
        return None
    data = json.loads(index.read_text(encoding="utf-8-sig"))
    tests = []
    for t in data.get("tests", []):
        errors = [e["event"]["message"] for e in t.get("entries", []) if e.get("event", {}).get("type") == "Error"]
        warnings = [e["event"]["message"] for e in t.get("entries", []) if e.get("event", {}).get("type") == "Warning"]
        tests.append({"name": t.get("fullTestPath") or t.get("testDisplayName"), "state": t.get("state"),
                      "errors": errors[:10], "warnings": warnings[:10]})
    summary = {k: data.get(k, 0) for k in ("succeeded", "succeededWithWarnings", "failed", "notRun")}
    return {"summary": summary, "tests": tests}


_STARTED = re.compile(r"LogAutomationController: \w+: Test Started\. Name=\{[^}]*\} Path=\{([^}]*)\}")
_COMPLETED = re.compile(r"LogAutomationController: \w+: Test Completed\. Result=\{(\w+)\} Name=\{[^}]*\} Path=\{([^}]*)\}")
_CRASH = re.compile(r"(Assertion failed: .*?|Unhandled Exception: .*?|Ensure condition failed: .*?|Fatal error: .*?)\s*(?:\[File:|$)")
_LOG_ERROR = re.compile(r"\]\[\s*\d+\](?:PIE|LogScript|Log\w+): Error: (.*)")


def parse_automation_log(log: Path) -> dict | None:
    """The editor stopped before writing index.json (a crash mid-run): what automation.log still tells, the tests
    that finished, the one it stopped in and the crash line. None when the log shows neither tests nor a crash."""
    if not log.exists():
        return None
    tests, current, errors, crash = [], None, [], None
    in_crash = False
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if (m := _STARTED.search(line)):
            current, errors = m.group(1), []
            continue
        if (m := _COMPLETED.search(line)):
            state = {"Success": "Success", "Fail": "Fail"}.get(m.group(1), m.group(1))
            tests.append({"name": m.group(2), "state": state, "errors": errors[:10] if state != "Success" else [], "warnings": []})
            current, errors = None, []
            continue
        if "=== Critical error: ===" in line:
            in_crash = True
            continue
        if in_crash and crash is None and (m := _CRASH.search(line.split("Error: ", 1)[-1])):
            crash = m.group(1).strip()
            continue
        if current and (m := _LOG_ERROR.search(line)) and "Test Completed" not in line:
            errors.append(m.group(1).strip())
    if crash and current:
        tests.append({"name": current, "state": "Fail", "errors": [f"에디터가 이 테스트 도중 멈춤: {crash}"] + errors[:9], "warnings": []})
    if not tests and not crash:
        return None
    summary = {"succeeded": sum(t["state"] == "Success" for t in tests), "succeededWithWarnings": 0,
               "failed": sum(t["state"] == "Fail" for t in tests), "notRun": 0}
    return {"summary": summary, "tests": tests, "crash": crash, "crashedIn": current if crash else None, "fromLog": True}


def verify(run: Path, baseline: dict | None) -> dict:
    steps = []
    for step_id, name, log_name in (("V1", "Blueprint 전체 컴파일", "compile.log"),
                                    ("V2", "에셋 데이터 검증", "datavalidation.log")):
        log = run / log_name
        if not log.exists():
            steps.append({"id": step_id, "name": name, "verdict": "skip", "summary": None})
            continue
        s = lens_logs.run([log], None, set(), baseline)
        steps.append({"id": step_id, "name": name, "verdict": lens_logs.verdict_of(s, warn_on_new=False), "summary": s})

    automation = parse_automation(run / "automation")
    filters = None
    if (run / "automation-filters.json").exists():
        filters = json.loads((run / "automation-filters.json").read_text(encoding="utf-8-sig"))
        filters.pop("tests", None)
    partial = parse_automation_log(run / "automation.log") if automation is None else None
    if partial is not None:
        # No report, but the log shows how far it got: keep the finished tests and say where the editor stopped.
        s = partial["summary"]
        where = f" · 멈춘 테스트 {partial['crashedIn']}" if partial.get("crashedIn") else (" · 첫 테스트 전에 멈춤" if not partial["tests"] else "")
        note = (f"에디터가 끝까지 실행되지 않아 index.json 없음 · 로그에서 끝난 테스트 {len(partial['tests']) - bool(partial.get('crashedIn'))}개를 읽음{where}"
                + (f" · {partial['crash']}" if partial.get("crash") else ""))
        steps.append({"id": "V3", "name": "자동화 테스트", "verdict": "fail", "automation": partial, "note": note})
    elif automation is None:
        verdict = "skip" if not (run / "automation.log").exists() else "fail"
        steps.append({"id": "V3", "name": "자동화 테스트", "verdict": verdict, "automation": None,
                      "note": "index.json 없음" if verdict == "fail" else "실행 안 함"})
    else:
        s = automation["summary"]
        total = sum(s.values())
        verdict = "fail" if s["failed"] else ("warn" if s["succeededWithWarnings"] else ("info" if total == 0 else "pass"))
        steps.append({"id": "V3", "name": "자동화 테스트", "verdict": verdict, "automation": automation,
                      "note": "필터와 일치하는 테스트 없음" if total == 0 else ""})
    render_file = run / "automation-render.txt"
    if render_file.exists():
        v3 = steps[-1]
        v3["render"] = render_file.read_text(encoding="utf-8-sig").strip() or "nullrhi"
        # Under -nullrhi the engine creates no Niagara component and draws nothing, so a test that uses one fails
        # with "Accessed None": point at the setting rather than leave it looking like a project bug.
        if v3["render"] == "nullrhi" and v3["verdict"] == "fail" and v3.get("automation"):
            v3["note"] = (v3.get("note") + " · " if v3.get("note") else "") + \
                "렌더링 없이 실행했습니다. 이펙트나 화면이 필요한 테스트라면 verify.nullrhi를 false로 두고 다시 실행하세요"
    if filters is not None:
        v3 = steps[-1]
        v3["filters"] = filters["filters"]
        v3["discoveredTests"] = filters["discovered"]
        v3["addedFilters"] = filters["added"]
        v3["unmatchedTests"] = filters["unmatched"]
        if filters["unmatched"]:
            v3["note"] = (v3.get("note") + " · " if v3.get("note") else "") + f"필터에 없는 프로젝트 테스트 {len(filters['unmatched'])}개는 실행 안 함"
    final = worst([s["verdict"] for s in steps if s["verdict"] != "skip"])
    result = {"schema": "lens.verify/0.1", "verdict": final, "steps": steps}
    if filters is not None:
        result["automationFilters"] = filters["filters"]
        result["discoveredTests"] = filters["discovered"]
    return result


# --------------------------------------------------------------------------- the project's own automation tests
# verify ran only the configured filters (default "Project."), so a project whose tests are named "GeoSync50.*" passed
# without running one of them. The test names are read from the project's C++ source; each name's first part
# ("GeoSync50.") becomes a filter unless the configured ones already cover it (verify.autoProjectTests).

TEST_MACRO = re.compile(r'\b(?:IMPLEMENT_(?:CUSTOM_)?(?:SIMPLE|COMPLEX)_AUTOMATION_TEST|BEGIN_DEFINE_SPEC|DEFINE_SPEC)\s*\('
                        r'[^;()"]*?(?:TEXT\s*\(\s*)?"([^"\n]+)"')
COMMENTS = re.compile(r'/\*.*?\*/|//[^\n]*', re.S)
SOURCE_SUFFIXES = {".cpp", ".h", ".hpp", ".inl", ".cc"}
SKIP_DIRS = {"Intermediate", "Binaries", "ThirdParty", "Saved", "DerivedDataCache"}
MANAGED_MARKERS = (".dwookit-managed", ".dwo-forge-managed", ".dwo-lens-managed")


def _git_ignored(project: Path, paths: list[Path]) -> set[Path]:
    """The paths git ignores (third-party plugins usually are). Empty when there is no git or it fails."""
    if not paths:
        return set()
    try:
        r = subprocess.run(["git", "-C", str(project), "check-ignore", "--stdin"], input="\n".join(str(p) for p in paths),
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return set()
    ignored = {Path(line.strip()).resolve() for line in r.stdout.splitlines() if line.strip()}
    return {p for p in paths if p.resolve() in ignored}


def _third_party(uplugin: Path) -> str:
    """Why a plugin is not the project's own: dwookit installed it, or it came from the Marketplace / Fab."""
    folder = uplugin.parent
    if folder.name.startswith("__") or any((folder / m).exists() for m in MANAGED_MARKERS):
        return "dwookit"
    try:
        doc = json.loads(uplugin.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return ""
    if doc.get("MarketplaceURL") or doc.get("FabURL") or doc.get("Installed"):
        return "marketplace"
    return ""


def source_roots(project: Path) -> tuple[list[Path], list[dict]]:
    """Source\\ and the Source\\ of the project's own plugins; the plugins left out with the reason."""
    roots = [project / "Source"] if (project / "Source").is_dir() else []
    skipped, own = [], []
    plugins = project / "Plugins"
    if plugins.is_dir():
        for uplugin in sorted(plugins.rglob("*.uplugin")):
            if any(part in SKIP_DIRS for part in uplugin.relative_to(plugins).parts):
                continue
            reason = _third_party(uplugin)
            rel = uplugin.parent.relative_to(project).as_posix()
            if reason:
                skipped.append({"plugin": rel, "reason": reason})
            elif (uplugin.parent / "Source").is_dir():
                own.append(uplugin.parent)
    ignored = _git_ignored(project, own)
    for folder in own:
        if folder in ignored:
            skipped.append({"plugin": folder.relative_to(project).as_posix(), "reason": "git-ignored"})
        else:
            roots.append(folder / "Source")
    return roots, skipped


def project_tests(project: Path) -> tuple[list[dict], list[dict]]:
    """[{name, file, root}] for every automation test declared in the project's own C++ source."""
    tests, seen = [], set()
    roots, skipped = source_roots(project)
    for root in roots:
        for f in sorted(root.rglob("*")):
            if f.suffix.lower() not in SOURCE_SUFFIXES or not f.is_file():
                continue
            if any(part in SKIP_DIRS for part in f.relative_to(root).parts):
                continue
            try:
                text = COMMENTS.sub("", f.read_text(encoding="utf-8-sig", errors="replace"))
            except OSError:
                continue
            for m in TEST_MACRO.finditer(text):
                name = m.group(1).strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                rel = f.relative_to(project)
                # where it came from: Source/<Module> or Plugins/.../<Plugin>
                where = rel.parts[:2] if rel.parts[0] == "Source" else root.parent.relative_to(project).parts
                tests.append({"name": name, "file": rel.as_posix(), "root": "/".join(where)})
    return tests, skipped


def filter_matches(flt: str, name: str) -> bool:
    """Automation RunTests: a filter matches a test whose full name contains it (no spaces, any case);
    ^ anchors it at the start, $ at the end."""
    f = flt.replace(" ", "").lower()
    n = name.replace(" ", "").lower()
    if not f:
        return False
    start, end = f.startswith("^"), f.endswith("$")
    f = f.strip("^$")
    if start and end:
        return n == f
    if start:
        return n.startswith(f)
    if end:
        return n.endswith(f)
    return f in n


def test_prefix(name: str) -> str:
    """The name's first part with its dot: GeoSync50.Mgrs.Utm -> GeoSync50."""
    return name[:name.index(".") + 1] if "." in name else name


def automation_filters(project: Path, configured: list[str], auto: bool = True) -> dict:
    filters = list(dict.fromkeys(f for f in configured if f))
    tests, skipped = project_tests(project)
    added = []
    if auto:
        by_prefix: dict[str, list[dict]] = {}
        for t in tests:
            by_prefix.setdefault(test_prefix(t["name"]), []).append(t)
        for prefix, group in by_prefix.items():
            if all(any(filter_matches(f, t["name"]) for f in filters) for t in group):
                continue
            filters.append(prefix)
            added.append({"filter": prefix, "tests": len(group), "from": sorted({t["root"] for t in group}),
                          "example": group[0]["name"]})
    unmatched = [t["name"] for t in tests if not any(filter_matches(f, t["name"]) for f in filters)]
    return {"schema": "lens.verify-filters/1", "auto": auto, "configured": list(dict.fromkeys(f for f in configured if f)),
            "filters": filters, "discovered": len(tests), "added": added, "unmatched": unmatched,
            "skippedPlugins": skipped, "tests": tests}


def print_filters(doc: dict) -> None:
    for a in doc["added"]:
        print(f"[dwookit] verify: the project's own tests: added filter '{a['filter']}' ({a['tests']} test(s) in "
              f"{', '.join(a['from'])}, e.g. {a['example']})")
    if doc["discovered"] and not doc["added"] and not doc["unmatched"]:
        print(f"[dwookit] verify: the project's own tests: {doc['discovered']} found, all covered by the filters")
    if doc["unmatched"]:
        names = doc["unmatched"]
        why = "verify.autoProjectTests is off" if not doc["auto"] else "not covered"
        print(f"[dwookit] verify: WARNING {len(names)} test(s) of the project match no filter and will not run ({why}): "
              + ", ".join(names[:15]) + (f", ... {len(names) - 15} more" if len(names) > 15 else ""))
        if not doc["auto"]:
            print("[dwookit] verify: add their prefixes to verify.automationFilters in __dwookit\\config.json, "
                  "or set verify.autoProjectTests to true")


# --------------------------------------------------------------------------- html

def log_groups_html(summary: dict, limit: int = 40) -> str:
    esc = html.escape
    rows = []
    for g in summary["groups"][:limit]:
        sev = {"Fatal": "fail", "Error": "fail", "Warning": "warn"}[g["severity"]]
        new = " <span class='badge info'>new</span>" if g.get("new") else ""
        detail = f"<details><summary>스택</summary><code>{'<br>'.join(esc(d) for d in g['detail'])}</code></details>" if g["detail"] else ""
        rows.append(f"<tr><td><span class='badge {sev}'>{g['severity']}</span>{new}</td><td>{g['count']}</td>"
                    f"<td><code>{esc(g['category'])}</code></td><td>{esc(g['sample'][:300])}{detail}"
                    f"<div class='meta'>{esc(', '.join(g['where']))}</div></td></tr>")
    crashes = "".join(f"<tr><td><span class='badge {'fail' if c.get('new', True) else 'warn'}'>crash</span>{" <span class='badge info'>new</span>" if c.get('new', True) else ''}</td><td>1</td><td><code>{esc(c['folder'])}</code></td>"
                      f"<td>{esc(c['error'])}<details><summary>콜스택</summary><code>{'<br>'.join(esc(l) for l in c['callstack'])}</code></details></td></tr>"
                      for c in summary.get("crashes", []))
    body = crashes + "".join(rows)
    return ("<div class='scroll'><table><thead><tr><th>심각도</th><th>횟수</th><th>카테고리</th><th>내용</th></tr></thead>"
            f"<tbody>{body or '<tr><td colspan=4>오류·경고 없음</td></tr>'}</tbody></table></div>")


def page(title: str, verdict: str, run_id: str, body: str) -> str:
    esc = html.escape
    return (f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><style>{REPORT_CSS}</style></head><body><main>"
            f"<section><div class='meta'>{esc(run_id)}</div><h1>{esc(title)} <span class='badge {verdict}'>{verdict}</span></h1></section>"
            f"{body}</main></body></html>")


def render_verify(result: dict, run_id: str) -> str:
    esc = html.escape
    parts = []
    for step in result["steps"]:
        head = f"<section><h2>{esc(step['id'])} {esc(step['name'])} <span class='badge {step['verdict'] if step['verdict'] != 'skip' else 'info'}'>{step['verdict']}</span></h2>"
        if step.get("summary"):
            c = step["summary"]["counts"]
            parts.append(head + f"<p class='meta'>Error {c['Error']} · Warning {c['Warning']} · Fatal {c['Fatal']}</p>"
                         + log_groups_html(step["summary"]) + "</section>")
        elif step.get("automation"):
            a = step["automation"]
            s = a["summary"]
            rows = "".join(
                f"<tr><td><code>{esc(t['name'] or '')}</code></td><td><span class='badge {'pass' if t['state'] == 'Success' else 'fail'}'>{esc(t['state'] or '')}</span></td>"
                f"<td>{'<br>'.join(esc(e) for e in t['errors'])}</td></tr>" for t in a["tests"])
            if step.get("filters"):
                head += f"<p class='meta'>필터 <code>{esc('+'.join(step['filters']))}</code> · 프로젝트 테스트 {step.get('discoveredTests', 0)}개 찾음</p>"
            if step.get("render"):
                head += f"<p class='meta'>{RENDER_LABEL.get(step['render'], esc(step['render']))}</p>"
            parts.append(head + f"<p class='meta'>성공 {s['succeeded']} · 경고 포함 성공 {s['succeededWithWarnings']} · 실패 {s['failed']} · 미실행 {s['notRun']} {esc(step.get('note', ''))}</p>"
                         f"<div class='scroll'><table><thead><tr><th>테스트</th><th>결과</th><th>오류</th></tr></thead><tbody>{rows or '<tr><td colspan=3>없음</td></tr>'}</tbody></table></div></section>")
        else:
            parts.append(head + f"<p class='meta'>{esc(step.get('note', '실행 안 함'))}</p></section>")
    return page("검증", result["verdict"], run_id, "".join(parts))


# --------------------------------------------------------------------------- main

def interactive_report(run: Path, kind: str, result: dict) -> None:
    """report.html: the interactive page (lens_report_runs.py); the single page above stays as report-classic.html."""
    try:
        import lens_report_runs
        lens_report_runs.write(run, kind, result)
    except Exception as exc:                                   # never lose the report
        print(f"[dwookit] interactive report skipped ({exc}); see report-classic.html")
        (run / "out" / "report.html").write_bytes((run / "out" / "report-classic.html").read_bytes())


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--run", type=Path, required=True)
    v.add_argument("--baseline", type=Path)
    fl = sub.add_parser("filters")
    fl.add_argument("--project", type=Path, required=True)
    fl.add_argument("--out", type=Path, required=True)
    fl.add_argument("--no-auto", action="store_true")
    fl.add_argument("--filters", nargs="*", default=[])
    lg = sub.add_parser("logs")
    lg.add_argument("--run", type=Path, required=True)
    lg.add_argument("--files", nargs="*", type=Path, default=[])
    lg.add_argument("--crashes", type=Path)
    lg.add_argument("--baseline", type=Path)
    lg.add_argument("--ignore", nargs="*", default=[])
    args = ap.parse_args()

    if args.cmd == "filters":
        doc = automation_filters(args.project, args.filters, not args.no_auto)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        print_filters(doc)
        return 0

    baseline = None
    if args.baseline and args.baseline.exists():
        baseline = json.loads(args.baseline.read_text(encoding="utf-8-sig"))
    run_id = args.run.name
    out = args.run / "out"
    out.mkdir(parents=True, exist_ok=True)

    if args.cmd == "verify":
        result = verify(args.run, baseline)
        (out / "verify.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "report-classic.html").write_text(render_verify(result, run_id), encoding="utf-8")
        interactive_report(args.run, "verify", result)
        print(f"[dwookit] verify: " + ", ".join(f"{s['id']}={s['verdict']}" for s in result["steps"]) + f" -> {result['verdict']}")
    else:
        summary = lens_logs.run(args.files, args.crashes, set(args.ignore), baseline)
        summary["verdict"] = lens_logs.verdict_of(summary)
        (out / "logs.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        c = summary["counts"]
        body = (f"<section><h2>요약</h2><p class='meta'>파일 {len(summary['files'])}개 · Fatal {c['Fatal']} · Error {c['Error']} · "
                f"Warning {c['Warning']} · 그룹 {len(summary['groups'])} · 새 그룹 {summary['newGroups']} · 크래시 {len(summary['crashes'])} (새 크래시 {summary['newCrashes']})</p>"
                f"<code>{'<br>'.join(html.escape(f) for f in summary['files'])}</code></section>"
                f"<section><h2>오류 · 경고 그룹</h2>{log_groups_html(summary, 80)}</section>")
        (out / "report-classic.html").write_text(page("로그 분석", summary["verdict"], run_id, body), encoding="utf-8")
        interactive_report(args.run, "logs", summary)
        print(f"[dwookit] logs: {c} groups={len(summary['groups'])} new={summary['newGroups']} "
              f"crashes={len(summary['crashes'])} newCrashes={summary['newCrashes']} verdict={summary['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
