# Dwo 명령 사용자 가이드

`Dwo`는 dwookit 창을 열지 않고 **명령 창(cmd)** 이나 **언리얼 에디터의 Cmd 칸**에서 dwookit 기능을 쓰는 명령입니다. 에디터가 열려 있는 동안에도 됩니다.

- 명령 이름은 `Dwo`이고, 소문자 `dwo`도 똑같이 동작합니다. 명령 창과 언리얼 콘솔 모두 대소문자를 가리지 않습니다.
- 에디터를 읽고 바꾸는 명령(`Dwo actors`, `Dwo set` …)은 DwoBridge 도구가 설치된 프로젝트에서 씁니다(`__dwookit.bat tool install bridge`, 또는 dwookit 창 › DwoBridge › 설치).
- dwookit의 다른 명령(`Dwo status`, `Dwo bp find Player` …)은 dwookit에 연결된 프로젝트면 어디서나 됩니다.

## 1. 처음 한 번: 어느 명령 창에서나 Dwo 쓰기

`Dwo`는 dwookit 폴더의 `Dwo.cmd`입니다. 이 폴더를 사용자 PATH에 넣으면 어느 명령 창에서나 `Dwo`만 입력하면 됩니다.

```bat
dwookit.bat path on       :: dwookit 폴더를 사용자 PATH에 넣음 (새로 연 명령 창부터 적용)
dwookit.bat path          :: 지금 상태
dwookit.bat path off      :: PATH에서 뺌
```

창에서는 **도구 › DwoBridge › 명령으로 쓰기 › "어느 명령 창에서나 dwo"** 체크와 같습니다. PATH에 넣지 않았으면 전체 경로로 부릅니다(`C:\...\dwookit\Dwo.cmd state`).

## 2. 명령 창에서

프로젝트 폴더(또는 그 아래 아무 폴더, 예: `Content`)에서 명령 창을 열고 씁니다. `Dwo`는 지금 폴더부터 위로 올라가며 `.uproject`가 있는 폴더를 찾습니다. 다른 곳에서 쓰려면 먼저 `set DWOOKIT_PROJECT=C:\Projects\MyGame`을 합니다.

### 열린 에디터 읽기 (언제나 됨)

```bat
Dwo state                                   :: 열린 맵, PIE 실행 여부, 저장 안 한 패키지, 선택한 액터·에셋
Dwo actors                                  :: 열린 레벨의 액터 (라벨, 클래스, 폴더, 위치)
Dwo actors Light                            :: 라벨에 Light가 든 액터
Dwo actors class=PointLight folder=Lighting :: 클래스·아웃라이너 폴더로 거르기
Dwo get DirectionalLight                    :: 액터의 속성 값
Dwo get DirectionalLight Intensity component=LightComponent0   :: 컴포넌트의 속성 하나
Dwo get /Game/Characters/BP_Player MaxWalkSpeed                :: 블루프린트 클래스 기본값
Dwo assets /Game/Characters class=Blueprint :: 콘텐츠 경로 아래 에셋 찾기
Dwo asset /Game/Characters/BP_Player        :: 에셋 하나의 클래스, 크기, 의존·참조
Dwo tail                                    :: 출력 로그 (지난번 이후 줄만)
Dwo tail error                              :: 오류만 (warning이면 경고와 오류)
```

### 열린 에디터 바꾸기 (편집 허용이 켜져 있을 때만)

```bat
Dwo set DirectionalLight Intensity=5 component=LightComponent0
Dwo set Lamp location="0 0 300" rotation="0 90 0"
Dwo set /Game/Characters/BP_Player MaxWalkSpeed=800          :: 블루프린트 클래스 기본값
Dwo spawn PointLight location="0 0 300" label=Lamp folder=Lighting
Dwo spawn /Game/Props/BP_Crate location="100 0 0"
Dwo delete Lamp                             :: 라벨로 지우기 (여러 개면 Dwo delete A B)
Dwo bpcompile /Game/Characters/BP_Player    :: 컴파일과 오류·경고
Dwo pie start                               :: Play In Editor 시작 (Dwo pie stop으로 중지)
Dwo undo                                    :: Dwo(또는 에이전트)가 한 마지막 변경 되돌리기
Dwo save /Game/ThirdPerson/Lvl_ThirdPerson  :: 이름을 준 패키지만 저장
```

- 값은 디테일 패널에 넣는 글 그대로입니다(`5`, `"1.5"`, `Movable`, `(R=1,G=0,B=0,A=1)`). 공백이 든 값은 따옴표로 묶습니다.
- 바꿀 때마다 에디터 오른쪽 아래에 "AI가 바꿈 (DwoBridge)" 알림이 뜨고, **Ctrl+Z**나 `Dwo undo`로 되돌릴 수 있습니다.
- `Dwo save` 말고는 아무것도 저장하지 않습니다. 바뀐 패키지는 응답의 `changed`에 나옵니다. 한 번도 저장하지 않은 새 맵은 `save`가 건너뜁니다(에디터에서 다른 이름으로 저장).

### dwookit의 다른 명령

`Dwo <명령>`은 프로젝트의 `__dwookit.bat <명령>`과 같습니다.

```bat
Dwo help                    :: 모든 명령 (도구별)
Dwo status                  :: 연결, 엔진, 설치된 도구
Dwo bp find Player          :: 블루프린트 결과에서 찾기 (DwoLens)
Dwo bridge                  :: DwoBridge 상태와 최근 호출
Dwo bridge off              :: DwoBridge 끄기 (Dwo bridge on으로 다시 켬)
Dwo bridge allow edit on    :: 편집 허용 켜기 (off로 끔)
Dwo bp_find text=Player     :: MCP 도구 이름을 그대로 써도 됨 (key=value 인자)
```

### 결과를 스크립트에서 쓰기

- 답은 JSON(들여쓰기)이고, `--json`을 붙이면 도구가 준 그대로 한 줄로 나옵니다.
- 성공하면 종료 코드 0, 거부되거나 실패하면 1, 명령을 잘못 쓰면 2입니다. 거부·오류 문구는 stderr로 나옵니다.

```bat
Dwo actors Light --json > lights.json
Dwo set Lamp Intensity=8000 component=LightComponent0 || echo 바꾸지 못함
```

## 3. 언리얼 에디터의 Cmd 칸에서

에디터 아래쪽 **Cmd** 칸(출력 로그 아래)에 같은 명령을 씁니다. 답은 **출력 로그**에 `LogDwo` 줄로 나오고, 끝나면 `Dwo <명령>: done`이 찍힙니다.

```
Dwo actors Light
Dwo get DirectionalLight Intensity component=LightComponent0
Dwo spawn PointLight location="0 0 300" label=Lamp
Dwo undo
Dwo status
```

![에디터 Cmd 칸에서 Dwo get을 실행한 출력 로그](images/dwo-editor-console.jpg)

- 출력 로그의 검색 칸에 `LogDwo`를 넣으면 Dwo 줄만 봅니다.
- `&`, `|`, `<`, `>`, `^`, `%`가 든 줄은 받지 않습니다(명령 창에서 쓰세요). `bridge serve`, `editor-task`, `gui`도 콘솔에서는 받지 않습니다.
- DwoBridge가 꺼져 있어도 `Dwo bridge on`은 됩니다.
- 오래 걸리는 dwookit 명령(`Dwo analyze` 등)도 숨겨진 창에서 돌고, 그동안 에디터를 계속 쓸 수 있습니다. 에디터를 닫으면 아직 도는 명령은 멈춥니다.

## 4. 규칙 (에이전트와 같음)

| 상태 | 읽기 명령 | 바꾸기 명령 |
|---|---|---|
| DwoBridge 꺼짐 (`bridge off`, 창의 "켜기" 해제) | "꺼져 있음"으로 답함 | 거부 |
| 켜짐, 편집 허용 꺼짐 (기본) | 됨 | 거부: "Editing is off for this project" |
| 켜짐, 편집 허용 켜짐 | 됨 | 됨 (되돌릴 수 있음, 저장은 `save`만) |
| 에디터가 닫혀 있음 | "에디터를 여세요" (`bp_*`, `dwookit_status`는 됨) | 거부 |
| PIE 중 / DwoAssist가 그래프를 정리·검사하는 중 / 에디터 메뉴 작업이 에디터를 닫으려는 중 | 됨 | 거부 (`pie stop`은 PIE 중에도 됨) |

편집 허용은 사용자가 정합니다(창의 "편집 허용" 체크나 `Dwo bridge allow edit on|off`). AI 에이전트는 이 스위치를 켜지 않도록 안내되어 있습니다.

## 5. 기록 확인

- 모든 호출은 `<프로젝트>\__dwookit\data\bridge\calls.jsonl`에 시각, 도구, 인자, 응답 크기, 오류, 걸린 시간과 함께 남습니다. 바꾼 패키지는 `changed`, 명령으로 부른 것은 `"via": "command"`(명령 창) 또는 `"via": "editor-console"`(에디터 Cmd 칸)입니다. 에이전트가 MCP로 부른 것에는 `via`가 없습니다.
- 창에서는 **도구 › DwoBridge › 최근 호출**에 보이고, 명령으로 부른 것은 도구 이름 옆에 "명령 창"·"에디터"가 붙습니다. 호출을 고르면 오른쪽에 "호출한 곳"과 바꾼 패키지가 나옵니다.
- 명령 창에서는 `Dwo bridge`가 최근 호출 20개를 보여 줍니다.

## 6. 문제가 생기면

| 보이는 것 | 할 일 |
|---|---|
| `'Dwo'은(는) 내부 또는 외부 명령...이 아닙니다` | `dwookit.bat path on` 뒤 명령 창을 새로 열거나, `Dwo.cmd`를 전체 경로로 부릅니다 |
| `[Dwo] No Unreal project here` | 프로젝트 폴더로 이동하거나 `set DWOOKIT_PROJECT=<프로젝트 폴더>` |
| `[Dwo] ... is not connected to dwookit` | `dwookit.bat <프로젝트 폴더>`로 한 번 연결 |
| `DwoBridge is not installed in this project` | `Dwo tool install bridge` (이 프로젝트를 연 에디터는 닫고) |
| `The Unreal Editor is not running` | 에디터를 열고 1~2초 뒤 다시 |
| 에디터 Cmd 칸에서 `Dwo`가 없는 명령이라고 나옴 | DwoBridge 플러그인을 설치한 뒤 에디터를 다시 열어야 합니다(`Dwo tool update bridge`, 에디터 닫고) |
| `Editing is off for this project` | 바꾸려면 창의 "편집 허용"을 켜거나 `Dwo bridge allow edit on` |

관련 문서: [README의 DwoBridge 절](../README.md#dwobridge-ai-에이전트용-mcp-서버), 설계 [DWOBRIDGE.md](DWOBRIDGE.md).
