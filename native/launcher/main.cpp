// pywing fast-bundle launcher.
//
// Layout expected next to the executable:
//   <bundle>/launcher.conf     key=value (entry=src-pywing/main.py)
//   <bundle>/runtime/          bundled CPython (python-build-standalone)
//   <bundle>/bootstrap.py      generated launcher bootstrap (.pth/hooks/entry)
//   <bundle>/app/              project root (pywing.toml, entry, frontend)
//   <bundle>/app/site-packages pywing + third-party dependencies
//
// The launcher only locates the bundled runtime and process; all application
// logic stays in Python.

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#else
#include <climits>
#include <unistd.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif
#endif

namespace fs = std::filesystem;

namespace {

std::string trim(std::string value) {
  const char* ws = " \t\r\n";
  auto begin = value.find_first_not_of(ws);
  if (begin == std::string::npos) return {};
  auto end = value.find_last_not_of(ws);
  return value.substr(begin, end - begin + 1);
}

std::string read_conf(const fs::path& root, const std::string& key,
                      const std::string& fallback = {}) {
  std::ifstream input(root / "launcher.conf");
  if (!input) return fallback;
  std::string line;
  while (std::getline(input, line)) {
    line = trim(line);
    if (line.empty() || line[0] == '#') continue;
    auto pos = line.find('=');
    if (pos == std::string::npos) continue;
    if (trim(line.substr(0, pos)) == key) return trim(line.substr(pos + 1));
  }
  return fallback;
}

fs::path resolve_bootstrap(const fs::path& root) {
  std::error_code ec;
  const fs::path compiled = root / "bootstrap.pyc";
  if (fs::is_regular_file(compiled, ec)) return compiled;
  return root / "bootstrap.py";
}

bool entry_exists(const fs::path& entry) {
  std::error_code ec;
  if (fs::is_regular_file(entry, ec)) return true;
  fs::path compiled = entry;
  compiled.replace_extension(".pyc");
  return fs::is_regular_file(compiled, ec);
}

#ifndef _WIN32
fs::path executable_path(const char* argv0) {
  char buffer[PATH_MAX];
#ifdef __APPLE__
  uint32_t size = sizeof(buffer);
  if (_NSGetExecutablePath(buffer, &size) == 0) {
    return fs::weakly_canonical(fs::path(buffer));
  }
  if (size > 0) {
    std::vector<char> large(size);
    if (_NSGetExecutablePath(large.data(), &size) == 0) {
      return fs::weakly_canonical(fs::path(large.data()));
    }
  }
#else
  ssize_t length = readlink("/proc/self/exe", buffer, sizeof(buffer) - 1);
  if (length > 0) {
    buffer[length] = '\0';
    return fs::weakly_canonical(fs::path(buffer));
  }
#endif
  std::error_code ec;
  auto absolute = fs::absolute(fs::path(argv0 ? argv0 : "."), ec);
  return ec ? fs::path(argv0 ? argv0 : ".").parent_path()
            : fs::weakly_canonical(absolute);
}

fs::path bundle_root_from_executable(const fs::path& executable) {
  const fs::path parent = executable.parent_path();
  if (parent.filename() == "MacOS") {
    const fs::path resources = parent.parent_path() / "Resources";
    std::error_code ec;
    if (fs::is_regular_file(resources / "launcher.conf", ec)) return resources;
  }
  return parent;
}

int launch(int argc, char** argv) {
  const fs::path root =
      bundle_root_from_executable(executable_path(argc > 0 ? argv[0] : nullptr));
  const fs::path app_root = (root / read_conf(root, "app", "app")).lexically_normal();
  const std::string entry_rel = read_conf(root, "entry", "src-pywing/main.py");
  if (entry_rel.empty() || fs::path(entry_rel).is_absolute()) {
    std::cerr << "pywing launcher: invalid entry in launcher.conf: " << entry_rel
              << "\n";
    return 2;
  }
  const fs::path entry = (app_root / entry_rel).lexically_normal();
  const fs::path python = root / "runtime" / "bin" / "python3";
  const fs::path bootstrap = resolve_bootstrap(root);

  std::error_code ec;
  if (!fs::is_regular_file(python, ec)) {
    std::cerr << "pywing launcher: bundled Python not found at " << python << "\n";
    return 2;
  }
  if (!entry_exists(entry)) {
    std::cerr << "pywing launcher: app entry not found at " << entry << "\n";
    return 2;
  }
  if (!fs::is_regular_file(bootstrap, ec)) {
    std::cerr << "pywing launcher: bootstrap not found at " << bootstrap << "\n";
    return 2;
  }

  const fs::path site = app_root / "site-packages";
  std::string pythonpath = site.string();
  if (const char* existing = std::getenv("PYTHONPATH")) {
    if (*existing) pythonpath += ":" + std::string(existing);
  }
  setenv("PYTHONPATH", pythonpath.c_str(), 1);
  setenv("PYWING_PROJECT_ROOT", app_root.string().c_str(), 1);
  setenv("PYTHONNOUSERSITE", "1", 1);
  setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
  unsetenv("PYWING_DEV");
  unsetenv("PYWING_DEV_URL");

  if (!fs::exists(app_root, ec) || !fs::is_directory(app_root, ec)) {
    std::cerr << "pywing launcher: app directory not found at " << app_root << "\n";
    return 2;
  }
  fs::current_path(app_root, ec);

  std::vector<std::string> args;
  args.push_back(python.string());
  args.push_back("-B");
  args.push_back("-s");
  args.push_back(bootstrap.string());
  for (int i = 1; i < argc; ++i) args.push_back(argv[i]);

  std::vector<char*> raw_args;
  raw_args.reserve(args.size() + 1);
  for (auto& arg : args) raw_args.push_back(arg.data());
  raw_args.push_back(nullptr);

  execv(python.c_str(), raw_args.data());
  std::perror("pywing launcher: failed to start bundled Python");
  return 127;
}
#else
std::wstring quote_arg(const std::wstring& arg) {
  if (!arg.empty() && arg.find_first_of(L" \t\n\v\"") == std::wstring::npos) {
    return arg;
  }
  std::wstring out = L"\"";
  for (auto it = arg.begin();; ++it) {
    size_t backslashes = 0;
    while (it != arg.end() && *it == L'\\') {
      ++backslashes;
      ++it;
    }
    if (it == arg.end()) {
      out.append(backslashes * 2, L'\\');
      break;
    }
    if (*it == L'"') {
      out.append(backslashes * 2 + 1, L'\\');
      out.push_back(L'"');
    } else {
      out.append(backslashes, L'\\');
      out.push_back(*it);
    }
  }
  out.push_back(L'"');
  return out;
}

std::wstring to_wide(const std::string& text) {
  if (text.empty()) return {};
  int length = MultiByteToWideChar(CP_UTF8, 0, text.data(), (int)text.size(),
                                   nullptr, 0);
  std::wstring out(length, L'\0');
  MultiByteToWideChar(CP_UTF8, 0, text.data(), (int)text.size(), out.data(),
                      length);
  return out;
}

std::wstring get_env(const wchar_t* name) {
  DWORD length = GetEnvironmentVariableW(name, nullptr, 0);
  if (length == 0) return {};
  std::wstring value(length, L'\0');
  DWORD written = GetEnvironmentVariableW(name, value.data(), length);
  value.resize(written);
  return value;
}

int run_windows() {
  wchar_t module[32768];
  DWORD module_len = GetModuleFileNameW(nullptr, module, 32768);
  if (module_len == 0 || module_len >= 32768) return 2;
  const fs::path root = fs::path(module).parent_path();
  const fs::path app_root =
      (root / to_wide(read_conf(root, "app", "app"))).lexically_normal();
  const std::string entry_rel = read_conf(root, "entry", "src-pywing/main.py");
  if (entry_rel.empty() || fs::path(entry_rel).is_absolute()) {
    MessageBoxW(nullptr, L"pywing launcher: invalid entry in launcher.conf",
                L"pywing", MB_ICONERROR);
    return 2;
  }
  const fs::path entry = (app_root / to_wide(entry_rel)).lexically_normal();
  const bool console_app = read_conf(root, "console") == "1";
  fs::path python = root / L"runtime" / L"python.exe";
  if (!console_app) {
    const fs::path pythonw = root / L"runtime" / L"pythonw.exe";
    if (std::filesystem::is_regular_file(pythonw)) python = pythonw;
  }
  const fs::path bootstrap = resolve_bootstrap(root);
  std::error_code ec;
  if (!fs::is_regular_file(python, ec)) {
    MessageBoxW(nullptr, (L"pywing launcher: bundled Python not found at " +
                          python.wstring()).c_str(),
                L"pywing", MB_ICONERROR);
    return 2;
  }
  if (!entry_exists(entry)) {
    MessageBoxW(nullptr, (L"pywing launcher: app entry not found at " +
                          entry.wstring()).c_str(),
                L"pywing", MB_ICONERROR);
    return 2;
  }
  if (!fs::is_regular_file(bootstrap, ec)) {
    MessageBoxW(nullptr, (L"pywing launcher: bootstrap not found at " +
                          bootstrap.wstring()).c_str(),
                L"pywing", MB_ICONERROR);
    return 2;
  }

  const fs::path site = app_root / L"site-packages";
  std::wstring pythonpath = site.wstring();
  for (const wchar_t* extra : {L"win32", L"win32\\lib", L"Pythonwin"}) {
    const fs::path candidate = site / extra;
    if (fs::is_directory(candidate, ec)) {
      pythonpath += L";" + candidate.wstring();
    }
  }
  std::wstring existing = get_env(L"PYTHONPATH");
  if (!existing.empty()) pythonpath += L";" + existing;
  SetEnvironmentVariableW(L"PYTHONPATH", pythonpath.c_str());
  const fs::path pywin32_bin = site / L"pywin32_system32";
  if (fs::is_directory(pywin32_bin, ec)) {
    std::wstring path = pywin32_bin.wstring();
    std::wstring old_path = get_env(L"PATH");
    if (!old_path.empty()) path += L";" + old_path;
    SetEnvironmentVariableW(L"PATH", path.c_str());
  }
  SetEnvironmentVariableW(L"PYWING_PROJECT_ROOT", app_root.c_str());
  SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
  SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1");
  SetEnvironmentVariableW(L"PYWING_DEV", nullptr);
  SetEnvironmentVariableW(L"PYWING_DEV_URL", nullptr);
  SetCurrentDirectoryW(app_root.c_str());

  std::wstring command = quote_arg(python.wstring()) + L" -B -s " +
                         quote_arg(bootstrap.wstring());
  int argc = 0;
  LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
  if (argv) {
    for (int i = 1; i < argc; ++i) {
      command += L" " + quote_arg(argv[i]);
    }
    LocalFree(argv);
  }

  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION process{};
  std::wstring mutable_command = command;
  const DWORD flags = console_app ? 0 : CREATE_NO_WINDOW;
  if (!CreateProcessW(python.c_str(), mutable_command.data(), nullptr, nullptr,
                      FALSE, flags, nullptr, app_root.c_str(), &startup,
                      &process)) {
    MessageBoxW(nullptr, L"pywing launcher: failed to start bundled Python",
                L"pywing", MB_ICONERROR);
    return 127;
  }
  WaitForSingleObject(process.hProcess, INFINITE);
  DWORD code = 1;
  GetExitCodeProcess(process.hProcess, &code);
  CloseHandle(process.hThread);
  CloseHandle(process.hProcess);
  return static_cast<int>(code);
}
#endif

}  // namespace

#ifndef _WIN32
int main(int argc, char** argv) { return launch(argc, argv); }
#else
int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
  return run_windows();
}
#endif
