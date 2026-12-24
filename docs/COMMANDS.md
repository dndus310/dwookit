# dwookit 명령 참조

dwookit의 모든 명령을 도구별로 정리했습니다. 같은 명령을 네 곳에서 씁니다.

| 어디서 | 쓰는 법 | 예 |
|---|---|---|
| 명령 창, 프로젝트 폴더 안 | `Dwo <명령>` (소문자 `dwo`도 됨, [Dwo 명령 가이드](DWO-COMMANDS.md)) | `Dwo analyze` |
| 명령 창, 프로젝트 폴더 | `__dwookit.bat <명령>` | `__dwookit.bat analyze` |
| 명령 창, dwookit 폴더 | `dwookit.bat <명령> <프로젝트 폴더>` (DwoBridge의 에디터 명령 `state`, `set` … 은 빼고) | `dwookit.bat analyze C:\Projects\MyGame` |
| 언리얼 에디터 Cmd 칸 | `Dwo <명령>` (DwoBridge 설치 시, 답은 출력 로그) | `Dwo bp find Player` |

- 설치하지 않은 도구의 명령은 아무것도 하지 않고 설치 방법만 알려 줍니다.
- **에디터** 열: `상관없음` = 에디터가 열려 있어도 됨, `닫고` = 이 프로젝트를 연 에디터를 닫고 실행(에디터 Cmd 칸의 `Dwo`는 거부), `열려 있어야` = 열린 에디터에 묻는 명령, `닫고 권장` = 저장된 파일을 읽으므로 에디터에서 저장하지 않은 변경은 빠짐.
- 결과 파일은 대부분 `<프로젝트>\__dwookit\data` 아래에 있고, 싼 순서(목록 → 요약 md → 부분 → 원본 json)로 읽게 되어 있습니다.
- 종료 코드: 0 성공, 1 실패·거부, 2 사용법 오류(Dwo 에디터 명령), 3 제거했지만 남은 것이 있음(uninstall).

## dwookit (프로젝트, 도구, 창)

| 명령 | 하는 일 | 에디터 | 결과 |
|---|---|---|---|
| `help` (`-h`, `--help`) | 모든 명령을 도구별로 한 줄씩 | 상관없음 | 화면 |
| `path [status] \| on \| off` | 어느 명령 창에서나 `Dwo`: dwookit 폴더를 사용자 PATH에 넣거나 뺌 (`dwookit.bat path on`, 프로젝트 불필요) | 상관없음 | 사용자 PATH |
| `connect` | 프로젝트를 dwookit에 연결: `__dwookit.bat`, git exclude, AI 에이전트 맥락. 인자 없이 `__dwookit.bat`만 실행하면 창이 열림 | 닫고 권장 | `__dwookit\state.json` |
| `attach` | `connect`와 DwoLens 설치 (예전 이름) | 닫고 | |
| `update` | 다시 연결하고 설치된 도구를 모두 업데이트 | 닫고 | |
| `status` | 연결, 엔진, 설치된 도구 | 상관없음 | 화면 |
| `doctor` | 엔진, Python, git, 연결 점검과 고칠 방법 | 상관없음 | 화면 |
| `tools [--json] [--catalog]` | 도구 버전과 업데이트, `--catalog`는 모든 세부 기능 | 상관없음 | 화면 |
| `tool install\|update\|remove <도구>` | 도구 하나 설치·업데이트·제거. 도구: `lens`, `canvas`, `convert`, `assist`, `bridge`, `builder` (`tool update --all`) | install 상관없음(다음 에디터 시작부터), update·remove 닫고 | `Plugins\__Dwo...` |
| `gui` | 이 프로젝트로 dwookit 창 열기 | 상관없음 | |
| `uninstall [--keep-data\|--delete-data] [--force]` (`detach`) | 프로젝트에서 dwookit 파일을 모두 제거 | 닫고 | |
| `agent [refresh\|status\|on\|off\|use ...]` | AI 에이전트 맥락(`AGENT.md`, `CLAUDE.local.md`, Copilot 지침)과 에이전트별 예약 폴더. `agent use claude gemini`처럼 에이전트 이름만 써도 됨 | 상관없음 | `__dwookit\context\AGENT.md` |
| `library [list\|add-instruction\|add-skill\|...]` | 여러 프로젝트가 함께 쓰는 지침·스킬 (프로젝트 불필요) | 상관없음 | `<dwookit>\library` |
| `personal [list\|init\|path\|on <팩>\|off <팩>]` | 개인 지침: 연결한 모든 프로젝트에 항상 들어가는 기본 지침(`packs\best-practice`, PC마다 켜고 끔)과 내 지침서·스킬·훅. Claude Code·Copilot·Codex의 개인 위치(`CLAUDE.local.md`, `.claude\settings.local.json`, `.codex\config.toml`·`hooks.json`, git에서 숨긴 사본)에만 넣고 팀 파일은 건드리지 않음 (프로젝트 불필요) | 상관없음 | `<dwookit>\personal\settings.json` (on/off) |
| `play [map] [--mode standalone\|pie\|package] [--config C] [--build] [-- 인자]` | 게임 실행(독립 실행, 에디터 PIE, 패키지)과 pid. `play --modes`는 모드별 조건 | pie는 닫고, 나머지 상관없음 | 화면 (pid) |
| `editor-task <json>` | 에디터 메뉴가 적은 단계를 에디터가 닫힌 뒤 실행하고 다시 엶 (에디터가 시작) | 에디터가 시작 | `__dwookit\data\editor-task.result.json` |

```bat
Dwo status
Dwo tool install lens
Dwo play Lvl_Main --mode standalone -- -StateMonitorPort=47740
```

## DwoLens (분석, 검사, 블루프린트, 실시간 상태)

설치: `tool install lens`. 바꾸지 않고 읽기만 합니다.

| 명령 | 하는 일 | 에디터 | 결과 |
|---|---|---|---|
| `analyze` | 구조, 흐름, 참조, 이름 규칙, 안 쓰는 에셋 분석 | 닫고 권장 | `data\runs\run-<시각>\out\` (`graph.json`, `findings.json`, `quality.json`, `flow.json`, `junit.xml`, `results.sarif`) |
| `verify` | 모든 블루프린트 컴파일, 데이터 검증, 자동화 테스트(프로젝트 C++ 테스트 포함) | 닫고 권장 | `runs\...\out\verify.json` |
| `logs` | `Saved\Logs`의 오류·경고·크래시를 묶고, 지난 실행보다 새로 생긴 것 | 상관없음 | `runs\...\out\logs.json` |
| `smoke` | 모든 맵을 헤드리스로 잠시 띄워 치명 오류·크래시·ensure 검사 | 닫고 권장 | `runs\...\out\smoke.json` |
| `perf [map]` | CSV 프로파일러: 프레임 시간 백분위와 끊김을 예산과 비교 | 상관없음 | `runs\...\out\perf.json`, `perf.csv` |
| `sizes` | 에셋·폴더·형식별 크기와 하드 참조 로드 무게 (엔진 불필요) | 상관없음 | `runs\...\out\sizes.json` |
| `trace [map]` | 실행 중인 게임의 Unreal Insights 트레이스 | 상관없음 | `runs\...\out\trace.json`, `trace.utrace` |
| `bp add\|remove\|list <경로>` | 추적할 블루프린트(에셋이나 폴더) 정하기 | 상관없음 | `__dwookit\bp-track.txt` |
| `bp export [--all]` | 추적 중인 블루프린트를 에이전트용 의사 코드로 내보내기 (바뀐 것만, `--all`은 전부) | 닫고 권장 | `__dwookit\blueprints\<경로>\<이름>.md`, `.json`, `parts\`, `index.md`, `refs.json` |
| `bp refresh [--from dir]` | 커맨드릿 없이 `bp export`의 뒷부분(요약, AGENT.md)만. 에디터 메뉴의 내보내기를 가져옴 | 상관없음 | `blueprints\index.md`, `facts.json`, `refs.json` |
| `ctx bp\|refs\|find\|stale\|stats ...` | 내보낸 블루프린트에 대한 짧은 답 (에이전트용) | 상관없음 | 화면 |
| `live on\|off\|status\|config\|rebuild` | Live Lens: 에디터에서 작업하는 동안 모으고 닫은 뒤 분석 | 상관없음 (다음 에디터 시작부터) | `__dwookit\live\sessions\<id>\`, 실행 기록 |
| `live-ingest` | 에디터가 닫힐 때 Live Lens 세션 처리 (에디터가 시작) | 에디터가 시작 | `__dwookit\live\`, 실행 기록 |
| `sm-install [--runtime]` / `sm-remove` | DwoStateMonitor(실시간 상태)만 설치·제거 | 닫고 | `Plugins\__DwoStateMonitor` |
| `sm-record [--port N] [--out file] [--seconds S] [--wait S]` | 실행 중인 게임의 실시간 상태를 JSON Lines로 기록 (명령줄 전용) | 상관없음 | `data\statemonitor\state-<시각>.jsonl` (또는 `--out`) |

```bat
Dwo bp add /Game/Characters
Dwo bp export
Dwo ctx find Health
Dwo ctx refs BP_Player.TakeDamage
Dwo analyze
```

## DwoConvert (블루프린트 → C++, 프로젝트를 바꿈)

설치: `tool install convert`. `run`, `generate`, `rebase`, `restore`는 프로젝트의 C++ 소스·`Build.cs`·블루프린트를 바꿉니다(백업을 남김).

| 명령 | 하는 일 | 에디터 | 결과 |
|---|---|---|---|
| `convert run <bp> [--module M] [--dir D] [--split\|--no-split] [--class-name C] [--file-name F] [--rounds N] [--close-editor]` | 한 번에 전환: 생성 → 빌드 → 전환 → 동작 비교를 하고, 다르면 다르게 나온 부분을 블루프린트에 남겨 다시 시도(기본 4회). 이미 전환한 것은 백업에서 다시 시작 | 닫고 (`--close-editor`는 닫았다가 다시 엶) | `__dwookit\native\<이름>.run.md`, `.run.json` |
| `convert options <bp> [위치·이름 옵션] [--json]` | 클래스 이름, 파일 이름, 모듈, 폴더, Public/Private 설정을 보여 주고 옵션을 주면 저장. 부모 클래스가 고른 모듈 밖으로 내보내져 있지 않으면(`_API` 없음) 그 이유도 보여 줌(`--json`의 `parent`) | 상관없음 | `__dwookit\native\<이름>.options.json` |
| `convert status [bp]` | 전환 상태 | 상관없음 | 화면 |
| `convert plan <bp>` | 변수·컴포넌트·이벤트·함수마다 C++로 옮길 것과 남길 것, 그 이유 | 상관없음 | 화면 |
| `convert generate <bp> [위치·이름 옵션]` | C++ 베이스 클래스 생성 (그다음 `compile`) | 닫고 | 설정한 위치(기본 `Source\<모듈>\DwoNative\<이름>\`)의 `.h/.cpp`, `<이름>.native.json` |
| `convert rebase <bp> [--dry-run]` | 블루프린트의 부모를 새 C++ 클래스로 바꿈 (값 차이가 0일 때만 저장) | 닫고 | 블루프린트, `__dwookit\native\<이름>` 백업 |
| `convert verify <bp> [--net]` | 전후 동작 비교 (`--net`은 서버·클라이언트, 원본을 두 번 실행해 실행 시점에 따른 차이를 거름). 20분이 지나면 멈춤 (`config.json`의 `convert.timeoutMinutes`) | 닫고 권장 | `__dwookit\native\<이름>.behaviour.md`, `.json` |
| `convert restore <bp>` | 백업으로 되돌림 | 닫고 | |
| `native` | `convert`의 예전 이름 | | |

에디터 안에서는 블루프린트 편집기 툴바의 **dwookit › DwoConvert › C++로 전환...**이 클래스 이름과 위치를 묻고, 에디터를 닫고 `convert run`을 실행한 뒤 다시 엽니다(`editor-task`).

```bat
Dwo convert run /Game/Characters/BP_Player --dir Characters --split
Dwo convert plan /Game/Characters/BP_Player
Dwo convert generate /Game/Characters/BP_Player
Dwo compile
Dwo convert rebase /Game/Characters/BP_Player
```

## DwoCanvas (디자인 파일 → 위젯 블루프린트)

설치: `tool install canvas` (또는 `canvas-install`).

| 명령 | 하는 일 | 에디터 | 결과 |
|---|---|---|---|
| `canvas-validate <file> [--json]` | `*.dwocanvas.json` 디자인 파일 검사 | 상관없음 | 화면 |
| `canvas-import <file> [--reset] [--doc Name]` | 디자인 파일로 위젯 블루프린트를 만들거나 갱신(에셋 저장) | 닫고 | 위젯 블루프린트, `Saved\DwoCanvas\Reports\*.txt` |
| `canvas-install` / `canvas-remove [--force]` | DwoCanvas 플러그인 설치·제거 (위젯이 쓰는 중이면 제거 거부) | 닫고 | `Plugins\__DwoCanvas`, `__DwoCanvasRuntime` |

```bat
Dwo canvas-validate design\HUD.dwocanvas.json
Dwo canvas-import design\HUD.dwocanvas.json --doc HUD
```

## DwoAssist (블루프린트 그래프 정리)

설치: `tool install assist --from <Blueprint Assist 폴더>` (사용자의 Blueprint Assist가 필요).

| 명령 | 하는 일 | 에디터 | 결과 |
|---|---|---|---|
| `assist [status]` | 최근 실행 | 상관없음 | 화면 |
| `assist check [/Game/... ...]` | 그래프 검사 (바꾸지 않음). 에디터를 열어 실행하고 닫음 | 닫고 | `data\assist\check-<시각>.md`, `.json`, `latest-check.json` |
| `assist format [/Game/... ...] [--timeout 분]` | 그래프 정리 (블루프린트 저장) | 닫고 | `data\assist\format-<시각>.md`, `.json` |

에디터가 열려 있을 때는 그 에디터의 Cmd 칸에서 `DwoAssist.Check /Game/...`, `DwoAssist.Format /Game/...`을 씁니다.

## DwoBridge (AI 에이전트용 MCP 서버, 열린 에디터)

설치: `tool install bridge`. 자세한 사용법은 [Dwo 명령 가이드](DWO-COMMANDS.md).

| 명령 | 하는 일 | 에디터 | 결과 |
|---|---|---|---|
| `bridge [status]` | 등록 상태, 제공 중인 MCP 도구, 에디터, 최근 호출 | 상관없음 | 화면 |
| `bridge on` / `bridge off` | 지우지 않고 켜고 끄기 | 상관없음 | `__dwookit\bridge.json` |
| `bridge register claude\|show` / `bridge unregister [claude]` | Claude Code에 등록(다른 에이전트는 설정 보기), 등록 해제 | 상관없음 | 에이전트 사용자 설정 |
| `bridge allow edit on\|off` | 에이전트와 `Dwo`가 열린 에디터를 바꿔도 되는지 (사용자만) | 상관없음 | `bridge.json` |
| `bridge serve` | 에이전트가 시작하는 MCP 서버 (사람이 직접 쓰지 않음) | | |
| `state`, `actors`, `get`, `assets`, `asset`, `tail` | 열린 에디터 읽기 | 열려 있어야 | 화면, `data\bridge\calls.jsonl` |
| `set`, `spawn`, `delete`, `bpcompile`, `pie start\|stop`, `undo`, `save` | 열린 에디터 바꾸기 (편집 허용일 때만, 되돌릴 수 있음, 저장은 `save`만) | 열려 있어야 | 같음 |
| MCP 도구 이름 (`editor_state`, `object_get`, `bp_find` …) | 도구 이름과 `key=value` 인자로 그대로 | 도구에 따라 | 같음 |

## DwoBuilder (빌드, 패키지, 로컬 Jenkins)

`compile`, `package`는 설치가 필요 없습니다. Jenkins 작업은 `tool install builder`(이 PC에 127.0.0.1 전용 Jenkins를 설치·구성하고 프로젝트 작업과 git 훅을 만듦).

| 명령 | 하는 일 | 에디터 | 결과 |
|---|---|---|---|
| `compile` | UnrealBuildTool로 에디터 타깃 빌드 | 닫고 (Live Coding이 막음) | `runs\...\out\compile.json`, `results.sarif` |
| `package [--config Development\|DebugGame\|Shipping\|Test]` | RunUAT BuildCookRun: 쿡, 스테이지, pak, 아카이브 | 상관없음 | `out\package.json`, `build\` |
| `ci-job [--remove]` | 이 프로젝트의 Jenkins 작업과 git 훅 만들기·갱신 | 상관없음 | Jenkins 작업, `.git\hooks` |
| `ci-trigger [--reason text] [--stages compile,lens,package]` | 로컬 Jenkins에 이 프로젝트 빌드 요청 | 상관없음 | Jenkins 빌드 |
| `ci-hooks [--remove]` | git 훅만 설치·제거 (사용자 폴더나 드라이브 루트에 있는 git 저장소에는 쓰지 않음) | 상관없음 | `.git\hooks` |
| `ci-hook <hook> ...` | git 훅이 부름 | | |
| `ci-status [--json]` | 로컬 Jenkins 상태 | 상관없음 | 화면 |
| `ci-install [--bundle zip] [--no-start]` | 로컬 Jenkins 설치 (번들이 없으면 내려받아 만듦, `--offline`이면 번들만) | 상관없음 | `%LOCALAPPDATA%\dwookit\ci` |
| `ci-start` / `ci-stop` | 로컬 Jenkins 시작·중지 | 상관없음 | |
| `ci-remove [--keep-data\|--delete-data]` | 로컬 Jenkins와 모든 프로젝트의 작업·훅 제거 | 상관없음 | |
| `ci-bundle [--out dir]` | Jenkins, Java 런타임, 플러그인을 오프라인 번들로 내려받기 (인터넷 PC) | 상관없음 | `<dwookit>\bundles\dwookit-ci-bundle-<버전>.zip` |

```bat
Dwo compile
Dwo package --config Shipping
Dwo tool install builder
Dwo ci-trigger --reason "nightly" --stages compile,lens
```
