#define WINVER 0x0A00
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <shellapi.h>

#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <memory>
#include <process.h>
#include <string>
#include <thread>
#include <vector>

#include "pn_host.h"

#pragma comment(lib, "shell32.lib")
#pragma comment(lib, "advapi32.lib")

namespace {

std::atomic<int> g_worker_stop{0};

bool directory_exists(const std::wstring& path) {
  DWORD attr = GetFileAttributesW(path.c_str());
  return attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_DIRECTORY);
}

bool file_exists(const std::wstring& path) {
  DWORD attr = GetFileAttributesW(path.c_str());
  return attr != INVALID_FILE_ATTRIBUTES && !(attr & FILE_ATTRIBUTE_DIRECTORY);
}

std::wstring get_env_wide(const wchar_t* name) {
  DWORD needed = GetEnvironmentVariableW(name, nullptr, 0);
  if (needed == 0) return {};
  std::wstring value(needed, L'\0');
  DWORD copied = GetEnvironmentVariableW(name, value.data(), needed);
  if (copied > 0 && copied < needed) value.resize(copied);
  else value.clear();
  return value;
}

std::string wide_to_utf8(const std::wstring& text) {
  if (text.empty()) return {};
  int len = WideCharToMultiByte(CP_UTF8, 0, text.data(),
                               static_cast<int>(text.size()), nullptr, 0,
                               nullptr, nullptr);
  if (len <= 0) return {};
  std::string out(static_cast<size_t>(len), '\0');
  WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()),
                      out.data(), len, nullptr, nullptr);
  return out;
}

std::wstring utf8_to_wide(const std::string& text) {
  if (text.empty()) return {};
  int len = MultiByteToWideChar(CP_UTF8, 0, text.data(),
                                static_cast<int>(text.size()), nullptr, 0);
  if (len <= 0) return {};
  std::wstring out(static_cast<size_t>(len), L'\0');
  MultiByteToWideChar(CP_UTF8, 0, text.data(), static_cast<int>(text.size()),
                      out.data(), len);
  return out;
}

std::wstring normalize_dir(const std::wstring& path) {
  std::wstring out = path;
  while (!out.empty() && (out.back() == L'/' || out.back() == L'\\')) out.pop_back();
  for (wchar_t& ch : out) {
    if (ch == L'\\') ch = L'/';
  }
  return out;
}

std::wstring full_path_normalized(const std::wstring& path) {
  if (path.empty()) return {};
  wchar_t buf[32768]{};
  DWORD n = GetFullPathNameW(path.c_str(), 32767, buf, nullptr);
  if (n == 0 || n >= 32767) return normalize_dir(path);
  return normalize_dir(std::wstring(buf, n));
}

using PyInitializeFn = void(__cdecl*)(void);
using PyIsInitializedFn = int(__cdecl*)(void);
using PyRunSimpleStringFn = int(__cdecl*)(const char*);
using PyFinalizeExFn = int(__cdecl*)(void);
using PySetPythonHomeFn = void(__cdecl*)(const wchar_t*);

PyInitializeFn g_py_initialize = nullptr;
PyIsInitializedFn g_py_is_initialized = nullptr;
PyRunSimpleStringFn g_py_run_simple_string = nullptr;
PyFinalizeExFn g_py_finalize_ex = nullptr;
PySetPythonHomeFn g_py_set_python_home = nullptr;

bool bind_python_functions(HMODULE module) {
  g_py_initialize = reinterpret_cast<PyInitializeFn>(
      GetProcAddress(module, "Py_Initialize"));
  g_py_is_initialized = reinterpret_cast<PyIsInitializedFn>(
      GetProcAddress(module, "Py_IsInitialized"));
  g_py_run_simple_string = reinterpret_cast<PyRunSimpleStringFn>(
      GetProcAddress(module, "PyRun_SimpleString"));
  g_py_finalize_ex = reinterpret_cast<PyFinalizeExFn>(
      GetProcAddress(module, "Py_FinalizeEx"));
  g_py_set_python_home = reinterpret_cast<PySetPythonHomeFn>(
      GetProcAddress(module, "Py_SetPythonHome"));
  return g_py_initialize && g_py_is_initialized && g_py_run_simple_string &&
         g_py_finalize_ex;
}

int python_dll_minor(const std::wstring& filename) {
  std::wstring lower;
  for (wchar_t ch : filename) {
    lower.push_back(ch >= L'A' && ch <= L'Z' ? wchar_t(ch + 32) : ch);
  }
  const std::wstring suffix = L".dll";
  if (lower.size() <= 7 + suffix.size()) return 0;
  if (lower.compare(lower.size() - suffix.size(), suffix.size(), suffix) != 0) {
    return 0;
  }
  if (lower.compare(0, 7, L"python3") != 0) return 0;
  std::wstring digits = lower.substr(7, lower.size() - 7 - suffix.size());
  if (!digits.empty() && digits.back() == L't') digits.pop_back();
  if (digits.empty()) return 0;
  for (wchar_t ch : digits) {
    if (ch < L'0' || ch > L'9') return 0;
  }
  try {
    return std::stoi(digits);
  } catch (...) {
    return 0;
  }
}

bool is_free_threaded_dll(const std::wstring& filename) {
  std::wstring lower = filename;
  for (wchar_t& ch : lower) {
    if (ch >= L'A' && ch <= L'Z') ch = wchar_t(ch + 32);
  }
  return lower.size() > 4 && lower.compare(lower.size() - 5, 5, L"t.dll") == 0 &&
         python_dll_minor(filename) > 0;
}

std::wstring find_python_dll_in_dir(const std::wstring& dir) {
  WIN32_FIND_DATAW fd{};
  HANDLE find = FindFirstFileW((dir + L"/python3*.dll").c_str(), &fd);
  if (find == INVALID_HANDLE_VALUE) return {};
  std::wstring best;
  int best_minor = 0;
  bool best_free_threaded = true;
  do {
    if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
    const int minor = python_dll_minor(fd.cFileName);
    if (minor < 12) continue;
    const bool ft = is_free_threaded_dll(fd.cFileName);
    const bool better =
        best.empty() || (ft == best_free_threaded && minor > best_minor) ||
        (ft < best_free_threaded);
    if (better) {
      best = normalize_dir(dir + L"/" + fd.cFileName);
      best_minor = minor;
      best_free_threaded = ft;
    }
  } while (FindNextFileW(find, &fd));
  FindClose(find);
  return best;
}

bool valid_python_home(const std::wstring& dir) {
  return directory_exists(dir + L"/Lib") &&
         !find_python_dll_in_dir(dir).empty();
}

bool registry_python_home_for(HKEY root, const wchar_t* subkey,
                              std::wstring& out) {
  wchar_t buf[MAX_PATH * 2]{};
  DWORD size = sizeof(buf);
  LONG rc = RegGetValueW(root, subkey, L"", RRF_RT_REG_SZ, nullptr, buf, &size);
  if (rc != ERROR_SUCCESS || buf[0] == L'\0') return false;
  std::wstring candidate = normalize_dir(buf);
  if (valid_python_home(candidate)) {
    out = candidate;
    return true;
  }
  return false;
}

std::wstring registry_python_home() {
  const wchar_t* minors[] = {L"3.14", L"3.13", L"3.12"};
  HKEY roots[] = {HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE};
  const wchar_t* prefixes[] = {L"Software\\Python\\PythonCore\\",
                               L"Software\\WOW6432Node\\Python\\PythonCore\\"};
  for (HKEY root : roots) {
    for (const wchar_t* prefix : prefixes) {
      for (const wchar_t* minor : minors) {
        std::wstring subkey = std::wstring(prefix) + minor + L"\\InstallPath";
        std::wstring out;
        if (registry_python_home_for(root, subkey.c_str(), out)) return out;
      }
    }
  }
  return {};
}

std::wstring venv_base_python_home(const std::wstring& venv_dir) {
  std::ifstream cfg((venv_dir + L"/pyvenv.cfg").c_str());
  std::string line;
  while (std::getline(cfg, line)) {
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string key = line.substr(0, eq);
    size_t ks = key.find_first_not_of(" \t\r\n");
    if (ks == std::string::npos) continue;
    key = key.substr(ks, key.find_last_not_of(" \t\r\n") - ks + 1);
    if (key != "home") continue;
    std::string val = line.substr(eq + 1);
    size_t vs = val.find_first_not_of(" \t\r\n");
    if (vs == std::string::npos) continue;
    val = val.substr(vs, val.find_last_not_of(" \t\r\n") - vs + 1);
    std::wstring home_dir = full_path_normalized(utf8_to_wide(val));
    if (valid_python_home(home_dir)) return home_dir;
  }
  return {};
}

std::wstring python_home_for_dir(const std::wstring& dir) {
  std::wstring norm = full_path_normalized(dir);
  if (valid_python_home(norm)) return norm;
  if (file_exists(norm + L"/pyvenv.cfg")) {
    std::wstring base = venv_base_python_home(norm);
    if (!base.empty()) return base;
  }
  std::wstring parent = full_path_normalized(norm + L"/..");
  if (file_exists(parent + L"/pyvenv.cfg")) {
    std::wstring base = venv_base_python_home(parent);
    if (!base.empty()) return base;
  }
  return {};
}

std::wstring path_python_home() {
  std::wstring path = get_env_wide(L"PATH");
  size_t start = 0;
  while (start <= path.size() && !path.empty()) {
    size_t sep = path.find(L';', start);
    std::wstring entry = path.substr(
        start, sep == std::wstring::npos ? std::wstring::npos : sep - start);
    if (!entry.empty() && file_exists(entry + L"/python.exe")) {
      std::wstring home_dir = python_home_for_dir(entry);
      if (!home_dir.empty()) return home_dir;
    }
    if (sep == std::wstring::npos) break;
    start = sep + 1;
  }
  return {};
}

std::wstring default_python_home() {
  std::wstring from_env = get_env_wide(L"PYWING_HOST_PYTHON_HOME");
  if (!from_env.empty() && valid_python_home(from_env)) return normalize_dir(from_env);

  std::wstring venv = get_env_wide(L"VIRTUAL_ENV");
  if (!venv.empty()) {
    std::wstring home_dir = python_home_for_dir(venv);
    if (!home_dir.empty()) return home_dir;
  }

  std::wstring path_home = path_python_home();
  if (!path_home.empty()) return path_home;

  std::wstring conda = get_env_wide(L"CONDA_PREFIX");
  if (!conda.empty() && valid_python_home(conda)) return normalize_dir(conda);

  std::wstring appdata = get_env_wide(L"APPDATA");
  if (!appdata.empty()) {
    std::wstring uv_root = appdata + L"/uv/python";
    WIN32_FIND_DATAW fd{};
    HANDLE find = FindFirstFileW((uv_root + L"/cpython-3.*-windows-x86_64-none").c_str(), &fd);
    if (find != INVALID_HANDLE_VALUE) {
      std::wstring best;
      do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
          std::wstring candidate = uv_root + L"/" + fd.cFileName;
          if (valid_python_home(candidate) && candidate > best) best = candidate;
        }
      } while (FindNextFileW(find, &fd));
      FindClose(find);
      if (!best.empty()) return normalize_dir(best);
    }
  }

  return registry_python_home();
}

std::wstring exe_directory_wide() {
  std::vector<wchar_t> buf(MAX_PATH);
  for (;;) {
    DWORD len = GetModuleFileNameW(nullptr, buf.data(), static_cast<DWORD>(buf.size()));
    if (len == 0 || len >= buf.size()) {
      if (buf.size() >= 32768) break;
      buf.resize(buf.size() * 2);
      continue;
    }
    std::wstring full(buf.data(), len);
    size_t slash = full.find_last_of(L"\\/");
    if (slash != std::wstring::npos) full.resize(slash);
    return full;
  }
  return L".";
}

std::string exe_directory_forward_slashes() {
  return wide_to_utf8(normalize_dir(exe_directory_wide()));
}

std::string find_repo_src() {
  std::vector<std::wstring> candidates;
  std::wstring src_file = utf8_to_wide(__FILE__);
  size_t slash = src_file.find_last_of(L"\\/");
  if (slash != std::wstring::npos) {
    std::wstring host_dir = src_file.substr(0, slash);
    size_t slash2 = host_dir.find_last_of(L"\\/");
    if (slash2 != std::wstring::npos) {
      std::wstring native_dir = host_dir.substr(0, slash2);
      size_t slash3 = native_dir.find_last_of(L"\\/");
      if (slash3 != std::wstring::npos) {
        candidates.push_back(native_dir.substr(0, slash3) + L"/src");
      }
    }
  }
  std::wstring exe_dir = exe_directory_wide();
  candidates.push_back(exe_dir + L"/../../../../src");
  candidates.push_back(exe_dir + L"/../../../src");
  candidates.push_back(L"./src");
  for (auto& c : candidates) {
    std::wstring norm = full_path_normalized(c);
    if (directory_exists(norm + L"/pywing")) return wide_to_utf8(norm);
  }
  return {};
}

void set_env_utf8(const char* name, const std::string& value) {
  std::wstring wname = utf8_to_wide(name);
  if (value.empty()) {
    SetEnvironmentVariableW(wname.c_str(), nullptr);
  } else {
    SetEnvironmentVariableW(wname.c_str(), utf8_to_wide(value).c_str());
  }
}

bool runtime_python_home(const std::wstring& dir) {
  return valid_python_home(dir);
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

struct WorkerArgs {
  PnHost* host;
  std::wstring home;
  std::string script_dir;
  bool app_mode = false;
  std::string app_root;
  bool packaged = false;
  std::string args_json;
};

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
        sys.argv = ["pywing-host", *app_args]
        runpy.run_path(bp, run_name="__main__")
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

unsigned __stdcall python_worker(void* param) {
  std::unique_ptr<WorkerArgs> args(static_cast<WorkerArgs*>(param));
  std::string app_root = args->app_root;
  std::string site_pkgs;
  if (args->app_mode) {
    std::vector<std::string> site_dirs;
    auto push_unique = [&site_dirs](const std::string& dir) {
      for (const auto& existing : site_dirs) {
        if (_stricmp(existing.c_str(), dir.c_str()) == 0) return;
      }
      site_dirs.push_back(dir);
    };
    if (!app_root.empty()) {
      push_unique(app_root + "/site-packages");
    }
    const std::string env_site = wide_to_utf8(get_env_wide(L"PYWING_HOST_SITE_PACKAGES"));
    size_t start = 0;
    while (start <= env_site.size() && !env_site.empty()) {
      size_t sep = env_site.find(';', start);
      std::string item = env_site.substr(
          start, sep == std::string::npos ? std::string::npos : sep - start);
      if (!item.empty()) push_unique(item);
      if (sep == std::string::npos) break;
      start = sep + 1;
    }
    if (!app_root.empty()) {
      push_unique(app_root + "/.venv/Lib/site-packages");
    }
    std::string repo_src =
        !args->packaged ? find_repo_src() : "";
    if (!repo_src.empty()) {
      size_t slash = repo_src.find_last_of('/');
      std::string repo_root = slash == std::string::npos ? repo_src : repo_src.substr(0, slash);
      push_unique(repo_root + "/.venv/Lib/site-packages");
    }
    std::string joined;
    for (const auto& dir : site_dirs) {
      if (!directory_exists(utf8_to_wide(dir))) continue;
      if (!joined.empty()) joined += ";";
      joined += dir;
    }
    site_pkgs = joined;
    set_env_utf8("_PYWING_HOST_PTR",
                 std::to_string(reinterpret_cast<unsigned long long>(args->host)));
    set_env_utf8("_PYWING_STOP_PTR",
                 std::to_string(reinterpret_cast<unsigned long long>(&g_worker_stop)));
    set_env_utf8("_PYWING_APP_ROOT", app_root);
    set_env_utf8("_PYWING_PROJECT_ROOT", app_root);
    set_env_utf8("_PYWING_REPO_SRC", repo_src);
    set_env_utf8("_PYWING_SITE_PACKAGES", site_pkgs);
    set_env_utf8("_PYWING_APP_ARGS_JSON", args->args_json);
    set_env_utf8("_PYWING_PACKAGED", args->packaged ? "1" : "0");
  }
  if (!args->home.empty()) {
    SetEnvironmentVariableW(L"PYTHONHOME", args->home.c_str());
    if (g_py_set_python_home) g_py_set_python_home(args->home.c_str());
  }
  g_py_initialize();
  if (!g_py_is_initialized()) {
    std::fprintf(stderr, "Py_Initialize failed\n");
    return 2;
  }

  int rc = 0;
  if (args->app_mode) {
    std::fprintf(stderr, "[py-worker] starting embedded Python for %s\n",
                 app_root.c_str());
    int run_rc = g_py_run_simple_string(kAppWorkerCode);
    std::wstring env_rc = get_env_wide(L"_PYWING_WORKER_RC");
    rc = run_rc;
    if (!env_rc.empty()) {
      try {
        rc = std::stoi(wide_to_utf8(env_rc));
      } catch (...) {
        rc = 1;
      }
    }
    set_env_utf8("_PYWING_HOST_PTR", "");
    set_env_utf8("_PYWING_STOP_PTR", "");
    set_env_utf8("_PYWING_APP_ROOT", "");
    set_env_utf8("_PYWING_PROJECT_ROOT", "");
    set_env_utf8("_PYWING_REPO_SRC", "");
    set_env_utf8("_PYWING_SITE_PACKAGES", "");
    set_env_utf8("_PYWING_APP_ARGS_JSON", "");
    set_env_utf8("_PYWING_WORKER_RC", "");
    if (rc != 0) {
      std::fprintf(stderr,
                   "[py-worker] app worker failed (code %d); stopping host UI\n",
                   rc);
    }
    if (!pn_host_should_quit(args->host)) pn_host_post_quit(args->host);
  } else {
    std::string code =
        "import sys\n"
        "sys.path.insert(0, '" +
        args->script_dir + "')\n"
        "sys.argv = ['bootstrap_demo.py']\n"
        "import bootstrap_demo\n"
        "bootstrap_demo.run(" +
        std::to_string(reinterpret_cast<unsigned long long>(args->host)) + ", " +
        std::to_string(reinterpret_cast<unsigned long long>(
            &g_worker_stop)) + ")\n";
    std::fprintf(stderr, "[py-worker] starting embedded Python demo\n");
    rc = g_py_run_simple_string(code.c_str());
    if (rc != 0) {
      std::fprintf(stderr, "[py-worker] bootstrap exited with code %d\n", rc);
    } else {
      std::fprintf(stderr, "[py-worker] bootstrap exited cleanly\n");
    }
  }
  g_py_finalize_ex();
  std::fprintf(stderr, "[py-worker] Py_FinalizeEx done\n");
  std::fflush(stderr);
  return rc == 0 ? 0u : 1u;
}

void append_u16(std::vector<uint8_t>& b, uint16_t v) {
  uint8_t raw[2];
  std::memcpy(raw, &v, 2);
  b.insert(b.end(), raw, raw + 2);
}

void append_u32(std::vector<uint8_t>& b, uint32_t v) {
  uint8_t raw[4];
  std::memcpy(raw, &v, 4);
  b.insert(b.end(), raw, raw + 4);
}

void append_u64(std::vector<uint8_t>& b, uint64_t v) {
  uint8_t raw[8];
  std::memcpy(raw, &v, 8);
  b.insert(b.end(), raw, raw + 8);
}

std::vector<uint8_t> set_text_tx(uint64_t node, const char* text) {
  std::vector<uint8_t> payload;
  append_u64(payload, node);
  append_u32(payload, 0x0300);
  append_u32(payload, 5);
  size_t len = std::strlen(text);
  append_u32(payload, static_cast<uint32_t>(len));
  payload.insert(payload.end(), text, text + len);
  std::vector<uint8_t> tx;
  append_u32(tx, static_cast<uint32_t>(8 + payload.size()));
  append_u16(tx, 5);
  append_u16(tx, 0);
  tx.insert(tx.end(), payload.begin(), payload.end());
  return tx;
}

std::string g_smoke_html_dir;
int g_smoke_bridge_msgs = 0;

void write_text_file(const std::string& path, const std::string& content) {
  HANDLE f = CreateFileA(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                         FILE_ATTRIBUTE_NORMAL, nullptr);
  if (f == INVALID_HANDLE_VALUE) return;
  DWORD written = 0;
  WriteFile(f, content.data(), static_cast<DWORD>(content.size()), &written,
            nullptr);
  CloseHandle(f);
}

void drain_webview_smoke_events(PnHost* host) {
  for (int round = 0; round < 16; ++round) {
    PnHostWebEventBatch* batch = nullptr;
    size_t n = pn_host_webview_take_events(host, &batch);
    if (n == 0 || !batch) break;
    for (size_t i = 0; i < batch->count; ++i) {
      const PnHostWebEvent& ev = batch->events[i];
      std::string text = ev.text ? ev.text : "";
      if (ev.type == PN_HOST_WEB_NAVIGATION_STARTING && ev.request_id != 0) {
        pn_host_webview_complete_navigation(host, ev.request_id, 1);
      } else if (ev.type == PN_HOST_WEB_RESOURCE_REQUESTED && ev.request_id != 0) {
        std::string file_name = text.find("second") != std::string::npos
                                    ? "/smoke-second.html"
                                    : "/smoke-first.html";
        std::string path = g_smoke_html_dir + file_name;
        pn_host_webview_complete_resource(
            host, ev.request_id, 200,
            "Content-Type: text/html; charset=utf-8\n"
            "Access-Control-Allow-Origin: pywing://localhost\n"
            "Cache-Control: no-cache",
            path.c_str());
      } else if (ev.type == PN_HOST_WEB_MESSAGE) {
        if (text.find("bridge-ok") != std::string::npos) ++g_smoke_bridge_msgs;
      }
      if (ev.type != PN_HOST_WEB_RESOURCE_REQUESTED) {
        std::fprintf(stderr, "[webview-smoke] event type=%d text=%s source=%s\n",
                     ev.type, text.c_str(), ev.source ? ev.source : "");
      }
    }
    pn_host_webview_release_events(host, batch);
  }
}

bool pump_webview_smoke_for(PnHost* host, int duration_ms) {
  auto deadline = std::chrono::steady_clock::now() +
                  std::chrono::milliseconds(duration_ms);
  while (std::chrono::steady_clock::now() < deadline &&
         !pn_host_should_quit(host)) {
    drain_webview_smoke_events(host);
    std::this_thread::sleep_for(std::chrono::milliseconds(15));
  }
  drain_webview_smoke_events(host);
  return !pn_host_should_quit(host);
}

unsigned long long file_size_of(const std::string& path) {
  WIN32_FILE_ATTRIBUTE_DATA fad{};
  if (!GetFileAttributesExA(path.c_str(), GetFileExInfoStandard, &fad)) return 0;
  return (static_cast<unsigned long long>(fad.nFileSizeHigh) << 32) |
         fad.nFileSizeLow;
}

unsigned __stdcall webview_smoke_thread(void* param) {
  PnHost* host = static_cast<PnHost*>(param);
  auto started = std::chrono::steady_clock::now();
  g_smoke_html_dir = exe_directory_forward_slashes();
  write_text_file(
      g_smoke_html_dir + "/smoke-first.html",
      "<!doctype html><html><body style=\"margin:0;background:#2563eb;color:white;"
      "font-family:sans-serif\"><h1 style=\"padding:40px\">pywing webview "
      "smoke</h1><script>chrome.webview.postMessage(window.__pywingSmokeBridge "
      "? 'bridge-ok' : 'bridge-missing');</script></body></html>");
  write_text_file(
      g_smoke_html_dir + "/smoke-second.html",
      "<!doctype html><html><body style=\"margin:0;background:#16a34a;color:white;"
      "font-family:sans-serif\"><h1 style=\"padding:40px\">navigated "
      "ok</h1><script>chrome.webview.postMessage('bridge-ok-2');</script></body>"
      "</html>");

  PnStatus create_st = PN_E_DEVICE_LOST;
  for (int attempt = 0; attempt < 100 && !pn_host_should_quit(host); ++attempt) {
    create_st = pn_host_webview_create(
        host, "pywing://localhost/first.html", 1, 1,
        "window.__pywingSmokeBridge = true;", "pywing", "pywing://localhost", 0);
    if (create_st == PN_OK) break;
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  if (create_st != PN_OK) {
    std::fprintf(stderr, "WEBVIEW_SMOKE_FAIL create st=%d\n", create_st);
    pn_host_post_quit(host);
    return 1;
  }

  pump_webview_smoke_for(host, 600);
  PnStatus js_st = pn_host_webview_execute_script(host, "1+1");
  PnStatus nav_st =
      pn_host_webview_navigate(host, "pywing://localhost/second.html");
  pump_webview_smoke_for(host, 800);

  const char* uri = nullptr;
  PnStatus uri_st = pn_host_webview_document_uri(host, &uri);
  std::string uri_str = uri ? uri : "";
  if (uri) pn_host_free_string(host, uri);

  std::string png_path = g_smoke_html_dir + "/webview-smoke.png";
  DeleteFileA(png_path.c_str());
  PnStatus cap_st = pn_host_webview_capture_preview(host, png_path.c_str());

  unsigned long long png_bytes = 0;
  while (std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::steady_clock::now() - started).count() < 2900) {
    pump_webview_smoke_for(host, 60);
    png_bytes = file_size_of(png_path);
    if (png_bytes > 0 &&
        std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - started).count() >= 2600) {
      break;
    }
  }
  png_bytes = file_size_of(png_path);

  bool ok = js_st == PN_OK && nav_st == PN_OK && uri_st == PN_OK &&
            cap_st == PN_OK && png_bytes > 0 &&
            uri_str == "pywing://localhost/second.html" &&
            g_smoke_bridge_msgs >= 1;
  if (ok) {
    std::fprintf(stderr, "WEBVIEW_SMOKE_OK %llu\n", png_bytes);
    std::fflush(stderr);
    pn_host_post_quit(host);
    return 0;
  }
  std::fprintf(stderr,
               "WEBVIEW_SMOKE_FAIL js=%d nav=%d uri_st=%d cap=%d bytes=%llu uri=%s bridge_msgs=%d\n",
               js_st, nav_st, uri_st, cap_st, png_bytes, uri_str.c_str(),
               g_smoke_bridge_msgs);
  std::fflush(stderr);
  pn_host_post_quit(host);
  return 1;
}

unsigned __stdcall sync_smoke_thread(void* param) {
  PnHost* host = static_cast<PnHost*>(param);
  int ok = 0;
  PnUiUpdateResult upd{};
  for (int attempt = 0; attempt < 60 && !pn_host_should_quit(host); ++attempt) {
    std::vector<uint8_t> tx = set_text_tx(12, "Updated via pn_host_apply_sync");
    upd = pn_host_apply_sync(host, tx.data(), tx.size());
    if (upd.change_flags != 0) break;
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  if (upd.change_flags == 0) {
    std::fprintf(stderr, "SYNC_SMOKE_FAIL apply produced no change_flags\n");
    return 1;
  }
  std::fprintf(stderr, "[sync-smoke] apply change_flags=%u next_frame_ns=%llu\n",
               upd.change_flags,
               static_cast<unsigned long long>(upd.next_frame_ns));

  PnUiFrameResult fr = pn_host_frame_sync(host);
  std::fprintf(stderr, "[sync-smoke] frame flags=%u next_frame_ns=%llu\n",
               fr.flags, static_cast<unsigned long long>(fr.next_frame_ns));

  PnUiRect bounds{};
  PnStatus bst = pn_host_node_bounds(host, 12, &bounds);
  PnUiRect rect{};
  PnStatus non_text_caret = pn_host_caret_rect(host, 12, &rect);
  PnStatus focus_st = pn_host_focus_node(host, 13);
  PnNodeId focused = pn_host_get_focused_node(host);
  PnUiRect caret{};
  PnStatus caret_st = pn_host_caret_rect(host, 13, &caret);
  std::fprintf(stderr,
               "[sync-smoke] bounds(12) st=%d (%.1f,%.1f %.1fx%.1f); "
               "caret(12)=%d; focus(13)=%d focused=%llu caret(13)=%d\n",
               bst, bounds.x, bounds.y, bounds.width, bounds.height,
               non_text_caret, focus_st, static_cast<unsigned long long>(focused),
               caret_st);

  float cx = bounds.x + bounds.width * 0.5f;
  float cy = bounds.y + bounds.height * 0.5f;
  PnUiInputEvent down{};
  down.type = PN_INPUT_POINTER_DOWN;
  down.x = cx;
  down.y = cy;
  down.button = 1;
  down.pointer_id = 1;
  PnUiInputEvent up = down;
  up.type = PN_INPUT_POINTER_UP;
  PnStatus in1 = pn_host_post_input(host, &down);
  PnStatus in2 = pn_host_post_input(host, &up);

  bool got_click = false;
  for (int i = 0; i < 100 && !got_click; ++i) {
    const PnUiEvent* evs = nullptr;
    size_t n = pn_host_take_events(host, &evs);
    for (size_t i_ev = 0; i_ev < n; ++i_ev) {
      if (evs[i_ev].type == PN_EVENT_CLICK && evs[i_ev].node == 12) {
        got_click = true;
      }
    }
    if (n > 0) pn_host_release_events(host, evs);
    if (!got_click) std::this_thread::sleep_for(std::chrono::milliseconds(20));
  }

  const char* json = nullptr;
  PnStatus sst = pn_host_snapshot_json(host, 1, &json);
  size_t json_len = json ? std::strlen(json) : 0;
  std::string json_head = json ? std::string(json, json_len < 80 ? json_len : 80)
                               : std::string();
  if (json) pn_host_free_string(host, json);

  PnUiTheme theme{};
  pn_ui_get_default_theme(&theme);
  PnStatus tst = pn_host_set_theme(host, &theme);

  std::string png_path = exe_directory_forward_slashes() + "/sync_smoke.png";
  PnStatus png_st = pn_host_capture_png_utf8(host, png_path.c_str());
  pn_host_request_redraw(host);

  std::fprintf(stderr,
               "[sync-smoke] post_input=(%d,%d) click_seen=%d snapshot st=%d "
               "len=%zu head=%s theme=%d capture=%d\n",
               in1, in2, got_click ? 1 : 0, sst, json_len, json_head.c_str(), tst,
               png_st);

  if (bst == PN_OK && bounds.width > 0 && non_text_caret < 0 &&
      focus_st == PN_OK && focused == 13 && caret_st == PN_OK && got_click &&
      sst == PN_OK && json_len > 0 && tst == PN_OK && png_st == PN_OK) {
    ok = 1;
  }
  if (ok) {
    std::fprintf(stderr, "SYNC_SMOKE_OK\n");
  } else {
    std::fprintf(stderr, "SYNC_SMOKE_FAIL\n");
  }
  std::fflush(stderr);
  pn_host_post_quit(host);
  return ok ? 0u : 1u;
}

}  // namespace

int APIENTRY WinMain(HINSTANCE, HINSTANCE, LPSTR, int) {
  std::setvbuf(stderr, nullptr, _IONBF, 0);
  int argc = 0;
  LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);

  bool force_demo = false;
  bool smoke_flag = false;
  bool sync_smoke = false;
  bool webview_smoke = false;
  std::wstring python_home_arg;
  std::string project_path;
  std::vector<std::string> app_args;

  for (int i = 1; i < argc; ++i) {
    std::wstring arg = argv[i];
    if (arg == L"--") {
      while (i + 1 < argc) app_args.push_back(wide_to_utf8(argv[++i]));
      break;
    } else if (arg == L"--path" && i + 1 < argc) {
      project_path = wide_to_utf8(argv[++i]);
      project_path = wide_to_utf8(normalize_dir(utf8_to_wide(project_path)));
    } else if (arg == L"--python-home" && i + 1 < argc) {
      python_home_arg = normalize_dir(argv[++i]);
    } else if (arg == L"--smoke") {
      smoke_flag = true;
    } else if (arg == L"--demo") {
      force_demo = true;
    } else if (arg == L"--sync-smoke") {
      sync_smoke = true;
    } else if (arg == L"--webview-smoke") {
      webview_smoke = true;
    } else {
      app_args.push_back(wide_to_utf8(arg));
    }
  }
  if (argv) LocalFree(argv);

  std::wstring exe_dir_w = exe_directory_wide();
  if (project_path.empty() && !force_demo && !sync_smoke) {
    std::wstring bundled_app = exe_dir_w + L"/app";
    if (file_exists(bundled_app + L"/pywing.toml")) {
      project_path = wide_to_utf8(normalize_dir(bundled_app));
    }
  }
  bool app_mode = !project_path.empty() && !force_demo && !webview_smoke;
  if (smoke_flag) SetEnvironmentVariableW(L"PYWING_HOST_SMOKE", L"1");

  bool packaged_app = false;
  if (app_mode) {
    std::wstring root_w = utf8_to_wide(project_path);
    bool packaged =
        directory_exists(root_w + L"/site-packages/pywing") &&
        !find_python_dll_in_dir(exe_dir_w + L"/runtime").empty();
    packaged_app = packaged;
    set_env_utf8("PYWING_PROJECT_ROOT", project_path);
    if (packaged) {
      SetEnvironmentVariableW(L"PYWING_DEV", nullptr);
      if (directory_exists(exe_dir_w + L"/resources")) {
        set_env_utf8("PYWING_RESOURCES_DIR",
                     wide_to_utf8(normalize_dir(exe_dir_w + L"/resources")));
      }
    } else if (get_env_wide(L"PYWING_DEV").empty()) {
      set_env_utf8("PYWING_DEV", "1");
    }
  }

  if (get_env_wide(L"PYWING_NATIVE_UI_WINDOW").empty()) {
    bool has_toml = false;
    bool native_ui = true;
    if (!project_path.empty()) {
      std::ifstream toml_in(project_path + "/pywing.toml");
      std::string line, ui_value;
      while (std::getline(toml_in, line)) {
        has_toml = true;
        std::string compact;
        for (char ch : line) {
          if (ch != ' ' && ch != '\t' && ch != '\r') compact.push_back(ch);
        }
        if (compact.rfind("ui=", 0) == 0) ui_value = compact;
      }
      if (has_toml) {
        native_ui = ui_value.find("native") != std::string::npos;
      }
    }
    set_env_utf8("PYWING_NATIVE_UI_WINDOW", native_ui ? "1" : "0");
  }

  PnHost* host = pn_host_create_window("pywing native C++ host", 640, 420, 0.0f);
  if (!host) {
    std::fprintf(stderr, "failed to create host window\n");
    return 1;
  }

  HANDLE thread = nullptr;
  if (!sync_smoke && !webview_smoke) {
    std::wstring home;
    if (!python_home_arg.empty()) {
      home = python_home_arg;
    } else {
      std::wstring bundled_home = exe_dir_w + L"/runtime";
      if (app_mode && runtime_python_home(bundled_home)) {
        home = normalize_dir(bundled_home);
      } else {
        home = default_python_home();
      }
    }
    std::wstring dll_path =
        home.empty() ? std::wstring() : find_python_dll_in_dir(home);
    if (dll_path.empty()) {
      std::fprintf(stderr,
                   "no Python 3.12+ runtime DLL found; pass --python-home or "
                   "set PYWING_HOST_PYTHON_HOME\n");
      pn_host_destroy(host);
      pn_host_free(host);
      return 1;
    }
    SetDllDirectoryW(home.c_str());
    AddDllDirectory(home.c_str());
    HMODULE py_module = LoadLibraryExW(
        dll_path.c_str(), nullptr, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!py_module || !bind_python_functions(py_module)) {
      std::fprintf(stderr, "failed to load Python DLL %s (err=%lu)\n",
                   wide_to_utf8(dll_path).c_str(),
                   static_cast<unsigned long>(GetLastError()));
      pn_host_destroy(host);
      pn_host_free(host);
      return 1;
    }
    std::fprintf(stderr, "[py-host] Python DLL: %s\n",
                 wide_to_utf8(dll_path).c_str());
    WorkerArgs* args =
        new WorkerArgs{host, home, exe_directory_forward_slashes(), app_mode,
                       project_path, packaged_app, build_args_json(app_args)};
    uintptr_t thread_handle = _beginthreadex(nullptr, 0, python_worker, args, 0,
                                             nullptr);
    if (!thread_handle) {
      std::fprintf(stderr, "failed to start Python worker thread\n");
      pn_host_destroy(host);
      pn_host_free(host);
      return 1;
    }
    thread = reinterpret_cast<HANDLE>(thread_handle);
  }

  HANDLE sync_thread = nullptr;
  if (sync_smoke) {
    uintptr_t h = _beginthreadex(nullptr, 0, sync_smoke_thread, host, 0, nullptr);
    if (h) sync_thread = reinterpret_cast<HANDLE>(h);
  }
  HANDLE webview_thread = nullptr;
  if (webview_smoke) {
    uintptr_t h =
        _beginthreadex(nullptr, 0, webview_smoke_thread, host, 0, nullptr);
    if (h) webview_thread = reinterpret_cast<HANDLE>(h);
  }

  int rc = pn_host_run_loop(host);
  pn_host_destroy(host);
  g_worker_stop.store(1);

  DWORD wait = 0;
  unsigned long worker_exit = 0;
  if (thread) {
    wait = WaitForSingleObject(thread, 15000);
    if (wait == WAIT_TIMEOUT) {
      std::fprintf(stderr, "warning: Python worker did not exit in 15s\n");
    } else {
      GetExitCodeThread(thread, &worker_exit);
    }
    CloseHandle(thread);
  }

  unsigned long sync_exit = 0;
  if (sync_thread) {
    WaitForSingleObject(sync_thread, 10000);
    GetExitCodeThread(sync_thread, &sync_exit);
    CloseHandle(sync_thread);
  }
  unsigned long webview_exit = 0;
  if (webview_thread) {
    WaitForSingleObject(webview_thread, 10000);
    GetExitCodeThread(webview_thread, &webview_exit);
    CloseHandle(webview_thread);
  }
  pn_host_free(host);
  if (worker_exit != 0) return static_cast<int>(worker_exit);
  if (sync_exit != 0 || webview_exit != 0) return 1;
  return rc;
}
