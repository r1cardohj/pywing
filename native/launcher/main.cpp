// pywing fast-bundle launcher.
//
// Layout expected next to the executable:
//   <bundle>/launcher.conf     key=value (entry=src-pywing/main.py)
//   <bundle>/runtime/          bundled CPython (python-build-standalone)
//   <bundle>/bootstrap.py      generated launcher bootstrap (.pth/hooks/entry)
//   <bundle>/app/              project root (pywing.toml, entry, frontend)
//   <bundle>/app/site-packages pywing + third-party dependencies
//
// Unix launchers exec the bundled interpreter. The Windows launcher loads
// python3*.dll from the runtime directory and runs the bootstrap on its own
// main thread, so a packaged app is a single process.

#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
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
using Py_ssize_t = ptrdiff_t;

struct PyStatus {
  enum { _PyStatus_TYPE_OK = 0, _PyStatus_TYPE_ERROR = 1, _PyStatus_TYPE_EXIT = 2 } _type;
  const char* func;
  const char* err_msg;
  int exitcode;
};

struct PyWideStringList {
  Py_ssize_t length;
  wchar_t** items;
};

// python-build-standalone Windows builds keep the GIL and are release builds,
// so the layouts below omit Py_GIL_DISABLED, Py_DEBUG, and Py_STATS fields.
// Field order follows CPython's public PyConfig for each minor version.
struct PyConfig312 {
  int _config_init;
  int isolated;
  int use_environment;
  int dev_mode;
  int install_signal_handlers;
  int use_hash_seed;
  unsigned long hash_seed;
  int faulthandler;
  int tracemalloc;
  int perf_profiling;
  int import_time;
  int code_debug_ranges;
  int show_ref_count;
  int dump_refs;
  wchar_t* dump_refs_file;
  int malloc_stats;
  wchar_t* filesystem_encoding;
  wchar_t* filesystem_errors;
  wchar_t* pycache_prefix;
  int parse_argv;
  PyWideStringList orig_argv;
  PyWideStringList argv;
  PyWideStringList xoptions;
  PyWideStringList warnoptions;
  int site_import;
  int bytes_warning;
  int warn_default_encoding;
  int inspect;
  int interactive;
  int optimization_level;
  int parser_debug;
  int write_bytecode;
  int verbose;
  int quiet;
  int user_site_directory;
  int configure_c_stdio;
  int buffered_stdio;
  wchar_t* stdio_encoding;
  wchar_t* stdio_errors;
  int legacy_windows_stdio;
  wchar_t* check_hash_pycs_mode;
  int use_frozen_modules;
  int safe_path;
  int int_max_str_digits;
  int pathconfig_warnings;
  wchar_t* program_name;
  wchar_t* pythonpath_env;
  wchar_t* home;
  wchar_t* platlibdir;
  int module_search_paths_set;
  PyWideStringList module_search_paths;
  wchar_t* stdlib_dir;
  wchar_t* executable;
  wchar_t* base_executable;
  wchar_t* prefix;
  wchar_t* base_prefix;
  wchar_t* exec_prefix;
  wchar_t* base_exec_prefix;
  int skip_source_first_line;
  wchar_t* run_command;
  wchar_t* run_module;
  wchar_t* run_filename;
  int _install_importlib;
  int _init_main;
  int _is_python_build;
};

struct PyConfig313 {
  int _config_init;
  int isolated;
  int use_environment;
  int dev_mode;
  int install_signal_handlers;
  int use_hash_seed;
  unsigned long hash_seed;
  int faulthandler;
  int tracemalloc;
  int perf_profiling;
  int import_time;
  int code_debug_ranges;
  int show_ref_count;
  int dump_refs;
  wchar_t* dump_refs_file;
  int malloc_stats;
  wchar_t* filesystem_encoding;
  wchar_t* filesystem_errors;
  wchar_t* pycache_prefix;
  int parse_argv;
  PyWideStringList orig_argv;
  PyWideStringList argv;
  PyWideStringList xoptions;
  PyWideStringList warnoptions;
  int site_import;
  int bytes_warning;
  int warn_default_encoding;
  int inspect;
  int interactive;
  int optimization_level;
  int parser_debug;
  int write_bytecode;
  int verbose;
  int quiet;
  int user_site_directory;
  int configure_c_stdio;
  int buffered_stdio;
  wchar_t* stdio_encoding;
  wchar_t* stdio_errors;
  int legacy_windows_stdio;
  wchar_t* check_hash_pycs_mode;
  int use_frozen_modules;
  int safe_path;
  int int_max_str_digits;
  int cpu_count;
  int pathconfig_warnings;
  wchar_t* program_name;
  wchar_t* pythonpath_env;
  wchar_t* home;
  wchar_t* platlibdir;
  int module_search_paths_set;
  PyWideStringList module_search_paths;
  wchar_t* stdlib_dir;
  wchar_t* executable;
  wchar_t* base_executable;
  wchar_t* prefix;
  wchar_t* base_prefix;
  wchar_t* exec_prefix;
  wchar_t* base_exec_prefix;
  int skip_source_first_line;
  wchar_t* run_command;
  wchar_t* run_module;
  wchar_t* run_filename;
  wchar_t* sys_path_0;
  int _install_importlib;
  int _init_main;
  int _is_python_build;
};

struct PyConfig314 {
  int _config_init;
  int isolated;
  int use_environment;
  int dev_mode;
  int install_signal_handlers;
  int use_hash_seed;
  unsigned long hash_seed;
  int faulthandler;
  int tracemalloc;
  int perf_profiling;
  int remote_debug;
  int import_time;
  int code_debug_ranges;
  int show_ref_count;
  int dump_refs;
  wchar_t* dump_refs_file;
  int malloc_stats;
  wchar_t* filesystem_encoding;
  wchar_t* filesystem_errors;
  wchar_t* pycache_prefix;
  int parse_argv;
  PyWideStringList orig_argv;
  PyWideStringList argv;
  PyWideStringList xoptions;
  PyWideStringList warnoptions;
  int site_import;
  int bytes_warning;
  int warn_default_encoding;
  int inspect;
  int interactive;
  int optimization_level;
  int parser_debug;
  int write_bytecode;
  int verbose;
  int quiet;
  int user_site_directory;
  int configure_c_stdio;
  int buffered_stdio;
  wchar_t* stdio_encoding;
  wchar_t* stdio_errors;
  int legacy_windows_stdio;
  wchar_t* check_hash_pycs_mode;
  int use_frozen_modules;
  int safe_path;
  int int_max_str_digits;
  int thread_inherit_context;
  int context_aware_warnings;
  int cpu_count;
  int pathconfig_warnings;
  wchar_t* program_name;
  wchar_t* pythonpath_env;
  wchar_t* home;
  wchar_t* platlibdir;
  int module_search_paths_set;
  PyWideStringList module_search_paths;
  wchar_t* stdlib_dir;
  wchar_t* executable;
  wchar_t* base_executable;
  wchar_t* prefix;
  wchar_t* base_prefix;
  wchar_t* exec_prefix;
  wchar_t* base_exec_prefix;
  int skip_source_first_line;
  wchar_t* run_command;
  wchar_t* run_module;
  wchar_t* run_filename;
  wchar_t* sys_path_0;
  int _install_importlib;
  int _init_main;
  int _is_python_build;
};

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

std::string to_utf8(const std::wstring& text) {
  if (text.empty()) return {};
  int length = WideCharToMultiByte(CP_UTF8, 0, text.data(), (int)text.size(),
                                   nullptr, 0, nullptr, nullptr);
  std::string out(length, '\0');
  WideCharToMultiByte(CP_UTF8, 0, text.data(), (int)text.size(), out.data(),
                      length, nullptr, nullptr);
  return out;
}

bool handle_is_redirected(DWORD id) {
  HANDLE handle = GetStdHandle(id);
  if (!handle || handle == INVALID_HANDLE_VALUE) return false;
  DWORD type = GetFileType(handle);
  return type == FILE_TYPE_PIPE || type == FILE_TYPE_DISK;
}

bool stdio_is_redirected() {
  return handle_is_redirected(STD_INPUT_HANDLE) ||
         handle_is_redirected(STD_OUTPUT_HANDLE) ||
         handle_is_redirected(STD_ERROR_HANDLE);
}

void write_utf8_handle(DWORD id, const std::string& text) {
  HANDLE handle = GetStdHandle(id);
  if (!handle || handle == INVALID_HANDLE_VALUE || text.empty()) return;
  DWORD written = 0;
  WriteFile(handle, text.data(), (DWORD)text.size(), &written, nullptr);
}

void trace_step(const std::wstring& step) {
  std::wstring path = get_env(L"PYWING_LAUNCHER_TRACE");
  if (path.empty()) return;
  std::ofstream output(fs::path(path), std::ios::app);
  if (!output) return;
  output << to_utf8(step) << '\n';
}

void fail_box(const std::wstring& message) {
  trace_step(L"error: " + message);
  std::string utf8 = to_utf8(message);
  utf8.push_back('\n');
  // Redirected launches, including CI, cannot dismiss a modal dialog.
  if (stdio_is_redirected() || GetConsoleWindow() != nullptr) {
    DWORD target = handle_is_redirected(STD_ERROR_HANDLE) ? STD_ERROR_HANDLE
                                                          : STD_OUTPUT_HANDLE;
    write_utf8_handle(target, utf8);
    return;
  }
  MessageBoxW(nullptr, message.c_str(), L"pywing", MB_ICONERROR);
}

bool attach_parent_console() {
  // Keep inherited pipes and files. Reopening CONOUT$ closes those handles,
  // so a parent waiting on the process sees EOF while this process is alive.
  if (stdio_is_redirected()) return false;
  if (!AttachConsole(ATTACH_PARENT_PROCESS)) return false;
  FILE* unused = nullptr;
  freopen_s(&unused, "CONOUT$", "w", stdout);
  freopen_s(&unused, "CONOUT$", "w", stderr);
  freopen_s(&unused, "CONIN$", "r", stdin);
  return true;
}

std::wstring lower_copy(std::wstring value) {
  for (wchar_t& ch : value) {
    if (ch >= L'A' && ch <= L'Z') ch = static_cast<wchar_t>(ch - L'A' + L'a');
  }
  return value;
}

// Accept python3<minor>.dll such as python312.dll. Skip the stable-ABI
// forwarder python3.dll, which does not export the initialization API.
bool parse_python_dll_minor(const std::wstring& filename, int* minor) {
  const std::wstring name = lower_copy(filename);
  const std::wstring prefix = L"python3";
  const std::wstring suffix = L".dll";
  if (name.size() <= prefix.size() + suffix.size()) return false;
  if (name.compare(0, prefix.size(), prefix) != 0) return false;
  if (name.compare(name.size() - suffix.size(), suffix.size(), suffix) != 0) {
    return false;
  }
  const std::wstring digits =
      name.substr(prefix.size(), name.size() - prefix.size() - suffix.size());
  if (digits.empty()) return false;
  int value = 0;
  for (wchar_t ch : digits) {
    if (ch < L'0' || ch > L'9') return false;
    value = value * 10 + (ch - L'0');
    if (value > 99) return false;
  }
  *minor = value;
  return true;
}

fs::path find_python_dll(const fs::path& runtime, int* minor) {
  std::error_code ec;
  fs::path found;
  int found_minor = -1;
  for (fs::directory_iterator it(runtime, ec), end; !ec && it != end;
       it.increment(ec)) {
    if (!it->is_regular_file(ec)) continue;
    int candidate_minor = 0;
    if (!parse_python_dll_minor(it->path().filename().wstring(),
                                &candidate_minor)) {
      continue;
    }
    if (candidate_minor > found_minor) {
      found = it->path();
      found_minor = candidate_minor;
    }
  }
  if (minor) *minor = found_minor;
  return found;
}

void prepend_env_path(const wchar_t* name, const std::wstring& prefix) {
  if (prefix.empty()) return;
  std::wstring value = prefix;
  std::wstring existing = get_env(name);
  if (!existing.empty()) value += L";" + existing;
  SetEnvironmentVariableW(name, value.c_str());
}

template <typename Fn>
Fn load_symbol(HMODULE module, const char* name) {
  return reinterpret_cast<Fn>(
      reinterpret_cast<void*>(GetProcAddress(module, name)));
}

template <typename PyConfig>
int run_embedded_python(HMODULE python, const fs::path& runtime,
                        const fs::path& app_root, const fs::path& bootstrap,
                        const fs::path& launcher_exe, bool console) {
  auto init_isolated =
      load_symbol<void (*)(PyConfig*)>(python, "PyConfig_InitIsolatedConfig");
  auto config_clear = load_symbol<void (*)(PyConfig*)>(python, "PyConfig_Clear");
  auto set_string = load_symbol<PyStatus (*)(PyConfig*, wchar_t**, const wchar_t*)>(
      python, "PyConfig_SetString");
  auto set_argv =
      load_symbol<PyStatus (*)(PyConfig*, Py_ssize_t, wchar_t* const*)>(
          python, "PyConfig_SetArgv");
  auto config_read = load_symbol<PyStatus (*)(PyConfig*)>(python, "PyConfig_Read");
  auto append_path =
      load_symbol<PyStatus (*)(PyWideStringList*, const wchar_t*)>(
          python, "PyWideStringList_Append");
  auto status_exception =
      load_symbol<int (*)(PyStatus)>(python, "PyStatus_Exception");
  auto initialize = load_symbol<PyStatus (*)(const PyConfig*)>(
      python, "Py_InitializeFromConfig");
  auto run_main = load_symbol<int (*)()>(python, "Py_RunMain");
  if (!init_isolated || !config_clear || !set_string || !set_argv ||
      !config_read || !append_path || !status_exception || !initialize ||
      !run_main) {
    fail_box(L"pywing launcher: bundled Python is missing the initialization API");
    return 127;
  }

  PyConfig config{};
  init_isolated(&config);
  config.parse_argv = 0;
  config.use_environment = 0;
  config.user_site_directory = 0;
  config.site_import = 1;
  config.safe_path = 1;
  config.write_bytecode = 0;
  config.install_signal_handlers = 1;
  if (console) config.configure_c_stdio = 1;

  auto set_field = [&](wchar_t** field, const std::wstring& value) -> bool {
    PyStatus status = set_string(&config, field, value.c_str());
    if (status_exception(status)) {
      config_clear(&config);
      fail_box(L"pywing launcher: failed to configure bundled Python");
      return false;
    }
    return true;
  };

  const fs::path python_exe = runtime / L"python.exe";
  std::error_code ec;
  const bool have_python_exe = fs::is_regular_file(python_exe, ec);
  ec.clear();
  const std::wstring executable =
      have_python_exe ? python_exe.wstring() : launcher_exe.wstring();
  if (!set_field(&config.home, runtime.wstring()) ||
      !set_field(&config.program_name, launcher_exe.wstring()) ||
      !set_field(&config.executable, executable) ||
      !set_field(&config.base_executable, executable) ||
      !set_field(&config.stdlib_dir, (runtime / L"Lib").wstring()) ||
      !set_field(&config.platlibdir, L"DLLs") ||
      !set_field(&config.run_filename, bootstrap.wstring())) {
    return 2;
  }

  std::vector<std::wstring> arg_storage;
  arg_storage.push_back(bootstrap.wstring());
  int argc = 0;
  LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
  if (argv) {
    for (int i = 1; i < argc; ++i) arg_storage.emplace_back(argv[i]);
    LocalFree(argv);
  }
  std::vector<wchar_t*> raw_args;
  raw_args.reserve(arg_storage.size());
  for (auto& arg : arg_storage) raw_args.push_back(arg.data());
  PyStatus status =
      set_argv(&config, static_cast<Py_ssize_t>(raw_args.size()), raw_args.data());
  if (status_exception(status)) {
    config_clear(&config);
    fail_box(L"pywing launcher: failed to set Python arguments");
    return 2;
  }

  status = config_read(&config);
  if (status_exception(status)) {
    config_clear(&config);
    fail_box(L"pywing launcher: failed to read Python configuration");
    return 2;
  }

  std::vector<fs::path> search_paths;
  for (fs::directory_iterator it(runtime, ec), end; !ec && it != end;
       it.increment(ec)) {
    if (!it->is_regular_file(ec)) continue;
    const std::wstring name = lower_copy(it->path().filename().wstring());
    if (name.size() > 10 && name.compare(0, 6, L"python") == 0 &&
        name.compare(name.size() - 4, 4, L".zip") == 0) {
      search_paths.push_back(it->path());
    }
  }
  search_paths.push_back(runtime / L"Lib");
  search_paths.push_back(runtime / L"DLLs");
  search_paths.push_back(app_root);
  const fs::path site = app_root / L"site-packages";
  if (fs::is_directory(site, ec)) search_paths.push_back(site);
  for (const wchar_t* extra : {L"win32", L"win32\\lib", L"Pythonwin"}) {
    const fs::path candidate = site / extra;
    if (fs::is_directory(candidate, ec)) search_paths.push_back(candidate);
  }

  config.module_search_paths_set = 0;
  for (const auto& path : search_paths) {
    status = append_path(&config.module_search_paths, path.wstring().c_str());
    if (status_exception(status)) {
      config_clear(&config);
      fail_box(L"pywing launcher: failed to set Python module search paths");
      return 2;
    }
  }
  config.module_search_paths_set = 1;

  status = initialize(&config);
  config_clear(&config);
  if (status_exception(status)) {
    fail_box(L"pywing launcher: failed to initialize bundled Python");
    return 127;
  }
  trace_step(L"python initialized");
  int code = run_main();
  trace_step(L"python exited");
  return code;
}

int run_windows() {
  SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX |
               SEM_NOOPENFILEERRORBOX);
  wchar_t module[32768];
  DWORD module_len = GetModuleFileNameW(nullptr, module, 32768);
  if (module_len == 0 || module_len >= 32768) return 2;
  const fs::path launcher_exe = fs::path(module);
  const fs::path root = launcher_exe.parent_path();
  trace_step(L"start " + launcher_exe.wstring());
  const fs::path app_root =
      (root / to_wide(read_conf(root, "app", "app"))).lexically_normal();
  const std::string entry_rel = read_conf(root, "entry", "src-pywing/main.py");
  if (entry_rel.empty() || fs::path(entry_rel).is_absolute()) {
    fail_box(L"pywing launcher: invalid entry in launcher.conf");
    return 2;
  }
  const fs::path entry = (app_root / to_wide(entry_rel)).lexically_normal();
  const fs::path runtime = root / L"runtime";
  const fs::path bootstrap = resolve_bootstrap(root);
  const bool console = read_conf(root, "console") == "1";
  if (console) attach_parent_console();
  trace_step(console ? L"console requested" : L"console not requested");

  std::error_code ec;
  int minor = -1;
  const fs::path python_dll = find_python_dll(runtime, &minor);
  if (python_dll.empty()) {
    fail_box(L"pywing launcher: bundled python3*.dll not found in runtime");
    return 2;
  }
  trace_step(L"python dll " + python_dll.wstring());
  if (!entry_exists(entry)) {
    fail_box(L"pywing launcher: app entry not found at " + entry.wstring());
    return 2;
  }
  if (!fs::is_regular_file(bootstrap, ec)) {
    fail_box(L"pywing launcher: bootstrap not found at " + bootstrap.wstring());
    return 2;
  }
  ec.clear();
  if (!fs::is_directory(app_root, ec)) {
    fail_box(L"pywing launcher: app directory not found at " + app_root.wstring());
    return 2;
  }

  prepend_env_path(L"PATH", runtime.wstring());
  const fs::path dlls = runtime / L"DLLs";
  if (fs::is_directory(dlls, ec)) prepend_env_path(L"PATH", dlls.wstring());
  const fs::path site = app_root / L"site-packages";
  const fs::path pywin32_bin = site / L"pywin32_system32";
  if (fs::is_directory(pywin32_bin, ec)) {
    prepend_env_path(L"PATH", pywin32_bin.wstring());
  }
  SetEnvironmentVariableW(L"PYWING_PROJECT_ROOT", app_root.c_str());
  SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
  SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1");
  SetEnvironmentVariableW(L"PYTHONHOME", nullptr);
  SetEnvironmentVariableW(L"PYTHONPATH", nullptr);
  SetEnvironmentVariableW(L"PYWING_DEV", nullptr);
  SetEnvironmentVariableW(L"PYWING_DEV_URL", nullptr);
  SetCurrentDirectoryW(app_root.c_str());
  SetDllDirectoryW(runtime.c_str());

  HMODULE python = LoadLibraryExW(python_dll.c_str(), nullptr,
                                  LOAD_WITH_ALTERED_SEARCH_PATH);
  if (!python) {
    fail_box(L"pywing launcher: failed to load " + python_dll.wstring());
    return 127;
  }
  trace_step(L"loaded python");

  if (minor == 12) {
    trace_step(L"starting python");
    return run_embedded_python<PyConfig312>(python, runtime, app_root, bootstrap,
                                            launcher_exe, console);
  }
  if (minor == 13) {
    trace_step(L"starting python");
    return run_embedded_python<PyConfig313>(python, runtime, app_root, bootstrap,
                                            launcher_exe, console);
  }
  if (minor == 14) {
    trace_step(L"starting python");
    return run_embedded_python<PyConfig314>(python, runtime, app_root, bootstrap,
                                            launcher_exe, console);
  }
  fail_box(L"pywing launcher: unsupported bundled Python DLL " +
           python_dll.filename().wstring());
  return 2;
}
#endif

}  // namespace

#ifndef _WIN32
int main(int argc, char** argv) { return launch(argc, argv); }
#else
int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
  try {
    return run_windows();
  } catch (const std::exception& exc) {
    fail_box(L"pywing launcher: " + to_wide(exc.what()));
    return 2;
  } catch (...) {
    fail_box(L"pywing launcher: unexpected startup failure");
    return 2;
  }
}
#endif
