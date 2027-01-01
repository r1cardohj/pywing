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

typedef struct PnHostEvent {
    int32_t type;
    void* window;
    const char* text;
} PnHostEvent;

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

/* Drain desktop host window events (PN_HOST_TRAY_ICON..PN_HOST_WINDOW_CLOSED).
 * Returned text pointers stay valid until the next take or release on the
 * queue; callers must call pn_host_release_host_events after reading. */
PN_EXPORT size_t PN_CALL pn_host_take_host_events(PnHost* host,
                                                  const PnHostEvent** out_events);
PN_EXPORT void PN_CALL pn_host_release_host_events(PnHost* host,
                                                   const PnHostEvent* events);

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
/* UI-thread synchronous wrapper for pn_ui_text_command; writes result flag or
 * codepoint index to *out_value. */
PN_EXPORT PnStatus PN_CALL pn_host_text_command(
    PnHost* host, uint32_t node, int32_t command, int32_t a, int32_t b,
    const char* text_utf8, int32_t* out_value);
PN_EXPORT PnStatus PN_CALL pn_host_set_theme(PnHost* host,
                                             const PnUiTheme* theme);
PN_EXPORT PnStatus PN_CALL pn_host_capture_png_utf8(PnHost* host,
                                                    const char* path);
PN_EXPORT void PN_CALL pn_host_request_redraw(PnHost* host);

/* Window services and native host event constants. Service functions
 * follow the same UI-thread synchronous dispatch model described
 * above (WM_PN_SYNC, bounded ~5s wait). */
#define PN_HOST_TRAY_ICON 6
#define PN_HOST_HOTKEY 7
#define PN_HOST_MENU_COMMAND 8
#define PN_HOST_CLOSE_REQUESTED 9
#define PN_HOST_WINDOW_CLOSED 10

/* Event text by type:
 * - PN_HOST_TRAY_ICON: text = decimal Win32 mouse message id (e.g. "514" for
 *   WM_LBUTTONUP, "517" for WM_RBUTTONUP, "513" for WM_LBUTTONDOWN).
 * - PN_HOST_HOTKEY: text = decimal hotkey id passed to register_hotkey.
 * - PN_HOST_MENU_COMMAND: text = decimal command id from menu bar JSON. */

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
 * HWND, animated by WM_TIMER. Stopped on host destroy. */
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
