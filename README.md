# dwookit

언리얼 프로젝트용 도구 **런처**입니다. 프로젝트를 흔적 없이 연결하고, 그 프로젝트에 쓸 도구를 골라 설치·업데이트·제거하고 실행합니다. dwookit 폴더를 새 버전으로 바꾸면, 프로젝트에 설치된 도구 중 실제로 바뀐 것만 업데이트하라고 알려 줍니다.

| 도구 | 하는 일 | 프로젝트에 들어가는 것 |
|---|---|---|
| **DwoLens** | 분석·검증·로그 검사: 아키텍처 리포트(`analyze`), 검증(`verify`), 로그(`logs`), 맵 스모크(`smoke`), 성능(`perf`), 콘텐츠 용량(`sizes`), Insights 트레이스(`trace`), **실행 중 관찰**(실행 중인 게임의 상태를 실시간으로 봄). 설치·업데이트·제거가 한 번에 이뤄집니다 | `Plugins/__DwoLensInspector` (숨김, 미리 빌드한 소스 플러그인, 에디터 전용. 블루프린트 편집기 툴바에 dwookit 메뉴), `Plugins/__DwoStateMonitor` (실행 중 관찰용 런타임 플러그인, 숨김, 기본은 에디터·PIE 전용) |
| **DwoCanvas** | 디자인 파일(`*.dwocanvas.json`)을 UMG 위젯 블루프린트로 가져오는 플러그인 | `Plugins/__DwoCanvas`, `Plugins/__DwoCanvasRuntime` (숨김) |
| **DwoConvert** | 블루프린트를 C++ 기반 클래스로 옮기고 전환 전후 동작을 비교합니다. `convert run` 한 번이 생성·빌드·전환·비교를 하고, 동작이 다르면 다르게 나온 부분을 블루프린트에 남겨 다시 시도합니다(단계별 명령은 `convert plan`·`generate`·`rebase`·`verify`, `--net`은 리슨 서버 + 클라이언트). DwoLens의 블루프린트 export가 필요 | `Plugins/__DwoConvert` (숨김, 미리 빌드한 소스 플러그인, 에디터 전용. 블루프린트 편집기 툴바에 dwookit 메뉴). **프로젝트를 바꿈**: 전환한 블루프린트(백업 후), 고른 모듈 폴더의 C++(기본 `Source/<모듈>/DwoNative/`), `<모듈>.Build.cs`. 블루프린트 전용 프로젝트는 C++ 모듈(`Source/`, `.uproject`의 `Modules`)을 새로 만듦 |
| **DwoAssist** | 블루프린트의 모든 그래프를 정리하거나, 정리 안 된 그래프를 찾음(바꾸지 않음). 블루프린트 편집기의 dwookit 메뉴, 콘텐츠 브라우저 우클릭(여러 개), 에디터 콘솔 `DwoAssist.Format`·`DwoAssist.Check` | `Plugins/__DwoAssist` (숨김, 에디터 전용), 프로젝트·엔진에 Blueprint Assist가 없으면 `Plugins/__BlueprintAssist` (숨김). **프로젝트를 바꿈**: 정리를 실행한 블루프린트(저장) |
| **DwoBridge** | AI 에이전트(Claude Code, Copilot, Codex, Gemini CLI)가 MCP 도구로 이 프로젝트의 dwookit 결과(`dwookit_status`, DwoLens가 있으면 블루프린트 조회 `bp_*`)와 **열린 언리얼 에디터**(상태, 에셋, 레벨 액터, 속성 값, 출력 로그)를 읽게 하는 서버. 사용자가 편집을 허용하면 속성 값·액터·컴파일·PIE를 바꿈(바꿀 때마다 되돌릴 수 있음, 저장은 `save` 때만) | `Plugins/__DwoBridge` (숨김, 에디터 전용, 127.0.0.1에서만 들음). 에이전트 등록은 그 에이전트의 사용자 설정 |
| **DwoBuilder** | C++ 컴파일(`compile`)·패키지 빌드(`package`)를 바로 실행하고, push·merge·커밋 때 컴파일 → DwoLens 검사 → 패키지 빌드를 자동 실행 (Jenkins, 폐쇄망 지원) | 설치하면 Jenkins 작업과 `.git/hooks` (Jenkins 자체는 PC에 하나). 컴파일·패키지만 쓸 때는 설치 불필요 |

모든 도구는 선택 설치입니다. 프로젝트 연결은 도구와 별개로, `__dwookit` 폴더와 실행 파일을 만들고 git에서 숨기는 일만 합니다.

DwoLens와 DwoStateMonitor는 프로젝트를 읽기만 하며, 언제 떼어 내도 프로젝트는 그대로 동작합니다. 프로젝트를 바꾸는 도구는 DwoConvert와 DwoAssist이고, 사용자가 고른 블루프린트에 실행할 때만 바꿉니다(제거해도 생성된 C++, 전환하거나 정리한 블루프린트는 프로젝트 것으로 남음). DwoCanvas도 같은 방식으로 숨겨 설치하고 떼어 낼 수 있습니다. 다만 DwoCanvas로 만든 위젯은 DwoCanvas 없이 열면 깨지므로, DwoCanvas만 지울 때(`tool remove canvas`)는 그런 위젯이 남아 있으면 멈추고 목록을 보여 주며, 연결 해제(`uninstall`)는 위젯을 지울지 남길지 묻습니다(아래 [제거](#제거-uninstall), [DwoCanvas](#제공-도구-dwocanvas)).

> 이전 이름은 dwo-Forge(그 전에는 dwo-Lens)입니다. 이전 이름으로 연결한 프로젝트는 dwookit 명령을 처음 실행할 때(창에서 열 때 포함) 자동으로 옮겨집니다. 아래 [이전 이름에서 옮기기](#이전-이름에서-옮기기-dwo-forge-dwo-lens-1x)를 보세요.

## 시작하기 (3단계)

> **실행할 파일은 `dwookit.bat` 하나입니다.** 연결한 프로젝트에는 같은 일을 하는 `__dwookit.bat`이 생깁니다. `tools/`, `tests/` 안의 .bat은 직접 실행하지 않습니다(`tests/selftest.bat`은 개발용 검증).

1. dwookit를 받습니다. GitHub의 **Download ZIP**을 풀어도 되고 `git clone`해도 됩니다. 어느 폴더든 상관없습니다.
2. 받은 폴더의 **`dwookit.bat`을 더블클릭**합니다. 처음 한 번만 폴더를 등록하고 창을 빌드합니다(약 1분). 별도 설치 단계는 없습니다.
3. 창(런처)에서 프로젝트를 엽니다(`프로젝트 열기...`, 또는 프로젝트 폴더나 `.uproject`를 창에 **끌어다 놓기**). 함께 설치할 도구를 체크하고 **연결**을 누르면 끝입니다(DwoLens가 기본으로 체크되어 있습니다).

`dwookit.bat`에 프로젝트 폴더나 `.uproject`를 끌어다 놓아도 그 프로젝트로 바로 열립니다. 이미 연결된 프로젝트는 프로젝트 안의 `__dwookit.bat`을 더블클릭해도 창이 열립니다.

### 제거 (Uninstall)

도구 하나만 지우려면 런처의 도구 줄에서 `제거`(또는 `__dwookit.bat tool remove <도구>`)를 누릅니다. 프로젝트에서 dwookit를 모두 떼어 내려면 런처의 `연결 해제...`(또는 명령 팔레트 `Ctrl+K` → 연결 해제)를 누르거나 `__dwookit.bat uninstall`을 실행합니다. **플러그인을 먼저 따로 지울 필요가 없습니다.** 먼저 프로젝트를 검사해 dwookit가 남긴 것을 모두 보여 주고, 사용자가 정할 것만 물은 뒤 한 번에 지웁니다.

| 구분 | 내용 | 처리 |
|---|---|---|
| 플러그인 | `Plugins/__DwoLensInspector`, `__DwoStateMonitor`, `__DwoCanvas`, `__DwoCanvasRuntime` (dwo-Lens 1.x의 `__StateMonitor` 포함) | 항상 지움 |
| 실행 파일·연결 정보 | `__dwookit.bat`, `__dwookit/` (dwo-Lens 1.x의 `__dwo-lens.bat`, `__dwo-lens/` 포함) | 항상 지움 |
| git exclude | 연결할 때 넣은 dwookit 블록 | 항상 지움 (다른 내용은 그대로) |
| 테스트 잔여물 | `Content/DwoCanvasTests`, `Saved/DwoCanvasTests` (DwoCanvas 자동화 테스트가 남긴 빈 폴더·파일) | 항상 지움 |
| 프로젝트 파일 등록 | `.uproject`의 `Plugins` 항목(DwoStateMonitor, DwoCanvas, DwoCanvasRuntime), `Build.cs` 의존성(`DwoStateMonitor`, `DwoCanvasRuntime`, `DwoCanvasEditor`), `Config/DefaultDwoCanvas.ini`, 에디터 개인 설정의 모듈 기록 줄 | 원본을 백업한 뒤 해당 항목만 지움. 나머지 내용과 서식은 그대로 (`--keep-references`로 건너뜀) |
| DwoCanvas로 만든 위젯 | `canvas-import`가 만든 위젯 블루프린트·이미지(`T_DB_…`)와 가져오기 기록(`DwoCanvas/Records`) | **선택**: 삭제(`--delete-generated`) 또는 남김(`--keep-generated`). DwoCanvas 없이 열면 깨지므로 묻습니다 |
| 실행 기록 | `__dwookit/data`, `Saved/DwoCanvas` 리포트, 성능 캡처 CSV | **선택**: 보존(`--keep-data`, `%LOCALAPPDATA%\dwookit\uninstalled\<프로젝트>-<시각>`으로 이동) 또는 삭제(`--delete-data`) |
| 플러그인을 쓰는 코드 | `#include "StateMonitorSubsystem.h"`처럼 프로젝트 C++ 코드가 플러그인을 쓰는 줄 | 자동으로 고치지 않음. 목록을 보여 주고 확인을 받은 뒤(`--force`) 제거. 제거 후 그 줄을 지워야 빌드됨 |

- 편집한 프로젝트 파일의 원본은 `%LOCALAPPDATA%\dwookit\uninstalled\<프로젝트>-<시각>\backup`에 남습니다.
- 명령줄에서 선택 플래그를 주지 않으면 콘솔에서 묻습니다. 묻을 수 없는 환경(스크립트)에서 위젯 처리 방법이나 코드 사용 확인이 빠지면, 아무것도 바꾸지 않고 멈춥니다.
- `__dwookit.bat uninstall --plan-json`은 바꾸지 않고 검사 결과만 JSON으로 출력합니다(창의 제거 대화상자가 사용).
- 제거 뒤 다시 검사해 남은 것이 있으면 알립니다. git 프로젝트는 `git status`가 연결 전과 같은지도 확인합니다. `Saved/`, `Intermediate/`, `DerivedDataCache/`처럼 에디터가 원래 쓰는 폴더는 dwookit 파일만 지웁니다.

### 명령줄

창 없이 쓰려면 받은 폴더의 `dwookit.bat <명령> <프로젝트 폴더>`, 또는 연결된 프로젝트 안의 `__dwookit.bat <명령>`을 씁니다.

```bat
dwookit.bat connect "C:\Projects\MyGame"  :: 프로젝트 연결 (도구는 설치하지 않음)
__dwookit.bat                     :: 창 열기 (연결 전이면 연결)
__dwookit.bat help                :: 모든 명령을 도구별로 한 줄 설명과 함께 (-h, --help도 됨)

:: 도구 (lens, canvas, convert, assist, bridge, builder = DwoLens, DwoCanvas, DwoConvert, DwoAssist, DwoBridge, DwoBuilder. 전체 이름도 됨. statemonitor는 lens와 같음). 플러그인 도구는 엔진 버전별 첫 설치 때만 빌드로 몇 분 걸림
__dwookit.bat tools [--json]      :: 도구별 상태: 설치 안 됨 / 최신 / 업데이트 있음 / 프로젝트 자체 포함 / 이전 형식, PC 구성요소
__dwookit.bat tool install lens   :: 설치 (--runtime: DwoLens의 실행 중 관찰을 패키지 게임에도 포함)
__dwookit.bat tool update builder :: 업데이트.  tool update --all = 업데이트가 있는 도구 모두
__dwookit.bat tool remove canvas  :: 제거 (프로젝트가 아직 쓰고 있으면 거부, --force)
dwookit.bat attach "C:\Projects\MyGame"   :: dwo-Lens 방식: 연결 + DwoLens 설치

:: DwoLens
__dwookit.bat analyze             :: 아키텍처 리포트 + 품질 점검
__dwookit.bat verify              :: BP 전체 컴파일, 데이터 검증, 자동화 테스트
__dwookit.bat logs                :: Saved/Logs, Saved/Crashes 분석 (이전 실행 대비 새 오류)
__dwookit.bat smoke               :: 맵마다 -game -nullrhi로 띄워 Fatal·크래시·ensure·오류 검사
__dwookit.bat perf [맵]           :: CSV 프로파일러로 프레임 캡처, p95·히치를 예산과 비교
__dwookit.bat sizes               :: Content 용량, 하드 참조로 함께 로드되는 용량 (엔진 불필요)
__dwookit.bat trace [맵]          :: Unreal Insights 트레이스(.utrace) 기록
__dwookit.bat play [맵] [--mode standalone|pie|package] [--config Development|DebugGame|Debug|Shipping] [--build] [-- 게임 인자]   :: 게임 실행 (DwoStateMonitor 연결용). -- 뒤는 입력한 그대로 게임에 넘김
__dwookit.bat play --modes             :: 실행 방식마다 지금 실행할 수 있는지, 컴파일이 필요한지, 실행 중 관찰이 연결되는지 (--json)
__dwookit.bat sm-record [--port N] [--out 파일] [--seconds S]   :: 창 없이 실행 중인 게임의 상태를 JSON Lines로 녹화 (명령줄 전용)
__dwookit.bat bp add <경로> [...]  :: 블루프린트 추적 시작 (Content\...\BP_X.uasset, /Game/.../BP_X, 폴더: /Game/UI 또는 /Game/UI/)
__dwookit.bat bp remove <경로>     :: 추적 중지 (파일은 다음 export 때 지워짐)
__dwookit.bat bp list              :: 추적 목록, export 뒤 바뀐 블루프린트
__dwookit.bat bp export [--all]    :: 추적 중인 블루프린트 내보내기: 의사코드 .md + 전체 .json (에디터 닫고; 바뀐 것만, --all은 전부)
__dwookit.bat bp refresh [--from <폴더>]   :: 내보낸 파일로 의사코드·facts·AI 안내만 다시 씀 (에디터 열려 있어도 됨; --from은 에디터 메뉴가 내보낸 것을 가져옴)
__dwookit.bat ctx bp <이름>         :: 에이전트용 짧은 답: 파일·부분 파일, 오래됨 여부, C++ 전환 범위와 남는 이유
__dwookit.bat ctx refs <심볼>       :: 변수·함수·이벤트·디스패처를 읽고·쓰고·부르고·구현하고·묶는 곳 (추적 블루프린트 전체)
__dwookit.bat ctx find|stale|stats  :: 이름 검색, export 뒤 바뀐 것과 오래된 AI 설명, md로 줄인 크기
__dwookit.bat agent [status|on|off] :: 에이전트 안내(AGENT.md) 다시 쓰기, 상태, 안내 파일 켜기·끄기

:: DwoStateMonitor
__dwookit.bat sm-install [--runtime] | sm-remove [--force]   :: 예전 명령. sm-install은 tool install lens와 같고, sm-remove는 실행 중 관찰 플러그인만 뺌 (다음 tool update lens 때 다시 설치)

:: DwoCanvas
__dwookit.bat canvas-validate <파일>                  :: 디자인 파일 검사
__dwookit.bat canvas-import <파일> [--reset] [--doc 이름]  :: 위젯 블루프린트로 가져오기
:: canvas-install | canvas-remove [--force] 은 tool install|remove canvas와 같음

:: DwoBuilder (아래 'DwoBuilder')
__dwookit.bat compile            :: C++ 컴파일 (UnrealBuildTool, 에디터 대상). 에디터를 닫고 실행. 설치 불필요
__dwookit.bat package [--config DebugGame|Shipping]   :: 패키지 빌드 (RunUAT BuildCookRun). 구성 기본은 설정 build.configuration. 결과물은 최근 3개만 보관. 설치 불필요
dwookit.bat ci-bundle                     :: (인터넷 PC) Jenkins·Java·플러그인 오프라인 번들 만들기
dwookit.bat ci-install [--bundle <zip>] [--port N] [--offline]   :: 번들로 설치. 번들이 없으면 먼저 내려받아 만듦(--offline이면 번들만). ci-start / ci-stop / ci-status / ci-remove
__dwookit.bat ci-job [--remove]           :: 이 프로젝트의 CI 작업과 git 훅 등록 (해제) = tool install|remove ci
__dwookit.bat ci-hooks [--remove]         :: git 훅만 다시 설치 (clone·reset 뒤) 또는 제거
__dwookit.bat ci-trigger [--reason 내용] [--stages compile,lens,package]   :: 빌드 요청 (외부 이벤트 주입)

:: 관리
__dwookit.bat status | doctor     :: 연결 정보와 도구 상태 · 환경 점검
__dwookit.bat update              :: 연결 새로 고침(실행 파일, git 숨김) + 업데이트가 있는 도구 모두 업데이트
__dwookit.bat tools --catalog     :: 도구 카탈로그
__dwookit.bat uninstall           :: 한 번에 완전 제거. 기록·생성 위젯 처리를 물음 (--keep-data/--delete-data, --keep-generated/--delete-generated, --force)
```

- **인자 전달**: `__dwookit.bat`은 입력한 명령줄을 그대로 dwookit에 넘깁니다. `=`, `,`가 든 인자(`-StateMonitorPort=47740`)도 잘리지 않습니다. 공백이 있는 값은 따옴표로 감쌉니다(`"-Title=My Game"`). 받은 폴더의 `dwookit.bat <명령> <프로젝트>`는 아직 예전 방식이라 `play ... -- ...`와 `sm-record --out`은 프로젝트의 `__dwookit.bat`으로 실행합니다.
- **Git Bash**는 `/Game/...` 인자를 `C:/Program Files/Git/Game/...`으로 바꿔 넘깁니다. dwookit이 이런 경로를 알아보고 알려 줍니다. PowerShell이나 cmd에서 실행하거나, Git Bash에서는 `MSYS_NO_PATHCONV=1 ./__dwookit.bat bp add /Game/...`처럼 실행합니다.
- 예전 dwookit이 만든 `__dwookit.bat`은 스스로 새 버전으로 바뀌지 못하고 프로젝트 폴더에 `compile`, `verify` 같은 이름의 복사본을 남겼습니다. 이번 버전은 명령을 한 번 실행하면 `__dwookit.bat`을 바꾸고 그 복사본을 지웁니다.

창에서 실행한 명령의 출력은 하단 **실행 로그** 패널에 표시되고, `%LOCALAPPDATA%\dwookit\logs`에 파일로도 저장됩니다(최근 50개). 실패 알림의 **로그 파일 열기**로 바로 열 수 있습니다.

## 창 (런처)

명령어 대신 창에서 쓰려면 둘 중 하나를 실행합니다.

- dwookit 폴더의 **`dwookit.bat`을 더블클릭** → 런처에서 프로젝트를 열거나 창에 끌어다 놓기
- 연결된 프로젝트의 `__dwookit.bat`을 더블클릭

창 왼쪽은 **사이드바**입니다. 위에서부터 **홈**(런처), **PC 구성요소**, 설치한 **도구**(화면이 여러 개인 도구는 줄 오른쪽 화살표로 화면 목록을 접고 펼침. 연 도구는 펼쳐진 채로 시작), 맨 아래 **명령 검색**·**정보**·**접기**가 있습니다. `접기`를 누르면 아이콘만 남고(설정은 기억됨), 이름은 툴팁으로 보입니다. 창 폭이 좁으면 자동으로 접히고, 창은 960×620보다 작아지지 않습니다. 도구 아이콘은 홈 화면 썸네일과 같은 그림을 도구 색으로 표시합니다(DwoLens 돋보기, DwoStateMonitor 눈, DwoCanvas 팔레트, DwoBuilder 상자).

**홈(런처)** 은 카드 하나로 된 도구 라이브러리입니다(Meta Quest Developer Hub의 다운로드 화면과 같은 구성).

| 영역 | 내용 |
|---|---|
| 탭 | `모든 도구` · `설치됨 (n)` · `업데이트 (n)` |
| 필터 줄 | **프로젝트** 드롭다운(최근 프로젝트, `프로젝트 열기...`), 종류·엔진·버전 관리, **도구 검색**, `···` 프로젝트 메뉴(폴더 열기, 연결, 연결 새로 고침, 환경 점검, 상태 확인, 연결 해제) |
| 배너 | 연결 안 된 프로젝트: `연결만 하기`. 업데이트가 있으면 `모두 업데이트`, 엔진이 바뀌었으면 `연결 새로 고침` |
| 도구 항목 | 썸네일, 상태(설치됨·업데이트 있음·설치 안 됨·프로젝트에 포함·이전 형식), 이름, 설명, 범위와 설치 위치. 오른쪽에 주 버튼(`설치`·`업데이트`·`열기`)과 `···`(열기, 패키지 포함 설치, 업데이트, 제거, 자세히), 그 아래 버전(업데이트가 있으면 `설치 버전 → 최신 버전`) |
| 실행 로그 | 카드 아래 서랍. 명령이 시작되거나 실패하면 자동으로 열림 |

연결 안 된 프로젝트에서 도구의 `설치`를 누르면 연결과 설치를 함께 합니다. 항목을 두 번 누르면 그 도구를 엽니다. **PC 구성요소**는 `Jenkins (DwoBuilder)`(설치·시작·중지·번들 업데이트·제거, 계정, 이 Jenkins를 쓰는 프로젝트)와 `언리얼 엔진`(이 PC의 엔진 목록) 탭으로 나뉩니다. **정보**에는 버전, 문서, 도구 카탈로그가 있습니다.

**도구 화면**: 각 화면은 **탐색(왼쪽) · 본문(가운데) · 속성(오른쪽) · 하단 패널**로 나뉩니다. 패널은 끌어서 다시 배치할 수 있고 `보기 > 레이아웃 초기화`로 되돌립니다.

| 도구 | 화면 (단축키) | 내용 |
|---|---|---|
| - | 홈 (Ctrl+9) | 위 설명 |
| DwoLens | 대시보드 (Ctrl+1) | 프로젝트 상태 배너, KPI 카드(새 문제, 아키텍처 문제, BP 복잡도, 테스트 통과율, 로그 오류, 맵 스모크, 프레임 p95, 콘텐츠 용량, DwoStateMonitor)와 실행별 추세선, 검사별 최근 10회 결과, 주요 문제, 시작하기 체크리스트 |
| DwoLens | 아키텍처 (Ctrl+2) | 왼쪽 탐색은 기본이 **위치** 보기: 소스 코드(Source) · 콘텐츠(/Game) · 프로젝트 플러그인(Plugins) · 엔진·외부로 나눈 뒤 실제 폴더 트리를 따라가며, 폴더마다 항목 수와 문제 수, 항목마다 종류(C++, BP, 위젯 BP, DataTable 등)를 표시. 클래스는 `상속` 보기로, BP 호출·에셋 참조·모듈 의존성은 `연결 수 순` 목록으로 바꿀 수 있음. 가운데는 클래스 계층·BP 호출·에셋 참조·모듈 의존성 **노드 그래프**(이동·확대·미니맵·F 전체 보기), 품질 점검 표. **기능** 보기는 클래스가 하는 일을 게임의 말로 보여 줌: `점프`, `이동`, `상호작용`, `문 열기`처럼 **기능**을 먼저 나열하고(플레이어 기능 / 엔진·내부 동작), 기능을 펼치면 그 기능을 시작하는 **시작점**(입력 눌림·뗌, 터치 버튼, 타이머, 착지 같은 엔진 콜백), 고르면 기능 개요 그래프(기능 → 시작점 → 함수 → 핵심 함수 → 경우)와 속성 패널의 핵심 함수·경우(조건 → 하는 일)·상태(바꿈/읽음)·닿는 클래스. 시작점을 고르거나 그래프에서 더블클릭하면 그 시작점의 **로직**(호출, 값 설정, 분기 참/거짓, 반복, 형변환, 스폰)을 위에서 아래로 그림. BP 이벤트가 부르는 C++ 함수는 그 본문까지 이어서 펼치고(점선 `내부`), 부모 C++ 클래스와 자식 BP를 함께 봄. 기능 이름과 묶음은 함수·이벤트 이름(DoJumpStart → 점프), 호출 관계, 함께 쓰는 상태 변수로 추론하고(LLM·네트워크 없음), C++ 쪽은 소스 패턴(BindAction, AddDynamic, SetTimer, 오버라이드, if/for)으로 읽은 추정 |
| DwoLens | 문제 (Ctrl+3) | 모든 검사의 최신 실행에서 모은 문제. 심각도·범주 필터, 묶기, **NEW**(이전 실행 대비), 무시(기준선) |
| DwoLens | 검증 (Ctrl+4) | 단계 카드, 자동화 테스트 트리, 최근 10회 결과 띠, **새 실패·불안정(flaky) 테스트**, 맵 스모크 결과 |
| DwoLens | 로그 (Ctrl+5) | 지문으로 묶은 로그 그룹, 횟수 추세, 처음·마지막 발생, 콜스택, 크래시 |
| DwoLens | 성능·용량 (Ctrl+6) | 프레임 시간 차트(예산선·스레드별), p95 추세, 히치 / 폴더별 용량 트리맵, 큰 에셋, 함께 로드되는 용량 / Insights 트레이스 열기 |
| DwoLens | 실행 기록 (Ctrl+8) | 실행별 단계 띠, 두 실행 **비교**(지표 변화, 새로 생긴·해결된 문제, 결과가 바뀐 테스트), 결과 파일 |
| DwoStateMonitor | DwoStateMonitor (Ctrl+7) | 실행 중인 게임의 상태를 실시간으로 표시 (아래 '제공 도구: DwoStateMonitor') |
| DwoCanvas | DwoCanvas (Ctrl+0) | 디자인 파일 고르기(열기 대화상자 또는 `*.dwocanvas.json` 끌어다 놓기), 검사·가져오기·초기화하고 가져오기, 최신 리포트 요약 (아래 '제공 도구: DwoCanvas') |
| DwoBuilder | DwoBuilder | **로컬 빌드**: 컴파일·패키지 실행, 최근 실행, 오류 목록(파일·줄), 리포트·전체 로그·결과물 폴더. **자동 빌드**: Jenkins 빌드 목록·결과·실시간 로그, `지금 빌드`(단계 선택), 작업 설정 다시 적용. Jenkins 관리는 런처의 PC 구성요소. 설치하지 않아도 런처에서 열어 로컬 빌드를 쓸 수 있음 |

- **명령 팔레트 (Ctrl+K)**: 화면 이동, 검사 실행, 도구 설치·업데이트·제거, DwoCanvas 검사·가져오기, 리포트 저장을 검색해서 실행합니다.
- **뒤로·앞으로**: 화면과 그 안의 선택(클래스, 기능, 문제, 테스트, 로그, 실행)을 브라우저처럼 기억합니다. `Alt+←`/`Alt+→`, 마우스 뒤로·앞으로 버튼, 메뉴 막대의 화살표.
- **그 밖의 단축키**: `Ctrl+F` 이 화면의 검색 칸, `Ctrl+B` 사이드바 접기, `Ctrl+O` 프로젝트 열기, `F5` 실행 결과 다시 읽기, `F1` 단축키 목록(도움말 > 단축키).
- **도구 메뉴**: 도구마다 열기·설치·업데이트·제거, `모든 도구 업데이트`, 프로젝트 연결·새로 고침·연결 해제.
- **상태 표시줄**: 실행 중인 명령과 진행 상황(취소), 오류·경고 수, DwoStateMonitor 연결 상태.
- **대기열**: 실행 중에 다른 명령을 누르면 대기열에 들어가 차례로 실행됩니다. 끝나면 알림이 뜨고 결과로 이동할 수 있습니다.

### 분석 리포트 (`report.html`)

`analyze`(와 Live Lens) 결과의 `out/report.html`은 **파일 하나로 된 대화형 리포트**입니다. 왼쪽에서 볼 것을 고르고(검색 가능) 오른쪽에서 그것만 봅니다. 네트워크 없이 열립니다.

작성 원칙 (대화형 보고서의 파라미터·연쇄 필터·연동·드릴다운, 보고서 작성 모범 사례 참고):
- **결론 먼저**: 요약 첫 줄이 판정, 심각도별 건수, 이전 분석 대비 새 문제·해결 건수입니다. 그 아래 먼저 확인할 문제와 조치가 옵니다.
- **숫자는 목록으로 이어짐**: 요약 카드, 막대, 사이드바 항목을 누르면 그 조건으로 걸러진 목록이 열립니다.
- **조건은 주소에**: `#classes?role=character&top=/Game/Characters`처럼 필터·정렬이 주소에 남아 북마크·공유할 수 있습니다. 폴더 필터는 상위 폴더를 고르면 하위 폴더 목록이 바뀝니다(연쇄).
- **문제마다 무엇·어디·왜·어떻게**: 규칙별 영향과 조치(`RULE_INFO`), 대상(클래스로 이동), 새 문제인지 표시.
- 단위를 붙이고(개·건·회), 제목은 명사로, 같은 개념은 같은 용어로 씁니다. 빈 목록은 "0건"처럼 사실만 적습니다.

| 왼쪽 | 오른쪽 |
|---|---|
| 요약 | 판정·건수·이전 대비 변화, 먼저 확인할 문제(조치 포함), 역할별 클래스 막대, 행동이 많은 클래스, 기본 맵 흐름 |
| 문제 (규칙별) · 문제 전체 | 심각도·규칙·변화(새 문제/이전부터)·내용 필터, 정렬. 문제를 누르면 영향·조치·대상 목록. 해결된 문제 목록 |
| 클래스 (역할별) · 클래스 전체 | 역할·종류(BP/C++)·폴더 → 하위 폴더·이름 필터, 행동·참조하는 대상·참조되는 곳·PIE 확인 열 정렬. 클래스를 누르면 부모, 관련 문제, 참조 관계 표, 행동(진입점 → 단계 트리) |
| 게임 흐름 (레벨·게임 모드·게임 인스턴스) | 흐름 다이어그램. 깊이 1~6, 호출·참조 포함 여부, 잎 객체 묶음(눌러서 펼침), 단계별 재생. 노드를 누르면 아래 패널에 그 객체의 역할·행동·연결 수(연동), 더블클릭하면 클래스로. 노드·선에 마우스를 올리면 설명. 처음에는 노드 45개 이하가 되도록 깊이를 고릅니다 |
| 품질 | 블루프린트 복잡도(기준 초과 먼저), 미사용 에셋, 이름 규칙 위반. 전체 수와 수록 수를 함께 표시 |
| 파일 분석 · 모듈 | 추적 중인 블루프린트의 설명(구성, 행동과 흐름, C++ 본문), 모듈 의존성 |

모든 표와 다이어그램을 한 페이지에 펼친 이전 형식은 `report-classic.html`로 함께 남고, 종합 리포트 저장은 이 형식을 씁니다.

**검증·로그·스모크 리포트**도 같은 원칙과 같은 필터·표 코드(`lens_report.JS_COMMON`)를 씁니다(`tools/lens_report_runs.py`).

| 검사 | 요약 | 목록·상세 |
|---|---|---|
| `verify` | 판정, 실패한 단계·테스트 수, 단계 카드, 실패한 테스트와 첫 오류 | 테스트 탐색(결과·묶음·이름 필터), 단계별 오류·경고 그룹(심각도·카테고리·새 문제·메시지 필터) |
| `logs` | 판정, Fatal·Error·Warning 건수, 이전 대비 새 그룹·새 크래시, 먼저 확인할 오류, 카테고리별 횟수 막대(누르면 그 카테고리 목록) | 문제 탐색(심각도·카테고리·새 문제·메시지), 그룹(메시지, 이어진 줄, 위치), 크래시 콜스택, 읽은 파일 |
| `smoke` | 판정, 실패한 맵, 판정 기준, 맵 카드(판정 필터) | 맵별 수치, 오류·경고 그룹, 크래시, 로그 경로 |

성능·용량·트레이스 리포트는 한 페이지 그대로입니다.

### HTML 리포트 저장

| 버튼 / 명령 | 결과 |
|---|---|
| 실행 기록 > 속성 `HTML 저장` | 선택한 실행의 `report.html`(대화형, 파일 하나)을 원하는 위치에 저장 |
| `파일 > 종합 리포트 저장...` | DwoLens 검사마다 최신 실행의 리포트를 표지와 함께 HTML 파일 하나로 저장 (미완료 실행은 제외) |
| `dwookit-gui.exe --project <폴더> --export-report <파일.html>` | 창 없이 종합 리포트 생성 (자동화·CI용) |

처음 실행할 때 Visual Studio C++ 도구로 한 번 빌드합니다(약 1분, `%LOCALAPPDATA%\dwookit\gui-cache`). GUI는 `tools/dwookit.ps1`을 그대로 실행하고 같은 결과 파일을 읽으므로 명령줄과 결과가 같습니다.

## 제공 도구: DwoStateMonitor

DwoLens의 세부 기능입니다. 실행 중인 게임의 상태를 dwookit 창으로 실시간 전송하는 런타임 플러그인 DwoStateMonitor를 DwoLens와 함께 설치·업데이트·제거합니다(DwoLens의 에디터 플러그인과 달리 패키지 게임에 들어갈 수 있어서 플러그인만 따로 둡니다). **프로젝트 코드 없이** 동작합니다.

```bat
__dwookit.bat tool install lens            :: 실행 중 관찰은 에디터·PIE 전용 (기본). 패키지 빌드에 영향 없음
__dwookit.bat tool install lens --runtime  :: 패키지 게임에도 포함. C++ 프로젝트는 다음 패키지부터 들어감(프로젝트 파일 수정 없음), BP 전용은 .uproject 등록 필요
__dwookit.bat tool remove lens             :: 함께 제거. 프로젝트 코드가 DwoStateMonitor를 참조 중이면 거부 (--force로 강제)
__dwookit.bat play [맵]              :: 독립형 게임 창을 띄움 (DwoStateMonitor가 자동 연결)
__dwookit.bat play --mode pie        :: 에디터를 열고 준비되면 Play(PIE)를 누름
__dwookit.bat play --mode standalone --config DebugGame --build   :: DebugGame으로 컴파일한 뒤 독립형 실행
__dwookit.bat play --mode package --config Shipping              :: 패키지 게임 실행 (Shipping은 -StateMonitorLive=1을 붙임)
__dwookit.bat play /Game/Maps/L_X -- -StateMonitorPort=47740 -ResX=1920 -ResY=1080   :: -- 뒤 인자는 그대로 게임에
__dwookit.bat sm-record --port 47740 --seconds 30   :: 창 없이 녹화 (명령줄 전용)
```

- **실행 방식(`--mode`)과 구성(`--config`)**: 창에서는 `게임 실행` 버튼 옆 화살표(또는 `실행 › 게임 실행 방식`)에서 고르고, 고른 방식은 프로젝트마다 기억합니다. 메뉴는 방식마다 지금 실행할 수 있는지와 실행 중 관찰이 연결되는지 보여 주고, 연결되지 않으면 이유와 고치는 버튼(패키지용으로 설치, 패키지 빌드)을 보여 줍니다.

  | 방식 | 실행하는 것 | 구성 | 실행 중 관찰 |
  |---|---|---|---|
  | 독립형 (`standalone`, 기본) | 에디터 실행 파일로 게임만 띄움(`-game`) | Development, DebugGame, Debug | 기본 설치로 연결 |
  | PIE (`pie`) | 에디터가 프로젝트(와 맵)를 열고 준비되면 Play를 누름. 이번 실행에만 Python 플러그인을 켜고(`-EnablePlugins`) `__dwookit/play/pie.py`를 실행. 프로젝트 파일은 그대로 | Development, DebugGame, Debug | 기본 설치로 연결 |
  | 패키지 게임 (`package`) | 가장 최근 패키지(dwookit `package` 결과, `Packaged\Windows`, `Saved\StagedBuilds\Windows`, 설정 `play.packageDirs`) | Development, DebugGame, Shipping | `tool install lens --runtime` 뒤 다시 패키징해야 연결. Shipping은 `-StateMonitorLive=1`을 자동으로 붙임 |

  - **DebugGame**은 프로젝트 코드만 디버그 빌드입니다(엔진은 최적화). 에디터 대상(`<프로젝트>Editor`)을 그 구성으로 컴파일한 적이 없으면 `--build`로 먼저 컴파일합니다(창에서는 `컴파일 후 실행`). 블루프린트 전용 프로젝트에는 디버그할 코드가 없어 Development만 씁니다.
  - **Debug**는 엔진까지 디버그 빌드라, 소스로 빌드한 엔진에서만 됩니다. 런처로 설치한 엔진에는 Debug 실행 파일이 없어 `사용 불가`로 표시합니다.
  - **PIE**는 이 프로젝트를 연 에디터가 이미 있으면 실행하지 않습니다(같은 에셋을 두 에디터가 열게 되므로). 그 에디터에서 Play를 누르세요.
  - **패키지 게임**이 없으면 `package --config <구성>`으로 만들라고 알려 줍니다(창에서는 `패키지 빌드`). 패키지가 DwoStateMonitor 설치보다 오래됐으면 들어 있지 않을 수 있다고 알립니다.
- `play`는 창 크기 인자(`-ResX`, `-ResY`, `-fullscreen`)가 없으면 1280×720으로 띄웁니다(PIE 제외). 시작하기 전에 상태 모니터 포트(기본 47731, `-StateMonitorPort=N`)를 어느 프로세스가 듣고 있는지 알려 줍니다. dwookit 창이 열려 있으면 창이 47731을 잡고 있어서 나중에 시작한 게임의 상태도 창으로 갑니다.
- **`sm-record`(명령줄 전용)**: 창 없이 실행 중인 게임의 상태를 JSON Lines로 저장합니다(창의 녹화와 같은 형식, 창의 '녹화 열기'로 다시 봄). `--seconds`는 게임이 연결된 뒤 녹화할 시간(기본 30, 0이면 게임을 닫을 때까지), `--wait`는 연결을 기다리는 시간(기본 120)입니다. 결과는 `__dwookit/data/statemonitor/state-<시각>.jsonl`(또는 `--out`). 포트를 다른 프로세스가 잡고 있으면 이름과 pid, 다른 포트를 쓰는 방법을 알려 주고 종료 코드 3, 게임이 연결되지 않으면 2로 끝납니다.
- **보내는 값**: 맵(TMap)의 키는 경로에 읽을 수 있는 그대로 들어갑니다(`$/Counters/key:Gold/Value`, `/`는 `~1`, `~`는 `~0`). 64자를 넘거나 제어 문자가 든 키만 해시(`key:#...`)로 바꿉니다. 위젯이 가진 자기 자식 위젯 참조(BindWidget 멤버)는 보내지 않습니다(위젯 트리 전체가 상태에 섞이던 문제).

### 사용 순서

1. 런처의 도구 목록에서 DwoLens를 설치하거나 업데이트합니다(`tool install lens`, 예전에 설치한 DwoLens는 `tool update lens`). `.uproject`는 수정하지 않으며 `Plugins/__DwoStateMonitor`는 git에서 숨겨집니다.
2. dwookit 창을 열고 DwoLens의 **실행 중 관찰** 화면(Ctrl+7)으로 갑니다. 창은 `127.0.0.1:47731`에서 기다립니다.
3. 에디터에서 **Play(PIE)** 하거나, `게임 실행` 버튼(`play`)으로 게임을 띄웁니다. 버튼 옆 화살표에서 독립형·PIE·패키지 게임과 Development·DebugGame 등을 고릅니다. 게임이 시작되면 자동으로 연결됩니다(PIE 클라이언트가 여럿이면 각각 세션으로 표시).
4. GameInstance, GameMode, GameState, PlayerController, PlayerState, Pawn과 컴포넌트, HUD가 노드로 나타나고, 값이 바뀌면 깜빡입니다. 기본은 프로젝트(BP·C++)가 선언한 프로퍼티만 보내며, `엔진 프로퍼티 포함`을 켜면 전체를 보냅니다.
5. 그 밖에 볼 객체는 왼쪽 **관찰할 클래스 › 목록에서 고르기**로 고릅니다. 프로젝트의 블루프린트·위젯·C++ 클래스가 폴더 트리로 나오고, 체크한 클래스의 객체(액터, 컴포넌트, 위젯, 런타임에 만든 UObject)를 최대 16개씩 관찰합니다. 목록은 프로젝트의 `__dwookit/sm-watch.txt`에 저장되고, 게임이 시작할 때 플러그인이 직접 읽으므로 창을 나중에 열어도, 게임 화면의 모니터만 켜도 적용됩니다.
6. **참조 깊이**(0~4, 기본 1): 관찰한 객체가 프로퍼티로 가리키는 런타임 객체(무기, 타깃, 인벤토리 항목, 위젯 ...)를 그 깊이만큼 따라가 함께 관찰합니다. 에셋·클래스는 따라가지 않습니다. 소스 이름은 `PC0.Pawn.CurrentWeapon`처럼 따라간 경로입니다.

### 보는 방법

| 보기 | 내용 |
|---|---|
| 객체 그래프 | 상태 소스마다 노드 하나. 실선은 소유(컨트롤러→Pawn→컴포넌트), 점선은 프로퍼티가 가리키는 참조. 방금 바뀐 필드는 노란색 |
| 상태 전이 | 열거형·bool·이름·작은 정수 필드를 상태 머신으로 표시. 현재 상태는 초록색 테두리와 경과 막대, 전이선 두께와 라벨은 전이 횟수, 방금 일어난 전이는 깜빡임 |
| 속성 | 현재 값 트리(이전 값 툴팁), 변경 이력, 상태 필드 목록, JSON |
| 타임라인 (하단) | 소스별 변경 표시, 선택한 상태 필드의 값 구간. 재생 위치를 끌면 그 시점의 값으로 모든 보기가 바뀜. 이전·다음 변경으로 이동 |
| 이벤트 (하단) | 모든 변경을 시간 역순으로. 클릭하면 그 시점으로 이동 |

- **대상 추가**: 목록에서 고르는 것 외에, Blueprint에서 `Watch State Object`(객체) 또는 `Submit State Snapshot`(구조체) 노드로 직접 추가할 수도 있습니다. `sm-watch.txt`는 한 줄에 `클래스 이름 [최대 개수]`입니다(예: `BP_Enemy_C 4`).
- **녹화**: 받은 메시지를 JSON Lines로 저장하고 나중에 다시 열어 같은 화면으로 볼 수 있습니다.
- **명령줄 스위치(게임)**: `-StateMonitorPort=N` 다른 포트, `-StateMonitorLive=0` 연결 끔, Shipping 빌드는 `-StateMonitorLive=1`일 때만 연결.
- 자세한 API와 프로토콜은 [plugin/DwoStateMonitor/README.md](plugin/DwoStateMonitor/README.md)에 있습니다.

설치하면 `analyze`가 제출 지점을 찾고 `verify`가 `StateMonitor.*` 테스트를 함께 실행합니다.

**StateMonitor에서 이름이 바뀌었습니다.** 플러그인·모듈 이름만 `DwoStateMonitor`이고 클래스·헤더 이름(`UStateMonitorSubsystem` 등)은 그대로입니다. 저장된 블루프린트의 `/Script/StateMonitor` 참조는 플러그인의 CoreRedirects가 새 모듈로 연결합니다. C++ 프로젝트는 `Build.cs`의 `"StateMonitor"`를 `"DwoStateMonitor"`로 바꿔야 하며, `status`와 `doctor`가 남은 곳을 경고합니다.

## 제공 도구: DwoCanvas

Figma·HTML 변환기·직접 작성 등 어디서 왔든 같은 형식(`dwocanvas/2`)의 디자인 파일 `*.dwocanvas.json`을 UMG **위젯 블루프린트 디자이너 트리**로 만듭니다. 다시 가져오면 디자인이 바뀐 곳만 갱신하고, UE에서 고친 위젯은 유지합니다. 예전 `designbridge/1` JSON도 읽습니다.

```bat
__dwookit.bat canvas-install                          :: Plugins/__DwoCanvas와 __DwoCanvasRuntime에 설치 (미리 빌드한 에디터 바이너리 포함, git에서 숨김)
__dwookit.bat canvas-validate Shop.dwocanvas.json      :: 스키마·규칙 검사 (엔진 불필요, 몇 초)
__dwookit.bat canvas-import Shop.dwocanvas.json        :: 가져오기. 리포트 경로를 출력
__dwookit.bat canvas-import Shop.dwocanvas.json --reset --doc Shop   :: UE 수정분까지 덮어쓰기, 문서 하나만
__dwookit.bat canvas-remove                           :: 제거 (Content의 .uasset이 DwoCanvasRuntime을 쓰면 거부, --force로 강제)
```

- **설치 방식은 DwoStateMonitor와 같습니다.** 원본은 dwookit의 `plugin/DwoCanvas`와 `plugin/DwoCanvasRuntime`에 있고, `canvas-install`(`tool install canvas`)이 플러그인 두 개로 복사합니다(둘 다 git에서 숨김). `canvas-remove`와 `uninstall`이 둘 다 지웁니다.
  | 설치 위치 | 모듈 | 들어가는 곳 |
  |---|---|---|
  | `Plugins/__DwoCanvas` | `DwoCanvasEditor` (가져오기, 커맨드릿, 메뉴, 자동화 테스트) | 에디터만. 코드와 에셋은 패키지에 들어가지 않음(런타임이 패키지에 들어갈 때는 언리얼이 이 플러그인의 `.uplugin`과 설정만 함께 넣어 로그에 `Mounting Project plugin DwoCanvas`가 보이지만, 아무것도 로드하지 않음) |
  | `Plugins/__DwoCanvasRuntime` | `DwoCanvasRuntime` (`UDwoCanvasShape`, `UDwoCanvasFrame`, `FDwoCanvasShapeStyle`, 머티리얼 `/DwoCanvasRuntime/Materials/M_DwoCanvasShape`) | 에디터에서는 항상 로드. 패키지에는 쓰는 곳이 있을 때만 |
- **런타임은 쓰는 곳이 있을 때만 패키지에 들어갑니다.** `Content`의 에셋(테스트 잔여물 `Content/DwoCanvasTests` 제외)이나 프로젝트 `Build.cs`가 `DwoCanvasRuntime`을 쓰면 `Plugins/__DwoCanvasRuntime/DwoCanvasRuntime.uplugin`의 `EnabledByDefault`를 켜고, 없으면 끕니다. 설치·업데이트 직후, `canvas-import` 뒤, `package` 직전에 다시 정하고 `package`는 결과를 한 줄로 알려 줍니다. 그래서 위젯에 DwoCanvas 위젯을 하나도 쓰지 않는 프로젝트의 패키지는 DwoCanvas를 마운트하지 않습니다. 에디터에서 DwoCanvas 위젯을 직접 넣은 뒤 언리얼 에디터의 플랫폼 메뉴로 패키징한다면, 먼저 `doctor`나 `package`를 한 번 실행해 설정을 갱신하세요.
- **0.2 이하(플러그인 하나)에서 바뀐 점.** 모듈 이름은 그대로(`/Script/DwoCanvasRuntime`)라서 저장된 위젯 블루프린트는 그대로 열립니다. 모양 머티리얼만 `/DwoCanvas/Materials/M_DwoCanvasShape`에서 `/DwoCanvasRuntime/Materials/M_DwoCanvasShape`로 옮겼고, 런타임 플러그인의 CoreRedirects가 이전 경로를 새 경로로 연결합니다. 다시 가져올 때 이전 경로로 기록된 위젯도 "UE에서 고친 위젯"으로 잘못 보지 않습니다. 예전 설치는 런처에 "런타임 플러그인 분리 → 업데이트"로 표시되고, `tool update canvas`(또는 `모두 업데이트`)가 두 플러그인으로 바꿉니다.
- 생성된 위젯은 런타임 모듈 `DwoCanvasRuntime`(`UDwoCanvasShape`, `UDwoCanvasFrame`)을 씁니다. `canvas-remove`는 그런 에셋이 남아 있으면 멈추고 목록을 보여 줍니다(`--force`로 강제). `uninstall`은 멈추지 않고 위젯을 지울지 남길지 묻습니다. 그 위젯을 여는 다른 PC에도 DwoCanvas를 설치해야 합니다.
- 2.0.0이 `Plugins/DwoCanvas`에 설치한 것은 다음 명령 때 `Plugins/__DwoCanvas`로 옮겨지고, 업데이트로 두 플러그인이 됩니다.
- Blueprint 전용 프로젝트도 미리 빌드한 에디터 바이너리가 들어가서 에디터가 컴파일 없이 열립니다.
- `canvas-import`는 `UnrealEditor-Cmd <uproject> -run=DwoCanvasImport -File=<json> [-ResetOverrides] [-Doc=<이름>]`를 실행합니다. 오류가 없으면 종료 코드 0이고, 리포트는 `<프로젝트>/Saved/DwoCanvas/Reports/*.txt`에 저장됩니다. 에디터를 닫고 실행하세요. 리포트에 오류가 없는데 종료 코드가 0이 아니면 Unreal이 리포트 밖에서 남긴 오류(예: 컴파일되지 않는 다른 Widget Blueprint)이므로, 엔진 로그의 `Error:` 줄을 최대 10개와 로그 경로를 보여 줍니다.
- `canvas-validate`는 `python -m dwocanvas validate <파일> [--json]`(`PYTHONPATH=canvas/python`)를 실행합니다.
- 창에서는 **DwoCanvas** 화면(Ctrl+0)에서 같은 일을 합니다. 디자인 파일을 창에 끌어다 놓으면 바로 그 화면으로 열리고, 명령 출력은 하단 실행 로그에, 최신 리포트의 상태·개수·쓴 에셋·오류와 경고는 본문에 요약됩니다.
- 사용법과 매핑 규칙: [plugin/DwoCanvas/README.md](plugin/DwoCanvas/README.md) · 설계(스키마 우선 구조): [canvas/docs/SchemaFirstArchitecture.md](canvas/docs/SchemaFirstArchitecture.md)

## 이전 이름에서 옮기기 (dwo-Forge, dwo-Lens 1.x)

이름이 dwo-Lens 1.x → dwo-Forge → dwookit 순서로 바뀌었습니다. dwookit은 두 이전 이름이 남긴 것을 스스로 옮깁니다. 프로젝트에 대해 어떤 명령이든(창에서 프로젝트를 여는 것 포함) 처음 실행할 때:

| dwo-Forge | dwo-Lens 1.x | dwookit |
|---|---|---|
| `__dwo-forge/` | `__dwo-lens/` | `__dwookit/`로 이름 변경, 실행 기록·설정·연결 정보 유지. 에디터가 쓰고 있는 파일은 다음 명령 때 옮김 |
| `__dwo-forge.bat` | `__dwo-lens.bat` | `__dwookit.bat` 설치. 옛 실행 파일이 실행 중이면 한 번만 새 실행 파일로 넘겨 주는 파일로 바뀐 뒤 스스로 지워짐 |
| git exclude의 `dwo-forge managed` 블록 | `dwo-lens managed` 블록 | `dwookit managed` 블록으로 교체 |
| `CLAUDE.local.md`의 `dwo-forge managed` 블록, `.github/instructions/dwo-forge.instructions.md` | - | `dwookit` 블록과 `dwookit.instructions.md`로 교체 (직접 쓴 줄은 유지) |
| DwoBuilder git 훅 (`dwo-forge-ci-hook`, `*.dwo-forge-orig`) | - | 표시와 보관 파일 이름을 `dwookit`으로 변경 |
| `%LOCALAPPDATA%\dwo-Forge` | `%LOCALAPPDATA%\dwo-Lens` | `%LOCALAPPDATA%\dwookit` (캐시, 창 설정, 보존한 실행 기록) |
| 환경 변수 `DWO_FORGE_HOME` | `DWO_LENS_HOME` | `DWOOKIT_HOME` (옛 변수도 계속 읽음. `dwookit.bat`은 `DWO_FORGE_HOME`이 있으면 새 위치로 맞춰 둠) |
| - | `Plugins/__StateMonitor` | `tool update lens` 때 같은 모드의 `Plugins/__DwoStateMonitor`로 교체 |

- `tools/forge.ps1`(dwo-Forge), `tools/lens.ps1`(dwo-Lens)은 옛 실행 파일, 이름 변경 전에 빌드된 DwoLensInspector 플러그인, 옛 git 훅을 위해 `tools/dwookit.ps1`로 넘겨 주기만 합니다.
- 프로젝트에 설치된 플러그인(DwoLensInspector, DwoStateMonitor)은 다음 `update` 때 새 폴더 이름(`__dwookit`)을 쓰는 버전으로 바뀝니다. 그 전까지 Live Lens 기록과 관찰 목록은 옛 폴더에 쓰일 수 있고, 다음 명령 때 옮겨집니다.
- Jenkins 작업 이름 접두사가 `dwookit`으로 바뀌었습니다. `ci-job`을 다시 실행하면 새 이름의 작업이 만들어지며, 옛 `dwo-forge-…` 작업은 Jenkins에서 직접 지웁니다.
- `uninstall`은 새 이름과 옛 이름을 모두 지웁니다.

## 검증 (QA)

```bat
tests\selftest.bat "C:\Projects\MyGame"                :: 단위·정적·GUI·전체 명령 왕복 (격리 복사본에서, DwoCanvas 포함)
tests\selftest.bat "C:\Projects\MyGame" -SkipPluginBuild  :: 플러그인 소스 빌드(RunUAT BuildPlugin, 플러그인마다 2분 안팎)를 건너뜀
python -m unittest discover -s tests                   :: 엔진 없이 도는 테스트 (Python 도구, 이전·DwoCanvas 명령 규칙)
python tests\stress.py                                    :: 대형 분석·100만 줄 로그·깊은 그래프
powershell -File tests\package_check.ps1 -Source <폴더> -Name pkg -Config Shipping [-InstallStateMonitor]
```

결과와 발견·수정한 결함은 [docs/QA-REPORT.md](docs/QA-REPORT.md)에 있습니다. 결과 파일은 `.qa/`(git 제외)에 생깁니다.

### 전제 조건

- 형상관리는 선택입니다. git 저장소인 프로젝트는 dwookit 파일을 `.git/info/exclude`로 숨기고, 상위 폴더 저장소 안에 있으면 그 저장소의 exclude에 프로젝트 경로를 붙여 숨깁니다. git이 없는 프로젝트는 숨길 대상이 없으므로 exclude를 쓰지 않습니다. (DwoCanvas는 예외로 숨기지 않습니다.)
- Epic Launcher 또는 소스 빌드로 프로젝트의 `EngineAssociation` 엔진이 설치되어 있어야 합니다.
- Python 3.10 이상. git은 git 프로젝트일 때만 필요합니다.
- 창(GUI)을 쓰려면 Visual Studio 2022(C++ 데스크톱 개발 워크로드). UE C++ 개발 환경이면 이미 있습니다.
- C++ 프로젝트는 에디터 바이너리가 빌드된 상태여야 Commandlet이 실행됩니다.

## 프로젝트에 생기는 것

연결만 하면 `__dwookit.bat`과 `__dwookit/`만 생기고, 도구를 설치할 때마다 그 도구의 것이 추가됩니다.

```
A/
├─ __dwookit.bat                # 실행 파일 (dwookit 설치 폴더의 도구를 실행)
├─ __dwookit/
│  ├─ home.txt                    # dwookit 설치 폴더 위치
│  ├─ state.json                  # 연결 정보 (버전, 형상관리 방식, 연결 전 git 상태)와 도구별 설치 기록 (tools)
│  ├─ ci.json                     # (DwoBuilder 설치 시) Jenkins 작업, 훅, 설치 버전
│  ├─ data/runs/<id>/             # DwoLens 실행별 raw · out · run.json · 로그
│  ├─ data/canvas/                # canvas-import 엔진 로그, 마지막 가져오기 (last.json)
│  ├─ data/assist/                # (DwoAssist) 그래프 정리·검사 결과 (check-<시각>.md/.json, latest-*.json)
│  ├─ data/bridge/calls.jsonl     # (DwoBridge) MCP 호출 기록
│  ├─ data/bridge/endpoint.json   # (DwoBridge) 에디터가 열려 있는 동안 플러그인의 포트·세션 토큰 (닫으면 지움)
│  ├─ bridge.json                 # (DwoBridge) 등록한 에이전트
│  ├─ bp-track.txt                # (bp add) 추적 중인 블루프린트 목록
│  ├─ blueprints/                 # (bp export) 블루프린트별 폴더: <이름>.md 의사코드, <이름>.json 전체, 큰 것은 parts/,
│  │                              #   <이름>.html·.explain.json 사람이 읽는 설명, index.html
│  ├─ context/AGENT.md            # 에이전트 안내 (읽는 순서, 결과물 형식, 명령). 매번 다시 씀
│  ├─ context/instructions/       # library에서 고른 지침서와 개인 지침(personal-<이름>.md, best-practice-<이름>.md) 사본
│  ├─ context/installed.json      # 고른 지침서·스킬 때문에 __dwookit 밖에 쓴 경로 (git exclude, 제거에 씀)
│  ├─ agent.json                  # 적용할 에이전트, 고른 지침서·스킬, (agent off) 안내 파일을 쓰지 않음
│  ├─ sm-watch.txt                # DwoStateMonitor가 관찰할 클래스 (창에서 고름, 게임이 시작할 때 읽음)
│  ├─ created-files.txt           # dwookit 실행이 프로젝트에 남긴 파일 (제거 때 처리)
│  ├─ config.json                 # (선택) 프로젝트별 규칙 덮어쓰기
│  └─ gui.json                    # 화면 설정 (무시한 문제)
├─ CLAUDE.local.md                # Claude Code 안내: 관리 블록 하나 (AGENT.md와 사용자 지침 import)
├─ .github/instructions/
│  ├─ dwookit.instructions.md   # Copilot 안내: AGENT.md를 먼저 읽으라는 짧은 지침
│  ├─ dwookit-<이름>.instructions.md  # (Copilot 선택 시) library에서 고른 지침서, 개인 지침은 dwookit-personal-<이름>, dwookit-best-practice-<이름>
│  └─ project.instructions.md     # 사용자 지침 (빈 파일로 만들어 둠, 다시 쓰지 않음, 제거 때 백업 후 삭제)
├─ .github/skills/<이름>/          # (Copilot 선택 시) library에서 고른 스킬 사본 (.dwookit-managed 표식)
├─ .claude/skills/<이름>/          # (Claude Code 선택 시) library에서 고른 스킬과 개인 스킬 사본 (.dwookit-managed 표식)
├─ .claude/hooks/<이름>/           # 개인 지침의 훅 스크립트 (모든 에이전트가 씀), 훅은 .claude/settings.local.json에 합침
├─ .codex/config.toml             # (Codex 선택, 팀 AGENTS.md가 있을 때) dwookit 안내와 개인 지침을 developer_instructions로
├─ .codex/hooks.json              # (Codex 선택 시) 개인 지침의 훅
├─ Plugins/__DwoLensInspector/    # (DwoLens) 미리 빌드된 에디터 전용 플러그인 (Source 없음, 기본 비활성)
├─ Plugins/__DwoStateMonitor/     # (DwoStateMonitor) 숨김
├─ Plugins/__DwoCanvas/           # (DwoCanvas) 에디터 플러그인, 숨김
├─ Plugins/__DwoCanvasRuntime/    # (DwoCanvas) 런타임 플러그인, 쓰는 곳이 있을 때만 패키지에 포함, 숨김
├─ Plugins/__DwoConvert/          # (DwoConvert) 에디터 플러그인, 숨김
├─ Plugins/__DwoAssist/           # (DwoAssist) 에디터 플러그인, 숨김
├─ Plugins/__DwoBridge/           # (DwoBridge) 에디터 플러그인, 숨김 (127.0.0.1에서만 들음)
└─ Plugins/__BlueprintAssist/     # (DwoAssist) 프로젝트·엔진에 Blueprint Assist가 없을 때만, 숨김
```

`state.json`의 `tools`에는 도구마다 설치한 dwookit 버전, 소스 해시, 빌드한 엔진 버전이 기록됩니다. dwookit 폴더를 새 버전으로 바꿨을 때 소스 해시가 다르거나, 이전 릴리스(`VERSION`)가 설치했거나, 프로젝트 엔진이 바뀐 도구가 "업데이트 있음"으로 표시됩니다. 업데이트(`모두 업데이트`, `tool update --all`, `update`)는 플러그인 파일·설명 파일·관리 표시·기록을 지금 버전으로 다시 씁니다. 플러그인 소스가 같으면 빌드 캐시를 써서 다시 빌드하지 않습니다. 기록이 없는 DwoStateMonitor·DwoCanvas(3.0 이전 설치)도 업데이트를 권합니다.

연결이 프로젝트에 두는 작은 파일(`__dwookit.bat`, `__dwookit/home.txt`)은 어떤 명령이든 실행할 때 지금 dwookit에 맞게 바로 교체됩니다(`tools`처럼 읽기만 하는 명령 제외). 도구 플러그인은 에디터가 DLL을 쥐고 있을 수 있어 자동으로 바꾸지 않고 업데이트로 표시합니다.

도구 자체는 프로젝트에 복사하지 않고 dwookit 설치 폴더에서 실행합니다. `.uproject`, `Build.cs`, 기존 파일은 건드리지 않습니다. 이전 버전처럼 `__dwookit/system` 복사본이 있으면 `update`나 연결 때 지웁니다.

프로젝트 폴더를 옮기거나 이름을 바꾸면(예: `GeoSync50` → `Geosync`) 다음 명령이 이를 알아채고 연결 정보(프로젝트 이름, git 저장소 위치, exclude 파일)를 고친 뒤 알려 줍니다. 그 전에는 git 숨김 목록이 없는 파일에 쓰이고 실행 기록에 옛 이름이 남았습니다.

## DwoLens 검사와 도구

### 에디터 메뉴 (블루프린트 맥락)

블루프린트·위젯 블루프린트·애니메이션 블루프린트 편집기 툴바의 **dwookit** 메뉴 맨 위에 **블루프린트 맥락 (DwoLens)** 항목이 생깁니다(DwoConvert가 있으면 그 아래 C++ 전환). 블루프린트는 바꾸지 않습니다. 끄려면 `tool install lens --no-editor-menu`(다시 켜기 `--editor-menu`).

| 항목 | 하는 일 |
|---|---|
| (상태 줄) | 이 블루프린트를 언제 내보냈는지, 그 뒤 바뀌었는지, 저장 안 한 변경이 있는지 |
| 지금 내보내기 | 에디터 안에서 이 블루프린트(저장된 상태)를 내보내고 `bp refresh --from`으로 의사 코드·facts·참조·AI 안내를 다시 씁니다. 추적 목록에 없으면 더합니다. 에디터를 닫을 필요가 없습니다 |
| AI 맥락 복사 | `ctx bp <이름>`의 결과(파일, 이벤트·함수별 부분 파일, 바뀌었는지, C++ 전환 범위)를 클립보드에 복사합니다. AI에게 붙여 넣으면 원본 대신 필요한 부분만 읽습니다 |
| 의사 코드 열기 / 블루프린트 목록 열기 | `<이름>.md`, `index.md` |

| 검사 | 단계 | 도구 |
|---|---|---|
| `analyze` | ST-1 수집 | `-run=DwoLensInspector` (리플렉션, BP 그래프, 에셋 참조), 모듈·플러그인 스캔 |
| | ST-2 분석 | 통합 그래프, 순환 검사, 하드 참조 체인, 미사용 에셋·리다이렉터, BP 복잡도 |
| | ST-3 규칙 | 이름·폴더 규칙 (UE5 스타일 가이드 기본값) |
| | ST-4 연계 | DwoStateMonitor 어댑터: 프로젝트에 있으면 제출 지점·Source ID 수집 |
| `verify` | ST-3 검증 | `CompileAllBlueprints`, `DataValidation`, `Automation RunTests` (DwoStateMonitor가 있으면 `StateMonitor.*` 추가). 자동화 테스트는 `-nullrhi`(기본), `verify.nullrhi`가 `false`면 에디터 창에서 렌더링 |
| `logs` | ST-4 로그 | 구조화 로그 파서 (심각도·카테고리·지문 그룹, 이전 실행 대비 새 오류), 크래시 수집 |
| `smoke` | 맵 부팅 | `UnrealEditor-Cmd <맵> -game -nullrhi`를 `smoke.seconds`초 실행 후 종료, 로그 파서로 결과 판정. fail: Fatal·크래시·ensure·비정상 종료·Error > `smoke.maxErrors`. 첫 맵을 불러오기 전의 Error(엔진·플러그인 시작, 예: CesiumForUnreal의 enum 초기화 오류)는 `startupErrors`로 따로 세어 warn만 합니다(`smoke.failOnStartupErrors: true`면 fail) |
| `perf` | 성능 캡처 | `-ExecCmds="csvprofile frames=N"` + `-ExitAfterCsvProfiling` (CSV 프로파일러, `Saved/Profiling/CSV`), FrameTime·GameThread·RenderThread·RHIThread p50/p95/p99, 히치. fail: p95 > `perf.budgetMs` |
| `sizes` | 용량 | `.uasset/.umap/.uexp/.ubulk` 합계, 최신 `analyze`의 `graph.json`으로 하드 참조 폐포 용량. warn: 에셋 > `sizes.warnAssetMB` |
| `trace` | 트레이스 | `-trace=<trace.channels> -tracefile=<run>/out/trace.utrace`, `trace.seconds`초 후 창을 닫음. Unreal Insights로 열기 |
| `play` | (실행 아님) | 분리 실행. 독립형 `UnrealEditor[-Win64-<구성>] <맵> -game -windowed 1280x720`, PIE `UnrealEditor <맵> -EnablePlugins=PythonScriptPlugin -ExecutePythonScript=...`, 패키지 `<Target>[-Win64-<구성>].exe`. GUI에서 DwoStateMonitor 뷰어로 상태를 받을 게임을 띄울 때 사용 |

맵 인수를 생략하면 `perf.map`, 그다음 `Config/DefaultEngine.ini`의 `GameDefaultMap`을 씁니다. 결과가 fail이면 종료 코드 2입니다.

모든 검사는 끝날 때 `out/junit.xml`(JUnit)과 `out/results.sarif`(SARIF 2.1.0)도 만듭니다. SARIF의 각 문제에는 이전 실행과 비교한 `baselineState`(new / unchanged)가 들어가므로, Jenkins·GitHub Actions·GitLab·TeamCity에서 **새 문제만** 품질 게이트로 쓸 수 있습니다. 환경 변수 `DWOOKIT_CI_OUT`이 있으면 두 파일과 리포트를 그 폴더의 `<실행 ID>/`로 복사합니다(CI 작업이 결과를 모을 때 사용).

실행 기록은 `retention`에 따라 검사마다 최근 30개(패키지는 3개)만 남기고 오래된 것부터 지웁니다. 패키지 빌드 전에 디스크 여유 공간이 `retention.minFreeDiskGB`보다 적으면 오래된 패키지부터 지웁니다.

### 블루프린트 추적 (`bp`)

`analyze`의 `raw/blueprints.json`은 프로젝트의 모든 블루프린트를 파일 하나에 담아 분석용으로 씁니다. 에이전트(Claude Code, Copilot 등)나 사람이 특정 블루프린트의 로직을 읽고 추론하려면, 추적할 블루프린트를 골라 **블루프린트마다 폴더**로 내보냅니다.

```
__dwookit/blueprints/
├─ index.md                                    # 추적 중인 블루프린트 표 (부모, 변수·함수·노드 수, export 뒤 바뀜 표시)
├─ export.json                                 # 마지막 export: 요청·내보냄·없음·실패
└─ Game/ThirdPerson/Blueprints/BP_Player/
   ├─ BP_Player.md                             # 압축 의사코드. 먼저 읽는 파일
   └─ BP_Player.json                           # 전체 스크립트 (lens.bp/1)
```

- **`.md` (의사코드)**: 작은 모델도 적은 토큰으로 읽도록 줄였습니다. 이벤트는 `on BeginPlay():`, 함수는 `## fn 이름(인자: 타입) -> 반환`, 분기·반복·형변환은 `if`/`for`/`as`, 지연 노드는 `await`, 합쳐지는 실행선은 `goto Ln`입니다. 순수 노드는 식으로 펼치고(`(Health > 0)`, `Door Size.X`), 작성자가 바꾼 인수만 적습니다. 변수(기본값·플래그), 컴포넌트(부모·바꾼 속성), 상속 컴포넌트에서 바꾼 값, 클래스 기본값, 타임라인, 위젯 트리·바인딩, 주석 박스(`# ...`)도 들어갑니다. 예시 BP_DoorFrame: JSON 267KB → MD 6KB.
- **`.json` (전체)**: 모든 그래프의 모든 노드(클래스, 제목, 위치, 주석, 비활성 여부)와 모든 핀(타입, 기본값, 숨김, 분할, 연결), 함수 시그니처·플래그·지역 변수, 변수, 컴포넌트, 디스패처, 인터페이스 그래프, 타임라인, 위젯 트리. 의사코드에서 줄인 세부가 필요할 때 봅니다.
- `bp add`는 `Content\...\BP_X.uasset`, `/Game/.../BP_X`(오브젝트 경로도 됨), 폴더(`Content\UI` 또는 `/Game/UI/`: 그 아래 블루프린트 전부), 플러그인 `Content` 경로를 받습니다. 목록은 `__dwookit/bp-track.txt`입니다.
- `bp export`는 추적 대상만 로드하므로 빠릅니다(에디터 시작 포함 10~30초). `analyze`도 추적 목록이 있으면 같은 에디터 실행에서 함께 갱신합니다. 추적을 그만둔 블루프린트의 폴더는 다음 export 때 지웁니다.
- `bp list`는 `.uasset`이 export 뒤 바뀐 블루프린트를 표시합니다.
- **바뀐 것만 다시 내보냅니다.** 블루프린트마다 `<이름>.stamp`에 `.uasset`의 크기·시각과 그때의 빌드(엔진 버전, 프로젝트·플러그인 DLL)를 적어 두고, 그 셋이 같고 그 블루프린트가 쓰는 `/Game` 에셋(부모 블루프린트, 인터페이스, 스폰하는 클래스 등)도 그 뒤 저장되지 않았으면 로드하지 않고 이전 export를 씁니다. `--all`은 전부 다시 씁니다.
- **에이전트용 조회(`ctx`)**: export가 끝날 때 `facts.json`(블루프린트마다 내용 지문, 크기, C++ 전환 범위, 이벤트·함수별 부분 파일)과 `refs.json`(심볼마다 어느 블루프린트의 어느 이벤트·함수가 읽고·쓰고·부르고·정의·구현·묶고·형변환·스폰하는지)을 함께 씁니다. 에이전트는 파일을 열기 전에 `ctx refs BP_Player.Health`처럼 물어 필요한 부분 파일만 엽니다. 블루프린트만 다루고 C++ 호출은 포함하지 않습니다. 예: QA 프로젝트 블루프린트 67개의 의사코드는 JSON의 1.3%(약 2만 토큰 대 165만 토큰, 4바이트=1토큰 어림).
- **AI 설명은 버전을 따릅니다.** `explain.json`의 지문(fingerprint)을 에이전트가 `agent.json`에 옮겨 적고, 블루프린트가 바뀌어 지문이 달라지면 창과 HTML이 그 설명을 숨기고 다시 쓰라고 알립니다. 내용이 같으면(다시 export만 한 경우) 그대로 씁니다.
- **큰 블루프린트는 나눕니다.** 의사코드가 150줄을 넘으면 `<이름>.md`는 개요(변수, 컴포넌트, 기본값, 위젯)와 **부분 표**만 담고, 이벤트·함수는 `parts/on_X.md`, `parts/fn_X.md`로 나뉩니다. 표에는 부분마다 줄 수, 쓰는 변수, 호출하는 자체 함수·이벤트가 있어 필요한 부분만 고를 수 있습니다. 부분 파일은 그것만 읽어도 되도록 쓰는 변수·컴포넌트를 타입과 함께 적습니다. `goto`로 이어진 이벤트(같은 타임라인을 여닫는 Open/Close 등)는 한 부분에 두고, 몇 줄짜리 이벤트들은 30줄까지 한 부분으로 묶습니다.

### DwoLens 쓰는 순서

| 알고 싶은 것 | 보는 곳 |
|---|---|
| 결과를 자동으로 쌓기 | **Live Lens**: 에디터를 쓰는 동안 수집, 닫으면 백그라운드 분석 |
| 실행 중인 게임의 값 | **실행 중 관찰** (DwoStateMonitor 플러그인) |
| 이 게임이 어떤 순서로 돌아가나 (전체 지도) | **게임 흐름**: 맵 → 게임 모드 → 컨트롤러·폰·HUD → 그들이 만들고 가지고 쓰는 객체 |
| 이 객체(클래스)가 무엇을 하나 | **아키텍처 › 기능**: 진입점별 기능과 그 전개 (게임 흐름의 객체에서 `기능 보기`) |
| 이 파일을 깊게 이해하기 | **파일 분석**: 구성 → 행동 → 흐름 → 논리, C++ 본문까지 (게임 흐름의 객체에서 `파일 분석`) |
| 구조 문제 | 문제, 아키텍처 › 품질 점검 (순환 참조, 하드 참조 체인, 미사용 에셋, 이름 규칙) |
| 깨지는지 | 검증(`verify`), 맵 스모크(`smoke`), 로그(`logs`) |
| 성능·용량 | 성능·용량(`perf`, `sizes`, `trace`) |

### Live Lens (에디터를 쓰는 동안 자동 수집)

에디터를 닫고 `analyze`를 돌리는 대신, **에디터를 쓰는 동안 DwoLens가 원본을 모으고 에디터를 닫으면 백그라운드에서 분석해 결과를 쌓습니다.** 창의 **DwoLens › 대시보드 › Live Lens**에서 켜거나 명령줄로 켭니다.

```bat
__dwookit.bat live on [--timing changes|exit|save] [--keep latest|history|snapshot] [--collect structure,logs,pie,work]
__dwookit.bat live off | status | rebuild
```

- 수집 시점: `changes`(기본, 바뀐 것만 종료 때, 종료 지연 거의 없음) / `exit`(종료 때 전체) / `save`(저장할 때마다).
- 쌓는 방식: `latest` / `history`(기본, 결과와 세션별 변경 기록) / `snapshot`(원본까지 전부).
- 모을 것: 구조, 세션 로그·오류, PIE 실행 기록(실제로 존재한 클래스 → 게임 흐름에 "플레이에서 확인"), 작업 기록(연 에셋, 저장한 에셋).
- 결과는 분석 실행과 같은 형식이라 모든 화면이 그대로 씁니다. 세션별 변경은 실행의 `out/changes.json`과 `__dwookit/live/history.jsonl`에 있습니다.
- `.uproject`는 바꾸지 않습니다(설치된 플러그인 사본만 켬). 자세한 구조, 비슷한 도구와의 비교, DwoStateMonitor와의 관계는 [docs/LIVE-LENS.md](docs/LIVE-LENS.md).

### 게임 흐름 (프로젝트 전체 지도)

`analyze`가 `out/flow.json`을 만들고, 창의 **DwoLens › 게임 흐름**과 리포트의 `게임 흐름` 절(맵마다 다이어그램)에 그립니다. 위에서 아래로 따라갑니다.

| 연결 | 근거 |
|---|---|
| 맵 → 게임 모드 | 엔진과 같은 순서: 맵의 World Settings → `DefaultEngine.ini`의 `GameModeMapPrefixes`(맵 이름 접두사, `GameModeClassAliases` 포함) → 프로젝트 기본값(`GlobalDefaultGameMode`). `TransitionMap`도 기록 |
| 맵 → 배치된 객체 | 맵이 참조하는 블루프린트 |
| 게임 모드 → 플레이어 폰·컨트롤러·HUD·게임 상태·플레이어 상태 | 클래스 기본값(`DefaultPawnClass` ...). C++ 생성자(`DefaultPawnClass = ...`, `ConstructorHelpers::FClassFinder`)도 읽고, 블루프린트 자식에게 이어 줍니다 |
| 컨트롤러 → 폰 (조종), 컨트롤러 → HUD | 같은 게임 모드가 정한 짝 |
| 생성 · 만들기 · 가짐 | SpawnActor·CreateWidget·ConstructObject·AddComponent 노드에서 고른 클래스, 컴포넌트, C++의 `SpawnActor<>`·`CreateWidget<>`·`NewObject<>`·`CreateDefaultSubobject<>` |
| 사용 | 클래스를 값으로 가진 기본값(`EnemyClass=BP_CombatEnemy`, `AIControllerClass` ...) |
| 호출 · 형변환 · 참조 (켜야 보임) | 함수 호출, Cast To, 변수·에셋 참조 |
| 맵 → 맵 (소스 추정) | 그 맵의 게임 모드와 그 게임 모드가 쓰는 클래스의 C++ `OpenLevel`·`ServerTravel`·`ClientTravel` 호출. 인자가 `/Game/...` 문자열이나 설정 멤버(ini 값 우선)일 때, 지역 변수는 한 단계까지 |
| 클래스 → 에셋 (소스 추정) | `Source/`(Plugins·ThirdParty 제외)와 `Config/*.ini`의 `/Game/...` 문자열, 그 값을 가진 설정 멤버(`FSoftClassPath` 기본값 등) |

- 왼쪽에서 시작점(레벨, 게임 모드, 게임 인스턴스)과 깊이를 고릅니다. 노드는 객체의 역할(캐릭터, 플레이어 컨트롤러, UI 위젯 ...)과 하는 일(점프, 공격 ...)을 보여 줍니다. 더블클릭하면 그 객체에서 다시 시작합니다.
- 오른쪽에서 그 객체가 무엇을 만들고 쓰는지, 누가 그 객체를 만들고 쓰는지(근거 포함)를 보고, `기능 보기`(아키텍처 › 기능)나 `파일 분석`(추적 중이 아니면 `추적하고 파일 분석`)으로 들어갑니다.
- C++ 부모가 하는 일은 블루프린트 자식에게 이어 그립니다. 어떤 시작점에서도 이어지지 않는 클래스는 `흐름에서 안 보이는 클래스`에 역할별로 모읍니다(데이터·리플렉션으로 쓰이거나, 서브시스템처럼 자동으로 생기거나, 쓰이지 않는 것).
- Lyra처럼 경험(Experience) 데이터로 폰·어빌리티를 정하는 프로젝트는 데이터 에셋 안의 연결까지는 아직 따라가지 않습니다.
- 소스에서 추정한 연결은 라벨에 "(소스 추정)"이 붙고 근거로 `파일:줄`을 보여 줍니다(flow.json의 `"inferred": "source"`). 실행 중에 만드는 경로, 두 단계 넘게 거치는 변수, 매크로는 따라가지 않으므로 에셋 참조보다 약한 근거로 봅니다.

### 검사 범위: 프로젝트 자체 콘텐츠만 (`scope`)

기본값으로 DwoLens는 프로젝트가 직접 관리하는 콘텐츠(`/Game`과 `Plugins/` 아래 프로젝트 자체 플러그인)만 검사합니다. 다음은 이름 규칙·리다이렉터·미사용 에셋·Tick·복제·복잡도·순환 검사와 게임 흐름 시작점에서 뺍니다.

- dwookit 도구 플러그인(`Plugins/__*`)
- 프로젝트의 `.gitignore`가 제외하는 플러그인(릴리스에서 받아 넣는 Cesium for Unreal 같은 외부 플러그인, `git check-ignore`로 판정)
- 프로젝트 밖 플러그인의 마운트(엔진, Fab)

뺀 항목 수와 마운트는 리포트의 품질 게이트·문제 화면과 콘솔에 한 줄로 나옵니다. 미사용 에셋의 도달 계산에는 뺀 콘텐츠도 그대로 쓰고, C++·ini의 `/Game` 경로 문자열과 `DefaultGame.ini`의 `DirectoriesToAlwaysCook`·`MapsToCook`도 시작점으로 씁니다. 그래서 C++에서 경로로 불러오는 위젯은 삭제 후보에 나오지 않습니다. `__dwookit/config.json`에서 바꿉니다.

```json
{ "scope": { "ownContentOnly": true, "ownMounts": ["/MyVendorFork"], "otherMounts": ["/LegacyContent"] } }
```

`ownContentOnly`를 `false`로 하면 모든 마운트를 검사합니다. CI용 `results.sarif`는 미사용 에셋처럼 대상이 여러 개인 문제를 대상마다 한 결과로 내고, 지문(`dwookit/v2`)은 규칙과 대상만으로 만듭니다. 개수가 바뀌어도 기존 항목이 "새 문제"가 되지 않습니다. 이전 기준선(`dwookit/v1`)과 처음 비교할 때만 하드 참조 체인과 Tick 항목이 한 번 새 문제로 나옵니다.

### 자동화 테스트 (`verify`)

- `verify`는 설정의 필터(`verify.automationFilters`, 기본 `Project.`) 말고도 프로젝트 C++ 테스트(`IMPLEMENT_SIMPLE/COMPLEX/CUSTOM_SIMPLE_AUTOMATION_TEST`, `BEGIN_DEFINE_SPEC`, `DEFINE_SPEC`)를 `Source/`와 프로젝트 자체 플러그인에서 찾아, 테스트 이름의 첫 부분(`GeoSync50.Mgrs.Utm` → `GeoSync50.`)을 필터에 더하고 무엇을 어디서 찾았는지 출력합니다. dwookit 도구, Marketplace·Fab 플러그인, git이 무시하는 플러그인은 제외합니다.
- 끄려면 `__dwookit/config.json`에 `"verify": { "autoProjectTests": false }`를 씁니다. 꺼져 있으면 어느 필터에도 맞지 않아 실행되지 않는 테스트 이름을 경고로 보여 줍니다.
- 실행한 필터와 찾은 테스트 수는 `verify.json`(`automationFilters`, `discoveredTests`)과 실행 폴더의 `automation-filters.json`에 남습니다.
- 자동화 테스트는 기본으로 렌더링 없이(`-nullrhi`) 실행합니다. 렌더링이 없으면 엔진이 Niagara 이펙트를 만들지 않습니다. 그래서 이펙트를 만들거나 화면을 그리는 테스트(예: Lyra의 `ShooterTests`)는 "Accessed None"으로 실패합니다. 이런 테스트는 `__dwookit/config.json`에 `"verify": { "nullrhi": false }`를 써서 렌더링하며 실행합니다. 이때는 자동화 테스트 단계 동안 에디터 창이 뜨고(GPU와 로그인된 데스크톱 필요), 테스트가 끝나면 닫힙니다. 창 없이 렌더링하는 `-RenderOffscreen`은 쓰지 않습니다. 엔진의 Reflex·RawInput 플러그인이 이 모드의 빈 플랫폼 앱을 Windows 앱으로 여겨 시작하자마자 충돌하기 때문입니다(Lyra는 시작할 때 Reflex 지연 통계를 켭니다). 웹 브라우저의 가속 그리기도 끕니다(`-nocefaccelpaint`). 테스트 전에 만든 웹 브라우저가 테스트 도중 그려지면 엔진 확인(`BUseSupportedRHIRenderer`)이 실패해 에디터가 멈추기 때문입니다. Blueprint 전체 컴파일과 데이터 검증은 언제나 렌더링 없이 실행합니다.
- 어느 쪽으로 실행했는지는 리포트, 검증 화면의 V3 카드, `verify.json`의 `render`(`nullrhi` 또는 `window`)에서 볼 수 있습니다. 렌더링 없이 실행한 테스트가 실패하면 리포트가 이 설정을 알려 줍니다.
- 에디터가 테스트 도중 멈추면 엔진이 결과 파일(`automation/index.json`)을 남기지 않습니다. 이때는 `automation.log`에서 끝난 테스트, 멈춘 테스트, 충돌 줄을 읽어 결과와 화면에 넣습니다.

### 파일 분석 (사람이 읽는 설명)

추적 중인 블루프린트마다 **구성 → 행동 → 흐름 → 논리** 순서로 읽는 설명을 만듭니다. dwookit 창의 **DwoLens › 파일 분석** 화면과 HTML(`__dwookit/blueprints/index.html`, 블루프린트마다 `<이름>.html`)로 봅니다. `bp export`와 `analyze`가 함께 만듭니다.

| 단계 | 내용 |
|---|---|
| 요약 | 한 문장: 무엇을 바탕으로 한 무엇인지(컴포넌트 역할로), 주요 행동 몇 가지 |
| 구성 | 컴포넌트(역할: 감지·충돌 영역, 보이는 모양, 카메라 ...), 설정값(에디터에서 바꾸는 값), 상태(실행 중 바뀌는 값과 그것을 바꾸는 행동), 신호, 타임라인, 위젯, 바꾼 기본값 |
| 행동 | 진입점마다 하나: 언제 실행되는지("다른 액터가 겹치기 시작하면", "C++ ACombatDamageableBox::HandleDeath에서 부르면"), 작성자 주석, 바꾸는 값, 이어서 실행하는 것, 부르는 곳 |
| 흐름 | 단계 트리("Door2이(가) 있으면 → Door2 위치 옮기기"). 자체 함수·커스텀 이벤트, 추적 중인 다른 블루프린트로 이어지는 호출은 그 안으로 펼치고, 프로젝트 C++ 함수는 `Source/`의 본문 코드를 보여 줍니다. 이 행동을 부르는 C++ 함수의 코드도 볼 수 있습니다 |
| 논리 | 단계마다 그 단계가 나온 의사코드 줄(마우스를 올리거나 `단계마다 의사코드 보기`) |

애님 블루프린트는 포즈 트리(`pose = ControlRig(... ApplyAdditive(...))`), 상태 머신의 상태·전이(`transition Idle -> Start`), 전이 조건(`can enter = HasAcceleration ...`)으로 나옵니다.

설명은 규칙 기반입니다(LLM·네트워크 없음). 더 자연스러운 문장이 필요하면 화면 오른쪽 **요청 문장 복사**를 Claude Code나 Copilot에 붙여 넣으세요. 에이전트가 `<이름>.explain-prompt.md`대로 `<이름>.agent.json`을 쓰면, 그 설명이 화면과 HTML에 함께 표시됩니다.

추적 대상은 **파일 분석 › 목록에서 고르기**에서 프로젝트 블루프린트 트리로 고릅니다(명령줄의 `bp add`와 같은 `bp-track.txt`를 씁니다). 후보 목록은 에디터 없이 `.uasset` 헤더에서 읽습니다(`tools/lens_targets.py`, Lyra 506개 약 2초).

## DwoConvert: 블루프린트 → C++ 전환 (`convert`, 개발 중)

설치: `__dwookit.bat tool install convert` (DwoLens도 필요: 블루프린트 export를 읽음). 명령은 `convert …`이고, 예전 이름 `native …`도 받습니다. 플러그인은 `Plugins/__DwoConvert`(에디터 전용 모듈이라 패키지에 들어가지 않음)입니다. 미리 빌드한 바이너리와 소스를 함께 설치해, 에디터는 컴파일 없이 열리고 C++ 프로젝트의 빌드도 그대로 통과합니다. 동작 비교의 네트워크 검사는 에디터 자동화 테스트 `DwoConvert.NetCheck`입니다.

### 창 (도구 › DwoConvert)

- **목록**: DwoLens가 내보낸 블루프린트마다 옮길 노드 수(`__dwookit/convert/coverage.json`), 상태(분석만 · C++ 생성됨 · 미리 확인 통과 · 전환됨 · 동작 같음/다름 · 전환 실패 · 되돌림, `__dwookit/native/*.native.json`·`*.rebase.json`·`*.behaviour.json`), C++ 클래스, 블루프린트에 남는 것. 전체 · 옮길 수 있음 · 진행 중으로 거르고 이름으로 찾습니다.
- **C++로 전환** (오른쪽, 고른 블루프린트): IDE의 새 클래스 창처럼 클래스 이름, 파일 이름, 모듈, 폴더(직접 적거나 폴더 아이콘으로 고름), Public/Private로 나누기를 정하고, 만들 헤더와 소스 경로를 미리 봅니다(`convert options --json`으로 읽음). **C++로 전환** 버튼이 `convert run`을 실행합니다. 에디터가 열려 있으면 닫았다가(저장할지 물음) 끝나면 다시 엽니다. 이미 전환한 블루프린트는 **C++로 다시 전환**이 됩니다. 마지막 결과 한 줄(`<이름>.run.json`의 요약)을 보여 줍니다. **되돌리기**(`convert restore`)는 그대로 있습니다.
- **단계별 실행** (접힘): 옮길 것 보기(`convert plan`), C++ 생성(`convert generate`, 위 설정대로), 컴파일 후 전환(`compile` → `convert rebase` → `convert verify`), 미리 확인(`convert rebase --dry-run`), 동작 비교(`convert verify --last`).
- **결과 파일**: 전환 결과(`<이름>.run.md`), C++ 생성 보고서(`.cpp` 옆의 `<이름>.native.md`), 전환 값 비교(`*.rebase.json`), 동작 비교 보고서(`*.behaviour.md`).
- 왼쪽: 블루프린트 다시 분석(`bp export --all`, 옮길 노드 수를 다시 셈), C++ 컴파일.

### 에디터 메뉴

블루프린트·위젯 블루프린트·애니메이션 블루프린트 편집기 툴바의 **dwookit** 메뉴에 **C++ 전환 (DwoConvert)** 항목이 생깁니다. 끄려면 `tool install convert --no-editor-menu`(다시 켜기 `--editor-menu`).

| 항목 | 하는 일 |
|---|---|
| (상태 줄) | 결과 파일로 본 이 블루프린트의 상태: 분석 전, 옮길 노드 수, C++ 생성됨, 전환됨·동작 비교 결과 |
| (콘텐츠 브라우저) C++로 전환 (DwoConvert, N개)... | 블루프린트 여러 개를 골라 우클릭: 전환할 수 있는 것마다 저장한 설정(없으면 기본값)으로 `convert run` (전환할 수 없는 것은 이유와 함께 건너뜀). 하나가 전환되지 않아도 나머지는 계속하고, 알림에 몇 개를 전환했는지와 전환하지 못한 것을, `__dwookit/native/editor-task.runs.md`에 블루프린트마다 결과를 남김 |
| C++로 전환... (전환한 뒤에는 C++로 다시 전환...) | 클래스 이름, 파일 이름, 모듈, 폴더(찾아보기), Public/Private로 나누기를 정하는 창을 연 뒤(설정은 `__dwookit/native/<이름>.options.json`에 저장), 에디터를 닫고 `convert run`을 실행하고 다시 엽니다. 알림에 결과 한 줄이 나옵니다. 전환한 뒤 블루프린트를 고쳤으면 다시 전환하지 않습니다(전환 전 백업에서 시작하므로 그 변경이 사라짐) |
| 동작 비교... | 에디터를 닫고 `convert verify --last`(지난번과 같은 조건) 후 다시 엽니다 |
| 전환 되돌리기... | 에디터를 닫고 `convert restore` 후 다시 엽니다 (생성한 C++는 남음) |
| 결과 파일 | 전환 결과, C++ 생성 보고서, 전환 값 비교, 동작 비교 보고서, 마지막 작업 기록 |

C++를 새로 만들면 빌드와 에디터 재시작이 필요하므로, 에디터를 닫아야 하는 단계는 메뉴가 작업 파일(`__dwookit/data/editor-task.json`)을 쓰고 별도 창에서 `__dwookit.bat editor-task`를 실행합니다. 이 명령은 에디터가 닫히기를 기다렸다가 단계를 실행하고(실패하면 그 단계에서 멈춤), 결과를 `editor-task.result.json`에 남긴 뒤 에디터를 다시 엽니다. 다시 열린 에디터는 창이 뜬 뒤 결과를 알림으로 보여 주고(닫기를 누를 때까지 남음) 보고서를 열 수 있게 합니다. 시작하기 전에 저장하지 않은 변경을 저장할지 묻습니다.

블루프린트(액터·컴포넌트, 위젯, 애니메이션 블루프린트)의 구성 요소, 값, 노드 로직을 C++ 부모 클래스로 옮기고, 원래 블루프린트를 그 클래스를 상속하도록 바꿉니다(rebase). 에셋, 참조, 레벨에 놓인 인스턴스, 옮기지 못한 로직은 블루프린트에 그대로 남아 계속 동작합니다.

**블루프린트 전용 프로젝트**: C++ 모듈이 없으면 `convert generate`가 에디터의 "새 C++ 클래스"와 같은 모듈을 만듭니다. 만드는 것은 `Source/<프로젝트>.Target.cs`, `Source/<프로젝트>Editor.Target.cs`, `Source/<프로젝트>/`(Build.cs, 모듈 파일), `.uproject`의 `Modules` 항목입니다. `.uproject`는 먼저 `__dwookit/native/backup/<시각>-module/`에 백업하고, 이미 있는 파일은 그대로 둡니다. 빈 모듈은 바로 빌드하므로(1분 안팎) 컴파일 전에 다른 블루프린트도 이어서 생성할 수 있습니다. 이때부터 C++ 프로젝트가 되어 에디터를 열기 전에 빌드(`compile`)해야 합니다. 프로젝트 이름이 모듈 이름이 될 수 없으면(`-` 등) `--module <이름>`으로 정합니다. `convert restore`는 이 모듈을 지우지 않습니다.

### 한 번에 전환 (`convert run`)

창의 **C++로 전환**과 에디터 메뉴가 쓰는 명령입니다. 사용자는 이것 하나만 실행하면 됩니다.

1. 이미 전환한 블루프린트면 전환 전 백업에서 다시 시작합니다. 전환한 뒤 블루프린트가 바뀌었으면(마지막 `convert run`이 기록한 해시, 없으면 시각으로 판단) 그 변경이 사라지므로 멈추고 이유를 알립니다.
2. 블루프린트를 한 번 내보낸 뒤 회차마다 `convert generate` → `compile` → `convert rebase` → `convert verify --last`를 실행합니다. RPC(복제되는 커스텀 이벤트)가 있으면 `--net`도 붙입니다.
3. 동작이 다르면 블루프린트를 되돌리고, 다르게 나온 값을 설정하거나 쓰는 함수·이벤트를 블루프린트에 남긴 채(`convert_native.py culprits`, `generate --keep`) 다시 시도합니다. 빌드 오류면 오류가 난 함수를 남깁니다. 다른 값이 어느 부분인지 모르면 큰 쪽 절반을 남겨 봅니다. `--rounds N`(기본 4)회까지 합니다. 블루프린트에 남겨도 차이가 줄지 않으면 그 차이는 옮긴 코드 때문이 아니므로 더 시도하지 않습니다.
4. 동작이 같은 회차에서 끝내고, 끝까지 다르면 차이가 가장 적은 회차(같으면 더 많이 옮긴 회차)로 다시 만들고 다시 비교해 끝냅니다. 전환하지 못하면 블루프린트를 전환 전 상태로 두고, 빌드되지 않는 C++와 옮긴 것이 없는 C++는 지우고 `<모듈>.Build.cs`를 이번 실행 전으로 돌려 프로젝트가 전처럼 빌드되게 합니다. 빌드 오류의 이유(컴파일러, 링커, UHT의 첫 오류 줄)는 요약에 적습니다.
5. 결과는 `__dwookit/native/<이름>.run.json`·`.run.md`(한국어 요약, 회차마다 블루프린트에 남긴 것·결과·차이 수·옮긴 노드)입니다.

`--close-editor`를 주면 프로젝트를 연 에디터를 닫고(저장할지 물음) 끝나면 다시 엽니다(창이 이렇게 실행). 없이 에디터가 열려 있으면 이유를 알리고 멈춥니다.

### 생성 위치와 이름 (`convert options`)

IDE의 새 클래스 창처럼 정합니다. `convert run`과 `convert generate`가 받고, 블루프린트마다 `__dwookit/native/<이름>.options.json`에 저장해 다음에도 씁니다.

| 옵션 | 뜻 |
|---|---|
| `--module <모듈>` | 클래스를 넣을 런타임 모듈(Build.cs가 있는 것). 기본은 블루프린트의 C++ 부모가 있는 모듈. 부모 클래스가 다른 모듈(플러그인, 다른 게임 모듈)에 있으면 그 모듈을 고른 모듈의 Build.cs에 추가 |
| `--dir <폴더>` | 모듈 안의 폴더(기본 `DwoNative/<이름>`, 모듈 바로 아래는 `.`). 모듈 안의 전체 경로를 주면 모듈과 Public/Private도 거기서 읽음(모듈 폴더 자체면 모듈의 방식을 따름) |
| `--split` / `--no-split` | 헤더는 `Public/<폴더>`, 소스는 `Private/<폴더>`에 둠. 기본은 모듈이 그렇게 되어 있을 때(Public·Private가 있고 모듈 바로 아래 코드가 없음). 저장한 것과 다른 모듈을 고르고 이것을 주지 않으면 새 모듈의 방식을 따름 |
| `--class-name <이름>` | C++ 클래스 이름. 접두어(A, U)가 빠지면 붙임 |
| `--file-name <이름>` | 헤더와 소스 파일 이름(기본: 클래스 이름에서 접두어를 뺀 것) |

dwookit가 만들지 않은 파일은 덮어쓰지 않고, 프로젝트에 이미 있는 클래스 이름은 쓰지 않습니다. 위치나 이름을 바꾸면 dwookit가 전에 만든 파일만 지우고 빈 폴더를 정리합니다. 생성한 위치는 `native.json`의 `header`·`source`·`report`에 남습니다. `convert options <bp>`는 지금 설정과 만들 파일을 보여 주고(옵션을 주면 저장), `--json`은 창이 읽습니다.

```bat
__dwookit.bat convert run      /Game/Props/BP_JumpPad        :: 생성·빌드·전환·동작 비교를 같아질 때까지 (위치는 저장한 설정 또는 기본값)
__dwookit.bat convert run      /Game/Props/BP_JumpPad --dir Props --split --class-name JumpPadNative   :: Public/Props, Private/Props에 AJumpPadNative
__dwookit.bat convert options  /Game/Props/BP_JumpPad        :: 지금 설정과 만들 헤더·소스 경로
__dwookit.bat convert plan     /Game/Props/BP_JumpPad        :: 무엇이 C++로 가고 무엇이 왜 남는지
__dwookit.bat convert generate /Game/Props/BP_JumpPad        :: Source\<모듈>\DwoNative\BP_JumpPad\ + Build.cs 모듈 추가(백업)
__dwookit.bat compile                                        :: 에디터 대상 빌드 (에디터 닫고)
__dwookit.bat convert rebase   /Game/Props/BP_JumpPad --dry-run   :: 검증만
__dwookit.bat convert rebase   /Game/Props/BP_JumpPad        :: 백업 후 상속 전환, 검증 통과 시에만 저장
__dwookit.bat convert verify   /Game/Props/BP_JumpPad        :: 동작 비교: 원본과 마이그레이션본을 같은 시나리오로 실행
__dwookit.bat convert verify   /Game/Props/BP_Box --frames 220 --no-probe --call OnBoxDestroyed@10   :: 부모 C++가 부르는 이벤트를 10프레임에 실행
__dwookit.bat convert verify   /Game/Props/BP_Door --probe-offset 0:200:100                         :: 프로브가 떨어질 위치(액터 기준)
__dwookit.bat convert verify   /Game/Props/BP_Door --last    :: 지난번 비교와 같은 조건 (주지 않은 옵션만 채움)
__dwookit.bat convert restore  /Game/Props/BP_JumpPad        :: 마지막 백업으로 되돌리기
```

정확도 원칙:
- **정확하거나, 옮기지 않거나**: 함수·이벤트는 안의 노드가 모두 같은 의미의 C++로 바뀔 때만 옮깁니다. 노드 하나라도 모르면 그 함수 전체가 블루프린트에 남고, 리포트(`<이름>.native.md`)에 이유와 노드를 적습니다.
- **같은 이름**: 변수, 컴포넌트, 함수, 이벤트는 블루프린트 이름 그대로 C++ 멤버가 됩니다(참조, 레벨 인스턴스, 저장된 값이 그대로 연결). C++ 이름이 될 수 없는 이름은 바꾸고 원래 이름을 DisplayName으로 남깁니다: 공백은 붙이고, 한글은 로마자로 적습니다(UHT는 ASCII 이름만 받음: `체력` → `Cheryeok`, `최대 체력` → `ChoedaeCheryeok`). 바꾼 이름이 겹치면 2, 3을 붙입니다.
- **노드 값의 이름**: 이벤트 그래프의 임시 값과 노드 상태(For Loop의 인덱스, Gate, DoOnce 등)는 노드와 핀 이름으로 짓습니다(`SetPercent_Target`, `CreateWidget_ReturnValue`, `InputAction_Jump_Pressed`, `LoopIndex`, `bDoOnceDone`). 노드 ID(`Tmp_052993C9_ReturnValue` 같은 것)는 쓰지 않고, 블루프린트 이름과 겹치지 않게 합니다. 어느 노드에서 온 이름인지는 `<이름>.native.md`의 "Names of node values and node state" 표에 있습니다. 코드가 쓰는 에셋은 에셋 이름(`UI_LifeBar`, `IA_Move`)으로 짓습니다.
- **블루프린트 의미 그대로**: 대상이 None인 호출은 건너뛰고 출력은 기본값(블루프린트와 같음, C++에서 크래시 없음). 이벤트 그래프의 임시 값은 멤버로(블루프린트의 지속 프레임), 순수 노드는 사용할 때마다 다시 계산, 리터럴은 블루프린트 컴파일러와 같은 방식으로 해석(`FDefaultValueHelper` 다음 `ImportText`), 엔진 이벤트는 엔진이 부르는 순서에 맞춘 네이티브 오버라이드(`BeginPlay`, `Tick`, `NativeConstruct`, `NativeUpdateAnimation` …).
- **정확한 시그니처**: 내보내기(`bp export`)가 호출하는 함수마다 C++ 매개변수 타입·순서·접근 수준, 헤더 경로, 열거형 C++ 표기를 기록하므로 추측하지 않습니다. 블루프린트 전용(CustomThunk, BlueprintInternalUseOnly) 함수는 옮기지 않습니다. 부모의 private 멤버는 알려진 getter로(`CharacterMovement` → `GetCharacterMovement()`), 없으면 블루프린트처럼 리플렉션으로 읽습니다(`AllowPrivateAccess`).
- **값은 블루프린트에**: 컴포넌트 템플릿 값, 에셋 참조, 변수 기본값은 블루프린트의 기본값으로 남깁니다(rebase가 옮기고 검증). C++ 초기값은 단순한 값만 같은 값으로 적습니다. 코드가 쓰는 에셋은 숨은 UPROPERTY로 만들어 하드 참조(쿠킹 포함)를 유지합니다.

안정성(rebase, DwoLensInspector commandlet):
1. 블루프린트 클래스 기본값과 컴포넌트 템플릿의 모든 값을 텍스트로 기록합니다.
2. 옮긴 변수·컴포넌트·함수·이벤트·디스패처를 블루프린트에서 빼고, 그것을 쓰던 노드는 이름으로 C++ 멤버에 다시 연결합니다. 엔진의 변수 삭제 함수는 그 변수를 쓰는 노드까지 지우므로 쓰지 않습니다.
3. 부모 클래스를 생성된 클래스로 바꾸고, 옮긴 컴포넌트에 붙어 있던 남은 컴포넌트는 네이티브 컴포넌트에 다시 붙입니다.
4. 기록한 값을 새 기본값과 네이티브 컴포넌트에 되돌려 씁니다.
5. 컴파일 오류가 없고, 다시 기록한 값이 처음과 하나도 다르지 않을 때만 저장합니다. 실패하면 저장하지 않고 백업을 되돌립니다. 결과는 `__dwookit/native/<이름>.rebase.json`.

동작 비교(`convert verify`, 액터·위젯·애니메이션 블루프린트):
- 같은 시나리오를 두 번 실행합니다. 한 번은 전환한 에셋으로, 한 번은 전환 전 백업을 잠시 제자리에 두고(끝나면 전환한 에셋을 반드시 되돌림).
- 시나리오: 엔진 테스트 월드(게임 인스턴스, 프로젝트 게임 모드, 고정 시간 간격)에서 90프레임 실행합니다.
  - 액터: 블루프린트를 놓고 20프레임에 프로브 캐릭터를 위에서 쓸어내리듯 내려 겹침, 캐스트, 발사 같은 상호작용을 일으킵니다.
  - 위젯: 로컬 플레이어의 컨트롤러가 소유하도록 만들고(Initialized), 뷰포트처럼 위젯 트리를 짓고(PreConstruct, Construct), 매 프레임 Slate 위젯으로 틱합니다. 기록: 위젯과 트리 안 모든 위젯의 값, 보이기 상태. `--pawn <블루프린트>`를 주면 그 플레이어가 그 폰을 빙의하고(`GetOwningPlayer().GetPawn()`이 닿는 곳) 폰의 위치·회전·속도·이동 입력·점프도 기록합니다.
  - 폰인 액터는 플레이어 컨트롤러가 빙의한 상태로 실행합니다(이동·컨트롤러 기준 입력이 게임에서처럼 동작).
  - 비헤이비어 트리 노드: 검사용 트리를 만들어 AIController가 폰에서 실행합니다(Sequence 아래 태스크, 그 자식에 데코레이터, Sequence에 서비스; 태스크가 없으면 0.1초 Wait). `--blackboard Count:Int,Target:Vector`로 블랙보드 키를 만들고, `--bt-node <블루프린트>`로 함께 넣을 다른 노드를 줍니다. 기록: 노드 인스턴스의 변수, 블랙보드 값, 실행 중인 노드.
  - 애니메이션: 대상 스켈레톤을 쓰는 스켈레탈 메시를 찾아 캐릭터 메시에 붙이고, 20프레임에 캐릭터를 옆·위로 발사해 속도·방향·낙하가 바뀌게 합니다. 기록: 애님 인스턴스 변수, 캐릭터 이동, 포즈(뼈 8개마다 하나, 컴포넌트 공간).
- 기록: 10프레임마다 액터와 각 컴포넌트의 편집 가능·블루프린트에서 보이는 모든 값과 월드 변환, 프로브의 위치·속도·이동 모드·발사 요청.
- 비교: 숫자는 부동소수 오차(1e-3)까지 같으면 같음으로 봅니다. 스폰마다 바뀌는 GUID와 임시 월드 이름은 제외하고, C++에만 있는 멤버는 따로 나열합니다. 결과는 `__dwookit/native/<이름>.behaviour.md`.
- 같은 원본을 두 번 돌린 결과가 같음(결정적)을 확인했습니다. 생성된 C++에 일부러 넣은 오류(발사 속도 절반)는 바로 "다름"으로 잡힙니다.
- `--call 함수@프레임[@인자...]`: 부모 C++가 게임 중에 부르는 이벤트(BlueprintImplementableEvent, 인터페이스 이벤트 등)를 실행합니다. 인자는 매개변수 순서대로 텍스트로(쉼표가 든 값은 따옴표로), 나머지는 기본값. 예: `--call SetLifePercentage@5@0.35`. `자식.이름`은 대상이 가진 위젯·컴포넌트의 함수나 이벤트 디스패처를 그 자식이 부르듯 실행합니다(버튼 누름, 자식 위젯의 디스패처). 예: `--call "Btn_Jump.OnPressed@10" --call "Thumbstick_Move.Stick Input@5@(X=1.0,Y=0.5)"`. `--probe-offset X:Y:Z`: 프로브가 떨어질 위치.
- `--net`: 네트워크 검사. 에디터가 PIE로 리슨 서버 하나와 클라이언트 하나를 띄우고(창 없음, null RHI, 한 번에 몇 분), 서버에서 액터를 스폰해 복제하고 클라이언트 컨트롤러가 소유하게 합니다(그래야 클라이언트가 Server 함수를 부를 수 있음). `--call client:함수@프레임` / `server:함수@프레임`으로 어느 쪽 사본이 부를지 정하고, 양쪽 사본을 모두 기록해 비교합니다. 같은 코드면 같은 값이 나오도록 실행을 고정합니다: 프레임을 시나리오의 dt(기본 1/30초) 간격으로 실제 시간에 맞추고, 서버와 클라이언트가 틱을 시작할 때 잠깐 기다려 같은 프레임에 보낸 패킷이 늘 같은 프레임에 도착하게 하고, 서버가 액터의 다음 네트워크 업데이트에 붙이는 무작위 지연(`net.DisableRandomNetUpdateDelay`)을 끄고, 스폰 전에 난수 씨앗을 고정합니다(무작위 노드도 두 실행에서 같은 수를 뽑음). 그래도 남는 차이를 걸러 내려고 원본을 두 번 실행합니다. 두 원본 실행 사이에서 이미 달랐던 값은 그 차이의 두 배까지 같은 것으로 보고(글자 값은 비교하지 않음) 보고서에 따로 적습니다. `--once`는 원본을 한 번만 실행합니다. Server는 서버에서, Client는 소유 클라이언트에서, Multicast는 양쪽에서 실행되는지까지 확인됩니다. 예: `__dwookit.bat convert verify /Game/BP_X --net --call "client:ServerAdd@5@10" --call "server:MulticastPing@25"`.
  네트워크 검사 동안 PIE는 고정 시간 간격(시나리오의 `dt`)으로 진행하고, 블루프린트 중단점은 메모리에서만 잠시 끕니다(저장하지 않으며 끝나면 다시 켬). 중단점에 멈춘 PIE가 검사를 붙잡지 않게 하기 위해서입니다.
- 시간 제한: 동작 비교와 네트워크 검사는 에디터 프로세스를 20분까지 기다리고 넘으면 끝냅니다(대화 상자나 중단점에서 멈춘 경우). `__dwookit/config.json`의 `"convert": {"timeoutMinutes": 20}`으로 바꿉니다.
- `--record-every N`: N프레임마다 기록합니다(기본 10). 짧게 지나가는 상태(처음 몇 프레임의 분기)까지 비교하려면 `--record-every 1`.
- 바운드 이벤트의 바인딩은 블루프린트가 만든 함수(`BndEvt__...`)와 그것을 옮긴 C++ 함수를 같은 바인딩으로 봅니다.
- 한계: 위젯은 그리지 않으므로 바인딩(속성 바인딩 함수)과 그리기 결과는 비교하지 않습니다. 무작위 값이나 실제 시간을 쓰는 로직은 차이로 나올 수 있습니다. 시나리오가 건드리지 않는 경로(특정 입력, 다른 액터와의 상호작용)는 검증되지 않습니다.

현재 범위: 액터·컴포넌트·위젯·애니메이션 블루프린트의 변수, 컴포넌트(SCS), BindWidget 위젯, 이벤트 디스패처, 함수, 엔진 이벤트·커스텀 이벤트·컴포넌트 바운드 이벤트, Construction Script(`OnConstruction`), 분기·시퀀스·스위치·캐스트·For/ForEach/While·IsValid·FlipFlop.

엔진 표준 매크로와 노드는 엔진이 컴파일하는 그대로 옮깁니다(StandardMacros 그래프와 블루프린트 컴파일러 소스를 확인해 맞춤):
- **흐름**: ForLoopWithBreak(Break 뒤에는 인덱스를 올리지 않고 Completed), ForEachLoopWithBreak, ReverseForEachLoop, Gate(첫 진입에서 Start Closed로 열림 상태를 정함, Open/Close/Toggle), Do N(Counter, Reset), DoOnce(Reset, Start Closed), MultiGate(`UKismetNodeHelperLibrary`의 같은 비트 함수, Start Index·Random·Loop·Reset), Switch Has Authority(ActorMacros: `if (HasAuthority())`, 액터만).
- **부모 호출**(Parent: BeginPlay 같은 노드): 부모의 BlueprintNativeEvent는 `Super::<이름>_Implementation()`을 부릅니다. 네이티브 본문이 없는 BlueprintImplementableEvent는 블루프린트에서도 아무것도 하지 않으므로 호출하지 않고 주석만 남깁니다(`Super::ReceiveBeginPlay()`는 ProcessEvent를 거쳐 자식 블루프린트의 이벤트를 한 번 더 부르게 됨).
- **배열·맵**: MakeArray, MakeMap, 배열 함수(Length, Get, Add, Contains, Insert, Set(Size to Fit), Swap, Append, Reverse, Resize, Identical …, 범위 밖이면 블루프린트처럼 아무것도 안 함), 맵 함수(Add, Find, Contains, Length, Remove, Clear, Keys, Values).
- **열거형·구조체·클래스**: Enum ==/!=, Get Enumerator Name(As String)(엔진과 같은 `UKismetNodeHelperLibrary` 함수), Set Members in Struct(보이는 핀만), 클래스 캐스트(Cast To ...Class), Get Class Defaults(리플렉션으로 읽어 접근 지정자·비트필드와 무관).
- **객체 생성**: SpawnActor from Class(`BeginDeferredActorSpawnFromClass` → `FinishSpawningActor`, 컴파일러의 확장과 같음), Construct Object from Class(`SpawnObject`), Create Widget(`UWidgetBlueprintLibrary::Create`). 블루프린트 클래스의 인스턴스는 가장 가까운 네이티브 부모 타입으로 둡니다.
- **Expose on Spawn 변수**: UHT는 `double` 멤버에 `ExposeOnSpawn`을 받지 않으므로(UE 5.7), 블루프린트의 float(double)이면서 Expose on Spawn인 변수는 C++에서 `float`로 둡니다. 보고서의 Notes에 변수마다 적습니다(값은 float 정밀도).
- **Expose on Spawn 핀**: 컴파일러(`GenerateAssignmentNodes`)와 같은 규칙으로, 연결됐거나 클래스 기본값과 다른 값을 준 핀만 생성 직후(SpawnActor는 `FinishSpawningActor` 전, 즉 BeginPlay 전에) 설정합니다. 이 판단은 export가 클래스 기본 객체와 비교해 적어 둡니다. BlueprintSetter가 있으면 setter로, 없으면 이름으로 설정합니다(`Set*PropertyByName`처럼 RepNotify 없음).
- **비헤이비어 트리 노드 블루프린트**(태스크·데코레이터·서비스): 부모(`BTTask_BlueprintBase` 등)의 `ReceiveExecuteAI`, `PerformConditionCheckAI` 같은 이벤트는 BlueprintImplementableEvent라, 본문은 `<이벤트>Native`로 옮기고 블루프린트에는 이벤트와 호출 노드만 남깁니다. 엔진은 블루프린트가 그 이벤트를 구현했는지 보고 호출 여부를 정하므로, 이벤트를 남겨야 동작이 같습니다. 블랙보드 함수의 숨은 `NodeOwner`처럼 DefaultToSelf인 핀은 self로 넘깁니다.
- **복제 커스텀 이벤트**(Run on Server / Run on owning Client / Multicast, Reliable): `UFUNCTION(Server|Client|NetMulticast, Reliable|Unreliable)`로 선언하고 본문은 `_Implementation`에 둡니다. 호출은 UHT가 만든 함수를 거치므로 보내기·로컬 실행 규칙이 블루프린트와 같습니다. 문자열·구조체·배열 매개변수는 UHT 규칙대로 const 참조. 블루프린트 함수는 복제 설정이 없으므로 대상이 아닙니다.
- **다른 블루프린트 클래스의 변수 읽기·쓰기**: C++ 타입이 없으므로 이름으로 읽고 씁니다(`DwoNative::GetProperty` / `SetProperty`). 복제 변수 쓰기는 블루프린트에 남습니다.
- **델리게이트**: Create Event, 커스텀 이벤트를 Set Timer by Event 등 델리게이트 인자로 넘기기, Bind / Unbind / Unbind All(디스패처를 이름으로 찾아 VM처럼 묶음; 블루프린트 클래스의 디스패처에도 동작).

이 노드들은 QA 프로젝트에서 실제 블루프린트로 검증했습니다: `tests/fixtures/native/lab/*.build.json`으로 테스트 블루프린트를 만들고(`tests/qa-lab.ps1`, QA 전용 플러그인 DwoQA), rebase(값 차이 0)와 동작 비교(같음)를 거쳤습니다.

엔진과 같은 방식으로 옮기는 것:
- **지연(latent) 액션**(Delay, RetriggerableDelay, MoveComponentTo …): 호출은 그대로 두고, Completed 뒤의 흐름을 별도 UFUNCTION(`Latent_<노드>`)으로 만들어 latent 액션 매니저가 부르게 합니다. UUID는 블루프린트 컴파일러와 같은 노드 GUID 해시라, 대기 중 재호출 무시 같은 동작이 같습니다. 이벤트 인자는 멤버로 복사해 나중에 읽어도 블루프린트 프레임처럼 남아 있습니다. `Move`/`Stop`처럼 실행 핀이 여러 개인 노드(ExpandEnumAsExecs)는 들어온 핀에 맞는 값을 넘깁니다. 루프 안의 지연은 블루프린트에 남습니다.
- **타임라인**: 블루프린트가 만들던 것(`UBlueprintGeneratedClass::CreateTimelineComponent`)과 같은 순서로 `OnConstruction`에서 컴포넌트를 만듭니다. 길이·자동 재생·반복·복제·틱 그룹·시간 팽창 무시, 커브 키(탄젠트까지 저장된 값 그대로), 이벤트 트랙, Update/Finished가 같습니다. 외부 커브 에셋은 하드 참조로 유지합니다. 타임라인을 재생하는 코드가 하나라도 블루프린트에 남으면 타임라인도 남습니다. rebase는 타임라인 템플릿과 트랙 속성을 C++ 멤버로 옮기고 이름을 다시 연결합니다.
- **입력 이벤트**(InputAction, InputKey, InputAxis, Enhanced Input): 엔진이 블루프린트 입력을 묶는 자리(폰 `SetupPlayerInputComponent`, 플레이어 컨트롤러 `SetupInputComponent`, 그 밖의 액터 `EnableInput`)에서 같은 규칙(부모 바인딩 덮어쓰기, 입력 소비, 일시정지 중 실행)으로 묶습니다. Key·ActionValue 같은 출력은 블루프린트의 임시 변수처럼 멤버에 둡니다.
- **부모의 BlueprintNativeEvent**: `_Implementation` 오버라이드로 옮깁니다(이벤트와 함수 그래프 모두).
- **부모의 BlueprintImplementableEvent**: C++에서는 오버라이드할 수 없으므로 본문을 `<이벤트>Native` 함수로 옮기고, 블루프린트에는 그 이벤트와 C++ 호출 노드 하나만 남깁니다(rebase가 연결). 부모 C++가 이벤트를 부르는 경로는 그대로입니다.
- **블루프린트 인터페이스 이벤트**: C++ 클래스는 블루프린트 인터페이스를 구현할 수 없으므로 위와 같이 옮깁니다(인터페이스 이벤트와 호출 노드 하나가 남음). 분할된 핀(Axis X/Y)은 rebase가 구조체로 다시 합쳐 넘깁니다.
- **출력이 있는 인터페이스 함수**(함수 그래프로 구현): 본문을 `<함수>Native`(출력은 참조 매개변수)로 옮기고, 인터페이스 그래프에는 진입 → C++ 호출 → 반환만 남깁니다. 반환 노드가 여럿이면 하나만 남기고 C++가 각 경로에서 반환합니다.
- **인터페이스 메시지 호출**: 블루프린트 VM처럼, 대상의 클래스가 인터페이스를 구현할 때만 이름으로 함수를 찾아 실행합니다(`DwoNative::FCall`, 숫자는 핀처럼 변환). 블루프린트 인터페이스에도 C++ 인터페이스에도 동작합니다.
- **다른 이벤트의 인자 읽기**: 블루프린트는 이벤트 인자를 프레임에 남겨 두어 다른 이벤트가 마지막 값을 읽을 수 있습니다. 그 인자를 이벤트가 실행될 때 멤버에 복사해 같은 값을 읽습니다.
- **위젯 블루프린트인 자식 위젯**(UI_Thumbstick 같은): BindWidget 멤버를 가장 가까운 네이티브 부모 타입(`UUserWidget`)으로 선언하고, 그 위젯의 디스패처에 바운드된 이벤트는 이름으로 묶습니다(`DwoNative::AddDynamicByName`). 블루프린트에 남는 코드가 그 위젯을 쓰면 위젯은 블루프린트에 남습니다(타입이 바뀌면 안 되므로).

블루프린트에 남는 것: 블루프린트 매크로·구조체·열거형을 쓰는 코드, AddComponent 노드, 터치·벡터 축 입력, AnimGraph(상태 머신), 비헤이비어 트리·블랙보드 에셋 자체(데이터라 옮길 대상이 아님).

rebase 안전장치: 블루프린트에 남는 실행 흐름이 C++로 옮긴 노드로 이어지면(그 뒤 코드가 조용히 끊기므로) 저장하지 않습니다.

### 에이전트 안내 (`agent`)

연결하면 켠 에이전트(Claude Code, GitHub Copilot, Codex, Gemini CLI)가 dwookit가 만든 자료를 알고 시작하도록 안내 파일을 둡니다. 모두 git exclude에 들어가 `git status`에 보이지 않고, `uninstall`이 지웁니다.

**에이전트 켜고 끄기.** 프로젝트마다 에이전트를 켜고 끕니다. 연결 전 프로젝트 화면(도구 목록 위 "AI 에이전트")과 홈 › AI 지침·스킬에서 고르고, 명령은 `__dwookit.bat agent use --targets claude,copilot,codex,gemini`(이름만 써도 됨: `agent use claude gemini`, 연결할 때 `connect --targets ...`)입니다. 모르는 이름은 실패로 끝납니다. 고르지 않으면 Claude Code와 Copilot은 켜지고, Codex와 Gemini CLI는 이 PC에서 쓰고 있을 때(`~/.codex`·`CODEX_HOME`, `~/.gemini`, 또는 PATH에 있음) 켜집니다. 환경 변수 `DWOOKIT_AGENTS`로 기본값을 고정할 수 있습니다. 끈 에이전트의 파일은 지웁니다.

| 파일 | 누가 읽나 | 내용 |
|---|---|---|
| `__dwookit/context/AGENT.md` | 둘 다 | 추적 블루프린트 현황(바뀐 것 표시), 읽는 순서(index → 개요 → parts → json), 큰 작업은 싼 서브에이전트(Haiku 등)에 부분별 요약을 맡기고 그 요약으로 설계할 것, 결과물은 C++(BlueprintCallable 등) 또는 정해진 형식의 에디터 체크리스트, "설명 없이 변경 목록만", 확인 명령. 연결·update·analyze·bp export 때 다시 씀 |
| `CLAUDE.local.md` | Claude Code | 관리 블록 하나: `@__dwookit/context/AGENT.md`, `@.github/instructions/project.instructions.md`. 이미 있는 파일은 블록만 넣고 빼며(인코딩·줄바꿈 유지), git에 커밋된 파일은 건드리지 않음 |
| `.github/instructions/dwookit.instructions.md` | Copilot | `applyTo: "**"`, AGENT.md를 먼저 읽으라는 안내. GitHub 문서 기준으로 VS Code·Visual Studio·JetBrains IDE(Rider 포함)·Xcode의 Copilot 채팅, Copilot CLI, 클라우드 에이전트가 `.github/instructions/**/*.instructions.md`를 읽습니다(Eclipse 채팅은 `copilot-instructions.md`만) |
| `AGENTS.md` | Codex | 프로젝트에 **없을 때만** 만듭니다. AGENT.md, 고른 지침서, 사용자 지침을 경로로 알려 줌. 커밋된 파일이나 사용자의 파일은 건드리지 않고, 넣을 한 줄만 알려 줍니다. library의 `AGENTS.md`를 고르면 그 파일이 대신 들어갑니다 |
| `GEMINI.md` | Gemini CLI | 같은 규칙. `@./__dwookit/context/AGENT.md`처럼 `@`로 불러옵니다 |
| `.github/instructions/project.instructions.md` | 둘 다 | **사용자 지침**. 빈 파일(머리말만)로 만들어 두고 다시 쓰지 않습니다. 네이밍, 폴더 구조, "Tick 금지" 같은 규칙을 적으면 AGENT.md보다 우선합니다. `uninstall`은 내용이 있으면 `%LOCALAPPDATA%\dwookit\uninstalled\<프로젝트-시각>\instructions\`에 백업한 뒤 지웁니다. 팀과 공유하려면 `git add -f`로 커밋하세요(커밋된 파일은 지우지 않음) |

`agent off`는 안내 파일을 지우고 이후에도 쓰지 않습니다(사용자 지침은 남김). `agent on`으로 되돌립니다. `agent status`는 파일별 상태를 보여 줍니다.

#### 도구별 에이전트 스킬

도구마다 자기 스킬을 dwookit의 `agent-context/<도구>/`에 가지고 있습니다. **그 도구를 설치하면** 켠 에이전트의 예약 폴더에 복사하고, **도구를 제거하면**(`tool remove`, `agent off`, `uninstall`) 지웁니다. 스킬은 에이전트가 설명만 들고 있다가 일이 맞을 때 불러 읽으므로, 매 대화에 쓰이는 비용이 작습니다. `AGENT.md`에도 설치된 도구의 스킬 목록이 적힙니다.

| 도구 | 스킬 | 언제 쓰나 |
|---|---|---|
| DwoConvert | `dwookit-convert` | 블루프린트 로직을 C++로 옮길 때: 직접 쓰지 않고 `convert plan`으로 확인한 뒤 `convert run`(생성·빌드·전환·동작 비교) |
| DwoAssist | `dwookit-assist` | 그래프 정리·정리 검사 (노드 좌표를 직접 계산하지 않음) |
| DwoCanvas | `dwookit-canvas` | UI 위젯을 디자인 파일로 쓰고 검사·가져오기 |
| DwoBridge | `dwookit-bridge` | MCP 도구를 싼 순서로 쓰기: `dwookit_status` → `bp_find` → `bp_context` → `bp_refs` → 그때만 결과 파일. 에디터 도구는 "지금 상태"가 필요할 때만 |

| 에이전트 | 스킬 폴더 | 규칙 폴더 (`agent-context/<도구>/rules/`, 지금은 없음) |
|---|---|---|
| Claude Code | `.claude/skills/<이름>/` | `.claude/rules/<이름>.md` |
| GitHub Copilot | `.github/skills/<이름>/` | `.github/instructions/<이름>.instructions.md` |
| Codex, Gemini CLI | `.agents/skills/<이름>/` (둘이 함께 읽는 폴더, 하나만 복사) | 없음 (AGENT.md로 전달) |

- 복사한 스킬 폴더에는 `.dwookit-tool` 표식이 있고, 넣은 경로는 `__dwookit/context/tool-context.json`과 `installed.json`에 적어 git exclude에 더합니다. 같은 이름의 폴더가 이미 있고 표식이 없거나 git이 추적하면 건드리지 않습니다.
- 이름은 모두 `dwookit-`로 시작해 사용자의 스킬과 겹치지 않습니다. 새 도구는 `agent-context/<도구 id>/skills/dwookit-<이름>/SKILL.md`(앞머리 `name`, `description`)를 두고 카탈로그에 `<도구>-agent-skill`로 등록합니다. `python tools/dwookit_context.py list`가 형식을 검사합니다.

### 지침서·스킬 library (창: 홈 › AI 지침·스킬)

팀 규칙 같은 **지침서**(에이전트가 항상 읽는 규칙)와 **스킬**(필요할 때 불러 쓰는 작업 절차)을 dwookit 폴더의 `library/`에 올려 두고, 프로젝트마다 골라 적용합니다. 대상 에이전트는 **Claude Code, GitHub Copilot, Codex, Gemini CLI**이며, 프로젝트마다 켠 에이전트에만 적용합니다. `library/`는 git에서 제외되어 dwookit 저장소에 섞이지 않습니다.

| 단계 | 창 | 명령 |
|---|---|---|
| 올리기 | 지침서 올리기(.md, .txt), 스킬 폴더 올리기(SKILL.md가 있는 폴더), ZIP·SKILL.md 올리기 | `dwookit.bat library add-instruction <파일>`, `library add-skill <폴더 \| SKILL.md \| zip>` |
| 연결 전 고르기 | 체크한 항목과 에이전트가 이 PC의 기본값으로 저장됨 | `library defaults --instructions a,b --skills x --targets claude,copilot` |
| 연결하며 적용 | 연결하고 적용 (도구 설치·연결만 하기도 기본값을 적용) | `__dwookit.bat connect --instructions a,b --skills x --targets claude,copilot` |
| 연결 후 바꾸기 | 체크를 바꾸고 이 프로젝트에 적용 | `__dwookit.bat agent use ...` (뺀 항목은 프로젝트에서 지움) |
| 연결 해제 | 연결 해제 | `uninstall`이 dwookit가 넣은 지침서·스킬을 모두 지움. library는 남음 |

- 올릴 때 검사: 지침서는 256 KB 이하의 Markdown·텍스트. 스킬 이름은 소문자·숫자·하이픈(64자 이하)으로 바꾸고 폴더 이름과 맞춥니다(Copilot은 다르면 읽지 않음). SKILL.md에 `name`·`description`이 없으면 채웁니다(두 에이전트 모두 description으로 스킬을 고름). 스킬은 파일 200개·20 MB 이하, ZIP 안의 `..`·절대 경로는 거부합니다.
- 프로젝트에 넣는 곳: Claude Code는 `CLAUDE.local.md` 관리 블록에 `@__dwookit/context/instructions/<이름>.md`를 더하고 스킬을 `.claude/skills/<이름>/`에, Copilot은 `.github/instructions/dwookit-<이름>.instructions.md`(지침서 앞머리의 `applyTo`, 없으면 `"**"`)와 `.github/skills/<이름>/`에 둡니다. Codex는 dwookit가 만든 `AGENTS.md`가 지침서 경로를 알려 주고, Gemini CLI는 `GEMINI.md`가 `@`로 불러옵니다. 두 에이전트의 스킬은 함께 읽는 `.agents/skills/<이름>/`에 한 번 넣습니다.
- 같은 이름의 폴더·파일이 이미 있고 dwookit 표식(`.dwookit-managed`, 관리 주석)이 없거나 git에 커밋되어 있으면 건드리지 않고 알려 줍니다. 넣은 경로는 `__dwookit/context/installed.json`에 적어 git exclude에 더하므로 `git status`에 보이지 않습니다.
- `DWOOKIT_LIBRARY` 환경 변수로 library 위치를 바꿀 수 있습니다(팀 공유 폴더 등).

#### 에이전트 예약 폴더

library는 각 에이전트가 저장소에서 읽는 **예약 폴더**를 그대로 따릅니다(Claude Code·GitHub Copilot·Codex·Gemini CLI 공식 문서 기준). 창은 열 때마다 library를 다시 읽어 파일마다 체크박스를 보여 주고, 체크한 파일은 프로젝트의 **같은 경로**에 복사합니다(폴더가 없으면 만듦). library 폴더에 파일을 직접 넣어도 목록에 나옵니다.

| library 경로 | 에이전트 | 프로젝트에 적용 |
|---|---|---|
| `AGENTS.md` | 공통 (Codex, Copilot 등) | `AGENTS.md` (고르면 dwookit가 Codex용으로 만드는 파일 대신 들어감) |
| `.agents/skills/<이름>/SKILL.md` | Codex, Gemini CLI | `.agents/skills/<이름>/` |
| `GEMINI.md` | Gemini CLI | `GEMINI.md` (고르면 dwookit가 만드는 파일 대신 들어감) |
| `CLAUDE.md` | Claude Code | `CLAUDE.md` (이미 있으면 건드리지 않음) |
| `.claude/rules/**/*.md` | Claude Code | `.claude/rules/` (앞머리 `paths` 선택) |
| `.claude/skills/<이름>/SKILL.md` | Claude Code | `.claude/skills/<이름>/` |
| `.claude/agents/**/*.md` | Claude Code | `.claude/agents/` (앞머리 `name`, `description`, 없으면 올릴 때 채움) |
| `.claude/commands/**/*.md` | Claude Code | `.claude/commands/` |
| `.claude/hooks/<이름>.json` | Claude Code | `{"hooks": …}`를 `.claude/settings.local.json`에 합침. 같은 이름의 폴더(스크립트)는 `.claude/hooks/<이름>/`에 복사 |
| `.github/copilot-instructions.md` | Copilot | `.github/copilot-instructions.md` (이미 있으면 건드리지 않음) |
| `.github/instructions/**/*.instructions.md` | Copilot | `.github/instructions/` (앞머리 `applyTo`, 없으면 `"**"`) |
| `.github/prompts/*.prompt.md` | Copilot (VS Code) | `.github/prompts/` |
| `.github/agents/*.agent.md` | Copilot | `.github/agents/` (앞머리 `description`) |
| `.github/skills/<이름>/SKILL.md` | Copilot | `.github/skills/<이름>/` |
| `.github/hooks/<이름>.json` | Copilot | `.github/hooks/` (`"version": 1`이 없으면 올릴 때 더함) |

| 단계 | 창 | 명령 |
|---|---|---|
| 올리기 (library로) | 종류마다 올리기..., 폴더·ZIP에서 가져오기..., 라이브러리 폴더 열기 | `dwookit.bat library add --kind <종류> <파일 \| 폴더>`, `library import <저장소 폴더 \| zip>`, `library init` |
| 적용 | 체크하고 이 프로젝트에 적용 | `__dwookit.bat agent use --files "AGENTS.md,.claude/agents/reviewer.md"` |
| 기본값 | 연결 전 체크 | `library defaults --files ...` |

- 프로젝트에 이미 있는 파일 중 dwookit가 넣지 않은 것(`installed.json`에 없는 것)이나 git이 추적하는 파일은 덮어쓰지 않습니다. 넣은 경로는 `installed.json`에 적어 git exclude에 더하고, 체크를 빼거나 `uninstall`하면 지웁니다.
- Claude 훅: 사용자가 `.claude/settings.local.json`에 적은 다른 설정은 그대로 두고, dwookit가 더한 훅만 `__dwookit/context/claude-hooks.json`에 기록해 정확히 그것만 뺍니다. 파일을 dwookit가 만들었고 비게 되면 지웁니다.
- 켠 에이전트의 예약 폴더만 적용합니다. `AGENTS.md`는 어느 에이전트든 하나만 켜도 적용합니다.

### 개인 지침 (창: 홈 › AI 지침·스킬 › 개인 지침)

연결한 모든 프로젝트에 **항상** 들어가는 지침서·스킬·훅입니다. 두 가지가 함께 들어갑니다.

- **기본 지침** (`packs/best-practice/`, dwookit에 들어 있음): [claude-code-best-practice](https://github.com/shanraisshan/claude-code-best-practice)를 요약한 작업 원칙 지침서, 위험한 명령 차단 훅, C++ 자동 정렬 훅. 받은 사람 누구나 켜진 채로 씁니다. 이 PC에서 끄려면 `dwookit.bat personal off best-practice`(다시 켜기 `personal on best-practice`)나 창의 체크를 씁니다. 반영한 커밋은 `packs/best-practice/source.json`에 있습니다.
- **내 개인 지침** (`personal/`, git에서 제외): 내 작업 원칙, 개인 스킬, 훅. 끄는 체크가 없습니다. 기본 지침과 같은 이름의 훅·스킬을 두면 이쪽이 대신 들어갑니다.

dwookit가 AI 안내를 다시 쓸 때마다(연결, 업데이트, 분석, 블루프린트 내보내기, `agent use`, 도구 설치·업데이트·제거) 함께 반영됩니다. 들어가는 곳은 에이전트가 읽는 **개인 위치**뿐입니다.

| 에이전트 | 지침서 | 훅 |
|---|---|---|
| Claude Code | `CLAUDE.local.md` 관리 블록이 `@__dwookit/context/instructions/<사본>.md`를 불러옴 (`personal-<이름>`, `best-practice-<이름>`) | `.claude/settings.local.json` |
| GitHub Copilot | `.github/instructions/dwookit-<사본>.instructions.md` (`applyTo: "**"`) | `.claude/settings.local.json` (Copilot CLI·VS Code가 함께 읽음) |
| Codex | 프로젝트에 `AGENTS.md`가 없으면 dwookit가 만든 `AGENTS.md`, 팀 `AGENTS.md`가 있으면 `.codex/config.toml`의 `developer_instructions` (Codex는 폴더마다 AGENTS.md 하나만 읽음) | `.codex/hooks.json` |
| Gemini CLI | dwookit가 만든 `GEMINI.md`가 있을 때만 | 없음 |

- 스킬은 켠 에이전트의 스킬 폴더(`.claude/skills/<이름>/`, `.github/skills/<이름>/`, `.agents/skills/<이름>/`)에 넣습니다. library에 같은 이름이 있으면 개인 것을 넣습니다.
- 훅 스크립트는 `.claude/hooks/<이름>/`에 한 번만 복사하고, 모든 에이전트의 훅 명령이 그 폴더를 절대 경로로 가리킵니다(훅 JSON의 `${DWOOKIT_HOOK_DIR}`). 차단 훅은 Claude Code·Codex·Copilot이 보내는 입력을 모두 읽고 exit 2로 막습니다(Copilot에는 `permissionDecision: deny`도 냄).
- Codex는 **신뢰한 프로젝트**에서만 `.codex/`를 읽고, 훅은 처음에 `/hooks`에서 검토·신뢰해야 실행합니다. 프로젝트나 팀의 `.codex/config.toml`·`.codex/hooks.json`이 이미 있으면 건드리지 않습니다.
- **팀 지침은 건드리지 않습니다**: 커밋된 `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.claude/settings.json`, `.github/copilot-instructions.md`, git이 추적하는 모든 파일. 넣은 사본은 git exclude에 더해 `git status`에 보이지 않고, 기본 지침을 끄거나 `uninstall`하면 지웁니다.
- 창: 기본 지침은 켜고 끄는 체크(연결된 프로젝트는 바로 다시 씀), 내 개인 지침은 켜진 체크(끌 수 없음)로 보여 주고, **개인 지침 폴더 열기**로 `personal/`을 엽니다. 명령: `dwookit.bat personal` (목록), `personal on|off <기본 지침>`, `personal init` (폴더 만들기), `personal path`.
- `DWOOKIT_PERSONAL`, `DWOOKIT_PACKS` 환경 변수로 위치를 바꿀 수 있습니다.

전체 목록과 계획 중인 도구(정적 분석 등)는 `tools/catalog.json` 또는 `__dwookit.bat tools`로 확인합니다. 카탈로그 항목은 `tool` 값(lens, canvas, convert, assist, bridge, builder, forge)으로 묶이고, 도구 안의 세부 기능은 `feature`(예: lens의 `live state`)로 표시됩니다.

## DwoAssist: 블루프린트 그래프 정리

설치: `__dwookit.bat tool install assist --from <BlueprintAssist.uplugin이 있는 폴더>` (창: 도구 목록 › DwoAssist › 설치가 폴더를 묻습니다).
- 프로젝트 `Plugins`나 엔진 `Plugins`에 Blueprint Assist가 이미 있으면 그것을 쓰고, 없으면 지정한 폴더를 `Plugins/__BlueprintAssist`로 복사합니다(git에서 숨김). 폴더는 PC마다 `%LOCALAPPDATA%\dwookit\assist.json`에 기억해 다음 업데이트는 `--from` 없이 됩니다.
- 지정한 Blueprint Assist가 다른 엔진용(예: `EngineVersion` 5.3)이면 설치 전에 멈춥니다.
- dwookit의 `DwoAssist` 플러그인(에디터 전용)을 그 Blueprint Assist에 맞춰 빌드해 `Plugins/__DwoAssist`에 넣습니다.
- 창 (도구 › DwoAssist): 왼쪽에서 대상(`/Game`, 폴더, 블루프린트 경로)을 적고 **정리 검사**(`assist check <경로>`, 아무것도 저장하지 않음)나 **그래프 정리**(`assist format <경로>`, 확인 후 블루프린트 저장)를 실행합니다. 언리얼 에디터가 열려 `DwoAssist.Check|Format`을 실행하고 스스로 닫힙니다(이 프로젝트를 연 에디터가 있으면 거부). 가운데는 고른 기록의 그래프별 상태(정리 안 됨 · 정리함 · 건너뜀 · 오류)와 움직인 노드 수, 오른쪽은 그 블루프린트만 검사·정리하는 버튼과 결과 파일(`__dwookit/data/assist/<check|format>-<시각>.json`, `.md`)입니다. `assist status`는 마지막 검사와 정리를 보여 줍니다.
- 제거(`tool remove assist`)는 `__DwoAssist`와 dwookit가 복사한 `__BlueprintAssist`만 지웁니다. 프로젝트나 엔진에 원래 있던 Blueprint Assist와 정리된 블루프린트는 그대로입니다.

| 실행하는 곳 | 모든 그래프 정리 (저장) | 정리 검사 (바꾸지 않음) |
|---|---|---|
| 블루프린트 편집기 | dwookit 메뉴 › 그래프 정리 (DwoAssist) › 모든 그래프 정리 | … › 정리 검사 |
| 콘텐츠 브라우저 | 블루프린트 여러 개 우클릭 › 그래프 정리 (DwoAssist) › 모든 그래프 정리 | … › 정리 검사 |
| 에디터 콘솔 | `DwoAssist.Format /Game/경로/BP_A /Game/폴더` | `DwoAssist.Check /Game/폴더` |

- 정리: 이벤트 그래프·함수·매크로를 하나씩 열어 Blueprint Assist의 정리 기능으로 정리하고 블루프린트를 저장합니다. 그래프를 열지 않았던 블루프린트는 끝나면 닫습니다.
- 검사: 같은 정리를 해 보고 노드가 얼마나 움직였는지 잰 뒤 되돌립니다. 노드가 움직이는 그래프가 "정리 안 된 그래프"입니다. 블루프린트는 저장되지 않습니다.
- 데이터 전용 블루프린트와 블루프린트 인터페이스는 정리할 그래프가 없어 건너뜁니다.
- 자동 실행: `UnrealEditor <uproject> -DwoAssistQuit -ExecCmds="DwoAssist.Check /Game/폴더"`는 검사 뒤 에디터를 닫습니다(CI, 에이전트용). 그래프를 그려야 하므로 창이 있는 에디터가 필요합니다(`-nullrhi` 불가).
- 결과: `__dwookit/data/assist/check-<시각>.md`(사람·AI가 먼저 읽는 요약: 움직인 노드가 많은 그래프 순)와 `.json`(`dwookit.assist/1`: 그래프마다 상태, 노드 수, 움직인 노드 수, 최대·평균 이동), `latest-check.json`·`latest-format.json`. 실행 중에는 `running.json`(`pid`, `mode`)을 두고 끝나면 지웁니다. DwoBridge는 이 파일을 보고 그동안 편집 도구를 거부합니다.

## DwoBridge: AI 에이전트용 MCP 서버

AI 에이전트가 dwookit의 결과와 열린 언리얼 에디터를 MCP 도구로 바로 묻게 합니다. 에이전트가 파일을 찾아 읽거나 사용자에게 화면을 묻는 대신 짧은 답(8000자 상한)을 받습니다. 기본은 **읽기만** 하고, 사용자가 편집을 허용하면 열린 레벨과 에셋을 바꿉니다(아래 편집 도구). 설계는 [docs/DWOBRIDGE.md](docs/DWOBRIDGE.md)에 있습니다.

```bat
__dwookit.bat tool install bridge        :: 설치: Plugins/__DwoBridge (미리 빌드, 에디터 전용, git에서 숨김). 프로젝트 파일은 그대로
__dwookit.bat bridge register claude     :: Claude Code에 등록 (claude mcp add --scope local: ~/.claude.json, 이 프로젝트에서만)
__dwookit.bat bridge register show       :: Copilot(VS Code), Codex, Gemini CLI에 붙여 넣을 설정
__dwookit.bat bridge [status]            :: 등록 상태, 제공 중인 MCP 도구, 에디터 실행 여부, 최근 호출
__dwookit.bat bridge unregister          :: 등록 해제 (tool remove bridge, uninstall도 해제함)
__dwookit.bat bridge allow edit on|off   :: 에이전트가 열린 에디터를 바꿔도 되는지 (기본 꺼짐. 창의 "편집 허용" 체크와 같음)
__dwookit.bat bridge off | on            :: 지우지 않고 끄고 켜기 (창의 "켜기" 체크와 같음)
Dwo actors Light                         :: 사람이 명령 창에서 같은 도구를 (아래 "명령으로 쓰기"). 에디터 Cmd 칸에서는 Dwo actors Light
```

- 에이전트는 서버를 `cmd /c <프로젝트>\__dwookit.bat bridge serve`로 시작합니다. 실행 파일은 이 명령만 PowerShell을 거치지 않고 Python으로 바로 실행합니다(stdout은 에이전트와 주고받는 통로라 다른 출력이 섞이면 안 되고, 시작도 빠름. 실측 0.4초 안).
- **켜고 끄기:** `bridge off`(또는 창의 "켜기" 해제)는 설치와 에이전트 등록을 그대로 두고 MCP 도구를 하나도 주지 않습니다(도구 정의 비용 0, 부르면 "꺼져 있음"). 열린 에디터의 플러그인은 1초 안에 응답을 멈추고 `endpoint.json`을 지웁니다. `bridge on`이면 에디터를 다시 열지 않아도 새 토큰으로 다시 답하고, 실행 중인 에이전트는 목록 변경 알림을 받아 도구를 다시 받습니다. 설정은 `__dwookit/bridge.json`의 `enabled`입니다.
- 에디터가 꺼져 있어도 등록은 그대로입니다. 결과 파일 도구는 그대로 답하고, 에디터 도구는 "에디터를 여세요"라고 답합니다.

| 도구 | 에디터 | 답 |
|---|---|---|
| `dwookit_status` | 불필요 | 엔진, 설치된 도구, 블루프린트 결과의 신선도(`ctx stale`), 에디터 실행 여부, 먼저 읽을 것 |
| `bp_find`, `bp_context`, `bp_refs` | 불필요 | DwoLens의 `ctx find`·`bp`·`refs` 결과. DwoLens가 설치되어 있을 때만 목록에 나옴 |
| `editor_state` | 필요 | 열린 맵, PIE 여부, 저장 안 한 패키지, 열린 에셋 편집기, 선택한 액터·에셋 |
| `asset_find` | 필요 | Asset Registry에서 콘텐츠 경로 아래 에셋을 클래스·이름으로 (`limit`·`cursor` 페이지) |
| `asset_info` | 필요 | 에셋 하나의 클래스, 태그(바이너리는 크기만), 디스크 크기, 의존·참조. DwoLens 결과가 있으면 그 경로(`dwookitExport`) |
| `level_actors` | 필요 | 열린 레벨의 액터: 라벨, 클래스, 아웃라이너 폴더, 위치 (클래스·이름·폴더로 거름, 페이지) |
| `object_get` | 필요 | 액터, 그 컴포넌트, 에셋(블루프린트는 클래스 기본값)의 속성 값. 속성 이름이나 디테일 패널의 이름으로 |
| `log_tail` | 필요 | 출력 로그: 지난 호출 이후 줄만(플러그인이 마지막 5000줄을 보관), 경고·오류만 고를 수 있음 |

편집 도구 (편집을 허용했을 때만 목록에 나옴):

| 도구 | 하는 일 |
|---|---|
| `object_set` | 액터·컴포넌트·에셋(블루프린트는 클래스 기본값)의 속성 값을 디테일 패널이 받는 글로(`"1.5"`, `"Movable"`), 액터는 `location`·`rotation`·`scale`도. 값은 먼저 따로 읽어 보고 맞을 때만 넣음(`"abc"`를 숫자에 넣으면 거부). 디테일 패널에서 못 바꾸는 속성도 거부. `component`는 이름, 클래스(`PointLight`), 그 컴포넌트를 가진 속성 이름으로 |
| `actor_spawn`, `actor_delete` | 열린 레벨에 액터 놓기(네이티브 클래스나 블루프린트 경로, 위치·회전·라벨·폴더), 라벨로 지우기(하나라도 없으면 아무것도 안 지움) |
| `bp_compile` | 블루프린트 컴파일, 상태와 오류·경고 메시지 |
| `pie_start`, `pie_stop` | Play In Editor 시작·중지 (레벨 뷰포트에서) |
| `undo` | 마지막 변경이 DwoBridge의 것일 때만 되돌림. 사용자가 한 변경이면 거부 |
| `save` | 이름을 준 패키지만 저장. 한 번도 저장하지 않은 패키지(새 맵)는 저장하지 않음 |

- 편집 하나가 에디터 트랜잭션 하나(`DwoBridge: <도구> <대상>`)라 Ctrl+Z, 편집 › 실행 취소 기록, `undo`로 되돌립니다. 바꿀 때마다 에디터 오른쪽 아래에 "AI가 바꿈 (DwoBridge): …" 알림이 뜹니다.
- `save` 말고는 아무것도 저장하지 않습니다. 바뀐 패키지는 응답의 `changed`, 호출 기록, 창의 호출 자세히에 남습니다.
- World Partition 레벨에서는 액터마다 패키지가 따로라(`__ExternalActors__/…`) `changed`에 그 패키지가 나옵니다.
- PIE 중에는 `pie_stop` 말고는 편집을 거부합니다. 에디터 메뉴 작업(DwoConvert "C++로 전환")이 이 에디터를 닫으려는 중이거나(`editor-task.json`), DwoAssist가 이 에디터에서 그래프를 정리·검사하는 중이면(`data/assist/running.json`) 거부합니다.
- 허용은 `__dwookit/bridge.json`의 `allow.edit`이며 사용자만 바꿉니다(MCP 도구로는 못 바꿈). 플러그인도 호출마다 다시 확인합니다. 허용을 바꾸면 실행 중인 에이전트는 다음 호출 뒤에 새 목록을 받습니다(`notifications/tools/list_changed`).

- **안전:** 플러그인은 에디터가 뜨면 `127.0.0.1`의 47780~47799 중 빈 포트에서 듣고, 포트와 에디터 세션마다 새로 만든 토큰을 `__dwookit/data/bridge/endpoint.json`에 씁니다(에디터를 닫으면 지움). 토큰이 없거나 틀린 요청(401), `Origin` 헤더가 있는 요청(403, 브라우저의 웹 페이지), 다른 주소에서 온 요청은 거부합니다. 프로젝트의 `Engine.ini`가 HTTP 서버를 localhost가 아닌 곳에 바인드하게 하면(`[HTTPServer.Listeners]`) 열지 않고 이유를 endpoint.json과 창에 남깁니다. 커맨드릿과 `-unattended` 실행에서는 시작하지 않습니다.
- **바꾸는 것:** 편집이 꺼져 있으면 없음(`object_get`은 읽을 에셋을 메모리에 불러올 수 있음). 켜면 에이전트가 부른 편집 도구만큼 열린 레벨과 에셋을 바꾸고, `save`를 불렀을 때만 디스크에 씁니다.
- 도구 정의는 10개에 4,456자(약 1,100토큰, QA 프로젝트, DwoLens와 에디터 플러그인이 있을 때), 편집을 허용하면 18개에 6,999자(약 1,750토큰)이고, 호출은 대부분 0.1~0.35초입니다. 에디터가 백그라운드에서 느리게 돌 때도 같았습니다.
- 호출마다 `__dwookit/data/bridge/calls.jsonl`에 시각, 도구, 인자, 응답 크기, 오류, 걸린 시간을 남깁니다.
### 명령으로 쓰기: `Dwo` (명령 창과 에디터 Cmd 칸)

에이전트 없이 사람이나 스크립트가 같은 도구를 씁니다. dwookit 창을 열지 않고, 에디터가 열려 있는 동안에도 됩니다. 명령 이름은 `Dwo`이고 소문자 `dwo`도 같습니다(명령 창도 언리얼 콘솔도 대소문자를 가리지 않음). 자세한 사용법은 [docs/DWO-COMMANDS.md](docs/DWO-COMMANDS.md).

```bat
Dwo state                                     :: 열린 맵, PIE, 저장 안 한 패키지, 선택
Dwo actors Light                              :: 레벨 액터 (이름 일부, class=PointLight, folder=...)
Dwo get DirectionalLight Intensity component=LightComponent0
Dwo set DirectionalLight Intensity=5 component=LightComponent0    :: 편집 허용이 켜져 있을 때만
Dwo spawn PointLight location="0 0 300" label=Lamp
Dwo delete Lamp | Dwo undo | Dwo save /Game/Maps/Main
Dwo assets /Game/Characters class=Blueprint | Dwo asset /Game/BP_Player | Dwo bpcompile /Game/BP_Player
Dwo pie start | Dwo pie stop | Dwo tail error
Dwo status | Dwo bp find Player | Dwo help   :: dwookit의 다른 명령도 모두 (__dwookit.bat <명령>과 같음)
dwookit.bat path on | off                     :: 어느 명령 창에서나 Dwo (사용자 PATH에 dwookit 폴더를 넣고 뺌)
```

- `Dwo`는 dwookit 폴더의 `Dwo.cmd`입니다. 지금 폴더나 그 위 폴더에서 `.uproject`를 찾고(또는 `DWOOKIT_PROJECT`), 그 프로젝트의 `__dwookit.bat`을 부릅니다. PATH에 넣지 않았으면 전체 경로로 부릅니다(`C:\...\dwookit\dwo.cmd state`).
- 에디터 명령(`state`, `actors`, `get`, `set`, `spawn`, `delete`, `assets`, `asset`, `bpcompile`, `pie`, `undo`, `save`, `tail`, 그리고 MCP 도구 이름 그대로)은 PowerShell을 거치지 않고 `tools/bridge_cli.py`가 MCP 도구와 같은 경로로 부릅니다. 규칙도 같습니다: DwoBridge가 꺼져 있으면 답하지 않고, 편집은 편집 허용이 켜져 있을 때만, 변경마다 되돌릴 수 있고 `save` 말고는 저장하지 않습니다. 호출 기록에는 `"via": "command"`가 붙습니다. `--json`은 도구 응답을 그대로 찍습니다.
- 에디터 아래쪽 Cmd 칸에서는 `Dwo actors Light`처럼 씁니다(DwoBridge 플러그인). 같은 줄을 `__dwookit.bat`으로 숨겨 실행하고 출력을 출력 로그(`LogDwo`)에 냅니다. 기록에는 `"via": "editor-console"`. `&`, `|`, `<`, `>`, `^`, `%`가 든 줄과 `bridge serve`, `editor-task`, `gui`는 콘솔에서 받지 않습니다. DwoBridge가 꺼져 있어도 `Dwo bridge on`은 됩니다.

- 창 (도구 › DwoBridge): 왼쪽에 DwoBridge 켜기, 에디터 상태(실행 중·실행 안 됨·열지 않음과 이유), Claude Code 등록·해제, 다른 에이전트 설정 복사. 편집 허용 체크. 가운데는 MCP 도구별 상태(제공 중 · 에디터를 열면 · 편집 꺼짐 · DwoLens 필요 · 계획 중), 명령으로 쓰기(`Dwo` 사용법과 "어느 명령 창에서나 Dwo 쓰기" 체크)와 최근 호출(명령으로 부른 것은 명령 창·에디터 표시), 오른쪽은 고른 호출(바꾼·저장한 패키지)과 결과 파일입니다.
- 등록은 에이전트의 사용자 설정에 들어가고 프로젝트 파일(`.mcp.json`, `.vscode/mcp.json`)은 만들지 않습니다. 설치하면 스킬 `dwookit-bridge`가 켠 에이전트의 폴더에 들어갑니다.
- 업데이트·제거는 이 프로젝트를 연 에디터가 닫혀 있어야 합니다(플러그인 DLL을 에디터가 쥐고 있음). 1단계로 설치한 프로젝트는 `tool update bridge`가 플러그인을 더합니다.

## DwoBuilder (Jenkins, 폐쇄망 지원)

**로컬 빌드**: Jenkins 없이, DwoBuilder를 설치하지 않아도 씁니다. 창에서는 DwoBuilder > 로컬 빌드.

| 명령 | 단계 | 내용 |
|---|---|---|
| `compile` | B1 컴파일 | `Engine/Build/BatchFiles/Build.bat <프로젝트>Editor Win64 Development`. 오류·경고를 파일·줄 단위로 집계(`compile.json`의 `warningList`, 여러 파일이 포함한 헤더의 같은 경고는 한 번만, `results.sarif`에도 경고마다 하나, 보고서의 '컴파일러 경고' 표). Blueprint 전용 프로젝트는 건너뜀(통과). 메모리가 모자라 Unreal Build Accelerator가 `build.memoryStallSeconds`(기본 180초) 동안 컴파일을 하나도 시작하지 못하면 그 빌드를 멈추고 UBA 없이(`-NoUBA -MaxParallelActions=<남은 메모리 1.5GB당 1개, 1~4>`) 다시 빌드. 첫 로그는 `raw/compile-uba-stalled.log`로 남음(0이면 끔). fail: 종료 코드 ≠ 0 또는 오류 |
| `package` | P1 패키지 | `RunUAT BuildCookRun -cook -stage -pak -archive` (C++ 프로젝트는 `-build`). 결과물은 실행 폴더의 `build/`. fail: `BUILD SUCCESSFUL` 없음, warn: 쿡 오류가 있지만 결과물 생성 |

**자동 빌드**: 
내 PC에서만 쓰는 Jenkins를 설치해, git 이벤트나 외부 요청이 들어오면 **C++ 컴파일 → DwoLens 검사 → 패키지 빌드**를 자동으로 실행합니다. DwoStateMonitor처럼 설치·제거하지만, Jenkins는 프로젝트가 아니라 PC에 하나(`%LOCALAPPDATA%\dwookit\ci`)만 설치되고 프로젝트마다 작업(job)이 하나씩 생깁니다. 프로젝트 폴더에는 아무것도 추가되지 않습니다(git 훅은 `.git/hooks`에 들어갑니다). 빌드 기록이 커질 수 있으므로 다른 디스크에 두려면 사용자 환경 변수 `DWOOKIT_CI_HOME`(예: `setx DWOOKIT_CI_HOME D:\dwookit-ci`)을 설정한 뒤 설치합니다.

| 단계 | 하는 일 |
|---|---|
| 1. 번들 만들기 (인터넷 PC, 한 번) | `dwookit.bat ci-bundle` → `bundles/dwookit-ci-bundle-<버전>.zip` (인터넷 PC에서 설치하면 이 단계는 자동). Jenkins LTS(war, SHA-256 확인), Eclipse Temurin 21 JRE(체크섬 확인), 플러그인(`workflow-aggregator`, `junit`과 의존성)을 묶고 파일마다 SHA-256을 `manifest.json`에 기록 |
| 2. 설치 (폐쇄망 PC) | 번들을 `bundles/`에 두거나 `dwookit.bat ci-install --bundle <zip>`. 체크섬을 확인한 뒤 설치하고 시작합니다. 네트워크에 접속하지 않고 관리자 권한도 필요 없습니다. 창에서는 런처의 **PC 구성요소 > Jenkins (DwoBuilder)** `설치`. 프로젝트에 DwoBuilder 도구를 설치할 때(`tool install builder`, 창의 `설치`) Jenkins가 없으면 자동으로 함께 설치하고 127.0.0.1 전용으로 구성합니다(계정, 플러그인, 업데이트 확인 끔). `bundles/`에 번들이 없으면 이때 인터넷에서 번들을 먼저 만들고(약 150MB: get.jenkins.io, api.adoptium.net, updates.jenkins.io, 체크섬 확인) 설치합니다. 폐쇄망에서는 번들을 `bundles/`에 두고 `--offline`을 붙이면 내려받지 않습니다. 예전 이름의 번들(`dwo-forge-ci-bundle-*.zip`)도 찾습니다 |
| 3. 프로젝트에 설치 | 런처의 도구 목록에서 **DwoBuilder** `설치` (`__dwookit.bat tool install builder`, 예전 명령 `ci-job`). Jenkins 파이프라인 작업과 git 훅(`post-commit`, `post-merge`, `pre-push`, `reference-transaction`)을 설치합니다. 기존 훅(git-lfs 등)은 `<훅>.dwookit-orig`로 보존되어 먼저 실행됩니다. 프로젝트 이름이 한글이거나 같은 프로젝트를 두 곳에 받아 둔 경우 작업 이름 뒤에 경로 기반 8자리 식별자가 붙어 서로 겹치지 않습니다 |

**트리거** (기본값, `ci.triggers`에서 변경)

| 이벤트 | 기본 브랜치 | 단계 |
|---|---|---|
| 내가 원격으로 push | `develop` | 컴파일 + DwoLens + 패키지 |
| merge (현재 브랜치) | `develop` | 컴파일 + DwoLens |
| 브랜치 생성 | `feature/*` | 컴파일 + DwoLens |
| 커밋 | `develop`, `feature/*` | DwoLens |
| 외부 명령·HTTP | - | 컴파일 + DwoLens + 패키지 |

- push는 내 PC의 `pre-push` 기록과 원격 추적 브랜치 갱신이 일치할 때만 셉니다. 다른 사람의 push를 `fetch`로 받아 온 것은 빌드하지 않습니다.
- 원격 서버에서 PR을 merge한 것은 내 PC에서 감지할 수 없습니다. 이때는 `ci-trigger`나 HTTP로 빌드를 요청합니다.
- 외부 이벤트 주입: `__dwookit.bat ci-trigger --reason "QA 요청" --stages compile,lens`(단계는 쉼표·공백·`+`로 구분), 또는 HTTP `POST http://127.0.0.1:8098/job/<작업>/buildWithParameters?REASON=...&COMPILE=true&LENS=true&PACKAGE=false` (기본 인증: `secrets.json`의 사용자와 API 토큰).
- 같은 작업이 이미 대기열에 있으면 새 요청은 그 빌드에 합쳐집니다. 한 번에 한 빌드만 실행합니다.
- Jenkins가 꺼져 있으면 훅이나 `ci-trigger`가 자동으로 시작합니다. 훅이 무엇을 판단했는지는 `__dwookit/ci/hook.log`에 남습니다.

**보관 개수**: Jenkins는 최근 `ci.keepBuilds`(기본 30)개 빌드만 남기고, 넘으면 가장 오래된 빌드부터 하나씩 지웁니다(첨부 결과는 `ci.keepArtifacts`개). Jenkins 기본값과 달리 마지막 성공 빌드도 예외 없이 이 개수에 포함됩니다. 패키지 결과물은 DwoLens 실행 기록에 최근 `retention.packages`(기본 3)개만 남습니다.

**결과 보기**: 런처에서 DwoBuilder를 `열기`하면 나오는 화면에서 빌드 목록·결과·실시간 로그를 보고, `지금 빌드`로 단계를 골라 실행합니다. 같은 내용을 Jenkins 화면(`http://127.0.0.1:8098/`, 계정은 `계정 복사`)에서도 볼 수 있고, 각 빌드에는 JUnit 추세와 DwoLens 리포트가 첨부됩니다. DwoLens 검사가 fail이면 빌드는 UNSTABLE, 컴파일·패키지 실패는 FAILURE입니다.

**다른 PC에 설치할 때**: 따로 설치하거나 설정할 것은 Python 3.10 이상(dwookit 공통 요구 사항)뿐입니다. Java·Jenkins·플러그인은 번들에 들어 있고, 관리자 권한·서비스 등록·방화벽 허용·인터넷이 필요 없습니다. Python이 없거나 Microsoft Store 바로 가기만 있으면 설치 전에 그렇게 알려 줍니다. 8098 포트를 다른 프로그램이 쓰고 있으면 `ci-install --port 8099`처럼 다른 포트로 설치합니다. 한국어 Windows(코드 페이지 949)에서 사용자 이름·dwookit 폴더·프로젝트 경로에 한글이나 공백이 있어도 동작합니다(Jenkins 단계는 경로를 스크립트에 넣지 않고 환경 변수로 넘깁니다). 스토어 앱(MSIX)으로 설치된 다른 앱의 셸 안에서 설치하면 그 앱이 `%LOCALAPPDATA%`를 자기 폴더로 돌려 Jenkins가 시작되지 않습니다("Could not start Jenkins"). 명령 창에서 실행하거나 `DWOOKIT_CI_HOME`을 AppData 밖 폴더로 지정합니다.

**보안**: Jenkins는 `127.0.0.1`에서만 열리고(원격 에이전트 포트도 열지 않음), 설치할 때 만든 무작위 비밀번호의 계정으로만 접근합니다. 사용 통계 전송과 업데이트 사이트 접속은 꺼 둡니다(업데이트 사이트를 등록하지 않으므로 Jenkins가 외부로 연결하지 않습니다).

**제거**: `__dwookit.bat ci-job --remove`는 그 프로젝트의 작업과 훅만, `dwookit.bat ci-remove`는 Jenkins와 모든 작업·훅을 지웁니다(`--keep-data`면 빌드 기록을 `%LOCALAPPDATA%\dwookit\uninstalled`로 옮김). 프로젝트를 `uninstall`하면 그 프로젝트의 작업과 훅도 함께 지워집니다. 제거 후에는 Jenkins 프로세스·포트·서비스·예약 작업이나 프로젝트의 훅·CI 기록(`__dwookit/ci`)이 남지 않습니다.

## 설정

`config/default.json`이 DwoLens 기본값입니다. 프로젝트별로 바꾸려면 `__dwookit/config.json`에 같은 구조로 필요한 키만 적습니다.

```json
{
  "naming": { "forbidAssetsAtContentRoot": false },
  "verify": { "automationFilters": ["Project.", "MyGame."] },
  "perf": { "map": "/Game/Maps/L_Main", "budgetMs": 16.6 },
  "smoke": { "exclude": ["/Game/Developers/*", "/Game/Test/*"], "maxErrors": 3 },
  "retention": { "runsPerCheck": 20, "packages": 2 },
  "ci": { "keepBuilds": 50, "triggers": { "push": { "branches": ["develop", "release/*"] }, "commit": { "branches": [] } } }
}
```

## 구성

| 경로 | 역할 |
|---|---|
| `dwookit.bat` | 시작점: 폴더 등록(`DWOOKIT_HOME`), 창 열기, 끌어다 놓은 프로젝트 열기, 명령줄 실행 |
| `tools/project-launcher.bat` | 연결할 때 프로젝트에 `__dwookit.bat`으로 복사되는 원본. `home.txt`의 설치 폴더에서 `dwookit.ps1` 실행, 제거되면 스스로 삭제 |
| `tests/selftest.bat` | 개발용 전체 검증 |
| `tools/dwookit.ps1` | 명령 실행, 엔진 호출, 실행 기록 (`run.json`), dwo-Lens 1.x 이전 |
| `tools/forge.ps1`, `tools/lens.ps1`, `tools/legacy-project-launcher.bat` | dwo-Forge·dwo-Lens 1.x 실행 파일 호환 (dwookit.ps1로 넘김) |
| `tools/lens_analyze.py` | DwoLens: raw JSON → 통합 그래프, SQLite, 다이어그램, 게이트, HTML 리포트 |
| `tools/lens_quality.py` | DwoLens: 이름 규칙, 미사용 에셋, BP 복잡도, DwoStateMonitor 감지 |
| `tools/lens_logs.py` | DwoLens: UE 로그·크래시 파서 |
| `tools/lens_verify.py` | DwoLens: 검증·로그 결과 판정과 리포트 |
| `tools/lens_runtime.py` | DwoLens: 맵 부팅·성능 CSV·용량·트레이스 결과 판정과 리포트 |
| `tools/lens_build.py` | 빌드 검사: 컴파일·패키지 로그 → 오류 목록, 결과, 리포트 |
| `tools/lens_export.py` | 실행 결과 → JUnit, SARIF 2.1.0 (이전 실행 대비 new/unchanged) |
| `tools/ci.ps1`, `tools/dwookit_ci.py` | DwoBuilder: 오프라인 번들, Jenkins 설치·실행, 프로젝트 작업, git 훅과 트리거 판단, 보관 개수 |
| `tools/vendor/mermaid.min.js` | 리포트 다이어그램용 Mermaid 10.9.1 (MIT). 리포트가 인터넷 없이 그려지도록 실행 기록 폴더로 복사 |
| `tools/catalog.json` | 도구 레지스트리: 기능마다 소속 도구(lens, canvas, convert, assist, builder, forge), 단계, 명령, 결과 파일 |
| `gui/`, `tools/gui.ps1` | ImGui 제어판 (Dear ImGui 1.91.9b docking, nlohmann/json 3.11.3, MIT). DwoStateMonitor 뷰어, DwoCanvas 화면 포함 |
| `config/default.json` | DwoLens 규칙과 기준값 |
| `plugin/DwoLensInspector` | DwoLens 추출 Commandlet (읽기 전용, 패키지를 저장하지 않음) |
| `plugin/DwoConvert`, `tools/convert_native.py` | DwoConvert: 블루프린트 → C++ 변환기(Python), rebase·동작 비교·네트워크 검사(플러그인). rebase는 백업 뒤 에셋을 저장 |
| `plugin/DwoAssist`, `tools/dwookit_assist.ps1` | DwoAssist: 그래프 정리·검사(에디터 플러그인), 설치·제거 |
| `plugin/DwoBridge`, `tools/bridge_mcp.py`, `tools/bridge_cli.py`, `tools/dwookit_bridge.ps1` | DwoBridge: 에디터 플러그인(127.0.0.1 HTTP, 읽기·편집 도구, `Dwo` 콘솔 명령), MCP stdio 서버(표준 라이브러리만), 사람용 명령(`Dwo state` …), 설치·제거·에이전트 등록 |
| `Dwo.cmd` | 명령 창에서 지금 폴더의 프로젝트에 dwookit 명령 (`dwookit.bat path on`이면 어디서나) |
| `tests/qa-plugin/DwoQA`, `tests/qa-lab.ps1` | dwookit 자체 QA 전용: JSON 명세로 테스트 블루프린트를 만드는 플러그인(사용자 프로젝트에는 설치하지 않음) |
| `plugin/DwoStateMonitor` | DwoStateMonitor 런타임 플러그인 |
| `plugin/DwoCanvas`, `plugin/DwoCanvasRuntime`, `canvas/` | DwoCanvas 에디터·런타임 플러그인, 검사기(`canvas/python`), 어댑터, 설계 문서 |

플러그인은 엔진 버전과 소스 해시별로 `%LOCALAPPDATA%\dwookit\plugin-cache`에 한 번만 빌드되고 여러 프로젝트가 재사용합니다.

## 결과 파일 (`__dwookit/data/runs/<id>/`)

| 파일 | 내용 |
|---|---|
| `run.json` | 실행 ID, 검사, 단계별 결과·소요 시간, dwookit 버전 |
| `out/report.html` | 검사별 리포트 |
| `out/graph.json`, `out/index.db` | 심볼·관계 (status, evidence 포함) |
| `out/class_uml.puml` / `.mmd` | 클래스 다이어그램 |
| `out/features.json` | 클래스별 기능(진입점)과 각 기능의 단계 (`lens.features/1`, 아키텍처의 기능 보기와 리포트의 기능 섹션) |
| `out/class_uml.xmi` | UML 2 클래스 모델(XMI 2.1). Visual Paradigm의 `File > Import > XMI`(또는 `scripts\ImportXMI.bat -project <.vpp> -file <.xmi>`), Enterprise Architect, MagicDraw, Papyrus에서 가져옵니다. 클래스는 `/Game` 폴더, `C++/<모듈>`, `External/<모듈>` 패키지로 나뉘고 속성·함수·상속·참조가 모두 들어갑니다. 다이어그램은 가져온 뒤 패키지를 끌어다 놓아 만듭니다 |
| `out/findings.json`, `out/quality.json`, `out/statemonitor.json` | 분석 결과와 품질 점검 |
| `out/verify.json`, `out/logs.json` | 검증·로그 결과 |
| `out/smoke.json`, `out/perf.json` (+`perf.csv`), `out/sizes.json`, `out/trace.json` (+`trace.utrace`) | 맵 부팅·성능·용량·트레이스 결과 |
| `out/compile.json`, `out/package.json`, `raw/compile.log`, `raw/package.log`, `build/` | 컴파일·패키지 결과와 전체 로그, 패키지 결과물 |
| `out/junit.xml`, `out/results.sarif` | CI용 결과 (모든 검사) |
