// DwoBridge's screen: the MCP server coding agents use to ask dwookit about this project (tools/bridge_mcp.py).
//   __dwookit/bridge.json             which agents 'bridge register' added it to, and "allow": {"edit": true} once the
//                                     user allows editing here ('bridge allow edit on|off'); no MCP tool changes it
//   __dwookit/data/bridge/calls.jsonl every call: at, tool, args, chars, error, ms
//   __dwookit/data/bridge/endpoint.json  written by the editor plugin (Plugins/__DwoBridge) while the editor runs:
//                                     port, token, pid, or "refused" with the reason it did not open
// Registration goes through 'bridge register claude' (claude mcp add --scope local: the user's ~/.claude.json) and
// 'bridge unregister'; Copilot, Codex and Gemini CLI get settings to copy. The editor tools read the open editor;
// the edit tools change it only while editing is allowed (catalog: bridge-editor-edit); python is planned.
#pragma once

#include "app.h"

namespace bridgeview
{
struct Call
{
	std::string at, tool, args;
	std::vector<std::string> changed;      // packages an edit tool changed (not saved unless the tool was save)
	long long chars = 0, ms = 0;
	bool error = false;
	std::string via;                       // "" an agent (MCP), "command" Dwo or __dwookit.bat, "editor-console" Dwo
};

struct State
{
	fs::path project;
	double scannedAt = -100;
	bool wasRunning = false;
	std::vector<std::string> registered;   // agent ids in bridge.json
	std::vector<Call> calls;               // newest first
	int selected = -1;
	int show = 0;                          // 0 all, 1 errors
	int editor = 0;                        // 0 not running, 1 running, 2 refused
	std::string editorDetail;
	bool plugin = false;
	bool edit = false;                     // bridge.json allow.edit
	bool enabled = true;                   // bridge.json enabled (missing: on)
	int edits = 0;                         // calls in calls.jsonl that changed something
	bool dwoPath = false;                  // the dwookit folder is in the user PATH (dwookit.bat path on)
};

static State& St()
{
	static State s;
	return s;
}

static fs::path Dir(const App& app) { return app.project / "__dwookit" / "data" / "bridge"; }

#pragma comment(lib, "advapi32.lib")

// dwookit.bat path on: the dwookit folder is an entry of HKCU\Environment Path (what new command windows get).
static bool InUserPath(const fs::path& folder)
{
	DWORD size = 0;
	if (RegGetValueW(HKEY_CURRENT_USER, L"Environment", L"Path", RRF_RT_REG_SZ | RRF_RT_REG_EXPAND_SZ | RRF_NOEXPAND, nullptr, nullptr, &size) != ERROR_SUCCESS) return false;
	std::wstring raw(size / sizeof(wchar_t) + 1, L'\0');
	if (RegGetValueW(HKEY_CURRENT_USER, L"Environment", L"Path", RRF_RT_REG_SZ | RRF_RT_REG_EXPAND_SZ | RRF_NOEXPAND, nullptr, raw.data(), &size) != ERROR_SUCCESS) return false;
	raw.resize(wcslen(raw.c_str()));
	std::wstring want = folder.wstring();
	while (!want.empty() && (want.back() == L'\\' || want.back() == L'/')) want.pop_back();
	size_t at = 0;
	while (at <= raw.size())
	{
		size_t end = raw.find(L';', at);
		if (end == std::wstring::npos) end = raw.size();
		std::wstring part = raw.substr(at, end - at);
		wchar_t expanded[2048] = {};
		if (!part.empty() && ExpandEnvironmentStringsW(part.c_str(), expanded, 2048))
		{
			std::wstring e = expanded;
			while (!e.empty() && (e.back() == L'\\' || e.back() == L'/')) e.pop_back();
			if (_wcsicmp(e.c_str(), want.c_str()) == 0) return true;
		}
		at = end + 1;
	}
	return false;
}

static bool Installed(const App& app)
{
	std::error_code ec;
	return fs::exists(Dir(app), ec);
}

static void Scan(App& app, bool force)
{
	State& s = St();
	bool running = app.runner.running;
	bool finished = s.wasRunning && !running;
	s.wasRunning = running;
	if (!force && !finished && s.project == app.project && ImGui::GetTime() - s.scannedAt < 3.0) return;
	if (s.project != app.project) s.selected = -1;
	s.project = app.project;
	s.scannedAt = ImGui::GetTime();
	s.registered.clear();
	json cfg = ReadJson(app.project / "__dwookit" / "bridge.json").value_or(json::object());
	if (cfg.contains("registered") && cfg["registered"].is_object())
		for (auto it = cfg["registered"].begin(); it != cfg["registered"].end(); ++it) s.registered.push_back(it.key());
	s.enabled = !(cfg.contains("enabled") && cfg["enabled"].is_boolean() && !cfg["enabled"].get<bool>());
	s.edit = cfg.contains("allow") && cfg["allow"].is_object() && cfg["allow"].value("edit", false) == true;
	std::error_code ec;
	s.plugin = fs::exists(app.project / "Plugins" / "__DwoBridge" / "DwoBridge.uplugin", ec);
	s.dwoPath = InUserPath(app.home);
	json ep = ReadJson(Dir(app) / "endpoint.json").value_or(json::object());
	s.editor = 0;
	s.editorDetail.clear();
	if (!Str(ep, "refused").empty()) { s.editor = 2; s.editorDetail = Str(ep, "refused"); }
	else if (ep.contains("pid") && ep["pid"].is_number())
	{
		DWORD pid = (DWORD)ep["pid"].get<long long>();
		HANDLE h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
		DWORD code = 0;
		if (h && GetExitCodeProcess(h, &code) && code == STILL_ACTIVE)
		{
			s.editor = 1;
			s.editorDetail = Fmt("UE %s, 127.0.0.1:%lld, pid %lu", Str(ep, "engine").c_str(), Num(ep, "port"), (unsigned long)pid);
		}
		if (h) CloseHandle(h);
	}
	s.calls.clear();
	s.edits = 0;
	std::istringstream in(ReadText(Dir(app) / "calls.jsonl"));
	std::string line;
	while (std::getline(in, line))
	{
		if (line.empty()) continue;
		json j = json::parse(line, nullptr, false);
		if (j.is_discarded() || !j.is_object()) continue;
		Call c;
		c.at = Str(j, "at");
		c.tool = Str(j, "tool");
		c.args = j.contains("args") ? j["args"].dump() : "{}";
		c.chars = Num(j, "chars");
		c.ms = Num(j, "ms");
		c.error = j.value("error", false);
		c.via = Str(j, "via");
		if (j.contains("changed") && j["changed"].is_array())
			for (auto& x : j["changed"]) if (x.is_string()) c.changed.push_back(x.get<std::string>());
		if (!c.changed.empty() && c.tool != "save" && !c.error) ++s.edits;
		s.calls.push_back(c);
	}
	std::reverse(s.calls.begin(), s.calls.end());
	if (s.calls.size() > 500) s.calls.resize(500);
	if (s.selected >= (int)s.calls.size()) s.selected = -1;
}

static bool Registered(const std::string& agent)
{
	for (auto& a : St().registered)
		if (a == agent) return true;
	return false;
}

// What an agent starts: the project's launcher through cmd (it runs the Python server directly).
static json ServeArgs(const App& app) { return json::array({ "/c", PathUtf8(app.project / "__dwookit.bat"), "bridge", "serve" }); }

static std::string Snippet(const App& app, const std::string& agent)
{
	json args = ServeArgs(app);
	if (agent == "claude")
	{
		std::string bat = PathUtf8(app.project / "__dwookit.bat");
		if (bat.find(' ') != std::string::npos) bat = "\"" + bat + "\"";
		return "claude mcp add --scope local dwookit -- cmd /c " + bat + " bridge serve";
	}
	if (agent == "copilot") return json({ { "servers", { { "dwookit", { { "type", "stdio" }, { "command", "cmd" }, { "args", args } } } } } }).dump(2);
	if (agent == "gemini") return json({ { "mcpServers", { { "dwookit", { { "command", "cmd" }, { "args", args } } } } } }).dump(2);
	return "[mcp_servers.dwookit]\ncommand = \"cmd\"\nargs = " + args.dump();   // codex: ~/.codex/config.toml
}

static bool NeedsInstall(App& app)
{
	if (!app.hasUProject)
	{
		if (EmptyState(ICON_FOLDER, "프로젝트가 없습니다", ".uproject가 있는 폴더를 열면 AI 에이전트가 MCP로 dwookit 결과를 묻게 할 수 있습니다.", "프로젝트 열기..."))
		{
			fs::path p;
			if (PickOpen(g_hwnd, true, L".uproject가 있는 프로젝트 폴더 선택", p)) app.SetProject(p);
		}
		return true;
	}
	if (!Installed(app))
	{
		bool clicked = EmptyState(ICON_NETWORK, "DwoBridge가 설치되지 않았습니다",
		                          "Claude Code, Copilot, Codex, Gemini CLI 같은 AI 에이전트가 MCP 도구로 이 프로젝트의 dwookit 결과(블루프린트 조회 등)와 "
		                          "열린 에디터(상태·에셋·레벨 액터·속성 값·로그)를 읽게 합니다. Plugins/__DwoBridge(편집기 전용)를 넣고, 설치한 뒤 에이전트에 등록합니다.",
		                          app.attached && !app.runner.running ? "설치" : nullptr);
		if (clicked) app.Run("tool install bridge");
		if (!app.attached) TextDim("먼저 런처에서 프로젝트를 연결하세요.");
		return true;
	}
	return false;
}

// ---------------------------------------------------------------------------- nav

static void CopyRow(const App& app, const char* agent, const char* name, const char* where)
{
	ImGui::PushID(agent);
	if (ImGui::Selectable((std::string(ICON_COPY) + "  " + name + " 설정 복사").c_str()))
	{
		CopyToClipboard(Snippet(app, agent));
		PushToast("복사함", std::string(name) + ": " + where + "에 붙여 넣으세요", col::Info);
	}
	Tooltip((std::string(where) + "\n\n" + Snippet(app, agent)).c_str());
	ImGui::PopID();
}

static void DrawNav(App& app)
{
	State& s = St();
	Scan(app, false);
	bool ready = app.hasUProject && Installed(app) && app.attached;
	bool idle = !app.runner.running;
	SectionHeader("DwoBridge");
	{
		bool on = s.enabled;
		ImGui::BeginDisabled(!ready || !idle);
		if (ImGui::Checkbox("켜기", &on)) { app.Run(on ? "bridge on" : "bridge off"); s.scannedAt = -100; }
		ImGui::EndDisabled();
		Tooltip("끄면 에이전트 등록은 그대로 두고 MCP 도구를 하나도 주지 않습니다(도구 설명 비용도 0). 열린 에디터는 1초 안에 응답을 멈춥니다.\n"
		        "켜면 실행 중인 에이전트도 다음 호출 뒤에 도구를 다시 받습니다. 제거하지 않아도 필요할 때만 켤 수 있습니다.\n명령: bridge on, bridge off");
		ImGui::SameLine();
		TextDim(s.enabled ? "에이전트가 dwookit 도구를 씀" : "꺼짐: 에이전트에게 도구 없음");
	}
	ImGui::Spacing();
	SectionHeader("언리얼 에디터");
	StatusDot(!s.enabled ? col::Muted : s.editor == 1 ? col::Pass : s.editor == 2 ? col::Fail : col::Muted);
	ImGui::SameLine();
	ImGui::TextUnformatted(!s.plugin ? "에디터 플러그인 없음" : !s.enabled ? "DwoBridge 꺼짐: 응답 안 함" : s.editor == 1 ? "실행 중: 에디터 도구 제공" : s.editor == 2 ? "열지 않음" : "실행 안 됨");
	if (!s.editorDetail.empty()) Tooltip(s.editorDetail.c_str());
	if (!s.plugin)
	{
		ImGui::BeginDisabled(!ready || !idle);
		if (ImGui::Button("업데이트 (에디터 플러그인 설치)", ImVec2(-FLT_MIN, 0))) app.Run("tool update bridge");
		Tooltip("Plugins/__DwoBridge를 넣습니다(편집기 전용, git에서 숨김). 이 프로젝트를 연 에디터는 닫아 두세요.\n명령: tool update bridge");
		ImGui::EndDisabled();
	}
	else if (!s.enabled) TextDim("켜면 열린 에디터가 1초 안에 다시 답합니다.");
	else if (s.editor == 0) TextDim("에디터를 열면 에디터 도구가 답합니다.");
	else if (s.editor == 2) { ImGui::PushTextWrapPos(0); TextDim(s.editorDetail); ImGui::PopTextWrapPos(); }
	ImGui::Spacing();
	SectionHeader("편집 허용");
	{
		bool on = s.edit;
		ImGui::BeginDisabled(!ready || !idle);
		if (ImGui::Checkbox("에이전트가 열린 에디터를 바꿔도 됨", &on)) { app.Run(on ? "bridge allow edit on" : "bridge allow edit off"); s.scannedAt = -100; }
		ImGui::EndDisabled();
		Tooltip("켜면 에이전트가 속성 값, 액터 추가·삭제, 블루프린트 컴파일, PIE 시작·중지, 되돌리기, 저장을 할 수 있습니다.\n"
		        "바꿀 때마다 에디터에 알림이 뜨고 Ctrl+Z로 되돌릴 수 있습니다. 저장은 에이전트가 save를 부를 때만 합니다.\n"
		        "실행 중인 에이전트는 다음 호출 뒤에 새 도구를 봅니다.\n명령: bridge allow edit on|off");
		ImGui::PushTextWrapPos(0);
		if (s.edit && !s.enabled) TextDim("켜짐 (DwoBridge가 꺼져 있어 지금은 쓰이지 않음)");
		else if (s.edit) TextColored(col::Warn, "켜짐: 에이전트가 레벨과 에셋을 바꿀 수 있습니다. 저장은 save를 부를 때만.");
		else TextDim("꺼짐: 에이전트는 읽기만 합니다.");
		ImGui::PopTextWrapPos();
		if (s.edits) TextDim(Fmt("바꾼 호출 %d (기록의 changed)", s.edits));
	}
	ImGui::Spacing();
	SectionHeader("명령으로 쓰기", "Dwo");
	ImGui::PushTextWrapPos(0);
	ImGui::TextUnformatted("명령 창: Dwo actors Light");
	Tooltip("프로젝트 폴더(또는 그 아래)의 명령 창에서 dwo와 명령을 씁니다. dwookit 창을 열지 않고, 에디터가 열려 있어도 됩니다.\n"
	        "예: Dwo state, Dwo get DirectionalLight Intensity component=LightComponent0, Dwo set ..., Dwo undo\n"
	        "dwookit의 다른 명령도 같습니다: Dwo status, Dwo bp find Player, Dwo help(전체 목록).");
	ImGui::TextUnformatted("에디터 Cmd 칸: Dwo actors Light");
	Tooltip("언리얼 에디터 아래쪽 Cmd 칸에 Dwo와 명령을 씁니다. 답은 출력 로그(LogDwo)에 나옵니다.\n"
	        "&, |, <, >, ^, %가 든 명령은 명령 창에서 쓰세요.");
	TextDim("소문자 dwo도 됩니다. 에이전트와 같은 규칙(켜기, 편집 허용)을 따르고 기록에 남습니다.");
	ImGui::PopTextWrapPos();
	{
		bool on = s.dwoPath;
		ImGui::BeginDisabled(!idle);
		if (ImGui::Checkbox("어느 명령 창에서나 Dwo", &on)) { app.Run(on ? "path on" : "path off"); s.scannedAt = -100; }
		ImGui::EndDisabled();
		Tooltip(("사용자 PATH에 dwookit 폴더를 넣습니다(" + PathUtf8(app.home) + "). 새로 연 명령 창부터 적용됩니다.\n"
		         "끄면 PATH에서 빼고, 그때는 Dwo.cmd를 전체 경로로 부릅니다.\n명령: dwookit.bat path on|off").c_str());
		TextDim(s.dwoPath ? "켜짐: 새 명령 창에서 Dwo" : "꺼짐: Dwo.cmd를 전체 경로로");
	}
	ImGui::Spacing();
	SectionHeader("에이전트 등록");
	StatusDot(Registered("claude") ? col::Pass : col::Muted);
	ImGui::SameLine();
	ImGui::TextUnformatted(Registered("claude") ? "Claude Code: 등록됨" : "Claude Code: 등록 안 됨");
	ImGui::BeginDisabled(!ready || !idle);
	if (!Registered("claude"))
	{
		if (PrimaryButton((std::string(ICON_ADD) + "  Claude Code에 등록").c_str(), ImVec2(-FLT_MIN, 0))) { app.Run("bridge register claude"); s.scannedAt = -100; }
		Tooltip("이 프로젝트에서만 쓰도록 Claude Code의 사용자 설정(~/.claude.json)에 MCP 서버 'dwookit'을 더합니다. 프로젝트 파일은 만들지 않습니다.\n"
		        "등록한 뒤 프로젝트에서 Claude Code를 새로 시작하세요.\n명령: bridge register claude");
	}
	else
	{
		if (ImGui::Button("Claude Code 등록 해제", ImVec2(-FLT_MIN, 0))) { app.Run("bridge unregister"); s.scannedAt = -100; }
		Tooltip("Claude Code의 사용자 설정에서 'dwookit' 항목을 뺍니다. 도구를 제거하거나 연결을 해제해도 빠집니다.\n명령: bridge unregister");
	}
	ImGui::EndDisabled();
	ImGui::Spacing();
	TextDim("다른 에이전트는 설정을 복사해 직접 넣습니다.");
	ImGui::BeginDisabled(!ready);
	CopyRow(app, "copilot", "Copilot (VS Code)", "VS Code 사용자 mcp.json, 또는 명령 팔레트 > MCP: Add Server");
	CopyRow(app, "codex", "Codex", "~/.codex/config.toml");
	CopyRow(app, "gemini", "Gemini CLI", "~/.gemini/settings.json");
	ImGui::EndDisabled();
	ImGui::Spacing();
	SectionHeader("기록", "__dwookit/data/bridge");
	int errors = 0;
	for (auto& c : s.calls) errors += c.error;
	TextDim(s.calls.empty() ? std::string("아직 호출이 없습니다.") : Fmt("호출 %d · 오류 %d", (int)s.calls.size(), errors));
}

// ---------------------------------------------------------------------------- main

struct ToolRow
{
	const char* name;
	const char* level;
	const char* what;
	int need;   // 0 ready, 1 needs DwoLens, 2 planned, 3 needs the editor open, 4 needs the editor and editing allowed
};

static const ToolRow kRows[] = {
	{ "dwookit_status", "읽기", "엔진, 설치된 도구, 블루프린트 결과가 에셋보다 오래됐는지, 에디터 실행 여부, 먼저 읽을 것", 0 },
	{ "bp_find", "읽기", "이름 일부로 추적 중인 블루프린트와 변수·함수·이벤트 찾기 (DwoLens ctx find)", 1 },
	{ "bp_context", "읽기", "블루프린트 하나의 결과 파일, 이벤트·함수가 든 부분, C++로 옮길 수 있는 양 (ctx bp)", 1 },
	{ "bp_refs", "읽기", "변수·함수·이벤트를 읽고 쓰고 부르는 곳 전부 (ctx refs)", 1 },
	{ "editor_state", "읽기", "열린 맵, PIE 실행 여부, 저장 안 한 패키지, 열린 에셋 편집기, 선택한 액터·에셋", 3 },
	{ "asset_find", "읽기", "콘텐츠 경로 아래 에셋을 클래스·이름으로 찾기 (페이지 단위)", 3 },
	{ "asset_info", "읽기", "에셋 하나의 클래스, 태그, 디스크 크기, 의존·참조 (DwoLens 결과가 있으면 그 경로)", 3 },
	{ "level_actors", "읽기", "열린 레벨의 액터: 라벨, 클래스, 폴더, 위치 (페이지 단위)", 3 },
	{ "object_get", "읽기", "액터·컴포넌트·에셋(블루프린트는 클래스 기본값)의 속성 값", 3 },
	{ "log_tail", "읽기", "출력 로그: 지난 호출 이후 줄만, 경고·오류만 고를 수 있음", 3 },
	{ "object_set", "편집", "액터·컴포넌트·에셋 속성 값, 액터 위치·회전·크기 바꾸기 (되돌릴 수 있음)", 4 },
	{ "actor_spawn, actor_delete", "편집", "열린 레벨에 액터 놓기·지우기 (되돌릴 수 있음)", 4 },
	{ "bp_compile", "편집", "블루프린트 컴파일과 오류·경고", 4 },
	{ "pie_start, pie_stop", "편집", "Play In Editor 시작·중지", 4 },
	{ "undo", "편집", "DwoBridge가 한 마지막 변경만 되돌리기 (사용자가 한 변경은 안 건드림)", 4 },
	{ "save", "편집", "고른 패키지 저장 (사용자가 저장하라고 했을 때만)", 4 },
	{ "python_exec", "Python", "에디터 Python 실행 (따로 켰을 때만)", 2 },
};

static void DrawMain(App& app)
{
	State& s = St();
	ViewHeader(ICON_NETWORK, "DwoBridge", "AI 에이전트가 MCP로 dwookit 결과와 열린 에디터를 읽고, 허용하면 바꾸는 서버");
	if (NeedsInstall(app)) return;
	Scan(app, false);
	SectionHeader("MCP 도구", "서버 이름 dwookit");
	if (ImGui::BeginTable("bridgetools", 4, kTable))
	{
		ImGui::TableSetupColumn("도구", ImGuiTableColumnFlags_WidthStretch, 1.3f);
		ImGui::TableSetupColumn("수준", ImGuiTableColumnFlags_WidthFixed, S(60));
		ImGui::TableSetupColumn("하는 일", ImGuiTableColumnFlags_WidthStretch, 2.4f);
		ImGui::TableSetupColumn("상태", ImGuiTableColumnFlags_WidthFixed, S(110));
		ImGui::TableHeadersRow();
		for (auto& r : kRows)
		{
			ImGui::TableNextRow();
			ImGui::TableNextColumn();
			if (r.need == 2) TextDim(r.name);
			else ImGui::TextUnformatted(r.name);
			ImGui::TableNextColumn();
			TextDim(r.level);
			ImGui::TableNextColumn();
			ImGui::TextWrapped("%s", r.what);
			ImGui::TableNextColumn();
			bool editor = r.need == 3 || (r.need == 4 && s.edit);
			bool on = s.enabled && (r.need == 0 || (r.need == 1 && app.lensInstalled) || (editor && s.plugin && s.editor == 1));
			bool waiting = s.enabled && editor && s.plugin && s.editor != 1;
			bool off = s.enabled && r.need == 4 && !s.edit;
			bool paused = !s.enabled && r.need != 2;
			StatusDot(on ? col::Pass : r.need == 2 || off || paused ? col::Muted : waiting ? col::Info : col::Warn);
			ImGui::SameLine();
			ImGui::TextUnformatted(on ? "제공 중" : r.need == 2 ? "계획 중" : paused ? "꺼짐" : r.need == 1 ? "DwoLens 필요" : off ? "편집 꺼짐" : waiting ? "에디터를 열면" : "플러그인 필요");
			if (paused) Tooltip("왼쪽 DwoBridge '켜기'를 켜면 에이전트 목록에 나옵니다.");
			if (off) Tooltip("왼쪽 '편집 허용'을 켜면 에이전트 목록에 나옵니다.");
			if (r.need == 1 && !on) Tooltip("DwoLens를 설치하면 목록에 나옵니다. 블루프린트 결과는 bp add, bp export로 만듭니다.");
			if (waiting) Tooltip("에이전트 목록에는 있고, 에디터가 꺼져 있으면 '에디터를 여세요'라고 답합니다.");
		}
		ImGui::EndTable();
	}
	ImGui::Spacing();
	SectionHeader("최근 호출", "calls.jsonl");
	static const char* const shows[] = { "전체", "오류" };
	Segmented("##bridgeshow", shows, 2, s.show);
	ImGui::Spacing();
	if (s.calls.empty())
	{
		TextDim(Registered("claude") ? "아직 호출이 없습니다. 프로젝트에서 Claude Code를 새로 시작하면 dwookit 도구를 씁니다."
		                             : "아직 호출이 없습니다. 왼쪽에서 에이전트에 등록하세요.");
		return;
	}
	if (ImGui::BeginTable("bridgecalls", 5, kTable | ImGuiTableFlags_ScrollY | ImGuiTableFlags_Resizable, ImVec2(0, 0)))
	{
		ImGui::TableSetupScrollFreeze(0, 1);
		ImGui::TableSetupColumn("시각 (UTC)", ImGuiTableColumnFlags_WidthFixed, S(150));
		ImGui::TableSetupColumn("도구", ImGuiTableColumnFlags_WidthFixed, S(130));
		ImGui::TableSetupColumn("인자", ImGuiTableColumnFlags_WidthStretch);
		ImGui::TableSetupColumn("응답", ImGuiTableColumnFlags_WidthFixed, S(90));
		ImGui::TableSetupColumn("시간", ImGuiTableColumnFlags_WidthFixed, S(70));
		ImGui::TableHeadersRow();
		for (int i = 0; i < (int)s.calls.size(); ++i)
		{
			const Call& c = s.calls[i];
			if (s.show == 1 && !c.error) continue;
			ImGui::TableNextRow();
			ImGui::TableNextColumn();
			ImGui::PushID(i);
			std::string when = c.at.size() >= 19 ? c.at.substr(0, 10) + " " + c.at.substr(11, 8) : c.at;
			if (ImGui::Selectable(when.c_str(), s.selected == i, ImGuiSelectableFlags_SpanAllColumns)) s.selected = i;
			ImGui::PopID();
			ImGui::TableNextColumn();
			StatusDot(c.error ? col::Fail : col::Pass);
			ImGui::SameLine();
			ImGui::TextUnformatted(c.tool.c_str());
			if (!c.via.empty()) { ImGui::SameLine(); TextDim(c.via == "editor-console" ? "에디터" : "명령 창"); }
			ImGui::TableNextColumn();
			TextDim(c.args == "{}" ? "-" : c.args);
			ImGui::TableNextColumn();
			ImGui::TextUnformatted(Fmt("%lld자", c.chars).c_str());
			ImGui::TableNextColumn();
			TextDim(Fmt("%lld ms", c.ms));
		}
		ImGui::EndTable();
	}
}

// ---------------------------------------------------------------------------- inspector

static void DrawInspector(App& app)
{
	State& s = St();
	if (!app.hasUProject || !Installed(app)) return;
	if (s.selected >= 0 && s.selected < (int)s.calls.size())
	{
		const Call& c = s.calls[s.selected];
		SectionHeader(c.tool.c_str());
		KeyValue("시각", c.at, 70);
		KeyValue("결과", c.error ? "오류" : "성공", 70);
		KeyValue("호출한 곳", c.via == "editor-console" ? "에디터 Cmd 칸 (Dwo)" : c.via == "command" ? "명령 창 (Dwo)" : c.via.empty() ? "에이전트 (MCP)" : c.via, 70);
		KeyValue("응답", Fmt("%lld자", c.chars), 70);
		KeyValue("시간", Fmt("%lld ms", c.ms), 70);
		ImGui::Spacing();
		TextDim("인자");
		ImGui::PushTextWrapPos(0);
		ImGui::TextUnformatted(c.args.c_str());
		ImGui::PopTextWrapPos();
		if (!c.changed.empty())
		{
			ImGui::Spacing();
			TextDim(c.tool == "save" ? "저장한 패키지" : "바꾼 패키지 (저장 안 함)");
			for (auto& pkg : c.changed) ImGui::BulletText("%s", pkg.c_str());
		}
		ImGui::Spacing();
	}
	else TextDim("가운데 목록에서 호출을 고르면 자세히 봅니다.");
	SectionHeader("바꾸는 것");
	ImGui::PushTextWrapPos(0);
	TextDim("Plugins/__DwoBridge(편집기 전용, git에서 숨김)만 넣고 프로젝트 파일은 바꾸지 않습니다. 편집 허용이 꺼져 있으면 에디터 도구는 읽기만 합니다. "
	        "켜면 에이전트가 열린 레벨과 에셋을 바꾸고(바꿀 때마다 되돌릴 수 있음), save를 부를 때만 저장합니다. "
	        "플러그인은 127.0.0.1에서만 듣고 에디터 세션마다 새 토큰을 씁니다. 에이전트 등록은 그 에이전트의 사용자 설정에 들어가고, 도구 제거·연결 해제 때 빠집니다.");
	ImGui::PopTextWrapPos();
	ImGui::Spacing();
	SectionHeader("결과 파일");
	fs::path log = Dir(app) / "calls.jsonl";
	std::error_code ec;
	if (fs::exists(log, ec) && ImGui::Selectable((std::string(ICON_PAGE) + "  calls.jsonl").c_str())) OpenWithShell(log);
	Tooltip("호출마다 at, tool, args, chars, error, ms (바꾼 패키지는 changed, 명령으로 부른 것은 via)");
	if (ImGui::Selectable((std::string(ICON_FOLDER) + "  기록 폴더 열기").c_str())) OpenWithShell(Dir(app));
}
} // namespace bridgeview
