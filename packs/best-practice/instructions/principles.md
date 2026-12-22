---
description: dwookit 기본 지침 (claude-code-best-practice 요약). 팀 지침과 다르면 팀 지침을 따름
---
# 작업 원칙 (dwookit 기본 지침)

dwookit가 연결한 프로젝트에 개인 지침으로 함께 넣는 원칙입니다. 출처는 shanraisshan/claude-code-best-practice이고,
반영한 커밋은 dwookit의 `packs/best-practice/source.json`에 있습니다. Claude Code, GitHub Copilot, Codex,
Gemini CLI가 같은 내용을 받습니다. 팀 지침(CLAUDE.md, AGENTS.md, GEMINI.md, .github/copilot-instructions.md,
.claude/settings.json)과 다르면 팀 지침을 따르고, 어디가 다른지 사용자에게 알려 주세요.

## 맥락 아끼기
- 결과 파일은 싼 순서로 읽습니다: 목록 → 요약 → 부분 → 원본. 큰 로그나 원본 덤프를 통째로 읽지 않습니다.
- 여러 폴더에 걸친 넓은 탐색은 서브 에이전트(쓸 수 있으면 작은 모델)에 맡기고 결론만 받습니다.
- 맥락이 절반쯤 찼고 일의 단계가 바뀌면, 다음 단계를 적은 요약을 남기고 맥락을 줄입니다(예: `/compact`).
- 관련 없는 새 일은 새 세션에서 시작합니다.

## 일하는 방식
- 여러 단계가 필요한 일은 먼저 바꿀 파일과 확인 방법을 정하고 시작합니다.
- 끝났다고 보고하기 전에 빌드·테스트·실행으로 확인합니다. 확인하지 못한 것은 보고에 따로 적습니다.
- 하루에 한 번 넘게 반복하는 일은 스킬이나 명령으로 만들자고 제안합니다.

## 규칙 기록
- 사용자가 고쳐 준 규칙은 개인 파일에 한 줄로 적습니다. Claude Code는 `CLAUDE.local.md`에 적고, 다른 에이전트는
  어디에 적을지 사용자에게 묻습니다.
- 팀 파일(CLAUDE.md, AGENTS.md, GEMINI.md, .github/copilot-instructions.md, .claude/settings.json)은 사용자가
  요청할 때만 고칩니다.

## 안전
- 되돌리기 어려운 명령(rm -rf, Remove-Item -Recurse -Force, rd /s, git push --force, git reset --hard,
  git clean -f)은 실행하지 않습니다. 명령과 이유를 보여 주고 사용자가 직접 실행하게 합니다. dwookit 훅이 이런 명령을 막습니다.
- .env, 비밀 키, 토큰 파일은 읽거나 출력하지 않습니다.
- 권한 확인을 건너뛰는 설정(모든 명령·도구 자동 허용, 샌드박스 끄기 같은 것)은 만들거나 제안하지 않습니다.
