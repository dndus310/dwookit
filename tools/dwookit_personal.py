"""dwookit personal pack: the user's own instructions, skills and Claude Code hooks, applied to every connected
project, always, and only where personal settings go. The team's guidance in the project is never touched.

    <dwookit>/personal/                  (git-ignored; DWOOKIT_PERSONAL points somewhere else)
        instructions/<name>.md           personal instructions (Markdown; front matter applyTo/description optional)
        skills/<name>/SKILL.md           personal skills (front matter name + description)
        hooks/<name>.json                Claude Code hooks: {"hooks": {"PreToolUse": [...], ...}}; the scripts they run
                                         go in hooks/<name>/ and are copied to .claude/hooks/<name>/ in the project

What a connected project gets (lens_agent.py install_pointers -> lens_library.sync_project), on every agent write
(connect, update, analyze, bp export, agent use, tool install|update|remove), whatever the library selection is:

    instructions   __dwookit/context/instructions/personal-<name>.md, imported by the CLAUDE.local.md block (Claude
                   Code, a personal file); .github/instructions/dwookit-personal-<name>.instructions.md (Copilot,
                   git-excluded); named by AGENTS.md / GEMINI.md only where dwookit wrote those (Codex, Gemini CLI)
    skills         the agents' skill folders (.claude/skills/<name>/ ...): git-excluded copies with dwookit's marker
    hooks          merged into .claude/settings.local.json (Claude Code's personal settings); scripts copied to
                   .claude/hooks/<name>/ (git-excluded)

Never written for it: CLAUDE.md, an AGENTS.md or GEMINI.md that is not dwookit's, .claude/settings.json,
.github/copilot-instructions.md, or anything git tracks. Those are the team's.

    python dwookit_personal.py list [--json]
    python dwookit_personal.py init          creates the folders and a README
    python dwookit_personal.py path

Standard library only, no network.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SYSTEM = Path(__file__).resolve().parent.parent
PREFIX = "personal-"          # instruction copies: __dwookit/context/instructions/personal-<name>.md
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TEAM_FILES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md", ".claude/settings.json", ".github/copilot-instructions.md")

README = """# dwookit 개인 지침

이 폴더의 내용은 dwookit로 연결한 모든 프로젝트에 **항상** 적용됩니다. 개인 위치에만 들어가고
팀 지침(커밋된 CLAUDE.md, AGENTS.md, GEMINI.md, .claude/settings.json, .github/copilot-instructions.md,
git이 추적하는 파일)은 건드리지 않습니다.

| 이 폴더 | 프로젝트에 들어가는 곳 |
|---|---|
| `instructions/<이름>.md` | Claude Code: `CLAUDE.local.md`의 dwookit 블록이 불러옴. Copilot: `.github/instructions/dwookit-personal-<이름>.instructions.md` (git에서 숨김) |
| `skills/<이름>/SKILL.md` | `.claude/skills/<이름>/`, `.github/skills/<이름>/`, `.agents/skills/<이름>/` (git에서 숨김) |
| `hooks/<이름>.json` | Claude Code 훅. `.claude/settings.local.json`에 합침. 스크립트는 `hooks/<이름>/`에 두면 `.claude/hooks/<이름>/`로 복사 |

바꾼 내용은 다음에 dwookit가 프로젝트의 AI 안내를 다시 쓸 때(연결, 업데이트, 분석, `agent refresh`) 반영됩니다.
이 폴더는 dwookit 저장소에 올라가지 않습니다(.gitignore).
"""


def root_of() -> Path:
    """<dwookit>/personal; DWOOKIT_PERSONAL points somewhere else (tests, another folder)."""
    env = os.environ.get("DWOOKIT_PERSONAL")
    return Path(env) if env else SYSTEM / "personal"


def collect(root: Path | None = None) -> dict:
    """What the pack holds, as sync_project takes it: instructions {copy name: file}, skills {name: folder},
    hooks [json files], and notes on what was skipped (bad names, missing SKILL.md, not JSON)."""
    root = root if root is not None else root_of()
    out = {"root": root, "instructions": {}, "skills": {}, "hooks": [], "notes": []}
    if not root.is_dir():
        return out
    idir = root / "instructions"
    for f in sorted(idir.glob("*.md")) if idir.is_dir() else []:
        if not NAME_RE.match(f.stem):
            out["notes"].append(f"personal instruction '{f.name}': name must be lowercase letters, digits and hyphens; skipped")
            continue
        out["instructions"][PREFIX + f.stem] = f
    sdir = root / "skills"
    for d in sorted(sdir.iterdir()) if sdir.is_dir() else []:
        if not d.is_dir():
            continue
        if not NAME_RE.match(d.name) or not (d / "SKILL.md").is_file():
            out["notes"].append(f"personal skill '{d.name}': needs a lowercase-hyphen name and a SKILL.md; skipped")
            continue
        out["skills"][d.name] = d
    hdir = root / "hooks"
    for f in sorted(hdir.glob("*.json")) if hdir.is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            out["notes"].append(f"personal hook '{f.name}': not JSON; skipped")
            continue
        if not isinstance(data, dict) or not isinstance(data.get("hooks"), dict) or not NAME_RE.match(f.stem):
            out["notes"].append(f"personal hook '{f.name}': needs a lowercase-hyphen name and {{\"hooks\": {{...}}}}; skipped")
            continue
        out["hooks"].append(f)
    return out


def summary(pack: dict) -> str:
    n_i, n_s, n_h = len(pack["instructions"]), len(pack["skills"]), len(pack["hooks"])
    if not (n_i or n_s or n_h):
        return ""
    return f"personal pack: {n_i} instruction(s), {n_s} skill(s), {n_h} hook set(s) (personal places only)"


def init(root: Path) -> list[str]:
    made = []
    for d in (root, root / "instructions", root / "skills", root / "hooks"):
        if not d.is_dir():
            d.mkdir(parents=True, exist_ok=True)
            made.append(str(d))
    readme = root / "README.md"
    if not readme.exists():
        readme.write_text(README, encoding="utf-8", newline="\n")
        made.append(str(readme))
    return made


def as_json(pack: dict) -> dict:
    return {
        "root": str(pack["root"]),
        "instructions": [{"name": n[len(PREFIX):], "file": str(p)} for n, p in pack["instructions"].items()],
        "skills": [{"name": n, "folder": str(p)} for n, p in pack["skills"].items()],
        "hooks": [{"name": f.stem, "file": str(f), "events": sorted(json.loads(f.read_text(encoding="utf-8-sig"))["hooks"])}
                  for f in pack["hooks"]],
        "notes": pack["notes"],
        "teamFilesNeverTouched": list(TEAM_FILES),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="dwookit personal", description="the personal pack applied to every connected project")
    sub = ap.add_subparsers(dest="cmd")
    p_list = sub.add_parser("list")
    p_list.add_argument("--json", action="store_true")
    sub.add_parser("init")
    sub.add_parser("path")
    args = ap.parse_args(argv)
    root = root_of()
    if args.cmd == "init":
        made = init(root)
        print(f"personal pack: {root}" + ("" if made else " (already there)"))
        for m in made:
            print(f"  created {m}")
        return 0
    if args.cmd == "path":
        print(root)
        return 0
    pack = collect(root)
    if getattr(args, "json", False):
        print(json.dumps(as_json(pack), ensure_ascii=False, indent=1))
        return 0
    print(f"personal pack: {root}{'' if root.is_dir() else ' (not created yet: personal init)'}")
    print("  applied to every connected project, in personal places only; team files are never touched")
    for n, p in pack["instructions"].items():
        print(f"  instruction  {n[len(PREFIX):]}")
    for n in pack["skills"]:
        print(f"  skill        {n}")
    for f in pack["hooks"]:
        events = ", ".join(sorted(json.loads(f.read_text(encoding="utf-8-sig"))["hooks"]))
        print(f"  hook         {f.stem} ({events})")
    for note in pack["notes"]:
        print(f"  ! {note}")
    if not (pack["instructions"] or pack["skills"] or pack["hooks"]):
        print("  (empty)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
