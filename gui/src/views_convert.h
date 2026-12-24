// DwoConvert's screen: every exported Blueprint with how much of it can move to C++ and where its migration stands,
// and the steps for the selected one. It reads dwookit's result files only:
//   __dwookit/blueprints/export.json      the exported Blueprints (package paths), written by bp export
//   __dwookit/convert/coverage.json       per Blueprint: nodes, nodes that can move, what stays (convert_native.py coverage)
//   __dwookit/native/<name>.native.json   generated C++ (class, module, coverage, header/source/report paths);
//                                          .rebase.json, .restored.json, .behaviour.json/.md: rebase, restore and the
//                                          behaviour check; .run.json/.md: the last "C++로 전환" (convert run)
// "C++로 전환" runs 'convert run' with the class settings (like an IDE's new-class dialog: class and file name, module,
// folder, Public/Private), read from 'convert options --json'. The single steps stay under "단계별 실행".
#pragma once

#include "app.h"

namespace convertview
{
struct Row
{
	std::string name, package, kind, cls, module, state, verdict, error, report, runSummary;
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
	// where generate put the report (recorded since the location is a choice); older ones: Source/<module>/DwoNative/<name>
	r.report = Str(map, "report");
	if (r.report.empty() && !r.module.empty()) r.report = "Source/" + r.module + "/DwoNative/" + r.name + "/" + r.name + ".native.md";
	json run = ReadJson(dir / fs::u8path(r.name + ".run.json")).value_or(json());
	if (run.is_object()) r.runSummary = Str(run, "summary");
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
		               "프로젝트를 바꾸는 도구입니다(블루프린트는 백업 후 저장, 고른 모듈 폴더(기본 Source/<모듈>/DwoNative)에 C++, Build.cs. 블루프린트 전용 프로젝트에는 C++ 모듈과 .uproject 모듈 항목을 만듦). 블루프린트 목록은 DwoLens의 내보내기를 씁니다.",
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
	TextDim("블루프린트를 고르고 오른쪽에서 클래스 이름과 위치를 정한 뒤 C++로 전환을 누르면, C++ 생성, 빌드, 전환(블루프린트를 백업한 뒤 C++ 클래스를 상속하게 저장), "
	        "전환 전후 동작 비교를 동작이 같아질 때까지 하고 결과를 알려 줍니다. 되돌리기는 백업을 다시 씁니다.");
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

// ------------------------------------------------- the class settings of the selected Blueprint (convert options --json)

struct Layout
{
	std::string forName, forProject;
	std::atomic<int> state{ 0 };   // 0 none, 1 reading, 2 read, 3 failed
	std::string error;
	json result;
	std::thread worker;
	bool applied = false;
	char cls[128] = {}, file[128] = {}, dir[260] = {};
	std::vector<std::string> modules;
	std::vector<bool> publicPrivate;
	int module = 0;
	bool split = false, fileEdited = false;
	bool rereadAfterRun = false;   // convert run saves the settings: read them again once it has finished
	std::string prefix, defaultClass;
	// the native parent when it is a project class not exported from its module: a class elsewhere cannot derive from it
	std::string parentModule, parentClass, parentApi, parentHeader;
	bool parentExported = true;
	~Layout() { if (worker.joinable()) worker.join(); }
};

static Layout& Lay()
{
	static Layout l;
	return l;
}

static void ReadLayout(App& app, const Row& r)
{
	Layout& l = Lay();
	if (l.state == 1) return;
	if (l.worker.joinable()) l.worker.join();
	l.forName = r.name;
	l.forProject = PathUtf8(app.project);
	l.applied = false;
	l.state = 1;
	std::wstring cmd = L"powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"" + (app.home / "tools" / "dwookit.ps1").wstring() +
	                   L"\" -Command convert -Project \"" + app.project.wstring() + L"\" options " + ToWide(r.package) + L" --json";
	fs::path dir = app.project;
	l.worker = std::thread([cmd, dir] {
		Layout& l = Lay();
		std::string out;
		DWORD code = 1;
		if (!CaptureOutput(cmd, dir, out, code)) { l.error = "dwookit.ps1을 실행할 수 없습니다."; l.state = 3; return; }
		size_t at = out.find('{');
		try { l.result = json::parse(out.substr(at == std::string::npos ? 0 : at)); l.state = 2; }
		catch (...) { l.error = ConsoleToUtf8(out); l.state = 3; }
	});
}

static std::string WithoutPrefix(const std::string& cls, const std::string& prefix)
{
	return cls.size() > 1 && !prefix.empty() && cls[0] == prefix[0] && isupper((unsigned char)cls[1]) ? cls.substr(1) : cls;
}

static bool IsCppName(const char* s)
{
	if (!*s || isdigit((unsigned char)*s)) return false;
	for (; *s; ++s)
		if (!(isalnum((unsigned char)*s) || *s == '_')) return false;
	return true;
}

static void ApplyLayout(Layout& l)
{
	const json& j = l.result;
	auto copy = [](char* dst, size_t n, const std::string& v) { strncpy_s(dst, n, v.c_str(), _TRUNCATE); };
	l.prefix = Str(j, "prefix");
	l.defaultClass = Str(j, "defaultClassName");
	std::string cls = Str(j, "className");
	copy(l.cls, sizeof(l.cls), cls.empty() ? l.defaultClass : cls);
	std::string file = Str(j, "fileName");
	l.fileEdited = !file.empty();
	copy(l.file, sizeof(l.file), file.empty() ? WithoutPrefix(l.cls, l.prefix) : file);
	copy(l.dir, sizeof(l.dir), Str(j, "dir", Str(j, "defaultDir")));
	l.split = j.value("split", false);
	const json parent = j.contains("parent") && j["parent"].is_object() ? j["parent"] : json::object();
	l.parentModule = Str(parent, "module");
	l.parentClass = Str(parent, "class");
	l.parentApi = Str(parent, "api");
	l.parentHeader = Str(parent, "header");
	l.parentExported = parent.value("exported", true);
	l.modules.clear();
	l.publicPrivate.clear();
	l.module = 0;
	for (auto& m : Arr(j, "modules"))
	{
		if (Str(m, "name") == Str(j, "module")) l.module = (int)l.modules.size();
		l.modules.push_back(Str(m, "name"));
		l.publicPrivate.push_back(m.value("publicPrivate", false));
	}
	l.applied = true;
}

static std::string Quote(const std::string& v) { return v.find_first_of(" \t") == std::string::npos ? v : "\"" + v + "\""; }

// The settings block: class name, file name, module, folder (picked or typed), Public/Private, and the files it makes.
// Returns the flags for convert run, or "" while the settings are not valid.
static std::string DrawLayout(App& app, const Row& r, bool& valid)
{
	Layout& l = Lay();
	valid = false;
	if (l.rereadAfterRun && !app.runner.running) { l.rereadAfterRun = false; l.forName.clear(); }
	if (l.forName != r.name || l.forProject != PathUtf8(app.project)) ReadLayout(app, r);
	if (l.state == 1) { TextDim("설정 읽는 중..."); return ""; }
	if (l.state == 3) { TextColored(col::Warn, ("설정을 읽지 못했습니다: " + l.error).c_str()); return ""; }
	if (!l.applied) ApplyLayout(l);
	const float kw = S(78);
	auto label = [&](const char* text) { ImGui::AlignTextToFramePadding(); ImGui::TextUnformatted(text); ImGui::SameLine(kw); ImGui::SetNextItemWidth(-FLT_MIN); };
	label("클래스");
	if (ImGui::InputTextWithHint("##cls", l.defaultClass.empty() ? "비워 두면 블루프린트 이름으로" : l.defaultClass.c_str(), l.cls, sizeof(l.cls)) && !l.fileEdited)
		strncpy_s(l.file, WithoutPrefix(l.cls, l.prefix).c_str(), _TRUNCATE);
	Tooltip(("생성할 C++ 클래스 이름입니다. 접두어(" + l.prefix + ")가 빠지면 붙입니다.").c_str());
	label("파일 이름");
	if (ImGui::InputTextWithHint("##file", "클래스 이름에서 접두어를 뺀 이름", l.file, sizeof(l.file)))
		l.fileEdited = WithoutPrefix(l.cls, l.prefix) != l.file;
	Tooltip("헤더(.h)와 소스(.cpp)의 파일 이름입니다. 확장자는 붙이지 않습니다.");
	label("모듈");
	if (l.modules.empty()) TextDim("C++ 모듈 없음 (전환할 때 만듭니다)");
	else if (ImGui::BeginCombo("##module", l.modules[l.module].c_str()))
	{
		for (int i = 0; i < (int)l.modules.size(); ++i)
			if (ImGui::Selectable(l.modules[i].c_str(), i == l.module)) { l.module = i; l.split = l.publicPrivate[i]; }
		ImGui::EndCombo();
	}
	ImGui::AlignTextToFramePadding();
	ImGui::TextUnformatted("폴더");
	ImGui::SameLine(kw);
	ImGui::SetNextItemWidth(-S(34));
	ImGui::InputText("##dir", l.dir, sizeof(l.dir));
	Tooltip("모듈 안의 폴더입니다 (Public/Private로 나누면 그 아래). 모듈 바로 아래는 . 으로 적습니다.");
	ImGui::SameLine();
	if (ImGui::Button(ICON_FOLDER "##pick", ImVec2(-FLT_MIN, 0)) && !l.modules.empty())
	{
		fs::path picked;
		std::error_code sec;
		fs::path start = app.project / "Source" / fs::u8path(l.modules[l.module]);
		fs::path inside = start / (l.split ? "Public" : "") / fs::u8path(std::string(l.dir) == "." ? "" : std::string(l.dir));
		if (fs::is_directory(inside, sec)) start = inside;   // the folder it puts the header in now, when it exists
		if (PickOpen(g_hwnd, true, L"C++ 파일을 둘 폴더 (모듈 안)", picked, nullptr, nullptr, start))
		{
			std::error_code ec;
			fs::path rel = fs::relative(picked, app.project / "Source", ec);
			std::vector<std::string> parts;
			for (auto& p : rel) parts.push_back(PathUtf8(p));
			int mod = -1;
			if (!ec && !parts.empty() && parts[0] != "..")
				for (int i = 0; i < (int)l.modules.size(); ++i)
					if (l.modules[i] == parts[0]) mod = i;
			if (mod < 0) PushToast("폴더를 쓸 수 없음", "프로젝트 Source 폴더 안, C++ 모듈 안의 폴더를 고르세요.", col::Warn);
			else
			{
				l.module = mod;
				parts.erase(parts.begin());
				// Public or Private in it splits; the module folder itself takes the module's own layout
				const bool underSplit = !parts.empty() && (parts[0] == "Public" || parts[0] == "Private");
				l.split = parts.empty() ? (bool)l.publicPrivate[mod] : underSplit;
				if (underSplit) parts.erase(parts.begin());
				std::string d;
				for (auto& p : parts) d += (d.empty() ? "" : "/") + p;
				strncpy_s(l.dir, d.empty() ? "." : d.c_str(), _TRUNCATE);
			}
		}
	}
	Tooltip("모듈 안의 폴더를 고릅니다. Public이나 Private 아래를 고르면 나누어 둡니다.");
	ImGui::Dummy(ImVec2(kw - ImGui::GetStyle().ItemSpacing.x, 0));
	ImGui::SameLine();
	ImGui::Checkbox("Public/Private로 나누기", &l.split);
	Tooltip("헤더는 모듈의 Public 폴더에, 소스는 Private 폴더에 둡니다.");
	// the files it makes, and what is wrong
	std::string dir = l.dir;
	std::replace(dir.begin(), dir.end(), '\\', '/');
	while (!dir.empty() && dir.front() == '/') dir.erase(dir.begin());
	while (!dir.empty() && dir.back() == '/') dir.pop_back();
	if (dir.empty()) dir = ".";
	std::string mod = l.modules.empty() ? "" : l.modules[l.module];
	std::string file = l.file[0] ? std::string(l.file) : WithoutPrefix(l.cls[0] ? l.cls : l.defaultClass, l.prefix);
	std::string sub = dir == "." ? "" : dir + "/";
	std::string root = "Source/" + (mod.empty() ? std::string("<모듈>") : mod) + "/";
	std::string problem;
	if (l.cls[0] && !IsCppName(l.cls)) problem = "클래스 이름은 영문자, 숫자, _만 씁니다 (숫자로 시작하지 않음).";
	else if (l.file[0] && !IsCppName(l.file)) problem = "파일 이름은 영문자, 숫자, _만 씁니다 (확장자 없이).";
	else if (dir.find("..") != std::string::npos || dir.find(':') != std::string::npos) problem = "폴더는 모듈 안의 폴더로 정합니다 (.. 없이).";
	else if (!l.parentExported && !mod.empty() && !l.parentModule.empty() && mod != l.parentModule)
		problem = "부모 클래스 " + l.parentClass + "가 " + l.parentModule + " 모듈 밖으로 내보내져 있지 않아(" + l.parentApi + " 없음) " + mod +
			" 모듈에서는 상속할 수 없습니다. 모듈을 " + l.parentModule + "(으)로 고르거나 " + l.parentHeader + "의 선언에 " + l.parentApi + "를 붙이세요.";
	ImGui::PushTextWrapPos(0);
	if (!problem.empty()) TextColored(col::Fail, problem.c_str());
	else
	{
		TextDim(root + (l.split ? "Public/" : "") + sub + (file.empty() ? "(자동)" : file) + ".h");
		TextDim(root + (l.split ? "Private/" : "") + sub + (file.empty() ? "(자동)" : file) + ".cpp");
	}
	ImGui::PopTextWrapPos();
	if (!problem.empty()) return "";
	valid = true;
	std::string flags;
	if (!mod.empty()) flags += " --module " + mod;
	flags += " --dir " + Quote(dir) + (l.split ? " --split" : " --no-split");
	if (l.cls[0] && std::string(l.cls) != l.defaultClass) flags += std::string(" --class-name ") + l.cls;
	if (l.fileEdited && l.file[0]) flags += std::string(" --file-name ") + l.file;
	return flags;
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
	if (!r->runSummary.empty())
	{
		ImGui::PushTextWrapPos(0);
		TextColored(r->verdict == "same" ? col::Pass : col::Info, r->runSummary.c_str());
		ImGui::PopTextWrapPos();
	}
	ImGui::Spacing();
	bool known = !bp.empty();
	bool rebased = r->state == "전환됨";
	SectionHeader(rebased ? "다시 전환" : "C++로 전환");
	bool valid = false;
	std::string flags = known ? DrawLayout(app, *r, valid) : "";
	ImGui::Spacing();
	ImGui::BeginDisabled(!known || !valid || app.runner.running);
	if (PrimaryButton(rebased ? "C++로 다시 전환" : "C++로 전환", ImVec2(-FLT_MIN, 0)))
	{
		app.Run("convert run " + bp + flags + " --close-editor");
		Lay().rereadAfterRun = true;   // the settings it saves, once it has finished (now they still show what was picked)
	}
	ImGui::EndDisabled();
	Tooltip("C++ 생성, 빌드, 블루프린트 전환, 전환 전후 동작 비교를 한 번에 합니다. 동작이 다르면 다르게 나온 함수와 이벤트를 블루프린트에 남기고 "
	        "다시 시도해(최대 4회) 가장 같게 나온 결과로 끝내고 알려 줍니다. 에디터가 열려 있으면 닫았다가(저장할지 묻습니다) 끝나면 다시 엽니다. "
	        "이미 전환한 블루프린트는 전환 전 백업에서 다시 시작합니다 (전환 뒤 고쳤다면 멈춥니다).\n명령: convert run");
	Step(app, "되돌리기", "restore " + bp, "전환 전 백업으로 블루프린트를 되돌립니다. 생성한 C++는 남습니다.", rebased || r->state == "전환 실패");
	ImGui::Spacing();
	if (ImGui::CollapsingHeader("단계별 실행"))
	{
		Step(app, "옮길 것 보기", "plan " + bp, "옮길 노드와 블루프린트에 남는 것, 그 이유를 실행 로그에 보여 줍니다. 아무것도 바꾸지 않습니다.", known);
		Step(app, "C++ 생성", "generate " + bp + flags, "위 설정대로 C++ 부모 클래스를 만들고, 필요하면 Build.cs에 모듈을 더합니다. 블루프린트는 그대로입니다.",
		     known && valid && !rebased);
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
	}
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
	FileLink("전환 결과", dir / fs::u8path(r->name + ".run.md"));
	if (!r->report.empty()) FileLink("C++ 생성 보고서", app.project / fs::u8path(r->report));
	FileLink("전환 값 비교", dir / fs::u8path(r->name + ".rebase.json"));
	FileLink("동작 비교 보고서", dir / fs::u8path(r->name + ".behaviour.md"));
	FileLink("마지막 작업 기록", app.project / "__dwookit" / "data" / "editor-task.result.json");
}
} // namespace convertview
