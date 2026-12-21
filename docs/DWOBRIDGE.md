# DwoBridge (제안)

상태: 제안 (2026-12-21). 아래 "정할 것"이 결정되면 카탈로그 등록(CLAUDE.md 4-2)부터 진행합니다. 아직 코드·카탈로그·화면에는 아무것도 없습니다.

AI 에이전트(Claude Code, VS Code Copilot, Cursor, Codex 등)가 **MCP로 열린 언리얼 에디터를 읽고 다루게 하는 도구**입니다. 언리얼 5.8의 공식 Unreal MCP를 기다리지 않고 5.7 프로젝트에서 같은 일을 하되, dwookit의 결과 파일을 먼저 쓰게 해서 비용을 줄입니다.

## 1. 왜 필요하고, 왜 새 도구인가

- 지금 에이전트는 dwookit 결과 파일(`__dwookit/blueprints`, `context/AGENT.md`, `ctx`)로 프로젝트를 **읽을 수는** 있지만, 열린 에디터의 지금 상태(열린 맵, 선택한 액터, 저장 안 한 변경, 출력 로그)는 모르고 에디터에서 아무것도 할 수 없습니다. `AGENT.md`도 "`.uasset` 직접 편집 불가, 사람이 에디터에서 하도록 안내"라고 적고 있습니다([AGENT-CONTEXT.md](AGENT-CONTEXT.md) 3.1).
- 언리얼 5.8부터는 공식 Unreal MCP(플러그인 `ModelContextProtocol` + `ToolsetRegistry`, 실험 기능)가 이 일을 합니다. **5.7.4 엔진에는 두 플러그인이 없습니다**(설치된 `UE_5.7` 확인). 5.7.2 프로젝트에서는 직접 만들거나 커뮤니티 플러그인을 써야 합니다.
- 도구 경계(CLAUDE.md 2):
  - 에디터 조작은 액터·에셋을 바꾸므로 **읽기만 하는 DwoLens에 넣을 수 없습니다**(2-3).
  - DwoConvert(C++ 전환), DwoAssist(그래프 정리)와도 하는 일이 다릅니다.
  - 그래서 새 도구로 둡니다. 다른 도구와는 결과 파일로만 연결합니다(2-4).

## 2. 5.7에서 쓸 수 있는 엔진 기능 (확인함)

| 기능 | 위치 (UE 5.7.4) | 쓰는 곳 |
|---|---|---|
| HTTP 서버 모듈 `HTTPServer` | `Engine/Source/Runtime/Online/HTTPServer`. `FHttpServerModule::GetHttpRouter(Port)`, 기본 바인드 주소 `localhost`(`HttpServerConfig.h`). 프로젝트 ini의 `[HTTPServer.Listeners]`로 바꿀 수 있음 | 플러그인이 로컬 요청을 받음 |
| Python 스크립트 플러그인 | `Engine/Plugins/Experimental/PythonScriptPlugin`. `IPythonScriptPlugin::ExecPythonCommandEx` | (선택) Python 실행 수준 |
| Remote Control API | `Engine/Plugins/VirtualProduction/RemoteControl` | **쓰지 않음** (3.2) |
| Asset Registry, 에디터 트랜잭션(`FScopedTransaction`), `GEditor` | 엔진 기본 | 읽기·편집 도구, 되돌리기 |

## 3. 구조

```
AI 에이전트 ──stdio(MCP)── __dwookit.bat bridge serve ──HTTP 127.0.0.1:<포트> + 토큰── Plugins/__DwoBridge (에디터 안)
 (Claude Code 등)            tools/bridge_mcp.py                                          에디터 스레드에서 실행
                             (Python 표준 라이브러리만)                                     FScopedTransaction, 호출 기록
                                 │
                                 └─ 에디터가 없어도 되는 도구: dwookit 상태, DwoLens 결과 파일 조회
```

### 3.1 MCP 서버를 에디터 밖(stdio)에 두는 이유

5.8 공식 플러그인은 에디터 안에서 HTTP MCP를 직접 엽니다. DwoBridge는 MCP 프로토콜을 dwookit 쪽 Python 프로세스가 맡고, 에디터 플러그인은 작은 JSON 요청만 받습니다.

- **에디터가 꺼져 있어도 붙습니다.** 에이전트 등록은 한 번이면 되고, 에디터가 없으면 결과 파일 도구만 보이며 "에디터를 여세요"라고 답합니다. 에디터를 켜고 끌 때마다 등록이 끊기지 않습니다.
- **MCP 규격이 바뀌어도 플러그인을 다시 빌드하지 않습니다.** 플러그인은 미리 빌드한 바이너리로 설치하므로(에디터 메뉴 규칙) 프로토콜 변경을 Python 쪽에서 흡수하는 편이 싸게 먹힙니다.
- **결정적인 조회는 에디터 없이 처리합니다**(CLAUDE.md 5). DwoLens 결과 파일로 답할 수 있는 질문은 에디터를 깨우지 않습니다.

### 3.2 Remote Control API를 쓰지 않는 이유

Remote Control은 켜면 웹 서버(기본 30010)가 열리고 **아무 객체의 아무 함수나** 부를 수 있습니다. 허용 범위를 dwookit 도구 목록으로 좁힐 수 없습니다. 또 Virtual Production 플러그인이라 그것을 켜는 것 자체가 프로젝트 설정 변경입니다. DwoBridge는 자기 플러그인 안의 정해진 도구만 엽니다.

### 3.3 에디터와 연결

- 플러그인은 에디터가 시작되면 빈 포트(47780~47799, dwookit의 다른 포트 47740 근처, 흔한 8765 등과 겹치지 않게)에서 듣고, `__dwookit/data/bridge/endpoint.json`에 `{port, token, path, tools, pid, project, engine, startedAt}`을 씁니다. 토큰은 에디터 세션마다 새로 만들고, 에디터가 닫히면 파일을 지웁니다.
- `bridge serve`는 이 파일로 에디터를 찾습니다. pid가 살아 있지 않으면 에디터가 없는 것으로 봅니다.
- 시작할 때 실제 바인드 주소가 loopback이 아니면(프로젝트 ini가 `any` 등으로 바꾼 경우) **서버를 열지 않고** 이유를 로그와 상태에 남깁니다.

## 4. MCP 도구 목록 (첫 버전)

수준은 세 가지입니다. **읽기**(기본으로 켜짐), **편집**(사용자가 켜야 함), **Python**(편집과 별도로 켜야 함). `bridge serve`는 허용된 수준의 도구만 목록에 올립니다. 꺼진 도구는 에이전트가 보지 못하므로, 도구 설명이 매 턴 차지하는 비용도 줄어듭니다.

| MCP 도구 | 수준 | 에디터 | 하는 일 · 돌려주는 것 |
|---|---|---|---|
| `dwookit_status` | 읽기 | 불필요 | 연결, 설치된 도구, 에디터 실행 여부, 허용 수준, DwoLens 결과의 신선도(`ctx stale` 요약) |
| `bp_context`, `bp_refs`, `bp_find` | 읽기 | 불필요 | DwoLens `ctx bp`·`refs`·`find` 결과 (DwoLens가 설치되어 있을 때만 목록에 나옴) |
| `editor_state` | 읽기 | 필요 | 프로젝트, 엔진, 열린 맵, PIE 여부, 저장 안 한 패키지, 열린 에셋 편집기, 선택한 액터·에셋 |
| `asset_find` | 읽기 | 필요 | Asset Registry 검색(경로, 클래스, 이름). 페이지 단위 |
| `asset_info` | 읽기 | 필요 | 클래스, 태그, 참조·참조됨 수, 디스크 크기. DwoLens export가 있으면 그 경로도 |
| `level_actors` | 읽기 | 필요 | 현재 레벨의 액터(클래스·이름·폴더 필터). 페이지 단위 |
| `object_get` | 읽기 | 필요 | 액터·컴포넌트·에셋 기본값의 지정한 속성 값 |
| `log_tail` | 읽기 | 필요 | 출력 로그. 지난 호출 이후 줄만, 경고·오류 필터 |
| `object_set` | 편집 | 필요 | 속성 값, 트랜스폼 바꾸기 |
| `actor_spawn`, `actor_delete` | 편집 | 필요 | 액터 배치·삭제 |
| `bp_compile` | 편집 | 필요 | 블루프린트 컴파일, 오류·경고 요약 |
| `pie_start`, `pie_stop` | 편집 | 필요 | PIE 시작·중지 |
| `undo` | 편집 | 필요 | DwoBridge가 만든 마지막 트랜잭션 되돌리기 |
| `save` | 편집 | 필요 | 지정한 패키지만 저장. **다른 편집 도구는 저장하지 않습니다** |
| `python_exec` | Python | 필요 | 에디터 Python 실행, 출력 캡처. Python 플러그인이 켜진 프로젝트에서만 |

첫 버전에 넣지 않는 것: 블루프린트 그래프 노드 편집(읽기는 DwoLens 의사코드로 충분하고, 쓰기는 범위가 큼), 머티리얼 그래프, 새 에셋 만들기, 콘솔 명령 실행. 쓸모가 확인되면 카탈로그에 "계획 중"으로 올립니다.

## 5. 안전

- **로컬만 받습니다.** 127.0.0.1 바인드를 확인하고(3.3), 모든 요청에 세션 토큰을 요구합니다. `Origin` 헤더가 있는 요청(브라우저)은 거부해 웹 페이지가 로컬 포트를 부르는 경우를 막습니다. 5.8 공식 서버는 인증이 없는데, 이 점이 다릅니다.
- **허용 수준은 사용자만 바꿉니다.** 설정 `__dwookit/bridge.json`(git 제외)은 창과 에디터 메뉴에서만 바꾸고, MCP 도구로는 바꿀 수 없습니다.
- **모든 편집은 되돌릴 수 있습니다.** 편집 도구 하나가 트랜잭션 하나입니다(`DwoBridge: <도구>`). 에디터의 Ctrl+Z와 `undo`로 되돌리고, 에디터 오른쪽 아래 알림에 "AI가 바꿈: …"을 띄웁니다.
- **저장은 따로 합니다.** 에셋은 `save`를 부를 때만 저장하므로, 사용자가 저장 안 한 변경을 보고 버릴 수 있습니다.
- **호출 기록:** `__dwookit/data/bridge/calls.jsonl`에 시각, 도구, 인자 요약, 결과, 바꾼 패키지를 남깁니다. 창에서 최근 호출을 봅니다.
- **다른 작업과 겹치지 않게:** `editor-task.json`이 있어 에디터가 닫히기를 기다리는 중이거나 DwoAssist 정리가 돌고 있으면 편집 도구를 거부합니다.

## 6. 비용 (CLAUDE.md 5)

- 도구 수는 15개 안팎이고, 설명은 짧게 씁니다. 꺼진 수준의 도구는 목록에서 뺍니다(4). 도구 정의가 차지하는 토큰은 구현할 때 측정해서 README에 적습니다.
- 응답 상한은 기본 50개 항목이나 8KB이고, `cursor`로 다음 페이지를 받습니다. 큰 데이터는 내용 대신 결과 파일 경로를 돌려줍니다.
- 싼 순서를 지킵니다. 블루프린트 질문은 DwoLens 결과(`bp_context`)로 먼저 답하고, 에디터 조회는 "지금 상태"가 필요할 때만 씁니다. 이 순서는 DwoBridge의 스킬 `dwookit-bridge`에 적습니다(12의 결정 4).

## 7. 설치 단위와 바꾸는 범위

| 항목 | 내용 |
|---|---|
| 도구 ID · 이름 | `bridge` · **DwoBridge** (가칭) |
| 플러그인 | `Plugins/__DwoBridge` (숨김, git 제외). 모듈 `DwoBridge`, 타입 `EditorNoCommandlet`. 미리 빌드한 바이너리와 소스를 함께 설치(에디터 메뉴 규칙). 엔진 모듈 `HTTPServer`, `Json`, `UnrealEd`, `AssetRegistry`, `LevelEditor`만 씀. Python 플러그인은 켜져 있을 때만 쓰고, 강제로 켜지 않음 |
| dwookit 코드 | `tools/bridge_mcp.py` (MCP stdio 서버, 표준 라이브러리만), `tools/dwookit_bridge.ps1` (`Register-Tool`, `bridge` 명령) |
| 명령 | `bridge serve` (에이전트가 실행), `bridge status`, `bridge register <claude\|show>`, `bridge unregister`, `bridge allow <read\|edit\|python> on\|off`. 설치되지 않았으면 설치 방법만 안내 |
| 에이전트 등록 | Claude Code: `claude mcp add --scope local dwookit -- <프로젝트>\__dwookit.bat bridge serve` (사용자 설정에 저장, 프로젝트 파일은 그대로). 그 밖의 클라이언트: 붙여 넣을 설정을 보여 주고 복사. `.mcp.json`·`.vscode/mcp.json`은 만들지 않음 |
| 설치가 바꾸는 것 | 없음. `.uproject`·`Build.cs`·`Config`는 그대로 둠(플러그인 폴더와 `__dwookit/`만) |
| **사용 중 바꾸는 것** | 사용자가 **편집** 수준을 켜고 에이전트가 편집 도구를 부를 때만, 열린 레벨과 에셋을 바꿈. 저장은 `save` 때만. **Python** 수준은 제한 없이 무엇이든 바꿀 수 있음. 이 내용을 README, 도구 화면, uplugin 설명에 적음 |
| 제거 | 등록 해제 → 플러그인 삭제 → `__dwookit/data/bridge`, `bridge.json` 삭제 |
| 필요한 도구 | 없음. DwoLens가 있으면 `bp_*` 도구가 추가됨(결과 파일만 읽음) |
| 엔진 | 5.7 (QA 프로젝트 5.7.4에서 검증, 사용자 프로젝트 5.7.2). 5.8 이상은 7의 결정 5 |

## 8. 화면

- **런처의 도구 항목:** 상태, 설치·업데이트·제거, 세부 기능 목록(카탈로그), 바꾸는 것("편집을 켜면 AI가 레벨·에셋을 바꿈, 저장은 따로"), 필요한 도구(없음, DwoLens가 있으면 블루프린트 조회 추가).
- **도구 화면(도구 › DwoBridge):**
  - 에디터 연결 상태(실행 중, 포트, 마지막 호출)
  - 허용 수준 체크(읽기·편집·Python, Python에는 경고문)
  - 에이전트 등록(Claude Code 등록·해제, 다른 클라이언트 설정 복사)
  - 최근 호출 목록(`calls.jsonl`)
- **에디터 메뉴:** 공용 dwookit 메뉴에 DwoBridge 섹션. 상태 한 줄, 허용 수준 바꾸기, 최근 호출 열기, 서버 다시 시작. 블루프린트 편집기 툴바 메뉴만으로는 레벨 작업 중에 찾기 어려우므로, 레벨 편집기 툴바에도 같은 dwookit 메뉴를 둘지 정합니다(결정 6).
- 문구는 UX-WRITING을 따릅니다. "연결"은 프로젝트 연결에 쓰는 말이므로, 여기서는 "에이전트 등록", "에디터 실행 중"처럼 씁니다.

## 9. 카탈로그 등록안 (모두 `tool: bridge`. 지금 상태는 [tools/catalog.json](../tools/catalog.json))

| id | station | kind | command | output |
|---|---|---|---|---|
| `bridge-server` | OPS | build | `bridge serve` | MCP stdio 서버, `__dwookit/data/bridge/calls.jsonl` |
| `bridge-register` | OPS | build | `bridge register` | 에이전트 사용자 설정의 등록 항목 |
| `bridge-offline-read` | ST-1 | build | (MCP) `dwookit_status`, `bp_*` | 응답만 |
| `bridge-editor-read` | ST-1 | build | (MCP) `editor_state`, `asset_*`, `level_actors`, `object_get`, `log_tail` | 응답만 |
| `bridge-editor-edit` | ST-5 | build | (MCP) `object_set`, `actor_*`, `bp_compile`, `pie_*`, `undo`, `save` | 바뀐 레벨·에셋, 호출 기록 |
| `bridge-python` | ST-5 | wrap | (MCP) `python_exec` | 출력, 호출 기록 |
| `bridge-editor-menu` | OPS | build | (editor) dwookit > DwoBridge | `bridge.json` |

## 10. 구현 순서

1단계 완료 (2026-12-21): 12의 결정 1~3은 추천안대로 두고 만들었습니다(이름 DwoBridge, MCP 서버는 DwoBridge 하나로 하고 DwoLens 조회는 `ctx` 명령 출력을 읽음, 지금은 읽기 도구만). 에이전트는 `__dwookit.bat bridge serve`로 시작하고, 실행 파일이 이 명령만 Python으로 바로 넘깁니다. 화면(도구 › DwoBridge)과 README 절도 1단계에 넣었습니다(4의 일부). QA 프로젝트에서 Claude Code 등록 → `claude mcp list` 연결됨 → 실제 호출 → 제거·연결 해제 때 등록이 빠지는 것까지 확인했습니다.

2단계 완료 (2026-12-22): `plugin/DwoBridge`(HTTPServer, 127.0.0.1, 토큰, `Origin` 거부, 바인드 주소 확인)와 읽기 도구 6개. 에디터 도구는 플러그인이 설치되어 있으면 항상 목록에 두고, 에디터가 꺼져 있으면 그렇다고 답합니다(에디터를 켜고 끌 때마다 도구 목록이 바뀌면 에이전트가 새 세션을 열어야 하므로). 응답은 플러그인이 JSON으로 주고 MCP 서버가 그대로 넘깁니다(`log_tail`만 줄 글). QA 프로젝트에서 Claude Code가 "레벨의 라이트와 세기"를 `editor_state` → `level_actors` → `object_get`(컴포넌트)로 답했습니다.

3단계 완료 (2026-12-22): 편집 도구 8개. 허용은 `__dwookit/bridge.json`의 `"allow": {"edit": true}`이고, 사용자만 바꿉니다(창의 "편집 허용" 체크, `bridge allow edit on|off`). MCP 도구로는 바꿀 수 없습니다. 꺼져 있으면 MCP 서버가 편집 도구를 목록에 올리지 않고, 이름으로 불러도 "편집이 꺼져 있음"으로 답합니다. 플러그인도 호출마다 다시 확인합니다(`endpoint.json`의 토큰은 같은 PC의 다른 프로그램도 읽을 수 있으므로). 허용이 바뀌면 MCP 서버가 다음 응답 앞에 `notifications/tools/list_changed`를 보내 에이전트가 목록을 다시 받습니다. 편집은 호출마다 트랜잭션 하나(`DwoBridge: <도구> <대상>`)이고, 에디터에 알림을 띄웁니다. `undo`는 마지막 트랜잭션이 DwoBridge의 것일 때만 되돌립니다(사용자가 한 변경은 거부). `save`만 저장하며, 한 번도 저장하지 않은 패키지(새 맵 등)는 저장하지 않습니다. PIE 중에는 편집 도구를 거부하고(`pie_*` 제외), 에디터 메뉴 작업(`editor-task.json`)이 이 에디터를 닫으려는 중이면 거부합니다. 호출 기록에 바뀐 패키지(`changed`)를 남기고 창에서 보여 줍니다. QA 프로젝트(World Partition 레벨)에서 Claude Code(Haiku)가 "PlayerStart 300 위에 포인트 라이트를 놓고 세기 8000, 저장하지 말 것"과 "DirectionalLight 세기를 5로 바꿨다가 되돌리고 확인"을 해냈습니다. 검증 중 고친 것: 숫자 속성에 `"abc"`가 0으로 들어가던 것(이제 값을 따로 읽어 보고 맞을 때만 넣음), 짧은 클래스 이름 조회가 엔진 경고와 콜스택을 로그에 남기던 것, 액터 편집의 `changed`가 맵 패키지로 나오던 것(액터의 외부 패키지로), 컴포넌트를 클래스나 속성 이름으로 찾지 못하던 것. 에디터 메뉴의 DwoBridge 섹션(8), Python 수준은 아직입니다.

3단계 보완 (2026-12-22): 켜고 끄기(`bridge on|off`, 창의 "켜기", `bridge.json` `enabled`). 끄면 MCP 서버는 도구를 0개 주고, 플러그인은 1초마다 설정을 읽어 라우트를 풀고 `endpoint.json`을 지웁니다(엔진 HTTP 리스너는 다른 플러그인과 함께 쓰므로 포트는 남고 404). 켜면 새 토큰으로 다시 엽니다. DwoAssist가 실행 중에 `data/assist/running.json`을 쓰고(도구끼리는 결과 파일로만 연결), DwoBridge가 그동안 편집을 거부합니다. QA 에디터에서 확인: 끄기·켜기(에디터 재시작 없이), `editor-task.json` 거부, 실제 `DwoAssist.Check` 동안 거부(5초가량)와 끝난 뒤 정상, 한 번도 저장하지 않은 새 맵(`/Temp/Untitled_1`)은 `save`가 건너뜀, 에디터 오른쪽 아래 알림과 창 화면.

명령 (2026-12-22): 사람과 스크립트가 같은 도구를 명령으로 씁니다. 명령 창은 dwookit 폴더의 `Dwo.cmd`(지금 폴더 위의 프로젝트를 찾아 `__dwookit.bat`을 부름, `dwookit.bat path on`이면 어디서나), 에디터는 Cmd 칸의 `Dwo` 콘솔 명령(플러그인 0.5.0, 같은 줄을 `__dwookit.bat`으로 숨겨 실행하고 출력 로그 `LogDwo`에 냄). 에디터 명령(`state`, `actors`, `get`, `set` …)은 실행 파일이 PowerShell 없이 `tools/bridge_cli.py`로 넘기고, 이것이 MCP 서버의 `call_tool`을 그대로 부르므로 켜기·편집 허용·기록 규칙이 같습니다(기록에 `via`). dwookit의 다른 명령도 `Dwo <명령>`, `Dwo <명령>`으로 됩니다.

1. 에디터 없는 서버: `bridge_mcp.py`(MCP stdio, `dwookit_status`, `bp_*`), `bridge register claude`, `Register-Tool`. 테스트: MCP 초기화·도구 목록·호출 왕복, 허용 수준별 목록.
2. 플러그인 읽기 도구: HTTP 엔드포인트, 토큰, `endpoint.json`, loopback 확인, `Origin` 거부, 읽기 도구.
3. 편집 도구: 트랜잭션, `undo`, `save`, 알림, 호출 기록, 다른 작업 중 거부.
4. 화면: 런처 항목, 도구 화면, 에디터 메뉴. README 도구 표와 절.
5. Python 수준.
6. 검증(11).

## 11. 검증 (QA 프로젝트 `.qa/selftest/project`, UE 5.7.4)

- 단위: `tests/test_tools.py`에 MCP 메시지 왕복, 응답 상한·페이지, 수준별 도구 목록, 토큰 없는 요청·`Origin` 요청 거부.
- 실제 에디터:
  - Claude Code를 QA 프로젝트에 등록한 뒤 다음 시나리오를 실행합니다: "현재 맵의 라이트를 모두 찾아 세기를 절반으로" → 확인 → Ctrl+Z로 전부 되돌아가는지. "BP_Player를 컴파일하고 오류를 알려줘". "PIE를 켜고 로그 오류를 보여줘".
  - 편집 수준이 꺼진 상태에서는 편집 도구가 목록에 없고, 직접 호출해도 거부되는지 확인합니다.
  - 에디터를 껐다 켜도 에이전트 등록이 그대로이고, 꺼진 동안에는 결과 파일 도구만 답하는지 확인합니다.
  - 제거 뒤 `git status`가 설치 전과 같고, 에이전트 사용자 설정에서 등록이 빠졌는지 확인합니다.
  - 측정: 도구 정의 토큰 수, 응답 크기, 같은 작업을 결과 파일 없이 했을 때와 비교한 토큰 수.

## 12. 정할 것

1. **이름:** DwoBridge(가칭)로 할지. 후보: DwoBridge, DwoLink, DwoAgent.
2. **MCP 서버를 하나로:** DwoLens 설계의 "3단계 MCP 서버"([AGENT-CONTEXT.md](AGENT-CONTEXT.md) 3.4, 읽기 전용 `forge_*` 도구)를 DwoBridge로 옮겨 서버를 하나로 할지(추천). 둘로 나누면 에이전트 등록도 둘이 되고, 도구 설명이 매 턴 두 번 들어갑니다. 하나로 하면 DwoLens 설계 문서의 3단계는 "DwoBridge가 DwoLens 결과 파일을 읽어 제공"으로 바꿉니다. `ctx` 조회 코드를 두 도구가 함께 쓰게 되므로, 공용으로 올리거나(2-4) DwoBridge가 `ctx` 명령 출력을 읽게 합니다.
3. **기본 허용 수준:** 읽기만 켜고 편집은 끔(추천), 아니면 설치할 때 묻기.
4. ~~**에이전트 안내**~~ 결정 (2026-12-21): 도구마다 `agent-context/<도구>/`에 스킬을 두고, 설치하면 켠 에이전트의 예약 폴더에 복사하며 제거하면 지웁니다(`tools/dwookit_context.py`). DwoBridge도 `agent-context/bridge/skills/dwookit-bridge/`(MCP 도구를 언제 쓰고, 결과 파일을 먼저 읽는 순서)를 둡니다.
5. **5.8 이상 프로젝트:** 공식 Unreal MCP를 쓰도록 안내하고 DwoBridge 플러그인은 설치하지 않을지(에디터 없는 도구와 DwoLens 조회만 제공). 아니면 5.8에서도 DwoBridge를 그대로 쓸지.
6. **레벨 편집기 툴바:** 공용 dwookit 메뉴를 레벨 편집기에도 둘지. 지금 규칙은 블루프린트 계열 편집기만입니다.
7. **Python 수준을 첫 버전에 넣을지:** 가장 강력하지만 제한이 없어서, 넣지 않고 정해진 도구만 늘리는 방법도 있습니다.

## 참고

- 5.8 공식: [Unreal MCP in Unreal Editor (Epic 문서)](https://dev.epicgames.com/documentation/unreal-engine/unreal-mcp-in-unreal-editor?lang=ko). 에디터 안 HTTP `127.0.0.1:8000/mcp`, 인증 없음, Toolset Registry로 툴을 찾음, 실험 기능.
- 5.7용 커뮤니티 구현(구조 비교용): [DeVoe09/UnrealMCP](https://github.com/DeVoe09/UnrealMCP), [aadeshrao123/Unreal-MCP](https://pypi.org/project/unrealmcp/) (C++ 플러그인 + Python MCP 서버, DwoBridge와 같은 2단 구조), [IvanMurzak/Unreal-MCP](https://github.com/IvanMurzak/Unreal-MCP/wiki).
