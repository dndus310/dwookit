// Application model: project, run history, per-run results and metrics, problems, settings, live link.
#pragma once

#include "graph.h"
#include "live.h"

// ============================================================================ lines

struct LineDef
{
	const char* line;       // run.json "line"
	const char* prefix;     // run id prefix
	const char* command;    // __dwookit.bat command
	const char* name;
	const char* icon;
	const char* desc;
	bool engine;            // runs the engine (close the editor for verify)
};

static const LineDef kLines[] = {
	{ "architecture-report", "run", "analyze", "아키텍처 분석", ICON_LAYERS, "리플렉션·BP 그래프·에셋 참조 수집, 통합 그래프, 품질 점검", true },
	{ "verify", "verify", "verify", "검증", ICON_CHECKLIST, "BP 전체 컴파일, 데이터 검증, 자동화 테스트. 에디터를 닫고 실행하세요.", true },
	{ "logs", "logs", "logs", "로그 분석", ICON_LIST, "Saved/Logs·크래시 분석, 이전 실행 대비 새 오류", false },
	{ "smoke", "smoke", "smoke", "맵 스모크", ICON_PLAY, "맵마다 게임을 띄워 오류·ensure·크래시 수집", true },
	{ "perf", "perf", "perf", "성능 캡처", ICON_SPEED, "CSV 프로파일러로 프레임·스레드 시간과 히치 측정", true },
	{ "sizes", "sizes", "sizes", "콘텐츠 용량", ICON_PACKAGE, "에셋 용량, 폴더·유형별 분포, 하드 참조로 함께 로드되는 용량", false },
	{ "trace", "trace", "trace", "Insights 트레이스", ICON_DIAG, "Unreal Insights 트레이스 캡처", true },
	{ "compile", "compile", "compile", "C++ 컴파일", ICON_CODE, "UnrealBuildTool로 에디터 대상 빌드, 컴파일 오류·경고 집계. 에디터를 닫고 실행하세요.", true },
	{ "package", "package", "package", "패키지 빌드", ICON_PACKAGE, "RunUAT BuildCookRun으로 실행 파일 패키징. 결과물은 최근 3개만 보관", true },
};
static const int kLineCount = (int)(sizeof(kLines) / sizeof(kLines[0]));
// The first lines are DwoLens checks; compile and package (the last two) belong to DwoBuilder.
static const int kLensLineCount = 7;
static bool IsBuildLine(int line) { return line >= kLensLineCount; }

static int LineIndexOf(const std::string& line, const std::string& id)
{
	for (int i = 0; i < kLineCount; ++i)
		if (line == kLines[i].line || line == kLines[i].command) return i;
	std::string prefix = id.substr(0, id.find('-'));
	for (int i = 0; i < kLineCount; ++i)
		if (prefix == kLines[i].prefix) return i;
	return -1;
}

// ============================================================================ structure model (graph.json and features.json)

struct ClassNode
{
	std::string name;
	std::string kind;
	bool external = false;
	std::vector<std::string> props;
	std::vector<std::string> funcs;
	std::vector<std::string> children;
	std::string parent;
};

// What a class does (features.json): its entry points (events, input, overrides, bindings...) and the steps each one
// runs, with branches and expanded calls. Steps read from C++ source are estimates.
struct FlowStep;
struct FlowBranch
{
	std::string label;
	std::vector<FlowStep> steps;
};

struct FlowStep
{
	std::string kind;      // call, set, branch, sequence, loop, cast, spawn, widget, timer, dispatch, bind, macro, other
	std::string text;
	std::string target;    // class key the step reaches into (navigation)
	bool estimated = false;
	int repeat = 1;
	std::vector<FlowBranch> branches;
	std::vector<FlowStep> inner;   // the called function's own steps
};

struct Feature
{
	std::string id, name, category, trigger, owner, source, where;
	bool estimated = false;
	std::vector<FlowStep> steps;
};

// A behavior: what the class does in the game's words (Jump, Move, Open Door), grouping the entry points that
// serve it, with the function holding its logic and that function's cases (inferred from names and calls).
struct BehaviorCase
{
	std::string when;
	std::vector<std::string> does;
};

struct Behavior
{
	std::string id, name, nameEn, primary;
	bool player = false;
	std::vector<std::string> features;   // feature ids, possibly of parent or child classes
	std::map<std::string, std::vector<std::string>> triggerHandlers;
	std::vector<std::string> handlers, states, writes, reaches;
	std::vector<BehaviorCase> cases;
};

struct ClassFeatures
{
	std::string key, name, kind, parent;
	std::vector<Feature> features;
	std::vector<Behavior> behaviors;
};

// Where a symbol lives, for the architecture view's location tree.
// cat: 0 source code (Source/), 1 content (/Game), 2 project plugins (Plugins/), 3 engine and external.
struct Location
{
	int cat = 3;
	std::vector<std::string> dirs;   // folders under the category, outermost first
	std::string badge;               // C++, BP, 위젯 BP, DataTable, 모듈 ...
};

static std::vector<std::string> SplitPath(const std::string& path)
{
	std::vector<std::string> parts;
	std::string cur;
	for (char c : path)
	{
		if (c == '/' || c == '\\') { if (!cur.empty()) parts.push_back(cur); cur.clear(); }
		else cur += c;
	}
	if (!cur.empty()) parts.push_back(cur);
	return parts;
}

// file: Source/... or Plugins/... header; package: /Game/... or /<Plugin>/... asset package.
static Location LocateSymbol(const std::string& file, const std::string& package, bool external, const std::string& module, const std::string& badge)
{
	Location l;
	l.badge = badge;
	if (!file.empty())
	{
		auto parts = SplitPath(file);
		if (!parts.empty()) parts.pop_back();   // the file itself
		if (!parts.empty() && parts[0] == "Source") { l.cat = 0; l.dirs.assign(parts.begin() + 1, parts.end()); }
		else if (!parts.empty() && parts[0] == "Plugins") { l.cat = 2; l.dirs.assign(parts.begin() + 1, parts.end()); }
		else { l.cat = 0; l.dirs = parts; }
		return l;
	}
	if (!package.empty() && package[0] == '/')
	{
		auto parts = SplitPath(package);
		if (!parts.empty()) parts.pop_back();   // the asset itself
		if (!parts.empty() && parts[0] == "Game") { l.cat = 1; l.dirs.assign(parts.begin() + 1, parts.end()); }
		else if (!parts.empty() && parts[0] == "Script") { l.cat = external ? 3 : 0; l.dirs = { module.empty() ? (parts.size() > 1 ? parts[1] : "기타") : module }; }
		else if (!parts.empty() && (parts[0] == "Engine" || external)) { l.cat = 3; l.dirs = parts; }
		else if (!parts.empty()) { l.cat = 2; l.dirs = { parts[0], "Content" }; l.dirs.insert(l.dirs.end(), parts.begin() + 1, parts.end()); }
		return l;
	}
	l.cat = external ? 3 : 0;
	if (!module.empty()) l.dirs = { module };
	return l;
}

struct Structure
{
	struct Ref
	{
		std::string src, dst, type;
	};
	bool loaded = false;
	std::map<std::string, Location> locByKey;    // class/blueprint key -> location
	std::map<std::string, Location> locByName;   // display name (refs lists) -> location
	std::map<std::string, ClassNode> classes;
	std::vector<std::string> classRoots;
	std::vector<Ref> calls, assetRefs, moduleDeps;
	std::map<std::string, ClassFeatures> features;                  // class key -> features
	std::vector<std::pair<std::string, std::string>> featureCats;   // category id -> name, in display order
	int featureCount = 0;
	int symbols = 0, relations = 0;
};

static FlowStep ParseStep(const json& j)
{
	FlowStep st;
	st.kind = Str(j, "kind");
	st.text = Str(j, "text");
	st.target = Str(j, "target");
	st.estimated = j.value("estimated", false);
	st.repeat = (int)ImMax<long long>(1, Num(j, "repeat"));
	for (auto& b : Arr(j, "branches"))
	{
		FlowBranch br;
		br.label = Str(b, "label");
		for (auto& x : Arr(b, "steps")) br.steps.push_back(ParseStep(x));
		st.branches.push_back(std::move(br));
	}
	for (auto& x : Arr(j, "inner")) st.inner.push_back(ParseStep(x));
	return st;
}

static void LoadFeatures(const fs::path& file, Structure& s)
{
	auto doc = ReadJson(file);
	if (!doc) return;
	for (auto& c : Arr(*doc, "categories")) s.featureCats.push_back({ Str(c, "id"), Str(c, "name") });
	for (auto& c : Arr(*doc, "classes"))
	{
		ClassFeatures cf;
		cf.key = Str(c, "key");
		cf.name = Str(c, "name");
		cf.kind = Str(c, "kind");
		cf.parent = Str(c, "parent");
		for (auto& f : Arr(c, "features"))
		{
			Feature ft;
			ft.id = Str(f, "id");
			ft.name = Str(f, "name");
			ft.category = Str(f, "category");
			ft.trigger = Str(f, "trigger");
			ft.owner = Str(f, "owner");
			ft.source = Str(f, "source");
			ft.where = Str(f, "where");
			ft.estimated = f.value("estimated", false);
			for (auto& x : Arr(f, "steps")) ft.steps.push_back(ParseStep(x));
			cf.features.push_back(std::move(ft));
		}
		auto strings = [](const json& a) {
			std::vector<std::string> v;
			for (auto& x : a) if (x.is_string()) v.push_back(x.get<std::string>());
			return v;
		};
		for (auto& b : Arr(c, "behaviors"))
		{
			Behavior bh;
			bh.id = Str(b, "id");
			bh.name = Str(b, "name");
			bh.nameEn = Str(b, "nameEn");
			bh.primary = Str(b, "primary");
			bh.player = b.value("player", false);
			bh.features = strings(Arr(b, "features"));
			bh.handlers = strings(Arr(b, "handlers"));
			bh.states = strings(Arr(b, "states"));
			bh.writes = strings(Arr(b, "writes"));
			bh.reaches = strings(Arr(b, "reaches"));
			const json& th = Obj(b, "triggerHandlers");
			if (th.is_object())
				for (auto it = th.begin(); it != th.end(); ++it) bh.triggerHandlers[it.key()] = strings(it.value());
			for (auto& c2 : Arr(b, "cases")) bh.cases.push_back({ Str(c2, "when"), strings(Arr(c2, "does")) });
			cf.behaviors.push_back(std::move(bh));
		}
		s.featureCount += (int)cf.features.size();
		s.features[cf.key] = std::move(cf);
	}
}

static void LoadStructure(const fs::path& outDir, Structure& s)
{
	s = Structure();
	auto graph = ReadJson(outDir / "graph.json");
	if (!graph) return;
	std::map<std::string, std::string> names;
	s.symbols = (int)Arr(*graph, "symbols").size();
	s.relations = (int)Arr(*graph, "relations").size();
	// modules that belong to a project plugin (plugin --Contains--> module)
	std::map<std::string, std::string> pluginOfModule;
	for (auto& r : Arr(*graph, "relations"))
		if (Str(r, "type") == "Contains" && Str(r, "source").rfind("plugin:", 0) == 0 && Str(r, "target").rfind("module:", 0) == 0)
			pluginOfModule[Str(r, "target").substr(7)] = Str(r, "source").substr(7);
	for (auto& sym : Arr(*graph, "symbols"))
	{
		std::string key = Str(sym, "key"), kind = Str(sym, "kind");
		std::string name = Str(sym, "name");
		if (kind == "asset") name = Str(sym, "package", name);
		names[key] = name;
		bool external = sym.value("external", false);
		std::string assetClass = Str(sym, "asset_class");
		std::string badge = kind == "class" ? "C++" : kind == "blueprint" ? (assetClass.find("Widget") != std::string::npos ? "위젯 BP" : "BP")
		                  : kind == "module" ? (external ? "엔진 모듈" : "모듈") : kind == "plugin" ? "플러그인"
		                  : kind == "asset" ? assetClass.substr(assetClass.find_last_of(".") == std::string::npos ? 0 : assetClass.find_last_of(".") + 1) : kind;
		Location loc;
		if (kind == "module")
		{
			loc.badge = badge;
			auto pl = pluginOfModule.find(name);
			if (external) loc.cat = 3;
			else if (pl != pluginOfModule.end()) { loc.cat = 2; loc.dirs = { pl->second }; }
			else loc.cat = 0;
		}
		else if (kind == "plugin") { loc.badge = badge; loc.cat = external ? 3 : 2; }
		else loc = LocateSymbol(Str(sym, "file"), Str(sym, "package"), external, Str(sym, "module"), badge);
		s.locByKey[key] = loc;
		// a plugin and its main module share a name (glTFRuntime): lists show that name once, at the module's place
		// inside the plugin folder, so a plugin never replaces a module's location
		if (kind == "plugin") s.locByName.emplace(name, loc);
		else s.locByName[name] = loc;
		if (kind != "class" && kind != "blueprint") continue;
		ClassNode& n = s.classes[key];
		n.name = name;
		n.kind = kind;
		n.external = sym.value("external", false);
		for (auto& p : Arr(sym, "properties")) n.props.push_back(Str(p, "type") + " " + Str(p, "name"));
		for (auto& fn : Arr(sym, "functions")) n.funcs.push_back(fn.is_string() ? fn.get<std::string>() : fn.dump());
	}
	auto nameOf = [&names](const std::string& key) {
		auto it = names.find(key);
		return it != names.end() ? it->second : key.substr(key.find(':') + 1);
	};
	std::set<std::string> hasParent;
	for (auto& r : Arr(*graph, "relations"))
	{
		std::string type = Str(r, "type"), src = Str(r, "source"), dst = Str(r, "target");
		if (type == "Inherits")
		{
			if (!s.classes.count(dst)) { s.classes[dst].name = nameOf(dst); s.classes[dst].external = true; }
			if (!s.locByKey.count(dst)) s.locByKey[dst] = Location{ 3, {}, "C++" };
			s.classes[dst].children.push_back(src);
			s.classes[src].parent = dst;
			hasParent.insert(src);
		}
		else if (type == "Calls")
			s.calls.push_back({ nameOf(src), nameOf(dst), std::to_string(Num(r, "count")) });
		else if (type == "AssetHardRef" || type == "AssetSoftRef")
			s.assetRefs.push_back({ nameOf(src), nameOf(dst), type == "AssetHardRef" ? "하드" : "소프트" });
		else if (type == "DependsOnModule" || type == "DependsOnPlugin")
			s.moduleDeps.push_back({ nameOf(src), nameOf(dst), type == "DependsOnModule" ? "모듈" : "플러그인" });
	}
	std::map<std::string, int> memo;
	std::function<bool(const std::string&, int)> hasProject = [&](const std::string& key, int depth) {
		auto m = memo.find(key);
		if (m != memo.end()) return m->second == 1;
		const ClassNode& n = s.classes[key];
		bool r = !n.external;
		if (!r && depth < 40)
			for (auto& c : n.children)
				if (hasProject(c, depth + 1)) { r = true; break; }
		memo[key] = r ? 1 : 0;
		return r;
	};
	for (auto& [key, n] : s.classes)
		if (!hasParent.count(key) && hasProject(key, 0)) s.classRoots.push_back(key);

	LoadFeatures(outDir / "features.json", s);
	s.loaded = true;
}

// ============================================================================ runs

struct RunInfo
{
	std::string id;
	std::string line;
	int lineIndex = -1;
	std::string verdict;
	std::string startedAt;
	double seconds = 0;
	fs::path dir;
	json run;
};

// Numbers extracted once per run for KPIs, trends and comparisons.
struct RunMetrics
{
	bool loaded = false;
	int findingsFail = 0, findingsWarn = 0, findingsInfo = 0;
	int bpOver = 0, naming = 0, unused = 0, redirectors = 0;
	int testsPass = 0, testsFail = 0, testsTotal = 0;
	int logFatal = 0, logError = 0, logWarning = 0, logGroups = 0, logNew = 0;
	int mapsPass = 0, mapsFail = 0, mapsTotal = 0;
	double perfP95 = -1, perfAvg = -1;
	double contentBytes = -1;
	std::map<std::string, char> tests;   // test name -> 'p' / 'f'
};

struct Problem
{
	std::string key;        // stable identity for mute / new detection
	std::string severity;
	std::string category;
	int line = -1;
	std::string title;
	std::string object;
	std::string runId;
	const json* detail = nullptr;
	bool isNew = false;
	bool muted = false;
};

enum class Activity
{
	Overview,
	Architecture,
	Problems,
	Tests,
	Logs,
	Performance,
	Live,
	Canvas,
	History,
	Launcher,   // the launcher home: projects, their tools, PC components (not a tool)
	Ci,
	Files,      // DwoLens: tracked Blueprints explained (composition, behaviors, flow, logic)
	Flow,       // DwoLens: how the project runs, map -> GameMode -> player objects -> what they make and use
	Convert,    // DwoConvert: Blueprints, what can move to C++, migration state and steps
	Assist,     // DwoAssist: Blueprint Assist graph checks and formats
	Bridge,     // DwoBridge: the MCP server for coding agents, registrations, recent calls
	Count
};

// ============================================================================ DwoCanvas reports (Saved/DwoCanvas/Reports/*.txt)

struct CanvasEntry
{
	std::string severity;   // error | warn | info
	std::string text;
};

struct CanvasReport
{
	fs::path path;
	std::string name;
	long long mtime = 0;     // file time in seconds, newest first
	std::string status;      // first line: "DwoCanvas import - N error(s), M warning(s)"
	std::string widgets;     // "Widgets: ..." line
	int errors = 0, warnings = 0, infos = 0;
	std::vector<std::pair<std::string, int>> counts;   // the Widgets line, parsed: created, regenerated, ...
	std::vector<std::string> written;
	std::vector<CanvasEntry> entries;
	bool parsed = false;
};

static std::string TrimLeft(const std::string& s, size_t from)
{
	size_t p = s.find_first_not_of(' ', from);
	return p == std::string::npos ? std::string() : s.substr(p);
}

// Reads a report written by the DwoCanvasImport commandlet or the editor importer. Lenient: unknown lines are
// kept as info entries, so a newer report format still shows something useful.
static void ParseCanvasReport(CanvasReport& r)
{
	r = CanvasReport{ r.path, r.name, r.mtime };
	r.parsed = true;
	std::ifstream in(r.path, std::ios::binary);
	std::string line;
	bool first = true;
	bool counted = false;
	static const std::regex head(R"((\d+)\s+error\(s\),\s*(\d+)\s+warning\(s\))");
	static const std::regex count(R"((\d+)\s+([^,]+))");
	std::smatch m;
	while (std::getline(in, line))
	{
		if (!line.empty() && line.back() == '\r') line.pop_back();
		if (first && line.size() >= 3 && (unsigned char)line[0] == 0xEF) line = line.substr(3);
		if (first)
		{
			first = false;
			r.status = line;
			if (std::regex_search(line, m, head)) { r.errors = std::stoi(m[1]); r.warnings = std::stoi(m[2]); counted = true; }
			continue;
		}
		if (line.rfind("Widgets:", 0) == 0)
		{
			r.widgets = line;
			std::string rest = line.substr(8);
			for (auto it = std::sregex_iterator(rest.begin(), rest.end(), count); it != std::sregex_iterator(); ++it)
			{
				std::string label = (*it)[2];
				while (!label.empty() && label.back() == ' ') label.pop_back();
				r.counts.push_back({ label, std::stoi((*it)[1]) });
			}
			continue;
		}
		if (line.rfind("  wrote ", 0) == 0) { r.written.push_back(line.substr(8)); continue; }
		if (line.empty()) continue;
		if (line.rfind("ERROR", 0) == 0) r.entries.push_back({ "error", TrimLeft(line, 5) });
		else if (line.rfind("WARN", 0) == 0) r.entries.push_back({ "warn", TrimLeft(line, 4) });
		else if (line.rfind("info", 0) == 0) r.entries.push_back({ "info", TrimLeft(line, 4) });
		else r.entries.push_back({ "info", line });
	}
	int e = 0, w = 0;
	for (auto& x : r.entries)
	{
		if (x.severity == "error") ++e;
		else if (x.severity == "warn") ++w;
		else ++r.infos;
	}
	if (!counted) { r.errors = e; r.warnings = w; }
}

// The "schema" value of a design file, read from its start (files can embed large base64 images).
static std::string DesignSchemaOf(const fs::path& file)
{
	std::ifstream in(file, std::ios::binary);
	std::string head(16384, '\0');
	in.read(&head[0], (std::streamsize)head.size());
	head.resize((size_t)in.gcount());
	static const std::regex schema(R"re("(?:schema|format)"\s*:\s*"([^"]+)")re");
	std::smatch m;
	if (std::regex_search(head, m, schema)) return m[1];
	return {};
}

struct LiveSettings
{
	int port = 47731;
	bool autoObserve = true;
	bool engineProps = false;
	float interval = 0.25f;
	std::vector<std::string> watch;
	int refDepth = 1;              // object references DwoStateMonitor follows from each observed object
};

struct App
{
	fs::path settingsDir;
	fs::path home;
	fs::path project;
	std::string projectName;
	bool hasUProject = false;
	bool attached = false;
	bool isCodeProject = false;
	int stateMonitor = 0;        // 0 none, 1 installed by dwookit, 2 part of the project
	bool stateMonitorLegacy = false;   // installed by dwo-Lens 1.x as Plugins/__StateMonitor (update migrates it)
	std::string stateMonitorMode;
	int canvas = 0;              // DwoCanvas: 0 none, 1 installed by dwookit (Plugins/__DwoCanvas), 2 part of the project
	std::string canvasVersion;
	fs::path canvasFile;         // design file picked in the DwoCanvas view
	std::vector<std::string> canvasRecent;
	std::vector<CanvasReport> canvasReports;
	std::string canvasLastCommand;
	bool legacyAttached = false; // project still connected under an earlier name (migrated by the next command)
	std::string legacyName;      // "dwo-Forge" or "dwo-Lens 1.x"
	std::string legacyFolder;    // "__dwo-forge" or "__dwo-lens"
	bool lensInstalled = false;  // Plugins/__DwoLensInspector (the DwoLens tool)
	bool ciInstalled = false;    // __dwookit/ci.json (DwoBuilder tool)
	bool toolsDirty = true;      // tool versions must be read again (dwookit.ps1 tools --json)
	bool sidebarCollapsed = false; // sidebar shows icons only (saved in gui.json)
	std::string playMode = "standalone";     // how 게임 실행 starts the game: standalone, pie, package (per project)
	std::string playConfig = "Development";  // Development, DebugGame, Debug, Shipping
	bool migrationStarted = false;
	json state;
	json catalog;
	std::vector<RunInfo> runs;
	std::vector<std::string> recent;
	std::set<std::string> mutes;
	Runner runner;
	std::deque<std::string> queue;   // commands waiting for the runner
	std::string lastCommand;
	std::string message;
	fs::path saved;
	bool confirmDetach = false;
	Activity activity = Activity::Launcher;
	Activity requestActivity = Activity::Count;
	bool showConsole = false;        // focus the run log
	bool forgetAfterUninstall = false;
	LiveServer live;
	LiveStore store;
	LiveSettings liveSettings;

	// ---- caches
	std::map<std::string, json> outputs;       // run id -> {"findings": ..., "quality": ..., ...}
	std::map<std::string, RunMetrics> metrics;
	Structure structure;
	std::string structureFor;
	std::vector<Problem> problems;
	long long problemsRevision = -1;
	long long runsRevision = 0;

	// ---------------------------------------------------------------- settings

	void LoadSettings()
	{
		if (auto s = ReadJson(settingsDir / "gui.json"))
		{
			for (auto& r : Arr(*s, "recent")) if (r.is_string()) recent.push_back(r.get<std::string>());
			for (auto& r : Arr(*s, "canvasRecent")) if (r.is_string()) canvasRecent.push_back(r.get<std::string>());
			sidebarCollapsed = s->value("sidebarCollapsed", false);
			const json& l = Obj(*s, "live");
			liveSettings.port = (int)l.value("port", 47731);
			liveSettings.autoObserve = l.value("auto", true);
			liveSettings.engineProps = l.value("engine", false);
			liveSettings.interval = l.value("interval", 0.25f);
			liveSettings.refDepth = l.value("depth", 1);
			for (auto& w : Arr(l, "watch")) if (w.is_string()) liveSettings.watch.push_back(w.get<std::string>());
		}
	}

	void SaveSettings()
	{
		json s;
		s["recent"] = recent;
		s["canvasRecent"] = canvasRecent;
		s["sidebarCollapsed"] = sidebarCollapsed;
		s["live"] = { { "port", liveSettings.port }, { "auto", liveSettings.autoObserve }, { "engine", liveSettings.engineProps },
		              { "interval", liveSettings.interval }, { "watch", liveSettings.watch }, { "depth", liveSettings.refDepth } };
		std::error_code ec;
		fs::create_directories(settingsDir, ec);
		std::ofstream(settingsDir / "gui.json", std::ios::binary) << s.dump(1);
	}

	// Per-project GUI settings live inside the project's __dwookit folder, so uninstall removes them too.
	fs::path ForgeDir() const { return project / "__dwookit"; }
	fs::path ProjectSettingsFile() const { return ForgeDir() / "gui.json"; }

	// The dwookit install folder (where tools\dwookit.ps1 is).
	bool HomeValid() const
	{
		std::error_code ec;
		return !home.empty() && fs::exists(home / "tools" / "dwookit.ps1", ec);
	}

	void LoadProjectSettings()
	{
		mutes.clear();
		playMode = "standalone";
		playConfig = "Development";
		if (auto s = ReadJson(ProjectSettingsFile()))
		{
			for (auto& m : Arr(*s, "mutes")) if (m.is_string()) mutes.insert(m.get<std::string>());
			const json& p = Obj(*s, "play");
			if (!Str(p, "mode").empty()) playMode = Str(p, "mode");
			if (!Str(p, "config").empty()) playConfig = Str(p, "config");
		}
		// DwoStateMonitor's watch list belongs to the project (__dwookit/sm-watch.txt; the plugin reads it too).
		std::ifstream in(ForgeDir() / "sm-watch.txt", std::ios::binary);
		if (in)
		{
			liveSettings.watch.clear();
			std::string line;
			while (std::getline(in, line))
			{
				size_t a = line.find_first_not_of(" \t\r");
				if (a == std::string::npos || line[a] == '#' || (unsigned char)line[a] == 0xEF) continue;
				size_t b = line.find_first_of(" \t\r", a);
				liveSettings.watch.push_back(line.substr(a, b == std::string::npos ? std::string::npos : b - a));
			}
		}
	}

	void SaveProjectSettings()
	{
		json s;
		s["project"] = PathUtf8(project);
		s["mutes"] = std::vector<std::string>(mutes.begin(), mutes.end());
		s["play"] = { { "mode", playMode }, { "config", playConfig } };
		std::error_code ec;
		problemsRevision = -1;
		if (!fs::is_directory(ForgeDir(), ec)) return;   // not attached: nothing to keep
		std::ofstream(ProjectSettingsFile(), std::ios::binary) << s.dump(1);
	}

	// ---------------------------------------------------------------- project

	void SetProject(const fs::path& path)
	{
		project = path;
		migrationStarted = false;
		std::string u = PathUtf8(path);
		recent.erase(std::remove(recent.begin(), recent.end(), u), recent.end());
		recent.insert(recent.begin(), u);
		if (recent.size() > 10) recent.resize(10);
		SaveSettings();
		outputs.clear();
		metrics.clear();
		structureFor.clear();
		LoadProjectSettings();
		toolsDirty = true;
		Refresh();
	}

	void Refresh()
	{
		hasUProject = false;
		projectName.clear();
		std::error_code ec;
		if (!project.empty() && fs::is_directory(project, ec))
			for (auto& e : fs::directory_iterator(project, ec))
				if (e.path().extension() == ".uproject")
				{
					hasUProject = true;
					projectName = PathUtf8(e.path().stem());
					break;
				}
		isCodeProject = fs::exists(project / "Source", ec);
		stateMonitor = 0;
		stateMonitorLegacy = false;
		stateMonitorMode.clear();
		canvas = 0;
		canvasVersion.clear();
		fs::path managed = project / "Plugins" / "__DwoStateMonitor" / "DwoStateMonitor.uplugin";
		fs::path legacy = project / "Plugins" / "__StateMonitor" / "StateMonitor.uplugin";
		fs::path installed = fs::exists(managed, ec) ? managed : fs::exists(legacy, ec) ? legacy : fs::path();
		if (!installed.empty())
		{
			stateMonitor = 1;
			stateMonitorLegacy = installed == legacy;
			std::string text = ReadText(installed);
			stateMonitorMode = text.find("TargetAllowList") != std::string::npos ? "editor" : "runtime";
		}
		// Managed install: Plugins/__DwoCanvas (2.0.0 put it in Plugins/DwoCanvas with .dwo-forge-installed).
		fs::path canvasManaged = project / "Plugins" / "__DwoCanvas";
		fs::path canvasOld = project / "Plugins" / "DwoCanvas";
		fs::path canvasPlugin;
		if (fs::exists(canvasManaged / "DwoCanvas.uplugin", ec))
		{
			canvasPlugin = canvasManaged / "DwoCanvas.uplugin";
			canvas = (fs::exists(canvasManaged / ".dwookit-managed", ec) || fs::exists(canvasManaged / ".dwo-forge-managed", ec)) ? 1 : 2;
		}
		else if (fs::exists(canvasOld / ".dwo-forge-installed", ec) && fs::exists(canvasOld / "DwoCanvas.uplugin", ec))
		{
			canvasPlugin = canvasOld / "DwoCanvas.uplugin";
			canvas = 1;
		}
		if (!canvasPlugin.empty())
			if (auto u = ReadJson(canvasPlugin)) canvasVersion = Str(*u, "VersionName");
		if (fs::is_directory(project / "Plugins", ec))
			for (auto it = fs::recursive_directory_iterator(project / "Plugins", ec); it != fs::recursive_directory_iterator(); it.increment(ec))
			{
				if (ec) break;
				if (it.depth() == 0 && PathUtf8(it->path().filename()).rfind("__", 0) == 0) { it.disable_recursion_pending(); continue; }
				if (it.depth() > 3) { it.disable_recursion_pending(); continue; }
				fs::path name = it->path().filename();
				if (stateMonitor == 0 && (name == "DwoStateMonitor.uplugin" || name == "StateMonitor.uplugin")) stateMonitor = 2;
				if (canvas == 0 && name == "DwoCanvas.uplugin") canvas = 2;
			}
		auto st = ReadJson(ForgeDir() / "state.json");
		attached = st.has_value();
		state = st ? *st : json::object();
		legacyName.clear(); legacyFolder.clear();
		if (fs::exists(project / "__dwo-forge" / "state.json", ec)) { legacyName = "dwo-Forge"; legacyFolder = "__dwo-forge"; }
		else if (fs::exists(project / "__dwo-lens" / "state.json", ec)) { legacyName = "dwo-Lens 1.x"; legacyFolder = "__dwo-lens"; }
		legacyAttached = !attached && !legacyName.empty();
		lensInstalled = fs::exists(project / "Plugins" / "__DwoLensInspector" / "DwoLensInspector.uplugin", ec);
		ciInstalled = attached && fs::exists(ForgeDir() / "ci.json", ec);
		LoadCanvasReports();
		if (auto c = ReadJson(home / "tools" / "catalog.json")) catalog = *c;
		LoadRuns();
	}

	// Saved/DwoCanvas/Reports, newest first. Reports are parsed lazily (only the ones shown).
	void LoadCanvasReports()
	{
		std::vector<CanvasReport> list;
		std::error_code ec;
		fs::path dir = project / "Saved" / "DwoCanvas" / "Reports";
		if (fs::is_directory(dir, ec))
			for (auto& e : fs::directory_iterator(dir, ec))
			{
				if (e.path().extension() != ".txt") continue;
				CanvasReport r;
				r.path = e.path();
				r.name = PathUtf8(e.path().filename());
				auto ft = fs::last_write_time(e.path(), ec);
				r.mtime = (long long)std::chrono::duration_cast<std::chrono::seconds>(ft.time_since_epoch()).count();
				list.push_back(std::move(r));
			}
		std::sort(list.begin(), list.end(), [](const CanvasReport& a, const CanvasReport& b) { return a.mtime > b.mtime; });
		if (list.size() > 200) list.resize(200);
		// keep parsed results of reports that did not change
		for (auto& r : list)
			for (auto& old : canvasReports)
				if (old.parsed && old.path == r.path && old.mtime == r.mtime) { r = old; break; }
		canvasReports = std::move(list);
	}

	CanvasReport* CanvasReportAt(size_t i)
	{
		if (i >= canvasReports.size()) return nullptr;
		if (!canvasReports[i].parsed) ParseCanvasReport(canvasReports[i]);
		return &canvasReports[i];
	}

	void SetCanvasFile(const fs::path& file)
	{
		canvasFile = file;
		std::string u = PathUtf8(file);
		canvasRecent.erase(std::remove(canvasRecent.begin(), canvasRecent.end(), u), canvasRecent.end());
		canvasRecent.insert(canvasRecent.begin(), u);
		if (canvasRecent.size() > 12) canvasRecent.resize(12);
		SaveSettings();
	}

	void LoadRuns()
	{
		runs.clear();
		std::error_code ec;
		fs::path root = ForgeDir() / "data" / "runs";
		if (fs::is_directory(root, ec))
			for (auto& e : fs::directory_iterator(root, ec))
			{
				if (!e.is_directory()) continue;
				RunInfo r;
				r.dir = e.path();
				r.id = PathUtf8(e.path().filename());
				if (auto j = ReadJson(e.path() / "run.json"))
				{
					r.run = *j;
					r.line = Str(*j, "line");
					r.verdict = Str(*j, "final", "?");
					r.startedAt = Str(*j, "startedAt");
					for (auto& s : Arr(*j, "stations")) r.seconds += Num(s, "ms") / 1000.0;
				}
				else
				{
					r.line = "-";
					r.verdict = "incomplete";
				}
				r.lineIndex = LineIndexOf(r.line, r.id);
				runs.push_back(std::move(r));
			}
		std::sort(runs.begin(), runs.end(), [](const RunInfo& a, const RunInfo& b) { return SortKeyOf(a.id) > SortKeyOf(b.id); });
		++runsRevision;
		problemsRevision = -1;
	}

	const RunInfo* FindRun(const std::string& id) const
	{
		for (auto& r : runs)
			if (r.id == id) return &r;
		return nullptr;
	}

	// Newest completed run of a line, skipping `skip` newer ones.
	const RunInfo* Latest(int line, int skip = 0) const
	{
		for (auto& r : runs)
			if (r.lineIndex == line && r.verdict != "incomplete" && skip-- <= 0) return &r;
		return nullptr;
	}

	std::vector<const RunInfo*> RunsOf(int line, int max) const
	{
		std::vector<const RunInfo*> out;
		for (auto& r : runs)
			if (r.lineIndex == line && r.verdict != "incomplete")
			{
				out.push_back(&r);
				if ((int)out.size() >= max) break;
			}
		std::reverse(out.begin(), out.end());   // oldest first
		return out;
	}

	const json& Outputs(const RunInfo& r)
	{
		auto it = outputs.find(r.id);
		if (it != outputs.end()) return it->second;
		json d = json::object();
		std::error_code ec;
		fs::path out = r.dir / "out";
		if (fs::is_directory(out, ec))
			for (auto& e : fs::directory_iterator(out, ec))
			{
				if (e.path().extension() != ".json") continue;
				std::string name = PathUtf8(e.path().stem());
				if (name == "graph") continue;   // large; the structure view loads it separately
				std::error_code sec;
				if (fs::file_size(e.path(), sec) > 64ull * 1024 * 1024) continue;
				if (auto j = ReadJson(e.path())) d[name] = std::move(*j);
			}
		if (outputs.size() > 48) outputs.erase(outputs.begin());
		return outputs[r.id] = std::move(d);
	}

	const RunMetrics& Metrics(const RunInfo& r)
	{
		auto it = metrics.find(r.id);
		if (it != metrics.end()) return it->second;
		RunMetrics m;
		const json& d = Outputs(r);
		const json& fin = Obj(d, "findings");
		for (auto& f : Arr(fin, "findings"))
		{
			std::string s = Str(f, "severity");
			if (s == "fail") ++m.findingsFail;
			else if (s == "warn") ++m.findingsWarn;
			else ++m.findingsInfo;
		}
		const json& q = Obj(d, "quality");
		for (auto& g : Arr(Obj(q, "complexity"), "graphs")) if (!Arr(g, "over").empty()) ++m.bpOver;
		m.naming = (int)Arr(Obj(q, "naming"), "violations").size();
		m.unused = (int)Arr(Obj(q, "unused"), "unused").size();
		m.redirectors = (int)Arr(Obj(q, "unused"), "redirectors").size();
		for (auto& step : Arr(Obj(d, "verify"), "steps"))
			for (auto& t : Arr(Obj(step, "automation"), "tests"))
			{
				bool ok = Str(t, "state") == "Success";
				m.tests[Str(t, "name")] = ok ? 'p' : 'f';
				++m.testsTotal;
				(ok ? m.testsPass : m.testsFail)++;
			}
		const json& logs = Obj(d, "logs");
		const json& c = Obj(logs, "counts");
		m.logFatal = (int)Num(c, "Fatal");
		m.logError = (int)Num(c, "Error");
		m.logWarning = (int)Num(c, "Warning");
		m.logGroups = (int)Arr(logs, "groups").size();
		m.logNew = (int)Num(logs, "newGroups");
		for (auto& map : Arr(Obj(d, "smoke"), "maps"))
		{
			++m.mapsTotal;
			(Str(map, "verdict") == "fail" ? m.mapsFail : m.mapsPass)++;
		}
		const json& ft = Obj(Obj(Obj(d, "perf"), "stats"), "FrameTime");
		m.perfP95 = Real(ft, "p95", -1);
		m.perfAvg = Real(ft, "avg", -1);
		m.contentBytes = Real(Obj(d, "sizes"), "totalBytes", -1);
		m.loaded = true;
		return metrics[r.id] = std::move(m);
	}

	const Structure& StructureOf(const RunInfo& r)
	{
		if (structureFor != r.id)
		{
			LoadStructure(r.dir / "out", structure);
			structureFor = r.id;
		}
		return structure;
	}

	// ---------------------------------------------------------------- problems

	static void CollectProblems(App& app, const RunInfo& r, std::vector<Problem>& out)
	{
		const json& d = app.Outputs(r);
		auto add = [&](std::string key, std::string severity, std::string category, std::string title, std::string object, const json* detail) {
			Problem p;
			p.key = std::move(key);
			severity = Lower(severity);
			if (severity == "warning") severity = "warn";
			if (severity == "fail") severity = "error";
			p.severity = std::move(severity);
			p.category = std::move(category);
			p.line = r.lineIndex;
			// one line for lists: crash and log texts carry the call stack and source location after the message
			// (the full text stays in the detail shown by the inspector)
			if (title.find('\n') != std::string::npos || title.find("[File:") != std::string::npos)
			{
				auto stack = title.find("\nStack:");
				if (stack != std::string::npos) title.resize(stack);
				static const std::regex where(R"(\s*\[(File|Line):[^\]]*\])");
				title = std::regex_replace(title, where, "");
				std::string one, part;
				std::istringstream lines(title);
				while (std::getline(lines, part))
				{
					size_t a = part.find_first_not_of(" \t\r"), b = part.find_last_not_of(" \t\r");
					if (a == std::string::npos) continue;
					one += (one.empty() ? "" : "  ·  ") + part.substr(a, b - a + 1);
				}
				title = one;
			}
			p.title = std::move(title);
			p.object = std::move(object);
			p.runId = r.id;
			p.detail = detail;
			out.push_back(std::move(p));
		};
		for (auto& f : Arr(Obj(d, "findings"), "findings"))
		{
			if (Str(f, "severity") == "info") continue;
			add("finding:" + Str(f, "rule"), Str(f, "severity"), "아키텍처", Str(f, "message"), Str(f, "rule"), &f);
		}
		const json& q = Obj(d, "quality");
		for (auto& g : Arr(Obj(q, "complexity"), "graphs"))
			if (!Arr(g, "over").empty())
				add("complexity:" + Str(g, "blueprint") + "/" + Str(g, "graph"), "warn", "BP 복잡도",
				    "기준 초과: " + JoinStrings(Arr(g, "over")), Str(g, "blueprint") + " · " + Str(g, "graph"), &g);
		for (auto& v : Arr(Obj(q, "naming"), "violations"))
			add("naming:" + Str(v, "asset"), "minor", "이름 규칙", JoinStrings(Arr(v, "problems"), " · "), Str(v, "asset"), &v);
		for (auto& a : Arr(Obj(q, "unused"), "redirectors"))
			add("redirector:" + (a.is_string() ? a.get<std::string>() : a.dump()), "minor", "리다이렉터", "정리되지 않은 리다이렉터",
			    a.is_string() ? a.get<std::string>() : a.dump(), &a);
		for (auto& a : Arr(Obj(q, "unused"), "unused"))
			add("unused:" + (a.is_string() ? a.get<std::string>() : a.dump()), "info", "미사용 후보", "어디에서도 참조되지 않는 에셋",
			    a.is_string() ? a.get<std::string>() : a.dump(), &a);
		for (auto& step : Arr(Obj(d, "verify"), "steps"))
		{
			for (auto& t : Arr(Obj(step, "automation"), "tests"))
				if (Str(t, "state") != "Success")
					add("test:" + Str(t, "name"), "error", "테스트 실패", Arr(t, "errors").empty() ? "실패" : JoinStrings(Arr(t, "errors"), " / "), Str(t, "name"), &t);
			for (auto& g : Arr(Obj(step, "summary"), "groups"))
			{
				std::string sev = Str(g, "severity");
				if (sev != "Error" && sev != "Fatal") continue;
				add("verifylog:" + Str(step, "id") + ":" + Str(g, "fingerprint"), sev, Str(step, "name"), Str(g, "sample"), Str(g, "category"), &g);
			}
		}
		for (auto& g : Arr(Obj(d, "logs"), "groups"))
		{
			std::string sev = Str(g, "severity");
			if (sev != "Error" && sev != "Fatal" && sev != "Warning") continue;
			add("log:" + Str(g, "fingerprint"), sev, "로그", Str(g, "sample"), Str(g, "category"), &g);
		}
		for (auto& c : Arr(Obj(d, "logs"), "crashes"))
			add("crash:" + Str(c, "folder", Str(c, "dir")), c.value("new", true) ? "fatal" : "warn", "크래시",
			    Str(c, "error", Str(c, "message", "크래시")), Str(c, "folder", Str(c, "dir")), &c);
		for (const char* build : { "compile", "package" })
			for (auto& e : Arr(Obj(d, build), "errors"))
			{
				std::string where = Str(e, "file");
				if (Num(e, "line")) where += "(" + std::to_string(Num(e, "line")) + ")";
				add(std::string(build) + ":" + Str(e, "code") + ":" + where + ":" + Str(e, "message"), "error",
				    std::string(build) == "compile" ? "C++ 컴파일" : "패키지 빌드", Str(e, "message"), where.empty() ? Str(e, "code") : where, &e);
			}
		for (auto& map : Arr(Obj(d, "smoke"), "maps"))
			if (Str(map, "verdict") != "pass")
				add("smoke:" + Str(map, "map"), Str(map, "verdict"), "맵 스모크",
				    Arr(map, "reasons").empty() ? Fmt("오류 %lld · 경고 %lld · ensure %lld", Num(map, "errors"), Num(map, "warnings"), Num(map, "ensures"))
				                                : JoinStrings(Arr(map, "reasons"), " · "),
				    Str(map, "map"), &map);
		const json& perf = Obj(d, "perf");
		if (!perf.empty() && Str(perf, "verdict") != "pass")
			add("perf:" + Str(perf, "map"), Str(perf, "verdict"), "성능",
			    Arr(perf, "reasons").empty() ? Fmt("p95 %.1fms (예산 %.1fms)", Real(Obj(Obj(perf, "stats"), "FrameTime"), "p95"), Real(perf, "budgetMs"))
			                                 : JoinStrings(Arr(perf, "reasons"), " · "),
			    Str(perf, "map"), &perf);
		const json& sizes = Obj(d, "sizes");
		for (auto& w : Arr(sizes, "overLimit"))
			add("size:" + Str(w, "asset", w.dump()), "warn", "콘텐츠 용량", Fmt("%s · 기준 %lld MB 초과", Bytes(Real(w, "bytes")).c_str(), Num(sizes, "warnAssetMB")),
			    Str(w, "asset"), &w);
		const json& tr = Obj(d, "trace");
		if (!tr.empty() && Str(tr, "verdict") != "pass")
			add("trace:" + r.id, Str(tr, "verdict"), "트레이스", JoinStrings(Arr(tr, "reasons"), " · "), Str(tr, "file"), &tr);
	}

	void RebuildProblems()
	{
		if (problemsRevision == runsRevision) return;
		problems.clear();
		for (int line = 0; line < kLensLineCount; ++line)   // DwoLens problems; build errors are on the DwoBuilder screen
		{
			const RunInfo* latest = Latest(line);
			if (!latest) continue;
			std::vector<Problem> now, before;
			CollectProblems(*this, *latest, now);
			std::set<std::string> previous;
			if (const RunInfo* prev = Latest(line, 1))
			{
				CollectProblems(*this, *prev, before);
				for (auto& p : before) previous.insert(p.key);
			}
			for (auto& p : now)
			{
				p.isNew = Latest(line, 1) && !previous.count(p.key);
				p.muted = mutes.count(p.key) > 0;
				problems.push_back(std::move(p));
			}
		}
		std::stable_sort(problems.begin(), problems.end(), [](const Problem& a, const Problem& b) {
			if (a.isNew != b.isNew) return a.isNew;
			return SeverityRank(a.severity) > SeverityRank(b.severity);
		});
		problemsRevision = runsRevision;
	}

	// ---------------------------------------------------------------- commands

	// Runs a dwookit command (same as the command line) straight from the install folder.
	bool Run(const std::string& command)
	{
		if (runner.running)
		{
			queue.push_back(command);
			PushToast("대기열에 추가", command + " (앞의 작업이 끝나면 실행)", col::Info);
			return true;
		}
		if (!HomeValid())
		{
			message = "dwookit 폴더를 찾을 수 없습니다: " + PathUtf8(home) + ". dwookit 폴더의 dwookit.bat으로 다시 여세요.";
			PushToast("실행할 수 없음", message, col::Fail);
			return false;
		}
		SetEnvironmentVariableW(L"DWOOKIT_HOME", home.wstring().c_str());
		SetEnvironmentVariableW(L"DWOOKIT_FROM_BAT", nullptr);
		SetEnvironmentVariableW(L"DWO_LENS_FROM_BAT", nullptr);
		std::string verb = command.substr(0, command.find(' '));
		std::string rest = command.size() > verb.size() ? command.substr(verb.size()) : "";
		// PC-wide commands (DwoBuilder's Jenkins) also run with no project open: against the install folder.
		fs::path target = project.empty() ? home : project;
		std::wstring ps = L"powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"" + (home / "tools" / "dwookit.ps1").wstring() +
		                  L"\" -Command " + ToWide(verb) + L" -Project \"" + target.wstring() + L"\"" + ToWide(rest);
		runner.logDir = settingsDir / "logs";
		if (runner.Start(ps, target, "dwookit " + command))
		{
			message.clear();
			lastCommand = command;
			return true;
		}
		return false;
	}

	void RunAll()
	{
		for (const char* c : { "analyze", "logs", "sizes" }) Run(c);
	}

	// Called every frame: finished commands, queue, live messages.
	void Tick()
	{
		if (runner.ConsumeFinished())
		{
			std::string done = lastCommand;
			int code = runner.exitCode;
			toolsDirty = true;
			Refresh();
			int line = -1;
			for (int i = 0; i < kLineCount; ++i)
				if (done == kLines[i].command) line = i;
			if (line >= 0 && !runs.empty() && runs.front().lineIndex == line)
			{
				const RunInfo& r = runs.front();
				ImU32 c = SemanticColor(r.verdict);
				const char* label = VerdictLabel(r.verdict);
				Activity target = ActivityOfLine(line);
				PushToast(std::string(kLines[line].name) + " 완료 · " + (label ? label : r.verdict), Duration(r.seconds) + " · " + r.id, c,
				          [this, target] { requestActivity = target; }, "결과 보기");
			}
			else
			{
				fs::path logFile = runner.logFile;
				std::string verb = done.substr(0, done.find(' '));
				std::string what = verb == "connect" ? "프로젝트 연결" : verb == "attach" ? "프로젝트 연결 (DwoLens 포함)" : verb == "uninstall" ? "연결 해제"
				                 : verb == "update" ? "연결 새로 고침과 도구 업데이트" : verb == "tool" ? ToolCommandName(done)
				                 : verb == "canvas-import" ? "DwoCanvas 가져오기" : verb == "canvas-validate" ? "디자인 파일 검사"
				                 : verb == "canvas-install" ? "DwoCanvas 설치" : verb == "canvas-remove" ? "DwoCanvas 제거"
				                 : verb == "sm-install" ? "DwoLens 설치 (실행 중 관찰)" : verb == "sm-remove" ? "실행 중 관찰 제거"
				                 : verb == "status" && migrationStarted ? "dwo-Lens 1.x 이전" : verb == "status" ? "상태 확인"
				                 : verb == "doctor" ? "환경 점검" : verb == "play" ? "게임 실행"
				                 : verb == "ci-install" ? "DwoBuilder 설치" : verb == "ci-start" ? "DwoBuilder 시작" : verb == "ci-stop" ? "DwoBuilder 중지"
				                 : verb == "ci-remove" ? "DwoBuilder 제거" : verb == "ci-job" ? "DwoBuilder 작업 설정" : verb == "ci-trigger" ? "DwoBuilder 빌드 요청" : verb;
				for (int i = 0; i < kLineCount; ++i)
					if (verb == kLines[i].command) what = kLines[i].name;   // a check that stopped before writing its run
				std::string body = code == 0 ? "완료" : "실패 (종료 코드 " + std::to_string(code) + ") · " + runner.LastLine();
				if (code == 0 && verb == "uninstall" && forgetAfterUninstall)
				{
					recent.erase(std::remove(recent.begin(), recent.end(), PathUtf8(project)), recent.end());
					SaveSettings();
				}
				forgetAfterUninstall = false;
				if (verb == "canvas-import" && !canvasReports.empty())
					body = std::string(code == 0 ? "오류 없음" : "오류 있음") + " · " + canvasReports.front().name;
				if (verb.rfind("canvas-", 0) == 0) canvasLastCommand = done;
				PushToast(what + (code == 0 ? " 완료" : " 실패"), body, code == 0 ? col::Pass : col::Fail,
				          [logFile] { if (!logFile.empty()) ShellExecuteW(nullptr, L"open", L"notepad.exe", (L"\"" + logFile.wstring() + L"\"").c_str(), nullptr, SW_SHOWNORMAL); },
				          "로그 파일 열기");
				if (code != 0) showConsole = true;
			}
			if (!queue.empty())
			{
				std::string next = queue.front();
				queue.pop_front();
				Run(next);
			}
		}
		// A project still connected under an earlier name: any command migrates it (__dwo-forge or __dwo-lens -> __dwookit), so run
		// the cheapest one once and show the result.
		if (legacyAttached && !migrationStarted && !runner.running && HomeValid())
		{
			migrationStarted = true;
			PushToast(legacyName + " 프로젝트", legacyFolder + " 폴더를 __dwookit로 옮깁니다 (기록과 설정 유지).", col::Info);
			Run("status");
		}
		std::vector<LiveMessage> messages;
		live.Drain(messages);
		for (auto& m : messages)
		{
			bool hello = store.Apply(m);
			if (hello || m.connected) SendLiveSettings(m.client);
		}
	}

	// "tool install lens" -> "DwoLens 설치"
	static std::string ToolCommandName(const std::string& command)
	{
		std::istringstream in(command);
		std::string verb, action, id;
		in >> verb >> action >> id;
		std::string name = id == "lens" ? "DwoLens" : id == "statemonitor" ? "DwoStateMonitor" : id == "canvas" ? "DwoCanvas" : id == "convert" ? "DwoConvert" : id == "assist" ? "DwoAssist" : id == "bridge" ? "DwoBridge" : id == "ci" || id == "builder" ? "DwoBuilder" : id == "--all" ? "모든 도구" : id;
		return name + (action == "install" ? " 설치" : action == "update" ? " 업데이트" : action == "remove" ? " 제거" : " " + action);
	}

	static Activity ActivityOfLine(int line)
	{
		switch (line)
		{
		case 0: return Activity::Architecture;
		case 1: return Activity::Tests;
		case 2: return Activity::Logs;
		case 3: return Activity::Tests;
		case 7: case 8: return Activity::Ci;   // compile, package: DwoBuilder
		default: return Activity::Performance;
		}
	}

	void SendLiveSettings(int client)
	{
		json autoMsg = { { "t", "auto" }, { "on", liveSettings.autoObserve }, { "interval", liveSettings.interval }, { "engine", liveSettings.engineProps },
		                 { "depth", liveSettings.refDepth } };
		live.Send(client, autoMsg);
		for (auto& w : liveSettings.watch) live.Send(client, { { "t", "watch" }, { "class", w }, { "max", 16 } });
	}

	void BroadcastLiveSettings()
	{
		live.Broadcast({ { "t", "auto" }, { "on", liveSettings.autoObserve }, { "interval", liveSettings.interval }, { "engine", liveSettings.engineProps },
		                 { "depth", liveSettings.refDepth } });
		SaveSettings();
	}

	std::string SystemCommit() const { return Str(state, "systemCommit"); }
	std::string Engine() const { return Str(state, "engineVersion"); }
};
