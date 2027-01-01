#pragma once

#include <stddef.h>
#include <stdint.h>

#include "pn_ui.h"

#ifndef PN_EXPORT
#if defined(_WIN32)
#define PN_EXPORT __declspec(dllexport)
#else
#define PN_EXPORT __attribute__((visibility("default")))
#endif
#endif
#ifndef PN_CALL
#if defined(_WIN32)
#define PN_CALL __cdecl
#else
#define PN_CALL
#endif
#endif

typedef struct PnHost PnHost;

#ifdef __cplusplus
extern "C" {
#endif

PN_EXPORT PnHost* PN_CALL pn_host_create_window(const char* title_utf8,
                                                 int width_px, int height_px,
                                                 float scale);
PN_EXPORT void* PN_CALL pn_host_hwnd(PnHost* host);
PN_EXPORT int PN_CALL pn_host_run_loop(PnHost* host);
PN_EXPORT void PN_CALL pn_host_post_apply(PnHost* host, const uint8_t* data,
                                          size_t size);
PN_EXPORT size_t PN_CALL pn_host_take_events(PnHost* host,
                                             const PnUiEvent** out_events);
PN_EXPORT void PN_CALL pn_host_release_events(PnHost* host,
                                              const PnUiEvent* events);
PN_EXPORT void PN_CALL pn_host_post_theme(PnHost* host, const PnUiTheme* theme);
PN_EXPORT int PN_CALL pn_host_should_quit(PnHost* host);
PN_EXPORT void PN_CALL pn_host_post_quit(PnHost* host);
PN_EXPORT int PN_CALL pn_host_app_quitting(void);
PN_EXPORT void* PN_CALL pn_host_create_child_window(PnHost* host,
                                                    const char* title_utf8,
                                                    int width_px, int height_px);
PN_EXPORT int PN_CALL pn_host_set_close_interception(PnHost* window_host,
                                                     int enabled);
PN_EXPORT void PN_CALL pn_host_destroy(PnHost* host);
PN_EXPORT void PN_CALL pn_host_free(PnHost* host);

/* All helpers below touch PnUiContext only on the UI thread. Synchronous
 * helpers drain pending apply/theme/input queues first, execute inline when
 * called from the UI thread, and otherwise wait up to ~5 seconds. On timeout
 * or UI failure, PnStatus-returning helpers return a PN_E_* code and
 * value-returning helpers return zeroed result flags; callers can retrieve
 * the last apply/frame error with pn_host_take_last_error. */

PN_EXPORT PnUiUpdateResult PN_CALL pn_host_apply_sync(PnHost* host,
                                                       const uint8_t* data,
                                                       size_t size);
PN_EXPORT PnUiFrameResult PN_CALL pn_host_frame_sync(PnHost* host);
/* Returns and clears the last sync apply/frame error status (<0) or PN_OK,
 * copying its UTF-8 message into out_message when capacity > 0. Optional
 * symbol on older host binaries. */
PN_EXPORT int32_t PN_CALL pn_host_take_last_error(PnHost* host,
                                                  char* out_message,
                                                  uint32_t capacity);
PN_EXPORT PnUiFeedback PN_CALL pn_host_input_sync(PnHost* host,
                                                   const PnUiInputEvent* event);

/* Asynchronous: deep-copies event (including UTF-8 text) and enqueues it for
 * the UI thread, returning PN_OK once accepted. Resulting feedback and events
 * are applied on the UI thread and read via pn_host_take_events. */
PN_EXPORT PnStatus PN_CALL pn_host_post_input(PnHost* host,
                                              const PnUiInputEvent* event);

/* *out_text is UTF-8 and remains valid until pn_host_free_string is called. */
PN_EXPORT PnStatus PN_CALL pn_host_snapshot_json(PnHost* host, int full,
                                                 const char** out_text);
PN_EXPORT void PN_CALL pn_host_free_string(PnHost* host, const char* text);

PN_EXPORT PnStatus PN_CALL pn_host_node_bounds(PnHost* host, PnNodeId node,
                                               PnUiRect* out_rect);
PN_EXPORT PnStatus PN_CALL pn_host_caret_rect(PnHost* host, PnNodeId node,
                                              PnUiRect* out_rect);
PN_EXPORT PnNodeId PN_CALL pn_host_get_focused_node(PnHost* host);
PN_EXPORT PnStatus PN_CALL pn_host_focus_node(PnHost* host, PnNodeId node);
PN_EXPORT PnStatus PN_CALL pn_host_set_theme(PnHost* host,
                                             const PnUiTheme* theme);
PN_EXPORT PnStatus PN_CALL pn_host_capture_png_utf8(PnHost* host,
                                                    const char* path);
PN_EXPORT void PN_CALL pn_host_request_redraw(PnHost* host);

/* WebView2 hosting and window services.
 *
 * Thread model:
 * - Unless explicitly marked thread-safe, every function below is a
 *   UI-thread operation with the same bounded (~5s) WM_PN_SYNC dispatch used
 *   by pn_host_apply_sync: calling it on the UI thread runs inline; calling it
 *   from the Python worker thread posts to the UI loop and waits up to 5s.
 * - Functions returning PnStatus return PN_OK (0) on success and a negative
 *   code on failure (a negative PN_E_* value or a failed HRESULT cast to
 *   int32_t). pn_host_webview_document_uri returns PN_OK or a negative code.
 * - pn_host_webview_take_events / pn_host_webview_release_events,
 *   pn_host_webview_complete_navigation and
 *   pn_host_webview_complete_resource are thread-safe queues/maps and may be
 *   called from any thread.
 */

/* PnHostWebEvent.type values. */
#define PN_HOST_WEB_MESSAGE 1
#define PN_HOST_WEB_NAVIGATION_STARTING 2
#define PN_HOST_WEB_NAVIGATION_COMPLETED 3
#define PN_HOST_WEB_NEW_WINDOW 4
#define PN_HOST_WEB_RESOURCE_REQUESTED 5
#define PN_HOST_TRAY_ICON 6
#define PN_HOST_HOTKEY 7
#define PN_HOST_MENU_COMMAND 8
#define PN_HOST_CLOSE_REQUESTED 9
#define PN_HOST_WINDOW_CLOSED 10

typedef struct PnHostWebEvent {
  int32_t type;
  void* window;          /* HWND that received the event */
  const char* text;      /* UTF-8 payload, never NULL ("" when empty) */
  const char* source;    /* UTF-8 source URI, or NULL when empty */
  void* args;            /* always NULL; COM pointers are never exposed */
  uint64_t request_id;   /* non-zero only for synchronous callbacks awaiting
                          * pn_host_webview_complete_*; 0 otherwise */
} PnHostWebEvent;

typedef struct PnHostWebEventBatch {
  PnHostWebEvent* events;
  size_t count;
} PnHostWebEventBatch;

/* Event text by type:
 * - PN_HOST_WEB_MESSAGE: text = raw WebMessageAsJson string, source = source URI.
 *   Queued synchronously inside WebView2's WebMessageReceived handler (deep
 *   copied before the handler returns); replies go back via post_message.
 * - PN_HOST_WEB_NAVIGATION_STARTING: text = URI, source = URI. Synchronous:
 *   the UI thread waits (bounded, 2s, default allow=1 on timeout) until the
 *   worker calls pn_host_webview_complete_navigation(request_id, allow) or
 *   timeout/host-quit. Also see pn_host_webview_respond_navigation below.
 * - PN_HOST_WEB_NAVIGATION_COMPLETED: asynchronous; text = current URI (if any).
 * - PN_HOST_WEB_NEW_WINDOW: asynchronous; text = requested URI (shim sets
 *   Handled=TRUE so WebView2 never opens its own popup window).
 * - PN_HOST_WEB_RESOURCE_REQUESTED: text = request URI (e.g. pywing://...).
 *   Synchronous (bounded 3s wait). Worker answers with
 *   pn_host_webview_complete_resource:
 *     file_path_utf8 non-empty -> pn_respond_file(args, file_path, status>0?status:200, headers)
 *     status > 0               -> pn_respond_status(args, status, reason)
 *     status == 0              -> leave response unset (WebView default handling)
 *   On timeout or host quit the C++ side calls pn_respond_status(args, 500,
 *   "Error"). Status-only responses carry no headers because the shim's
 *   pn_respond_status does not accept headers.
 * - PN_HOST_TRAY_ICON: text = decimal Win32 mouse message id (e.g. "514" for
 *   WM_LBUTTONUP, "517" for WM_RBUTTONUP, "513" for WM_LBUTTONDOWN).
 * - PN_HOST_HOTKEY: text = decimal hotkey id passed to register_hotkey.
 * - PN_HOST_MENU_COMMAND: text = decimal command id from menu bar JSON.

 * IMPORTANT for worker callbacks: the UI thread is blocked while waiting for
 * NAVIGATION_STARTING / RESOURCE_REQUESTED completions. Inside the worker
 * handler for those events, only call pn_host_webview_complete_* (never any
 * pn_host_*_sync function, which would deadlock until its 5s timeout). */

/* Creates (or returns existing) WebView2 controller on host->hwnd on the UI
 * thread. Registers scheme/origin via pn_env_create when scheme_utf8 is
 * non-empty (origin defaults to "<scheme>://localhost" if origin_utf8 is NULL).
 * Applies pn_settings, pn_set_browser_accelerator_keys(=devtools),
 * pn_add_init_script(bridge_js_utf8) when non-empty, resource filter
 * "<scheme>:*" when scheme_utf8 non-empty, bounds, visibility/background_mode
 * (pn_set_background_mode / pn_set_visible), stops splash if active, and calls
 * pn_navigate(url_utf8) when url_utf8 is non-empty. Synchronous on UI thread. */
PN_EXPORT PnStatus PN_CALL pn_host_webview_create(
    PnHost* host, const char* url_utf8, int devtools, int context_menus,
    const char* bridge_js_utf8, const char* scheme_utf8,
    const char* origin_utf8, int background_mode);

PN_EXPORT PnStatus PN_CALL pn_host_webview_navigate(PnHost* host,
                                                    const char* url_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_webview_reload(PnHost* host);
/* Calls pn_execute_script (shim discards JS return value and callback). */
PN_EXPORT PnStatus PN_CALL pn_host_webview_execute_script(PnHost* host,
                                                          const char* js_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_webview_post_message(PnHost* host,
                                                        const char* json_utf8);
/* *out_uri is a UTF-8 copy owned by the caller and valid until freed with
 * pn_host_free_string. */
PN_EXPORT PnStatus PN_CALL pn_host_webview_document_uri(PnHost* host,
                                                        const char** out_uri);
/* Starts pn_capture_preview on the UI thread; the PNG file is written by the
 * shim's async completion callback shortly afterwards. */
PN_EXPORT PnStatus PN_CALL pn_host_webview_capture_preview(PnHost* host,
                                                           const char* path_utf8);
/* pywing_native.cpp currently exports neither pn_set_zoom nor pn_show_devtools,
 * and these helpers return PN_E_UNSUPPORTED until the shim adds them. */
PN_EXPORT PnStatus PN_CALL pn_host_webview_set_zoom(PnHost* host, float zoom);
PN_EXPORT PnStatus PN_CALL pn_host_webview_show_devtools(PnHost* host);
PN_EXPORT PnStatus PN_CALL pn_host_webview_close(PnHost* host);
PN_EXPORT PnStatus PN_CALL pn_host_webview_set_background_mode(PnHost* host,
                                                               int background);
PN_EXPORT PnStatus PN_CALL pn_host_webview_set_visible(PnHost* host,
                                                       int visible);
PN_EXPORT PnStatus PN_CALL pn_host_webview_set_background(PnHost* host,
                                                          int r, int g, int b);

/* Thread-safe web/host service event queue. *out_batch is NULL when 0 events
 * are available; strings inside stay valid until release_events. */
PN_EXPORT size_t PN_CALL pn_host_webview_take_events(
    PnHost* host, PnHostWebEventBatch** out_batch);
PN_EXPORT void PN_CALL pn_host_webview_release_events(
    PnHost* host, PnHostWebEventBatch* batch);

/* Thread-safe completions for synchronous NAVIGATION_STARTING and
 * RESOURCE_REQUESTED events. Return PN_OK or PN_E_INVALID_ARGUMENT when
 * request_id is unknown (e.g. already timed out). */
PN_EXPORT PnStatus PN_CALL pn_host_webview_complete_navigation(
    PnHost* host, uint64_t request_id, int allow);
PN_EXPORT PnStatus PN_CALL pn_host_webview_complete_resource(
    PnHost* host, uint64_t request_id, int status, const char* headers_utf8,
    const char* file_path_utf8);

/* UI-thread synchronous navigation callback entry point (returns void).
 * Enqueues NAVIGATION_STARTING for hwnd (or host window if NULL) and blocks
 * up to 2s; `allow` is the fallback/default allow value on timeout. Worker
 * answers via pn_host_webview_complete_navigation. */
PN_EXPORT void PN_CALL pn_host_webview_respond_navigation(
    PnHost* host, void* hwnd, const char* uri_utf8, int allow);
/* UI-thread synchronous resource callback entry point for COM resource
 * `args` (internal C++ use; never pass COM pointers from Python). Blocks up
 * to 3s for worker completion_resource, then applies the worker's
 * pn_respond_file/pn_respond_status on the UI thread; on timeout uses
 * status/headers/file_path arguments as fallback (500/"Error" when status<=0
 * and file_path empty). */
PN_EXPORT void PN_CALL pn_host_webview_respond_resource(
    PnHost* host, void* args, int status, const char* headers_utf8,
    const char* file_path_utf8);

/* Menus: UI-thread synchronous (TrackPopupMenu runs modal on UI thread).
 * items_json_utf8: [{"id":1,"text":"...","enabled":true,"checked":false}].
 * Returns selected command id or 0 on cancel/failure. Menu bar accepts either
 * [{"id":1,"text":"Open","menu":"File",...}] or nested
 * [{"text":"File","items":[{"id":1,"text":"Open",...}]}]; selections are
 * delivered asynchronously as PN_HOST_MENU_COMMAND events. */
PN_EXPORT int PN_CALL pn_host_menu_popup_at_cursor(PnHost* host,
                                                   const char* items_json_utf8);
PN_EXPORT int PN_CALL pn_host_menu_popup(PnHost* host,
                                         const char* items_json_utf8,
                                         int has_pos, int x, int y);
PN_EXPORT PnStatus PN_CALL pn_host_menu_item_state(
    PnHost* host, uint32_t cmd, int has_checked, int checked,
    int has_enabled, int enabled);
PN_EXPORT PnStatus PN_CALL pn_host_menu_bar_set(PnHost* host,
                                                const char* items_json_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_webview_set_browser_accelerator_keys(
    PnHost* host, int enabled);

/* Tray icon: UI-thread synchronous. Uses NIM_ADD / NIM_DELETE with uID=1 and
 * loads icon_path_utf8 (.ico) or the application icon. Removes on host destroy. */
PN_EXPORT PnStatus PN_CALL pn_host_tray_add(PnHost* host,
                                            const char* tooltip_utf8,
                                            const char* icon_path_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_tray_remove(PnHost* host);

/* Global hotkeys: UI-thread synchronous. modifiers are Win32 MOD_* flags
 * (MOD_ALT=0x0001, MOD_CONTROL=0x0002, MOD_SHIFT=0x0004, MOD_WIN=0x0008,
 * MOD_NOREPEAT=0x4000). WM_HOTKEY is queued as PN_HOST_HOTKEY events.
 * Registered hotkeys are unregistered on host destroy. */
PN_EXPORT PnStatus PN_CALL pn_host_register_hotkey(PnHost* host, int id,
                                                   int modifiers, int vk);
PN_EXPORT PnStatus PN_CALL pn_host_unregister_hotkey(PnHost* host, int id);

/* Splash: UI-thread synchronous GDI title/subtitle/spinner overlay on the host
 * HWND, animated by WM_TIMER. Stopped automatically when the WebView is
 * created/shown (so WebView becomes visible cleanly) and on host destroy. */
PN_EXPORT PnStatus PN_CALL pn_host_splash_start(PnHost* host,
                                                const char* title_utf8,
                                                const char* subtitle_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_splash_stop(PnHost* host);

/* Clipboard CF_UNICODETEXT: UI-thread synchronous. Returned string is UTF-8
 * allocated for the caller and must be freed with pn_host_free_string (NULL on
 * failure). */
PN_EXPORT const char* PN_CALL pn_host_clipboard_text(PnHost* host);
PN_EXPORT PnStatus PN_CALL pn_host_set_clipboard_text(PnHost* host,
                                                      const char* text_utf8);

/* Cross-platform top-level window operations. These are implemented directly
 * by the macOS host; on Windows pn_host_window_set_material is provided while
 * the remaining window operations keep their pure-ctypes fast path. */
PN_EXPORT int PN_CALL pn_host_window_is_alive(void* native_window);
PN_EXPORT PnStatus PN_CALL pn_host_window_info_json(PnHost* host,
                                                    const char** out_json);
PN_EXPORT PnStatus PN_CALL pn_host_window_set_title(PnHost* host,
                                                    const char* title_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_window_set_content_size(PnHost* host,
                                                           int width, int height);
PN_EXPORT PnStatus PN_CALL pn_host_window_set_rect(PnHost* host, int has_position,
                                                   int x, int y, int has_size,
                                                   int width, int height);
#define PN_HOST_WINDOW_SHOW 1
#define PN_HOST_WINDOW_HIDE 2
#define PN_HOST_WINDOW_FOCUS 3
#define PN_HOST_WINDOW_CLOSE 4
#define PN_HOST_WINDOW_FORCE_CLOSE 5
#define PN_HOST_WINDOW_MINIMIZE 6
#define PN_HOST_WINDOW_MAXIMIZE 7
#define PN_HOST_WINDOW_RESTORE 8
#define PN_HOST_WINDOW_FULLSCREEN 9
#define PN_HOST_WINDOW_DECORATIONS 10
#define PN_HOST_WINDOW_RESIZABLE 11
#define PN_HOST_WINDOW_ALWAYS_ON_TOP 12
#define PN_HOST_WINDOW_CENTER 13
PN_EXPORT PnStatus PN_CALL pn_host_window_action(PnHost* host, int action,
                                                 int value);
PN_EXPORT PnStatus PN_CALL pn_host_window_set_limits(PnHost* host, int maximum,
                                                     int width, int height);
PN_EXPORT PnStatus PN_CALL pn_host_window_set_appearance(PnHost* host,
                                                         const char* theme_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_window_set_icon(PnHost* host,
                                                   const char* path_utf8);
/* Window background material: "glass", "glass-clear", "vibrancy", or
 * NULL/""/"none" to disable. On macOS this maps to NSGlassEffectView /
 * NSVisualEffectView; on Windows to Acrylic / low-tint Acrylic / Mica. Optional
 * symbol: callers must tolerate its absence on binaries that predate it. */
PN_EXPORT PnStatus PN_CALL pn_host_window_set_material(PnHost* host,
                                                       const char* material_utf8);
PN_EXPORT PnStatus PN_CALL pn_host_window_client_to_screen(PnHost* host, double x,
                                                           double y, int* out_x,
                                                           int* out_y);

/* kind: 1=open file, 2=open files, 3=save file, 4=pick directory.
 * out_json is a path string for single selection or an array for open files. */
PN_EXPORT PnStatus PN_CALL pn_host_dialog(PnHost* host, int kind,
                                          const char* title_utf8,
                                          const char* default_path_utf8,
                                          const char* filters_json_utf8,
                                          const char** out_json);
PN_EXPORT PnStatus PN_CALL pn_host_notification(PnHost* host,
                                                const char* title_utf8,
                                                const char* body_utf8);

#ifdef __cplusplus
}
#endif
