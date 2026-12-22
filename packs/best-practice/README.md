# dwookit 기본 지침: best-practice

dwookit에 들어 있는 지침 팩입니다. 대상 프로젝트를 연결하고 AI 안내를 쓸 때마다(연결, 업데이트, 분석, `agent refresh`)
개인 지침 팩(`<dwookit>/personal`)과 함께 **개인 위치에만** 들어갑니다. 팀 지침(커밋된 CLAUDE.md, AGENTS.md,
GEMINI.md, .claude/settings.json, .github/copilot-instructions.md, git이 추적하는 파일)은 건드리지 않습니다.

출처는 [shanraisshan/claude-code-best-practice](https://github.com/shanraisshan/claude-code-best-practice)이고,
반영한 커밋과 지켜보는 경로는 `source.json`에 있습니다. 내용은 그 저장소를 요약해 다시 쓴 것입니다.

| 항목 | 하는 일 |
|---|---|
| `instructions/principles.md` | 작업 원칙: 맥락 아끼기, 보고 전에 확인하기, 규칙은 개인 파일에 적기, 위험한 명령은 사용자가 실행 |
| `hooks/dwookit-guard` | 셸 명령 전에 `rm -rf`, `Remove-Item -Recurse -Force`, `rd /s`, `git push --force`, `git reset --hard`, `git clean -f`를 막음 |
| `hooks/dwookit-format` | C++ 파일을 고친 뒤, 프로젝트에 `.clang-format`이 있을 때만 clang-format으로 정렬 |

에이전트마다 들어가는 곳:

| 에이전트 | 지침서 | 훅 |
|---|---|---|
| Claude Code | `CLAUDE.local.md`의 dwookit 블록이 불러옴 | `.claude/settings.local.json` |
| GitHub Copilot | `.github/instructions/dwookit-best-practice-principles.instructions.md` | `.claude/settings.local.json` (Copilot CLI·VS Code가 함께 읽음) |
| Codex | dwookit가 만든 `AGENTS.md`, 프로젝트에 팀 `AGENTS.md`가 있으면 `.codex/config.toml`의 `developer_instructions` | `.codex/hooks.json` |
| Gemini CLI | dwookit가 만든 `GEMINI.md` | 없음 |

훅 스크립트는 `.claude/hooks/<이름>/`에 한 번만 복사하고, 모든 에이전트가 그 경로를 씁니다. 넣은 파일은 모두 git에서 숨깁니다.
Codex는 신뢰한 프로젝트에서만 `.codex/`를 읽고, 훅은 처음에 `/hooks`에서 검토·신뢰해야 실행합니다.

끄기: `dwookit.bat personal off best-practice` (다시 켜기: `personal on best-practice`), 창: 홈 › AI 지침·스킬 › 개인 지침.
같은 이름의 훅이나 스킬을 개인 지침 팩에 두면 그쪽이 이 팩의 것을 대신합니다.
