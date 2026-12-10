// DwoAssist's screen: Blueprint Assist graph checks and formats, from the reports the DwoAssist plugin writes:
//   __dwookit/data/assist/<check|format>-<time>.json (dwookit.assist/1: per graph blueprint, graph, status, nodes,
//   moved, maxMove) and .md, latest-<mode>.json
// The runs go through 'assist check|format [paths]' (the editor opens, runs DwoAssist.Check|Format, closes); inside
// the editor the same runs are on the dwookit menu.
#pragma once

#include "app.h"

namespace assistview
{
struct Graph
{
	std::string blueprint, graph, status;
	int nodes = 0, moved = 0, maxMove = 0;
};

struct Report
{
	fs::path path;
	std::string name, mode, finished;
	int graphs = 0, notFormatted = 0, errors = 0, skipped = 0;
	std::vector<Graph> rows;
};

struct State
{
	fs::path project;
	double scannedAt = -100;
	bool wasRunning = false;
	std::vector<Report> reports;   // newest first
	int current = 0;
	int show = 0;                  // 0 all, 1 needs attention, 2 skipped
	int selected = -1;
	char scope[256] = "/Game";
	char filter[128] = {};
	bool confirmFormat = false;
	std::string formatPaths;
};

static State& St()
{
	static State s;
	return s;
}

static bool Installed(const App& app)
{
	std::error_code ec;
	return fs::exists(app.project / "Plugins" / "__DwoAssist" / "DwoAssist.uplugin", ec);
}

static fs::path Dir(const App& app) { return app.project / "__dwookit" / "data" / "assist"; }

static std::string Short(const std::string& objectPath)
{
	return objectPath.substr(0, objectPath.find('.'));
}

static bool NeedsWork(const Graph& g) { return (g.status == "checked" && g.moved >= 1) || g.status == "no-handler" || g.status == "timeout"; }

static void Scan(App& app, bool force)
{
	State& s = St();
	bool running = app.runner.running;
	bool finished = s.wasRunning && !running;
	s.wasRunning = running;
	if (!force && !finished && s.project == app.project && ImGui::GetTime() - s.scannedAt < 5.0) return;
	bool newProject = s.project != app.project;
	s.scannedAt = ImGui::GetTime();
	s.project = app.project;
	std::string keep = s.current < (int)s.reports.size() ? s.reports[s.current].name : "";
	s.reports.clear();
	std::error_code ec;
	if (fs::is_directory(Dir(app), ec))
		for (auto& e : fs::directory_iterator(Dir(app), ec))
		{
			std::string n = PathUtf8(e.path().filename());
			if (e.path().extension() != ".json" || n.rfind("latest-", 0) == 0) continue;
			json j = ReadJson(e.path()).value_or(json());
			if (Str(j, "schema") != "dwookit.assist/1") continue;
			Report r;
			r.path = e.path();
			r.name = PathUtf8(e.path().stem());
			r.mode = Str(j, "mode");
			r.finished = Str(j, "finishedUtc");
			r.graphs = (int)Num(j, "graphs");
			r.notFormatted = (int)Num(j, "notFormatted");
			r.errors = (int)Num(j, "errors");
			for (auto& g : Arr(j, "results"))
			{
				Graph x;
				x.blueprint = Str(g, "blueprint");
				x.graph = Str(g, "graph");
				x.status = Str(g, "status");
				x.nodes = (int)Num(g, "nodes");
				x.moved = (int)Num(g, "moved");
				x.maxMove = (int)Num(g, "maxMove");
				r.skipped += x.status.rfind("skipped", 0) == 0;
				r.rows.push_back(x);
			}
			// what needs work first, skipped Blueprints last
			auto rank = [](const Graph& g) { return NeedsWork(g) ? 0 : g.status.rfind("skipped", 0) == 0 ? 2 : 1; };
			std::stable_sort(r.rows.begin(), r.rows.end(), [&](const Graph& a, const Graph& b) { return rank(a) < rank(b); });
			s.reports.push_back(r);
		}
	// names are <mode>-<yyyymmdd-hhmmss>: newest first by the time part
	std::sort(s.reports.begin(), s.reports.end(), [](const Report& a, const Report& b)
	{
		return a.name.substr(a.name.find('-') + 1) > b.name.substr(b.name.find('-') + 1);
	});
	s.current = 0;
	if (!finished && !newProject)
		for (int i = 0; i < (int)s.reports.size(); ++i)
			if (s.reports[i].name == keep) s.current = i;
	if (finished || newProject) s.selected = -1;
}

static const char* StatusText(const Graph& g)
{
	if (g.status == "checked") return g.moved >= 1 ? "정리 안 됨" : "정리됨";
	if (g.status == "formatted") return g.moved >= 1 ? "정리함" : "이미 정리됨";
	if (g.status == "skipped-interface") return "건너뜀 (인터페이스)";
	if (g.status == "skipped-data-only") return "건너뜀 (데이터 전용)";
	if (g.status.rfind("skipped", 0) == 0) return "건너뜀";
	if (g.status == "no-handler") return "오류: 그래프를 열지 못함";
	if (g.status == "timeout") return "오류: 시간 초과";
	return g.status.c_str();
}

static ImU32 StatusColor(const Graph& g)
{
	if (g.status == "no-handler" || g.status == "timeout") return col::Fail;
	if (g.status == "checked") return g.moved >= 1 ? col::Warn : col::Pass;
	if (g.status == "formatted") return g.moved >= 1 ? col::Info : col::Pass;
	return col::Muted;
}

static void RunCheck(App& app, const std::string& paths) { app.Run("assist check " + paths); St().scannedAt = -100; }

static void AskFormat(const std::string& paths)
{
	St().formatPaths = paths;
	St().confirmFormat = true;
}

static std::string ScopeArg()
{
	std::string scope = St().scope;
	scope.erase(0, scope.find_first_not_of(" \t"));
	while (!scope.empty() && (scope.back() == ' ' || scope.back() == '\t')) scope.pop_back();
	return scope.empty() ? "/Game" : scope;
}

static bool NeedsInstall(App& app)
{
	if (!app.hasUProject)
	{
		if (EmptyState(ICON_FOLDER, "프로젝트가 없습니다", ".uproject가 있는 폴더를 열면 블루프린트 그래프를 정리하고 검사할 수 있습니다.", "프로젝트 열기..."))
		{
			fs::path p;
			if (PickOpen(g_hwnd, true, L".uproject가 있는 프로젝트 폴더 선택", p)) app.SetProject(p);
		}
		return true;
	}
	if (!Installed(app))
	{
		bool clicked = EmptyState(ICON_GRAPH, "DwoAssist가 설치되지 않았습니다",
		                          "가지고 계신 Blueprint Assist(Fab 플러그인)로 블루프린트 그래프를 정리하고, 정리 안 된 그래프를 찾습니다. "
		                          "설치할 때 Blueprint Assist 폴더를 고릅니다(프로젝트나 엔진에 이미 있으면 그것을 씀). 정리는 블루프린트를 저장합니다.",
		                          app.attached ? "설치..." : nullptr);
		if (clicked && !app.runner.running)
		{
			fs::path p;
			if (PickOpen(g_hwnd, true, L"Blueprint Assist 폴더 (BlueprintAssist.uplugin이 있는 곳)", p)) app.Run("tool install assist --from \"" + PathUtf8(p) + "\"");
		}
		if (!app.attached) TextDim("먼저 런처에서 프로젝트를 연결하세요.");
		return true;
	}
	return false;
}

// ---------------------------------------------------------------------------- nav

static void DrawNav(App& app)
{
	State& s = St();
	Scan(app, false);
	bool idle = !app.runner.running;
	bool ready = app.hasUProject && Installed(app) && app.attached;
	SectionHeader("실행");
	TextDim("대상 (콘텐츠 경로, 여러 개는 띄어 씀)");
	ImGui::SetNextItemWidth(-FLT_MIN);
	ImGui::InputText("##scope", s.scope, sizeof(s.scope));
	Tooltip("/Game 전체, /Game/폴더, /Game/폴더/BP_이름. 폴더는 그 아래 블루프린트를 모두 다룹니다.");
	ImGui::Spacing();
	ImGui::BeginDisabled(!idle || !ready);
	if (PrimaryButton((std::string(ICON_SEARCH) + "  정리 검사").c_str(), ImVec2(-FLT_MIN, 0))) RunCheck(app, ScopeArg());
	Tooltip("그래프마다 Blueprint Assist로 정리해 보고 노드가 움직이는지만 잰 뒤 되돌립니다. 아무것도 저장하지 않습니다.\n언리얼 에디터가 열렸다 닫힙니다. 이 프로젝트를 연 에디터는 닫아 두세요.\n명령: assist check <경로>");
	if (ImGui::Button((std::string(ICON_GRAPH) + "  그래프 정리...").c_str(), ImVec2(-FLT_MIN, 0))) AskFormat(ScopeArg());
	Tooltip("모든 이벤트 그래프·함수·매크로를 Blueprint Assist로 정리하고 블루프린트를 저장합니다 (프로젝트를 바꿈).\n명령: assist format <경로>");
	ImGui::EndDisabled();
	ImGui::Spacing();
	SectionHeader("기록", "__dwookit/data/assist");
	if (s.reports.empty()) TextDim("아직 실행 기록이 없습니다.");
	for (int i = 0; i < (int)s.reports.size() && i < 60; ++i)
	{
		const Report& r = s.reports[i];
		ImGui::PushID(i);
		StatusDot(r.errors ? col::Fail : r.notFormatted ? col::Warn : col::Pass);
		ImGui::SameLine();
		std::string when = r.name.substr(r.name.find('-') + 1);
		if (when.size() == 15) when = when.substr(0, 4) + "-" + when.substr(4, 2) + "-" + when.substr(6, 2) + " " + when.substr(9, 2) + ":" + when.substr(11, 2);
		std::string label = std::string(r.mode == "format" ? "정리 " : "검사 ") + when;
		if (ImGui::Selectable(label.c_str(), s.current == i)) { s.current = i; s.selected = -1; }
		ImGui::PopID();
	}
}

// ---------------------------------------------------------------------------- main

static void DrawMain(App& app)
{
	State& s = St();
	ViewHeader(ICON_GRAPH, "DwoAssist", "Blueprint Assist로 블루프린트 그래프 정리·검사");
	if (NeedsInstall(app)) return;
	Scan(app, false);
	if (s.reports.empty())
	{
		if (EmptyState(ICON_SEARCH, "아직 검사하지 않았습니다",
		               "정리 검사는 그래프마다 Blueprint Assist로 정리해 보고 노드가 움직이면 '정리 안 됨'으로 표시합니다. 아무것도 저장하지 않습니다. "
		               "언리얼 에디터가 열렸다 닫히므로 이 프로젝트를 연 에디터는 닫아 두세요.",
		               app.attached && !app.runner.running ? "전체 정리 검사" : nullptr))
			RunCheck(app, "/Game");
		return;
	}
	Report& r = s.reports[std::min(s.current, (int)s.reports.size() - 1)];
	SectionHeader((std::string(r.mode == "format" ? "정리" : "정리 검사") + " · " + r.name).c_str());
	ImGui::AlignTextToFramePadding();
	TextBold(Fmt("그래프 %d", r.graphs));
	ImGui::SameLine(0, S(16));
	if (r.mode == "check") { StatusDot(r.notFormatted ? col::Warn : col::Pass); ImGui::SameLine(); ImGui::TextUnformatted(Fmt("정리 안 됨 %d", r.notFormatted).c_str()); }
	else
	{
		int changed = 0;
		for (auto& g : r.rows) changed += g.status == "formatted" && g.moved >= 1;
		StatusDot(col::Info); ImGui::SameLine(); ImGui::TextUnformatted(Fmt("정리한 그래프 %d", changed).c_str());
	}
	ImGui::SameLine(0, S(16));
	StatusDot(r.errors ? col::Fail : col::Muted); ImGui::SameLine(); ImGui::TextUnformatted(Fmt("오류 %d", r.errors).c_str());
	ImGui::SameLine(0, S(16));
	TextDim(Fmt("건너뜀 %d", r.skipped));
	ImGui::SameLine(0, S(24));
	static const char* const shows[] = { "전체", "손볼 것", "건너뜀" };
	Segmented("##assistshow", shows, 3, s.show);
	ImGui::SameLine(0, S(12));
	SearchBox("##assistfilter", s.filter, sizeof(s.filter), ICON_SEARCH "  블루프린트 검색", S(220));
	ImGui::Spacing();
	if (ImGui::BeginTable("assist", 5, kTable | ImGuiTableFlags_ScrollY | ImGuiTableFlags_Resizable, ImVec2(0, 0)))
	{
		ImGui::TableSetupScrollFreeze(0, 1);
		ImGui::TableSetupColumn("블루프린트", ImGuiTableColumnFlags_WidthStretch, 2.0f);
		ImGui::TableSetupColumn("그래프", ImGuiTableColumnFlags_WidthStretch, 1.2f);
		ImGui::TableSetupColumn("상태", ImGuiTableColumnFlags_WidthFixed, S(170));
		ImGui::TableSetupColumn("움직인 노드", ImGuiTableColumnFlags_WidthFixed, S(100));
		ImGui::TableSetupColumn("최대 이동", ImGuiTableColumnFlags_WidthFixed, S(80));
		ImGui::TableHeadersRow();
		for (int i = 0; i < (int)r.rows.size(); ++i)
		{
			const Graph& g = r.rows[i];
			bool skipped = g.status.rfind("skipped", 0) == 0;
			if (s.show == 1 && !NeedsWork(g) && !(r.mode == "format" && g.status == "formatted" && g.moved >= 1)) continue;
			if (s.show == 2 && !skipped) continue;
			if (s.filter[0] && !ContainsNoCase(g.blueprint, s.filter) && !ContainsNoCase(g.graph, s.filter)) continue;
			ImGui::TableNextRow();
			ImGui::TableNextColumn();
			ImGui::PushID(i);
			std::string bp = Short(g.blueprint);
			std::string leaf = bp.substr(bp.rfind('/') + 1);
			if (ImGui::Selectable(leaf.c_str(), s.selected == i, ImGuiSelectableFlags_SpanAllColumns)) s.selected = i;
			Tooltip(bp.c_str());
			ImGui::PopID();
			ImGui::TableNextColumn();
			ImGui::TextUnformatted(g.graph.c_str());
			ImGui::TableNextColumn();
			StatusDot(StatusColor(g));
			ImGui::SameLine();
			ImGui::TextUnformatted(StatusText(g));
			ImGui::TableNextColumn();
			if (skipped) TextDim("-");
			else ImGui::TextUnformatted(Fmt("%d / %d", g.moved, g.nodes).c_str());
			ImGui::TableNextColumn();
			if (skipped) TextDim("-");
			else TextDim(Fmt("%d", g.maxMove));
		}
		ImGui::EndTable();
	}
}

// ---------------------------------------------------------------------------- inspector

static void DrawInspector(App& app)
{
	State& s = St();
	if (app.hasUProject && Installed(app) && !s.reports.empty())
	{
		Report& r = s.reports[std::min(s.current, (int)s.reports.size() - 1)];
		const Graph* g = s.selected >= 0 && s.selected < (int)r.rows.size() ? &r.rows[s.selected] : nullptr;
		bool idle = !app.runner.running && app.attached;
		if (!g) TextDim("가운데 목록에서 그래프를 고르세요.");
		else
		{
			std::string bp = Short(g->blueprint);
			SectionHeader(bp.substr(bp.rfind('/') + 1).c_str());
			KeyValue("경로", bp, 80);
			KeyValue("그래프", g->graph, 80);
			KeyValue("상태", StatusText(*g), 80);
			if (g->status.rfind("skipped", 0) != 0)
			{
				KeyValue("노드", Fmt("%d개 중 %d개 움직임", g->nodes, g->moved), 80);
				KeyValue("최대 이동", Fmt("%d", g->maxMove), 80);
			}
			ImGui::Spacing();
			ImGui::BeginDisabled(!idle);
			if (ImGui::Button("이 블루프린트 검사", ImVec2(-FLT_MIN, 0))) RunCheck(app, bp);
			Tooltip(("명령: assist check " + bp).c_str());
			if (ImGui::Button("이 블루프린트 정리...", ImVec2(-FLT_MIN, 0))) AskFormat(bp);
			Tooltip(("블루프린트를 저장합니다. 명령: assist format " + bp).c_str());
			ImGui::EndDisabled();
		}
		ImGui::Spacing();
		SectionHeader("결과 파일");
		fs::path md = r.path;
		md.replace_extension(".md");
		std::error_code ec;
		if (fs::exists(md, ec) && ImGui::Selectable((std::string(ICON_PAGE) + "  " + PathUtf8(md.filename())).c_str())) OpenWithShell(md);
		if (ImGui::Selectable((std::string(ICON_PAGE) + "  " + PathUtf8(r.path.filename())).c_str())) OpenWithShell(r.path);
		Tooltip("dwookit.assist/1: 그래프마다 blueprint, graph, status, nodes, moved, maxMove");
		if (ImGui::Selectable((std::string(ICON_FOLDER) + "  기록 폴더 열기").c_str())) OpenWithShell(Dir(app));
	}

	// format confirmation (it saves Blueprints)
	if (s.confirmFormat) { ImGui::OpenPopup("assist-format"); s.confirmFormat = false; }
	if (ImGui::BeginPopup("assist-format"))
	{
		TextBold("그래프 정리: " + s.formatPaths);
		ImGui::PushTextWrapPos(S(400));
		TextDim("Blueprint Assist로 그래프를 정리하고 바뀐 블루프린트를 저장합니다. 되돌리려면 버전 관리(git 등)를 쓰세요. "
		        "언리얼 에디터가 열렸다 닫히므로 이 프로젝트를 연 에디터는 닫아 두세요.");
		ImGui::PopTextWrapPos();
		ImGui::Spacing();
		if (PrimaryButton("정리하고 저장"))
		{
			app.Run("assist format " + s.formatPaths);
			s.scannedAt = -100;
			ImGui::CloseCurrentPopup();
		}
		ImGui::SameLine();
		if (ImGui::Button("취소")) ImGui::CloseCurrentPopup();
		ImGui::EndPopup();
	}
}
} // namespace assistview
