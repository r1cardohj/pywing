// Windows native-host + Python-sidecar prototype.
//
// The native process owns the Win32 window and WebView2. Python owns only
// application commands, asyncio, and events. This is deliberately isolated
// from the production launcher and Python window host.
#include <windows.h>
#include <shellapi.h>
#include <sddl.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <queue>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr UINT WM_SIDECAR_MESSAGE = WM_APP + 40;
constexpr UINT WM_SIDECAR_FAILURE = WM_APP + 41;
constexpr size_t MAX_MESSAGE_BYTES = 16 * 1024 * 1024;

std::wstring to_wide(const std::string& text) {
  if (text.empty()) return {};
  int length = MultiByteToWideChar(CP_UTF8, 0, text.data(), (int)text.size(),
                                   nullptr, 0);
  std::wstring out(length, L'\0');
  MultiByteToWideChar(CP_UTF8, 0, text.data(), (int)text.size(), out.data(),
                      length);
  return out;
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

std::string trim(std::string value) {
  const char* whitespace = " \t\r\n";
  auto first = value.find_first_not_of(whitespace);
  if (first == std::string::npos) return {};
  auto last = value.find_last_not_of(whitespace);
  return value.substr(first, last - first + 1);
}

void channel_trace(const std::string& message) {
  wchar_t buffer[32768];
  DWORD length = GetEnvironmentVariableW(L"PYWING_CHANNEL_TRACE", buffer, 32768);
  if (!length || length >= 32768) return;
  std::ofstream output(fs::path(buffer), std::ios::app);
  output << message << "\n";
}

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

std::string read_text_file(const fs::path& path) {
  std::ifstream input(path, std::ios::binary);
  return std::string(std::istreambuf_iterator<char>(input),
                     std::istreambuf_iterator<char>());
}

void replace_all(std::string* value, const std::string& needle,
                 const std::string& replacement) {
  size_t position = 0;
  while ((position = value->find(needle, position)) != std::string::npos) {
    value->replace(position, needle.size(), replacement);
    position += replacement.size();
  }
}

std::wstring random_guid() {
  GUID guid{};
  if (FAILED(CoCreateGuid(&guid))) return {};
  wchar_t* raw = nullptr;
  if (FAILED(StringFromCLSID(guid, &raw))) return {};
  std::wstring value = raw;
  CoTaskMemFree(raw);
  value.erase(std::remove(value.begin(), value.end(), L'{'), value.end());
  value.erase(std::remove(value.begin(), value.end(), L'}'), value.end());
  return value;
}

// Extract a JSON string field used by the bridge envelope. The injected
// bridge emits id/cmd before nested args, so command dispatch never needs to
// interpret the application's argument object.
std::string json_string_field(const std::string& json, const std::string& key) {
  const std::string quoted_key = "\"" + key + "\"";
  size_t position = json.find(quoted_key);
  if (position == std::string::npos) return {};
  position += quoted_key.size();
  while (position < json.size() && isspace((unsigned char)json[position])) ++position;
  if (position >= json.size() || json[position] != ':') return {};
  ++position;
  while (position < json.size() && isspace((unsigned char)json[position])) ++position;
  if (position >= json.size() || json[position] != '"') return {};
  ++position;
  std::string result;
  while (position < json.size()) {
    char value = json[position++];
    if (value == '"') return result;
    if (value == '\\' && position < json.size()) {
      char escape = json[position++];
      switch (escape) {
        case 'n': result.push_back('\n'); break;
        case 'r': result.push_back('\r'); break;
        case 't': result.push_back('\t'); break;
        default: result.push_back(escape); break;
      }
    } else {
      result.push_back(value);
    }
  }
  return {};
}

std::string json_escape(const std::string& value) {
  std::string out;
  for (unsigned char ch : value) {
    switch (ch) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (ch < 0x20) {
          char buffer[7];
          snprintf(buffer, sizeof(buffer), "\\u%04x", ch);
          out += buffer;
        } else {
          out.push_back((char)ch);
        }
    }
  }
  return out;
}

std::string unwrap_web_message(const std::string& raw) {
  if (raw.size() < 2 || raw.front() != '"' || raw.back() != '"') return raw;
  std::string output;
  for (size_t index = 1; index + 1 < raw.size(); ++index) {
    char ch = raw[index];
    if (ch != '\\') {
      output.push_back(ch);
      continue;
    }
    if (++index + 1 > raw.size()) return raw;
    char escape = raw[index];
    switch (escape) {
      case '"': output.push_back('"'); break;
      case '\\': output.push_back('\\'); break;
      case '/': output.push_back('/'); break;
      case 'b': output.push_back('\b'); break;
      case 'f': output.push_back('\f'); break;
      case 'n': output.push_back('\n'); break;
      case 'r': output.push_back('\r'); break;
      case 't': output.push_back('\t'); break;
      default:
        // JSON.stringify leaves ordinary Unicode characters unescaped. Keep
        // this prototype's decoder focused on the WebView2 string envelope.
        return raw;
    }
  }
  return output;
}

std::string reply_json(const std::string& id, bool ok,
                       const std::string& result_or_error) {
  return std::string("{\"id\":\"") + json_escape(id) + "\",\"ok\":" +
         (ok ? "true" : "false") + (ok ? ",\"result\":" : ",\"error\":\"") +
         (ok ? result_or_error : json_escape(result_or_error) + "\"") + "}";
}

class SidecarChannel {
 public:
  ~SidecarChannel() { stop(); }

  bool start(const fs::path& python, const fs::path& script,
             const fs::path& entry, HWND hwnd, std::wstring* error) {
    hwnd_ = hwnd;
    const std::wstring id = random_guid();
    token_ = random_guid();
    if (id.empty() || token_.empty()) {
      *error = L"could not generate sidecar credentials";
      return false;
    }
    pipe_name_ = L"\\\\.\\pipe\\pywing-sidecar-" + id;

    PSECURITY_DESCRIPTOR descriptor = nullptr;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;;GA;;;OW)(A;;GA;;;SY)", SDDL_REVISION_1, &descriptor,
            nullptr)) {
      *error = L"could not create pipe security descriptor";
      return false;
    }
    SECURITY_ATTRIBUTES security{};
    security.nLength = sizeof(security);
    security.lpSecurityDescriptor = descriptor;
    requests_ = CreateNamedPipeW((pipe_name_ + L"-requests").c_str(),
                                 PIPE_ACCESS_OUTBOUND,
                                 PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT, 1,
                                 64 * 1024, 64 * 1024, 0, &security);
    responses_ = CreateNamedPipeW((pipe_name_ + L"-responses").c_str(),
                                  PIPE_ACCESS_INBOUND,
                                  PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT, 1,
                                  64 * 1024, 64 * 1024, 0, &security);
    LocalFree(descriptor);
    if (requests_ == INVALID_HANDLE_VALUE || responses_ == INVALID_HANDLE_VALUE) {
      *error = L"could not create sidecar pipes";
      return false;
    }

    std::wstring command = quote_arg(python.wstring()) + L" -B -s " +
                           quote_arg(script.wstring()) + L" --pipe " +
                           quote_arg(pipe_name_) + L" --token " + token_ +
                           L" --entry " + quote_arg(entry.wstring());
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process{};
    std::wstring mutable_command = command;
    if (!CreateProcessW(python.c_str(), mutable_command.data(), nullptr, nullptr,
                        FALSE, CREATE_NO_WINDOW, nullptr, entry.parent_path().c_str(),
                        &startup, &process)) {
      *error = L"could not start Python sidecar";
      CloseHandle(requests_);
      CloseHandle(responses_);
      requests_ = INVALID_HANDLE_VALUE;
      responses_ = INVALID_HANDLE_VALUE;
      return false;
    }
    process_ = process.hProcess;
    CloseHandle(process.hThread);
    connector_ = std::thread([this] { connect_and_run(); });
    return true;
  }

  bool wait_ready(DWORD timeout_ms, std::wstring* error) {
    std::unique_lock<std::mutex> lock(state_mutex_);
    if (!ready_cv_.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                            [this] { return ready_ || failed_; })) {
      *error = L"timed out waiting for Python sidecar";
      return false;
    }
    if (failed_) {
      *error = error_;
      return false;
    }
    return true;
  }

  void send(std::string message) {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    if (stopping_) return;
    channel_trace("queue " + std::to_string(message.size()));
    messages_.push(std::move(message));
    queue_cv_.notify_one();
  }

  void stop() {
    if (stopping_.exchange(true)) return;
    queue_cv_.notify_all();
    if (requests_ != INVALID_HANDLE_VALUE) {
      CancelIoEx(requests_, nullptr);
      DisconnectNamedPipe(requests_);
    }
    if (responses_ != INVALID_HANDLE_VALUE) {
      CancelIoEx(responses_, nullptr);
      DisconnectNamedPipe(responses_);
    }
    if (connector_.joinable()) connector_.join();
    if (reader_.joinable()) reader_.join();
    if (writer_.joinable()) writer_.join();
    if (requests_ != INVALID_HANDLE_VALUE) CloseHandle(requests_);
    if (responses_ != INVALID_HANDLE_VALUE) CloseHandle(responses_);
    requests_ = INVALID_HANDLE_VALUE;
    responses_ = INVALID_HANDLE_VALUE;
    if (process_) {
      if (WaitForSingleObject(process_, 5000) == WAIT_TIMEOUT) {
        TerminateProcess(process_, 1);
        WaitForSingleObject(process_, 2000);
      }
      CloseHandle(process_);
      process_ = nullptr;
    }
  }

 private:
  void fail(const std::wstring& message) {
    {
      std::lock_guard<std::mutex> lock(state_mutex_);
      failed_ = true;
      error_ = message;
    }
    ready_cv_.notify_all();
  }

  bool read_exact(void* destination, DWORD size) {
    auto* output = static_cast<char*>(destination);
    DWORD offset = 0;
    while (offset < size) {
      DWORD count = 0;
      if (!ReadFile(responses_, output + offset, size - offset, &count, nullptr) ||
          count == 0) {
        return false;
      }
      offset += count;
    }
    return true;
  }

  bool write_exact(const char* data, DWORD size) {
    DWORD offset = 0;
    while (offset < size) {
      DWORD count = 0;
      if (!WriteFile(requests_, data + offset, size - offset, &count, nullptr) ||
          count == 0) {
        return false;
      }
      offset += count;
    }
    return true;
  }

  void connect_and_run() {
    if (!ConnectNamedPipe(requests_, nullptr) &&
        GetLastError() != ERROR_PIPE_CONNECTED) {
      fail(L"Python sidecar request pipe connection failed");
      return;
    }
    if (!ConnectNamedPipe(responses_, nullptr) &&
        GetLastError() != ERROR_PIPE_CONNECTED) {
      fail(L"Python sidecar response pipe connection failed");
      return;
    }
    std::string handshake;
    char ch = 0;
    while (handshake.size() < 256) {
      if (!read_exact(&ch, 1)) {
        fail(L"Python sidecar exited before its handshake");
        return;
      }
      handshake.push_back(ch);
      if (ch == '\n') break;
    }
    if (handshake != "PYWING1 " + to_utf8(token_) + "\n") {
      fail(L"Python sidecar handshake was rejected");
      return;
    }
    {
      std::lock_guard<std::mutex> lock(state_mutex_);
      ready_ = true;
    }
    ready_cv_.notify_all();
    reader_ = std::thread([this] { read_loop(); });
    writer_ = std::thread([this] { write_loop(); });
    channel_trace("reader and writer started");
  }

  void read_loop() {
    while (!stopping_) {
      uint32_t size = 0;
      if (!read_exact(&size, sizeof(size))) break;
      if (size > MAX_MESSAGE_BYTES) break;
      auto message = std::make_unique<std::string>(size, '\0');
      if (size && !read_exact(message->data(), size)) break;
      if (!PostMessageW(hwnd_, WM_SIDECAR_MESSAGE, 0,
                        reinterpret_cast<LPARAM>(message.release()))) {
        break;
      }
    }
    if (!stopping_) PostMessageW(hwnd_, WM_SIDECAR_FAILURE, 0, 0);
  }

  void write_loop() {
    while (true) {
      std::string message;
      {
        std::unique_lock<std::mutex> lock(queue_mutex_);
        queue_cv_.wait(lock, [this] { return stopping_ || !messages_.empty(); });
        if (stopping_) return;
        message = std::move(messages_.front());
        messages_.pop();
      }
      uint32_t size = static_cast<uint32_t>(message.size());
      channel_trace("writing " + std::to_string(size));
      if (!write_exact(reinterpret_cast<const char*>(&size), sizeof(size)) ||
          (size && !write_exact(message.data(), size))) {
        channel_trace("write failed " + std::to_string(GetLastError()));
        if (!stopping_) PostMessageW(hwnd_, WM_SIDECAR_FAILURE, 0, 0);
        return;
      }
      channel_trace("wrote " + std::to_string(size));
    }
  }

  HWND hwnd_ = nullptr;
  HANDLE requests_ = INVALID_HANDLE_VALUE;
  HANDLE responses_ = INVALID_HANDLE_VALUE;
  HANDLE process_ = nullptr;
  std::wstring pipe_name_;
  std::wstring token_;
  std::thread connector_;
  std::thread reader_;
  std::thread writer_;
  std::mutex state_mutex_;
  std::condition_variable ready_cv_;
  bool ready_ = false;
  bool failed_ = false;
  std::wstring error_;
  std::mutex queue_mutex_;
  std::condition_variable queue_cv_;
  std::queue<std::string> messages_;
  std::atomic<bool> stopping_{false};
};

typedef void(__cdecl* PnMessageHandler)(void*, const char*, const char*);
typedef void(__cdecl* PnResourceHandler)(void*, void*);
typedef int(__cdecl* PnAllowHandler)(void*, const char*);
typedef void(__cdecl* PnSimpleHandler)(void*);

struct Shim {
  HMODULE module = nullptr;
  HRESULT(__cdecl* env_create)(const wchar_t*, const wchar_t*, const wchar_t**, int);
  HRESULT(__cdecl* webview_create)(void*, void**);
  HRESULT(__cdecl* settings)(void*, int, int);
  void(__cdecl* on_web_message)(void*, PnMessageHandler, void*);
  void(__cdecl* on_navigation_starting)(void*, PnAllowHandler, void*);
  void(__cdecl* on_navigation_completed)(void*, PnSimpleHandler);
  void(__cdecl* on_resource_requested)(void*, PnResourceHandler);
  HRESULT(__cdecl* add_resource_filter)(void*, const wchar_t*);
  const wchar_t*(__cdecl* resource_uri)(void*);
  const wchar_t*(__cdecl* document_uri)(void*);
  HRESULT(__cdecl* respond_file)(void*, const wchar_t*, int, const wchar_t*);
  HRESULT(__cdecl* respond_status)(void*, int, const wchar_t*);
  HRESULT(__cdecl* add_init_script)(void*, const wchar_t*);
  HRESULT(__cdecl* navigate)(void*, const wchar_t*);
  HRESULT(__cdecl* post_message)(void*, const wchar_t*);
  HRESULT(__cdecl* set_bounds)(void*, int, int);
  HRESULT(__cdecl* set_background)(void*, int, int, int);
  HRESULT(__cdecl* set_visible)(void*, int);
  void(__cdecl* destroy)(void*);

  template <typename Fn>
  bool symbol(Fn* target, const char* name) {
    *target = reinterpret_cast<Fn>(GetProcAddress(module, name));
    return *target != nullptr;
  }

  bool load(const fs::path& path) {
    module = LoadLibraryW(path.c_str());
    if (!module) return false;
    return symbol(&env_create, "pn_env_create") &&
           symbol(&webview_create, "pn_webview_create") &&
           symbol(&settings, "pn_settings") &&
           symbol(&on_web_message, "pn_on_web_message") &&
           symbol(&on_navigation_starting, "pn_on_navigation_starting") &&
           symbol(&on_navigation_completed, "pn_on_navigation_completed") &&
           symbol(&on_resource_requested, "pn_on_resource_requested") &&
           symbol(&add_resource_filter, "pn_add_resource_filter") &&
           symbol(&resource_uri, "pn_resource_uri") &&
           symbol(&document_uri, "pn_document_uri") &&
           symbol(&respond_file, "pn_respond_file") &&
           symbol(&respond_status, "pn_respond_status") &&
           symbol(&add_init_script, "pn_add_init_script") &&
           symbol(&navigate, "pn_navigate") &&
           symbol(&post_message, "pn_post_message") &&
           symbol(&set_bounds, "pn_set_bounds") &&
           symbol(&set_background, "pn_set_background") &&
           symbol(&set_visible, "pn_set_visible") &&
           symbol(&destroy, "pn_destroy");
  }
};

class PrototypeApp {
 public:
  bool initialize(HINSTANCE instance, int show_command) {
    instance_ = instance;
    show_command_ = show_command;
    wchar_t module[32768];
    if (!GetModuleFileNameW(nullptr, module, 32768)) return fail(L"no executable path");
    executable_dir_ = fs::path(module).parent_path();
    if (!load_config(executable_dir_ / "sidecar.conf")) {
      return fail(L"could not read sidecar.conf beside the prototype executable");
    }
    WNDCLASSW window_class{};
    window_class.hInstance = instance_;
    window_class.lpszClassName = L"PywingNativeSidecarPrototype";
    window_class.lpfnWndProc = &PrototypeApp::window_proc;
    window_class.hCursor = LoadCursor(nullptr, IDC_ARROW);
    window_class.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
    if (!RegisterClassW(&window_class) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) {
      return fail(L"RegisterClassW failed");
    }
    hwnd_ = CreateWindowExW(0, window_class.lpszClassName,
                            L"pywing native sidecar prototype", WS_OVERLAPPEDWINDOW,
                            CW_USEDEFAULT, CW_USEDEFAULT, 720, 480, nullptr, nullptr,
                            instance_, this);
    if (!hwnd_) return fail(L"CreateWindowExW failed");

    if (!shim_.load(config_[L"shim"])) return fail(L"could not load pywing_native.dll");
    trace(L"shim loaded");
    if (!sidecar_.start(config_[L"python"], config_[L"sidecar"], config_[L"entry"],
                        hwnd_, &error_)) {
      return fail(error_);
    }
    trace(L"sidecar started");
    const wchar_t* origins[] = {L"pywing://localhost/"};
    HRESULT hr = shim_.env_create(config_[L"user_data"].c_str(), L"pywing", origins, 1);
    if (FAILED(hr)) return fail(L"WebView2 environment creation failed");
    trace(L"webview environment");
    hr = shim_.webview_create(hwnd_, &view_);
    if (FAILED(hr) || !view_) return fail(L"WebView2 controller creation failed");
    trace(L"webview controller");
    shim_.settings(view_, 0, 0);
    shim_.set_background(view_, 0xee, 0xf3, 0xef);
    shim_.on_web_message(view_, &PrototypeApp::on_web_message, this);
    shim_.on_navigation_starting(view_, &PrototypeApp::on_navigation_starting, this);
    shim_.on_navigation_completed(view_, &PrototypeApp::navigation_completed_callback);
    shim_.on_resource_requested(view_, &PrototypeApp::on_resource_requested);
    shim_.add_resource_filter(view_, L"pywing://localhost/*");
    std::string bridge = read_text_file(config_[L"bridge"]);
    replace_all(&bridge, "__PYWING_VERSION__", "0.0.6");
    replace_all(&bridge, "__PYWING_PROTOCOL_VERSION__", "1");
    shim_.add_init_script(view_, to_wide(bridge).c_str());
    if (!sidecar_.wait_ready(20000, &error_)) return fail(error_);
    trace(L"sidecar ready");
    shim_.navigate(view_, L"pywing://localhost/");
    ShowWindow(hwnd_, show_command_);
    UpdateWindow(hwnd_);
    trace(L"first-visible");
    if (GetEnvironmentVariableW(L"PYWING_BENCH_OUT", nullptr, 0)) {
      quit_watcher_ = std::thread([this] { watch_for_benchmark_quit(); });
    }
    return true;
  }

  int run() {
    MSG message;
    while (GetMessageW(&message, nullptr, 0, 0) > 0) {
      TranslateMessage(&message);
      DispatchMessageW(&message);
    }
    return (int)message.wParam;
  }

  void shutdown() {
    sidecar_.stop();
    if (quit_watcher_.joinable()) quit_watcher_.join();
    if (view_) {
      shim_.destroy(view_);
      view_ = nullptr;
    }
  }

 private:
  bool load_config(const fs::path& path) {
    std::ifstream input(path, std::ios::binary);
    if (!input) return false;
    std::string line;
    while (std::getline(input, line)) {
      if (!line.empty() && line.back() == '\r') line.pop_back();
      if (config_.empty() && line.size() >= 3 &&
          (unsigned char)line[0] == 0xef && (unsigned char)line[1] == 0xbb &&
          (unsigned char)line[2] == 0xbf) {
        line.erase(0, 3);
      }
      auto equals = line.find('=');
      if (equals == std::string::npos) continue;
      config_[to_wide(trim(line.substr(0, equals)))] =
          to_wide(trim(line.substr(equals + 1)));
    }
    for (const wchar_t* key : {L"python", L"sidecar", L"entry", L"frontend",
                               L"bridge", L"shim", L"user_data"}) {
      if (config_[key].empty()) return false;
    }
    SetEnvironmentVariableW(L"PYTHONPATH", config_[L"pythonpath"].c_str());
    return true;
  }

  bool fail(const std::wstring& message) {
    error_ = message;
    trace(L"error " + message);
    if (GetEnvironmentVariableW(L"PYWING_BENCH_OUT", nullptr, 0)) return false;
    MessageBoxW(nullptr, message.c_str(), L"pywing sidecar prototype", MB_ICONERROR);
    return false;
  }

  void trace(const std::wstring& label) {
    wchar_t buffer[32768];
    DWORD length = GetEnvironmentVariableW(L"PYWING_TRACE_OUT", buffer, 32768);
    if (!length || length >= 32768) return;
    std::ofstream output(fs::path(buffer), std::ios::app);
    output.precision(15);
    output << std::chrono::duration<double>(std::chrono::system_clock::now()
                                                .time_since_epoch())
                  .count()
           << " " << to_utf8(label) << "\n";
  }

  void watch_for_benchmark_quit() {
    wchar_t buffer[32768];
    DWORD length = GetEnvironmentVariableW(L"PYWING_BENCH_OUT", buffer, 32768);
    if (!length || length >= 32768) return;
    const fs::path quit = fs::path(std::wstring(buffer) + L".quit");
    for (int index = 0; index < 1200 && !stopping_; ++index) {
      if (fs::exists(quit)) {
        PostMessageW(hwnd_, WM_CLOSE, 0, 0);
        return;
      }
      Sleep(100);
    }
  }

  void post_json(const std::string& json) {
    if (view_) shim_.post_message(view_, to_wide(json).c_str());
  }

  void on_message(const char* raw, const char* source) {
    if (!raw || !source || std::string(source).rfind("pywing://localhost/", 0) != 0) {
      return;
    }
    const std::string message = unwrap_web_message(raw);
    const std::string command = json_string_field(message, "cmd");
    const std::string id = json_string_field(message, "id");
    if (command == "quit_app") {
      post_json(reply_json(id, true, "null"));
      PostMessageW(hwnd_, WM_CLOSE, 0, 0);
    } else if (command == "hide_window") {
      post_json(reply_json(id, true, "null"));
      ShowWindow(hwnd_, SW_HIDE);
    } else if (command == "open_window") {
      post_json(reply_json(id, false,
                           "open_window is not implemented by the sidecar prototype"));
    } else {
      sidecar_.send(message);
    }
  }

  int on_navigation(const char* uri) {
    return uri && std::string(uri).rfind("pywing://localhost/", 0) == 0;
  }

  static std::string percent_decode(const std::string& input) {
    std::string output;
    for (size_t index = 0; index < input.size(); ++index) {
      if (input[index] == '%' && index + 2 < input.size()) {
        auto hex = [](char ch) -> int {
          if (ch >= '0' && ch <= '9') return ch - '0';
          if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
          if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
          return -1;
        };
        int high = hex(input[index + 1]);
        int low = hex(input[index + 2]);
        if (high < 0 || low < 0) return {};
        output.push_back((char)((high << 4) | low));
        index += 2;
      } else {
        output.push_back(input[index]);
      }
    }
    return output;
  }

  static const wchar_t* mime_type(const fs::path& path) {
    std::wstring extension = path.extension().wstring();
    std::transform(extension.begin(), extension.end(), extension.begin(), towlower);
    if (extension == L".html") return L"text/html; charset=utf-8";
    if (extension == L".js") return L"text/javascript; charset=utf-8";
    if (extension == L".css") return L"text/css; charset=utf-8";
    if (extension == L".json" || extension == L".map") return L"application/json";
    if (extension == L".svg") return L"image/svg+xml";
    if (extension == L".png") return L"image/png";
    if (extension == L".gif") return L"image/gif";
    if (extension == L".ico") return L"image/x-icon";
    if (extension == L".woff2") return L"font/woff2";
    return L"application/octet-stream";
  }

  void on_resource(void* args) {
    const std::string uri = to_utf8(shim_.resource_uri(args));
    constexpr const char* origin = "pywing://localhost/";
    if (uri.rfind(origin, 0) != 0) {
      shim_.respond_status(args, 403, L"Forbidden");
      return;
    }
    std::string relative = uri.substr(std::char_traits<char>::length(origin));
    relative = relative.substr(0, relative.find_first_of("?#"));
    relative = percent_decode(relative);
    if (relative.empty()) relative = "index.html";
    if (relative.find('\\') != std::string::npos ||
        relative.find('\0') != std::string::npos ||
        relative.find(':') != std::string::npos ||
        relative.find("..") != std::string::npos) {
      shim_.respond_status(args, 403, L"Forbidden");
      return;
    }
    std::error_code ec;
    const fs::path root = fs::weakly_canonical(config_[L"frontend"], ec);
    const fs::path file = fs::weakly_canonical(root / to_wide(relative), ec);
    auto [root_end, nothing] = std::mismatch(root.begin(), root.end(), file.begin());
    if (ec || root_end != root.end() || !fs::is_regular_file(file, ec)) {
      shim_.respond_status(args, 404, L"Not Found");
      return;
    }
    const std::wstring headers = std::wstring(L"Content-Type: ") + mime_type(file) +
                                 L"\r\nCache-Control: no-cache"
                                 L"\r\nX-Content-Type-Options: nosniff";
    shim_.respond_file(args, file.c_str(), 200, headers.c_str());
  }

  void on_navigation_completed() {
    const std::string uri = to_utf8(shim_.document_uri(view_));
    trace(L"navigation completed " + to_wide(uri));
    if (uri.rfind("pywing://localhost/", 0) != 0) return;
    if (!GetEnvironmentVariableW(L"PYWING_BENCH_OUT", nullptr, 0)) return;
    const std::string javascript = R"JS((async () => {
  if (!window.pywing) {
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("bridge readiness timeout")), 15000);
      window.addEventListener("pywing-ready", () => {
        clearTimeout(timer);
        resolve();
      }, { once: true });
    });
  }
  try {
    const config = await window.pywing.invoke("_bench_ready", { dom_ms: performance.now() });
    const checks = {};
    checks.greet = (await window.pywing.invoke("greet", { name: "sidecar" })) ===
      "Hello, sidecar! (from Python)";
    checks.slow = (await window.pywing.invoke("slow_greet", { name: "sidecar", delay_ms: 1 })) ===
      "Hello, sidecar! (async, 1ms)";
    const progress = [];
    const unlisten = window.pywing.listen("greet-progress", ({ payload }) => progress.push(payload));
    checks.stream = (await window.pywing.invoke("stream_greet", { name: "sidecar", steps: 2 })) ===
      "Hello, sidecar! (streamed 2 events)";
    await new Promise((resolve) => setTimeout(resolve, 20));
    unlisten();
    checks.events = progress.length === 2 && progress.every((item, index) => item.step === index + 1);
    const roundTrip = async () => {
      const result = await window.pywing.invoke("add", { a: 2, b: 3 });
      if (result !== 5) throw new Error("IPC add returned an invalid result");
    };
    for (let index = 0; index < config.ipc_warmup; index += 1) await roundTrip();
    const samples = [];
    for (let index = 0; index < config.ipc_rounds; index += 1) {
      const started = performance.now();
      await roundTrip();
      samples.push(performance.now() - started);
    }
    await window.pywing.invoke("_bench_complete", { ipc_ms: samples, checks });
  } catch (error) {
    await window.pywing.invoke("_bench_complete", {
      ipc_ms: [], error: String(error && error.message ? error.message : error)
    }).catch(() => {});
  }
})();)JS";
    // ExecuteScript is intentionally obtained lazily so the normal shim surface
    // remains unchanged.
    using ExecuteScript = HRESULT(__cdecl*)(void*, const wchar_t*);
    auto execute = reinterpret_cast<ExecuteScript>(
        GetProcAddress(shim_.module, "pn_execute_script"));
    if (execute) execute(view_, to_wide(javascript).c_str());
  }

  static LRESULT CALLBACK window_proc(HWND hwnd, UINT message, WPARAM wparam,
                                      LPARAM lparam) {
    PrototypeApp* self = reinterpret_cast<PrototypeApp*>(
        GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    if (message == WM_NCCREATE) {
      auto* create = reinterpret_cast<CREATESTRUCTW*>(lparam);
      self = static_cast<PrototypeApp*>(create->lpCreateParams);
      SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(self));
      self->hwnd_ = hwnd;
    }
    if (!self) return DefWindowProcW(hwnd, message, wparam, lparam);
    switch (message) {
      case WM_SIZE:
        if (self->view_) {
          RECT bounds;
          GetClientRect(hwnd, &bounds);
          self->shim_.set_bounds(self->view_, bounds.right - bounds.left,
                                 bounds.bottom - bounds.top);
        }
        return 0;
      case WM_SIDECAR_MESSAGE: {
        std::unique_ptr<std::string> json(reinterpret_cast<std::string*>(lparam));
        self->post_json(*json);
        return 0;
      }
      case WM_SIDECAR_FAILURE:
        if (!self->stopping_) {
          MessageBoxW(hwnd, L"Python sidecar disconnected", L"pywing prototype",
                      MB_ICONERROR);
          DestroyWindow(hwnd);
        }
        return 0;
      case WM_CLOSE:
        DestroyWindow(hwnd);
        return 0;
      case WM_DESTROY:
        self->stopping_ = true;
        self->sidecar_.stop();
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(hwnd, message, wparam, lparam);
  }

  static void __cdecl on_web_message(void* user, const char* raw,
                                     const char* source) {
    static_cast<PrototypeApp*>(user)->on_message(raw, source);
  }
  static int __cdecl on_navigation_starting(void* user, const char* uri) {
    return static_cast<PrototypeApp*>(user)->on_navigation(uri);
  }
  static void __cdecl on_resource_requested(void* user, void* args) {
    static_cast<PrototypeApp*>(user)->on_resource(args);
  }
  static void __cdecl navigation_completed_callback(void* user) {
    static_cast<PrototypeApp*>(user)->on_navigation_completed();
  }

  HINSTANCE instance_ = nullptr;
  HWND hwnd_ = nullptr;
  int show_command_ = SW_SHOWDEFAULT;
  fs::path executable_dir_;
  std::map<std::wstring, std::wstring, std::less<>> config_;
  Shim shim_;
  void* view_ = nullptr;
  SidecarChannel sidecar_;
  std::thread quit_watcher_;
  std::atomic<bool> stopping_{false};
  std::wstring error_;
};

}  // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int show_command) {
  if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED))) return 2;
  PrototypeApp app;
  const bool initialized = app.initialize(instance, show_command);
  int result = 2;
  if (initialized) result = app.run();
  app.shutdown();
  CoUninitialize();
  return result;
}
