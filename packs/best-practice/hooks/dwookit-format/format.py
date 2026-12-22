"""dwookit best-practice pack: PostToolUse formatter for C++ (Claude Code, GitHub Copilot, Codex).

After the agent writes or edits a C++ file of the project (.h .hpp .cpp .cc .c .inl), runs clang-format -i on it when
the project has a .clang-format (or _clang-format) in that file's folder or a parent up to the project folder.
Without one, or without clang-format (PATH, or the copy Visual Studio ships), it does nothing. Never blocks: exit 0.

The edited files are found in any of the shapes the agents send: a file path (tool_input / toolArgs: file_path,
filePath, path) or a patch (Codex apply_patch: "*** Update File: <path>" / "*** Add File: <path>" lines).
The project is the folder this script was copied into (<project>/.claude/hooks/dwookit-format/), so no agent-specific
variable is needed. Standard library only.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

EXTS = {".h", ".hpp", ".cpp", ".cc", ".c", ".inl"}
PATCH_RE = re.compile(r"^\*\*\* (?:Update|Add) File: (.+?)\s*$", re.MULTILINE)


def project_dir() -> str:
    here = os.path.dirname(os.path.abspath(globals().get("__file__") or ""))
    guess = os.path.dirname(os.path.dirname(os.path.dirname(here)))        # .claude/hooks/<name>/ -> project
    if here and os.path.basename(os.path.dirname(os.path.dirname(here))) == ".claude":
        return guess
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def paths_of(data, cwd: str) -> list:
    """The files the tool call wrote, absolute."""
    if not isinstance(data, dict):
        return []
    args = data.get("tool_input")
    if args is None:
        args = data.get("toolArgs")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"patch": args}
    out = []
    if isinstance(args, dict):
        for key in ("file_path", "filePath", "path"):
            if isinstance(args.get(key), str) and args[key]:
                out.append(args[key])
    for text in _strings(args):
        out += PATCH_RE.findall(text)
    base = str(data.get("cwd") or cwd)
    return list(dict.fromkeys(os.path.abspath(os.path.join(base, p)) for p in out))


def find_style(path: str, top: str):
    d = os.path.dirname(path)
    top = os.path.normcase(os.path.abspath(top))
    while True:
        for name in (".clang-format", "_clang-format"):
            if os.path.isfile(os.path.join(d, name)):
                return True
        if os.path.normcase(os.path.abspath(d)) == top:
            return False
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent


def find_clang_format():
    exe = shutil.which("clang-format")
    if exe:
        return exe
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        hits = sorted(glob.glob(os.path.join(base, "Microsoft Visual Studio", "*", "*", "VC", "Tools", "Llvm", "x64", "bin", "clang-format.exe")) +
                      glob.glob(os.path.join(base, "Microsoft Visual Studio", "*", "*", "VC", "Tools", "Llvm", "bin", "clang-format.exe")))
        if hits:
            return hits[-1]
    return None


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", errors="replace"))
    except ValueError:
        return 0
    project = project_dir()
    root = os.path.normcase(os.path.abspath(project)) + os.sep
    exe = None
    for full in paths_of(data, project):
        if os.path.splitext(full)[1].lower() not in EXTS or not os.path.isfile(full):
            continue
        if not os.path.normcase(full).startswith(root):
            continue                   # only the project's own files, never the engine's or another checkout's
        if not find_style(full, project):
            continue
        exe = exe or find_clang_format()
        if not exe:
            return 0
        try:
            subprocess.run([exe, "-i", "--style=file", full], capture_output=True, timeout=25)
        except (OSError, subprocess.SubprocessError):
            pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:                  # a formatter must never get in the agent's way
        sys.exit(0)
