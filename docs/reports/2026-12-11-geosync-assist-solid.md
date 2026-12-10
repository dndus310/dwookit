# 작업 보고서: Geosync 실전 검증, DwoConvert 보완, DwoAssist 신규 도구, SOLID 리팩토링

- 일자: 2026-12-11
- 브랜치: `feature/bp-native-migration`
- 엔진: UE 5.7.4 (Launcher)
- 검증 프로젝트: Geosync(실제 사용자 프로젝트, C++·CesiumForUnreal), QA 프로젝트 `.qa/selftest/project`(DWO_Proj_01, C++)

## 요약

| 구분 | 결과 |
|---|---|
| 실행 중 관찰 화면 | LIVE 표시를 세션 이름 옆으로 옮김. 열린 프로젝트가 바뀌면 그 프로젝트의 세션을 따라감 (01524e5) |
| Geosync 기능 테스트 | DwoLens·DwoCanvas·DwoConvert 명령 전부 실행. 문제 6건을 찾아 모두 고침 (아래 표) |
| Geosync 스트레스 | ctx ×50, canvas-validate ×20, status 동시 ×8, analyze ×3, play ×5, 녹화 + 실행: 실패 0 |
| DwoConvert 보완 | BlueprintExporter 분석에서 가져온 아이디어(콘텐츠 브라우저 여러 개 선택) + 분석 중 찾은 변환 결함 4건 수정 |
| 신규 도구 DwoAssist | Blueprint Assist(사용자 사본)로 그래프 정리·검사. QA 프로젝트에서 설치·검사·정리·재검사·복구까지 확인 |
| SOLID 리팩토링 | 도구 레지스트리(개방-폐쇄), 플러그인 빌드·도구 레지스트리·DwoAssist를 파일별로 분리(단일 책임) |
| 단위 테스트 | 217개 통과, 1개 건너뜀 (새 테스트: 실행 경로 합류 3, 동작 비교 1, Switch·Select 1, smoke 시작 오류 1, 폴더 이름 변경 1, DwoAssist 2) |

## 1. 실행 중 관찰 화면 (스크린샷으로 받은 버그)

| 증상 | 원인 | 수정 |
|---|---|---|
| LIVE 표시가 툴바 가운데에 떠 있음 | 툴바 줄 배치에 LIVE를 넣음 | LIVE·끊김·녹화를 세션 이름 옆에 둠. "실시간으로" 버튼은 재생 위치가 과거일 때만 |
| 프로젝트를 바꿔도 세션(프로젝트명)이 안 바뀜 | 처음 고른 세션을 계속 붙잡음 | 프로젝트가 바뀌면 자동 선택을 풀고, 같은 프로젝트·연결된 세션 순으로 고름. 다른 프로젝트 세션은 흐리게 + 경고 |

검증: Geosync를 연 창에서 QA 게임(포트 47741)이 연결된 상태를 스크린샷으로 확인.

## 2. Geosync에서 찾고 고친 문제

| # | 도구 | 문제 | 원인 | 수정 | 검증 |
|---|---|---|---|---|---|
| 1 | dwookit | 실행 기록에 프로젝트 이름이 `GeoSync50`으로 남고, git 숨김 목록이 없는 파일에 쓰임 | 프로젝트 폴더 이름을 바꾼 뒤에도 `state.json`이 옛 경로를 가짐 | `Repair-MovedState`: 명령을 처음 실행할 때 .uproject 이름·저장소 위치를 비교해 연결 정보를 고치고 알림 | 단위 테스트 + Geosync에서 실제로 고쳐짐, git 상태 변화 없음 |
| 2 | DwoLens | `smoke`가 4개 맵 모두 fail | CesiumForUnreal이 엔진 시작 때 내는 Error(enum 초기화) 1건을 맵마다 셈 | 첫 맵을 불러오기 전 Error를 `startupErrors`로 따로 세어 warn. `smoke.failOnStartupErrors: true`면 fail | 단위 테스트, Geosync 결과 재판정: 4개 맵 warn |
| 3 | DwoCanvas | 같은 디자인을 다시 가져올 때마다 WBP 크기가 두 값 사이를 오감(212 KB ↔ 122 KB), git에 매번 변경 | 이미 있는 에셋을 파일에 붙은 채 컴파일하면 엔진이 생성 클래스의 위젯 트리를 파일에서 되살려 일시 객체로 만들고, 저장이 그것을 빠뜨림 | 불러온 뒤 `FullyLoad` + `ResetLoaders`로 파일에서 떼고 다시 만듦 | QA: 두 시작 상태에서 각각 3~4회 가져오기, 모든 파일 MD5 동일. Geosync: 고친 플러그인으로 3회 연속 가져오기, 세 WBP 모두 크기·MD5 동일(212,454 / 38,412 / 38,983 바이트). 끝난 뒤 `git checkout -- Content/UI` |
| 4 | DwoConvert | 생성한 C++가 컴파일되지 않음 (`GeoAreaItemWidgets.h`를 찾을 수 없음) | 첫 번째 런타임 모듈(`GeoMgrs`, 좌표 계산 라이브러리)에 넣음. 부모 클래스는 `Geosync` 모듈에 있음 | 블루프린트의 C++ 부모를 선언한 프로젝트 모듈에 생성(없으면 프로젝트 이름과 같은 모듈) | Geosync: `WBP_AreaListItem`을 generate → compile 통과 → rebase(값 차이 0) → verify "same"(값 2,480개 비교, 차이 0) → restore. 생성한 `Source/Geosync/DwoNative`는 지우고 다시 빌드, git 상태 원래대로 |
| 5 | DwoConvert | 플러그인 빌드가 바로 실패 | 다른 빌드가 UnrealBuildTool의 PC 전체 잠금을 쥐고 있었음(`ConflictingInstance`) | 잠금이 풀릴 때까지 30초마다 다시 시도(최대 약 20분) | Geosync: 대기 후 빌드 성공 |
| 6 | (테스트 도구) | 스트레스 스크립트가 따옴표 때문에 깨짐 | dwookit 문제가 아님 | 스크립트 파일로 실행 | — |

### Geosync 스트레스 결과

| 시험 | 결과 |
|---|---|
| `ctx bp WBP_AreaEditor` ×50 | 실패 0, 평균 1.4초 |
| `canvas-validate` ×20 | 실패 0, 평균 1.7초 |
| `status` 동시 8개 | 모두 exit 0 |
| `analyze` ×3 | 모두 통과, 19~23초 |
| `play` ×5 (포트 47743) | 5회 모두 25초 뒤에도 게임 실행 중 (명령이 끝나도 게임이 꺼지지 않음, 7dfc772 확인) |
| `sm-record` + `play` (포트 47744) | 게임 Geosync, 월드 L_Lobby 녹화 저장 |

기능 테스트(plan A): status, doctor, tools --json, sizes, logs, analyze(16초), bp list/add/export, ctx stats/bp/find/stale, verify(113초), play 모드 목록, canvas-validate, canvas-import 모두 exit 0. `smoke`만 2번 문제로 fail이었음.

## 3. DwoConvert 보완 (BlueprintExporter 분석)

BlueprintExporter(Infinito Studio의 상점 플러그인)는 이벤트 그래프의 실행 흐름을 텍스트·JSON으로 내보냅니다. DwoLens의 블루프린트 export가 이미 더 많은 것(함수·매크로·변수·위젯·핀 값)을 담으므로 코드는 가져오지 않고, 쓸 만한 아이디어만 가져왔습니다.

- **콘텐츠 브라우저에서 여러 개 선택**: 블루프린트 여러 개를 우클릭 › "C++로 전환 (DwoConvert, N개)". 전환할 수 있는 것마다 generate, 한 번의 compile, 각각 rebase·verify를 `editor-task`로 실행하고, 전환할 수 없는 것은 이유와 함께 알림.

분석 중 찾은 변환 결함:

| 결함 | 수정 |
|---|---|
| 여러 실행 경로가 합류하는 꼬리(Sequence 단계, 루프 본문과 Completed)가 `goto`로 루프·Sequence 안으로 뛰어듦 | 프레임을 추적해 같은 if 안에서만 `goto`, 아니면 꼬리를 경로마다 다시 씀(400줄 한도, 넘으면 전환하지 않음) |
| Switch on String이 대소문자 구분 설정을 무시 | 노드의 `bIsCaseSensitive`를 따름 (DwoLens export에 Switch·Select 속성 추가) |
| enum으로 고르는 Select가 숫자로 비교 | enum 값으로 비교 |
| 동작 비교가 전환 뒤 사라진 값을 차이로 보지 않음 | 전에만 있던 값(임시 값 제외)을 차이로 셈 → "different" |
| rebase의 노드 제거가 O(n²) 재시작 | 집합 + 고정점 반복 |

## 4. 신규 도구 DwoAssist (Blueprint Assist)

사용자가 가진 Blueprint Assist 4.7.4(UE 5.7용)는 fpwong의 **Fab 유료 플러그인**입니다. dwookit 저장소는 공개 저장소이므로 그 소스·바이너리를 넣지 않았습니다. DwoAssist는 dwookit가 새로 쓴 에디터 플러그인이며 Blueprint Assist의 공개 API(`FBATabHandler::ProcessTab`, `FBAGraphHandler::FormatAllEvents`, `OnPostFormatting`)만 부릅니다.

분석 결과 Blueprint Assist에는 명령줄·커맨드렛·콘솔 명령이 없고(모듈이 커맨드렛에서 로드되지 않음), 일괄 정리는 그래프를 하나씩 열어야만 됩니다. DwoAssist가 이 빈 곳을 채웁니다.

| 기능 | 내용 |
|---|---|
| 설치 | `tool install assist --from <폴더>`. 프로젝트·엔진에 있으면 그것을 쓰고, 없으면 `Plugins/__BlueprintAssist`로 복사(git 숨김, 폴더는 PC에 기억). 다른 엔진용 사본은 설치 전에 거부 |
| 모든 그래프 정리 | 이벤트 그래프·함수·매크로를 하나씩 열어 정리하고 저장. 열려 있지 않던 블루프린트는 닫음 |
| 정리 검사 | 정리해 보고 노드 이동을 잰 뒤 되돌림. 아무것도 저장하지 않음 |
| 실행하는 곳 | 블루프린트 편집기 dwookit 메뉴, 콘텐츠 브라우저 우클릭(여러 개), 콘솔 `DwoAssist.Format`·`DwoAssist.Check`, 무인 실행 `-DwoAssistQuit` |
| 결과 파일 | `__dwookit/data/assist/check-<시각>.md`·`.json`(`dwookit.assist/1`), `latest-*.json` |
| 화면 | 런처 도구 목록(상태, Blueprint Assist 버전·위치, 설치 때 폴더 선택), 세부 기능, 카탈로그 필터 |

QA 프로젝트 검증(무인 실행):

| 단계 | 결과 |
|---|---|
| 설치 | 사용자 사본에서 빌드·설치, 다음 업데이트는 `--from` 없이 됨 |
| 검사 (`/Game/DwoQA` 13개) | 그래프 4개 검사, 정리 안 된 그래프 4개, 정리할 그래프가 없는 블루프린트 8개 건너뜀(데이터 전용·인터페이스). **에셋 해시 변화 없음** |
| 정리 (3개) | 노드 12개 이동, 고른 3개 파일만 바뀜 |
| 재검사 (3개) | 정리 안 된 그래프 0개 |
| 복구 | QA 콘텐츠를 원래대로 되돌림(해시 동일) |
| C++ 프로젝트 빌드 | QA 프로젝트(C++) `compile` 통과: DwoAssist와 Blueprint Assist 소스가 프로젝트 빌드에 함께 들어가도 됨 |

처음 실행에서 찾고 고친 것: 편집기 창에 포커스가 없으면 Blueprint Assist가 그래프 탭에 붙지 않음 → DwoAssist가 탭을 열어 직접 넘김. 데이터 전용 블루프린트와 인터페이스는 실패가 아니라 "건너뜀".

## 5. SOLID 리팩토링

`tools/dwookit.ps1`(약 3,900줄)에서 도구 하나를 더하려면 8곳의 `switch`를 고쳐야 했습니다(개방-폐쇄 원칙 위반). 이번에 바꾼 것:

| 원칙 | 변경 |
|---|---|
| 개방-폐쇄 (OCP) | `tools/dwookit_tools.ps1`: 도구 레지스트리. 도구마다 `Register-Tool`로 해시·소스 확인·상태 감지·업데이트 이유·실행을 등록하고, 상태·설치·별칭·사용법은 레지스트리만 봄. 새 도구는 `Register-Tool` 하나로 추가(DwoAssist가 첫 사례) |
| 단일 책임 (SRP) | 플러그인 빌드·캐시 → `tools/dwookit_plugins.ps1`, DwoAssist 설치·제거 → `tools/dwookit_assist.ps1`, DwoLens 설치·제거 → `Invoke-LensAction` |
| 단일 책임 (C++) | DwoAssist 플러그인: 실행(`DwoAssistJob`), 결과 파일(`DwoAssistReport`), 메뉴·콘솔(`DwoAssistMenu`)을 나눔 |
| 리스코프·인터페이스 분리 | 모든 도구 정의가 같은 계약(필수 5개, 선택 `UpdateReason`·`Aliases`·`Hidden`)을 따르고, 등록 때 빠진 항목을 검사 |
| 의존 역전 | 공용 코드(상태·업데이트 판단)는 구체 도구가 아니라 등록된 정의에만 의존 |

외부 동작은 그대로입니다(`tools --json` 순서·필드, 별칭 `ci`·`DwoLens`·`statemonitor`, 업데이트 이유). 단위 테스트로 확인했습니다.

## 6. 확인하지 못한 것

- **편집기 메뉴와 콘텐츠 브라우저 메뉴를 사람이 눌러 보지는 않았습니다.** DwoAssist는 같은 실행 코드를 콘솔 명령으로 무인 실행해 확인했고, DwoConvert의 콘텐츠 브라우저 여러 개 선택은 플러그인 빌드(Geosync)까지만 확인했습니다. 메뉴 항목이 보이는지, 눌렀을 때 editor-task가 도는지는 직접 확인이 필요합니다.
- **DwoAssist 정리를 실제 Geosync 블루프린트에는 실행하지 않았습니다.** 정리는 에셋을 저장하므로 사용자 프로젝트 대신 QA 프로젝트에서만 했습니다. Geosync에는 DwoAssist를 설치하지 않았습니다.
- **Blueprint Assist 설정 프리셋(크래시 리포트 끄기 등)은 만들지 않았습니다.** 분석에서 제안했지만 사용자 설정을 바꾸는 일이라 이번 범위에서 뺐습니다.
- **DwoCanvas: 바뀌지 않은 위젯 건너뛰기는 하지 않았습니다.** 이제 결과는 바이트까지 같아 git에는 변화가 없지만, 가져오기마다 다시 컴파일·저장하므로 파일 시각은 바뀌고 Perforce라면 체크아웃이 필요합니다. 디자인 해시를 가져오기 기록에 넣는 별도 작업이 필요합니다.
- **DwoCanvas 수정의 자동화 테스트는 없습니다.** 새 프로세스에서 디스크의 패키지를 불러올 때만 생기는 문제라 단위 테스트로 재현할 수 없고, QA·Geosync 실행으로만 확인했습니다.
- **모듈 선택 수정(Get-GameModule)의 단위 테스트는 없습니다.** Geosync 실행으로 확인했습니다.
- **GUI**: 도구 목록의 DwoAssist 행은 스크린샷으로 확인했습니다. "열기"가 세부 정보 창을 여는 동작과 설치 때 폴더 선택 창은 빌드만 확인했습니다.
- 사용자 창(dwookit GUI, 포트 47731)과 Geosync 영역 서버(포트 8090)는 건드리지 않았습니다. 실행 중인 창은 예전 빌드이므로, 새 화면을 보려면 창을 다시 열어야 합니다.

## 7. 바뀐 파일

- 신규: `plugin/DwoAssist/`, `tools/dwookit_tools.ps1`, `tools/dwookit_plugins.ps1`, `tools/dwookit_assist.ps1`, 이 보고서
- DwoConvert: `tools/convert_native.py`, `plugin/DwoConvert/…/DwoConvertEditorMenu.cpp`·`DwoConvertRebase.cpp`·`DwoConvert.Build.cs`
- DwoLens: `plugin/DwoLensInspector/…/DwoLensBlueprintExport.cpp`, `tools/lens_runtime.py`, `tools/lens_analyze.py`, `tools/lens_targets.py`, `config/default.json`
- DwoCanvas: `plugin/DwoCanvas/…/DwoCanvasWidgetWriter.cpp`
- 공용: `tools/dwookit.ps1`, `tools/catalog.json`, `gui/src/*`, `README.md`, `docs/TOOL-BOUNDARIES.md`
- 테스트: `tests/test_tools.py`, `tests/test_dwookit_cli.py`
