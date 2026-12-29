#include <mach-o/dyld.h>

#include <dlfcn.h>
#include <dirent.h>
#include <pwd.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "pn_host.h"

namespace {

std::atomic<int> g_worker_stop{0};
std::atomic<bool> g_worker_done{false};
std::atomic<int> g_worker_exit{0};

bool file_exists(const std::string& path) {
  struct stat st{};
  return !path.empty() && stat(path.c_str(), &st) == 0 && S_ISREG(st.st_mode);
}

bool directory_exists(const std::string& path) {
  struct stat st{};
  return !path.empty() && stat(path.c_str(), &st) == 0 && S_ISDIR(st.st_mode);
}

std::string trim_right_slashes(std::string path) {
  while (path.size() > 1 && (path.back() == '/' || path.back() == '\\')) path.pop_back();
  return path;
}

std::string dirname_of(const std::string& path) {
  size_t slash = path.find_last_of('/');
  if (slash == std::string::npos) return ".";
  if (slash == 0) return "/";
  return path.substr(0, slash);
}

std::string basename_of(const std::string& path) {
  size_t slash = path.find_last_of('/');
  return slash == std::string::npos ? path : path.substr(slash + 1);
}

std::string join_path(const std::string& a, const std::string& b) {
  if (a.empty()) return b;
  if (b.empty()) return a;
  if (b[0] == '/') return b;
  if (a.back() == '/') return a + b;
  return a + "/" + b;
}

std::string canonical_existing(const std::string& path) {
  char* resolved = realpath(path.c_str(), nullptr);
  if (!resolved) return trim_right_slashes(path);
  std::string out(resolved);
  std::free(resolved);
  return out;
}

std::vector<std::string> list_dir(const std::string& path) {
  std::vector<std::string> out;
  DIR* dir = opendir(path.c_str());
  if (!dir) return out;
  struct dirent* entry = nullptr;
  while ((entry = readdir(dir)) != nullptr) {
    std::string name(entry->d_name);
    if (name == "." || name == "..") continue;
    out.push_back(name);
  }
  closedir(dir);
  return out;
}

std::string get_env(const char* name) {
  const char* value = std::getenv(name);
  return value ? std::string(value) : std::string();
}

void set_env(const char* name, const std::string& value) {
  if (value.empty()) unsetenv(name);
  else setenv(name, value.c_str(), 1);
}

std::string exe_directory() {
  uint32_t size = 1024;
  std::vector<char> buf(size);
  while (_NSGetExecutablePath(buf.data(), &size) != 0 && size < 65536) {
    buf.resize(size * 2);
  }
  std::string path(buf.data());
  return dirname_of(canonical_existing(path));
}

std::string find_repo_src() {
  std::vector<std::string> candidates;
  std::string src_file(__FILE__);
  std::string host_dir = dirname_of(src_file);
  std::string native_dir = dirname_of(host_dir);
  std::string repo_root = dirname_of(native_dir);
  candidates.push_back(join_path(repo_root, "src"));
  std::string exe_dir = exe_directory();
  candidates.push_back(join_path(dirname_of(dirname_of(exe_dir)), "src"));
  candidates.push_back(exe_dir + "/../../../src");
  candidates.push_back("./src");
  for (auto& c : candidates) {
    std::string norm = trim_right_slashes(c);
    if (directory_exists(norm + "/pywing")) {
      char* rp = realpath(norm.c_str(), nullptr);
      if (rp) {
        std::string out(rp);
        std::free(rp);
        return out;
      }
      return norm;
    }
  }
  return {};
}

std::wstring utf8_to_wide(const std::string& text) {
  std::wstring out;
  const unsigned char* s = reinterpret_cast<const unsigned char*>(text.c_str());
  size_t n = text.size();
  for (size_t i = 0; i < n;) {
    uint32_t cp = 0;
    size_t len = 0;
    if (s[i] < 0x80) { cp = s[i]; len = 1; }
    else if ((s[i] & 0xE0) == 0xC0) { cp = s[i] & 0x1F; len = 2; }
    else if ((s[i] & 0xF0) == 0xE0) { cp = s[i] & 0x0F; len = 3; }
    else if ((s[i] & 0xF8) == 0xF0) { cp = s[i] & 0x07; len = 4; }
    else { ++i; continue; }
    if (i + len > n) break;
    bool ok = true;
    for (size_t k = 1; k < len; ++k) {
      if ((s[i + k] & 0xC0) != 0x80) { ok = false; break; }
      cp = (cp << 6) | (s[i + k] & 0x3F);
    }
    if (!ok) { ++i; continue; }
    out.push_back(static_cast<wchar_t>(cp));
    i += len;
  }
  return out;
}

using PyInitializeFn = void(*)(void);
using PyIsInitializedFn = int(*)(void);
using PyRunSimpleStringFn = int(*)(const char*);
using PyFinalizeExFn = int(*)(void);
using PySetPythonHomeFn = void(*)(const wchar_t*);

PyInitializeFn g_py_initialize = nullptr;
PyIsInitializedFn g_py_is_initialized = nullptr;
PyRunSimpleStringFn g_py_run_simple_string = nullptr;
PyFinalizeExFn g_py_finalize_ex = nullptr;
PySetPythonHomeFn g_py_set_python_home = nullptr;

bool bind_python_functions(void* module) {
  g_py_initialize = reinterpret_cast<PyInitializeFn>(dlsym(module, "Py_Initialize"));
  g_py_is_initialized = reinterpret_cast<PyIsInitializedFn>(dlsym(module, "Py_IsInitialized"));
  g_py_run_simple_string = reinterpret_cast<PyRunSimpleStringFn>(dlsym(module, "PyRun_SimpleString"));
  g_py_finalize_ex = reinterpret_cast<PyFinalizeExFn>(dlsym(module, "Py_FinalizeEx"));
  g_py_set_python_home = reinterpret_cast<PySetPythonHomeFn>(dlsym(module, "Py_SetPythonHome"));
  return g_py_initialize && g_py_is_initialized && g_py_run_simple_string && g_py_finalize_ex;
}

int libpython_minor(const std::string& filename) {
  const std::string prefix = "libpython3";
  const std::string suffix = ".dylib";
  if (filename.compare(0, prefix.size(), prefix) != 0) return 0;
  if (filename.size() <= prefix.size() + suffix.size()) return 0;
  if (filename.compare(filename.size() - suffix.size(), suffix.size(), suffix) != 0) return 0;
  std::string digits = filename.substr(prefix.size(), filename.size() - prefix.size() - suffix.size());
  if (!digits.empty() && digits.front() == '.') digits.erase(digits.begin());
  if (!digits.empty() && digits.back() == 't') digits.pop_back();
  if (digits.empty()) return 0;
  for (char c : digits) if (c < '0' || c > '9') return 0;
  try { return std::stoi(digits); } catch (...) { return 0; }
}

bool is_free_threaded_lib(const std::string& filename) {
  const std::string suffix = "t.dylib";
  return filename.size() > suffix.size() &&
         filename.compare(filename.size() - suffix.size(), suffix.size(), suffix) == 0;
}

std::string find_libpython_in_libdir(const std::string& lib_dir, int minor_hint) {
  std::vector<std::string> names = list_dir(lib_dir);
  std::vector<std::string> candidates;
  for (const auto& name : names) {
    if (libpython_minor(name) >= 12) candidates.push_back(name);
  }
  if (candidates.empty()) return {};
  std::sort(candidates.begin(), candidates.end(), [](const std::string& a, const std::string& b) {
    bool fa = is_free_threaded_lib(a), fb = is_free_threaded_lib(b);
    if (fa != fb) return !fa;
    return libpython_minor(a) > libpython_minor(b);
  });
  // Prefer exact 3.12 non-free-threaded, then highest minor >= 12.
  std::string best = candidates.front();
  for (const auto& c : candidates) {
    if (libpython_minor(c) == 12 && !is_free_threaded_lib(c)) { best = c; break; }
  }
  (void)minor_hint;
  return join_path(lib_dir, best);
}

bool has_stdlib(const std::string& root, int minor) {
  return file_exists(root + "/lib/python3." + std::to_string(minor) + "/os.py") ||
         directory_exists(root + "/lib/python3." + std::to_string(minor) + "/encodings");
}

int stdlib_minor_in(const std::string& root) {
  for (int m = 12; m <= 20; ++m) {
    if (has_stdlib(root, m)) return m;
  }
  return 0;
}

struct PythonRuntime {
  std::string home;      // PYTHONHOME (contains lib/python3.X)
  std::string lib;       // libpython dylib or framework binary
  std::string venv_site; // venv site-packages if input was a venv
  int minor = 0;
};

bool parse_pyvenv_home(const std::string& venv_dir, std::string& base_prefix) {
  std::ifstream in((venv_dir + "/pyvenv.cfg").c_str());
  if (!in) return false;
  std::string line;
  while (std::getline(in, line)) {
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string key = line.substr(0, eq);
    while (!key.empty() && key.back() == ' ') key.pop_back();
    if (key != "home") continue;
    std::string val = line.substr(eq + 1);
    while (!val.empty() && val.front() == ' ') val.erase(val.begin());
    while (!val.empty() && (val.back() == '\r' || val.back() == ' ')) val.pop_back();
    std::string bin_dir = trim_right_slashes(val);
    std::string base = dirname_of(bin_dir);
    if (directory_exists(base)) {
      base_prefix = canonical_existing(base);
      return true;
    }
  }
  return false;
}

PythonRuntime evaluate_python_home(const std::string& raw_path, int depth = 0);

std::string venv_site_for(const std::string& dir, int minor) {
  std::vector<std::string> candidates;
  if (minor > 0) candidates.push_back(dir + "/lib/python3." + std::to_string(minor) + "/site-packages");
  for (int m = 12; m <= 20; ++m) {
    if (m != minor) candidates.push_back(dir + "/lib/python3." + std::to_string(m) + "/site-packages");
  }
  for (const auto& c : candidates) if (directory_exists(c)) return c;
  return {};
}

PythonRuntime evaluate_python_home(const std::string& raw_path, int depth) {
  PythonRuntime result;
  if (raw_path.empty() || depth > 2) return result;
  std::string path = canonical_existing(trim_right_slashes(raw_path));

  // Direct file path (libpython dylib or framework Python binary).
  if (file_exists(path)) {
    std::string parent = dirname_of(path);
    if (libpython_minor(basename_of(path)) >= 12) {
      std::string root = dirname_of(parent);
      int m = libpython_minor(basename_of(path));
      if (has_stdlib(root, m)) return {root, path, "", m};
    }
    return result;
  }
  if (!directory_exists(path)) return result;

  // Virtualenv: resolve base stdlib/libpython and keep venv site-packages.
  if (file_exists(path + "/pyvenv.cfg")) {
    std::string base;
    if (parse_pyvenv_home(path, base)) {
      result = evaluate_python_home(base, depth + 1);
      if (result.minor > 0) result.venv_site = venv_site_for(path, result.minor);
      return result;
    }
  }

  // Standard prefix: <home>/lib/libpython3.X.dylib + <home>/lib/python3.X.
  int std_minor = stdlib_minor_in(path);
  std::string dylib = find_libpython_in_libdir(path + "/lib", std_minor);
  if (!dylib.empty() && (std_minor > 0 || libpython_minor(basename_of(dylib)) >= 12)) {
    int m = std_minor > 0 ? std_minor : libpython_minor(basename_of(dylib));
    if (has_stdlib(path, m)) return {path, dylib, "", m};
  }

  // Framework layouts: Python.framework itself, Versions/<v>, or a prefix holding Python.framework / Frameworks/Python.framework.
  std::vector<std::string> version_roots;
  if (directory_exists(path + "/Versions")) {
    for (const auto& v : list_dir(path + "/Versions")) {
      if (v == "Current") continue;
      version_roots.push_back(path + "/Versions/" + v);
    }
    if (directory_exists(path + "/Versions/Current")) version_roots.push_back(path + "/Versions/Current");
  } else {
    version_roots.push_back(path); // maybe already .../Versions/3.12 or .../runtime
  }
  std::vector<std::string> frameworks;
  for (const auto& root : version_roots) {
    frameworks.push_back(root);
    std::vector<std::string> sub_roots = {root};
    if (directory_exists(root + "/Python.framework/Versions")) {
      for (const auto& v : list_dir(root + "/Python.framework/Versions")) {
        if (v != "Current") sub_roots.push_back(root + "/Python.framework/Versions/" + v);
      }
    }
    for (const auto& sr : sub_roots) {
      std::string fw_lib = find_libpython_in_libdir(sr + "/lib", 0);
      if (fw_lib.empty() && file_exists(sr + "/Python")) fw_lib = sr + "/Python";
      int m = stdlib_minor_in(sr);
      if (!fw_lib.empty() && m > 0 && has_stdlib(sr, m)) {
        return {sr, fw_lib, "", m};
      }
    }
  }
  for (const auto& fw_prefix : {std::string("/Frameworks/Python.framework"), std::string("/Python.framework")}) {
    std::string fw = path + fw_prefix + "/Versions";
    if (directory_exists(fw)) {
      for (const auto& v : list_dir(fw)) {
        if (v == "Current") continue;
        PythonRuntime sub = evaluate_python_home(fw + "/" + v, depth + 1);
        if (!sub.lib.empty() && sub.minor > 0) return sub;
      }
    }
  }
  return result;
}

std::vector<std::string> default_home_candidates(bool packaged, const std::string& resources_dir,
                                                  const std::string& exe_dir) {
  std::vector<std::string> out;
  std::string env_home = get_env("PYWING_HOST_PYTHON_HOME");
  if (packaged) {
    std::string runtime_dir = !resources_dir.empty()
                                  ? resources_dir + "/runtime"
                                  : exe_dir + "/runtime";
    out.push_back(runtime_dir);
    if (!resources_dir.empty()) out.push_back(resources_dir);
  }
  if (!env_home.empty()) out.push_back(env_home);
  std::string conda = get_env("CONDA_PREFIX");
  if (!conda.empty()) out.push_back(conda);

  std::string home_env = get_env("HOME");
  if (home_env.empty()) {
    struct passwd* pw = getpwuid(getuid());
    if (pw && pw->pw_dir) home_env = pw->pw_dir;
  }
  std::string uv_root = home_env.empty() ? "" : home_env + "/.local/share/uv/python";
  if (!uv_root.empty() && directory_exists(uv_root)) {
    auto entries = list_dir(uv_root);
    std::sort(entries.begin(), entries.end(), std::greater<std::string>());
    for (const auto& name : entries) {
      if (name.rfind("cpython-3.", 0) == 0) out.push_back(uv_root + "/" + name);
    }
  }

  const char* prefixes[] = {"/opt/homebrew/opt", "/usr/local/opt"};
  const char* py_dirs[] = {"/python@3.12", "/python@3.13", "/python@3.14", "/python3"};
  for (const char* p : prefixes) {
    for (const char* d : py_dirs) out.push_back(std::string(p) + d);
  }
  for (int m : {12, 13, 14, 15}) {
    out.push_back("/Library/Frameworks/Python.framework/Versions/3." + std::to_string(m));
  }
  out.push_back("/opt/homebrew/Frameworks/Python.framework/Versions/3.12");
  out.push_back("/opt/homebrew/Frameworks/Python.framework/Versions/3.13");
  return out;
}

std::string json_quote_utf8(const std::string& text) {
  std::string out = "\"";
  static const char* hex = "0123456789abcdef";
  for (unsigned char ch : text) {
    switch (ch) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (ch < 0x20) {
          out += "\\u00";
          out += hex[(ch >> 4) & 0xF];
          out += hex[ch & 0xF];
        } else {
          out += static_cast<char>(ch);
        }
    }
  }
  out += "\"";
  return out;
}

std::string build_args_json(const std::vector<std::string>& args) {
  std::string out = "[";
  for (size_t i = 0; i < args.size(); ++i) {
    if (i) out += ",";
    out += json_quote_utf8(args[i]);
  }
  out += "]";
  return out;
}

const char* kAppWorkerCode = R"PY(
import os, sys, site, traceback, json, runpy
app_root = os.path.abspath(os.environ.pop("_PYWING_APP_ROOT", "") or os.getcwd())
project_root = os.path.abspath(os.environ.pop("_PYWING_PROJECT_ROOT", "") or app_root)
repo_src = os.environ.pop("_PYWING_REPO_SRC", "")
site_pkgs = os.environ.pop("_PYWING_SITE_PACKAGES", "")
app_args = json.loads(os.environ.pop("_PYWING_APP_ARGS_JSON", "[]") or "[]")
packaged = os.environ.pop("_PYWING_PACKAGED", "0") == "1"
host_ptr = int(os.environ.pop("_PYWING_HOST_PTR", "0"))
stop_ptr = int(os.environ.pop("_PYWING_STOP_PTR", "0"))
site_dirs = [p for p in site_pkgs.split(os.pathsep) if p and os.path.isdir(p)]
for entry in site_dirs:
    site.addsitedir(entry)
for entry in (app_root, repo_src):
    if entry and os.path.isdir(entry) and entry not in sys.path:
        sys.path.insert(0, entry)
for entry in reversed(site_dirs):
    if entry in sys.path:
        sys.path.remove(entry)
    sys.path.insert(0, entry)
os.environ["PYWING_PROJECT_ROOT"] = project_root
sys.argv = [app_root, *app_args]
try:
    if packaged:
        bundle_root = os.path.dirname(os.path.normpath(app_root))
        bp = os.path.join(bundle_root, "bootstrap.pyc")
        if not os.path.isfile(bp):
            bp = os.path.join(bundle_root, "bootstrap.py")
        if not os.path.isfile(bp):
            bp = os.path.join(app_root, "bootstrap.py")
        if not os.path.isfile(bp):
            bp = os.path.join(os.environ.get("_PYWING_EXTRA_DIR", ""), "bootstrap.py")
        if bp and os.path.isfile(bp):
            sys.argv = ["pywing-host", *app_args]
            from pywing.host import app_runner
            app_runner._WORKER_LOCAL.worker_mode = True
            app_runner._WORKER_LOCAL.host_ptr = host_ptr
            app_runner._WORKER_LOCAL.stop_ptr = stop_ptr
            app_runner._WORKER_LOCAL.app_run_invoked = False
            runpy.run_path(bp, run_name="__main__")
        else:
            from pywing.host import app_runner
            app_runner.run_app(host_ptr, stop_ptr, app_root, app_args)
    else:
        from pywing.host import app_runner
        app_runner.run_app(host_ptr, stop_ptr, app_root, app_args)
except SystemExit as exc:
    code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    if exc.code is not None and not isinstance(exc.code, int):
        print(exc.code, file=sys.stderr)
    os.environ["_PYWING_WORKER_RC"] = str(code)
except Exception:
    traceback.print_exc(file=sys.stderr)
    os.environ["_PYWING_WORKER_RC"] = "1"
)PY";

struct WorkerArgs {
  PnHost* host = nullptr;
  std::string home;
  std::string app_root;
  bool app_mode = false;
  bool packaged = false;
  std::string args_json;
  std::vector<std::string> extra_site_dirs;
  std::string repo_src;
};

void python_worker_main(WorkerArgs* raw_args) {
  std::unique_ptr<WorkerArgs> args(raw_args);
  int rc = 0;
  std::string site_pkgs;
  if (args->app_mode) {
    auto push_dir = [&site_pkgs](const std::string& dir) {
      if (!directory_exists(dir)) return;
      size_t start = 0;
      while (start <= site_pkgs.size()) {
        size_t sep = site_pkgs.find(':', start);
        std::string existing = site_pkgs.substr(start, sep == std::string::npos ? std::string::npos : sep - start);
        if (existing == dir) return;
        if (sep == std::string::npos) break;
        start = sep + 1;
      }
      if (!site_pkgs.empty()) site_pkgs += ":";
      site_pkgs += dir;
    };
    for (const auto& d : args->extra_site_dirs) push_dir(d);
    push_dir(args->app_root + "/site-packages");
    std::string env_site = get_env("PYWING_HOST_SITE_PACKAGES");
    if (!env_site.empty()) {
      std::stringstream ss(env_site);
      std::string item;
      while (std::getline(ss, item, ':')) if (!item.empty()) push_dir(item);
    }

    std::string repo_src = (!args->packaged && get_env("PYWING_HOST_SITE_PACKAGES").empty())
        ? args->repo_src : std::string();
    if (!repo_src.empty()) {
      std::string repo_root = dirname_of(repo_src);
      for (const auto& entry : list_dir(repo_root + "/.venv/lib")) {
        if (entry.rfind("python3.", 0) == 0) {
          push_dir(repo_root + "/.venv/lib/" + entry + "/site-packages");
        }
      }
    }

    set_env("_PYWING_HOST_PTR", std::to_string(reinterpret_cast<unsigned long long>(args->host)));
    set_env("_PYWING_STOP_PTR", std::to_string(reinterpret_cast<unsigned long long>(&g_worker_stop)));
    set_env("_PYWING_APP_ROOT", args->app_root);
    set_env("_PYWING_PROJECT_ROOT", args->app_root);
    set_env("_PYWING_REPO_SRC", repo_src);
    set_env("_PYWING_SITE_PACKAGES", site_pkgs);
    set_env("_PYWING_APP_ARGS_JSON", args->args_json);
    set_env("_PYWING_PACKAGED", args->packaged ? "1" : "0");
    set_env("_PYWING_EXTRA_DIR", exe_directory() + "/../Resources");
  }
  if (!args->home.empty()) {
    set_env("PYTHONHOME", args->home);
    if (g_py_set_python_home) g_py_set_python_home(utf8_to_wide(args->home).c_str());
  }
  g_py_initialize();
  if (!g_py_is_initialized()) {
    std::fprintf(stderr, "Py_Initialize failed\n");
    g_worker_exit.store(2);
    g_worker_done.store(true);
    if (!pn_host_should_quit(args->host)) pn_host_post_quit(args->host);
    return;
  }

  if (args->app_mode) {
    unsetenv("_PYWING_WORKER_RC");
    std::fprintf(stderr, "[py-worker] starting embedded Python for %s\n", args->app_root.c_str());
    int run_rc = g_py_run_simple_string(kAppWorkerCode);
    std::string env_rc = get_env("_PYWING_WORKER_RC");
    rc = run_rc;
    if (!env_rc.empty()) {
      try { rc = std::stoi(env_rc); } catch (...) { rc = 1; }
    }
    if (rc != 0) {
      std::fprintf(stderr, "[py-worker] app worker failed (code %d); stopping host UI\n", rc);
    }
    if (!pn_host_should_quit(args->host)) pn_host_post_quit(args->host);
  } else {
    const char* code =
        "import sys\n"
        "print('[py-worker] embedded Python initialized: ' + sys.version)\n";
    rc = g_py_run_simple_string(code);
  }
  g_py_finalize_ex();
  std::fprintf(stderr, "[py-worker] Py_FinalizeEx done\n");
  std::fflush(stderr);
  g_worker_exit.store(rc == 0 ? 0 : 1);
  g_worker_done.store(true);
}

void write_text_file(const std::string& path, const std::string& content) {
  std::ofstream out(path, std::ios::binary | std::ios::trunc);
  out << content;
}

bool valid_png_file(const std::string& path, unsigned long long* size_out) {
  std::ifstream in(path, std::ios::binary);
  if (!in) return false;
  char magic[8]{};
  in.read(magic, 8);
  if (in.gcount() != 8) return false;
  const unsigned char expected[8] = {0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A};
  if (std::memcmp(magic, expected, 8) != 0) return false;
  in.seekg(0, std::ios::end);
  unsigned long long size = static_cast<unsigned long long>(in.tellg());
  if (size_out) *size_out = size;
  return size > 100;
}

void pump_smoke_events(PnHost* host, const std::string& html_dir,
                       std::atomic<int>& bridge_msgs) {
  PnHostWebEventBatch* batch = nullptr;
  size_t n = pn_host_webview_take_events(host, &batch);
  if (n == 0 || !batch) return;
  for (size_t i = 0; i < batch->count; ++i) {
    const PnHostWebEvent& ev = batch->events[i];
    std::string text = ev.text ? ev.text : "";
    if (ev.type == PN_HOST_WEB_NAVIGATION_STARTING && ev.request_id != 0) {
      pn_host_webview_complete_navigation(host, ev.request_id, 1);
    } else if (ev.type == PN_HOST_WEB_RESOURCE_REQUESTED && ev.request_id != 0) {
      std::string path = html_dir + (text.find("second") != std::string::npos
                                        ? "/smoke-second.html"
                                        : "/smoke-first.html");
      pn_host_webview_complete_resource(
          host, ev.request_id, 200,
          "Content-Type: text/html; charset=utf-8\n"
          "Access-Control-Allow-Origin: pywing://localhost\n"
          "Cache-Control: no-cache",
          path.c_str());
    } else if (ev.type == PN_HOST_WEB_MESSAGE) {
      if (text.find("bridge-ok") != std::string::npos) ++bridge_msgs;
    }
  }
  pn_host_webview_release_events(host, batch);
}

void pump_smoke_for(PnHost* host, const std::string& html_dir,
                    std::atomic<int>& bridge_msgs, int duration_ms) {
  auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(duration_ms);
  while (std::chrono::steady_clock::now() < deadline && !pn_host_should_quit(host)) {
    pump_smoke_events(host, html_dir, bridge_msgs);
    std::this_thread::sleep_for(std::chrono::milliseconds(15));
  }
  pump_smoke_events(host, html_dir, bridge_msgs);
}

int run_sync_smoke(PnHost* host) {
  std::string dir = get_env("TMPDIR");
  if (dir.empty()) dir = "/tmp";
  std::string png_path = trim_right_slashes(dir) + "/pywing_sync_smoke.png";
  std::remove(png_path.c_str());

  bool ok = true;
  PnStatus st_title = pn_host_window_set_title(host, "pywing sync smoke");
  ok = ok && st_title == PN_OK;
  const char* info = nullptr;
  PnStatus st_info = pn_host_window_info_json(host, &info);
  std::string info_str = info ? info : "";
  if (info) pn_host_free_string(host, info);
  ok = ok && st_info == PN_OK && info_str.find("pywing sync smoke") != std::string::npos;

  PnUiFrameResult fr = pn_host_frame_sync(host);
  std::fprintf(stderr, "[sync-smoke] frame flags=%u next=%llu\n",
               fr.flags, static_cast<unsigned long long>(fr.next_frame_ns));

  const char* snap = nullptr;
  PnStatus st_snap = pn_host_snapshot_json(host, 1, &snap);
  std::string snap_str = snap ? snap : "";
  if (snap) pn_host_free_string(host, snap);
  ok = ok && st_snap == PN_OK && !snap_str.empty();

  PnUiTheme theme{};
  pn_ui_get_default_theme(&theme);
  ok = ok && pn_host_set_theme(host, &theme) == PN_OK;

  PnStatus st_png = pn_host_capture_png_utf8(host, png_path.c_str());
  unsigned long long png_bytes = 0;
  bool png_ok = valid_png_file(png_path, &png_bytes);
  ok = ok && st_png == PN_OK && png_ok;

  ok = ok && pn_host_set_clipboard_text(host, "pywing-clipboard-ok") == PN_OK;
  const char* clip = pn_host_clipboard_text(host);
  bool clip_ok = clip && std::string(clip) == "pywing-clipboard-ok";
  if (clip) pn_host_free_string(host, clip);
  ok = ok && clip_ok;

  int sx = 0, sy = 0;
  ok = ok && pn_host_window_client_to_screen(host, 10.0, 10.0, &sx, &sy) == PN_OK;
  ok = ok && pn_host_window_is_alive(pn_host_hwnd(host)) == 1;

  std::fprintf(stderr,
               "[sync-smoke] title=%d info=%d snap=%d(%zu) png=%d(%llu) clip=%d "
               "client=%d->(%d,%d)\n",
               st_title, st_info, st_snap, snap_str.size(), st_png, png_bytes,
               clip_ok ? 1 : 0, 1, sx, sy);
  std::fprintf(stderr, ok ? "SYNC_SMOKE_OK\n" : "SYNC_SMOKE_FAIL\n");
  std::fflush(stderr);
  pn_host_post_quit(host);
  return ok ? 0 : 1;
}

int run_webview_smoke(PnHost* host) {
  std::string html_dir = get_env("TMPDIR");
  if (html_dir.empty()) html_dir = "/tmp";
  html_dir = trim_right_slashes(html_dir) + "/pywing-webview-smoke";
  mkdir(html_dir.c_str(), 0755);
  write_text_file(
      html_dir + "/smoke-first.html",
      "<!doctype html><html><body style=\"margin:0;background:#2563eb;color:white;"
      "font-family:sans-serif\"><h1 style=\"padding:40px\">pywing webview "
      "smoke</h1><script>window.webkit.messageHandlers.pywing.postMessage(window.__pywingSmokeBridge "
      "? 'bridge-ok' : 'bridge-missing');</script></body></html>");
  write_text_file(
      html_dir + "/smoke-second.html",
      "<!doctype html><html><body style=\"margin:0;background:#16a34a;color:white;"
      "font-family:sans-serif\"><h1 style=\"padding:40px\">navigated "
      "ok</h1><script>window.webkit.messageHandlers.pywing.postMessage('bridge-ok-2');</script></body>"
      "</html>");

  std::atomic<int> bridge_msgs{0};
  auto started = std::chrono::steady_clock::now();
  PnStatus create_st = pn_host_webview_create(
      host, "pywing://localhost/first.html", 1, 1,
      "window.__pywingSmokeBridge = true;", "pywing", "pywing://localhost", 0);
  if (create_st != PN_OK) {
    std::fprintf(stderr, "WEBVIEW_SMOKE_FAIL create st=%d\n", create_st);
    pn_host_post_quit(host);
    return 1;
  }

  bool navigated = false;
  std::string uri_str;
  while (std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::steady_clock::now() - started).count() < 5000) {
    pump_smoke_for(host, html_dir, bridge_msgs, 100);
    if (!navigated && bridge_msgs.load() >= 1 &&
        std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - started).count() >= 800) {
      pn_host_webview_navigate(host, "pywing://localhost/second.html");
      navigated = true;
    }
    if (bridge_msgs.load() >= 2) break;
  }
  for (int i = 0; i < 20; ++i) {
    pump_smoke_for(host, html_dir, bridge_msgs, 50);
    const char* uri = nullptr;
    if (pn_host_webview_document_uri(host, &uri) == PN_OK && uri) {
      uri_str = uri;
      pn_host_free_string(host, uri);
    }
    if (uri_str == "pywing://localhost/second.html" && bridge_msgs.load() >= 2) break;
  }

  std::string png_path = html_dir + "/webview-smoke.png";
  std::remove(png_path.c_str());
  PnStatus cap_st = pn_host_webview_capture_preview(host, png_path.c_str());
  unsigned long long png_bytes = 0;
  for (int i = 0; i < 30; ++i) {
    pump_smoke_for(host, html_dir, bridge_msgs, 50);
    if (valid_png_file(png_path, &png_bytes)) break;
  }

  bool ok = create_st == PN_OK && cap_st == PN_OK && png_bytes > 0 &&
            uri_str == "pywing://localhost/second.html" && bridge_msgs.load() >= 2;
  if (ok) {
    std::fprintf(stderr, "WEBVIEW_SMOKE_OK %llu bridge_msgs=%d\n",
                 png_bytes, bridge_msgs.load());
  } else {
    std::fprintf(stderr, "WEBVIEW_SMOKE_FAIL cap=%d bytes=%llu uri=%s bridge_msgs=%d\n",
                 cap_st, png_bytes, uri_str.c_str(), bridge_msgs.load());
  }
  std::fflush(stderr);
  pn_host_post_quit(host);
  return ok ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
  std::setvbuf(stderr, nullptr, _IONBF, 0);
  bool force_demo = false;
  bool smoke_flag = false;
  bool sync_smoke = false;
  bool webview_smoke = false;
  std::string python_home_arg;
  std::string project_path;
  std::vector<std::string> app_args;

  for (int i = 1; i < argc; ++i) {
    std::string arg = argv[i] ? argv[i] : "";
    if (arg == "--") {
      while (i + 1 < argc) app_args.push_back(argv[++i] ? argv[i] : "");
      break;
    } else if (arg == "--path" && i + 1 < argc) {
      project_path = canonical_existing(argv[++i]);
    } else if (arg == "--python-home" && i + 1 < argc) {
      python_home_arg = trim_right_slashes(argv[++i]);
    } else if (arg == "--smoke") {
      smoke_flag = true;
    } else if (arg == "--demo") {
      force_demo = true;
    } else if (arg == "--sync-smoke") {
      sync_smoke = true;
    } else if (arg == "--webview-smoke") {
      webview_smoke = true;
    } else {
      app_args.push_back(arg);
    }
  }
  if (smoke_flag) set_env("PYWING_HOST_SMOKE", "1");

  std::string exe_dir = exe_directory();
  std::string parent_of_exe = dirname_of(exe_dir);
  std::string resources_dir = (basename_of(exe_dir) == "MacOS" && basename_of(parent_of_exe) == "Contents")
      ? parent_of_exe + "/Resources"
      : "";

  bool packaged_app = false;
  if (project_path.empty() && !force_demo && !sync_smoke && !webview_smoke) {
    if (!resources_dir.empty() && directory_exists(resources_dir + "/app")) {
      project_path = resources_dir + "/app";
      packaged_app = file_exists(resources_dir + "/bootstrap.py") ||
                     file_exists(resources_dir + "/bootstrap.pyc") ||
                     directory_exists(project_path + "/site-packages/pywing");
    } else if (directory_exists(exe_dir + "/app") &&
               file_exists(exe_dir + "/app/pywing.toml")) {
      project_path = canonical_existing(exe_dir + "/app");
    }
  }
  if (!project_path.empty() && !packaged_app) {
    std::string sibling = dirname_of(project_path);
    if (directory_exists(project_path + "/site-packages/pywing") &&
        (file_exists(sibling + "/bootstrap.py") || file_exists(sibling + "/bootstrap.pyc"))) {
      packaged_app = true;
    }
  }

  bool app_mode = !project_path.empty() && !force_demo && !webview_smoke && !sync_smoke;
  if (app_mode) {
    set_env("PYWING_PROJECT_ROOT", project_path);
    if (packaged_app) {
      if (!resources_dir.empty()) set_env("PYWING_RESOURCES_DIR", resources_dir);
    } else if (get_env("PYWING_DEV").empty()) {
      set_env("PYWING_DEV", "1");
    }
  }

  PnHost* host = pn_host_create_window("pywing native C++ host", 640, 420, 0.0f);
  if (!host) {
    std::fprintf(stderr, "failed to create host window\n");
    return 1;
  }

  std::thread smoke_thread;
  std::thread py_thread;
  bool have_py_thread = false;
  std::atomic<int> smoke_rc{0};

  if (sync_smoke) {
    smoke_thread = std::thread([host, &smoke_rc]() {
      smoke_rc.store(run_sync_smoke(host));
    });
  } else if (webview_smoke) {
    smoke_thread = std::thread([host, &smoke_rc]() {
      smoke_rc.store(run_webview_smoke(host));
    });
  } else {
    PythonRuntime runtime;
    if (!python_home_arg.empty()) runtime = evaluate_python_home(python_home_arg);
    if (runtime.lib.empty()) runtime = evaluate_python_home(get_env("PYWING_HOST_PYTHON_HOME"));
    if (runtime.lib.empty()) {
      for (const auto& cand : default_home_candidates(packaged_app, resources_dir, exe_dir)) {
        runtime = evaluate_python_home(cand);
        if (!runtime.lib.empty() && runtime.minor > 0) break;
      }
    }
    if (runtime.lib.empty()) {
      std::fprintf(stderr, "no Python 3.12+ runtime dylib found; pass --python-home or set PYWING_HOST_PYTHON_HOME\n");
      pn_host_destroy(host);
      pn_host_free(host);
      return 1;
    }
    void* py_module = dlopen(runtime.lib.c_str(), RTLD_NOW | RTLD_GLOBAL);
    if (!py_module || !bind_python_functions(py_module)) {
      std::fprintf(stderr, "failed to load Python dylib %s: %s\n",
                   runtime.lib.c_str(), dlerror() ? dlerror() : "unknown error");
      pn_host_destroy(host);
      pn_host_free(host);
      return 1;
    }
    std::fprintf(stderr, "[py-host] Python dylib: %s (home %s)\n",
                 runtime.lib.c_str(), runtime.home.c_str());

    std::vector<std::string> extra_site;
    if (!runtime.venv_site.empty()) extra_site.push_back(runtime.venv_site);
    if (!packaged_app) {
      std::string repo_root = dirname_of(find_repo_src());
      for (const auto& entry : list_dir(repo_root + "/.venv/lib")) {
        if (entry.rfind("python3.", 0) == 0) {
          std::string sp = repo_root + "/.venv/lib/" + entry + "/site-packages";
          if (directory_exists(sp) &&
              std::find(extra_site.begin(), extra_site.end(), sp) == extra_site.end()) {
            extra_site.push_back(sp);
          }
        }
      }
    }
    WorkerArgs* args = new WorkerArgs{
        host, runtime.home, project_path, app_mode, packaged_app,
        build_args_json(app_args), extra_site, find_repo_src()};
    py_thread = std::thread(python_worker_main, args);
    have_py_thread = true;
  }

  int rc = pn_host_run_loop(host);
  g_worker_stop.store(1);
  if (!pn_host_app_quitting() && !sync_smoke && !webview_smoke) {
    // Ensure worker loop observes stop if run loop ended by user closing window.
    pn_host_post_quit(host);
  }
  pn_host_destroy(host);

  int worker_exit = 0;
  if (have_py_thread) {
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(15);
    while (!g_worker_done.load() && std::chrono::steady_clock::now() < deadline) {
      std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
    if (g_worker_done.load()) {
      py_thread.join();
      worker_exit = g_worker_exit.load();
    } else {
      std::fprintf(stderr, "warning: Python worker did not exit in 15s\n");
      py_thread.detach();
      worker_exit = 1;
    }
  }
  if (smoke_thread.joinable()) {
    smoke_thread.join();
    worker_exit = smoke_rc.load() != 0 ? smoke_rc.load() : worker_exit;
  }

  pn_host_free(host);
  if (worker_exit != 0) return worker_exit;
  return rc;
}
