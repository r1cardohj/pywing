// Native WebView2 spike: no CLR, no pythonnet. Win32 + COM via WRL.
// Built as a DLL; Python drives it through ctypes (see spike.py).
#include <windows.h>

#include <cstdio>
#include <string>

#include <WebView2.h>
#include <wrl.h>

using namespace Microsoft::WRL;

typedef void(__stdcall* MessageCallback)(const char* json);

static HWND g_hwnd = nullptr;
static ComPtr<ICoreWebView2Controller> g_controller;
static ComPtr<ICoreWebView2> g_core;
static MessageCallback g_callback = nullptr;
static LARGE_INTEGER g_freq;
static LARGE_INTEGER g_t0;

static double now_ms() {
  LARGE_INTEGER t;
  QueryPerformanceCounter(&t);
  return double(t.QuadPart - g_t0.QuadPart) * 1000.0 / double(g_freq.QuadPart);
}

static void trace(const char* label) {
  fprintf(stderr, "[native] %8.1f ms  %s\n", now_ms(), label);
  fflush(stderr);
}

static std::string to_utf8(const wchar_t* wide) {
  int len = WideCharToMultiByte(CP_UTF8, 0, wide, -1, nullptr, 0, nullptr, nullptr);
  std::string out(len > 0 ? len - 1 : 0, '\0');
  if (len > 1) {
    WideCharToMultiByte(CP_UTF8, 0, wide, -1, out.data(), len, nullptr, nullptr);
  }
  return out;
}

static LRESULT CALLBACK wnd_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
  if (msg == WM_SIZE && g_controller) {
    RECT rc;
    GetClientRect(hwnd, &rc);
    g_controller->put_Bounds(rc);
    return 0;
  }
  if (msg == WM_DESTROY) {
    PostQuitMessage(0);
    return 0;
  }
  return DefWindowProcW(hwnd, msg, wp, lp);
}

static void create_webview(const wchar_t* user_data, const wchar_t* url) {
  trace("environment CreateAsync begin");
  auto env_handler = Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
      [url](HRESULT hr, ICoreWebView2Environment* env) -> HRESULT {
        if (FAILED(hr)) return hr;
        trace("environment ready");
        auto controller_handler =
            Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
                [url](HRESULT hr2, ICoreWebView2Controller* controller) -> HRESULT {
                  if (FAILED(hr2)) return hr2;
                  trace("controller ready");
                  g_controller = controller;
                  controller->get_CoreWebView2(&g_core);

                  EventRegistrationToken token;
                  g_core->add_WebMessageReceived(
                      Callback<ICoreWebView2WebMessageReceivedEventHandler>(
                          [](ICoreWebView2*, ICoreWebView2WebMessageReceivedEventArgs* args)
                              -> HRESULT {
                            LPWSTR raw = nullptr;
                            args->get_WebMessageAsJson(&raw);
                            if (raw && g_callback) {
                              std::string utf8 = to_utf8(raw);
                              g_callback(utf8.c_str());
                            }
                            if (raw) CoTaskMemFree(raw);
                            return S_OK;
                          })
                          .Get(),
                      &token);

                  RECT rc;
                  GetClientRect(g_hwnd, &rc);
                  controller->put_Bounds(rc);
                  controller->put_IsVisible(TRUE);
                  trace("navigate issued");
                  g_core->Navigate(url);
                  return S_OK;
                });
        return env->CreateCoreWebView2Controller(g_hwnd, controller_handler.Get());
      });
  HRESULT hr = CreateCoreWebView2EnvironmentWithOptions(nullptr, user_data, nullptr,
                                                      env_handler.Get());
  if (FAILED(hr)) {
    fprintf(stderr, "[native] environment creation failed: 0x%lx\n", hr);
  }
}

extern "C" {

__declspec(dllexport) void pn_post_message(const wchar_t* json) {
  if (g_core) g_core->PostWebMessageAsJson(json);
}

__declspec(dllexport) void pn_close() {
  if (g_hwnd) PostMessageW(g_hwnd, WM_CLOSE, 0, 0);
}

__declspec(dllexport) int pn_run(const wchar_t* user_data, const wchar_t* url,
                                 MessageCallback callback) {
  QueryPerformanceFrequency(&g_freq);
  QueryPerformanceCounter(&g_t0);
  g_callback = callback;

  const wchar_t* cls = L"PywingNativeSpike";
  WNDCLASSEXW wc = {sizeof(wc)};
  wc.lpfnWndProc = wnd_proc;
  wc.hInstance = GetModuleHandleW(nullptr);
  wc.lpszClassName = cls;
  wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
  wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
  RegisterClassExW(&wc);

  g_hwnd = CreateWindowExW(0, cls, L"pywing native spike", WS_OVERLAPPEDWINDOW,
                           CW_USEDEFAULT, CW_USEDEFAULT, 900, 640, nullptr, nullptr,
                           wc.hInstance, nullptr);
  if (!g_hwnd) return 1;
  ShowWindow(g_hwnd, SW_SHOW);
  UpdateWindow(g_hwnd);
  trace("window created and shown");

  create_webview(user_data, url);

  MSG msg;
  while (GetMessageW(&msg, nullptr, 0, 0) > 0) {
    TranslateMessage(&msg);
    DispatchMessageW(&msg);
  }
  trace("message loop exited");
  g_core.Reset();
  g_controller.Reset();
  return 0;
}

}  // extern "C"
