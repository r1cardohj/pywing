#define WINVER 0x0A00
#define _WIN32_WINNT 0x0A00
#define NOMINMAX
#include <windows.h>
#include <windowsx.h>
#include <imm.h>
#include <ole2.h>
#include <shellapi.h>
#include <shlobj.h>
#include <dwmapi.h>

#pragma comment(lib, "dwmapi.lib")

#include <algorithm>
#include <atomic>
#include <cmath>
#include <chrono>
#include <condition_variable>
#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cwchar>
#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "pn_host.h"

#ifndef DWMWA_SYSTEMBACKDROP_TYPE
#define DWMWA_SYSTEMBACKDROP_TYPE 38
#endif

namespace {
constexpr int kBackdropNone = 1;
constexpr int kBackdropMainWindow = 2;
constexpr int kBackdropTransientWindow = 3;
constexpr DWORD kWcaAccentPolicy = 19;
constexpr DWORD kAccentDisabled = 0;
constexpr DWORD kAccentEnableBlurBehind = 3;
constexpr DWORD kAccentEnableAcrylicBlurBehind = 4;

struct Win32AccentPolicy {
  DWORD accent_state;
  DWORD accent_flags;
  DWORD gradient_color;
  DWORD animation_id;
};

struct Win32CompositionAttributeData {
  DWORD attribute;
  void* data;
  DWORD data_size;
};

bool set_window_accent_policy(HWND hwnd, DWORD state, DWORD gradient_color_abgr) {
  if (!hwnd) return false;
  using SetCompositionFn = BOOL(WINAPI*)(HWND, Win32CompositionAttributeData*);
  static SetCompositionFn fn = reinterpret_cast<SetCompositionFn>(
      GetProcAddress(GetModuleHandleW(L"user32.dll"),
                     "SetWindowCompositionAttribute"));
  if (!fn) return false;
  Win32AccentPolicy accent{};
  accent.accent_state = state;
  accent.accent_flags = 0;
  accent.gradient_color = gradient_color_abgr;
  accent.animation_id = 0;
  Win32CompositionAttributeData data{};
  data.attribute = kWcaAccentPolicy;
  data.data = &accent;
  data.data_size = sizeof(accent);
  return fn(hwnd, &data) != FALSE;
}
}  // namespace

/* Exports from native/pywing_native.cpp linked into this binary. PnWebView is
 * opaque here; handles are held as void*. */
extern "C" {
void __cdecl pn_ui_internal_set_transparent_background(PnUiContext* context,
                                                       int enabled);
void __cdecl pn_ui_internal_mark_full_damage(PnUiContext* context);
void __cdecl pn_ui_internal_set_composition_attached(PnUiContext* context,
                                                    int attached);
HRESULT __cdecl pn_env_create(const wchar_t* user_data, const wchar_t* scheme,
                              const wchar_t** origins, int origin_count);
void __cdecl pn_env_destroy(void);
HRESULT __cdecl pn_webview_create(void* hwnd, void** out);
HRESULT __cdecl pn_settings(void* view, int devtools, int context_menus);
HRESULT __cdecl pn_set_browser_accelerator_keys(void* view, int enabled);
void __cdecl pn_on_web_message(void* view,
                               void(__cdecl* handler)(void*, const char*, const char*),
                               void* user);
void __cdecl pn_on_navigation_starting(void* view,
                                       int(__cdecl* handler)(void*, const char*),
                                       void* user);
void __cdecl pn_on_new_window(void* view,
                              void(__cdecl* handler)(void*, const char*),
                              void* user);
const wchar_t* __cdecl pn_document_uri(void* view);
void __cdecl pn_on_navigation_completed(void* view,
                                        void(__cdecl* handler)(void*));
void __cdecl pn_on_resource_requested(void* view,
                                      void(__cdecl* handler)(void*, void*));
HRESULT __cdecl pn_add_resource_filter(void* view, const wchar_t* filter);
const wchar_t* __cdecl pn_resource_uri(void* args);
HRESULT __cdecl pn_respond_file(void* args, const wchar_t* path, int status,
                                const wchar_t* headers);
HRESULT __cdecl pn_respond_status(void* args, int status,
                                  const wchar_t* reason);
HRESULT __cdecl pn_add_init_script(void* view, const wchar_t* js);
HRESULT __cdecl pn_execute_script(void* view, const wchar_t* js);
HRESULT __cdecl pn_capture_preview(void* view, const wchar_t* path);
HRESULT __cdecl pn_navigate(void* view, const wchar_t* url);
HRESULT __cdecl pn_reload(void* view);
HRESULT __cdecl pn_post_message(void* view, const wchar_t* json);
HRESULT __cdecl pn_set_bounds(void* view, int width, int height);
HRESULT __cdecl pn_set_background(void* view, int r, int g, int b);
HRESULT __cdecl pn_set_visible(void* view, int visible);
HRESULT __cdecl pn_set_background_mode(void* view, int background);
void __cdecl pn_destroy(void* view);
}

namespace {

constexpr wchar_t kClassName[] = L"PywingNativeHostWindow";
constexpr UINT_PTR kSmokeClickTimerId = 0x5102;
constexpr UINT_PTR kSmokeQuitTimerId = 0x5103;
constexpr UINT_PTR kSplashTimerId = 0x5104;
constexpr UINT_PTR kMaterialRedrawTimerId = 0x5105;
constexpr UINT WM_PN_TRAYICON = WM_APP + 30;
constexpr UINT kTrayIconId = 1;
#ifndef WM_MOUSEHWHEEL
#define WM_MOUSEHWHEEL 0x020E
#endif
constexpr UINT WM_PN_APPLY = WM_APP + 1;
constexpr UINT WM_PN_THEME = WM_APP + 2;
constexpr UINT WM_PN_SYNC = WM_APP + 3;
constexpr UINT WM_PN_INPUT = WM_APP + 4;
constexpr UINT WM_PN_REDRAW = WM_APP + 5;
constexpr uint32_t kModShift = 1u << 0;
constexpr uint32_t kModCtrl = 1u << 1;
constexpr uint32_t kModAlt = 1u << 2;
constexpr uint32_t kModRepeat = 1u << 20;

struct OwnedEvent {
  PnUiEvent event{};
  std::string text;
};

struct EventBatch {
  std::vector<PnUiEvent> events;
  std::vector<std::string> strings;
};

std::wstring utf8_to_wide(const char* text) {
  if (!text || !*text) return {};
  int len = MultiByteToWideChar(CP_UTF8, 0, text, -1, nullptr, 0);
  if (len <= 0) return L"pywing host";
  std::wstring out(static_cast<size_t>(len - 1), L'\0');
  MultiByteToWideChar(CP_UTF8, 0, text, -1, out.data(), len);
  return out;
}

std::string wide_to_utf8(const wchar_t* data, size_t chars) {
  if (!data || chars == 0) return {};
  int len = WideCharToMultiByte(CP_UTF8, 0, data, static_cast<int>(chars), nullptr,
                               0, nullptr, nullptr);
  if (len <= 0) return {};
  std::string out(static_cast<size_t>(len), '\0');
  WideCharToMultiByte(CP_UTF8, 0, data, static_cast<int>(chars), out.data(), len,
                      nullptr, nullptr);
  return out;
}

uint64_t now_ns() {
  return static_cast<uint64_t>(
      std::chrono::duration_cast<std::chrono::nanoseconds>(
          std::chrono::steady_clock::now().time_since_epoch())
          .count());
}

float query_dpi_scale(HWND hwnd) {
  using GetDpiForWindowFn = UINT(WINAPI*)(HWND);
  static GetDpiForWindowFn get_dpi = reinterpret_cast<GetDpiForWindowFn>(
      GetProcAddress(GetModuleHandleW(L"user32.dll"), "GetDpiForWindow"));
  UINT dpi = 96;
  if (get_dpi) {
    dpi = get_dpi(hwnd);
  } else if (HDC dc = GetDC(hwnd)) {
    dpi = static_cast<UINT>(GetDeviceCaps(dc, LOGPIXELSX));
    ReleaseDC(hwnd, dc);
  }
  return dpi > 0 ? static_cast<float>(dpi) / 96.0f : 1.0f;
}

void set_dpi_awareness() {
  using SetAwarenessFn = BOOL(WINAPI*)(DPI_AWARENESS_CONTEXT);
  static SetAwarenessFn set_awareness = reinterpret_cast<SetAwarenessFn>(
      GetProcAddress(GetModuleHandleW(L"user32.dll"),
                     "SetProcessDpiAwarenessContext"));
  if (set_awareness) {
    set_awareness(reinterpret_cast<DPI_AWARENESS_CONTEXT>(-4));
  }
}

void append_u16(std::vector<uint8_t>& buf, uint16_t v) {
  uint8_t raw[2];
  std::memcpy(raw, &v, sizeof(v));
  buf.insert(buf.end(), raw, raw + sizeof(raw));
}

void append_u32(std::vector<uint8_t>& buf, uint32_t v) {
  uint8_t raw[4];
  std::memcpy(raw, &v, sizeof(v));
  buf.insert(buf.end(), raw, raw + sizeof(raw));
}

void append_u64(std::vector<uint8_t>& buf, uint64_t v) {
  uint8_t raw[8];
  std::memcpy(raw, &v, sizeof(v));
  buf.insert(buf.end(), raw, raw + sizeof(raw));
}

void append_f32(std::vector<uint8_t>& buf, float v) {
  uint8_t raw[4];
  std::memcpy(raw, &v, sizeof(v));
  buf.insert(buf.end(), raw, raw + sizeof(raw));
}

void append_f64(std::vector<uint8_t>& buf, double v) {
  uint8_t raw[8];
  std::memcpy(raw, &v, sizeof(v));
  buf.insert(buf.end(), raw, raw + sizeof(raw));
}

void begin_op(std::vector<uint8_t>& buf, size_t op_start, uint16_t opcode) {
  size_t total = buf.size() - op_start;
  uint32_t total_u32 = static_cast<uint32_t>(total);
  std::memcpy(buf.data() + op_start, &total_u32, sizeof(total_u32));
  (void)opcode;
}

void append_header(std::vector<uint8_t>& buf, uint16_t opcode) {
  append_u32(buf, 8);
  append_u16(buf, opcode);
  append_u16(buf, 0);
}

void op_create(std::vector<uint8_t>& b, uint64_t id, uint32_t kind) {
  size_t start = b.size();
  append_header(b, 1);
  append_u64(b, id);
  append_u32(b, kind);
  begin_op(b, start, 1);
}

void op_set_root_child(std::vector<uint8_t>& b, uint64_t id) {
  size_t start = b.size();
  append_header(b, 3);
  append_u64(b, id);
  begin_op(b, start, 3);
}

void op_set_children(std::vector<uint8_t>& b, uint64_t id,
                     const std::vector<uint64_t>& children) {
  size_t start = b.size();
  append_header(b, 4);
  append_u64(b, id);
  append_u32(b, static_cast<uint32_t>(children.size()));
  for (uint64_t c : children) append_u64(b, c);
  begin_op(b, start, 4);
}

void op_set_text(std::vector<uint8_t>& b, uint64_t id, uint32_t prop,
                 const char* text) {
  size_t start = b.size();
  append_header(b, 5);
  append_u64(b, id);
  append_u32(b, prop);
  append_u32(b, PN_VALUE_STRING);
  size_t len = std::strlen(text);
  append_u32(b, static_cast<uint32_t>(len));
  b.insert(b.end(), text, text + len);
  begin_op(b, start, 5);
}

void op_set_float64(std::vector<uint8_t>& b, uint64_t id, uint32_t prop,
                    double value) {
  size_t start = b.size();
  append_header(b, 5);
  append_u64(b, id);
  append_u32(b, prop);
  append_u32(b, PN_VALUE_FLOAT64);
  append_f64(b, value);
  begin_op(b, start, 5);
}

void op_set_insets(std::vector<uint8_t>& b, uint64_t id, uint32_t prop, float l,
                   float t, float r, float bo) {
  size_t start = b.size();
  append_header(b, 5);
  append_u64(b, id);
  append_u32(b, prop);
  append_u32(b, PN_VALUE_INSETS);
  append_f32(b, l);
  append_f32(b, t);
  append_f32(b, r);
  append_f32(b, bo);
  begin_op(b, start, 5);
}

void op_set_event_mask(std::vector<uint8_t>& b, uint64_t id, uint32_t mask) {
  size_t start = b.size();
  append_header(b, 7);
  append_u64(b, id);
  append_u32(b, mask);
  begin_op(b, start, 7);
}

std::vector<uint8_t> build_initial_transaction() {
  std::vector<uint8_t> b;
  op_create(b, 10, 1);
  op_create(b, 11, 2);
  op_create(b, 12, 3);
  op_create(b, 13, 4);
  op_set_root_child(b, 10);
  op_set_children(b, 10, {11, 12, 13});
  op_set_insets(b, 10, 0x0103, 20.0f, 20.0f, 20.0f, 20.0f);
  op_set_float64(b, 10, 0x0102, 12.0);
  op_set_text(b, 11, 0x0300, "Native C++ host ready; waiting for Python...");
  op_set_text(b, 12, 0x0300, "Native button");
  op_set_event_mask(b, 12, 1);
  op_set_text(b, 13, 0x0300, "");
  op_set_text(b, 13, 0x0302, "type here");
  return b;
}

enum class SyncOp {
  Apply,
  Frame,
  Input,
  Snapshot,
  Bounds,
  Caret,
  GetFocused,
  FocusNode,
  SetTheme,
  CapturePng,
  SetMaterial,
  WebViewCreate,
  WebViewNavigate,
  WebViewReload,
  WebViewExecuteScript,
  WebViewPostMessage,
  WebViewDocumentUri,
  WebViewCapturePreview,
  WebViewClose,
  WebViewSetBackgroundMode,
  WebViewSetVisible,
  WebViewSetBackground,
  WebViewBrowserAccel,
  CreateChildWindow,
  MenuPopup,
  MenuBarSet,
  MenuItemState,
  TrayAdd,
  TrayRemove,
  HotkeyRegister,
  HotkeyUnregister,
  SplashStart,
  SplashStop,
  ClipboardGet,
  ClipboardSet,
};

struct SyncRequest {
  explicit SyncRequest(SyncOp op_kind) : op(op_kind) {}
  SyncOp op;
  std::vector<uint8_t> data;
  PnUiTheme theme{};
  PnNodeId node = 0;
  int full = 0;
  std::string path;
  int a = 0;
  int b = 0;
  int c = 0;
  int d = 0;
  std::string s1;
  std::string s2;
  std::string s3;
  std::string result_string;
  int int_result = 0;
  void* ptr_result = nullptr;

  std::mutex mutex;
  std::condition_variable cv;
  bool done = false;
  PnStatus status = PN_OK;
  PnUiError error{};
  PnUiUpdateResult update{};
  PnUiFrameResult frame{};
  PnUiInputEvent input{};
  std::string input_text;
  PnUiFeedback feedback{};
  PnUiRect rect{};
  PnNodeId focused = 0;
  char* snapshot = nullptr;
};

struct QueuedInput {
  PnUiInputEvent event{};
  std::string text;
};

struct OwnedWebEvent {
  int32_t type = 0;
  void* window = nullptr;
  std::string text;
  std::string source;
  uint64_t request_id = 0;
};

struct WebEventBatchStorage {
  PnHostWebEventBatch pub{};
  std::vector<PnHostWebEvent> events;
  std::vector<std::string> texts;
  std::vector<std::string> sources;
};

struct WebReply {
  bool done = false;
  int allow = 1;
  int status = 0;
  std::string headers;
  std::string file_path;
};

void drain_apply_and_theme(PnHost* host);
void execute_sync_request(PnHost* host, SyncRequest& req);
void drain_sync_requests(PnHost* host);
void drain_input_queue(PnHost* host);
void execute_web_sync_op(PnHost* host, struct SyncRequest& req);
PnHost* create_window_on_ui(const char* title_utf8, int width_px,
                            int height_px, float scale, bool is_primary);

}  // namespace

struct PnHost {
  HWND hwnd = nullptr;
  PnUiContext* ctx = nullptr;
  DWORD ui_thread_id = 0;
  float scale = 1.0f;
  uint32_t cursor = PN_CURSOR_DEFAULT;
  std::atomic<bool> quitting{false};
  bool loop_running = false;
  uint64_t next_frame_at_ns = 0;
  HANDLE frame_timer_handle = nullptr;
  bool tracking_mouse = false;
  bool composing = false;
  bool smoke = false;
  bool webview_smoke = false;
  bool ole_initialized = false;
  uint64_t click_events = 0;
  std::string smoke_png_path;

  std::mutex apply_mutex;
  std::vector<std::vector<uint8_t>> apply_queue;
  std::mutex theme_mutex;
  std::vector<PnUiTheme> theme_queue;
  std::mutex event_mutex;
  std::deque<OwnedEvent> event_queue;
  std::unique_ptr<EventBatch> out_batch;
  std::mutex sync_mutex;
  std::vector<std::shared_ptr<SyncRequest>> sync_queue;
  std::mutex last_error_mutex;
  PnStatus last_error_status = PN_OK;
  std::string last_error_message;
  std::mutex input_mutex;
  std::deque<QueuedInput> input_queue;

  bool is_primary = false;
  bool auto_free_on_destroy = false;
  bool registered_live = false;
  std::atomic<bool> close_interception{false};
  void* webview = nullptr;
  bool webview_background = false;
  std::string window_material;
  int material_redraw_ticks = 0;
  std::mutex web_wait_mutex;
  std::condition_variable web_wait_cv;
  uint64_t next_web_request_id = 1;
  std::unordered_map<uint64_t, WebReply> web_waiters;

  bool tray_added = false;
  HICON tray_icon = nullptr;
  bool tray_icon_owned = false;
  std::vector<int> hotkeys;
  HMENU menu_bar = nullptr;

  bool splash_active = false;
  int splash_frame = 0;
  std::wstring splash_title;
  std::wstring splash_subtitle;
  HFONT splash_title_font = nullptr;
  HFONT splash_subtitle_font = nullptr;
};

namespace {

void schedule_frame_timer(PnHost* host, uint64_t next_ns) {
  if (!host) return;
  if (next_ns == 0) {
    host->next_frame_at_ns = 0;
    return;
  }
  if (host->next_frame_at_ns != 0) return;
  uint64_t delay = next_ns < 1000000ull ? 1000000ull : next_ns;
  host->next_frame_at_ns = now_ns() + delay;
}

void drain_native_events(PnHost* host) {
  if (!host->ctx) return;
  for (;;) {
    const PnUiEvent* src = nullptr;
    PnStatus st = pn_ui_next_event(host->ctx, &src);
    if (st != PN_OK || !src) break;
    OwnedEvent owned;
    owned.event = *src;
    if (src->value.type == PN_VALUE_STRING &&
        src->value.data.string.data != nullptr) {
      owned.text.assign(src->value.data.string.data,
                        src->value.data.string.size);
      owned.event.value.data.string.data = nullptr;
      owned.event.value.data.string.size = owned.text.size();
    }
    if (owned.event.type == PN_EVENT_CLICK) ++host->click_events;
    {
      std::lock_guard<std::mutex> lock(host->event_mutex);
      host->event_queue.push_back(std::move(owned));
    }
    pn_ui_event_release(host->ctx, src);
  }
}

void clear_host_error(PnHost* host) {
  if (!host) return;
  std::lock_guard<std::mutex> lock(host->last_error_mutex);
  host->last_error_status = PN_OK;
  host->last_error_message.clear();
}

void record_host_error(PnHost* host, PnStatus status, const std::string& message) {
  if (!host) return;
  std::lock_guard<std::mutex> lock(host->last_error_mutex);
  if (status < 0) {
    host->last_error_status = status;
    host->last_error_message = message.empty()
                                   ? "native UI operation failed"
                                   : message;
  } else {
    host->last_error_status = PN_OK;
    host->last_error_message.clear();
  }
}

void do_frame(PnHost* host) {
  if (!host->ctx || host->webview) return;
  uint64_t frame_start_ns = now_ns();
  host->next_frame_at_ns = 0;
  PnUiFrameResult result{};
  result.struct_size = sizeof(result);
  PnUiError error{};
  error.struct_size = sizeof(error);
  pn_ui_frame(host->ctx, frame_start_ns, &result, &error);
  drain_native_events(host);
  if (result.next_frame_ns > 0) {
    uint64_t now = now_ns();
    uint64_t next_at = frame_start_ns + result.next_frame_ns;
    if (now > next_at && now - next_at > 33000000ull) {
      next_at = now + result.next_frame_ns;
    }
    host->next_frame_at_ns = next_at;
  }
}

bool set_system_backdrop_type(HWND hwnd, int backdrop) {
  if (!hwnd) return false;
  int value = backdrop;
  return SUCCEEDED(DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, &value,
                                         sizeof(value)));
}

PnStatus apply_window_material_impl(PnHost* host, std::string material) {
  if (!host || !host->hwnd) return PN_E_DEVICE_LOST;
  std::string normalized;
  for (unsigned char ch : material) {
    if (!std::isspace(ch)) normalized.push_back(
        static_cast<char>(std::tolower(ch)));
  }
  if (normalized.empty() || normalized == "off") normalized = "none";
  if (normalized != "none" && normalized != "glass" &&
      normalized != "glass-clear" && normalized != "vibrancy") {
    return PN_E_INVALID_ARGUMENT;
  }

  if (normalized == "none") {
    set_window_accent_policy(host->hwnd, kAccentDisabled, 0);
    set_system_backdrop_type(host->hwnd, kBackdropNone);
    host->window_material.clear();
    if (host->ctx && !host->webview) {
      pn_ui_internal_set_transparent_background(host->ctx, 0);
      pn_ui_request_redraw(host->ctx);
      host->material_redraw_ticks = 0;
      SetTimer(host->hwnd, kMaterialRedrawTimerId, 50, nullptr);
    }
    DwmFlush();
    return PN_OK;
  }

  if (host->ctx && !host->webview) {
    pn_ui_internal_set_transparent_background(host->ctx, 1);
  }

  bool applied = true;
  if (normalized == "vibrancy") {
    set_window_accent_policy(host->hwnd, kAccentDisabled, 0);
    applied = set_system_backdrop_type(host->hwnd, kBackdropMainWindow);
    if (!applied) {
      applied = set_window_accent_policy(
          host->hwnd, kAccentEnableAcrylicBlurBehind, 0xC8F7F7F7u);
    }
  } else {
    set_system_backdrop_type(host->hwnd, kBackdropNone);
    const DWORD tint = normalized == "glass-clear" ? 0x12FFFFFFu : 0x60FFFFFFu;
    applied = set_window_accent_policy(
        host->hwnd, kAccentEnableAcrylicBlurBehind, tint);
    if (!applied) {
      applied = set_window_accent_policy(
          host->hwnd, kAccentEnableBlurBehind, 0x40FFFFFFu);
    }
  }

  host->window_material = normalized;
  DwmFlush();
  if (host->ctx && !host->webview) {
    pn_ui_request_redraw(host->ctx);
    // Present fresh full frames over ~250ms so a frame rendered before DWM
    // finishes applying the new backdrop never stays frozen on screen.
    host->material_redraw_ticks = 0;
    SetTimer(host->hwnd, kMaterialRedrawTimerId, 50, nullptr);
  }
  return applied ? PN_OK : PN_E_UNSUPPORTED;
}

void apply_feedback(PnHost* host, uint32_t flags, uint64_t next_frame_ns,
                    uint32_t cursor) {
  if (flags & PN_FEEDBACK_CAPTURE_POINTER) {
    if (GetCapture() != host->hwnd) SetCapture(host->hwnd);
  }
  if (flags & PN_FEEDBACK_RELEASE_POINTER) {
    if (GetCapture() == host->hwnd) ReleaseCapture();
  }
  host->cursor = cursor;
  if (flags & PN_FEEDBACK_NEEDS_FRAME) {
    InvalidateRect(host->hwnd, nullptr, FALSE);
  }
  schedule_frame_timer(host, next_frame_ns);
}

void send_input(PnHost* host, PnUiInputEvent& ev) {
  if (!host->ctx) return;
  ev.struct_size = sizeof(PnUiInputEvent);
  ev.timestamp_ns = now_ns();
  PnUiFeedback feedback{};
  feedback.struct_size = sizeof(feedback);
  PnUiError error{};
  error.struct_size = sizeof(error);
  PnStatus status = pn_ui_input(host->ctx, &ev, &feedback, &error);
  if (status < 0) {
    std::fprintf(stderr, "pn_ui_input failed: %d %s\n", status, error.message);
    return;
  }
  apply_feedback(host, feedback.flags, feedback.next_frame_ns, feedback.cursor);
  drain_native_events(host);
}

void drain_apply_and_theme(PnHost* host) {
  if (!host->ctx) return;
  std::vector<std::vector<uint8_t>> chunks;
  {
    std::lock_guard<std::mutex> lock(host->apply_mutex);
    if (!host->apply_queue.empty()) {
      chunks.swap(host->apply_queue);
    }
  }
  std::vector<PnUiTheme> themes;
  {
    std::lock_guard<std::mutex> lock(host->theme_mutex);
    if (!host->theme_queue.empty()) themes.swap(host->theme_queue);
  }
  bool changed = false;
  if (!chunks.empty()) {
    size_t total = 0;
    for (const auto& c : chunks) total += c.size();
    std::vector<uint8_t> merged;
    merged.reserve(total);
    for (const auto& c : chunks) merged.insert(merged.end(), c.begin(), c.end());
    PnUiUpdateResult res{};
    res.struct_size = sizeof(res);
    PnUiError err{};
    err.struct_size = sizeof(err);
    PnStatus st = pn_ui_apply(host->ctx, merged.data(), merged.size(), &res, &err);
    if (st < 0) {
      std::fprintf(stderr, "pn_ui_apply failed: status=%d op=%u %s\n", st,
                   err.operation_index, err.message);
    } else {
      changed = true;
    }
  }
  for (const PnUiTheme& theme : themes) {
    pn_ui_set_theme(host->ctx, &theme);
    changed = true;
  }
  if (changed) do_frame(host);
}

void drain_input_queue(PnHost* host) {
  if (!host || !host->ctx) return;
  std::deque<QueuedInput> items;
  {
    std::lock_guard<std::mutex> lock(host->input_mutex);
    items.swap(host->input_queue);
  }
  if (items.empty()) return;
  for (const QueuedInput& item : items) {
    PnUiInputEvent ev = item.event;
    ev.struct_size = sizeof(ev);
    if (!ev.timestamp_ns) ev.timestamp_ns = now_ns();
    ev.text.data = item.text.empty() ? nullptr : item.text.data();
    ev.text.size = item.text.size();
    PnUiFeedback feedback{};
    feedback.struct_size = sizeof(feedback);
    PnUiError error{};
    error.struct_size = sizeof(error);
    PnStatus st = pn_ui_input(host->ctx, &ev, &feedback, &error);
    if (st < 0) {
      std::fprintf(stderr, "pn_ui_input failed: %d %s\n", st, error.message);
      continue;
    }
    apply_feedback(host, feedback.flags, feedback.next_frame_ns, feedback.cursor);
  }
  drain_native_events(host);
}

void set_request_error(SyncRequest& req, PnStatus code, const char* message) {
  req.status = code;
  req.error.struct_size = sizeof(req.error);
  req.error.code = code;
  std::snprintf(req.error.message, sizeof(req.error.message), "%s", message);
}

void execute_sync_request(PnHost* host, SyncRequest& req) {
  req.error.struct_size = sizeof(req.error);
  req.update.struct_size = sizeof(req.update);
  req.frame.struct_size = sizeof(req.frame);
  if (!host || !host->ctx || !host->hwnd || host->quitting.load()) {
    set_request_error(req, PN_E_DEVICE_LOST, "host window or UI context is closed");
    return;
  }
  drain_input_queue(host);
  drain_apply_and_theme(host);

  switch (req.op) {
    case SyncOp::Apply: {
      req.status = pn_ui_apply(host->ctx,
                               req.data.empty() ? nullptr : req.data.data(),
                               req.data.size(), &req.update, &req.error);
      if (req.status >= 0) {
        schedule_frame_timer(host, req.update.next_frame_ns);
        drain_native_events(host);
        if (req.update.change_flags) InvalidateRect(host->hwnd, nullptr, FALSE);
      }
      break;
    }
    case SyncOp::Frame: {
      req.status = pn_ui_frame(host->ctx, now_ns(), &req.frame, &req.error);
      if (req.status >= 0) {
        schedule_frame_timer(host, req.frame.next_frame_ns);
        drain_native_events(host);
      }
      break;
    }
    case SyncOp::Input: {
      PnUiInputEvent ev = req.input;
      ev.struct_size = sizeof(ev);
      if (!ev.timestamp_ns) ev.timestamp_ns = now_ns();
      ev.text.data = req.input_text.empty() ? nullptr : req.input_text.data();
      ev.text.size = req.input_text.size();
      req.feedback.struct_size = sizeof(req.feedback);
      req.status = pn_ui_input(host->ctx, &ev, &req.feedback, &req.error);
      if (req.status >= 0) {
        apply_feedback(host, req.feedback.flags, req.feedback.next_frame_ns,
                       req.feedback.cursor);
        drain_native_events(host);
      }
      break;
    }
    case SyncOp::Snapshot: {
      req.snapshot = pn_ui_snapshot_json(host->ctx, req.full);
      req.status = req.snapshot ? PN_OK : PN_E_DEVICE_LOST;
      if (!req.snapshot) {
        set_request_error(req, PN_E_DEVICE_LOST, "pn_ui_snapshot_json returned null");
      }
      break;
    }
    case SyncOp::Bounds:
      req.status = pn_ui_get_node_bounds(host->ctx, req.node, &req.rect, &req.error);
      break;
    case SyncOp::Caret:
      req.status = pn_ui_get_caret_rect(host->ctx, req.node, &req.rect, &req.error);
      break;
    case SyncOp::GetFocused:
      req.focused = pn_ui_get_focused_node(host->ctx);
      req.status = PN_OK;
      break;
    case SyncOp::FocusNode:
      req.status = pn_ui_focus_node(host->ctx, req.node, &req.error);
      if (req.status >= 0) {
        pn_ui_request_redraw(host->ctx);
        InvalidateRect(host->hwnd, nullptr, FALSE);
        do_frame(host);
      }
      break;
    case SyncOp::SetTheme: {
      PnUiTheme theme = req.theme;
      theme.struct_size = sizeof(theme);
      req.status = pn_ui_set_theme(host->ctx, &theme);
      if (req.status >= 0) do_frame(host);
      break;
    }
    case SyncOp::CapturePng:
      req.status =
          pn_ui_capture_png_utf8(host->ctx, req.path.c_str(), &req.error);
      break;
    case SyncOp::SetMaterial:
      req.status = apply_window_material_impl(host, req.s1);
      break;
    case SyncOp::WebViewCreate:
    case SyncOp::WebViewNavigate:
    case SyncOp::WebViewReload:
    case SyncOp::WebViewExecuteScript:
    case SyncOp::WebViewPostMessage:
    case SyncOp::WebViewDocumentUri:
    case SyncOp::WebViewCapturePreview:
    case SyncOp::WebViewClose:
    case SyncOp::WebViewSetBackgroundMode:
    case SyncOp::WebViewSetVisible:
    case SyncOp::WebViewSetBackground:
    case SyncOp::WebViewBrowserAccel:
    case SyncOp::CreateChildWindow:
    case SyncOp::MenuPopup:
    case SyncOp::MenuBarSet:
    case SyncOp::MenuItemState:
    case SyncOp::TrayAdd:
    case SyncOp::TrayRemove:
    case SyncOp::HotkeyRegister:
    case SyncOp::HotkeyUnregister:
    case SyncOp::SplashStart:
    case SyncOp::SplashStop:
    case SyncOp::ClipboardGet:
    case SyncOp::ClipboardSet:
      execute_web_sync_op(host, req);
      break;
  }
}

void cancel_pending_sync(PnHost* host, const char* reason) {
  if (!host) return;
  std::vector<std::shared_ptr<SyncRequest>> pending;
  {
    std::lock_guard<std::mutex> lock(host->sync_mutex);
    pending.swap(host->sync_queue);
  }
  for (const auto& req : pending) {
    {
      std::lock_guard<std::mutex> rlock(req->mutex);
      set_request_error(*req, PN_E_DEVICE_LOST, reason);
      req->done = true;
    }
    req->cv.notify_all();
  }
}

void drain_sync_requests(PnHost* host) {
  std::vector<std::shared_ptr<SyncRequest>> pending;
  {
    std::lock_guard<std::mutex> lock(host->sync_mutex);
    pending.swap(host->sync_queue);
  }
  for (const auto& req : pending) {
    execute_sync_request(host, *req);
    {
      std::lock_guard<std::mutex> lock(req->mutex);
      req->done = true;
    }
    req->cv.notify_all();
  }
}

// Runs req on the UI thread. Returns false when the host is closed or the
// 30s wait timed out; otherwise req->status carries the operation result.
bool run_sync_request(PnHost* host, const std::shared_ptr<SyncRequest>& req) {
  if (!host || !host->ctx || host->quitting.load()) {
    set_request_error(*req, PN_E_DEVICE_LOST, "host is closed or quitting");
    return false;
  }
  if (GetCurrentThreadId() == host->ui_thread_id) {
    execute_sync_request(host, *req);
    return true;
  }
  if (!host->hwnd || !host->loop_running) {
    set_request_error(*req, PN_E_DEVICE_LOST,
                      "host UI loop is not running");
    return false;
  }
  {
    std::lock_guard<std::mutex> lock(host->sync_mutex);
    host->sync_queue.push_back(req);
  }
  if (!PostMessageW(host->hwnd, WM_PN_SYNC, 0, 0)) {
    std::fprintf(stderr, "PostMessageW(WM_PN_SYNC) failed: %lu\n",
                 static_cast<unsigned long>(GetLastError()));
  }
  std::unique_lock<std::mutex> lock(req->mutex);
  if (!req->cv.wait_for(lock, std::chrono::seconds(30),
                        [&] { return req->done; })) {
    set_request_error(*req, PN_E_DEVICE_LOST,
                      "sync UI request timed out after 30s");
    std::fprintf(stderr, "pn_host sync request timed out\n");
    return false;
  }
  if (req->status < 0 && req->status != PN_E_DEVICE_LOST) {
    std::fprintf(stderr, "pn_host sync request failed: status=%d op=%u %s\n",
                 req->status, static_cast<unsigned>(req->op),
                 req->error.message);
  }
  return true;
}

// ---------------------------------------------------------------------------
// WebView2 host integration and window services (UI thread unless noted).
// ---------------------------------------------------------------------------

std::mutex g_web_lifecycle_mutex;
int g_host_webview_count = 0;
bool g_host_env_ready = false;

std::mutex g_web_event_mutex;
std::deque<OwnedWebEvent> g_web_event_queue;
std::unique_ptr<WebEventBatchStorage> g_web_out_batch;
std::mutex g_live_mutex;
std::vector<PnHost*> g_live_hosts;
std::atomic<bool> g_app_quit{false};
std::atomic<int> g_live_window_count{0};

void push_web_event(PnHost* host, OwnedWebEvent ev) {
  (void)host;
  {
    std::lock_guard<std::mutex> lock(g_web_event_mutex);
    g_web_event_queue.push_back(std::move(ev));
  }
}

PnStatus hresult_to_status(HRESULT hr) {
  return FAILED(hr) ? static_cast<PnStatus>(hr) : PN_OK;
}

void update_webview_bounds(PnHost* host) {
  if (!host || !host->webview || !host->hwnd) return;
  RECT rc{};
  GetClientRect(host->hwnd, &rc);
  int w = rc.right - rc.left;
  int h = rc.bottom - rc.top;
  if (w < 0) w = 0;
  if (h < 0) h = 0;
  pn_set_bounds(host->webview, w, h);
}

void* webview_handle(PnHost* host) {
  return host ? host->webview : nullptr;
}

// --- Minimal JSON parser for menu item definitions ---

struct JsonVal {
  enum Kind { Null, Bool, Num, Str, Arr, Obj } kind = Null;
  bool b = false;
  double num = 0;
  std::string str;
  std::vector<JsonVal> arr;
  std::map<std::string, JsonVal> obj;

  bool has(const char* key) const { return obj.find(key) != obj.end(); }
  const JsonVal& get(const char* key) const {
    static const JsonVal null_val;
    auto it = obj.find(key);
    return it == obj.end() ? null_val : it->second;
  }
};

struct JsonParser {
  const char* p = nullptr;
  bool ok = true;

  explicit JsonParser(const char* text) : p(text ? text : "") {}

  void ws() {
    while (*p && std::isspace(static_cast<unsigned char>(*p))) ++p;
  }

  bool hex4(uint32_t& out) {
    out = 0;
    for (int i = 0; i < 4; ++i) {
      char c = p[i];
      uint32_t v = 0;
      if (c >= '0' && c <= '9') v = static_cast<uint32_t>(c - '0');
      else if (c >= 'a' && c <= 'f') v = static_cast<uint32_t>(c - 'a' + 10);
      else if (c >= 'A' && c <= 'F') v = static_cast<uint32_t>(c - 'A' + 10);
      else return false;
      out = (out << 4) | v;
    }
    p += 4;
    return true;
  }

  bool parse_string(std::wstring& out) {
    if (*p != '"') return false;
    ++p;
    std::wstring ws;
    while (*p && *p != '"') {
      if (*p == '\\') {
        ++p;
        char esc = *p;
        if (!esc) return false;
        ++p;
        switch (esc) {
          case '"': ws.push_back(L'"'); break;
          case '\\': ws.push_back(L'\\'); break;
          case '/': ws.push_back(L'/'); break;
          case 'b': ws.push_back(L'\b'); break;
          case 'f': ws.push_back(L'\f'); break;
          case 'n': ws.push_back(L'\n'); break;
          case 'r': ws.push_back(L'\r'); break;
          case 't': ws.push_back(L'\t'); break;
          case 'u': {
            uint32_t code = 0;
            if (!hex4(code)) return false;
            ws.push_back(static_cast<wchar_t>(code));
            break;
          }
          default: return false;
        }
      } else {
        unsigned char lead = static_cast<unsigned char>(*p);
        int len = lead < 0x80 ? 1 : ((lead & 0xE0) == 0xC0 ? 2 : ((lead & 0xF0) == 0xE0 ? 3 : 4));
        char tmp[8]{};
        for (int i = 0; i < len; ++i) {
          if (!p[i]) return false;
          tmp[i] = p[i];
        }
        wchar_t wbuf[4]{};
        int n = MultiByteToWideChar(CP_UTF8, 0, tmp, len, wbuf, 4);
        if (n <= 0) return false;
        for (int i = 0; i < n; ++i) ws.push_back(wbuf[i]);
        p += len;
      }
    }
    if (*p != '"') return false;
    ++p;
    out = std::move(ws);
    return true;
  }

  JsonVal parse(int depth = 0) {
    JsonVal v;
    if (depth > 32) {
      ok = false;
      return v;
    }
    ws();
    if (*p == '{') {
      v.kind = JsonVal::Obj;
      ++p;
      ws();
      if (*p == '}') { ++p; return v; }
      for (;;) {
        ws();
        std::wstring key_w;
        if (!parse_string(key_w)) { ok = false; return v; }
        ws();
        if (*p != ':') { ok = false; return v; }
        ++p;
        JsonVal child = parse(depth + 1);
        if (!ok) return v;
        v.obj[wide_to_utf8(key_w.data(), key_w.size())] = std::move(child);
        ws();
        if (*p == ',') { ++p; continue; }
        if (*p == '}') { ++p; return v; }
        ok = false;
        return v;
      }
    }
    if (*p == '[') {
      v.kind = JsonVal::Arr;
      ++p;
      ws();
      if (*p == ']') { ++p; return v; }
      for (;;) {
        v.arr.push_back(parse(depth + 1));
        if (!ok) return v;
        ws();
        if (*p == ',') { ++p; continue; }
        if (*p == ']') { ++p; return v; }
        ok = false;
        return v;
      }
    }
    if (*p == '"') {
      std::wstring w;
      if (!parse_string(w)) { ok = false; return v; }
      v.kind = JsonVal::Str;
      v.str = wide_to_utf8(w.data(), w.size());
      return v;
    }
    if (std::strncmp(p, "true", 4) == 0) {
      p += 4;
      v.kind = JsonVal::Bool;
      v.b = true;
      return v;
    }
    if (std::strncmp(p, "false", 5) == 0) {
      p += 5;
      v.kind = JsonVal::Bool;
      v.b = false;
      return v;
    }
    if (std::strncmp(p, "null", 4) == 0) {
      p += 4;
      return v;
    }
    if (*p == '-' || (*p >= '0' && *p <= '9')) {
      char* end = nullptr;
      double num = std::strtod(p, &end);
      if (end == p) { ok = false; return v; }
      p = end;
      v.kind = JsonVal::Num;
      v.num = num;
      return v;
    }
    ok = false;
    return v;
  }
};

bool parse_json_root(const char* text, JsonVal& out) {
  if (!text || !*text) return false;
  JsonParser parser(text);
  out = parser.parse(0);
  parser.ws();
  return parser.ok && *parser.p == '\0';
}

std::wstring json_str_field(const JsonVal& obj, const char* key) {
  const JsonVal& v = obj.get(key);
  return v.kind == JsonVal::Str ? utf8_to_wide(v.str.c_str()) : L"";
}

bool json_bool_field(const JsonVal& obj, const char* key, bool def) {
  const JsonVal& v = obj.get(key);
  return v.kind == JsonVal::Bool ? v.b : def;
}

bool is_separator_item(const JsonVal& item) {
  if (item.kind == JsonVal::Null) return true;
  if (json_bool_field(item, "separator", false)) return true;
  if (!item.has("id") && item.get("text").str == "-") return true;
  return false;
}

HMENU build_menu_from_array(const JsonVal& arr, int depth) {
  HMENU menu = CreatePopupMenu();
  if (!menu) return nullptr;
  if (arr.kind != JsonVal::Arr || depth > 6) return menu;
  for (const JsonVal& item : arr.arr) {
    if (is_separator_item(item)) {
      AppendMenuW(menu, MF_SEPARATOR, 0, nullptr);
      continue;
    }
    std::wstring text = json_str_field(item, "text");
    const JsonVal& children = item.get("items");
    if (children.kind == JsonVal::Arr) {
      HMENU sub = build_menu_from_array(children, depth + 1);
      if (!sub) continue;
      UINT flags = MF_POPUP | MF_STRING;
      if (!json_bool_field(item, "enabled", true)) flags |= MF_GRAYED;
      AppendMenuW(menu, flags, reinterpret_cast<UINT_PTR>(sub), text.c_str());
      continue;
    }
    UINT id = static_cast<UINT>(item.get("id").num);
    UINT flags = MF_STRING;
    if (!json_bool_field(item, "enabled", true)) flags |= MF_GRAYED;
    if (json_bool_field(item, "checked", false)) flags |= MF_CHECKED;
    AppendMenuW(menu, flags, id, text.c_str());
  }
  return menu;
}

// --- WebView callbacks (all invoked by shim on the UI thread) ---

int web_navigation_start_sync(PnHost* host, void* hwnd, const char* uri,
                              int default_allow, int timeout_ms) {
  int fallback = default_allow ? 1 : 0;
  if (!host || host->quitting.load()) return fallback;
  uint64_t id = 0;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    id = host->next_web_request_id++;
    if (id == 0) id = host->next_web_request_id++;
    WebReply reply;
    reply.allow = fallback;
    host->web_waiters[id] = reply;
  }
  OwnedWebEvent ev;
  ev.type = PN_HOST_WEB_NAVIGATION_STARTING;
  ev.window = hwnd ? hwnd : host->hwnd;
  ev.text = uri ? uri : "";
  ev.source = uri ? uri : "";
  ev.request_id = id;
  push_web_event(host, std::move(ev));

  std::unique_lock<std::mutex> lock(host->web_wait_mutex);
  bool woke = host->web_wait_cv.wait_for(
      lock, std::chrono::milliseconds(timeout_ms), [&] {
        if (host->quitting.load()) return true;
        auto it = host->web_waiters.find(id);
        return it != host->web_waiters.end() && it->second.done;
      });
  int allow = fallback;
  auto it = host->web_waiters.find(id);
  if (woke && !host->quitting.load() && it != host->web_waiters.end() &&
      it->second.done) {
    allow = it->second.allow ? 1 : 0;
  }
  host->web_waiters.erase(id);
  return allow;
}

void apply_resource_reply(PnHost* host, void* args, int status,
                          const std::string& headers,
                          const std::string& file_path, bool worker_done) {
  if (!args) return;
  if (!worker_done) {
    if (status > 0) {
      if (!file_path.empty()) {
        HRESULT hr = pn_respond_file(args, utf8_to_wide(file_path.c_str()).c_str(),
                                     status, utf8_to_wide(headers.c_str()).c_str());
        if (SUCCEEDED(hr)) return;
      }
      pn_respond_status(args, status, status == 404 ? L"Not Found" : L"Error");
    } else {
      pn_respond_status(args, 500, L"Error");
    }
    return;
  }
  if (!file_path.empty()) {
    int st = status > 0 ? status : 200;
    std::string hdrs = headers;
    if (hdrs.empty()) hdrs = "Access-Control-Allow-Origin: *\nCache-Control: no-cache";
    HRESULT hr = pn_respond_file(args, utf8_to_wide(file_path.c_str()).c_str(), st,
                                 utf8_to_wide(hdrs.c_str()).c_str());
    if (FAILED(hr)) {
      pn_respond_status(args, 500, L"Error");
    }
    return;
  }
  if (status > 0) {
    pn_respond_status(args, status, status == 200 ? L"OK" :
                                     (status == 404 ? L"Not Found" : L"OK"));
  }
  // status == 0: leave response unset so WebView2 handles the request normally.
}

void web_resource_request_sync(PnHost* host, void* args, int fallback_status,
                               const char* fallback_headers,
                               const char* fallback_file, int timeout_ms) {
  if (!host || !args) return;
  if (host->quitting.load()) {
    pn_respond_status(args, 500, L"Error");
    return;
  }
  const wchar_t* uri_w = pn_resource_uri(args);
  std::string uri = wide_to_utf8(uri_w, uri_w ? wcslen(uri_w) : 0);

  uint64_t id = 0;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    id = host->next_web_request_id++;
    if (id == 0) id = host->next_web_request_id++;
    host->web_waiters[id] = WebReply{};
  }
  OwnedWebEvent ev;
  ev.type = PN_HOST_WEB_RESOURCE_REQUESTED;
  ev.window = host->hwnd;
  ev.text = uri;
  ev.request_id = id;
  push_web_event(host, std::move(ev));

  std::unique_lock<std::mutex> lock(host->web_wait_mutex);
  bool woke = host->web_wait_cv.wait_for(
      lock, std::chrono::milliseconds(timeout_ms), [&] {
        if (host->quitting.load()) return true;
        auto it = host->web_waiters.find(id);
        return it != host->web_waiters.end() && it->second.done;
      });
  bool worker_done = false;
  int status = fallback_status;
  std::string headers = fallback_headers ? fallback_headers : "";
  std::string file_path = fallback_file ? fallback_file : "";
  auto it = host->web_waiters.find(id);
  if (woke && !host->quitting.load() && it != host->web_waiters.end() &&
      it->second.done) {
    worker_done = true;
    status = it->second.status;
    headers = it->second.headers;
    file_path = it->second.file_path;
  }
  host->web_waiters.erase(id);
  lock.unlock();

  apply_resource_reply(host, args, status, headers, file_path, worker_done);
}

void __cdecl shim_on_web_message(void* user, const char* json,
                                 const char* source) {
  auto* host = static_cast<PnHost*>(user);
  if (!host || host->quitting.load()) return;
  OwnedWebEvent ev;
  ev.type = PN_HOST_WEB_MESSAGE;
  ev.window = host->hwnd;
  ev.text = json ? json : "";
  ev.source = source ? source : "";
  push_web_event(host, std::move(ev));
}

int __cdecl shim_on_nav_starting(void* user, const char* uri) {
  auto* host = static_cast<PnHost*>(user);
  return web_navigation_start_sync(host, host ? host->hwnd : nullptr, uri, 1,
                                   2000);
}

void __cdecl shim_on_nav_completed(void* user) {
  auto* host = static_cast<PnHost*>(user);
  if (!host || host->quitting.load()) return;
  OwnedWebEvent ev;
  ev.type = PN_HOST_WEB_NAVIGATION_COMPLETED;
  ev.window = host->hwnd;
  if (host->webview) {
    const wchar_t* uri = pn_document_uri(host->webview);
    if (uri) ev.text = wide_to_utf8(uri, wcslen(uri));
  }
  push_web_event(host, std::move(ev));
}

void __cdecl shim_on_new_window(void* user, const char* uri) {
  auto* host = static_cast<PnHost*>(user);
  if (!host || host->quitting.load()) return;
  OwnedWebEvent ev;
  ev.type = PN_HOST_WEB_NEW_WINDOW;
  ev.window = host->hwnd;
  ev.text = uri ? uri : "";
  push_web_event(host, std::move(ev));
}

void __cdecl shim_on_resource(void* user, void* args) {
  auto* host = static_cast<PnHost*>(user);
  web_resource_request_sync(host, args, 500, "", "", 3000);
}

void webview_close_impl(PnHost* host) {
  void* view = host ? host->webview : nullptr;
  if (view) {
    host->webview = nullptr;
    host->webview_background = false;
    pn_destroy(view);
    {
      std::lock_guard<std::mutex> lock(g_web_lifecycle_mutex);
      if (g_host_webview_count > 0) --g_host_webview_count;
      if (g_host_webview_count == 0 && g_host_env_ready) {
        pn_env_destroy();
        g_host_env_ready = false;
      }
    }
  }
  if (host) {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    host->web_wait_cv.notify_all();
  }
}

PnStatus webview_create_impl(PnHost* host, SyncRequest& req) {
  if (!host || !host->hwnd) return PN_E_INVALID_ARGUMENT;
  if (host->webview) return PN_OK;

  // WebView2 owns client composition on web host windows; detach the native
  // renderer's DirectComposition visual so it never overlays WebView2.
  pn_ui_internal_set_composition_attached(host->ctx, 0);

  std::wstring scheme_w = req.s2.empty() ? L"" : utf8_to_wide(req.s2.c_str());
  std::wstring origin_w = req.s3.empty() ? L"" : utf8_to_wide(req.s3.c_str());
  if (!scheme_w.empty() && origin_w.empty()) {
    origin_w = scheme_w + L"://localhost";
  }

  bool have_env = false;
  {
    std::lock_guard<std::mutex> lock(g_web_lifecycle_mutex);
    have_env = g_host_env_ready;
  }
  if (!have_env) {
    std::wstring user_data;
    DWORD env_len = GetEnvironmentVariableW(L"LOCALAPPDATA", nullptr, 0);
    if (env_len > 0) {
      std::wstring local(env_len, L'\0');
      DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", local.data(), env_len);
      if (n > 0 && n < env_len) {
        local.resize(n);
        user_data = local + L"\\pywing\\WebView2";
        SHCreateDirectoryExW(nullptr, user_data.c_str(), nullptr);
      }
    }
    std::wstring default_origin = origin_w.empty() ? L"http://localhost" : origin_w;
    const wchar_t* origins[1] = {default_origin.c_str()};
    const wchar_t** origins_ptr = scheme_w.empty() ? nullptr : origins;
    HRESULT env_hr = pn_env_create(
        user_data.empty() ? nullptr : user_data.c_str(),
        scheme_w.empty() ? nullptr : scheme_w.c_str(), origins_ptr,
        scheme_w.empty() ? 0 : 1);
    if (FAILED(env_hr)) {
      std::fprintf(stderr, "pn_env_create failed: hr=0x%08lx\n",
                   static_cast<unsigned long>(env_hr));
      return hresult_to_status(env_hr);
    }
    std::lock_guard<std::mutex> lock(g_web_lifecycle_mutex);
    g_host_env_ready = true;
  }

  void* view = nullptr;
  HRESULT hr = pn_webview_create(host->hwnd, &view);
  if (FAILED(hr) || !view) {
    std::fprintf(stderr, "pn_webview_create failed: hr=0x%08lx\n",
                 static_cast<unsigned long>(hr));
    return FAILED(hr) ? hresult_to_status(hr) : PN_E_DEVICE_LOST;
  }
  host->webview = view;
  {
    std::lock_guard<std::mutex> lock(g_web_lifecycle_mutex);
    ++g_host_webview_count;
  }

  pn_settings(view, req.a ? 1 : 0, req.b ? 1 : 0);
  pn_set_browser_accelerator_keys(view, req.a ? 1 : 0);

  pn_on_web_message(view, shim_on_web_message, host);
  pn_on_navigation_starting(view, shim_on_nav_starting, host);
  pn_on_new_window(view, shim_on_new_window, host);
  pn_on_navigation_completed(view, shim_on_nav_completed);

  if (!req.s1.empty()) {
    std::wstring bridge = utf8_to_wide(req.s1.c_str());
    pn_add_init_script(view, bridge.c_str());
  }
  if (!scheme_w.empty()) {
    std::wstring filter = scheme_w + L":*";
    pn_add_resource_filter(view, filter.c_str());
    pn_on_resource_requested(view, shim_on_resource);
  }

  update_webview_bounds(host);
  if (req.c) {
    host->webview_background = true;
    pn_set_background_mode(view, 1);
  } else {
    host->webview_background = false;
    pn_set_visible(view, 1);
  }

  // WebView is visible now (unless background mode); splash is no longer needed.
  if (host->splash_active && host->hwnd) {
    KillTimer(host->hwnd, kSplashTimerId);
    host->splash_active = false;
    if (host->splash_title_font) {
      DeleteObject(host->splash_title_font);
      host->splash_title_font = nullptr;
    }
    if (host->splash_subtitle_font) {
      DeleteObject(host->splash_subtitle_font);
      host->splash_subtitle_font = nullptr;
    }
  }

  if (!req.path.empty()) {
    std::wstring url = utf8_to_wide(req.path.c_str());
    HRESULT nav_hr = pn_navigate(view, url.c_str());
    if (FAILED(nav_hr)) return hresult_to_status(nav_hr);
  }
  return PN_OK;
}

// --- Menus ---

int menu_popup_impl(PnHost* host, const char* json_text, int use_pos = 0,
                    int x = 0, int y = 0) {
  JsonVal root;
  if (!host || !host->hwnd || !parse_json_root(json_text, root) ||
      root.kind != JsonVal::Arr) {
    return 0;
  }
  HMENU menu = build_menu_from_array(root, 0);
  if (!menu) return 0;
  POINT pt{};
  if (use_pos) {
    pt.x = x;
    pt.y = y;
  } else {
    GetCursorPos(&pt);
  }
  SetForegroundWindow(host->hwnd);
  int cmd = TrackPopupMenu(menu,
                           TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON,
                           pt.x, pt.y, 0, host->hwnd, nullptr);
  PostMessageW(host->hwnd, WM_NULL, 0, 0);
  DestroyMenu(menu);
  return cmd;
}

HMENU find_menu_owner_for_cmd(HMENU menu, UINT cmd) {
  if (!menu || cmd == 0) return nullptr;
  int count = GetMenuItemCount(menu);
  for (int i = 0; i < count; ++i) {
    if (GetMenuItemID(menu, i) == cmd) return menu;
    HMENU sub = GetSubMenu(menu, i);
    if (sub) {
      HMENU owner = find_menu_owner_for_cmd(sub, cmd);
      if (owner) return owner;
    }
  }
  return nullptr;
}

PnStatus menu_item_state_impl(PnHost* host, UINT cmd, int flags) {
  if (!host || !host->hwnd) return PN_E_INVALID_ARGUMENT;
  HMENU bar = GetMenu(host->hwnd);
  HMENU owner = find_menu_owner_for_cmd(bar, cmd);
  if (!owner) return PN_E_INVALID_ARGUMENT;
  if (flags & 1) {
    CheckMenuItem(owner, cmd,
                  MF_BYCOMMAND | ((flags & 2) ? MF_CHECKED : MF_UNCHECKED));
  }
  if (flags & 4) {
    EnableMenuItem(owner, cmd,
                   MF_BYCOMMAND | ((flags & 8) ? MF_ENABLED : MF_GRAYED));
  }
  DrawMenuBar(host->hwnd);
  return PN_OK;
}

PnStatus menu_bar_set_impl(PnHost* host, const char* json_text) {
  if (!host || !host->hwnd) return PN_E_INVALID_ARGUMENT;
  JsonVal root;
  if (!parse_json_root(json_text, root) || root.kind != JsonVal::Arr) {
    return PN_E_INVALID_ARGUMENT;
  }
  if (root.arr.empty()) {
    SetMenu(host->hwnd, nullptr);
    if (host->menu_bar) DestroyMenu(host->menu_bar);
    host->menu_bar = nullptr;
    DrawMenuBar(host->hwnd);
    return PN_OK;
  }

  bool has_top_level_submenus = false;
  for (const JsonVal& item : root.arr) {
    if (item.get("items").kind == JsonVal::Arr) has_top_level_submenus = true;
  }

  HMENU bar = CreateMenu();
  if (!bar) return PN_E_DEVICE_LOST;
  if (has_top_level_submenus) {
    for (const JsonVal& item : root.arr) {
      if (item.get("items").kind != JsonVal::Arr) continue;
      HMENU sub = build_menu_from_array(item.get("items"), 1);
      std::wstring label = json_str_field(item, "text");
      UINT flags = MF_POPUP | MF_STRING;
      if (!json_bool_field(item, "enabled", true)) flags |= MF_GRAYED;
      AppendMenuW(bar, flags, reinterpret_cast<UINT_PTR>(sub), label.c_str());
    }
  } else {
    // Flat items grouped by their "menu" label (default "Menu"), preserving order.
    std::vector<std::string> order;
    std::map<std::string, JsonVal> groups;
    for (const JsonVal& item : root.arr) {
      std::string group = item.has("menu") ? item.get("menu").str : "Menu";
      if (group.empty()) group = "Menu";
      if (groups.find(group) == groups.end()) {
        order.push_back(group);
        JsonVal sub;
        sub.kind = JsonVal::Arr;
        groups[group] = std::move(sub);
      }
      groups[group].arr.push_back(item);
    }
    for (const std::string& group : order) {
      HMENU sub = build_menu_from_array(groups[group], 1);
      std::wstring label = utf8_to_wide(group.c_str());
      AppendMenuW(bar, MF_POPUP | MF_STRING, reinterpret_cast<UINT_PTR>(sub),
                  label.c_str());
    }
  }

  HMENU old = host->menu_bar;
  SetMenu(host->hwnd, bar);
  DrawMenuBar(host->hwnd);
  host->menu_bar = bar;
  if (old) DestroyMenu(old);
  return PN_OK;
}

// --- Tray icon ---

void tray_remove_impl(PnHost* host) {
  if (!host) return;
  if (host->tray_added && host->hwnd) {
    NOTIFYICONDATAW nid{};
    nid.cbSize = sizeof(nid);
    nid.hWnd = host->hwnd;
    nid.uID = kTrayIconId;
    Shell_NotifyIconW(NIM_DELETE, &nid);
  }
  host->tray_added = false;
  if (host->tray_icon && host->tray_icon_owned) {
    DestroyIcon(host->tray_icon);
  }
  host->tray_icon = nullptr;
  host->tray_icon_owned = false;
}

PnStatus tray_add_impl(PnHost* host, const char* tooltip, const char* icon_path) {
  if (!host || !host->hwnd) return PN_E_INVALID_ARGUMENT;
  tray_remove_impl(host);
  HICON icon = nullptr;
  bool owned = false;
  if (icon_path && *icon_path) {
    icon = static_cast<HICON>(LoadImageW(
        nullptr, utf8_to_wide(icon_path).c_str(), IMAGE_ICON, 0, 0,
        LR_LOADFROMFILE | LR_DEFAULTSIZE));
    if (icon) owned = true;
  }
  if (!icon) {
    icon = LoadIconW(nullptr, MAKEINTRESOURCEW(32512));
    owned = false;
  }
  NOTIFYICONDATAW nid{};
  nid.cbSize = sizeof(nid);
  nid.hWnd = host->hwnd;
  nid.uID = kTrayIconId;
  nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
  nid.uCallbackMessage = WM_PN_TRAYICON;
  nid.hIcon = icon;
  std::wstring tip = utf8_to_wide(tooltip && *tooltip ? tooltip : "pywing");
  wcsncpy_s(nid.szTip, tip.c_str(), _TRUNCATE);
  if (!Shell_NotifyIconW(NIM_ADD, &nid)) {
    if (icon && owned) DestroyIcon(icon);
    return PN_E_DEVICE_LOST;
  }
  host->tray_added = true;
  host->tray_icon = icon;
  host->tray_icon_owned = owned;
  return PN_OK;
}

// --- Hotkeys ---

PnStatus hotkey_register_impl(PnHost* host, int id, int modifiers, int vk) {
  if (!host || !host->hwnd || id <= 0) return PN_E_INVALID_ARGUMENT;
  if (!RegisterHotKey(host->hwnd, id, static_cast<UINT>(modifiers),
                      static_cast<UINT>(vk))) {
    std::fprintf(stderr, "RegisterHotKey(%d, 0x%x, 0x%x) failed: %lu\n", id,
                 modifiers, vk, static_cast<unsigned long>(GetLastError()));
    return PN_E_DEVICE_LOST;
  }
  if (std::find(host->hotkeys.begin(), host->hotkeys.end(), id) ==
      host->hotkeys.end()) {
    host->hotkeys.push_back(id);
  }
  return PN_OK;
}

PnStatus hotkey_unregister_impl(PnHost* host, int id) {
  if (!host || !host->hwnd) return PN_E_INVALID_ARGUMENT;
  BOOL ok = UnregisterHotKey(host->hwnd, id);
  host->hotkeys.erase(
      std::remove(host->hotkeys.begin(), host->hotkeys.end(), id),
      host->hotkeys.end());
  return ok ? PN_OK : PN_E_DEVICE_LOST;
}

// --- Splash ---

HFONT create_splash_font(int height, int weight) {
  return CreateFontW(height, 0, 0, 0, weight, FALSE, FALSE, FALSE,
                     DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                     CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_DONTCARE,
                     L"Segoe UI");
}

void splash_stop_impl(PnHost* host, bool redraw) {
  if (!host) return;
  if (host->hwnd) KillTimer(host->hwnd, kSplashTimerId);
  host->splash_active = false;
  if (host->splash_title_font) {
    DeleteObject(host->splash_title_font);
    host->splash_title_font = nullptr;
  }
  if (host->splash_subtitle_font) {
    DeleteObject(host->splash_subtitle_font);
    host->splash_subtitle_font = nullptr;
  }
  if (redraw && host->hwnd) InvalidateRect(host->hwnd, nullptr, FALSE);
}

PnStatus splash_start_impl(PnHost* host, const char* title, const char* subtitle) {
  if (!host || !host->hwnd) return PN_E_INVALID_ARGUMENT;
  splash_stop_impl(host, false);
  host->splash_title = utf8_to_wide(title ? title : "");
  host->splash_subtitle = utf8_to_wide(subtitle ? subtitle : "");
  host->splash_title_font = create_splash_font(-34, FW_SEMIBOLD);
  host->splash_subtitle_font = create_splash_font(-18, FW_NORMAL);
  host->splash_frame = 0;
  host->splash_active = true;
  SetTimer(host->hwnd, kSplashTimerId, 50, nullptr);
  InvalidateRect(host->hwnd, nullptr, FALSE);
  return PN_OK;
}

void paint_splash(PnHost* host, HWND hwnd, HDC hdc, const RECT& client) {
  int w = client.right - client.left;
  int h = client.bottom - client.top;
  if (w <= 0 || h <= 0) return;
  HDC mem = CreateCompatibleDC(hdc);
  HBITMAP bmp = CreateCompatibleBitmap(hdc, w, h);
  HGDIOBJ prev_bmp = SelectObject(mem, bmp);

  RECT full{0, 0, w, h};
  HBRUSH bg = CreateSolidBrush(RGB(245, 247, 250));
  FillRect(mem, &full, bg);
  DeleteObject(bg);
  SetBkMode(mem, TRANSPARENT);

  UINT flags = DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS;
  int center_y = h / 2;
  if (host->splash_title_font) {
    HGDIOBJ old = SelectObject(mem, host->splash_title_font);
    SetTextColor(mem, RGB(30, 35, 45));
    RECT tr{0, center_y - 60, w, center_y - 8};
    DrawTextW(mem, host->splash_title.c_str(), -1, &tr, flags);
    SelectObject(mem, old);
  }
  if (host->splash_subtitle_font) {
    HGDIOBJ old = SelectObject(mem, host->splash_subtitle_font);
    SetTextColor(mem, RGB(95, 105, 120));
    RECT sr{0, center_y - 6, w, center_y + 26};
    DrawTextW(mem, host->splash_subtitle.c_str(), -1, &sr, flags);
    SelectObject(mem, old);
  }

  int cx = w / 2;
  int cy = center_y + 62;
  int radius = 14;
  for (int i = 0; i < 8; ++i) {
    int phase = (i - (host->splash_frame % 8) + 16) % 8;
    int shade = 60 + phase * 24;
    if (shade > 220) shade = 220;
    HPEN pen = CreatePen(PS_SOLID, 3, RGB(shade, shade + 5, shade + 12));
    HGDIOBJ old = SelectObject(mem, pen);
    double angle = (i * 45.0) * 3.14159265 / 180.0;
    int x1 = cx + static_cast<int>((radius - 6) * std::cos(angle));
    int y1 = cy + static_cast<int>((radius - 6) * std::sin(angle));
    int x2 = cx + static_cast<int>((radius + 4) * std::cos(angle));
    int y2 = cy + static_cast<int>((radius + 4) * std::sin(angle));
    MoveToEx(mem, x1, y1, nullptr);
    LineTo(mem, x2, y2);
    SelectObject(mem, old);
    DeleteObject(pen);
  }

  BitBlt(hdc, 0, 0, w, h, mem, 0, 0, SRCCOPY);
  SelectObject(mem, prev_bmp);
  DeleteObject(bmp);
  DeleteDC(mem);
}

// --- Clipboard ---

std::string clipboard_get_impl(PnHost* host) {
  if (!host || !host->hwnd) return {};
  if (!OpenClipboard(host->hwnd)) return {};
  std::string out;
  if (IsClipboardFormatAvailable(CF_UNICODETEXT)) {
    HANDLE h = GetClipboardData(CF_UNICODETEXT);
    if (h) {
      void* ptr = GlobalLock(h);
      if (ptr) {
        std::wstring w(static_cast<wchar_t*>(ptr));
        out = wide_to_utf8(w.data(), w.size());
        GlobalUnlock(h);
      }
    }
  }
  CloseClipboard();
  return out;
}

PnStatus clipboard_set_impl(PnHost* host, const char* text) {
  if (!host || !host->hwnd) return PN_E_INVALID_ARGUMENT;
  std::wstring w = utf8_to_wide(text ? text : "");
  SIZE_T bytes = (w.size() + 1) * sizeof(wchar_t);
  HGLOBAL mem = GlobalAlloc(GMEM_MOVEABLE, bytes);
  if (!mem) return PN_E_DEVICE_LOST;
  void* dst = GlobalLock(mem);
  if (!dst) {
    GlobalFree(mem);
    return PN_E_DEVICE_LOST;
  }
  std::memcpy(dst, w.c_str(), bytes);
  GlobalUnlock(mem);

  if (!OpenClipboard(host->hwnd)) {
    GlobalFree(mem);
    return PN_E_DEVICE_LOST;
  }
  EmptyClipboard();
  HANDLE placed = SetClipboardData(CF_UNICODETEXT, mem);
  CloseClipboard();
  if (!placed) {
    GlobalFree(mem);
    return PN_E_DEVICE_LOST;
  }
  return PN_OK;
}

void webview_cleanup_services(PnHost* host) {
  if (!host) return;
  webview_close_impl(host);
  splash_stop_impl(host, false);
  tray_remove_impl(host);
  if (host->hwnd) {
    for (int id : host->hotkeys) UnregisterHotKey(host->hwnd, id);
  }
  host->hotkeys.clear();
  if (host->menu_bar && host->hwnd) {
    SetMenu(host->hwnd, nullptr);
    DestroyMenu(host->menu_bar);
    host->menu_bar = nullptr;
  }
}

void execute_web_sync_op(PnHost* host, SyncRequest& req) {
  req.status = PN_OK;
  switch (req.op) {
    case SyncOp::WebViewCreate:
      req.status = webview_create_impl(
          host, req);
      break;
    case SyncOp::WebViewNavigate: {
      void* view = webview_handle(host);
      if (!view || req.s1.empty()) {
        req.status = PN_E_INVALID_ARGUMENT;
        break;
      }
      req.status = hresult_to_status(pn_navigate(view, utf8_to_wide(req.s1.c_str()).c_str()));
      break;
    }
    case SyncOp::WebViewReload: {
      void* view = webview_handle(host);
      if (!view) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      req.status = hresult_to_status(pn_reload(view));
      break;
    }
    case SyncOp::WebViewExecuteScript: {
      void* view = webview_handle(host);
      if (!view || req.s1.empty()) {
        req.status = PN_E_INVALID_ARGUMENT;
        break;
      }
      req.status = hresult_to_status(pn_execute_script(view, utf8_to_wide(req.s1.c_str()).c_str()));
      break;
    }
    case SyncOp::WebViewPostMessage: {
      void* view = webview_handle(host);
      if (!view) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      req.status = hresult_to_status(pn_post_message(view, utf8_to_wide(req.s1.c_str()).c_str()));
      break;
    }
    case SyncOp::WebViewDocumentUri: {
      void* view = webview_handle(host);
      if (!view) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      const wchar_t* uri = pn_document_uri(view);
      req.result_string = wide_to_utf8(uri, uri ? wcslen(uri) : 0);
      break;
    }
    case SyncOp::WebViewCapturePreview: {
      void* view = webview_handle(host);
      if (!view || req.s1.empty()) {
        req.status = PN_E_INVALID_ARGUMENT;
        break;
      }
      req.status = hresult_to_status(pn_capture_preview(view, utf8_to_wide(req.s1.c_str()).c_str()));
      break;
    }
    case SyncOp::WebViewClose:
      webview_close_impl(host);
      break;
    case SyncOp::WebViewSetBackgroundMode: {
      void* view = webview_handle(host);
      if (!view) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      req.status = hresult_to_status(pn_set_background_mode(view, req.a ? 1 : 0));
      if (req.status >= 0) host->webview_background = req.a != 0;
      break;
    }
    case SyncOp::WebViewSetVisible: {
      void* view = webview_handle(host);
      if (!view) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      req.status = hresult_to_status(pn_set_visible(view, req.a ? 1 : 0));
      break;
    }
    case SyncOp::WebViewSetBackground: {
      void* view = webview_handle(host);
      if (!view) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      req.status = hresult_to_status(pn_set_background(view, req.a, req.b, req.c));
      break;
    }
    case SyncOp::MenuPopup:
      req.int_result =
          menu_popup_impl(host, req.s1.c_str(), req.a, req.b, req.c);
      break;
    case SyncOp::MenuBarSet:
      req.status = menu_bar_set_impl(host, req.s1.c_str());
      break;
    case SyncOp::MenuItemState:
      req.status = menu_item_state_impl(host, static_cast<UINT>(req.a), req.b);
      break;
    case SyncOp::WebViewBrowserAccel: {
      void* view = webview_handle(host);
      if (!view) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      req.status = hresult_to_status(
          pn_set_browser_accelerator_keys(view, req.a ? 1 : 0));
      break;
    }
    case SyncOp::CreateChildWindow: {
      PnHost* child = create_window_on_ui(
          req.s1.empty() ? "pywing" : req.s1.c_str(), req.a, req.b, 0.0f, false);
      if (!child) {
        req.status = PN_E_DEVICE_LOST;
        break;
      }
      req.ptr_result = child;
      break;
    }
    case SyncOp::TrayAdd:
      req.status = tray_add_impl(host, req.s1.c_str(), req.s2.c_str());
      break;
    case SyncOp::TrayRemove:
      tray_remove_impl(host);
      break;
    case SyncOp::HotkeyRegister:
      req.status = hotkey_register_impl(host, req.a, req.b, req.c);
      break;
    case SyncOp::HotkeyUnregister:
      req.status = hotkey_unregister_impl(host, req.a);
      break;
    case SyncOp::SplashStart:
      req.status = splash_start_impl(host, req.s1.c_str(), req.s2.c_str());
      break;
    case SyncOp::SplashStop:
      splash_stop_impl(host, true);
      break;
    case SyncOp::ClipboardGet:
      req.result_string = clipboard_get_impl(host);
      break;
    case SyncOp::ClipboardSet:
      req.status = clipboard_set_impl(host, req.s1.c_str());
      break;
    default:
      req.status = PN_E_INVALID_ARGUMENT;
      break;
  }
}

char* copy_cstring_alloc(const std::string& s) {
  char* buf = new char[s.size() + 1];
  std::memcpy(buf, s.c_str(), s.size() + 1);
  return buf;
}

uint32_t current_modifiers(LPARAM lparam) {
  uint32_t m = 0;
  if (GetKeyState(VK_SHIFT) & 0x8000) m |= kModShift;
  if (GetKeyState(VK_CONTROL) & 0x8000) m |= kModCtrl;
  if (GetKeyState(VK_MENU) & 0x8000) m |= kModAlt;
  if (lparam & (static_cast<LPARAM>(1) << 30)) m |= kModRepeat;
  return m;
}

float client_x(LPARAM lparam) {
  return static_cast<float>(static_cast<short>(LOWORD(lparam)));
}

float client_y(LPARAM lparam) {
  return static_cast<float>(static_cast<short>(HIWORD(lparam)));
}

void ensure_mouse_tracking(PnHost* host) {
  if (!host->tracking_mouse) {
    TRACKMOUSEEVENT tme{};
    tme.cbSize = sizeof(tme);
    tme.dwFlags = TME_LEAVE;
    tme.hwndTrack = host->hwnd;
    if (TrackMouseEvent(&tme)) host->tracking_mouse = true;
  }
}

void position_ime_window(PnHost* host, HIMC imc) {
  if (!host->ctx || !imc) return;
  PnNodeId focused = pn_ui_get_focused_node(host->ctx);
  if (!focused) return;
  PnUiRect caret{};
  PnUiError err{};
  err.struct_size = sizeof(err);
  if (pn_ui_get_caret_rect(host->ctx, focused, &caret, &err) != PN_OK) return;
  PnUiRect bounds{};
  pn_ui_get_node_bounds(host->ctx, focused, &bounds, &err);
  COMPOSITIONFORM cf{};
  cf.dwStyle = CFS_POINT;
  cf.ptCurrentPos.x = static_cast<LONG>(caret.x * host->scale);
  cf.ptCurrentPos.y =
      static_cast<LONG>((caret.y + caret.height) * host->scale);
  cf.rcArea.left = static_cast<LONG>(bounds.x * host->scale);
  cf.rcArea.top = static_cast<LONG>(bounds.y * host->scale);
  cf.rcArea.right = static_cast<LONG>((bounds.x + bounds.width) * host->scale);
  cf.rcArea.bottom =
      static_cast<LONG>((bounds.y + bounds.height) * host->scale);
  ImmSetCompositionWindow(imc, &cf);
}

std::wstring get_composition_string(HIMC imc, DWORD index) {
  LONG bytes = ImmGetCompositionStringW(imc, index, nullptr, 0);
  if (bytes <= 0) return {};
  std::wstring out(static_cast<size_t>(bytes / sizeof(wchar_t)), L'\0');
  LONG copied =
      ImmGetCompositionStringW(imc, index, out.data(), bytes);
  if (copied > 0 && copied <= bytes) {
    out.resize(static_cast<size_t>(copied / sizeof(wchar_t)));
  }
  return out;
}

void send_composition(PnHost* host, const std::wstring& text, uint32_t cursor) {
  std::string utf8 = wide_to_utf8(text.data(), text.size());
  PnUiInputEvent ev{};
  ev.type = PN_INPUT_COMPOSITION;
  ev.key = cursor;
  ev.text.data = utf8.empty() ? "" : utf8.data();
  ev.text.size = utf8.size();
  send_input(host, ev);
}

void send_text(PnHost* host, const std::wstring& text) {
  std::string utf8 = wide_to_utf8(text.data(), text.size());
  if (utf8.empty()) return;
  PnUiInputEvent ev{};
  ev.type = PN_INPUT_TEXT;
  ev.text.data = utf8.data();
  ev.text.size = utf8.size();
  send_input(host, ev);
}

HCURSOR cursor_handle_for(uint32_t kind) {
  switch (kind) {
    case PN_CURSOR_POINTER:
      return LoadCursorW(nullptr, reinterpret_cast<LPCWSTR>(IDC_HAND));
    case PN_CURSOR_TEXT:
      return LoadCursorW(nullptr, reinterpret_cast<LPCWSTR>(IDC_IBEAM));
    case PN_CURSOR_RESIZE_H:
      return LoadCursorW(nullptr, reinterpret_cast<LPCWSTR>(IDC_SIZEWE));
    case PN_CURSOR_RESIZE_V:
      return LoadCursorW(nullptr, reinterpret_cast<LPCWSTR>(IDC_SIZENS));
    case PN_CURSOR_DEFAULT:
    default:
      return LoadCursorW(nullptr, reinterpret_cast<LPCWSTR>(IDC_ARROW));
  }
}

void synthesize_demo_click(PnHost* host) {
  PnUiRect bounds{};
  PnUiError err{};
  err.struct_size = sizeof(err);
  if (pn_ui_get_node_bounds(host->ctx, 102, &bounds, &err) != PN_OK) {
    std::fprintf(stderr, "smoke: button node 102 not found yet\n");
    return;
  }
  float cx = bounds.x + bounds.width * 0.5f;
  float cy = bounds.y + bounds.height * 0.5f;
  PnUiInputEvent down{};
  down.type = PN_INPUT_POINTER_DOWN;
  down.x = cx;
  down.y = cy;
  down.button = 1;
  down.pointer_id = 1;
  send_input(host, down);
  PnUiInputEvent up{};
  up.type = PN_INPUT_POINTER_UP;
  up.x = cx;
  up.y = cy;
  up.button = 1;
  up.pointer_id = 1;
  send_input(host, up);
  std::fprintf(stderr,
               "smoke: synthesized click at (%.1f, %.1f), click_events=%llu\n",
               cx, cy, static_cast<unsigned long long>(host->click_events));
}

LRESULT CALLBACK host_wnd_proc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam) {
  if (msg == WM_NCCREATE) {
    auto* cs = reinterpret_cast<CREATESTRUCTW*>(lParam);
    SetWindowLongPtrW(hwnd, GWLP_USERDATA,
                      reinterpret_cast<LONG_PTR>(cs->lpCreateParams));
  }
  PnHost* host =
      reinterpret_cast<PnHost*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));

  switch (msg) {
    case WM_PAINT: {
      PAINTSTRUCT ps;
      BeginPaint(hwnd, &ps);
      if (host && host->splash_active) {
        RECT rc{};
        GetClientRect(hwnd, &rc);
        paint_splash(host, hwnd, ps.hdc, rc);
      } else if (host && host->ctx && !host->webview) {
        do_frame(host);
      }
      EndPaint(hwnd, &ps);
      return 0;
    }
    case WM_ERASEBKGND:
      return 1;
    case WM_SIZE: {
      if (host && host->ctx) {
        host->scale = query_dpi_scale(hwnd);
        RECT rc{};
        GetClientRect(hwnd, &rc);
        uint32_t w = static_cast<uint32_t>(rc.right - rc.left > 0 ? rc.right - rc.left : LOWORD(lParam));
        uint32_t h = static_cast<uint32_t>(rc.bottom - rc.top > 0 ? rc.bottom - rc.top : HIWORD(lParam));
        PnUiError err{};
        err.struct_size = sizeof(err);
        pn_ui_resize(host->ctx, w, h, host->scale, &err);
        if (!host->webview) do_frame(host);
      }
      if (host && host->webview) update_webview_bounds(host);
      return 0;
    }
    case WM_DPICHANGED: {
      if (host && host->ctx) {
        host->scale = static_cast<float>(HIWORD(wParam)) / 96.0f;
        RECT* suggested = reinterpret_cast<RECT*>(lParam);
        SetWindowPos(hwnd, nullptr, suggested->left, suggested->top,
                     suggested->right - suggested->left,
                     suggested->bottom - suggested->top,
                     SWP_NOZORDER | SWP_NOACTIVATE);
        RECT rc{};
        GetClientRect(hwnd, &rc);
        PnUiError err{};
        err.struct_size = sizeof(err);
        pn_ui_resize(host->ctx, static_cast<uint32_t>(rc.right),
                     static_cast<uint32_t>(rc.bottom), host->scale, &err);
        if (!host->webview) do_frame(host);
      }
      if (host && host->webview) update_webview_bounds(host);
      return 0;
    }
    case WM_PN_TRAYICON: {
      if (host) {
        OwnedWebEvent ev;
        ev.type = PN_HOST_TRAY_ICON;
        ev.window = hwnd;
        ev.text = std::to_string(static_cast<unsigned long long>(
            static_cast<unsigned int>(lParam)));
        push_web_event(host, std::move(ev));
      }
      return 0;
    }
    case WM_HOTKEY: {
      if (host) {
        OwnedWebEvent ev;
        ev.type = PN_HOST_HOTKEY;
        ev.window = hwnd;
        ev.text = std::to_string(static_cast<long long>(wParam));
        push_web_event(host, std::move(ev));
      }
      return 0;
    }
    case WM_COMMAND: {
      if (host && HIWORD(wParam) == 0 && LOWORD(wParam) != 0) {
        OwnedWebEvent ev;
        ev.type = PN_HOST_MENU_COMMAND;
        ev.window = hwnd;
        ev.text = std::to_string(static_cast<unsigned int>(LOWORD(wParam)));
        push_web_event(host, std::move(ev));
        return 0;
      }
      break;
    }
    case WM_SETCURSOR:
      if (host) SetCursor(cursor_handle_for(host->cursor));
      else SetCursor(LoadCursorW(nullptr, reinterpret_cast<LPCWSTR>(IDC_ARROW)));
      return TRUE;
    case WM_SETFOCUS:
    case WM_KILLFOCUS: {
      if (host && host->ctx) {
        PnUiInputEvent ev{};
        ev.type = msg == WM_SETFOCUS ? PN_INPUT_FOCUS_IN : PN_INPUT_FOCUS_OUT;
        send_input(host, ev);
      }
      return 0;
    }
    case WM_MOUSEMOVE: {
      if (host && host->ctx) {
        ensure_mouse_tracking(host);
        PnUiInputEvent ev{};
        ev.type = PN_INPUT_POINTER_MOVE;
        ev.x = client_x(lParam) / host->scale;
        ev.y = client_y(lParam) / host->scale;
        ev.pointer_id = 1;
        ev.modifiers = current_modifiers(lParam);
        send_input(host, ev);
      }
      return 0;
    }
    case WM_MOUSELEAVE: {
      if (host) {
        host->tracking_mouse = false;
        if (host->ctx) {
          PnUiInputEvent ev{};
          ev.type = PN_INPUT_POINTER_LEAVE;
          ev.x = -1.0f;
          ev.y = -1.0f;
          send_input(host, ev);
        }
      }
      return 0;
    }
    case WM_LBUTTONDOWN:
    case WM_MBUTTONDOWN:
    case WM_RBUTTONDOWN:
    case WM_LBUTTONUP:
    case WM_MBUTTONUP:
    case WM_RBUTTONUP: {
      if (host && host->ctx) {
        PnUiInputEvent ev{};
        bool is_down = (msg == WM_LBUTTONDOWN || msg == WM_MBUTTONDOWN ||
                        msg == WM_RBUTTONDOWN);
        ev.type = is_down ? PN_INPUT_POINTER_DOWN : PN_INPUT_POINTER_UP;
        ev.x = client_x(lParam) / host->scale;
        ev.y = client_y(lParam) / host->scale;
        ev.button = (msg == WM_LBUTTONDOWN || msg == WM_LBUTTONUP)
                        ? 1
                        : ((msg == WM_MBUTTONDOWN || msg == WM_MBUTTONUP) ? 2 : 3);
        ev.pointer_id = 1;
        ev.modifiers = current_modifiers(lParam);
        if (msg == WM_LBUTTONDOWN) SetFocus(hwnd);
        ensure_mouse_tracking(host);
        send_input(host, ev);
      }
      return 0;
    }
    case WM_CAPTURECHANGED: {
      if (host && host->ctx) {
        PnUiInputEvent ev{};
        ev.type = PN_INPUT_POINTER_CANCEL;
        ev.x = client_x(lParam) / host->scale;
        ev.y = client_y(lParam) / host->scale;
        send_input(host, ev);
      }
      return 0;
    }
    case WM_MOUSEWHEEL:
    case WM_MOUSEHWHEEL: {
      if (host && host->ctx) {
        POINT pt{static_cast<LONG>(client_x(lParam)),
                 static_cast<LONG>(client_y(lParam))};
        ScreenToClient(hwnd, &pt);
        PnUiInputEvent ev{};
        ev.type = PN_INPUT_WHEEL;
        ev.x = static_cast<float>(pt.x) / host->scale;
        ev.y = static_cast<float>(pt.y) / host->scale;
        float delta =
            static_cast<float>(GET_WHEEL_DELTA_WPARAM(wParam)) * 0.5f;
        if (msg == WM_MOUSEWHEEL) {
          ev.delta_y = -delta;
        } else {
          ev.delta_x = delta;
        }
        ev.modifiers = current_modifiers(0);
        send_input(host, ev);
      }
      return 0;
    }
    case WM_KEYDOWN:
    case WM_KEYUP: {
      if (host && host->ctx && !host->composing) {
        PnUiInputEvent ev{};
        ev.type = msg == WM_KEYDOWN ? PN_INPUT_KEY_DOWN : PN_INPUT_KEY_UP;
        ev.key = static_cast<uint32_t>(wParam);
        ev.modifiers = current_modifiers(lParam);
        send_input(host, ev);
      }
      return 0;
    }
    case WM_SYSKEYDOWN:
    case WM_SYSKEYUP: {
      if (host && host->ctx) {
        PnUiInputEvent ev{};
        ev.type = msg == WM_SYSKEYDOWN ? PN_INPUT_KEY_DOWN : PN_INPUT_KEY_UP;
        ev.key = static_cast<uint32_t>(wParam);
        ev.modifiers = current_modifiers(lParam);
        send_input(host, ev);
      }
      break;
    }
    case WM_CHAR: {
      if (host && host->ctx && !host->composing &&
          !(GetKeyState(VK_CONTROL) & 0x8000) && wParam >= 32) {
        std::wstring w(1, static_cast<wchar_t>(wParam));
        send_text(host, w);
      }
      return 0;
    }
    case WM_IME_STARTCOMPOSITION: {
      if (host) {
        host->composing = true;
        if (HIMC imc = ImmGetContext(hwnd)) {
          position_ime_window(host, imc);
          ImmReleaseContext(hwnd, imc);
        }
      }
      return 0;
    }
    case WM_IME_COMPOSITION: {
      if (!host || !host->ctx) return 0;
      HIMC imc = ImmGetContext(hwnd);
      if (!imc) return 0;
      position_ime_window(host, imc);
      if (lParam & GCS_RESULTSTR) {
        std::wstring result = get_composition_string(imc, GCS_RESULTSTR);
        if (!result.empty()) send_text(host, result);
        send_composition(host, L"", 0);
      } else if (lParam & GCS_COMPSTR) {
        std::wstring comp = get_composition_string(imc, GCS_COMPSTR);
        LONG cursor_pos = ImmGetCompositionStringW(imc, GCS_CURSORPOS, nullptr, 0);
        if (cursor_pos < 0) cursor_pos = 0;
        size_t clamped = std::min(static_cast<size_t>(cursor_pos), comp.size());
        uint32_t codepoints = 0;
        for (size_t i = 0; i < clamped; ++i) {
          wchar_t ch = comp[i];
          if (!(ch >= 0xDC00 && ch <= 0xDFFF)) ++codepoints;
        }
        send_composition(host, comp, codepoints);
      }
      ImmReleaseContext(hwnd, imc);
      return 0;
    }
    case WM_IME_ENDCOMPOSITION: {
      if (host) {
        host->composing = false;
        if (host->ctx) send_composition(host, L"", 0);
      }
      return 0;
    }
    case WM_PN_APPLY:
    case WM_PN_THEME:
      if (host) {
        drain_apply_and_theme(host);
      }
      return 0;
    case WM_PN_INPUT:
      if (host) {
        drain_input_queue(host);
      }
      return 0;
    case WM_PN_SYNC:
      if (host) {
        drain_sync_requests(host);
      }
      return 0;
    case WM_PN_REDRAW:
      if (host) {
        drain_input_queue(host);
        drain_apply_and_theme(host);
        if (host->ctx) pn_ui_request_redraw(host->ctx);
        InvalidateRect(hwnd, nullptr, FALSE);
      }
      return 0;
    case WM_TIMER: {
      if (!host) break;
      if (wParam == kMaterialRedrawTimerId) {
        if (host->ctx && !host->webview) {
          pn_ui_internal_mark_full_damage(host->ctx);
          do_frame(host);
        }
        if (++host->material_redraw_ticks >= 5) {
          KillTimer(hwnd, kMaterialRedrawTimerId);
        }
        return 0;
      }
      if (wParam == kSmokeClickTimerId) {
        KillTimer(hwnd, kSmokeClickTimerId);
        synthesize_demo_click(host);
        do_frame(host);
        return 0;
      }
      if (wParam == kSmokeQuitTimerId) {
        KillTimer(hwnd, kSmokeQuitTimerId);
        drain_apply_and_theme(host);
        do_frame(host);
        PnUiError err{};
        err.struct_size = sizeof(err);
        PnStatus st = pn_ui_capture_png_utf8(host->ctx,
                                             host->smoke_png_path.c_str(), &err);
        unsigned long long png_bytes = 0;
        WIN32_FILE_ATTRIBUTE_DATA fad{};
        if (GetFileAttributesExA(host->smoke_png_path.c_str(),
                                GetFileExInfoStandard, &fad)) {
          png_bytes = (static_cast<unsigned long long>(fad.nFileSizeHigh) << 32) |
                      fad.nFileSizeLow;
        }
        if (st < 0) {
          std::fprintf(stderr, "smoke capture failed: status=%d %s\n", st,
                       err.message);
        }
        std::fprintf(stderr, "SMOKE_OK %llu %llu\n", png_bytes,
                     static_cast<unsigned long long>(host->click_events));
        std::fflush(stderr);
        pn_host_post_quit(host);
        return 0;
      }
      if (wParam == kSplashTimerId) {
        if (host && host->splash_active) {
          ++host->splash_frame;
          InvalidateRect(hwnd, nullptr, FALSE);
        }
        return 0;
      }
      break;
    }
    case WM_CLOSE: {
      const bool force_close =
          (wParam == 1) || g_app_quit.load() || (host && host->quitting.load());
      if (!force_close && host && host->close_interception.load()) {
        OwnedWebEvent ev;
        ev.type = PN_HOST_CLOSE_REQUESTED;
        ev.window = hwnd;
        push_web_event(host, std::move(ev));
        return 0;
      }
      if (host) {
        host->quitting.store(true);
        {
          std::lock_guard<std::mutex> lock(host->web_wait_mutex);
          host->web_wait_cv.notify_all();
        }
        webview_cleanup_services(host);
      }
      DestroyWindow(hwnd);
      return 0;
    }
    case WM_DESTROY: {
      bool should_quit = g_app_quit.load();
      if (host) {
        host->quitting.store(true);
        cancel_pending_sync(host, "window destroyed");
        webview_cleanup_services(host);
        OwnedWebEvent ev;
        ev.type = PN_HOST_WINDOW_CLOSED;
        ev.window = hwnd;
        push_web_event(host, std::move(ev));
        host->next_frame_at_ns = 0;
        if (host->ctx) {
          pn_ui_destroy(host->ctx);
          host->ctx = nullptr;
        }
        if (host->ole_initialized) {
          OleUninitialize();
          host->ole_initialized = false;
        }
        bool dec = false;
        {
          std::lock_guard<std::mutex> lock(g_live_mutex);
          if (host->registered_live) {
            dec = true;
            host->registered_live = false;
            for (auto it = g_live_hosts.begin(); it != g_live_hosts.end(); ++it) {
              if (*it == host) {
                g_live_hosts.erase(it);
                break;
              }
            }
          }
        }
        host->hwnd = nullptr;
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, 0);
        if (dec) {
          int remaining = --g_live_window_count;
          if (remaining <= 0) should_quit = true;
        } else if (g_live_window_count.load() <= 0) {
          should_quit = true;
        }
      } else if (g_live_window_count.load() <= 0) {
        should_quit = true;
      }
      if (should_quit) PostQuitMessage(0);
      return 0;
    }
    case WM_NCDESTROY: {
      SetWindowLongPtrW(hwnd, GWLP_USERDATA, 0);
      LRESULT r = DefWindowProcW(hwnd, msg, wParam, lParam);
      if (host && host->auto_free_on_destroy) {
        host->hwnd = nullptr;
        if (host->ctx) {
          pn_ui_destroy(host->ctx);
          host->ctx = nullptr;
        }
        delete host;
      }
      return r;
    }
    default:
      break;
  }
  return DefWindowProcW(hwnd, msg, wParam, lParam);
}

PnHost* create_window_on_ui(const char* title_utf8, int width_px,
                            int height_px, float scale, bool is_primary) {
  set_dpi_awareness();
  HINSTANCE instance = GetModuleHandleW(nullptr);
  WNDCLASSEXW existing{};
  if (!GetClassInfoExW(instance, kClassName, &existing)) {
    WNDCLASSEXW wc{};
    wc.cbSize = sizeof(wc);
    wc.style = CS_OWNDC;
    wc.lpfnWndProc = host_wnd_proc;
    wc.hInstance = instance;
    wc.hCursor = LoadCursorW(nullptr, reinterpret_cast<LPCWSTR>(IDC_ARROW));
    wc.lpszClassName = kClassName;
    if (!RegisterClassExW(&wc)) {
      std::fprintf(stderr, "RegisterClassExW failed: %lu\n",
                   static_cast<unsigned long>(GetLastError()));
      return nullptr;
    }
  }

  std::unique_ptr<PnHost> host(new PnHost());
  host->is_primary = is_primary;
  host->auto_free_on_destroy = !is_primary;
  host->loop_running = !is_primary;
  host->ui_thread_id = GetCurrentThreadId();
  wchar_t smoke_buf[8]{};
  DWORD smoke_len =
      GetEnvironmentVariableW(L"PYWING_HOST_SMOKE", smoke_buf, 8);
  host->smoke = (smoke_len > 0 && wcscmp(smoke_buf, L"1") == 0);

  DWORD style = WS_OVERLAPPEDWINDOW;
  bool no_redirect = !is_primary;
  if (is_primary) {
    char env_buf[8]{};
    DWORD env_n = GetEnvironmentVariableA(
        "PYWING_NATIVE_UI_WINDOW", env_buf, static_cast<DWORD>(sizeof(env_buf)));
    no_redirect = env_n > 0 ? std::string(env_buf) == "1" : true;
  }
  DWORD ex_style = no_redirect ? WS_EX_NOREDIRECTIONBITMAP : 0;
  RECT win_rect{0, 0, width_px, height_px};
  AdjustWindowRectEx(&win_rect, style, FALSE, 0);
  int win_w = static_cast<int>(win_rect.right - win_rect.left);
  int win_h = static_cast<int>(win_rect.bottom - win_rect.top);
  std::wstring title = utf8_to_wide(title_utf8 ? title_utf8 : "pywing host");
  HRESULT ole_hr = OleInitialize(nullptr);
  bool ole_ok = SUCCEEDED(ole_hr);
  if (!ole_ok) {
    std::fprintf(stderr, "OleInitialize failed: hr=0x%lx\n",
                 static_cast<unsigned long>(ole_hr));
  }
  HWND hwnd = CreateWindowExW(ex_style, kClassName, title.c_str(), style, CW_USEDEFAULT,
                              CW_USEDEFAULT, win_w, win_h, nullptr, nullptr,
                              instance, host.get());
  if (!hwnd) {
    std::fprintf(stderr, "CreateWindowExW failed: %lu\n",
                 static_cast<unsigned long>(GetLastError()));
    if (ole_ok) OleUninitialize();
    return nullptr;
  }
  host->hwnd = hwnd;
  host->ole_initialized = ole_ok;
  host->scale = scale > 0.0f ? scale : query_dpi_scale(hwnd);
  host->scale = query_dpi_scale(hwnd);

  PnUiContextDesc desc{};
  desc.struct_size = sizeof(desc);
  desc.abi_major = PN_UI_ABI_MAJOR;
  desc.native_window = hwnd;
  desc.renderer = PN_UI_RENDERER_DEFAULT;
  RECT client{};
  GetClientRect(hwnd, &client);
  desc.width_px = static_cast<uint32_t>(client.right > 0 ? client.right : width_px);
  desc.height_px = static_cast<uint32_t>(client.bottom > 0 ? client.bottom : height_px);
  desc.scale = host->scale;
  PnUiError err{};
  err.struct_size = sizeof(err);
  if (pn_ui_create(&desc, &host->ctx, &err) < 0 || !host->ctx) {
    std::fprintf(stderr, "pn_ui_create failed: %s\n", err.message);
    DestroyWindow(hwnd);
    if (host->ole_initialized) OleUninitialize();
    return nullptr;
  }

  {
    std::lock_guard<std::mutex> lock(g_live_mutex);
    host->registered_live = true;
    g_live_hosts.push_back(host.get());
  }
  ++g_live_window_count;

  wchar_t bootstrap_buf[8]{};
  bool want_bootstrap = is_primary &&
      GetEnvironmentVariableW(L"PYWING_HOST_BOOTSTRAP_UI", bootstrap_buf, 8) > 0 &&
      wcscmp(bootstrap_buf, L"1") == 0;
  const wchar_t* cmdline = GetCommandLineW();
  if (cmdline && wcsstr(cmdline, L"--sync-smoke") != nullptr) {
    want_bootstrap = true;
  }
  if (want_bootstrap) {
    std::vector<uint8_t> init_tx = build_initial_transaction();
    PnUiUpdateResult upd{};
    upd.struct_size = sizeof(upd);
    if (pn_ui_apply(host->ctx, init_tx.data(), init_tx.size(), &upd, &err) < 0) {
      std::fprintf(stderr, "initial pn_ui_apply failed: %s\n", err.message);
    }
  }

  const wchar_t* create_cmdline = GetCommandLineW();
  host->webview_smoke =
      is_primary && create_cmdline &&
      wcsstr(create_cmdline, L"--webview-smoke") != nullptr;
  if (!host->smoke || host->webview_smoke) {
    ShowWindow(hwnd, host->webview_smoke ? SW_SHOWNOACTIVATE : SW_SHOW);
    UpdateWindow(hwnd);
  }

  char module_path[MAX_PATH]{};
  GetModuleFileNameA(nullptr, module_path, MAX_PATH);
  std::string path_str(module_path);
  size_t slash = path_str.find_last_of("\\/");
  host->smoke_png_path =
      (slash == std::string::npos ? std::string() : path_str.substr(0, slash + 1)) +
      "smoke.png";

  return host.release();
}

}  // namespace

extern "C" {

PnHost* PN_CALL pn_host_create_window(const char* title_utf8, int width_px,
                                      int height_px, float scale) {
  return create_window_on_ui(title_utf8, width_px, height_px, scale, true);
}

void* PN_CALL pn_host_create_child_window(PnHost* host,
                                          const char* title_utf8,
                                          int width_px, int height_px) {
  if (!host) return nullptr;
  auto req = std::make_shared<SyncRequest>(SyncOp::CreateChildWindow);
  req->s1 = title_utf8 ? title_utf8 : "pywing";
  req->a = width_px > 0 ? width_px : 720;
  req->b = height_px > 0 ? height_px : 480;
  if (!run_sync_request(host, req)) return nullptr;
  return req->ptr_result;
}

void* PN_CALL pn_host_hwnd(PnHost* host) {
  return host ? host->hwnd : nullptr;
}

int PN_CALL pn_host_run_loop(PnHost* host) {
  if (!host || !host->hwnd || !host->ctx) return 1;
  host->loop_running = true;
  drain_input_queue(host);
  drain_apply_and_theme(host);
  drain_sync_requests(host);
  do_frame(host);
  if (host->smoke && !host->webview_smoke) {
    SetTimer(host->hwnd, kSmokeClickTimerId, 1200, nullptr);
    SetTimer(host->hwnd, kSmokeQuitTimerId, 2100, nullptr);
  }
  if (!host->frame_timer_handle) {
    host->frame_timer_handle = CreateWaitableTimerExW(
        nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
    if (!host->frame_timer_handle) {
      host->frame_timer_handle =
          CreateWaitableTimerExW(nullptr, nullptr, 0, TIMER_ALL_ACCESS);
    }
  }
  MSG msg{};
  int result = 0;
  bool quit_seen = false;
  for (;;) {
    DWORD timeout_ms = INFINITE;
    if (host->next_frame_at_ns != 0) {
      uint64_t now = now_ns();
      if (host->next_frame_at_ns <= now) {
        timeout_ms = 0;
      } else {
        uint64_t diff_ms = (host->next_frame_at_ns - now + 999999ull) / 1000000ull;
        if (diff_ms > 1000) diff_ms = 1000;
        timeout_ms = static_cast<DWORD>(diff_ms);
      }
      if (host->frame_timer_handle && timeout_ms > 0) {
        LARGE_INTEGER due{};
        uint64_t now2 = now_ns();
        uint64_t delay_ns =
            host->next_frame_at_ns > now2 ? (host->next_frame_at_ns - now2) : 0;
        uint64_t delay_100ns = delay_ns / 100ull;
        due.QuadPart = -static_cast<LONGLONG>(delay_100ns > 1 ? delay_100ns : 1);
        SetWaitableTimer(host->frame_timer_handle, &due, 0, nullptr, nullptr, FALSE);
      }
    } else if (host->frame_timer_handle) {
      CancelWaitableTimer(host->frame_timer_handle);
    }
    HANDLE wait_handles[1] = {host->frame_timer_handle};
    DWORD wait_count = host->frame_timer_handle ? 1 : 0;
    DWORD wait_rc = MsgWaitForMultipleObjectsEx(
        wait_count, wait_handles, timeout_ms, QS_ALLINPUT, MWMO_INPUTAVAILABLE);
    if (wait_rc == WAIT_FAILED) {
      result = 1;
      break;
    }
    int handled = 0;
    while (handled < 64 && PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
      if (msg.message == WM_QUIT) {
        quit_seen = true;
        result = static_cast<int>(msg.wParam);
        break;
      }
      drain_input_queue(host);
      drain_apply_and_theme(host);
      TranslateMessage(&msg);
      DispatchMessageW(&msg);
      drain_native_events(host);
      ++handled;
    }
    if (quit_seen) break;
    if (host->next_frame_at_ns != 0 && now_ns() >= host->next_frame_at_ns) {
      do_frame(host);
      drain_native_events(host);
    }
  }
  if (host->frame_timer_handle) {
    CancelWaitableTimer(host->frame_timer_handle);
    CloseHandle(host->frame_timer_handle);
    host->frame_timer_handle = nullptr;
  }
  host->loop_running = false;
  cancel_pending_sync(host, "UI loop exited");
  return result;
}

void PN_CALL pn_host_post_apply(PnHost* host, const uint8_t* data, size_t size) {
  if (!host || !data || size == 0 || host->quitting.load()) return;
  {
    std::lock_guard<std::mutex> lock(host->apply_mutex);
    host->apply_queue.emplace_back(data, data + size);
  }
  if (host->hwnd) PostMessageW(host->hwnd, WM_PN_APPLY, 0, 0);
}

size_t PN_CALL pn_host_take_events(PnHost* host,
                                   const PnUiEvent** out_events) {
  if (out_events) *out_events = nullptr;
  if (!host || !out_events) return 0;
  std::lock_guard<std::mutex> lock(host->event_mutex);
  host->out_batch.reset();
  if (host->event_queue.empty()) return 0;
  size_t count = host->event_queue.size();
  std::unique_ptr<EventBatch> batch(new EventBatch());
  batch->events.resize(count);
  batch->strings.resize(count);
  for (size_t i = 0; i < count; ++i) {
    const OwnedEvent& front = host->event_queue.front();
    batch->events[i] = front.event;
    batch->strings[i] = front.text;
    host->event_queue.pop_front();
    if (batch->events[i].value.type == PN_VALUE_STRING) {
      batch->events[i].value.data.string.data =
          batch->strings[i].empty() ? nullptr : batch->strings[i].data();
      batch->events[i].value.data.string.size = batch->strings[i].size();
    }
  }
  *out_events = batch->events.data();
  host->out_batch = std::move(batch);
  return count;
}

void PN_CALL pn_host_release_events(PnHost* host, const PnUiEvent* events) {
  (void)events;
  if (!host) return;
  std::lock_guard<std::mutex> lock(host->event_mutex);
  host->out_batch.reset();
}

void PN_CALL pn_host_post_theme(PnHost* host, const PnUiTheme* theme) {
  if (!host || !theme || host->quitting.load()) return;
  {
    std::lock_guard<std::mutex> lock(host->theme_mutex);
    host->theme_queue.push_back(*theme);
  }
  if (host->hwnd) PostMessageW(host->hwnd, WM_PN_THEME, 0, 0);
}

int PN_CALL pn_host_should_quit(PnHost* host) {
  return (host && host->quitting.load()) ? 1 : 0;
}

int PN_CALL pn_host_app_quitting(void) {
  return g_app_quit.load() ? 1 : 0;
}

PnStatus PN_CALL pn_host_set_close_interception(PnHost* window_host,
                                                int enabled) {
  if (!window_host) return PN_E_INVALID_ARGUMENT;
  window_host->close_interception.store(enabled != 0);
  return PN_OK;
}

void PN_CALL pn_host_post_quit(PnHost* host) {
  g_app_quit.store(true);
  std::vector<PnHost*> live;
  {
    std::lock_guard<std::mutex> lock(g_live_mutex);
    live = g_live_hosts;
  }
  if (host) host->quitting.store(true);
  bool posted_any = false;
  for (PnHost* item : live) {
    if (!item) continue;
    item->quitting.store(true);
    {
      std::lock_guard<std::mutex> lock(item->web_wait_mutex);
      item->web_wait_cv.notify_all();
    }
    if (item->hwnd && PostMessageW(item->hwnd, WM_CLOSE, 1, 0)) {
      posted_any = true;
    }
  }
  if (!posted_any) {
    DWORD tid = host ? host->ui_thread_id : GetCurrentThreadId();
    if (tid) PostThreadMessageW(tid, WM_QUIT, 0, 0);
  }
}

void PN_CALL pn_host_destroy(PnHost* host) {
  if (!host) return;
  host->quitting.store(true);
  if (GetCurrentThreadId() == host->ui_thread_id || !host->hwnd) {
    webview_cleanup_services(host);
  }
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    host->web_wait_cv.notify_all();
  }
  host->next_frame_at_ns = 0;
  if (host->hwnd) {
    KillTimer(host->hwnd, kSmokeClickTimerId);
    KillTimer(host->hwnd, kSmokeQuitTimerId);
    if (GetCapture() == host->hwnd) ReleaseCapture();
    DestroyWindow(host->hwnd);
    host->hwnd = nullptr;
  }
  if (host->ctx) {
    pn_ui_destroy(host->ctx);
    host->ctx = nullptr;
  }
  if (g_live_window_count.load() <= 0) {
    UnregisterClassW(kClassName, GetModuleHandleW(nullptr));
  }
  {
    std::lock_guard<std::mutex> lock(host->event_mutex);
    host->event_queue.clear();
  }
  std::vector<std::shared_ptr<SyncRequest>> pending_sync;
  {
    std::lock_guard<std::mutex> lock(host->sync_mutex);
    pending_sync.swap(host->sync_queue);
  }
  for (const auto& req : pending_sync) {
    {
      std::lock_guard<std::mutex> rlock(req->mutex);
      set_request_error(*req, PN_E_DEVICE_LOST, "host destroyed");
      req->done = true;
    }
    req->cv.notify_all();
  }
  if (host->ole_initialized) {
    if (GetCurrentThreadId() == host->ui_thread_id) {
      OleUninitialize();
    }
    host->ole_initialized = false;
  }
}

PnUiUpdateResult PN_CALL pn_host_apply_sync(PnHost* host, const uint8_t* data,
                                            size_t size) {
  clear_host_error(host);
  auto req = std::make_shared<SyncRequest>(SyncOp::Apply);
  if (data && size > 0) req->data.assign(data, data + size);
  PnUiUpdateResult out{};
  out.struct_size = sizeof(out);
  if (!data || size == 0) {
    std::fprintf(stderr, "pn_host_apply_sync: invalid transaction buffer\n");
    record_host_error(host, PN_E_INVALID_ARGUMENT, "invalid transaction buffer");
    return out;
  }
  bool ran = run_sync_request(host, req);
  if (ran) {
    out = req->update;
    out.struct_size = sizeof(out);
    if (req->status < 0) {
      out.change_flags = 0;
      record_host_error(host, req->status, req->error.message);
    }
  } else {
    record_host_error(host, PN_E_DEVICE_LOST, "native host UI request failed or timed out");
  }
  return out;
}

PnUiFrameResult PN_CALL pn_host_frame_sync(PnHost* host) {
  clear_host_error(host);
  auto req = std::make_shared<SyncRequest>(SyncOp::Frame);
  PnUiFrameResult out{};
  out.struct_size = sizeof(out);
  bool ran = run_sync_request(host, req);
  if (ran && req->status >= 0) {
    out = req->frame;
    out.struct_size = sizeof(out);
  } else if (!ran) {
    record_host_error(host, PN_E_DEVICE_LOST, "native host frame request failed or timed out");
  } else {
    record_host_error(host, req->status, req->error.message);
  }
  return out;
}

int32_t PN_CALL pn_host_take_last_error(PnHost* host, char* out_message,
                                       uint32_t capacity) {
  if (out_message && capacity > 0) out_message[0] = '\0';
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::lock_guard<std::mutex> lock(host->last_error_mutex);
  PnStatus status = host->last_error_status;
  if (out_message && capacity > 0 && !host->last_error_message.empty()) {
    std::strncpy(out_message, host->last_error_message.c_str(), capacity - 1);
    out_message[capacity - 1] = '\0';
  }
  host->last_error_status = PN_OK;
  host->last_error_message.clear();
  return static_cast<int32_t>(status);
}

PnUiFeedback PN_CALL pn_host_input_sync(PnHost* host,
                                        const PnUiInputEvent* event) {
  auto req = std::make_shared<SyncRequest>(SyncOp::Input);
  PnUiFeedback out{};
  out.struct_size = sizeof(out);
  if (!host || !event) return out;
  req->input = *event;
  if (event->text.data && event->text.size > 0) {
    req->input_text.assign(event->text.data, event->text.size);
  }
  req->input.text.data = nullptr;
  req->input.text.size = 0;
  if (run_sync_request(host, req) && req->status >= 0) {
    out = req->feedback;
    out.struct_size = sizeof(out);
  }
  return out;
}

PnStatus PN_CALL pn_host_post_input(PnHost* host, const PnUiInputEvent* event) {
  if (!host || !event || host->quitting.load()) return PN_E_INVALID_ARGUMENT;
  QueuedInput item;
  item.event = *event;
  item.event.struct_size = sizeof(PnUiInputEvent);
  if (event->text.data && event->text.size > 0) {
    item.text.assign(event->text.data, event->text.size);
  }
  item.event.text.data = nullptr;
  item.event.text.size = item.text.size();
  {
    std::lock_guard<std::mutex> lock(host->input_mutex);
    host->input_queue.push_back(std::move(item));
  }
  if (host->hwnd && GetCurrentThreadId() == host->ui_thread_id) {
    drain_input_queue(host);
  } else if (host->hwnd) {
    PostMessageW(host->hwnd, WM_PN_INPUT, 0, 0);
  }
  return PN_OK;
}

PnStatus PN_CALL pn_host_snapshot_json(PnHost* host, int full,
                                       const char** out_text) {
  if (out_text) *out_text = nullptr;
  if (!host || !out_text) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::Snapshot);
  req->full = full;
  if (!run_sync_request(host, req) || req->status < 0 || !req->snapshot) {
    if (req->snapshot) {
      pn_ui_free_buffer(req->snapshot);
      req->snapshot = nullptr;
    }
    return req->status < 0 ? req->status : PN_E_DEVICE_LOST;
  }
  *out_text = req->snapshot;
  req->snapshot = nullptr;
  return PN_OK;
}

void PN_CALL pn_host_free_string(PnHost* host, const char* text) {
  (void)host;
  if (text) pn_ui_free_buffer(const_cast<char*>(text));
}

PnStatus PN_CALL pn_host_node_bounds(PnHost* host, PnNodeId node,
                                     PnUiRect* out_rect) {
  if (!host || !out_rect) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::Bounds);
  req->node = node;
  if (!run_sync_request(host, req)) return PN_E_DEVICE_LOST;
  if (req->status >= 0) *out_rect = req->rect;
  return req->status;
}

PnStatus PN_CALL pn_host_caret_rect(PnHost* host, PnNodeId node,
                                    PnUiRect* out_rect) {
  if (!host || !out_rect) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::Caret);
  req->node = node;
  if (!run_sync_request(host, req)) return PN_E_DEVICE_LOST;
  if (req->status >= 0) *out_rect = req->rect;
  return req->status;
}

PnNodeId PN_CALL pn_host_get_focused_node(PnHost* host) {
  if (!host) return 0;
  auto req = std::make_shared<SyncRequest>(SyncOp::GetFocused);
  if (!run_sync_request(host, req) || req->status < 0) return 0;
  return req->focused;
}

PnStatus PN_CALL pn_host_focus_node(PnHost* host, PnNodeId node) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::FocusNode);
  req->node = node;
  if (!run_sync_request(host, req)) return PN_E_DEVICE_LOST;
  return req->status;
}

PnStatus PN_CALL pn_host_set_theme(PnHost* host, const PnUiTheme* theme) {
  if (!host || !theme) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::SetTheme);
  req->theme = *theme;
  if (!run_sync_request(host, req)) return PN_E_DEVICE_LOST;
  return req->status;
}

PnStatus PN_CALL pn_host_window_set_material(PnHost* host,
                                            const char* material_utf8) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::SetMaterial);
  req->s1 = material_utf8 ? material_utf8 : "";
  if (!run_sync_request(host, req)) return PN_E_DEVICE_LOST;
  return req->status;
}

PnStatus PN_CALL pn_host_capture_png_utf8(PnHost* host, const char* path) {
  if (!host || !path || !*path) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::CapturePng);
  req->path = path;
  if (!run_sync_request(host, req)) return PN_E_DEVICE_LOST;
  return req->status;
}

void PN_CALL pn_host_request_redraw(PnHost* host) {
  if (!host || !host->ctx || host->quitting.load()) return;
  if (GetCurrentThreadId() == host->ui_thread_id || !host->hwnd) {
    if (host->ctx) pn_ui_request_redraw(host->ctx);
    if (host->hwnd) InvalidateRect(host->hwnd, nullptr, FALSE);
  } else {
    PostMessageW(host->hwnd, WM_PN_REDRAW, 0, 0);
  }
}

void PN_CALL pn_host_free(PnHost* host) { delete host; }

PnStatus PN_CALL pn_host_webview_create(PnHost* host, const char* url_utf8,
                                        int devtools, int context_menus,
                                        const char* bridge_js_utf8,
                                        const char* scheme_utf8,
                                        const char* origin_utf8,
                                        int background_mode) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewCreate);
  if (url_utf8) req->path = url_utf8;
  req->a = devtools;
  req->b = context_menus;
  if (bridge_js_utf8) req->s1 = bridge_js_utf8;
  if (scheme_utf8) req->s2 = scheme_utf8;
  if (origin_utf8) req->s3 = origin_utf8;
  req->c = background_mode;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_navigate(PnHost* host, const char* url_utf8) {
  if (!host || !url_utf8 || !*url_utf8) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewNavigate);
  req->s1 = url_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_reload(PnHost* host) {
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewReload);
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_execute_script(PnHost* host,
                                                const char* js_utf8) {
  if (!host || !js_utf8) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewExecuteScript);
  req->s1 = js_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_post_message(PnHost* host,
                                              const char* json_utf8) {
  if (!host || !json_utf8) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewPostMessage);
  req->s1 = json_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_document_uri(PnHost* host,
                                              const char** out_uri) {
  if (out_uri) *out_uri = nullptr;
  if (!host || !out_uri) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewDocumentUri);
  if (!run_sync_request(host, req) || req->status < 0) return req->status;
  *out_uri = copy_cstring_alloc(req->result_string);
  return PN_OK;
}

PnStatus PN_CALL pn_host_webview_capture_preview(PnHost* host,
                                                 const char* path_utf8) {
  if (!host || !path_utf8 || !*path_utf8) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewCapturePreview);
  req->s1 = path_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_set_zoom(PnHost* host, float zoom) {
  (void)host;
  (void)zoom;
  std::fprintf(stderr, "pn_host_webview_set_zoom unsupported: shim has no pn_set_zoom export\n");
  return PN_E_UNSUPPORTED;
}

PnStatus PN_CALL pn_host_webview_show_devtools(PnHost* host) {
  (void)host;
  std::fprintf(stderr, "pn_host_webview_show_devtools unsupported: shim has no pn_show_devtools export\n");
  return PN_E_UNSUPPORTED;
}

PnStatus PN_CALL pn_host_webview_close(PnHost* host) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  if (GetCurrentThreadId() == host->ui_thread_id) {
    webview_close_impl(host);
    return PN_OK;
  }
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewClose);
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_set_background_mode(PnHost* host,
                                                     int background) {
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewSetBackgroundMode);
  req->a = background;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_set_visible(PnHost* host, int visible) {
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewSetVisible);
  req->a = visible;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_set_background(PnHost* host, int r, int g, int b) {
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewSetBackground);
  req->a = r;
  req->b = g;
  req->c = b;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

size_t PN_CALL pn_host_webview_take_events(PnHost* host,
                                           PnHostWebEventBatch** out_batch) {
  if (out_batch) *out_batch = nullptr;
  if (!out_batch) return 0;
  (void)host;
  std::lock_guard<std::mutex> lock(g_web_event_mutex);
  g_web_out_batch.reset();
  if (g_web_event_queue.empty()) return 0;
  std::unique_ptr<WebEventBatchStorage> storage(new WebEventBatchStorage());
  size_t count = g_web_event_queue.size();
  storage->events.resize(count);
  storage->texts.resize(count);
  storage->sources.resize(count);
  for (size_t i = 0; i < count; ++i) {
    const OwnedWebEvent& front = g_web_event_queue.front();
    storage->events[i].type = front.type;
    storage->events[i].window = front.window;
    storage->events[i].args = nullptr;
    storage->events[i].request_id = front.request_id;
    storage->texts[i] = front.text;
    storage->sources[i] = front.source;
    storage->events[i].text = storage->texts[i].c_str();
    storage->events[i].source =
        storage->sources[i].empty() ? nullptr : storage->sources[i].c_str();
    g_web_event_queue.pop_front();
  }
  storage->pub.events = storage->events.data();
  storage->pub.count = count;
  *out_batch = &storage->pub;
  g_web_out_batch = std::move(storage);
  return count;
}

void PN_CALL pn_host_webview_release_events(PnHost* host,
                                            PnHostWebEventBatch* batch) {
  (void)host;
  std::lock_guard<std::mutex> lock(g_web_event_mutex);
  if (!batch || (g_web_out_batch && batch == &g_web_out_batch->pub)) {
    g_web_out_batch.reset();
  }
}

PnStatus PN_CALL pn_host_webview_complete_navigation(PnHost* host,
                                                     uint64_t request_id,
                                                     int allow) {
  if (!host || request_id == 0) return PN_E_INVALID_ARGUMENT;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    auto it = host->web_waiters.find(request_id);
    if (it == host->web_waiters.end()) return PN_E_INVALID_ARGUMENT;
    it->second.allow = allow ? 1 : 0;
    it->second.done = true;
  }
  host->web_wait_cv.notify_all();
  return PN_OK;
}

PnStatus PN_CALL pn_host_webview_complete_resource(PnHost* host,
                                                   uint64_t request_id,
                                                   int status,
                                                   const char* headers_utf8,
                                                   const char* file_path_utf8) {
  if (!host || request_id == 0) return PN_E_INVALID_ARGUMENT;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    auto it = host->web_waiters.find(request_id);
    if (it == host->web_waiters.end()) return PN_E_INVALID_ARGUMENT;
    it->second.status = status;
    it->second.headers = headers_utf8 ? headers_utf8 : "";
    it->second.file_path = file_path_utf8 ? file_path_utf8 : "";
    it->second.done = true;
  }
  host->web_wait_cv.notify_all();
  return PN_OK;
}

void PN_CALL pn_host_webview_respond_navigation(PnHost* host, void* hwnd,
                                                const char* uri_utf8, int allow) {
  (void)web_navigation_start_sync(host, hwnd, uri_utf8, allow, 2000);
}

void PN_CALL pn_host_webview_respond_resource(PnHost* host, void* args,
                                              int status,
                                              const char* headers_utf8,
                                              const char* file_path_utf8) {
  web_resource_request_sync(host, args, status, headers_utf8, file_path_utf8,
                            3000);
}

int PN_CALL pn_host_menu_popup_at_cursor(PnHost* host,
                                         const char* items_json_utf8) {
  return pn_host_menu_popup(host, items_json_utf8, 0, 0, 0);
}

int PN_CALL pn_host_menu_popup(PnHost* host, const char* items_json_utf8,
                               int has_pos, int x, int y) {
  if (!host || !items_json_utf8) return 0;
  auto req = std::make_shared<SyncRequest>(SyncOp::MenuPopup);
  req->s1 = items_json_utf8;
  req->a = has_pos ? 1 : 0;
  req->b = x;
  req->c = y;
  if (!run_sync_request(host, req)) return 0;
  return req->int_result;
}

PnStatus PN_CALL pn_host_menu_item_state(PnHost* host, uint32_t cmd,
                                         int has_checked, int checked,
                                         int has_enabled, int enabled) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::MenuItemState);
  req->a = static_cast<int>(cmd);
  req->b = (has_checked ? 1 : 0) | (checked ? 2 : 0) |
           (has_enabled ? 4 : 0) | (enabled ? 8 : 0);
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_webview_set_browser_accelerator_keys(PnHost* host,
                                                             int enabled) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::WebViewBrowserAccel);
  req->a = enabled ? 1 : 0;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_menu_bar_set(PnHost* host, const char* items_json_utf8) {
  if (!host || !items_json_utf8) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::MenuBarSet);
  req->s1 = items_json_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_tray_add(PnHost* host, const char* tooltip_utf8,
                                  const char* icon_path_utf8) {
  auto req = std::make_shared<SyncRequest>(SyncOp::TrayAdd);
  if (tooltip_utf8) req->s1 = tooltip_utf8;
  if (icon_path_utf8) req->s2 = icon_path_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_tray_remove(PnHost* host) {
  auto req = std::make_shared<SyncRequest>(SyncOp::TrayRemove);
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_register_hotkey(PnHost* host, int id, int modifiers,
                                         int vk) {
  auto req = std::make_shared<SyncRequest>(SyncOp::HotkeyRegister);
  req->a = id;
  req->b = modifiers;
  req->c = vk;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_unregister_hotkey(PnHost* host, int id) {
  auto req = std::make_shared<SyncRequest>(SyncOp::HotkeyUnregister);
  req->a = id;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_splash_start(PnHost* host, const char* title_utf8,
                                      const char* subtitle_utf8) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::SplashStart);
  if (title_utf8) req->s1 = title_utf8;
  if (subtitle_utf8) req->s2 = subtitle_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

PnStatus PN_CALL pn_host_splash_stop(PnHost* host) {
  auto req = std::make_shared<SyncRequest>(SyncOp::SplashStop);
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

const char* PN_CALL pn_host_clipboard_text(PnHost* host) {
  if (!host) return nullptr;
  auto req = std::make_shared<SyncRequest>(SyncOp::ClipboardGet);
  if (!run_sync_request(host, req)) return nullptr;
  return copy_cstring_alloc(req->result_string);
}

PnStatus PN_CALL pn_host_set_clipboard_text(PnHost* host, const char* text_utf8) {
  if (!host) return PN_E_INVALID_ARGUMENT;
  auto req = std::make_shared<SyncRequest>(SyncOp::ClipboardSet);
  if (text_utf8) req->s1 = text_utf8;
  if (!run_sync_request(host, req)) return req->status;
  return req->status;
}

}  // extern "C"
