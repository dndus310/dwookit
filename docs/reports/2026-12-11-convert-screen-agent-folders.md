# DwoConvert 화면, 에이전트 예약 폴더 library (2026-12-11)

## 1. DwoConvert 화면

**왜 없었나:** DwoConvert는 명령줄(`convert …`)과 언리얼 편집기 메뉴로만 만들어졌고, 창에는 런처 줄만 있었습니다. "열기"는 화면 대신 런처의 세부 정보로 갔습니다(`kToolMeta`의 `Activity::Launcher`). CLAUDE.md의 "도구마다 화면에서 자기 자리" 규칙에 어긋났습니다.

**고친 것:** `gui/src/views_convert.h`, 새 화면 `Activity::Convert` (도구 › DwoConvert, `--view convert`, `--select <블루프린트>`).

- 가운데 목록: 블루프린트마다 옮길 노드 수, 상태, C++ 클래스, 블루프린트에 남는 것. 읽는 파일은 `blueprints/export.json`, `convert/coverage.json`, `native/*.native.json`·`*.rebase.json`·`*.restored.json`·`*.behaviour.json`입니다.
- 왼쪽: 전체 · 옮길 수 있음 · 진행 중 필터, 검색, 요약, 블루프린트 다시 분석, C++ 컴파일.
- 오른쪽 단계: 옮길 것 보기, C++ 생성, 컴파일 후 전환(컴파일 → 전환 → 동작 비교를 대기열로), 미리 확인, 동작 비교, 되돌리기.
- 오른쪽 결과 파일: C++ 생성 보고서, 전환 결과, 동작 비교 보고서.
- 설치되지 않았거나 아직 분석하지 않았으면 설치·분석 버튼이 나옵니다.

QA 프로젝트에서 확인한 것:

- 블루프린트 76개, 옮길 노드가 있는 것 64개, C++를 생성한 것 24개, 전환된 것 23개(모두 동작 같음)가 표시됩니다.
- BP_JumpPad를 고르면 경로, 21/21, 클래스, 단계, 결과 파일이 나옵니다.
- 전환된 블루프린트에는 coverage의 "already rebased" 오류 대신 생성 맵의 숫자를 보여 주도록 고쳤습니다.

## 2. 지침서·스킬 library: 에이전트 예약 폴더

**요청:**

- library는 dwookit 폴더에 모아 두고, 앱을 열 때 읽어 체크박스로 고른 뒤 적용합니다.
- 올리기는 대상 프로젝트가 아니라 library에 합니다.
- GitHub와 Claude Code 가이드의 예약 폴더를 따르고, 프로젝트에 같은 위치로 적용합니다. 폴더가 없으면 만듭니다.

**예약 폴더 (공식 문서로 확인):**

- 공통: `AGENTS.md`
- Claude Code: `CLAUDE.md`, `.claude/rules/**/*.md`, `.claude/skills/<이름>/SKILL.md`, `.claude/agents/**/*.md`, `.claude/commands/**/*.md`
- Claude Code 훅: `.claude/settings*.json`의 `hooks`
- Copilot: `.github/copilot-instructions.md`, `.github/instructions/**/*.instructions.md`, `.github/prompts/*.prompt.md`, `.github/agents/*.agent.md`, `.github/skills/<이름>/SKILL.md`, `.github/hooks/*.json`

**구현:**

- `tools/lens_library.py`에 `RESERVED` 표를 두었습니다. library가 위 경로를 그대로 따르고, 항목은 library 기준 경로입니다(`.claude/agents/reviewer.md`).
  - `library add --kind <종류> <파일|폴더>`: 올립니다. 필요한 앞머리(Claude 서브 에이전트의 name·description, Copilot 에이전트의 description, `.instructions.md`의 applyTo)와 Copilot 훅의 `version`을 채웁니다.
  - `library import <저장소 폴더|zip>`: 예약 경로에 있는 것을 모두 가져옵니다.
  - `library init`: library 폴더를 만듭니다.
  - `library remove file <경로>`, `library defaults --files`
- `agent use --files "a,b"`: 프로젝트의 같은 경로에 복사하고, 없는 폴더는 만듭니다.
  - 덮어쓰지 않는 것: 이미 있는데 dwookit가 넣지 않은 파일(`installed.json`에 없음), git이 추적하는 파일.
  - 체크를 빼거나 에이전트를 끄거나 `uninstall`하면 지웁니다. 빈 폴더도 정리합니다.
  - Claude 훅은 `.claude/settings.local.json`의 `hooks`에 합칩니다. 더한 것만 `__dwookit/context/claude-hooks.json`에 적어 그것만 빼고, 사용자 설정은 그대로 둡니다. dwookit가 만든 파일이 비면 지웁니다.
- 창 (홈 › AI 지침·스킬):
  - 라이브러리 폴더 열기, 폴더·ZIP에서 가져오기, 다시 읽기
  - 공통 / Claude Code / GitHub Copilot 예약 폴더 섹션: 종류마다 적용 위치와 올리기 버튼, 파일마다 체크박스·크기·설명·삭제
  - 이 페이지를 볼 때마다 library를 다시 읽습니다(3초 간격). 폴더에 직접 넣은 파일도 나옵니다.
  - 표는 `views_agentlib.h`의 `kKinds`에도 있고, 테스트가 두 표가 같은지 확인합니다.
- 기존의 공통 지침서(`library/instructions`)와 공통 스킬(`library/skills`)은 그대로 두었습니다. 두 에이전트에 맞게 바꿔 넣는 방식입니다.

## 3. 검증

- 단위 테스트 221개 통과(1개 건너뜀). 새 테스트 4개:
  - 창의 표와 RESERVED가 같은지
  - 경로 → 종류 판정
  - 올리기, 가져오기, 앞머리 채우기
  - 적용, 해제, 훅 병합과 uninstall
- 임시 프로젝트에서 import → add → 적용 → 일부 해제 → 전체 제거를 해 보았습니다. 사용자의 `settings.local.json` 권한 설정이 남는 것을 확인했습니다.
- QA 프로젝트(`.qa/selftest/project`)에서 실제 `dwookit.ps1 agent use --files ...`를 실행했습니다.
  - 6개 경로를 적용했고 훅 병합도 됐습니다.
  - `git status -- AGENTS.md .claude .github`이 비어 있어 exclude가 동작합니다.
  - `--files none`으로 모두 지워졌고 원래 파일(`launch.json`, 안내 파일)은 남았습니다.
- 창 빌드와 스크린숏: DwoConvert 화면(목록과 속성), AI 지침·스킬 페이지(예약 폴더 섹션).

## 4. 확인하지 못한 것

- 창에서 실제로 클릭해 올리기와 적용을 해 보지 않았습니다. 같은 명령을 명령줄에서 실행해 확인했습니다.
- 파일 선택 대화 상자도 확인하지 않았습니다.
- DwoConvert 화면의 단계 버튼(생성, 전환, 되돌리기)을 창에서 실행해 보지 않았습니다. 명령 자체는 이전 작업에서 QA로 검증했습니다.
- 적용한 파일을 Claude Code와 Copilot이 실제로 읽는지(규칙, 서브 에이전트, 훅 동작)는 각 도구에서 확인하지 않았습니다.
- Copilot 문서에서 확인되지 않은 것:
  - 클라우드 에이전트가 `.claude/settings.json` 훅을 읽는지
  - CLI가 `.instructions.md`의 `applyTo`를 따르는지
- DwoAssist 화면의 '그래프 정리' 버튼(블루프린트 저장)은 창에서 실행해 보지 않았습니다. 같은 실행은 이전 작업에서 에디터 콘솔 명령으로 검증했습니다.

## 5. 추가: DwoAssist 화면

- 새 명령 `assist [status] | check [경로…] | format [경로…] [--timeout 분]`. 언리얼 에디터를 열어 `DwoAssist.Check|Format`을 실행하고 `-DwoAssistQuit`로 닫은 뒤 `latest-<mode>.json`을 요약합니다. 이 프로젝트를 연 에디터가 있으면 거부합니다.
- 창 `gui/src/views_assist.h` (도구 › DwoAssist, `--view assist`):
  - 왼쪽: 대상 경로, 정리 검사, 그래프 정리(확인 대화 상자), 실행 기록
  - 가운데: 고른 기록의 그래프별 상태와 움직인 노드 수. 손볼 것 → 건너뜀 순서, 필터·검색
  - 오른쪽: 그 블루프린트만 검사·정리, 결과 파일
- QA 프로젝트에서 실제 `assist check /Game/DwoQA`를 실행했습니다. 에디터가 스스로 열리고 닫혔고, 그래프 4개 모두 정리 안 됨, 8개 건너뜀으로 나왔습니다. 저장된 에셋은 없었고, 결과는 화면에 나왔습니다.
