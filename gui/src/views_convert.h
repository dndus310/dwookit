// DwoConvert's screen: every exported Blueprint with how much of it can move to C++ and where its migration stands,
// and the steps for the selected one. It reads dwookit's result files only:
//   __dwookit/blueprints/export.json      the exported Blueprints (package paths), written by bp export
//   __dwookit/convert/coverage.json       per Blueprint: nodes, nodes that can move, what stays (convert_native.py coverage)
//   __dwookit/native/<name>.native.json   generated C++ (class, module, coverage); .rebase.json, .restored.json,
//                                          .behaviour.json/.md: rebase, restore and the behaviour check
// The steps run dwookit commands (convert plan|generate|rebase|verify|restore, compile) in the window's runner.
#pragma once

#include "app.h"

namespace convertview
{
struct Row
{
	std::string name, package, kind, cls, module, state, verdict, error;
	int nodes = 0, migrated = 0;
	std::vector<std::string> stays;
	bool generated = false;
};

struct State
{
	fs::path project;
	double scannedAt = -100;
	bool wasRunning = false;
	std::vector<Row> rows;
	std::string selected;
	char filter[128] = {};
	int show = 0;   // 0 all, 1 can move, 2 in progress (generated or rebased)
	bool exported = false;
};

static State& St()
{
	static State s;
	return s;
}

static bool Installed(const App& app)
{
	std::error_code ec;
	return fs::exists(app.project / "Plugins" / "__DwoConvert" / "DwoConvert.uplugin", ec);
}

static fs::path NativeDir(const App& app) { return app.project / "__dwookit" / "native"; }

// state of one Blueprint from its result files: 분석만 | C++ 생성됨 | 전환됨 | 전환 실패 | 미리 확인 통과 | 되돌림
static void ReadState(const fs::path& dir, Row& r)
{
	std::error_code ec;
	json map = ReadJson(dir / (r.name + ".native.json")).value_or(json());
	if (!map.is_object()) { r.state = "분석만"; return; }
	r.generated = true;
	r.cls = Str(map, "class");
	r.module = Str(map, "module");
	r.kind = Str(map, "kind", r.kind);
	if (r.package.empty()) r.package = Str(map, "package");
	const json& cov = Obj(map, "coverage");
	if (cov.contains("nodes")) { r.nodes = (int)Num(cov, "nodes"); r.migrated = (int)Num(cov, "migrated"); }
	if (fs::exists(dir / (r.name + ".restored.json"), ec)) { r.state = "되돌림"; return; }
	json rb = ReadJson(dir / (r.name + ".rebase.json")).value_or(json());
	if (!rb.is_object()) { r.state = "C++ 생성됨"; return; }
	if (Num(rb, "saved")) r.state = "전환됨";
	else if (Num(rb, "dryRun") && Num(rb, "ok")) r.state = "미리 확인 통과";
	else r.state = "전환 실패";
	json be = ReadJson(dir / (r.name + ".behaviour.json")).value_or(json());
	if (r.state == "전환됨" && be.is_object()) r.verdict = Str(be, "verdict");
}

static void Scan(App& app, bool force)
{
	State& s = St();
	bool running = app.runner.running;
	bool finished = s.wasRunning && !running;
	s.wasRunning = running;
	if (!force && !finished && s.project == app.project && ImGui::GetTime() - s.scannedAt < 5.0) return;
	s.scannedAt = ImGui::GetTime();
	s.project = app.project;
	s.rows.clear();
	fs::path forge = app.project / "__dwookit";
	json exp = ReadJson(forge / "blueprints" / "export.json").value_or(json());
	json cov = ReadJson(forge / "convert" / "coverage.json").value_or(json());
	const json& covBps = Obj(cov, "blueprints");
	s.exported = exp.is_object();
	std::map<std::string, Row> byName;
	for (auto& e : Arr(exp, "exported"))
	{
		Row r;
		r.name = Str(e, "name");
		r.package = Str(e, "package");
		if (!r.name.empty()) byName[r.name] = r;
	}
	// Blueprints with generated C++ but no longer in the export still show up
	std::error_code ec;
	if (fs::is_directory(NativeDir(app), ec))
		for (auto& f : fs::directory_iterator(NativeDir(app), ec))
		{
			std::string fn = PathUtf8(f.path().filename());
			const std::string suffix = ".native.json";
			if (fn.size() > suffix.size() && fn.compare(fn.size() - suffix.size(), suffix.size(), suffix) == 0)
			{
				std::string name = fn.substr(0, fn.size() - suffix.size());
				if (!byName.count(name)) { Row r; r.name = name; byName[name] = r; }
			}
		}
	for (auto& [name, r] : byName)
	{
		const json& c = Obj(covBps, name.c_str());
		if (c.contains("error")) r.error = Str(c, "error");
		r.nodes = (int)Num(c, "nodes");
		r.migrated = (int)Num(c, "migrated");
		for (auto& st : Arr(c, "stays"))
			r.stays.push_back(st.is_string() ? st.get<std::string>() : Str(st, "reason", st.dump()));
		ReadState(NativeDir(app), r);
		// a rebased Blueprint cannot be measured again (coverage says so); its generated C++ map has the numbers
		if (r.generated && r.state != "분석만") r.error.clear();
		s.rows.push_back(r);
	}
	// what is under way first, then what can move most
	auto rank = [](const Row& r) { return r.state == "분석만" ? 0 : 1; };
	std::stable_sort(s.rows.begin(), s.rows.end(), [&](const Row& a, const Row& b)
	{
		if (rank(a) != rank(b)) return rank(a) > rank(b);
		if (a.migrated != b.migrated) return a.migrated > b.migrated;
		return a.name < b.name;
	});
}

static ImU32 StateColor(const Row& r)
{
	if (r.state == "전환됨") return r.verdict == "same" ? col::Pass : r.verdict.empty() ? col::Info : col::Warn;
	if (r.state == "전환 실패") return col::Fail;
	if (r.state == "C++ 생성됨" || r.state == "미리 확인 통과") return col::Info;
	return col::Muted;
}

static std::string StateText(const Row& r)
{
	if (r.state == "전환됨" && !r.verdict.empty()) return r.verdict == "same" ? "전환됨 · 동작 같음" : "전환됨 · 동작 다름";
	return r.state;
}

static const Row* Selected()
{
	State& s = St();
	for (auto& r : s.rows)
		if (r.name == s.selected) return &r;
	return nullptr;
}

static bool NeedsInstall(App& app)
{
	if (!app.hasUProject)
	{
		if (EmptyState(ICON_FOLDER, "프로젝트가 없습니다", ".uproject가 있는 폴더를 열면 블루프린트를 C++로 옮길 수 있습니다.", "프로젝트 열기..."))
		{
			fs::path p;
			if (PickOpen(g_hwnd, true, L".uproject가 있는 프로젝트 폴더 선택", p)) app.SetProject(p);
		}
		return true;
	}
	if (!Installed(app))
	{
		if (EmptyState(ICON_CODE, "DwoConvert가 설치되지 않았습니다",
		               "블루프린트의 노드를 C++ 부모 클래스로 옮기고, 블루프린트를 그 클래스를 상속하게 바꾼 뒤 전후 동작을 비교합니다. "
		               "프로젝트를 바꾸는 도구입니다(블루프린트는 백업 후 저장, Source/<모듈>/DwoNative, Build.cs. 블루프린트 전용 프로젝트에는 C++ 모듈과 .uproject 모듈 항목을 만듦). 블루프린트 목록은 DwoLens의 내보내기를 씁니다.",
		               app.attached ? "설치" : nullptr) && !app.runner.running)
			app.Run("tool install convert");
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
	SectionHeader("보기");
	static const char* const shows[] = { "전체", "옮길 수 있음", "진행 중" };
	Segmented("##convshow", shows, 3, s.show);
	ImGui::Spacing();
	SearchBox("##convfilter", s.filter, sizeof(s.filter), ICON_SEARCH "  블루프린트 검색", -FLT_MIN);
	ImGui::Spacing();
	int total = (int)s.rows.size(), movable = 0, generated = 0, rebased = 0, same = 0;
	for (auto& r : s.rows)
	{
		movable += r.migrated > 0;
		generated += r.generated;
		rebased += r.state == "전환됨";
		same += r.verdict == "same";
	}
	SectionHeader("요약");
	KeyValue("블루프린트", std::to_string(total), 110);
	KeyValue("옮길 노드 있음", std::to_string(movable), 110);
	KeyValue("C++ 생성", std::to_string(generated), 110);
	KeyValue("전환됨", Fmt("%d (동작 같음 %d)", rebased, same), 110);
	ImGui::Spacing();
	SectionHeader("목록 새로 고침");
	bool idle = !app.runner.running;
	ImGui::BeginDisabled(!idle || !app.attached || !Installed(app));
	if (ImGui::Button((std::string(ICON_REFRESH) + "  블루프린트 다시 분석").c_str(), ImVec2(-FLT_MIN, 0))) app.Run("bp export --all");
	ImGui::EndDisabled();
	Tooltip("DwoLens가 추적하는 블루프린트를 모두 다시 내보내고, 블루프린트마다 C++로 옮길 수 있는 노드를 다시 셉니다 (명령: bp export --all). 에디터는 닫아 두세요.");
	ImGui::BeginDisabled(!idle || !app.attached);
	if (ImGui::Button((std::string(ICON_PLAY) + "  C++ 컴파일").c_str(), ImVec2(-FLT_MIN, 0))) app.Run("compile");
	ImGui::EndDisabled();
	Tooltip("생성한 C++를 빌드합니다 (명령: compile). 전환하기 전에 필요합니다. 에디터가 열려 있으면 Live Coding과 충돌하므로 닫으세요.");
}

// ---------------------------------------------------------------------------- main

static void DrawMain(App& app)
{
	State& s = St();
	ViewHeader(ICON_CODE, "DwoConvert", "블루프린트 → C++ 전환과 전후 동작 비교");
	if (NeedsInstall(app)) return;
	Scan(app, false);
	if (!s.exported)
	{
		if (EmptyState(ICON_SEARCH, "블루프린트를 아직 분석하지 않았습니다",
		               "DwoLens로 블루프린트를 내보내면 블루프린트마다 C++로 옮길 수 있는 노드와 블루프린트에 남는 것을 셉니다.",
		               "블루프린트 분석") && !app.runner.running)
			app.Run("bp export --all");
		return;
	}
	ImGui::PushTextWrapPos(0);
	TextDim("블루프린트를 고르면 오른쪽에 단계가 나옵니다: C++ 생성 → 컴파일 → 전환(블루프린트를 백업한 뒤 C++ 클래스를 상속하게 저장) → 동작 비교. "
	        "되돌리기는 백업을 다시 씁니다. 전환과 동작 비교는 에디터를 닫고 실행하세요.");
	ImGui::PopTextWrapPos();
	ImGui::Spacing();
	if (ImGui::BeginTable("convert", 5, kTable | ImGuiTableFlags_ScrollY | ImGuiTableFlags_Resizable, ImVec2(0, 0)))
	{
		ImGui::TableSetupScrollFreeze(0, 1);
		ImGui::TableSetupColumn("블루프린트", ImGuiTableColumnFlags_WidthStretch, 2.2f);
		ImGui::TableSetupColumn("옮길 노드", ImGuiTableColumnFlags_WidthFixed, S(110));
		ImGui::TableSetupColumn("상태", ImGuiTableColumnFlags_WidthFixed, S(150));
		ImGui::TableSetupColumn("C++ 클래스", ImGuiTableColumnFlags_WidthStretch, 1.2f);
		ImGui::TableSetupColumn("남는 것", ImGuiTableColumnFlags_WidthStretch, 1.6f);
		ImGui::TableHeadersRow();
		for (auto& r : s.rows)
		{
			if (s.show == 1 && r.migrated == 0) continue;
			if (s.show == 2 && !r.generated) continue;
			if (s.filter[0] && !ContainsNoCase(r.name, s.filter) && !ContainsNoCase(r.package, s.filter)) continue;
			ImGui::TableNextRow();
			ImGui::TableNextColumn();
			ImGui::PushID(r.name.c_str());
			if (ImGui::Selectable(r.name.c_str(), s.selected == r.name, ImGuiSelectableFlags_SpanAllColumns)) s.selected = r.name;
			Tooltip(r.package.c_str());
			ImGui::PopID();
			ImGui::TableNextColumn();
			if (!r.error.empty()) TextDim("-");
			else if (r.nodes == 0) TextDim("노드 없음");
			else ImGui::TextUnformatted(Fmt("%d / %d", r.migrated, r.nodes).c_str());
			ImGui::TableNextColumn();
			StatusDot(StateColor(r));
			ImGui::SameLine();
			ImGui::TextUnformatted(StateText(r).c_str());
			ImGui::TableNextColumn();
			TextDim(r.cls);
			ImGui::TableNextColumn();
			std::string stays = !r.error.empty() ? r.error : r.stays.empty() ? "" : r.stays.front() + (r.stays.size() > 1 ? Fmt(" 외 %d", (int)r.stays.size() - 1) : "");
			TextDim(stays);
			if (!stays.empty() && ImGui::IsItemHovered()) Tooltip(stays.c_str());
		}
		ImGui::EndTable();
	}
}

// ---------------------------------------------------------------------------- inspector

static void FileLink(const char* label, const fs::path& p)
{
	std::error_code ec;
	if (!fs::exists(p, ec)) return;
	if (ImGui::Selectable((std::string(ICON_PAGE) + "  " + label).c_str())) OpenWithShell(p);
	Tooltip(PathUtf8(p).c_str());
}

static void Step(App& app, const char* label, const std::string& command, const char* tip, bool enabled, bool primary = false)
{
	ImGui::BeginDisabled(!enabled || app.runner.running);
	bool clicked = primary ? PrimaryButton(label, ImVec2(-FLT_MIN, 0)) : ImGui::Button(label, ImVec2(-FLT_MIN, 0));
	ImGui::EndDisabled();
	Tooltip((std::string(tip) + "\n명령: convert " + command).c_str());
	if (clicked) app.Run("convert " + command);
}

static void DrawInspector(App& app)
{
	if (!app.hasUProject || !Installed(app)) return;
	const Row* r = Selected();
	if (!r) { TextDim("가운데 목록에서 블루프린트를 고르세요."); return; }
	const std::string bp = r->package;
	SectionHeader(r->name.c_str());
	KeyValue("경로", r->package, 80);
	KeyValue("상태", StateText(*r), 80);
	if (r->nodes) KeyValue("옮길 노드", Fmt("%d / %d", r->migrated, r->nodes), 80);
	if (!r->cls.empty()) KeyValue("C++ 클래스", r->cls + (r->module.empty() ? "" : "  (" + r->module + " 모듈)"), 80);
	if (!r->error.empty())
	{
		ImGui::PushTextWrapPos(0);
		TextColored(col::Warn, r->error.c_str());
		ImGui::PopTextWrapPos();
	}
	ImGui::Spacing();
	SectionHeader("단계");
	bool known = !bp.empty();
	bool rebased = r->state == "전환됨";
	Step(app, "옮길 것 보기", "plan " + bp, "옮길 노드와 블루프린트에 남는 것, 그 이유를 실행 로그에 보여 줍니다. 아무것도 바꾸지 않습니다.", known);
	Step(app, "C++ 생성", "generate " + bp, "C++ 부모 클래스를 Source/<모듈>/DwoNative에 만들고, 필요하면 Build.cs에 모듈을 더합니다. 블루프린트는 그대로입니다.",
	     known && !rebased, r->state == "분석만" && r->migrated > 0);
	ImGui::BeginDisabled(app.runner.running || !r->generated || rebased);
	if (ImGui::Button("컴파일 후 전환", ImVec2(-FLT_MIN, 0)))
	{
		app.Run("compile");
		app.Run("convert rebase " + bp);
		app.Run("convert verify " + bp);
	}
	ImGui::EndDisabled();
	Tooltip("C++를 빌드하고, 블루프린트를 백업한 뒤 생성한 클래스를 상속하게 저장하고(값이 바뀌면 저장하지 않음), 전후 동작을 비교합니다.\n명령: compile, convert rebase, convert verify. 에디터를 닫고 실행하세요.");
	Step(app, "미리 확인 (저장 안 함)", "rebase " + bp + " --dry-run", "전환을 해 보고 값이 그대로인지만 확인합니다. 블루프린트는 저장하지 않습니다.", r->generated && !rebased);
	Step(app, "동작 비교", "verify " + bp + " --last", "전환 전 백업과 지금 블루프린트를 같은 조건으로 실행해 값과 이벤트를 비교합니다.", rebased);
	Step(app, "되돌리기", "restore " + bp, "전환 전 백업으로 블루프린트를 되돌립니다. 생성한 C++는 남습니다.", rebased || r->state == "전환 실패");
	ImGui::Spacing();
	if (!r->stays.empty())
	{
		SectionHeader(Fmt("블루프린트에 남는 것 (%d)", (int)r->stays.size()).c_str());
		ImGui::PushTextWrapPos(0);
		for (size_t i = 0; i < r->stays.size() && i < 30; ++i) TextDim("· " + r->stays[i]);
		ImGui::PopTextWrapPos();
	}
	SectionHeader("결과 파일");
	fs::path dir = NativeDir(app);
	std::error_code ec;
	if (!r->module.empty()) FileLink("C++ 생성 보고서", app.project / "Source" / fs::u8path(r->module) / "DwoNative" / fs::u8path(r->name) / fs::u8path(r->name + ".native.md"));
	FileLink("전환 결과 (값 비교)", dir / fs::u8path(r->name + ".rebase.json"));
	FileLink("동작 비교 보고서", dir / fs::u8path(r->name + ".behaviour.md"));
	FileLink("마지막 작업 기록", app.project / "__dwookit" / "data" / "editor-task.result.json");
}
} // namespace convertview
