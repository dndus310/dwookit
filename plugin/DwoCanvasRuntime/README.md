# DwoCanvasRuntime

DwoCanvas의 런타임 플러그인입니다. DwoCanvas로 만든 위젯 블루프린트가 게임에서 쓰는 것만 들어 있습니다. 가져오기·검사·메뉴는 에디터 플러그인 [`../DwoCanvas`](../DwoCanvas/README.md)에 있습니다.

| 위치 | 내용 |
|---|---|
| `Source/DwoCanvasRuntime` | 확장 위젯 `UDwoCanvasShape`, `UDwoCanvasFrame`(+`UDwoCanvasFrameSlot`), 스타일 `FDwoCanvasShapeStyle` |
| `Content/Materials/M_DwoCanvasShape` | 그라데이션·테두리·점선·그림자용 UI 머티리얼 `/DwoCanvasRuntime/Materials/M_DwoCanvasShape` (`Tools/create_shape_material.py`로 재생성) |
| `Config/DefaultDwoCanvasRuntime.ini` | CoreRedirects: DwoCanvas 0.2의 머티리얼 경로 `/DwoCanvas/Materials/M_DwoCanvasShape`, 이전 이름 DesignBridge의 위젯·구조체·열거형·머티리얼 |

- dwookit가 `Plugins/__DwoCanvasRuntime`에 설치합니다(git에서 숨김). DwoCanvas 에디터 플러그인과 함께 설치·업데이트·제거됩니다.
- 에디터에서는 항상 로드됩니다(에디터 플러그인이 에디터 대상으로만 의존).
- 패키지에는 쓰는 곳이 있을 때만 들어갑니다. `Content` 에셋이나 프로젝트 `Build.cs`가 `DwoCanvasRuntime`을 쓰면 dwookit가 이 플러그인의 `EnabledByDefault`를 켜고, 없으면 끕니다(설치·`canvas-import`·`package`·`doctor` 때).
- 모듈 이름 `DwoCanvasRuntime`은 DwoCanvas 0.2(플러그인 하나) 때와 같아서 `/Script/DwoCanvasRuntime`을 참조하는 위젯은 그대로 열립니다.
