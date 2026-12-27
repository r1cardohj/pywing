// pywing native WebView2 shim: Win32 + COM, no CLR, no pythonnet.
//
// Owns only WebView2. Windows, menus, trays and the message pump stay in
// Python (pywin32). Every function must be called on the UI (STA) thread.
// The two create calls block while pumping messages, matching the old
// wait_dotnet_task behaviour; everything else returns immediately.
#include <shlwapi.h>
#include <windows.h>

#include <memory>
#include <string>

#include <WebView2.h>
#include <WebView2EnvironmentOptions.h>
#include <wrl.h>

using namespace Microsoft::WRL;

namespace {

ComPtr<ICoreWebView2Environment> g_env;

// Handler signatures use cdecl throughout, matching ctypes.CDLL/CFUNCTYPE.
typedef void(__cdecl* PnMessageHandler)(void* user, const char* json, const char* source);
typedef void(__cdecl* PnSimpleHandler)(void* user);
typedef void(__cdecl* PnResourceHandler)(void* user, void* args);
// Return 1 to allow, 0 to cancel.
typedef int(__cdecl* PnAllowHandler)(void* user, const char* uri);
typedef void(__cdecl* PnUriHandler)(void* user, const char* uri);

struct PnBackgroundState {
  bool background = false;
  bool suspend_pending = false;
  ICoreWebView2_3* core3 = nullptr;
};

struct PnWebView {
  ComPtr<ICoreWebView2Controller> controller;
  ComPtr<ICoreWebView2> core;
  std::shared_ptr<PnBackgroundState> background =
      std::make_shared<PnBackgroundState>();
  PnMessageHandler on_message = nullptr;
  PnSimpleHandler on_navigation = nullptr;
  PnResourceHandler on_resource = nullptr;
  PnAllowHandler on_navigation_starting = nullptr;
  PnUriHandler on_new_window = nullptr;
  void* user = nullptr;
  void* nav_user = nullptr;
  void* new_window_user = nullptr;
};

// Pump until the async COM callback fires. WM_QUIT is re-posted so the outer
// loop still shuts down cleanly.
void pump_until(const bool* done) {
  MSG msg;
  while (!*done) {
    BOOL rc = GetMessageW(&msg, nullptr, 0, 0);
    if (rc <= 0) {
      if (rc == 0) PostQuitMessage(0);
      return;
    }
    TranslateMessage(&msg);
    DispatchMessageW(&msg);
  }
}

std::string to_utf8(const wchar_t* wide) {
  if (!wide) return {};
  int len = WideCharToMultiByte(CP_UTF8, 0, wide, -1, nullptr, 0, nullptr, nullptr);
  std::string out(len > 0 ? len - 1 : 0, '\0');
  if (len > 1) {
    WideCharToMultiByte(CP_UTF8, 0, wide, -1, out.data(), len, nullptr, nullptr);
  }
  return out;
}

ICoreWebView2WebResourceRequestedEventArgs* as_args(void* args) {
  return static_cast<ICoreWebView2WebResourceRequestedEventArgs*>(args);
}

HRESULT set_memory_usage_target(
    ICoreWebView2* core, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL level) {
  ComPtr<ICoreWebView2_19> core19;
  HRESULT hr = core->QueryInterface(IID_PPV_ARGS(&core19));
  if (FAILED(hr)) return S_OK;
  return core19->put_MemoryUsageTargetLevel(level);
}

void complete_suspend(const std::shared_ptr<PnBackgroundState>& state) {
  state->suspend_pending = false;
  if (state->background || !state->core3) return;
  state->core3->Resume();
  set_memory_usage_target(
      state->core3, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL);
}

}  // namespace

extern "C" {

__declspec(dllexport) HRESULT pn_env_create(const wchar_t* user_data,
                                            const wchar_t* scheme,
                                            const wchar_t** origins,
                                            int origin_count) {
  auto options = Make<CoreWebView2EnvironmentOptions>();
  // Match wry/Tauri's WebView2 defaults: disable Edge's selection mini-menu,
  // PDF out-of-process UI, and SmartScreen in app webviews, and keep browser
  // extensions disabled.
  options->put_AdditionalBrowserArguments(
      L"--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection");
  options->put_AreBrowserExtensionsEnabled(FALSE);
  ComPtr<CoreWebView2CustomSchemeRegistration> registration;
  if (scheme && origins && origin_count > 0) {
    registration = Make<CoreWebView2CustomSchemeRegistration>(scheme);
    registration->put_TreatAsSecure(TRUE);
    registration->put_HasAuthorityComponent(TRUE);
    registration->SetAllowedOrigins(static_cast<UINT32>(origin_count), origins);
    ICoreWebView2CustomSchemeRegistration* regs[] = {registration.Get()};
    options->SetCustomSchemeRegistrations(1, regs);
  }

  bool done = false;
  HRESULT result = E_FAIL;
  auto handler = Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
      [&](HRESULT hr, ICoreWebView2Environment* env) -> HRESULT {
        if (SUCCEEDED(hr)) {
          g_env = env;
          result = S_OK;
        } else {
          result = hr;
        }
        done = true;
        return S_OK;
      });
  HRESULT hr = CreateCoreWebView2EnvironmentWithOptions(nullptr, user_data, options.Get(),
                                                        handler.Get());
  if (FAILED(hr)) return hr;
  pump_until(&done);
  return result;
}

__declspec(dllexport) void pn_env_destroy() {
  g_env.Reset();
}

__declspec(dllexport) HRESULT pn_webview_create(void* hwnd, PnWebView** out) {
  if (!g_env || !out) return E_POINTER;
  auto* view = new PnWebView();
  bool done = false;
  HRESULT result = E_FAIL;
  auto handler = Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
      [&](HRESULT hr, ICoreWebView2Controller* controller) -> HRESULT {
        if (SUCCEEDED(hr)) {
          view->controller = controller;
          controller->get_CoreWebView2(&view->core);
          result = view->core ? S_OK : E_FAIL;
        } else {
          result = hr;
        }
        done = true;
        return S_OK;
      });
  HRESULT hr = g_env->CreateCoreWebView2Controller(static_cast<HWND>(hwnd), handler.Get());
  if (FAILED(hr)) {
    delete view;
    return hr;
  }
  pump_until(&done);
  if (FAILED(result)) {
    delete view;
    return result;
  }
  *out = view;
  return S_OK;
}

__declspec(dllexport) HRESULT pn_settings(PnWebView* view, int devtools,
                                          int context_menus) {
  if (!view) return E_POINTER;
  ComPtr<ICoreWebView2Settings> settings;
  HRESULT hr = view->core->get_Settings(&settings);
  if (FAILED(hr)) return hr;
  settings->put_IsWebMessageEnabled(TRUE);
  settings->put_IsStatusBarEnabled(FALSE);
  settings->put_AreDevToolsEnabled(devtools ? TRUE : FALSE);
  return settings->put_AreDefaultContextMenusEnabled(context_menus ? TRUE : FALSE);
}

__declspec(dllexport) HRESULT pn_set_browser_accelerator_keys(PnWebView* view,
                                                              int enabled) {
  if (!view) return E_POINTER;
  ComPtr<ICoreWebView2Settings> settings;
  HRESULT hr = view->core->get_Settings(&settings);
  if (FAILED(hr)) return hr;
  ComPtr<ICoreWebView2Settings3> settings3;
  hr = settings->QueryInterface(IID_PPV_ARGS(&settings3));
  // ICoreWebView2Settings3 is missing on very old WebView2 runtimes. Treat it
  // as an unsupported optional setting rather than failing window creation.
  if (FAILED(hr)) return S_OK;
  return settings3->put_AreBrowserAcceleratorKeysEnabled(enabled ? TRUE : FALSE);
}

__declspec(dllexport) void pn_on_web_message(PnWebView* view, PnMessageHandler handler,
                                             void* user) {
  if (!view) return;
  view->on_message = handler;
  view->user = user;
  EventRegistrationToken token;
  view->core->add_WebMessageReceived(
      Callback<ICoreWebView2WebMessageReceivedEventHandler>(
          [view](ICoreWebView2*, ICoreWebView2WebMessageReceivedEventArgs* args)
              -> HRESULT {
            if (!view->on_message) return S_OK;
            LPWSTR raw = nullptr;
            args->get_WebMessageAsJson(&raw);
            LPWSTR source_raw = nullptr;
            args->get_Source(&source_raw);
            if (raw) {
              std::string utf8 = to_utf8(raw);
              std::string source = to_utf8(source_raw);
              view->on_message(view->user, utf8.c_str(), source.c_str());
              CoTaskMemFree(raw);
            }
            if (source_raw) CoTaskMemFree(source_raw);
            return S_OK;
          })
          .Get(),
      &token);
}

__declspec(dllexport) void pn_on_navigation_starting(PnWebView* view, PnAllowHandler handler,
                                                    void* user) {
  if (!view) return;
  view->on_navigation_starting = handler;
  view->nav_user = user;
  EventRegistrationToken token;
  view->core->add_NavigationStarting(
      Callback<ICoreWebView2NavigationStartingEventHandler>(
          [view](ICoreWebView2*, ICoreWebView2NavigationStartingEventArgs* args) -> HRESULT {
            if (!view->on_navigation_starting) return S_OK;
            LPWSTR raw = nullptr;
            args->get_Uri(&raw);
            std::string utf8 = to_utf8(raw);
            if (raw) CoTaskMemFree(raw);
            int allow = view->on_navigation_starting(view->nav_user, utf8.c_str());
            if (!allow) args->put_Cancel(TRUE);
            return S_OK;
          })
          .Get(),
      &token);
}

__declspec(dllexport) void pn_on_new_window(PnWebView* view, PnUriHandler handler, void* user) {
  if (!view) return;
  view->on_new_window = handler;
  view->new_window_user = user;
  EventRegistrationToken token;
  view->core->add_NewWindowRequested(
      Callback<ICoreWebView2NewWindowRequestedEventHandler>(
          [view](ICoreWebView2*, ICoreWebView2NewWindowRequestedEventArgs* args) -> HRESULT {
            args->put_Handled(TRUE);
            if (!view->on_new_window) return S_OK;
            LPWSTR raw = nullptr;
            args->get_Uri(&raw);
            std::string utf8 = to_utf8(raw);
            if (raw) CoTaskMemFree(raw);
            view->on_new_window(view->new_window_user, utf8.c_str());
            return S_OK;
          })
          .Get(),
      &token);
}

__declspec(dllexport) const wchar_t* pn_document_uri(PnWebView* view) {
  static std::wstring uri;
  uri.clear();
  if (!view || !view->core) return L"";
  LPWSTR raw = nullptr;
  if (FAILED(view->core->get_Source(&raw))) return L"";
  if (raw) {
    uri = raw;
    CoTaskMemFree(raw);
  }
  return uri.c_str();
}

__declspec(dllexport) void pn_on_navigation_completed(PnWebView* view,
                                                      PnSimpleHandler handler) {
  if (!view) return;
  view->on_navigation = handler;
  EventRegistrationToken token;
  view->core->add_NavigationCompleted(
      Callback<ICoreWebView2NavigationCompletedEventHandler>(
          [view](ICoreWebView2*, ICoreWebView2NavigationCompletedEventArgs*) -> HRESULT {
            if (view->on_navigation) view->on_navigation(view->user);
            return S_OK;
          })
          .Get(),
      &token);
}

__declspec(dllexport) void pn_on_resource_requested(PnWebView* view,
                                                    PnResourceHandler handler) {
  if (!view) return;
  view->on_resource = handler;
  EventRegistrationToken token;
  view->core->add_WebResourceRequested(
      Callback<ICoreWebView2WebResourceRequestedEventHandler>(
          [view](ICoreWebView2*, ICoreWebView2WebResourceRequestedEventArgs* args)
              -> HRESULT {
            if (view->on_resource) view->on_resource(view->user, args);
            return S_OK;
          })
          .Get(),
      &token);
}

__declspec(dllexport) HRESULT pn_add_resource_filter(PnWebView* view,
                                                     const wchar_t* filter) {
  if (!view) return E_POINTER;
  return view->core->AddWebResourceRequestedFilter(
      filter, COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL);
}

// Valid until the next call; Python copies it out immediately.
__declspec(dllexport) const wchar_t* pn_resource_uri(void* args) {
  static std::wstring uri;
  uri.clear();
  ComPtr<ICoreWebView2WebResourceRequest> request;
  if (FAILED(as_args(args)->get_Request(&request))) return L"";
  LPWSTR raw = nullptr;
  if (FAILED(request->get_Uri(&raw))) return L"";
  if (raw) {
    uri = raw;
    CoTaskMemFree(raw);
  }
  return uri.c_str();
}

__declspec(dllexport) HRESULT pn_respond_file(void* args, const wchar_t* path,
                                              int status, const wchar_t* headers) {
  if (!g_env) return E_FAIL;
  ComPtr<IStream> stream;
  HRESULT hr = SHCreateStreamOnFileEx(path, STGM_READ, FILE_ATTRIBUTE_NORMAL, FALSE,
                                      nullptr, &stream);
  if (FAILED(hr)) return hr;
  ComPtr<ICoreWebView2WebResourceResponse> response;
  hr = g_env->CreateWebResourceResponse(stream.Get(), status, L"OK", headers, &response);
  if (FAILED(hr)) return hr;
  return as_args(args)->put_Response(response.Get());
}

__declspec(dllexport) HRESULT pn_respond_status(void* args, int status,
                                                const wchar_t* reason) {
  if (!g_env) return E_FAIL;
  ComPtr<ICoreWebView2WebResourceResponse> response;
  HRESULT hr = g_env->CreateWebResourceResponse(nullptr, status, reason, L"", &response);
  if (FAILED(hr)) return hr;
  return as_args(args)->put_Response(response.Get());
}

__declspec(dllexport) HRESULT pn_add_init_script(PnWebView* view, const wchar_t* js) {
  if (!view) return E_POINTER;
  return view->core->AddScriptToExecuteOnDocumentCreated(
      js,
      Callback<ICoreWebView2AddScriptToExecuteOnDocumentCreatedCompletedHandler>(
          [](HRESULT, LPCWSTR) -> HRESULT { return S_OK; })
          .Get());
}

__declspec(dllexport) HRESULT pn_execute_script(PnWebView* view, const wchar_t* js) {
  if (!view) return E_POINTER;
  return view->core->ExecuteScript(
      js, Callback<ICoreWebView2ExecuteScriptCompletedHandler>(
              [](HRESULT, LPCWSTR) -> HRESULT { return S_OK; })
              .Get());
}

__declspec(dllexport) HRESULT pn_capture_preview(PnWebView* view, const wchar_t* path) {
  if (!view || !view->core) return E_POINTER;
  if (!path) return E_INVALIDARG;
  std::wstring final_path(path);
  std::wstring tmp_path = final_path + L".partial";
  DeleteFileW(tmp_path.c_str());

  ComPtr<IStream> stream;
  HRESULT hr = CreateStreamOnHGlobal(nullptr, TRUE, &stream);
  if (FAILED(hr)) return hr;

  auto handler = Callback<ICoreWebView2CapturePreviewCompletedHandler>(
      [stream, final_path, tmp_path](HRESULT result) -> HRESULT {
        if (SUCCEEDED(result)) {
          STATSTG stat{};
          if (SUCCEEDED(stream->Stat(&stat, STATFLAG_NONAME)) &&
              stat.cbSize.QuadPart > 0) {
            LARGE_INTEGER zero{};
            stream->Seek(zero, STREAM_SEEK_SET, nullptr);
            auto size = static_cast<ULONG>(stat.cbSize.QuadPart);
            std::string data(size, '\0');
            ULONG read = 0;
            if (SUCCEEDED(stream->Read(data.data(), size, &read)) && read > 0) {
              HANDLE file = CreateFileW(
                  tmp_path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                  FILE_ATTRIBUTE_NORMAL, nullptr);
              if (file != INVALID_HANDLE_VALUE) {
                DWORD written = 0;
                BOOL ok = WriteFile(file, data.data(), read, &written, nullptr);
                CloseHandle(file);
                if (ok && written == read) {
                  MoveFileExW(tmp_path.c_str(), final_path.c_str(),
                              MOVEFILE_REPLACE_EXISTING);
                }
              }
            }
          }
        }
        return S_OK;
      });
  return view->core->CapturePreview(
      COREWEBVIEW2_CAPTURE_PREVIEW_IMAGE_FORMAT_PNG, stream.Get(),
      handler.Get());
}

__declspec(dllexport) HRESULT pn_navigate(PnWebView* view, const wchar_t* url) {
  if (!view) return E_POINTER;
  return view->core->Navigate(url);
}

__declspec(dllexport) HRESULT pn_reload(PnWebView* view) {
  if (!view) return E_POINTER;
  return view->core->Reload();
}

__declspec(dllexport) HRESULT pn_post_message(PnWebView* view, const wchar_t* json) {
  if (!view) return E_POINTER;
  return view->core->PostWebMessageAsJson(json);
}

__declspec(dllexport) HRESULT pn_set_bounds(PnWebView* view, int width, int height) {
  if (!view) return E_POINTER;
  RECT rc = {0, 0, width, height};
  return view->controller->put_Bounds(rc);
}

__declspec(dllexport) HRESULT pn_set_background(PnWebView* view, int r, int g, int b) {
  if (!view) return E_POINTER;
  // Controller2 is unavailable on very old WebView2 runtimes; the caller
  // treats a failure here as non-fatal.
  ComPtr<ICoreWebView2Controller2> controller2;
  HRESULT hr = view->controller->QueryInterface(IID_PPV_ARGS(&controller2));
  if (FAILED(hr)) return hr;
  COREWEBVIEW2_COLOR color;
  color.A = 255;
  color.R = static_cast<BYTE>(r);
  color.G = static_cast<BYTE>(g);
  color.B = static_cast<BYTE>(b);
  return controller2->put_DefaultBackgroundColor(color);
}

__declspec(dllexport) HRESULT pn_set_visible(PnWebView* view, int visible) {
  if (!view) return E_POINTER;
  return view->controller->put_IsVisible(visible ? TRUE : FALSE);
}

__declspec(dllexport) HRESULT pn_set_background_mode(PnWebView* view, int background) {
  if (!view) return E_POINTER;
  view->background->background = background != 0;
  ComPtr<ICoreWebView2_3> core3;
  HRESULT core3_hr = view->core->QueryInterface(IID_PPV_ARGS(&core3));
  if (background) {
    HRESULT hr = view->controller->put_IsVisible(FALSE);
    if (FAILED(hr)) return hr;
    hr = set_memory_usage_target(
        view->core.Get(), COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW);
    if (FAILED(hr) || FAILED(core3_hr) || view->background->suspend_pending) {
      return hr;
    }
    BOOL suspended = FALSE;
    if (SUCCEEDED(core3->get_IsSuspended(&suspended)) && suspended) return S_OK;
    view->background->suspend_pending = true;
    auto state = view->background;
    state->core3 = core3.Get();
    auto handler = Callback<ICoreWebView2TrySuspendCompletedHandler>(
        [state](HRESULT, BOOL) -> HRESULT {
          complete_suspend(state);
          return S_OK;
        });
    hr = core3->TrySuspend(handler.Get());
    if (FAILED(hr)) state->suspend_pending = false;
    return hr;
  }

  HRESULT result = S_OK;
  if (SUCCEEDED(core3_hr)) {
    HRESULT hr = core3->Resume();
    if (FAILED(hr)) result = hr;
  }
  HRESULT hr = set_memory_usage_target(
      view->core.Get(), COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL);
  if (FAILED(hr)) result = hr;
  hr = view->controller->put_IsVisible(TRUE);
  return FAILED(hr) ? hr : result;
}

__declspec(dllexport) void pn_destroy(PnWebView* view) {
  if (!view) return;
  view->background->background = true;
  view->background->core3 = nullptr;
  if (view->controller) view->controller->Close();
  view->core.Reset();
  view->controller.Reset();
  delete view;
}

}  // extern "C"
