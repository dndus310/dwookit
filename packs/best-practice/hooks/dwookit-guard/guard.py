"""dwookit best-practice pack: PreToolUse guard for shell commands (Claude Code, GitHub Copilot, Codex).

Stops the agent before a command that is hard to undo (rm -rf, Remove-Item -Recurse -Force, rd /s,
git push --force, git reset --hard, git clean -f). The user runs it by hand if it is meant.

Reads the hook input (JSON) on stdin. The command is found in any of the shapes the agents send:
    Claude Code, Codex, Copilot with PascalCase events   {"tool_input": {"command": "..."}}  (Codex may send a list)
    Copilot CLI with camelCase events                    {"toolArgs": {"command": "..."}}  (an object or a JSON string)
A blocked call exits 2 with the reason on stderr: Claude Code, Codex and Copilot all deny on exit 2. For Copilot's
camelCase payload the reason also goes to stdout as {"permissionDecision": "deny", ...}. Anything else passes (exit 0),
bad input included. Standard library only.
"""
import json
import re
import sys

RULES = [
    (r"\brm\s+(?:-\w*r\w*f\w*|-\w*f\w*r\w*|(?:-r|-R|--recursive)\s+(?:-f|--force)|(?:-f|--force)\s+(?:-r|-R|--recursive))\b", "rm -rf"),
    (r"\bRemove-Item\b(?=[^;|\n]*\s-Recurse\b)(?=[^;|\n]*\s-Force\b)", "Remove-Item -Recurse -Force"),
    (r"\b(?:rd|rmdir)\s+/s\b", "rd /s"),
    (r"\bgit\s+push\b[^;&|\n]*?(?:\s--force(?:-with-lease)?\b|\s-f\b|\s\+[\w./-]+)", "git push --force"),
    (r"\bgit\s+reset\b[^;&|\n]*\s--hard\b", "git reset --hard"),
    (r"\bgit\s+clean\b[^;&|\n]*\s-\w*f", "git clean -f"),
]


def check(command: str):
    for pattern, name in RULES:
        if re.search(pattern, command, re.IGNORECASE):
            return name
    return None


def _as_text(value) -> str:
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value or "")


def command_of(data) -> tuple[str, bool]:
    """(the shell command, whether the payload is Copilot's camelCase one)."""
    if not isinstance(data, dict):
        return "", False
    if isinstance(data.get("tool_input"), dict):
        return _as_text(data["tool_input"].get("command")), False
    if "toolArgs" in data:
        args = data.get("toolArgs")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                return args, True
        return (_as_text(args.get("command")) if isinstance(args, dict) else ""), True
    return "", False


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", errors="replace"))
    except ValueError:
        return 0
    command, camel = command_of(data)
    hit = check(command)
    if not hit:
        return 0
    message = (f"dwookit 기본 지침: '{hit}'은(는) 되돌리기 어려워 에이전트가 실행하지 않습니다. "
               "필요하면 사용자에게 이 명령과 이유를 보여 주고 직접 실행해 달라고 하세요.")
    try:
        if camel:
            out = json.dumps({"permissionDecision": "deny", "permissionDecisionReason": message}, ensure_ascii=False)
            sys.stdout.buffer.write(out.encode("utf-8") + b"\n")
            sys.stdout.flush()
        sys.stderr.buffer.write((message + "\n").encode("utf-8"))   # bytes: the console code page must not turn a block into exit 1
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    return 2


if __name__ == "__main__":
    sys.exit(main())
