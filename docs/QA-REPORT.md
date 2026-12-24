# dwookit QA 보고서

> dwookit 2.0은 dwo-Lens의 새 이름입니다. 1~7절은 dwo-Lens 1.x 시절의 기록이라 그때의 이름(`__dwo-lens`, `StateMonitor` 등)을 그대로 둡니다. 2.0 검증은 [8절](#8-v20-dwookit-검증-2026-11-11)에 있습니다.

- 일자: 2026-10-28
- 엔진: UE 5.7.4 (Launcher)
- 시스템 커밋: 829a161 이후
- 재현: `tests\selftest.bat "<UE 프로젝트 폴더>"`, `python tests\stress.py`, `powershell -File tests\package_check.ps1 -Source <폴더> -Name <이름> -Config Shipping`

## 요약

| 구분 | 결과 |
|---|---|
| 단위 테스트 | 28/28 통과 (Python 도구 4종, 실제 추출 데이터 픽스처 포함, 약 2초) |
| 자체 검증 (selftest) | 26/26 통과 (정적 검사, GUI 빌드, 격리 복사본에서 전체 명령 왕복, 안전장치) |
| 스트레스 | 3/3 통과 (대형 분석 14.8초, 로그 100만 줄 7.6초, 20만 노드 순환 1.5초) |
| Shipping 패키징 | BP 전용 + StateMonitor, C++ + 자체 StateMonitor 모두 통과. 패키지에 dwo-Lens 흔적 0 |
| 발견·수정한 결함 | 9건 (아래 표) |

## 1. 단위 테스트 (`tests/test_tools.py`)

| 대상 | 검증 내용 |
|---|---|
| 로그 파서 | 심각도·카테고리 판별, ensure·assert 인식, Fatal 콜스택, 지문 그룹, 이전 실행 대비 새 그룹, 판정, 크래시 XML |
| 분석기 | SKEL 클래스 정규화, 외부 액터 패키지 접기, 순환 탐지, 도달 수 계산, 1,000단계 이상 사슬, 실제 temp_proj 추출 데이터로 그래프·SQLite·산출물, **같은 입력 두 번 실행 시 결과 바이트 동일** |
| 모듈 스캔 | Build.cs 의존성, 주석 처리된 의존성 제외, 모듈 순환 → fail |
| 품질 점검 | 설정 병합, 이름 규칙 6종, 미사용 에셋(맵·ini 시작점)·리다이렉터, BP 복잡도(루프 포함), StateMonitor 감지·미감지 |
| 검증 라인 | 판정 우선순위, BOM 붙은 index.json, 테스트 실패, 일치 테스트 없음, 리포트 없는 비정상 종료 |
| 카탈로그·설정 | 도구 ID 중복, 값 범위, 설정 섹션 |

## 2. 자체 검증 (`tests/selftest.ps1`)

대상 프로젝트를 격리 폴더(`.qa/selftest`)에 복사해 실행하므로 원본은 수정되지 않습니다.

| 그룹 | 항목 |
|---|---|
| unit | Python 단위 테스트 28개 |
| static | PowerShell 4개 구문 검사, batch 4개 CRLF 검사, JSON 2개 |
| gui | GUI 빌드, `--export-report` 종합 리포트 생성 |
| cycle | attach → git에 안 보임 → analyze → verify → logs → sm-install → analyze가 StateMonitor 인식 → StateMonitor 테스트 6개 통과 → sm-remove → update 후 clone 깨끗 → detach 후 흔적 0, git 상태 동일 |
| safety | 프로젝트 코드가 StateMonitor를 참조하면 sm-remove와 detach가 거부 |

## 3. 스트레스 (`tests/stress.py`, scale 1.0)

| 시나리오 | 입력 | 시간 | 메모리(Python 추적 기준) |
|---|---|---|---|
| 분석기 | 네이티브 클래스 3,000, BP 1,500 (그래프 노드 240,000), 에셋 30,000 (긴 사슬, 순환 포함) → 심볼 34,506 · 관계 429,488 | **14.8초** (계측 없이) | 863MB |
| 로그 파서 | 100만 줄, 72MB | 7.6초 (초당 약 128,000줄) | 215MB |
| 깊은 그래프 | 200,001노드 단일 순환, 20,000노드 실행 체인 | 1.5초 | 71MB |

분석기 리포트는 Blueprint 실행 그래프 대신 클래스별 기능 섹션(접힘, 최대 400 클래스)을 넣습니다. 원본은 `features.json`입니다.

## 4. Shipping 패키징 (`tests/package_check.ps1`)

각 시나리오는 격리 복사본에 dwo-Lens를 부착한 상태에서 `BuildCookRun -clientconfig=Shipping`으로 패키징하고, 패키지를 검사한 뒤 20초 실행(`-nullrhi`)하고, 마지막에 제거합니다.

| 시나리오 | 패키징 | 패키지 안 dwo-Lens | StateMonitor | 실행 20초 | 제거 후 흔적 |
|---|---|---|---|---|---|
| A. BP 전용(temp_proj) + StateMonitor(기본: 에디터 전용) | 성공, 635MB | 파일 0 · 바이너리 문자열 0 · pak 항목 0 | 설명 파일만 포함, 모듈은 로드 안 됨 | 정상 | 0 |
| A0. BP 전용, StateMonitor 없음 (기준) | 성공, 635MB | 0 · 0 · 0 | - | 정상 | 0 |
| B. C++(SMHost) + 자체 StateMonitor | 성공 (95초), 551MB | 0 · 0 · 0 | 실행 파일에 포함 (프로젝트 소유이므로 정상) | 정상 | 0 |
| 음성 대조: BP 전용 + 런타임 StateMonitor를 .uproject 등록 없이 | 성공 | 0 · 0 · 0 | 실행 파일에 없음 | **종료 코드 1** | - |

음성 대조 결과가 StateMonitor 기본 설치를 에디터 전용으로 바꾼 근거입니다. 패키지 게임에서 쓰려면 `sm-install --runtime` 후 `.uproject`(BP 전용) 또는 `Build.cs`(C++)에 등록해야 합니다.

## 5. 발견·수정한 결함

| # | 결함 | 발견 경로 | 수정 커밋 |
|---|---|---|---|
| 1 | BuildPlugin이 clone 안에 `FilterPlugin.ini`를 만들어 `update`(git pull) 실패 | StateMonitor 설치 테스트 | 160548d |
| 2 | StateMonitor 소스가 `StrProperty.h`·`TextProperty.h`를 직접 include하지 않아 단독 빌드 실패 (SMHost에서는 PCH로 가려짐) | 단독 빌드 | c911feb |
| 3 | 저장소 루트를 경로 문자열로 비교해 리디렉션·정션 경로에서 부착 거부 | 패키징 QA | 6c73b1e |
| 4 | 순환 탐지·실행 체인 계산이 재귀라 1,000단계 이상에서 RecursionError | 단위 테스트 | 97678c7 |
| 5 | 하드 참조 로드 수 계산이 O(N²) → 대형 프로젝트에서 사실상 멈춤 | 스트레스 | 8d4208c |
| 6 | 리포트 생성이 BP마다 전체 관계를 훑어 대형 프로젝트 84초 → 4배 개선 | 스트레스 | 829a161 |
| 7 | 검사 플러그인 설명 파일이 패키지(pak)에 포함 (기본 활성 때문) → 기본 비활성 + `-EnablePlugins` | Shipping 패키징 | c2cf985 |
| 8 | 런타임 StateMonitor가 BP 전용 패키지 게임을 시작 시 종료시킴 → 기본 에디터 전용, `--runtime` 분리 | Shipping 패키징 | 8fa3565 |
| 9 | GUI 툴팁 문자열 리터럴 줄바꿈으로 빌드 실패 | GUI 빌드 | 3c8d85f |

QA 스크립트 자체의 오류(엔진 바이너리를 직접 실행, PowerShell 5.1 매개변수 기본값, stderr 처리)도 수정했습니다.

## 6. 검증하지 않은 것

- Development 구성 패키징 (Shipping만 수행)
- 패키지 실행은 `-nullrhi` 20초 생존 확인까지. 게임플레이·렌더링 검증은 하지 않음 (Shipping은 로그가 없음)
- `sm-install --runtime` 후 `.uproject`·`Build.cs`에 등록한 상태의 패키징
- C++ 프로젝트에 dwo-Lens가 StateMonitor를 설치했을 때의 에디터 C++ 빌드 (SMHost는 자체 StateMonitor가 있어 설치를 거부함)
- 메모리 수치는 Python 할당만 추적한 값 (프로세스 전체 아님)

## 7. v1.6 확장 검증 (2026-11-04)

이름을 dwo-Lens로 바꾸고, GUI를 작업 공간 형식으로 다시 만들고, StateMonitor 실시간 연결과 새 라인 5개를 넣은 뒤의 검증입니다.

| 구분 | 결과 |
|---|---|
| 이름 변경 | 파일·식별자·스키마·환경 변수(`DWO_LENS_HOME`)·플러그인(`DwoLensInspector`) 일괄 변경. temp_proj를 이전 이름으로 제거하고 새 이름으로 다시 부착, 실행 기록 16개 이전 |
| 단위 테스트 | 41/41 통과 (기존 28 + 새 라인 13) |
| 자체 검증 (selftest) | 26/26 통과 (verify 안에서 StateMonitor 테스트 12개 실행, 0 실패) |
| StateMonitor 자동화 테스트 | 12/12 통과 (기존 7 + `Model.ObjectCapture`, `Model.ObjectFilter`, `Live.HelloWorldRemoveLines`, `Live.SnapLine`, `Live.ParseCommands`, `Live.WatchedObjectsAndManualSources`) |
| StateMonitor 빌드 | BuildPlugin 경고 0, `-StrictIncludes`(PCH·unity 없음) 통과 |
| 실시간 프로토콜 | `tests/live_probe.py`: hello와 GameMode·GameState·PC0·PC0.PlayerState·PC0.Pawn 스냅샷 수신, 모든 줄이 유효한 JSON, pause·resync·알 수 없는 명령 처리 |
| 게임 → GUI 종단 | 헤드리스 게임(`-game -nullrhi`)이 GUI(127.0.0.1:47731)에 자동 연결, 객체 그래프에 5개 노드와 소유 관계 표시 |
| 뷰어 없을 때 | 게임 60fps 유지, 재시도 중 로그 없음, 20초 뒤 뷰어를 켜면 2초 안에 연결 |
| 새 라인 (temp_proj 복사본) | smoke 통과 (17초), perf 통과 (p95 7.6ms, 600프레임, 304초), sizes 통과 (31 MB, 2초), trace 통과 (154 MB, 24초), play 창 확인 |
| GUI | 경고 0 빌드, 9개 화면과 State Monitor 상태 전이·타임라인을 실제 데이터와 녹화로 화면 캡처 확인 |

### 검증하지 않은 것 (v1.6)

- 에디터 PIE(여러 클라이언트 포함)에서의 실시간 연결. 독립 실행 게임으로만 확인
- 레벨 이동 시 `world` 메시지, `watch` 클래스 관찰을 실제 맵에서
- 실패·크래시하는 맵의 스모크 실행 (단위 테스트로만), 여러 맵, 용량 기준 초과 프로젝트
- `perf`·`trace`의 `nullrhi` 경로
- Shipping·모놀리식 빌드에서 프로젝트 프로퍼티 판별


## 8. v1.7 설치·부착·제거 단순화 (2026-11-07)

GitHub zip으로 받은 폴더에서 부착이 실패한 문제(설치 폴더에 `.git`이 없음, 프로젝트가 홈 폴더의 빈 git 저장소 안에 있음)를 계기로 절차를 바꿨습니다.

| 변경 | 내용 |
|---|---|
| 설치 | `dwo-Lens.bat` 더블클릭 하나로 시작. 폴더 등록(`DWO_LENS_HOME`)과 창 빌드를 자동으로 처리. `setup.bat`은 선택 |
| 실행 방식 | 프로젝트에 시스템을 git clone하지 않고 설치 폴더에서 실행. zip으로 받아도 동작. 버전은 `VERSION` (+ git이면 커밋) |
| 부착 | 창의 부착 버튼, 프로젝트 끌어다 놓기, `dwo-Lens.bat attach <폴더>`. 프로젝트에 `__dwo-lens.bat` 실행 파일을 자동으로 넣음 |
| 형상관리 | 자기 저장소면 그 exclude, 상위 저장소 안이면 상위 exclude에 프로젝트 경로를 붙인 블록, git이 없으면 exclude 없음 |
| 제거 | `uninstall`: 플러그인·StateMonitor·실행 파일·`__dwo-lens`·exclude 블록 제거. 실행 기록과 dwo-Lens가 남긴 파일(성능 CSV)은 보존(프로젝트 밖으로 이동) 또는 삭제를 선택 |
| 로그 | 창에서 실행한 명령 출력을 `%LOCALAPPDATA%\dwo-Lens\logs`에 저장, 실패 알림에서 바로 열기 |

| 검증 | 결과 |
|---|---|
| 자체 검증 (selftest) | 33/33 통과 (기존 26 + git 없는 프로젝트 3, 상위 저장소 3, 실행 파일 갱신 1) |
| git 없는 프로젝트 + zip 설치 | 부착 → sizes → analyze → sm-install → uninstall --delete-data, 남은 파일 0 |
| 상위 저장소 안의 프로젝트 | 상위 exclude에 `/games/temp_proj/...` 블록, 상위 `git status` 변화 없음. uninstall --keep-data 후 exclude가 부착 전과 같고, 기록과 CSV가 `%LOCALAPPDATA%\dwo-Lens\uninstalled`로 이동 |
| 이전 버전으로 부착된 프로젝트 | update 시 `__dwo-lens\system` 복사본과 이름 없는 옛 exclude 블록을 새 방식으로 교체, 실행 기록 18개 유지, uninstall 후 남은 파일 0 |
| 제거 대화상자 | 지울 항목, 실행 기록 수·크기, 보존/삭제 선택을 화면 캡처로 확인 |

### 검증하지 않은 것 (v1.7)

- 명령줄 `uninstall`에서 선택을 묻는 대화형 입력 (자동 실행은 비대화형이라 `--keep-data`/`--delete-data`로만 확인)
- 실제 성능 캡처가 남긴 CSV의 제거 (기록 파일에 경로를 넣어 시뮬레이션)
- 창으로 끌어다 놓기와 실패 알림의 로그 파일 열기 (빌드와 코드 경로만 확인)

## 8. v2.0 dwookit 검증 (2026-11-11)

dwo-Lens를 dwookit로 바꾸고 세 도구(Lens · DwoStateMonitor · DwoCanvas)로 재구성한 뒤의 검증입니다. 엔진 실행은 모두 격리된 프로젝트 복사본과 별도 `LOCALAPPDATA`에서 했습니다.

| 구분 | 결과 |
|---|---|
| 단위 테스트 | 52/52 통과 (Python 도구 42 + `tests/test_dwookit_cli.py` 10: dwo-Lens 1.x 프로젝트 이전, 실행 중인 옛 실행 파일 넘겨주기, exclude 블록 교체, `%LOCALAPPDATA%` 이전, 새·옛 이름 모두 제거, DwoCanvas 제거 거부·강제, 프로젝트 소유 DwoCanvas 보호, uninstall이 DwoCanvas 유지, 검사기 실행) |
| CoreRedirects | 설치한 DwoStateMonitor에서 `unreal.load_class`로 `/Script/StateMonitor.StateMonitorLibrary`·`StateMonitorWidget`·`StateMonitorSubsystem`이 `/Script/DwoStateMonitor.*`로 연결됨 (플러그인 `Config/Engine.ini`가 Engine 설정에 합쳐져 UObject 초기화 전에 읽힘, 코드 등록 불필요) |
| 발견·수정 | BuildPlugin 패키지에 `Config/*.ini`(CoreRedirects)와 DwoCanvas `Schema/`가 빠짐 → 설치 때 소스에서 보충. 커맨드릿 리포트 경로가 엔진 폴더 기준 상대 경로 → 절대 경로로 변환. 엔진 자식 프로세스가 잡은 로그 → 공유 읽기 |
| DwoCanvas 종단 | 부착 → `canvas-install`(git에 보임) → `canvas-validate` → `canvas-import --doc Settings` (종료 코드 0, 위젯 162개, 리포트 경로 출력) → `canvas-remove` 거부(WBP_Settings가 DwoCanvasRuntime 사용) → `uninstall`이 DwoCanvas를 남김. 이때 플러그인 바이너리는 아래 빌드 문제로 에디터 대상만 빌드한 것을 캐시에 넣어 사용 |
| GUI | 빌드 경고 0, `--screenshot`으로 DwoCanvas·도구 화면 캡처(`.qa/forge/`) |

### 검증하지 않은 것 (v2.0)

- DwoCanvas의 `BuildPlugin`(게임 대상)은 `SDwoCanvasShape.h`의 `TStrongObjectPtr<UMaterialInstanceDynamic>`가 불완전 형식이라 실패합니다(DwoCanvas 소스 문제). 그래서 selftest의 `canvas-install` 단계는 실패합니다.
- OWTStateMonitor → DwoStateMonitor 클래스 리다이렉트는 `load_class`로 확인되지 않았습니다(패키지 리다이렉트만 확인). 1.x와 같은 항목입니다.
- 실제 Figma 내보내기 파일, 에디터 안에서의 가져오기·시각 비교, Shipping 패키징(`package_check.ps1`)은 이번에 다시 돌리지 않았습니다.


## 9. v2.0.1 한 번에 완전 제거 (2026-11-13)

문제: 언인스톨 전에 `sm-remove`·`canvas-remove`를 따로 해야 했고(플러그인을 쓰는 코드·위젯이 있으면 언인스톨이 거부), 언인스톨 뒤에도 `.uproject`·`Build.cs`에 등록한 항목, DwoCanvas가 만든 위젯·기록·리포트, 테스트 잔여물(`Content/DwoCanvasTests`, `Saved/DwoCanvasTests`), 에디터 개인 설정의 모듈 기록이 남았습니다.

| 변경 | 내용 |
|---|---|
| 한 번에 제거 | 언인스톨이 먼저 프로젝트 전체를 검사해 모든 흔적을 보여 주고, 사용자가 정할 것(실행 기록, 생성 위젯, 코드 사용 확인)만 물은 뒤 플러그인까지 한 번에 지움. 답을 받기 전에는 아무것도 바꾸지 않음 |
| 프로젝트 파일 정리 | `.uproject` Plugins 항목, `Build.cs` 의존성, `Config/DefaultDwoCanvas.ini`, 에디터 개인 설정의 모듈 기록 줄을 백업 후 해당 항목만 제거 (서식 유지) |
| 생성 위젯 | `DwoCanvasRuntime`을 쓰는 에셋, 가져오기 이미지(`T_DB_…`), 가져오기 기록에 적힌 위젯을 찾아 삭제/보존 선택 |
| 잔여물 | `Saved/DwoCanvas`, `Saved/DwoCanvasTests`, `Content/DwoCanvasTests` (옛 이름 DesignBridge 포함) |
| 코드 사용 | 자동 수정하지 않고 위치를 보여 준 뒤 확인(`--force`)을 받아 진행 |
| 검사 결과 | `uninstall --plan-json`. 창의 제거 대화상자가 이 결과로 항목과 선택지를 보여 줌 |

| 검증 | 결과 |
|---|---|
| 실사용 재현 (temp_proj 복사본) | 부착 → DwoStateMonitor 런타임 설치 → DwoCanvas 설치 → 위젯 가져오기 → DwoCanvas 자동화 테스트 → `.uproject`·`Build.cs`·코드·설정 파일 편집 → `uninstall --delete-data --delete-generated --force` 한 번. 부착 전 스냅숏과 비교해 남은 것은 사용자 코드(`Source/Probe`)와 에디터가 실행 때마다 만드는 빈 `Content/Collections`뿐. `.uproject`는 부착 전과 바이트 단위로 같음 |
| 보존 경로 | `--keep-data --keep-generated`: 위젯·기록은 프로젝트에 남고, 실행 기록·리포트는 `%LOCALAPPDATA%\dwookit\uninstalled\…`로 이동, 편집 원본은 `backup`에 저장 |
| 확인 없이 실행 | 코드 사용이 있거나 위젯 처리 방법이 없으면 아무것도 바꾸지 않고 멈춤 |
| 단위 테스트 | 60/60 (forge CLI 18개 중 새 테스트 7개) |
| 자체 검증 | 43/43 (한 번에 제거하는 순환, 위젯 처리 선택 없이 멈춤, 부모 저장소 보존 경로 포함) |
| 제거 대화상자 | 검사 중 표시 → 항목·선택지·코드 사용 목록, 스크롤, 확인 체크 전 제거 버튼 비활성을 화면 캡처로 확인 |

## 10. v3.0 전체 점검 (2026-11-21)

대상: 실제 C++ 프로젝트 DWO_Proj_01(UE 5.7.4, glTFRuntime 플러그인 두 개가 각자 git 저장소, 예전에 DwoCanvas로 만든 위젯이 남아 있음)의 격리 복사본.

| 구분 | 결과 |
|---|---|
| 단위 테스트 | 98/98 (1개 건너뜀) |
| 스트레스 | 3/3 (대형 분석, 로그 100만 줄, 20만 노드). 기능 분석은 대형 분석 시간 중 약 5초 |
| 자체 검증 | 44/44 (정적, GUI 빌드, 연결→분석→검증→로그, DwoStateMonitor 테스트 12개, DwoCanvas 설치·가져오기·제거, 업데이트, 한 번에 제거, git 없는 프로젝트, 부모 저장소) |
| GUI | 화면 14개(홈, PC 구성요소 2, 정보, 대시보드, 아키텍처·기능, 문제, 검증, 로그, 성능, 실행 기록, DwoStateMonitor, DwoCanvas, DwoBuilder) 캡처 확인 |
| CLI | 실제 프로젝트에서 `status`, `tools`, `tools --json`, `doctor` |

| 발견·수정한 결함 | 내용 |
|---|---|
| ensure 콜스택을 오류로 셈 | 언리얼은 ensure 하나를 콜스택 줄마다 Error로 남김. 이제 조건 줄 하나로 묶고 설명은 메시지, 콜스택은 세부 정보로. BP 전체 컴파일 오류 415 → 11 |
| 문제 목록 제목에 콜스택 | 크래시·로그 제목을 한 줄로(콜스택, `[File:]`/`[Line:]` 제외). 전체 내용은 속성 패널 |
| 오래된 프로젝트 실행 파일이 안 보임 | 2.0.1 때의 `__dwookit.bat`이 그대로인데 런처는 업데이트 0. 이제 `tools --json`의 `launcherOutdated`, 런처 배너(연결 새로 고침), `tools`·`status` 표시, `tool update --all`이 함께 새로 씀 |
| 제거가 `.uproject` BOM을 지움 | 엔진이 쓰는 BOM을 프로젝트 파일 정리 때 잃어 git에 변경으로 보였음. `.uproject`, `Build.cs`, 에디터 설정 모두 원래 인코딩 유지 |
| 자체 검증의 가정 | 기존 생성 위젯(새 이름·옛 이름 DesignBridgeRuntime)을 복사본에서 먼저 치우고, 파일의 줄바꿈을 따르고, 자체 git 저장소인 플러그인은 비교에서 빼고, 폴더 대신 가져오기가 만든 에셋으로 확인 |

## 11. LyraStarterGame 전체 회귀 (2026-12-23)

대상: Epic의 LyraStarterGame(UE 5.7.4, C++, 게임 기능 플러그인 다수, 콘텐츠 1.8 GB)의 격리 복사본. 원본에는 dwo-Forge 시절 연결(`__dwo-forge`, 지침 블록)이 남아 있어 복사본에서는 뺐습니다(그 연결을 옮기는 동작은 `tests/test_dwookit_cli.py`가 확인). 시스템 커밋 324ee34.

재현: `powershell -File tests\selftest.ps1 -Project <Lyra 폴더> -BlueprintAssist <BlueprintAssist.uplugin이 있는 폴더>`

| 구분 | 결과 |
|---|---|
| 자체 검증 | 59/60. 단위 289개(1개 건너뜀), 정적 19, GUI 빌드·합본 보고서, 플러그인 7개 소스 빌드, 연결→분석→검증→로그→라이브 상태→DwoCanvas→업데이트→한 번에 제거, git 없는 프로젝트, 부모 저장소 |
| 분석 | 심볼 5,222, 관계 20,338, 발견 56, 판정 경고 |
| 검증 | V1·V2 경고, V3 실패(아래) |

| 발견·수정한 결함 | 내용 |
|---|---|
| 자체 검증의 옛 2.0.0 표시 | 이름을 바꿀 때(b76ec59) 자체 검증이 만드는 2.0.0 설치 표시도 `.dwookit-installed`로 바뀜. 2.0.0이 실제로 쓴 것은 `.dwo-forge-installed`라 `status`가 옮기지 않고 프로젝트 자체 플러그인으로 봄. `status` 검사와 그 뒤 제거 검사 5개(한 번에 제거, git 없는 프로젝트, 부모 저장소 포함)가 연달아 실패. 자체 검증을 실제 표시로 되돌림(제품 코드는 맞음) |
| 의존 플러그인 빌드 | 엔진 BuildPlugin은 플러그인 하나만 빈 프로젝트에 넣어 DwoCanvas(DwoCanvasRuntime 필요)와 DwoAssist(Blueprint Assist 필요)가 컴파일 전에 실패. 이제 필요한 플러그인을 함께 넣은 빈 프로젝트에서 같은 대상으로 빌드. Blueprint Assist가 없으면 건너뜀으로 표시 |
| 옛 연결이 남은 원본 | 복사 때 `__dwo-forge`와 옛 이름의 지침 블록을 빼지 않아, 처음부터 연결된 적 없는 프로젝트라는 전제가 깨짐 |
| 검증 근거가 사라짐 | 마지막 제거가 실행 기록을 지워 V3 실패 내용을 볼 수 없었음. 이제 `.qa\selftest\verify.json`에 남기고 실패한 테스트를 검사 내용에 적음 |
| 작업 폴더의 `dwookit.bat` 줄바꿈 | 작업 복사본만 LF였음(저장소는 정상, 받으면 CRLF). 다시 받아 CRLF로 |

V3 실패(Lyra 쪽): Lyra 기능 테스트 17개(`Project.Functional Tests.ShooterTests.*`, `Project.Maps.PIE`)가 모두 같은 원인입니다. 검증은 자동화 테스트를 렌더링 없이(`-nullrhi`) 돌리고, Niagara는 렌더링할 수 있을 때만 이펙트를 만듭니다(`FApp::CanEverRender()`). 그래서 `SpawnSystemAttached`가 None을 돌려주고, Lyra 블루프린트(`SpawnEffectForEachMeshComponent`, `B_WeaponFire`의 `NS_ShellEject`)가 확인 없이 그 값을 써서 블루프린트 런타임 오류가 납니다. dwookit 플러그인이 낸 오류는 없고, DwoStateMonitor 테스트는 모두 통과했습니다.

### 검증하지 않은 것 (Lyra)

- 렌더링하는 환경에서 Lyra 기능 테스트를 돌렸을 때의 결과(검증에 그런 설정이 아직 없음). 12절에서 확인: 30/30 통과
- 원본 Lyra의 dwo-Forge 연결을 실제로 dwookit으로 옮기는 동작(복사본에서는 뺐고, 단위 테스트로만 확인). 12절에서 전체 복사본으로 확인

## 12. Lyra 후속: 렌더링 검증, 예전 연결 이전 (2026-12-23)

대상: LyraStarterGame 전체 복사본(10,391개 파일, 예전 dwo-Forge 3.0.0 연결까지 원본 그대로, `C:\dwookit-lyra`). 원본은 읽기만 했습니다.

### 예전 연결 이전 (실제 Lyra 상태)

- 현재 dwookit으로 `status`를 한 번 실행했습니다.
  - `__dwo-forge`는 `__dwookit`로 옮겨졌습니다. 기록 파일 79개 중 77개는 내용이 그대로이고, 새로 쓴 것은 `context/AGENT.md`와 `home.txt`뿐입니다.
  - `__dwo-forge.bat`는 `__dwookit.bat`가 됐습니다.
  - `CLAUDE.local.md`의 dwo-forge 블록은 dwookit 블록으로 바뀌었고, 사용자 지침 `project.instructions.md`를 계속 가리킵니다.
  - `.github/instructions/dwo-forge.instructions.md`는 지워지고 `dwookit.instructions.md`가 생겼습니다.
  - 개인 자리(`.claude`, `.codex`, `AGENTS.md`)에 기본 지침 팩이 들어갔습니다.
- 전후 파일 해시를 비교했습니다. 바뀐 기존 파일은 `CLAUDE.local.md` 하나이고, Content·Config·Source·다른 플러그인은 그대로입니다.
- `update`는 dwo-Forge가 설치한 DwoLensInspector를 현재 것으로 바꾸고 DwoStateMonitor를 새로 설치했으며, doctor 결과는 모두 정상입니다.
- 커밋이 없는 홈 폴더 저장소(`C:\Users\jkyii`) 안에 있어서 버전 관리 없음으로 다루고, exclude는 쓰지 않습니다.

### 렌더링 검증 (`verify.nullrhi`)

새 설정 `verify.nullrhi`의 기본값은 `true`입니다. `false`면 V3 자동화 테스트를 에디터 창에서 렌더링하며 실행합니다. 렌더링 방식을 찾는 과정은 이렇습니다.

| 실행 | 결과 |
|---|---|
| 렌더링 없음 (`-nullrhi`, 11절) | Lyra 테스트 18개 중 17개 실패: Niagara가 이펙트를 만들지 않아 블루프린트가 None을 읽음 |
| 창 없이 렌더링 (`-RenderOffscreen`) | 에디터 시작 중 충돌(`EXCEPTION_ACCESS_VIOLATION`). Lyra가 설정을 불러올 때 Reflex 지연 통계를 켜는데, Reflex가 빈 플랫폼 앱(`FNullApplication`)을 `FWindowsApplication`으로 바꿔 씀. 엔진의 RawInput도 같은 가정을 함 |
| 에디터 창 | `ShooterTests` 17개가 끝난 뒤 `Project.Maps.PIE`에서 충돌(`check(BUseSupportedRHIRenderer())`). 테스트 전에 가속 그리기로 만든 웹 브라우저가 테스트 중에 그려지는데, 이 확인은 자동화 중에 false임. `NetworkPlayers_Jump`도 한 번 실패(Lyra `GA_SpawnEffect`가 컨트롤러가 붙기 전 `CachedController`를 읽음) |
| 에디터 창 + `-nocefaccelpaint` | **30/30 통과**: Lyra 18개(`ShooterTests` 17개, `Project.Maps.PIE`)와 DwoStateMonitor 12개, 190초. `NetworkPlayers_Jump`도 통과 |

QA 프로젝트(DWO_Proj_01)에서도 확인했습니다.

- 기본(`-nullrhi`): V1·V2·V3 통과, 13개. 명령줄은 이전과 같습니다.
- 렌더링(창): V3 13/13 통과.
- QA 프로젝트의 git 상태는 바뀌지 않았습니다.

| 발견·수정한 결함 | 내용 |
|---|---|
| 렌더링이 필요한 테스트를 돌릴 방법 없음 | `verify.nullrhi` 설정을 추가했습니다. 결과(`verify.json`의 `render`), 리포트, 검증 화면 V3 카드("렌더링"과 툴팁)에 실행 방식이 나옵니다. 렌더링 없이 실패하면 리포트가 이 설정을 알려 줍니다 |
| 에디터가 도중에 멈추면 결과가 모두 사라짐 | 엔진이 `index.json`을 쓰지 못하면 "index.json 없음"만 남았습니다. 이제 `automation.log`에서 끝난 테스트, 멈춘 테스트, 충돌 줄(Assertion·Unhandled Exception)을 읽습니다. 위의 두 충돌 실행이 각각 "첫 테스트 전에 멈춤 · EXCEPTION_ACCESS_VIOLATION"과 "끝난 테스트 17개 · 멈춘 테스트 Project.Maps.PIE · Assertion failed: BUseSupportedRHIRenderer()"로 나옵니다 |
| 같은 숫자의 업데이트 표시 | `tools`와 런처가 "3.0.0 -> 3.0.0"으로 보여 업데이트 이유를 알 수 없었습니다. 버전 숫자는 같고 플러그인 파일이 바뀐 경우라는 것을 이제 명령줄은 "plugin files changed", 화면은 "바뀐 파일 → 업데이트"로 보여 줍니다 |
| 자체 검증 | `-VerifyRender`를 주면 통합 주기의 검증을 렌더링하며 실행하고, 검사 내용에 실행 방식(`nullrhi`·`window`)을 적습니다 |

단위 테스트 294개가 통과했습니다(1개 건너뜀). 검증 테스트 5개를 더했습니다: 실행 방식 기록, 렌더링 없이 실패했을 때의 안내, 이전 실행 호환, 도중 충돌, 시작 중 충돌.

### 검증하지 않은 것

- 자체 검증 전체를 `-VerifyRender`로 돌리지 않았습니다. 설정을 쓰는 부분만 따로 실행해 확인했습니다. 전체 실행은 `.qa\selftest`의 QA 프로젝트를 지웁니다.
- V3 카드의 툴팁은 빌드만 확인했습니다. 카드의 "렌더링" 표시는 GUI 자체 스크린숏으로 확인했습니다.
- `NetworkPlayers_Jump`의 간헐 실패는 Lyra 블루프린트 쪽 원인이라 고치지 않았습니다.
- 원본 Lyra 자체는 이전하지 않았습니다. 같은 상태의 전체 복사본으로 확인했습니다.

## 13. DwoConvert 이름·위치·한 번에 전환 (2026-12-24)

QA 프로젝트 DWO_Proj_01(UE 5.7.4, 모듈 하나)에서 확인했습니다.

### 원인: C++ 이름이 해시처럼 나오던 것

| 나오던 이름 | 원인 | 지금 |
|---|---|---|
| `Tmp_3F2A9C1B_Pin`, `bGateGo_3F2A9C1B` | 노드 출력값과 노드 상태(Gate, DoOnce, DoN, MultiGate, ForLoop의 break)의 이름을 노드 GUID 앞 8자리로 만들었음 | 노드가 하는 일과 핀 이름: `SetPercent_Target`, `DoNCounter`, `MultiGateData`, `bDoOnceDone`, `bLoopBreak2` |
| `V`, `V2` | 한글 변수·함수 이름에서 ASCII가 아닌 글자를 지워 빈 이름이 됨 | 로마자 표기(`체력` → `CheRyeok`, `모두 글자` → `ModeuGeulja`) + 원래 이름은 `DisplayName` 메타데이터로 남겨 에디터에서는 한글로 보임 |
| `NativeLiteral_0` | 에셋 리터럴에 번호만 붙임 | 에셋 이름(`UI_LifeBar`, `IA_Move`) |

UHT는 ASCII 식별자만 받으므로 한글 이름을 C++ 이름으로 그대로 쓸 수는 없습니다. 노드 이름이 블루프린트 이름과 겹치면 노드 쪽에 번호를 붙여 블루프린트 이름이 이깁니다. 바꾼 이름은 `<이름>.native.json`의 `names`와 `<이름>.native.md`의 표에 남습니다.

### 결과

| 확인 | 결과 |
|---|---|
| 단위 테스트 | 306개 통과(1개 건너뜀). DwoConvert 51개 중 새 테스트 13개(이름, 위치, 다시 시도, 원본 두 번 실행 비교) |
| BP_LabFlow `convert run` (기본 위치) | 1회, 노드 44/44 이동, 빌드 통과, 전환 값 차이 0, 동작 같음(값 1100개). 생성 코드에 노드 GUID 이름 0개 |
| BP_LabFlow `--dir Lab --split --class-name LabFlowNative` | `Public/Lab/LabFlowNative.h`, `Private/Lab/LabFlowNative.cpp`(`#include "Lab/LabFlowNative.h"`), 동작 같음 |
| 위치를 되돌려 다시 전환 | 예전 위치의 생성 파일을 지우고 빈 폴더 정리, 동작 같음 |
| BP_LabNet `convert run` (RPC, 리슨 서버 + 클라이언트) | 고치기 전: 4회 모두 다름(12·12·9개), "옮길 부분 없음"으로 끝나 전환 안 됨. 고친 뒤: 1회, 노드 18/18 이동, 동작 같음(값 1690개, 실행 시점에 따른 차이 13개는 원본 두 실행 사이의 차이 안) |
| `convert options` 잘못된 입력 | `Bad Name`, `C:\Windows` 모두 이유를 알리고 거부(exit 1) |
| dwookit 창 | C++로 전환 설정(클래스·파일 이름·모듈·폴더·Public/Private·만들 파일) 스크린숏 확인 |
| 에디터 메뉴 | 전환한 블루프린트에서 "C++로 다시 전환..."이 켜져 있음. 설정 창에서 클래스 이름을 바꾸면 파일 이름이 따라가고, Public/Private를 켜면 만들 파일 경로가 바뀌고, 공백이 든 이름은 거부. 전환을 누르면 에디터가 닫히고 `convert run`(94초) 뒤 다시 열림. 결과: `Public/Lab/LabFlowActor.h` + `Private/Lab/LabFlowActor.cpp`, 예전 `DwoNative/BP_LabFlow` 정리, 동작 같음 |
| 결과 알림 | 다시 열린 에디터의 창이 뜬 뒤 "dwookit: C++로 전환 완료"와 한 줄 요약, 보고서 열기·닫기. 90초 뒤에도 남아 있음 |

### 찾아 고친 결함

| # | 결함 | 수정 |
|---|---|---|
| 1 | 예전 생성 폴더가 쓰이는 중이면 `convert run`이 실패 | 생성이 성공한 뒤에만 예전 파일을 지우고, 지울 수 없는 폴더는 남김 |
| 2 | 전에 전환했던 블루프린트를 다시 전환하지 못했을 때 요약이 "블루프린트는 그대로"라고 함 | "전환하기 전의 백업으로 돌아갔습니다"로 구분 |
| 3 | Public/Private 폴더가 생기면 다른 블루프린트의 기본값도 나눔으로 바뀜 | 모듈 루트에 .h/.cpp가 없을 때만 나누는 모듈로 봄(PowerShell, 에디터 둘 다) |
| 4 | `verify --last`가 네트워크 검사(`--net`)를 잃음 | scenario.json에 `net` 저장 |
| 5 | 에디터 설정 창의 콤보 상자로 플러그인 링크 오류 | `InputCore` 모듈 추가 |
| 6 | 다시 시도에서 RPC를 블루프린트에 남기면 rebase가 "At에 리터럴 전달 불가"로 실패 | C++ 함수의 const 참조 구조체 매개변수에 블루프린트가 값을 직접 넣은 핀을 멤버로 나눠 값을 옮김 |
| 7 | 네트워크 비교는 실행할 때마다 조금씩 달라(같은 코드로 8개, 12개) 다시 시도가 엉뚱한 부분을 남기고 "옮길 부분 없음"으로 끝남 | 원본을 두 번 실행해 그 사이 차이의 두 배까지 허용, 남겨도 차이가 줄지 않으면 멈춤, 끝나면 가장 나은 회차를 다시 만들고 다시 비교 |
| 8 | 회차의 비교가 실패하면 이전 회차의 behaviour.json을 읽을 수 있음. rebase 실패 이유가 요약에 없음 | 회차마다 지우고 비교. rebase.json의 첫 문제를 요약에 적음 |
| 9 | 결과 알림이 에디터가 아직 로드 중일 때 떠서 20초 뒤 사라짐(QA에서 놓침) | 에디터 창이 뜬 뒤 띄우고 닫기를 누를 때까지 남김 |

### 확인하지 못한 것
- 알림의 닫기 버튼을 실제로 누르지는 않았습니다(에디터는 백그라운드 클릭을 받지 않음).
- 설정 창의 찾아보기(폴더 선택 대화 상자)와 모듈 콤보는 열어 보지 않았습니다. QA 프로젝트는 런타임 모듈이 하나입니다.
- 실행 시점 허용폭(원본 두 실행 차이의 두 배)은 BP_LabNet 하나로만 확인했습니다. 차이가 실제 코드 문제인데 그 폭 안에 들면 놓칠 수 있습니다(보고서에 허용한 값과 폭을 적음).
- 에디터의 콘텐츠 브라우저 여러 개 선택 전환과 Lyra 같은 큰 프로젝트에서는 이번에 돌리지 않았습니다.

## 14. DwoConvert 남은 확인과 보완 (2026-12-24)

13절에서 확인하지 못한 것을 모두 돌렸습니다. QA 프로젝트에 두 번째 런타임 모듈 `DwoQaGameplay`(Public/Private로 나눔)를 더해 모듈 선택을 확인했고, Lyra 복사본(`C:\dwookit-lyra\LyraStarterGame`)에서 실제로 전환했습니다.

### 결과

| 확인 | 결과 |
|---|---|
| 단위 테스트 | 312개 통과(1개 건너뜀). 새 테스트 7개(부모 모듈 내보내기, 에디터·창·전환 점검, Expose on Spawn double, Switch Has Authority와 부모 호출, FObjectInitializer 생성자) |
| 실행 시점 허용폭 (BP_LabNet 변형 실험) | 고치지 않은 원본 두 번: 같음(값 1690개, 허용한 차이 0개). `Total + 1`로 바꾼 것: 차이 10개로 잡음. 핑을 한 번 더 보내게 바꾼 것: 차이 20개로 잡음. 아래 결정성 보완 뒤에는 원본 두 실행의 차이가 0이 되어 허용폭이 실제 차이를 가리지 않음 |
| 다른 모듈로 전환 (명령줄) | BP_LabData → `DwoQaGameplay/Public/Lab/LabDataBase.h`: 같음(51/51). BP_SideScrollingPickup → DwoQaGameplay: 부모 `ASideScrollingPickup`에 `DWO_PROJ_01_API`가 없어 아무것도 바꾸기 전에 이유와 함께 멈춤. → DWO_Proj_01: 같음(7/7) |
| 에디터 설정 창 | 모듈 콤보가 Public/Private와 만들 파일 경로를 바꿈. 찾아보기가 모듈 폴더에서 열리고, 바탕 화면을 고르면 "프로젝트 Source 폴더 안…"으로 거부, 모듈 폴더 자체를 고르면 폴더 `.`와 모듈의 방식(Public/Private)으로 바뀜(고친 빌드로 다시 확인, 에디터 정상). 전환 → 에디터가 닫히고 실행 뒤 다시 열림, BP_LabData 같음(51/51) |
| 결과 알림 | "dwookit: C++로 전환 완료"와 요약, **닫기**를 누르면 닫힘. 여러 개일 때 "C++로 전환 (여러 블루프린트) 실패 (…)"와 "블루프린트 3개 중 2개를 C++로 전환했습니다. 전환하지 못함: …", 보고서 열기·닫기 |
| 콘텐츠 브라우저 여러 개 선택 (3개) | 메뉴 "C++로 전환 (DwoConvert, 3개)...". 일부러 실패하게 한 BP_CombatCheckpointVolume은 부모 내보내기 이유로 멈추고, BP_CombatDummy 같음(4/4), BP_CombatActivationVolume 같음(1/1). `__dwookit/native/editor-task.runs.md`에 블루프린트마다 결과. 없는 에셋 2개로 만든 작업도 둘 다 실행하고 단계별 오류를 남김 |
| dwookit 창의 C++로 전환 | 모듈 콤보 → Public/Private 자동 체크, 폴더 선택 창이 `Source/DwoQaGameplay`에서 열림, 모듈 폴더 자체 → 폴더 `.`. **C++로 전환**: 첫 실행은 UHT 오류(아래 #8)로 실패하고 블루프린트·Build.cs는 그대로, 고친 뒤 BP_LabSpawnee 같음(5/5), `Source/DwoQaGameplay/Public/LabSpawneeBase.h`. 두 번 모두 에디터가 닫혔다가 다시 열림. 끝나면 버튼이 "C++로 다시 전환"이 되고 결과 한 줄이 보임 |
| Lyra B_ShootingTarget (`ALyraCharacterWithAbilities` 자식) | 1차: 옮길 것 없음(아래 #13). 2차: C2512(아래 #16), 생성 코드를 지우고 다시 빌드해 Lyra는 전처럼 빌드됨. 3차: 1회, 노드 3/6 이동, 빌드 통과, 클래스 기본값 135개·컴포넌트 템플릿 2개 차이 0, 동작 같음(값 9790개). 남은 것은 빈 Construction Script의 부모 호출과 연결되지 않은 이벤트 둘 |

### 네트워크 비교 결정성 보완
- 프레임을 실제 시간으로 dt마다 진행해, 서버·클라이언트가 같은 간격으로 메시지를 주고받게 함.
- 월드 틱 시작마다 3ms 기다려 그 프레임에 도착할 패킷이 처리되게 함.
- `net.DisableRandomNetUpdateDelay` 1(끝나면 원래 값), `FMath::RandInit`·`SRandInit`을 고정 시드로(스폰 전).

### 찾아 고친 결함

| # | 결함 | 수정 |
|---|---|---|
| 1 | 다른 모듈로 전환하면 부모 클래스가 그 모듈 밖으로 내보내져 있지 않아(`_API` 없음) 링크 오류 LNK2019 4개 | `convert run`·`generate`가 바꾸기 전에 멈추고 이유와 해결 방법을 알림. 창과 에디터는 전환 버튼을 끄고 이유를 보여 줌(`convert options --json`의 `parent`). 부모의 모듈은 Build.cs 의존성에 추가 |
| 2 | 빌드 실패로 생성 코드를 지워도 Build.cs에 더한 모듈이 남음 | 실행 전 Build.cs를 그대로 되돌림 |
| 3 | 모듈을 바꿔도 예전 모듈의 Public/Private 설정이 따라감 | 다른 모듈을 고르면 그 모듈의 방식을 따름 |
| 4 | 모듈 폴더 자체를 고르면 나누기가 꺼지고 폴더가 비어 있음 | 폴더 `.`와 모듈의 방식(창, 에디터, 명령줄) |
| 5 | 창의 폴더 선택이 문서 폴더에서 열림 | 지금 모듈(과 폴더)에서 열림 |
| 6 | #4를 고친 중간 빌드에서, 나누는 모듈의 폴더 자체를 고르면 창이 비정상 종료(빈 목록에서 지움, c0000005). 에디터 코드도 같은 형태 | Public/Private 아래일 때만 지움(둘 다). 창과 에디터에서 다시 확인 |
| 7 | 창이 전환을 누르는 순간 설정을 다시 읽어, 실행 중에는 기본값이 보임 | 실행이 끝난 뒤 다시 읽음 |
| 8 | Expose on Spawn인 float(double) 변수에 UHT 오류 "ExposeOnSpawn - Property cannot be exposed" | 그 변수는 C++에서 `float`, 보고서 Notes에 적음 |
| 9 | UHT 오류가 요약에 없고 "the difference does not name…"만 나옴 | 컴파일러·링커·UHT의 첫 오류 줄을 요약에 적음 |
| 10 | 여러 개 선택 전환이 첫 실패에서 멈춤 | 나머지를 계속하고 알림과 `editor-task.runs.md`에 블루프린트마다 결과 |
| 11 | 여러 개 요약의 개수가 비어 있음(`$done개`를 PowerShell이 한 변수로 읽음) | `$($done)개` |
| 12 | run.json을 쓰기 전에 실패한 단계의 요약이 비어 있음 | 그 단계의 마지막 오류 줄로 "전환하지 못했습니다: …" |
| 13 | 엔진의 Switch Has Authority(ActorMacros, StandardMacros 아님)를 옮기지 못해 Lyra 블루프린트가 "옮길 것 없음" | `if (HasAuthority()) … else …`(액터만) |
| 14 | 블루프린트의 Parent: BeginPlay를 `Super::ReceiveBeginPlay()`로 옮김. VM에서는 아무것도 하지 않지만 C++ 호출은 ProcessEvent로 가장 아래 오버라이드를 불러 자식 블루프린트의 BeginPlay가 두 번 실행될 수 있음 | 네이티브 본문이 없는 BlueprintImplementableEvent의 부모 호출은 주석만 남김(BlueprintNativeEvent는 `_Implementation`) |
| 15 | 옮길 것이 없어 끝나도 생성한 클래스가 소스에 남아 다음 빌드에 들어감 | 지우고 Build.cs를 되돌림 |
| 16 | 부모에 기본 생성자가 없으면(Lyra `ALyraCharacterWithAbilities(const FObjectInitializer&)`) C2512 | 부모 헤더(프로젝트 Source와 Plugins)를 읽어 FObjectInitializer 생성자가 있으면 넘겨 받음 |

### 확인하지 못한 것
- 화면 자동 조작에서는 창이 바뀐 뒤 첫 클릭이나 툴팁이 떠 있을 때의 클릭이 자주 무시되었습니다(같은 자리를 다시 누르면 동작). 직접 써서 같은 증상이 나는지는 확인하지 않았습니다.
- 허용폭 실험은 BP_LabNet과 그 변형만으로 했습니다.
- Lyra 5.7처럼 클래스가 아니라 멤버마다 `UE_API`를 붙인 부모는 "내보내지 않음"으로 봅니다(같은 모듈이면 문제없음). 다른 모듈로 옮겨도 링크되는지는 확인하지 않았고, 그 경우 같은 모듈을 고르라고 안내합니다.
- 엔진·엔진 플러그인 부모의 생성자는 헤더를 찾지 않고 기본 생성자를 씁니다(엔진 클래스는 거의 모두 기본 인자가 있음). 없는 경우 빌드가 실패하고 생성 코드를 지운 뒤 이유를 알립니다.
- Lyra에서는 블루프린트 하나만 전환했고, 창과 에디터 메뉴는 쓰지 않았습니다. Lyra 복사본에는 전환이 남아 있습니다(`convert restore`로 되돌릴 수 있음).
