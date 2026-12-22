// AI instructions and skills: the dwookit library (<dwookit>/library, tools/lens_library.py) and the selection a
// project gets for the agents switched on for it: Claude Code, GitHub Copilot, Codex, Gemini CLI (kAgents, the same
// table as AGENTS in tools/dwookit_context.py). Shown as the launcher's "AI 지침·스킬" tab; the agent switches are
// also on the project page before it is connected (DrawAgentSwitches), so the user picks them when connecting.
//   - Upload: instruction files (.md, .txt) and skills (a folder with SKILL.md, that SKILL.md, or a .zip) are copied
//     into the library by 'dwookit.ps1 library add-instruction|add-skill' (names and front matter are checked there).
//   - Not connected yet: the ticks are the library defaults (library.json), applied when the project is connected.
//   - Connected: the ticks are the project's selection (__dwookit/agent.json); 'agent use' applies a change.
//   - Agent folders: the library also mirrors the folders the agents reserve in a repository
//     (kKinds, the same table as RESERVED in tools/lens_library.py). Every file found there is listed with a checkbox
//     and is copied to the same path in the project when applied ('library add --kind', 'library import').
//   - The library is read again whenever this page is open (files dropped into the folder by hand show up too).
//   - Personal guidance (tools/dwookit_personal.py): the built-in packs that ship with dwookit (<dwookit>/packs, e.g.
//     best-practice; each can be turned off on this PC) and the user's own pack (<dwookit>/personal). Every connected
//     project always gets them, for Claude Code, Copilot and Codex, in personal places only (CLAUDE.local.md,
//     .claude/settings.local.json, .codex/config.toml and hooks.json, git-excluded copies). Team files (committed
//     CLAUDE.md, AGENTS.md, ...) are never touched.
//   - Uninstall removes everything dwookit put into the project for this (lens_agent.py remove).
#pragma once

#include "app.h"

namespace agentlib
{
struct Item
{
	std::string name, title, description, applyTo;
	int files = 0;
	uintmax_t bytes = 0;
};

// Reserved agent folders; keep in step with RESERVED in tools/lens_library.py (tests compare the ids).
struct Kind
{
	const char* id;
	const char* agent;    // claude | copilot | gemini | codex,gemini | both (any agent)
	const char* label;
	const char* dir;      // folder in the library and in the project ("" = the root)
	const char* glob;     // "**/*.md" any depth, "*.prompt.md" this folder, "*/SKILL.md" skill folders, or a file name
	const char* hint;     // tooltip: what the agent does with it
};
static const Kind kKinds[] = {
	{ "agents-md", "both", "AGENTS.md", "", "AGENTS.md", "저장소 루트의 에이전트 안내. Codex와 Copilot이 읽습니다. 고르면 dwookit가 Codex용으로 만드는 AGENTS.md 대신 이 파일을 넣습니다." },
	{ "agents-skills", "codex,gemini", "스킬", ".agents/skills", "*/SKILL.md", "Codex와 Gemini CLI가 함께 읽는 스킬 폴더 (SKILL.md가 있는 폴더)." },
	{ "gemini-md", "gemini", "GEMINI.md", "", "GEMINI.md", "Gemini CLI가 세션마다 읽는 프로젝트 지침. 고르면 dwookit가 만드는 GEMINI.md 대신 이 파일을 넣습니다." },
	{ "claude-md", "claude", "CLAUDE.md", "", "CLAUDE.md", "Claude Code가 세션마다 읽는 프로젝트 지침. 프로젝트에 이미 있으면 건드리지 않습니다." },
	{ "claude-rules", "claude", "규칙", ".claude/rules", "**/*.md", "주제별 규칙 파일. 앞머리 paths가 있으면 그 파일을 다룰 때만 읽습니다." },
	{ "claude-skills", "claude", "스킬", ".claude/skills", "*/SKILL.md", "필요할 때 불러 쓰는 작업 절차 (SKILL.md가 있는 폴더)." },
	{ "claude-agents", "claude", "서브 에이전트", ".claude/agents", "**/*.md", "일을 맡길 서브 에이전트 정의 (앞머리 name, description)." },
	{ "claude-commands", "claude", "명령", ".claude/commands", "**/*.md", "/이름으로 부르는 명령 (스킬로 합쳐진 이전 방식)." },
	{ "claude-hooks", "claude", "훅", ".claude/hooks", "*.json", "{\"hooks\": {...}} 파일. 적용하면 .claude/settings.local.json의 hooks에 합치고, 같은 이름의 폴더(스크립트)는 .claude/hooks에 복사합니다." },
	{ "copilot-md", "copilot", "copilot-instructions.md", ".github", "copilot-instructions.md", "저장소 전체 지침. 프로젝트에 이미 있으면 건드리지 않습니다." },
	{ "copilot-instructions", "copilot", "지침", ".github/instructions", "**/*.instructions.md", "경로별 지침 (앞머리 applyTo, 없으면 올릴 때 \"**\")." },
	{ "copilot-prompts", "copilot", "프롬프트", ".github/prompts", "*.prompt.md", "VS Code 채팅에서 /이름으로 부르는 프롬프트 파일." },
	{ "copilot-agents", "copilot", "사용자 지정 에이전트", ".github/agents", "*.md", "사용자 지정 에이전트 (*.agent.md, 앞머리 description)." },
	{ "copilot-skills", "copilot", "스킬", ".github/skills", "*/SKILL.md", "에이전트 스킬 (SKILL.md가 있는 폴더, name은 폴더 이름과 같아야 함)." },
	{ "copilot-hooks", "copilot", "훅", ".github/hooks", "*.json", "{\"version\": 1, \"hooks\": {...}} 파일. 같은 이름의 폴더(스크립트)도 함께 복사합니다." },
};

// The agents dwookit writes for; keep in step with AGENTS in tools/dwookit_context.py.
struct Agent
{
	const char* id;
	const char* name;
	const char* hint;
};
static const Agent kAgents[] = {
	{ "claude", "Claude Code", "CLAUDE.local.md에 dwookit 안내와 지침서를 연결하고, 스킬을 .claude/skills에 넣습니다." },
	{ "copilot", "GitHub Copilot", ".github/instructions에 안내와 지침서를, .github/skills에 스킬을 넣습니다 (VS Code, Visual Studio, JetBrains IDE의 Copilot 채팅, Copilot CLI). 개인 지침의 훅은 Copilot이 함께 읽는 .claude/settings.local.json에 넣습니다." },
	{ "codex", "Codex", "프로젝트에 AGENTS.md가 없으면 dwookit 안내를 담아 만들고, 있으면(팀 지침) 건드리지 않고 개인 파일 .codex/config.toml로 알립니다. 스킬은 .agents/skills, 개인 지침의 훅은 .codex/hooks.json에 넣습니다." },
	{ "gemini", "Gemini CLI", "프로젝트에 GEMINI.md가 없으면 dwookit 안내를 @로 불러오게 만들고, 스킬을 .agents/skills에 넣습니다." },
};

struct FileItem
{
	std::string path, kind, name, title, description;
	int files = 0;
	uintmax_t bytes = 0;
};

struct State
{
	fs::path root;                       // library folder that was scanned
	std::vector<Item> instructions, skills;
	std::vector<FileItem> files;         // reserved agent folders
	std::set<std::string> defI, defS, defF;   // library defaults
	std::set<std::string> defT = { "claude", "copilot" };   // agents a project gets when connected
	fs::path personalRoot;               // the personal pack (always applied)
	std::vector<Item> pInstructions, pSkills, pHooks;   // pHooks: description holds the hook events
	struct Pack
	{
		std::string name, title;         // title: README.md's first heading
		bool on = true;                  // off: <personal>/settings.json {"packs": {"<name>": false}}
		std::vector<Item> instructions, skills, hooks;
	};
	fs::path packsRoot;                  // built-in packs that ship with dwookit
	std::vector<Pack> packs;
	double scannedAt = -100;
	bool wasRunning = false;
	// connected project: what it has (agent.json) and the edit in progress
	fs::path project;
	std::set<std::string> curI, curS, selI, selS, curF, selF;
	std::set<std::string> curT = { "claude", "copilot" }, selT = { "claude", "copilot" };
	bool hasSelection = false;           // agent.json already holds a selection
	std::string confirmKind, confirmName;
	bool openConfirm = false;
};

static State& St()
{
	static State s;
	return s;
}

static fs::path LibraryRoot(const App& app)
{
	wchar_t buf[1024];
	DWORD n = GetEnvironmentVariableW(L"DWOOKIT_LIBRARY", buf, 1024);
	if (n > 0 && n < 1024) return fs::path(buf);
	return app.home / "library";
}

static fs::path PersonalRoot(const App& app)
{
	wchar_t buf[1024];
	DWORD n = GetEnvironmentVariableW(L"DWOOKIT_PERSONAL", buf, 1024);
	if (n > 0 && n < 1024) return fs::path(buf);
	return app.home / "personal";
}

static fs::path PacksRoot(const App& app)
{
	wchar_t buf[1024];
	DWORD n = GetEnvironmentVariableW(L"DWOOKIT_PACKS", buf, 1024);
	if (n > 0 && n < 1024) return fs::path(buf);
	return app.home / "packs";
}

// Front matter value (key: value, quotes stripped) and the body after it.
static std::string FrontValue(const std::string& text, const char* key, std::string* body = nullptr)
{
	std::string t = text;
	if (t.size() >= 3 && (unsigned char)t[0] == 0xEF) t.erase(0, 3);
	std::string value;
	size_t bodyAt = 0;
	if (t.rfind("---", 0) == 0)
	{
		size_t end = t.find("\n---", 3);
		if (end != std::string::npos)
		{
			std::istringstream in(t.substr(t.find('\n') + 1, end - t.find('\n') - 1));
			std::string line, k = std::string(key) + ":";
			while (std::getline(in, line))
			{
				if (!line.empty() && line.back() == '\r') line.pop_back();
				if (line.rfind(k, 0) != 0) continue;
				value = line.substr(k.size());
				value.erase(0, value.find_first_not_of(" \t"));
				if (value.size() >= 2 && (value.front() == '"' || value.front() == '\'') && value.back() == value.front())
					value = value.substr(1, value.size() - 2);
			}
			bodyAt = t.find('\n', end + 4);
			bodyAt = bodyAt == std::string::npos ? t.size() : bodyAt + 1;
		}
	}
	if (body) *body = t.substr(bodyAt);
	return value;
}

static std::string FirstLine(const std::string& body, bool headingOnly)
{
	std::istringstream in(body);
	std::string line;
	while (std::getline(in, line))
	{
		if (!line.empty() && line.back() == '\r') line.pop_back();
		size_t a = line.find_first_not_of(" \t");
		if (a == std::string::npos) continue;
		line = line.substr(a);
		if (headingOnly)
		{
			if (line.rfind("# ", 0) == 0) return line.substr(2);
			continue;
		}
		if (line.rfind("<!--", 0) == 0 || line.rfind("```", 0) == 0) continue;
		size_t h = line.find_first_not_of('#');
		if (h == std::string::npos) continue;
		line = line.substr(h);
		line.erase(0, line.find_first_not_of(' '));
		if (!line.empty()) return line.substr(0, 200);
	}
	return "";
}

static std::set<std::string> NameSet(const json& j)
{
	std::set<std::string> out;
	if (j.is_array())
		for (auto& v : j)
			if (v.is_string()) out.insert(v.get<std::string>());
	return out;
}

static bool EndsWith(const std::string& s, const std::string& end)
{
	return s.size() >= end.size() && s.compare(s.size() - end.size(), end.size(), end) == 0;
}

// Files (or skill folders) of one kind under the library, as library-relative paths.
static void ScanKind(const fs::path& root, const Kind& k, std::vector<FileItem>& out)
{
	std::error_code ec;
	std::string glob = k.glob;
	fs::path dir = *k.dir ? root / fs::u8path(k.dir) : root;
	auto add = [&](const fs::path& p, const fs::path& main, bool folder)
	{
		FileItem it;
		it.path = PathUtf8(p.lexically_relative(root));
		std::replace(it.path.begin(), it.path.end(), '\\', '/');
		if (it.path.find("/.dwookit-managed") != std::string::npos) return;
		it.kind = k.id;
		it.name = PathUtf8(p.filename());
		std::string text = ReadText(main), body;
		if (main.extension() == ".md")
		{
			it.description = FrontValue(text, "description", &body);
			it.title = FrontValue(text, "name");
			if (it.description.empty()) it.description = FirstLine(body, false);
		}
		else
		{
			try
			{
				json j = json::parse(text);
				std::string events;
				for (auto& [e, v] : Obj(j, "hooks").items()) events += (events.empty() ? "" : ", ") + e;
				it.description = events.empty() ? "" : "이벤트: " + events;
			}
			catch (...) { it.description = "JSON을 읽을 수 없습니다"; }
		}
		auto count = [&](const fs::path& d)
		{
			for (auto& f : fs::recursive_directory_iterator(d, ec))
				if (f.is_regular_file(ec)) { it.files++; it.bytes += f.file_size(ec); }
		};
		if (folder) count(p);
		else { it.files = 1; it.bytes = fs::file_size(p, ec); }
		if (std::string(k.id).find("hooks") != std::string::npos && fs::is_directory(p.parent_path() / p.stem(), ec)) count(p.parent_path() / p.stem());
		out.push_back(it);
	};
	if (!fs::is_directory(dir, ec)) return;
	if (glob == "*/SKILL.md")
	{
		for (auto& e : fs::directory_iterator(dir, ec))
			if (e.is_directory(ec) && fs::exists(e.path() / "SKILL.md", ec)) add(e.path(), e.path() / "SKILL.md", true);
		return;
	}
	bool deep = glob.rfind("**/", 0) == 0;
	std::string pat = deep ? glob.substr(3) : glob;
	bool suffix = !pat.empty() && pat[0] == '*';
	std::string end = suffix ? pat.substr(1) : pat;
	auto take = [&](const fs::path& f) { std::string n = PathUtf8(f.filename()); return suffix ? EndsWith(n, end) && n.size() > end.size() : n == end; };
	if (deep)
	{
		for (auto& e : fs::recursive_directory_iterator(dir, ec))
			if (e.is_regular_file(ec) && take(e.path())) add(e.path(), e.path(), false);
	}
	else
	{
		for (auto& e : fs::directory_iterator(dir, ec))
			if (e.is_regular_file(ec) && take(e.path())) add(e.path(), e.path(), false);
	}
}

// What a project gets without a choice in library.json; tools/lens_library.py default_targets decides the same:
// Claude Code and Copilot, and Codex and Gemini CLI when this PC has them (~/.codex or CODEX_HOME, ~/.gemini, or on
// PATH). DWOOKIT_AGENTS fixes the answer.
static std::set<std::string> DefaultAgents()
{
	wchar_t buf[1024];
	DWORD n = GetEnvironmentVariableW(L"DWOOKIT_AGENTS", buf, 1024);
	if (n > 0 && n < 1024)
	{
		std::set<std::string> out;
		std::string v = PathUtf8(fs::path(buf)), item;
		std::istringstream in(v);
		while (std::getline(in, item, ','))
		{
			item.erase(0, item.find_first_not_of(" \t"));
			item.erase(item.find_last_not_of(" \t") + 1);
			if (!item.empty() && item != "none") out.insert(item);
		}
		return out;
	}
	std::set<std::string> out = { "claude", "copilot" };
	fs::path home;
	if (GetEnvironmentVariableW(L"USERPROFILE", buf, 1024) > 0) home = fs::path(buf);
	std::error_code ec;
	auto onPath = [&](const wchar_t* exe) { wchar_t found[MAX_PATH]; return SearchPathW(nullptr, exe, nullptr, MAX_PATH, found, nullptr) > 0; };
	if (GetEnvironmentVariableW(L"CODEX_HOME", buf, 1024) > 0 || fs::is_directory(home / ".codex", ec) || onPath(L"codex.exe") || onPath(L"codex.cmd"))
		out.insert("codex");
	if (fs::is_directory(home / ".gemini", ec) || onPath(L"gemini.exe") || onPath(L"gemini.cmd"))
		out.insert("gemini");
	return out;
}

static void Scan(App& app, bool force)
{
	State& s = St();
	fs::path root = LibraryRoot(app);
	bool running = app.runner.running;
	bool finished = s.wasRunning && !running;
	s.wasRunning = running;
	if (!force && !finished && root == s.root && s.project == app.project && ImGui::GetTime() - s.scannedAt < 3.0) return;
	s.scannedAt = ImGui::GetTime();
	s.root = root;
	s.instructions.clear();
	s.skills.clear();
	std::error_code ec;
	if (fs::is_directory(root / "instructions", ec))
		for (auto& e : fs::directory_iterator(root / "instructions", ec))
		{
			if (!e.is_regular_file(ec) || e.path().extension() != ".md") continue;
			std::string body, text = ReadText(e.path());
			Item it;
			it.name = PathUtf8(e.path().stem());
			it.description = FrontValue(text, "description", &body);
			it.applyTo = FrontValue(text, "applyTo");
			it.title = FrontValue(text, "title");
			if (it.title.empty()) it.title = FirstLine(body, true);
			if (it.description.empty()) it.description = FirstLine(body, false);
			it.files = 1;
			it.bytes = e.file_size(ec);
			s.instructions.push_back(it);
		}
	if (fs::is_directory(root / "skills", ec))
		for (auto& e : fs::directory_iterator(root / "skills", ec))
		{
			if (!e.is_directory(ec) || !fs::exists(e.path() / "SKILL.md", ec)) continue;
			std::string body, text = ReadText(e.path() / "SKILL.md");
			Item it;
			it.name = PathUtf8(e.path().filename());
			it.description = FrontValue(text, "description", &body);
			if (it.description.empty()) it.description = FirstLine(body, false);
			for (auto& f : fs::recursive_directory_iterator(e.path(), ec))
				if (f.is_regular_file(ec)) { it.files++; it.bytes += f.file_size(ec); }
			s.skills.push_back(it);
		}
	// the library mirrors the agents' reserved folders: make them so files can be dropped in by hand
	s.files.clear();
	for (auto& k : kKinds)
	{
		if (*k.dir) fs::create_directories(root / fs::u8path(k.dir), ec);
		ScanKind(root, k, s.files);
	}
	fs::create_directories(root / "instructions", ec);
	fs::create_directories(root / "skills", ec);
	std::sort(s.files.begin(), s.files.end(), [](const FileItem& a, const FileItem& b) { return a.path < b.path; });
	auto byName = [](const Item& a, const Item& b) { return a.name < b.name; };
	std::sort(s.instructions.begin(), s.instructions.end(), byName);
	std::sort(s.skills.begin(), s.skills.end(), byName);

	// personal guidance: the built-in packs and the personal pack, same names as tools/dwookit_personal.py collect()
	auto scanPack = [&](const fs::path& pr, std::vector<Item>& ins, std::vector<Item>& sks, std::vector<Item>& hks) {
		ins.clear();
		sks.clear();
		hks.clear();
		if (fs::is_directory(pr / "instructions", ec))
			for (auto& e : fs::directory_iterator(pr / "instructions", ec))
			{
				if (!e.is_regular_file(ec) || e.path().extension() != ".md") continue;
				std::string body, text = ReadText(e.path());
				Item it;
				it.name = PathUtf8(e.path().stem());
				it.description = FrontValue(text, "description", &body);
				if (it.description.empty()) it.description = FirstLine(body, false);
				ins.push_back(it);
			}
		if (fs::is_directory(pr / "skills", ec))
			for (auto& e : fs::directory_iterator(pr / "skills", ec))
			{
				if (!e.is_directory(ec) || !fs::exists(e.path() / "SKILL.md", ec)) continue;
				std::string body, text = ReadText(e.path() / "SKILL.md");
				Item it;
				it.name = PathUtf8(e.path().filename());
				it.description = FrontValue(text, "description", &body);
				if (it.description.empty()) it.description = FirstLine(body, false);
				sks.push_back(it);
			}
		if (fs::is_directory(pr / "hooks", ec))
			for (auto& e : fs::directory_iterator(pr / "hooks", ec))
			{
				if (!e.is_regular_file(ec) || e.path().extension() != ".json") continue;
				Item it;
				it.name = PathUtf8(e.path().stem());
				json h = ReadJson(e.path()).value_or(json::object());
				if (h.is_object() && h.contains("hooks") && h["hooks"].is_object())
					for (auto& ev : h["hooks"].items()) it.description += (it.description.empty() ? "" : ", ") + ev.key();
				hks.push_back(it);
			}
		std::sort(ins.begin(), ins.end(), byName);
		std::sort(sks.begin(), sks.end(), byName);
		std::sort(hks.begin(), hks.end(), byName);
	};
	s.personalRoot = PersonalRoot(app);
	scanPack(s.personalRoot, s.pInstructions, s.pSkills, s.pHooks);
	s.packsRoot = PacksRoot(app);
	s.packs.clear();
	json psettings = ReadJson(s.personalRoot / "settings.json").value_or(json::object());
	const json& off = Obj(psettings, "packs");
	if (fs::is_directory(s.packsRoot, ec))
		for (auto& e : fs::directory_iterator(s.packsRoot, ec))
		{
			if (!e.is_directory(ec)) continue;
			State::Pack p;
			p.name = PathUtf8(e.path().filename());
			p.on = !(off.is_object() && off.contains(p.name) && off[p.name].is_boolean() && !off[p.name].get<bool>());
			std::string readme = ReadText(e.path() / "README.md");
			for (size_t at = 0; at < readme.size();)
			{
				size_t nl = readme.find('\n', at);
				std::string line = readme.substr(at, nl == std::string::npos ? std::string::npos : nl - at);
				if (line.rfind("# ", 0) == 0) { p.title = line.substr(2); break; }
				if (nl == std::string::npos) break;
				at = nl + 1;
			}
			scanPack(e.path(), p.instructions, p.skills, p.hooks);
			s.packs.push_back(p);
		}
	std::sort(s.packs.begin(), s.packs.end(), [](const State::Pack& a, const State::Pack& b) { return a.name < b.name; });

	json lib = ReadJson(root / "library.json").value_or(json::object());
	const json& d = Obj(lib, "defaults");
	s.defI = NameSet(d.is_object() && d.contains("instructions") ? d["instructions"] : json());
	s.defS = NameSet(d.is_object() && d.contains("skills") ? d["skills"] : json());
	s.defF = NameSet(d.is_object() && d.contains("files") ? d["files"] : json());
	s.defT = lib.contains("targets") ? NameSet(lib["targets"]) : DefaultAgents();

	// the connected project's selection; an edit in progress survives a rescan of the same project
	bool sameProject = s.project == app.project;
	bool editing = sameProject && (s.selI != s.curI || s.selS != s.curS || s.selF != s.curF || s.selT != s.curT);
	s.project = app.project;
	json agent = ReadJson(app.project / "__dwookit" / "agent.json").value_or(json::object());
	s.hasSelection = agent.contains("instructions");
	if (s.hasSelection)
	{
		s.curI = NameSet(agent["instructions"]);
		s.curS = NameSet(agent.contains("skills") ? agent["skills"] : json());
		s.curF = NameSet(agent.contains("files") ? agent["files"] : json());
		s.curT = agent.contains("targets") ? NameSet(agent["targets"]) : s.defT;
	}
	else
	{
		s.curI = s.defI;
		s.curS = s.defS;
		s.curF = s.defF;
		s.curT = s.defT;
	}
	if (!editing) { s.selI = s.curI; s.selS = s.curS; s.selF = s.curF; s.selT = s.curT; }
}

static std::string Join(const std::set<std::string>& names)
{
	std::string out;
	for (auto& n : names) out += (out.empty() ? "" : ",") + n;
	return out.empty() ? "none" : out;
}

// Agents in the table's order, for --targets ("none" when every agent is off).
static std::string Targets(const std::set<std::string>& on)
{
	std::string t;
	for (auto& a : kAgents)
		if (on.count(a.id)) t += (t.empty() ? "" : ",") + std::string(a.id);
	return t.empty() ? "none" : t;
}

static std::string AgentNames(const std::set<std::string>& on)
{
	std::string t;
	for (auto& a : kAgents)
		if (on.count(a.id)) t += (t.empty() ? "" : ", ") + std::string(a.name);
	return t.empty() ? "에이전트 없음" : t;
}

static void SaveDefaults(App& app)
{
	State& s = St();
	json lib = ReadJson(s.root / "library.json").value_or(json::object());
	lib["defaults"] = { { "instructions", std::vector<std::string>(s.selI.begin(), s.selI.end()) },
	                    { "skills", std::vector<std::string>(s.selS.begin(), s.selS.end()) },
	                    { "files", std::vector<std::string>(s.selF.begin(), s.selF.end()) } };
	std::vector<std::string> t;
	for (auto& a : kAgents)
		if (s.selT.count(a.id)) t.push_back(a.id);
	lib["targets"] = t;
	std::error_code ec;
	fs::create_directories(s.root, ec);
	std::ofstream out(s.root / "library.json", std::ios::binary | std::ios::trunc);
	out << lib.dump(2) << "\n";
	s.defI = s.selI; s.defS = s.selS; s.defF = s.selF; s.defT = s.selT;
	s.curI = s.selI; s.curS = s.selS; s.curF = s.selF; s.curT = s.selT;
}

static std::string SizeText(uintmax_t b)
{
	return b >= 1024 * 1024 ? Fmt("%.1f MB", b / 1048576.0) : b >= 1024 ? Fmt("%.0f KB", b / 1024.0) : Fmt("%d B", (int)b);
}

static void DrawRows(App& app, const char* kind, const std::vector<Item>& items, std::set<std::string>& sel, bool idle)
{
	State& s = St();
	bool skill = std::string(kind) == "skill";
	for (auto& it : items)
	{
		ImGui::PushID((std::string(kind) + it.name).c_str());
		bool on = sel.count(it.name) > 0;
		if (ImGui::Checkbox("##on", &on))
		{
			if (on) sel.insert(it.name); else sel.erase(it.name);
			if (!app.attached) SaveDefaults(app);
		}
		ImGui::SameLine();
		ImGui::AlignTextToFramePadding();
		TextBold(it.name);
		std::string meta = skill ? Fmt("파일 %d개 · %s", it.files, SizeText(it.bytes).c_str())
		                         : (it.applyTo.empty() || it.applyTo == "**" ? std::string("모든 파일") : "적용 범위 " + it.applyTo) + " · " + SizeText(it.bytes);
		ImGui::SameLine(0, S(10));
		TextDim(meta);
		float right = ImGui::GetWindowContentRegionMax().x;
		ImGui::SameLine(right - ImGui::GetFrameHeight());
		ImGui::BeginDisabled(!idle);
		if (ToolButton(ICON_DELETE, "라이브러리에서 삭제")) { s.confirmKind = kind; s.confirmName = it.name; s.openConfirm = true; }
		ImGui::EndDisabled();
		std::string desc = !it.title.empty() && it.description.rfind(it.title, 0) != 0 ? it.title + " · " + it.description : it.description;
		if (!desc.empty())
		{
			ImGui::Indent(ImGui::GetFrameHeight() + S(8));
			ImGui::PushTextWrapPos(right - S(40));
			TextDim(desc);
			ImGui::PopTextWrapPos();
			ImGui::Unindent(ImGui::GetFrameHeight() + S(8));
		}
		ImGui::Dummy(ImVec2(0, S(2)));
		ImGui::PopID();
	}
}

static std::string Quoted(const std::set<std::string>& names)
{
	std::string j = Join(names);
	return j == "none" ? j : "\"" + j + "\"";
}

static void DrawFileRows(App& app, const Kind& k, bool idle)
{
	State& s = St();
	for (auto& it : s.files)
	{
		if (it.kind != k.id) continue;
		ImGui::PushID(it.path.c_str());
		bool on = s.selF.count(it.path) > 0;
		if (ImGui::Checkbox("##on", &on))
		{
			if (on) s.selF.insert(it.path); else s.selF.erase(it.path);
			if (!app.attached) SaveDefaults(app);
		}
		ImGui::SameLine();
		ImGui::AlignTextToFramePadding();
		std::string shown = it.path.substr(*k.dir ? strlen(k.dir) + 1 : 0);
		TextBold(shown);
		Tooltip(("프로젝트의 " + it.path + (std::string(k.glob) == "*/SKILL.md" ? "/" : "") + "에 복사합니다.").c_str());
		ImGui::SameLine(0, S(10));
		TextDim(it.files > 1 ? Fmt("파일 %d개 · %s", it.files, SizeText(it.bytes).c_str()) : SizeText(it.bytes));
		float right = ImGui::GetWindowContentRegionMax().x;
		ImGui::SameLine(right - ImGui::GetFrameHeight());
		ImGui::BeginDisabled(!idle);
		if (ToolButton(ICON_DELETE, "라이브러리에서 삭제")) { s.confirmKind = "file"; s.confirmName = it.path; s.openConfirm = true; }
		ImGui::EndDisabled();
		std::string desc = !it.title.empty() && it.description.rfind(it.title, 0) != 0 ? it.title + " · " + it.description : it.description;
		if (!desc.empty())
		{
			ImGui::Indent(ImGui::GetFrameHeight() + S(8));
			ImGui::PushTextWrapPos(right - S(40));
			TextDim(desc);
			ImGui::PopTextWrapPos();
			ImGui::Unindent(ImGui::GetFrameHeight() + S(8));
		}
		ImGui::PopID();
	}
}

// One agent's reserved folders: a line per kind (where it goes, upload) and its files with checkboxes.
static void DrawAgentFolders(App& app, const char* agent, const char* title, bool idle)
{
	State& s = St();
	int count = 0;
	for (auto& it : s.files)
		for (auto& k : kKinds)
			if (it.kind == k.id && std::string(k.agent) == agent) count++;
	SectionHeader(Fmt("%s (%d)", title, count).c_str());
	for (auto& k : kKinds)
	{
		if (std::string(k.agent) != agent) continue;
		ImGui::PushID(k.id);
		ImGui::AlignTextToFramePadding();
		TextBold(k.label);
		ImGui::SameLine(0, S(8));
		bool single = std::string(k.glob).find('*') == std::string::npos;
		std::string where = *k.dir ? std::string(k.dir) + "/" + (single ? k.glob : "") : std::string(k.glob);
		TextDim(single ? (*k.dir ? "→ " + std::string(k.dir) + "/" : std::string("→ 저장소 루트")) : "→ " + where);
		Tooltip(k.hint);
		float right = ImGui::GetWindowContentRegionMax().x;
		ImGui::SameLine(right - S(90));
		ImGui::BeginDisabled(!idle);
		bool folder = std::string(k.glob) == "*/SKILL.md";
		if (ImGui::SmallButton(ICON_ADD " 올리기..."))
		{
			fs::path p;
			std::wstring t = ToWide(std::string(k.label) + " 올리기");
			bool picked = folder ? PickOpen(g_hwnd, true, t.c_str(), p)
			                     : std::string(k.glob).find(".json") != std::string::npos ? PickOpen(g_hwnd, false, t.c_str(), p, L"훅 (*.json)", L"*.json")
			                                                                     : PickOpen(g_hwnd, false, t.c_str(), p, L"Markdown (*.md)", L"*.md;*.txt;*.markdown");
			if (picked)
			{
				app.Run(std::string("library add --kind ") + k.id + " \"" + PathUtf8(p) + "\"");
				s.scannedAt = -100;
			}
		}
		ImGui::EndDisabled();
		Tooltip((std::string(k.hint) + "\ndwookit 폴더의 library/" + where + "에 넣습니다 (프로젝트에는 적용할 때 복사).").c_str());
		ImGui::Indent(S(12));
		DrawFileRows(app, k, idle);
		ImGui::Unindent(S(12));
		ImGui::PopID();
	}
	ImGui::Dummy(ImVec2(0, S(6)));
}

static void Upload(App& app, const char* sub, const fs::path& p)
{
	app.Run(std::string("library ") + sub + " \"" + PathUtf8(p) + "\"");
	St().scannedAt = -100;
}

// One checkbox per agent. Not connected: the choice is this PC's default, applied by connect.
static void AgentCheckboxes(App& app, bool connected)
{
	State& s = St();
	for (size_t i = 0; i < sizeof(kAgents) / sizeof(kAgents[0]); ++i)
	{
		const Agent& a = kAgents[i];
		if (i) ImGui::SameLine(0, S(20));
		bool on = s.selT.count(a.id) > 0;
		if (ImGui::Checkbox(a.name, &on))
		{
			if (on) s.selT.insert(a.id); else s.selT.erase(a.id);
			if (!connected) SaveDefaults(app);
		}
		Tooltip(a.hint);
	}
}

// Personal guidance: the built-in packs (a switch each: on for every connected project unless turned off on this PC)
// and the user's own pack (fixed rows: always applied), where each item goes for each agent, and the personal folder.
static void DrawPersonal(App& app)
{
	State& s = St();
	bool idle = !app.runner.running;
	bool connected = app.hasUProject && app.attached;
	int n = (int)(s.pInstructions.size() + s.pSkills.size() + s.pHooks.size());
	for (auto& p : s.packs)
		if (p.on) n += (int)(p.instructions.size() + p.skills.size() + p.hooks.size());
	SectionHeader(Fmt("개인 지침 (%d)", n).c_str());
	ImGui::PushTextWrapPos(ImGui::GetContentRegionAvail().x);
	TextDim("연결한 모든 프로젝트에 항상 들어가는 지침서·스킬·훅입니다. dwookit 기본 지침과 내 개인 지침이 함께 들어가고, "
	        "Claude Code, GitHub Copilot, Codex가 읽는 개인 위치(CLAUDE.local.md, .claude/settings.local.json, .codex/config.toml, "
	        ".codex/hooks.json, git에서 숨긴 사본)에만 넣습니다. 팀 지침(커밋된 CLAUDE.md, AGENTS.md, GEMINI.md, "
	        ".claude/settings.json, .github/copilot-instructions.md)은 건드리지 않습니다.");
	ImGui::PopTextWrapPos();
	if (ImGui::Button(ICON_FOLDER "  개인 지침 폴더 열기"))
	{
		std::error_code ec;
		for (const char* d : { "instructions", "skills", "hooks" }) fs::create_directories(s.personalRoot / d, ec);
		OpenWithShell(s.personalRoot);
		s.scannedAt = -100;
	}
	Tooltip(("개인 지침 폴더: " + PathUtf8(s.personalRoot) + "\ninstructions/<이름>.md: 지침서 · skills/<이름>/SKILL.md: 스킬 · hooks/<이름>.json: 훅 (Claude Code 형식)"
	         "\n기본 지침과 같은 이름의 훅·스킬을 두면 이쪽이 대신 들어갑니다."
	         "\n바꾼 내용은 다음에 AI 안내를 다시 쓸 때(연결, 업데이트, 분석, 이 탭의 적용) 프로젝트에 반영됩니다."
	         "\n명령: personal").c_str());
	ImGui::Dummy(ImVec2(0, S(2)));
	const char* whereI = "Claude Code: CLAUDE.local.md · Copilot: .github/instructions · Codex: AGENTS.md, 팀 AGENTS.md가 있으면 .codex/config.toml";
	const char* whereS = "에이전트 스킬 폴더 (git에서 숨김)";
	const char* whereH = "Claude Code·Copilot: .claude/settings.local.json · Codex: .codex/hooks.json";
	auto row = [](const char* kind, const Item& it, const char* where) {
		bool on = true;
		ImGui::BeginDisabled();
		ImGui::Checkbox(("##p" + std::string(kind) + it.name).c_str(), &on);
		ImGui::EndDisabled();
		ImGui::SameLine();
		ImGui::AlignTextToFramePadding();
		TextBold(std::string(kind) + " · " + it.name);
		Tooltip(where);
		ImGui::SameLine(0, S(10));
		TextDim(it.description.empty() ? std::string(where) : it.description);
	};

	// built-in packs: a switch each
	for (auto& p : s.packs)
	{
		ImGui::PushID(p.name.c_str());
		bool on = p.on;
		ImGui::BeginDisabled(!idle);
		if (ImGui::Checkbox("##pack", &on))
		{
			app.Run(std::string("personal ") + (on ? "on " : "off ") + p.name);
			if (connected) app.Run("agent refresh");
			s.scannedAt = -100;
		}
		ImGui::EndDisabled();
		Tooltip(("dwookit에 들어 있는 기본 지침입니다. 끄면 이 PC에서 연결한 모든 프로젝트에서 빠집니다 (다음에 AI 안내를 다시 쓸 때, 연결된 프로젝트는 바로)."
		         "\n폴더: " + PathUtf8(s.packsRoot / fs::u8path(p.name)) + "\n명령: personal on|off " + p.name).c_str());
		ImGui::SameLine();
		ImGui::AlignTextToFramePadding();
		TextBold("기본 지침 · " + p.name);
		ImGui::SameLine(0, S(10));
		TextDim(p.on ? (p.title.empty() ? std::string("켜짐") : p.title) : std::string("꺼짐: 프로젝트에 넣지 않습니다"));
		if (p.on)
		{
			ImGui::Indent(S(24));
			for (auto& it : p.instructions) row("지침서", it, whereI);
			for (auto& it : p.skills) row("스킬", it, whereS);
			for (auto& it : p.hooks) row("훅", it, whereH);
			ImGui::Unindent(S(24));
		}
		ImGui::PopID();
	}

	// the user's own pack: always applied
	for (auto& it : s.pInstructions) row("지침서", it, whereI);
	for (auto& it : s.pSkills) row("스킬", it, whereS);
	for (auto& it : s.pHooks) row("훅", it, whereH);
	if (s.pInstructions.empty() && s.pSkills.empty() && s.pHooks.empty())
		TextDim("내 개인 지침이 없습니다. 폴더의 instructions, skills, hooks에 파일을 넣으면 모든 프로젝트에 항상 적용됩니다.");
}

// The project page before connecting: which agents get dwookit's guidance and the installed tools' skills.
static void DrawAgentSwitches(App& app)
{
	Scan(app, false);
	ImGui::AlignTextToFramePadding();
	TextBold("AI 에이전트");
	ImGui::SameLine(0, S(12));
	AgentCheckboxes(app, false);
	TextDim("연결하면 켠 에이전트의 예약 폴더에 dwookit 안내와 설치한 도구의 스킬을 넣고, 도구를 제거하거나 연결을 해제하면 지웁니다. "
	        "이 PC에서 쓰는 에이전트는 미리 켜져 있습니다. 지침서·스킬은 AI 지침·스킬 탭에서 고릅니다.");
}

static void Draw(App& app)
{
	State& s = St();
	Scan(app, false);
	bool idle = !app.runner.running;
	bool connected = app.hasUProject && app.attached;

	ImGui::BeginChild("agentlib", ImVec2(0, 0), ImGuiChildFlags_None);
	ImGui::PushTextWrapPos(ImGui::GetContentRegionAvail().x);
	TextDim("켠 에이전트(Claude Code, GitHub Copilot, Codex, Gemini CLI)가 이 프로젝트에서 따를 지침서와 쓸 스킬을 고릅니다. 지침서는 에이전트가 항상 읽는 규칙, "
	        "스킬은 필요할 때 불러 쓰는 작업 절차입니다. 파일은 dwookit 폴더의 library에 올려 두고 프로젝트마다 골라 적용하며, "
	        "연결을 해제하면 프로젝트에서 모두 지워집니다(library는 남음).");
	ImGui::PopTextWrapPos();
	ImGui::Dummy(ImVec2(0, S(4)));
	if (ImGui::Button(ICON_FOLDER "  라이브러리 폴더 열기")) { std::error_code ec; fs::create_directories(s.root, ec); OpenWithShell(s.root); }
	Tooltip(("dwookit 폴더의 library: " + PathUtf8(s.root) + "\n.claude, .github 아래 예약 폴더에 파일을 직접 넣어도 목록에 나옵니다.").c_str());
	ImGui::SameLine();
	ImGui::BeginDisabled(!idle);
	if (ImGui::Button(ICON_DOWNLOAD "  폴더·ZIP에서 가져오기..."))
	{
		fs::path p;
		if (PickOpen(g_hwnd, true, L".claude, .github, AGENTS.md가 있는 폴더 (저장소 루트)", p)) { app.Run("library import \"" + PathUtf8(p) + "\""); s.scannedAt = -100; }
	}
	ImGui::EndDisabled();
	Tooltip("다른 저장소나 팀 폴더의 예약 폴더(AGENTS.md, CLAUDE.md, .claude/..., .github/...)에 있는 파일을 모두 library로 가져옵니다.");
	ImGui::SameLine();
	if (ToolButton(ICON_REFRESH, "library 다시 읽기")) Scan(app, true);
	ImGui::Dummy(ImVec2(0, S(6)));

	// agents
	SectionHeader("적용할 에이전트");
	AgentCheckboxes(app, connected);
	ImGui::Dummy(ImVec2(0, S(8)));

	// personal pack: always applied, personal places only
	DrawPersonal(app);
	ImGui::Dummy(ImVec2(0, S(8)));

	// instructions
	SectionHeader(Fmt("지침서 (%d)", (int)s.instructions.size()).c_str());
	ImGui::BeginDisabled(!idle);
	if (ImGui::Button(ICON_ADD "  지침서 올리기..."))
	{
		fs::path p;
		if (PickOpen(g_hwnd, false, L"올릴 지침서 (Markdown)", p, L"지침서 (*.md, *.txt)", L"*.md;*.txt;*.markdown")) Upload(app, "add-instruction", p);
	}
	ImGui::EndDisabled();
	ImGui::SameLine(0, S(10));
	ImGui::AlignTextToFramePadding();
	TextDim("Markdown 파일. 앞머리(front matter)의 applyTo가 있으면 Copilot 적용 범위로 씁니다.");
	ImGui::Dummy(ImVec2(0, S(4)));
	bool fixedOn = true;
	ImGui::BeginDisabled();
	ImGui::Checkbox("##agentmd", &fixedOn);
	ImGui::EndDisabled();
	ImGui::SameLine();
	ImGui::AlignTextToFramePadding();
	TextBold("dwookit 기본 지침 (AGENT.md)");
	ImGui::SameLine(0, S(10));
	TextDim("항상 적용 · 블루프린트 의사코드 읽는 법, 산출물 형식, 검사 명령");
	DrawRows(app, "instruction", s.instructions, s.selI, idle);
	if (s.instructions.empty()) TextDim("올린 지침서가 없습니다. 팀 코딩 규칙, 폴더·이름 규칙 같은 문서를 올리세요.");
	ImGui::Dummy(ImVec2(0, S(8)));

	// skills
	SectionHeader(Fmt("스킬 (%d)", (int)s.skills.size()).c_str());
	ImGui::BeginDisabled(!idle);
	if (ImGui::Button(ICON_ADD "  스킬 폴더 올리기..."))
	{
		fs::path p;
		if (PickOpen(g_hwnd, true, L"SKILL.md가 있는 스킬 폴더 선택", p)) Upload(app, "add-skill", p);
	}
	ImGui::SameLine();
	if (ImGui::Button("ZIP·SKILL.md 올리기..."))
	{
		fs::path p;
		if (PickOpen(g_hwnd, false, L"스킬 ZIP 또는 SKILL.md", p, L"스킬 (*.zip, SKILL.md)", L"*.zip;SKILL.md;*.md")) Upload(app, "add-skill", p);
	}
	ImGui::EndDisabled();
	ImGui::SameLine(0, S(10));
	ImGui::AlignTextToFramePadding();
	TextDim("SKILL.md와 딸린 파일. 이름·설명이 없으면 올릴 때 채웁니다.");
	ImGui::Dummy(ImVec2(0, S(4)));
	DrawRows(app, "skill", s.skills, s.selS, idle);
	if (s.skills.empty()) TextDim("올린 스킬이 없습니다. 블루프린트 리뷰, 패키지 점검처럼 반복하는 작업 절차를 스킬로 올리세요.");
	ImGui::Dummy(ImVec2(0, S(10)));

	// the agents' reserved folders, copied to the same paths
	ImGui::PushTextWrapPos(ImGui::GetContentRegionAvail().x);
	TextDim("아래는 각 에이전트가 저장소에서 읽는 예약 폴더입니다. 체크한 파일은 프로젝트의 같은 경로에 복사되고, 폴더가 없으면 만듭니다. "
	        "프로젝트에 이미 있는 파일(dwookit가 넣지 않은 것)이나 git이 추적하는 파일은 덮어쓰지 않습니다.");
	ImGui::PopTextWrapPos();
	ImGui::Dummy(ImVec2(0, S(4)));
	DrawAgentFolders(app, "both", "공통 (모든 에이전트)", idle);
	if (s.selT.count("claude")) DrawAgentFolders(app, "claude", "Claude Code 예약 폴더", idle);
	if (s.selT.count("copilot")) DrawAgentFolders(app, "copilot", "GitHub Copilot 예약 폴더", idle);
	if (s.selT.count("codex") || s.selT.count("gemini")) DrawAgentFolders(app, "codex,gemini", "Codex · Gemini CLI 공통 예약 폴더", idle);
	if (s.selT.count("gemini")) DrawAgentFolders(app, "gemini", "Gemini CLI 예약 폴더", idle);
	ImGui::Separator();
	ImGui::Dummy(ImVec2(0, S(6)));

	// apply
	if (!app.hasUProject)
	{
		TextDim("고른 항목은 이 PC의 기본값으로 저장되어, 프로젝트를 연결할 때 적용됩니다.");
	}
	else if (!connected)
	{
		TextDim("이 프로젝트는 연결되지 않았습니다. 고른 항목은 기본값으로 저장되어 연결할 때 적용됩니다.");
		ImGui::BeginDisabled(!idle || app.legacyAttached);
		if (PrimaryButton("연결하고 적용"))
			app.Run("connect --instructions " + Join(s.selI) + " --skills " + Join(s.selS) + " --files " + Quoted(s.selF) + " --targets " + Targets(s.selT));
		ImGui::EndDisabled();
	}
	else
	{
		bool dirty = s.selI != s.curI || s.selS != s.curS || s.selF != s.curF || s.selT != s.curT || !s.hasSelection;
		std::string now = std::string("이 프로젝트에 적용됨: ") + AgentNames(s.curT) +
		                  Fmt(" · 지침서 %d개 · 스킬 %d개 · 예약 폴더 파일 %d개", (int)s.curI.size(), (int)s.curS.size(), (int)s.curF.size()) + (s.hasSelection ? "" : " (기본값, 아직 기록 전)");
		TextDim(now);
		ImGui::BeginDisabled(!idle || !dirty);
		if (PrimaryButton("이 프로젝트에 적용"))
			app.Run("agent use --instructions " + Join(s.selI) + " --skills " + Join(s.selS) + " --files " + Quoted(s.selF) + " --targets " + Targets(s.selT));
		ImGui::SameLine();
		if (ImGui::Button("되돌리기")) { s.selI = s.curI; s.selS = s.curS; s.selF = s.curF; s.selT = s.curT; }
		ImGui::EndDisabled();
	}
	ImGui::EndChild();

	// delete confirmation
	if (s.openConfirm) { ImGui::OpenPopup("agentlib-delete"); s.openConfirm = false; }
	if (ImGui::BeginPopup("agentlib-delete"))
	{
		std::string what = s.confirmKind == "skill" ? "스킬" : s.confirmKind == "file" ? "파일" : "지침서";
		TextBold(what + " '" + s.confirmName + "' 삭제");
		ImGui::PushTextWrapPos(S(380));
		TextDim("dwookit library에서 지웁니다. 이미 적용한 프로젝트에는 선택을 바꾸거나 연결을 해제할 때까지 남습니다. 원본 파일은 그대로입니다.");
		ImGui::PopTextWrapPos();
		ImGui::Spacing();
		if (DangerButton("삭제"))
		{
			app.Run("library remove " + s.confirmKind + " \"" + s.confirmName + "\"");
			s.selI.erase(s.confirmName);
			s.selS.erase(s.confirmName);
			s.selF.erase(s.confirmName);
			s.confirmName.clear();
			ImGui::CloseCurrentPopup();
		}
		ImGui::SameLine();
		if (ImGui::Button("취소")) { s.confirmName.clear(); ImGui::CloseCurrentPopup(); }
		ImGui::EndPopup();
	}
}
} // namespace agentlib
