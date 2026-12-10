#pragma once
// Game launch modes: 'dwookit.ps1 play --modes --json' says, for standalone, PIE and the packaged game in each
// configuration, whether it can start now, whether it needs a compile first and whether it reaches DwoStateMonitor.
// The window shows that as a launch menu next to every 게임 실행 button and runs 'play --mode <m> --config <c>'.
#include "views.h"

struct PlayModesScan
{
	std::atomic<int> state{ 0 };   // 0 not scanned, 1 scanning, 2 ready, 3 failed
	json result;
	std::string error;
	std::string forProject;
	bool wasRunning = false;
	std::thread worker;
	~PlayModesScan() { if (worker.joinable()) worker.join(); }
};
static PlayModesScan g_play;
static bool g_openPlayModes = false;   // --dialog play-modes (screenshots): open the launch menu once the scan is in

static void StartPlayModesScan(App& app)
{
	if (g_play.state == 1 || !app.attached || !app.HomeValid()) return;
	if (g_play.worker.joinable()) g_play.worker.join();
	g_play.state = 1;
	g_play.error.clear();
	g_play.forProject = PathUtf8(app.project);
	std::wstring cmd = L"powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"" + (app.home / "tools" / "dwookit.ps1").wstring() +
	                   L"\" -Command play -Project \"" + app.project.wstring() + L"\" --modes --json";
	fs::path dir = app.project;
	g_play.worker = std::thread([cmd, dir] {
		std::string out;
		DWORD code = 1;
		if (!CaptureOutput(cmd, dir, out, code)) { g_play.error = "dwookit.ps1을 실행할 수 없습니다."; g_play.state = 3; return; }
		size_t at = out.find('{');
		try { g_play.result = json::parse(out.substr(at == std::string::npos ? 0 : at)); g_play.state = 2; }
		catch (...) { g_play.error = ConsoleToUtf8(out); g_play.state = 3; }
	});
}

// Scans once per project, and again after any command finishes (a compile, a package or a tool install changes it).
static void KeepPlayModesFresh(App& app)
{
	bool running = app.runner.running;
	bool finished = g_play.wasRunning && !running;
	g_play.wasRunning = running;
	if (!app.attached) return;
	if (g_play.forProject != PathUtf8(app.project) || finished || g_play.state == 0) StartPlayModesScan(app);
}

static const json* PlayEntry(const std::string& mode, const std::string& config)
{
	if (g_play.state != 2) return nullptr;
	for (auto& e : Arr(g_play.result, "modes"))
		if (Str(e, "mode") == mode && Str(e, "config") == config) return &e;
	return nullptr;
}

static const char* PlayModeName(const std::string& mode)
{
	return mode == "pie" ? "PIE (에디터에서 플레이)" : mode == "package" ? "패키지 게임" : "독립형 게임";
}

static std::string PlayModeShort(const std::string& mode, const std::string& config)
{
	std::string m = mode == "pie" ? "PIE" : mode == "package" ? "패키지" : "독립형";
	return m + " · " + config;
}

// Why an entry cannot start, in the window's words.
static std::string PlayReasonText(const json& e)
{
	std::string r = Str(e, "reason"), config = Str(e, "config");
	if (r == "engine") return config + "는 소스로 빌드한 엔진에서만 됩니다. 런처로 설치한 엔진에는 Development와 DebugGame만 있습니다.";
	if (r == "blueprint-only") return "블루프린트 전용 프로젝트라 디버그할 C++ 코드가 없습니다. Development를 쓰세요.";
	if (r == "editor-open") return Fmt("이 프로젝트를 연 에디터가 이미 실행 중입니다(pid %lld). 그 에디터에서 Play를 누르세요.", Num(e, "editorPid"));
	if (r == "not-packaged") return config + " 패키지가 아직 없습니다. 패키지 빌드를 먼저 실행합니다.";
	return r;
}

// Whether the game reaches DwoStateMonitor, in the window's words ("" when it does).
static std::string PlayMonitorText(const json& e)
{
	std::string s = Str(e, "stateMonitor");
	if (s == "none") return "DwoStateMonitor가 설치되지 않아 상태를 보내지 않습니다.";
	if (s == "editor-only") return "DwoStateMonitor가 에디터·PIE 전용으로 설치되어 있어, 패키지 게임은 상태를 보내지 않습니다.";
	if (s == "not-declared") return "블루프린트 전용 프로젝트의 패키지는 .uproject의 Plugins에 DwoStateMonitor가 있어야 들어갑니다.";
	if (s == "stale") return "이 패키지는 DwoStateMonitor를 설치하기 전에 만들어져 들어 있지 않을 수 있습니다. 다시 패키징하세요.";
	return "";
}

// The command the main button runs for the chosen entry ("" when it cannot start), and its label.
static std::string PlayCommandFor(const json& e, std::string* label)
{
	std::string mode = Str(e, "mode"), config = Str(e, "config");
	bool available = e.value("available", false);
	if (!available)
	{
		if (Str(e, "reason") == "not-packaged")
		{
			if (label) *label = "패키지 빌드";
			return "package" + (config == "Development" ? std::string() : " --config " + config);
		}
		if (label) *label = "실행할 수 없음";
		return "";
	}
	if (e.value("needsBuild", false))
	{
		if (label) *label = "컴파일 후 실행";
		return "play --mode " + mode + " --config " + config + " --build";
	}
	if (label) *label = "게임 실행";
	return "play --mode " + mode + " --config " + config;
}

static void RunPlay(App& app)
{
	const json* e = PlayEntry(app.playMode, app.playConfig);
	std::string cmd = e ? PlayCommandFor(*e, nullptr) : "play --mode " + app.playMode + " --config " + app.playConfig;
	if (cmd.empty()) return;
	app.Run(cmd);
	if (cmd.rfind("play", 0) == 0) app.requestActivity = Activity::Live;
}

// The launch menu: every mode and configuration with whether it can start and whether it reaches DwoStateMonitor.
static void PlayModesPopup(App& app)
{
	if (!ImGui::BeginPopup("play_modes")) return;
	TextBold("실행 방식");
	ImGui::SameLine();
	if (g_play.state == 1) { ImGui::SameLine(); TextDim("확인 중..."); }
	else if (ImGui::SmallButton("다시 확인")) StartPlayModesScan(app);
	if (g_play.state == 3)
	{
		TextColored(col::Fail, "실행 방식을 확인하지 못했습니다.");
		TextDim(g_play.error.substr(0, 600));
	}
	ImGui::Separator();
	const char* modes[] = { "standalone", "pie", "package" };
	const char* help[] = {
		"에디터 실행 파일로 게임만 띄웁니다(-game). 에디터 창은 열리지 않습니다.",
		"에디터가 프로젝트를 열고 준비되면 Play를 자동으로 누릅니다. 이번 실행에만 Python 플러그인을 켭니다(프로젝트 파일은 그대로).",
		"패키징한 게임을 실행합니다. Shipping은 -StateMonitorLive=1을 붙여 실행합니다." };
	for (int m = 0; m < 3; ++m)
	{
		ImGui::PushID(m);
		ImGui::Spacing();
		TextBold(PlayModeName(modes[m]));
		ImGui::PushTextWrapPos(ImGui::GetCursorPosX() + S(460));
		TextDim(help[m]);
		ImGui::PopTextWrapPos();
		const char* configs[] = { "Development", "DebugGame", m == 2 ? "Shipping" : "Debug" };
		for (const char* c : configs)
		{
			const json* e = PlayEntry(modes[m], c);
			bool chosen = app.playMode == modes[m] && app.playConfig == c;
			std::string status = !e ? (g_play.state == 1 ? "확인 중" : "")
			                   : !e->value("available", false) ? (Str(*e, "reason") == "not-packaged" ? "패키지 없음" : "사용 불가")
			                   : e->value("needsBuild", false) ? "컴파일 필요" : "준비됨";
			bool unusable = e && !e->value("available", false) && Str(*e, "reason") != "not-packaged";
			ImGui::Indent(S(12));
			ImGui::BeginDisabled(unusable);
			if (ImGui::Selectable(Fmt("%s %s##%s", chosen ? ICON_OK : "   ", c, c).c_str(), chosen, ImGuiSelectableFlags_DontClosePopups, ImVec2(S(460), 0)))
			{
				app.playMode = modes[m];
				app.playConfig = c;
				app.SaveProjectSettings();
			}
			ImGui::EndDisabled();
			if (e)
			{
				std::string tip = Str(*e, "reason").empty() ? "" : PlayReasonText(*e);
				if (e->value("needsBuild", false)) tip = Str(*e, "target") + "를 " + c + "로 아직 컴파일하지 않았습니다. 실행하면 먼저 컴파일합니다(몇 분 걸릴 수 있음).";
				if (!Str(*e, "exe").empty()) tip += (tip.empty() ? "" : "\n") + Str(*e, "exe");
				if (!tip.empty()) Tooltip(tip.c_str());
			}
			ImGui::SameLine(S(320));
			ImU32 sc = status == "준비됨" ? col::Pass : status == "사용 불가" ? col::Dim : col::Warn;
			TextColored(sc, status.c_str());
			if (e && e->value("available", false) || (e && Str(*e, "reason") == "not-packaged"))
			{
				std::string sm = PlayMonitorText(*e);
				ImGui::SameLine(S(410));
				if (sm.empty()) { TextColored(col::Pass, ICON_EYE); Tooltip("실행 중 관찰(DwoStateMonitor)이 연결됩니다."); }
				else { TextColored(col::Warn, ICON_WARNING); Tooltip(sm.c_str()); }
			}
			ImGui::Unindent(S(12));
		}
		ImGui::PopID();
	}
	// what to do about the chosen entry
	if (const json* e = PlayEntry(app.playMode, app.playConfig))
	{
		std::string sm = PlayMonitorText(*e);
		if (!sm.empty())
		{
			ImGui::Separator();
			ImGui::PushTextWrapPos(ImGui::GetCursorPosX() + S(460));
			TextColored(col::Warn, (std::string(ICON_WARNING) + "  " + sm).c_str());
			ImGui::PopTextWrapPos();
			std::string s = Str(*e, "stateMonitor"), config = Str(*e, "config");
			ImGui::BeginDisabled(app.runner.running);
			if (s == "none" && ImGui::Button("DwoLens 설치 (실행 중 관찰 포함)")) app.Run("tool install lens");
			if (s == "editor-only" && ImGui::Button("패키지 게임에도 포함하도록 설치")) app.Run("tool install lens --runtime");
			if (s == "editor-only" || s == "stale")
			{
				if (s == "editor-only") ImGui::SameLine();
				if (ImGui::Button(("패키지 빌드 (" + config + ")").c_str())) app.Run("package" + (config == "Development" ? std::string() : " --config " + config));
				if (s == "editor-only") Tooltip("설치를 바꾼 뒤 다시 패키징해야 게임에 들어갑니다.");
			}
			ImGui::EndDisabled();
		}
	}
	ImGui::EndPopup();
}

// The 게임 실행 button with its launch menu: runs the chosen mode, the arrow opens the menu.
static void PlayButton(App& app, bool primary)
{
	KeepPlayModesFresh(app);
	ImGui::PushID(primary ? "play_guide" : "play_bar");
	const json* e = PlayEntry(app.playMode, app.playConfig);
	std::string label = "게임 실행";
	std::string cmd = e ? PlayCommandFor(*e, &label) : "play --mode " + app.playMode + " --config " + app.playConfig;
	// the toolbar has little room: the mode only, unless the button does something else than starting the game
	std::string text = primary || label != "게임 실행"
	                 ? std::string(primary ? ICON_PLAY : ICON_GAME) + "  " + label + " · " + PlayModeShort(app.playMode, app.playConfig)
	                 : std::string(ICON_GAME) + "  " + PlayModeShort(app.playMode, app.playConfig);
	ImGui::BeginDisabled(!app.attached || cmd.empty());
	bool clicked = primary ? PrimaryButton(text.c_str()) : ImGui::Button(text.c_str());
	ImGui::EndDisabled();
	if (clicked) RunPlay(app);
	std::string tip = std::string(PlayModeName(app.playMode)) + ", " + app.playConfig + ".";
	if (e && !Str(*e, "reason").empty()) tip += "\n" + PlayReasonText(*e);
	if (e && !PlayMonitorText(*e).empty()) tip += "\n" + PlayMonitorText(*e);
	if (!cmd.empty()) tip += "\n명령: __dwookit.bat " + cmd;
	Tooltip(tip.c_str());
	ImGui::SameLine(0, S(2));
	if (ImGui::Button(ICON_DOWN)) { StartPlayModesScan(app); ImGui::OpenPopup("play_modes"); }
	if (g_openPlayModes && g_play.state == 2 && primary) { g_openPlayModes = false; ImGui::OpenPopup("play_modes"); }
	Tooltip("실행 방식 고르기 (독립형, PIE, 패키지 · Development, DebugGame ...)");
	// under the arrow, kept inside the window
	ImVec2 below(ImGui::GetItemRectMax().x, ImGui::GetItemRectMax().y + S(4));
	ImGui::SetNextWindowPos(below, ImGuiCond_Appearing, ImVec2(below.x - S(500) < ImGui::GetMainViewport()->Pos.x ? 0.0f : 1.0f, 0.0f));
	PlayModesPopup(app);
	ImGui::PopID();
}
