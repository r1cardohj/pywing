#pragma once

#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32)
#define PN_EXPORT __declspec(dllexport)
#define PN_CALL __cdecl
#else
#define PN_EXPORT __attribute__((visibility("default")))
#define PN_CALL
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef int32_t PnStatus;
typedef uint64_t PnNodeId;

#define PN_OK 0
#define PN_NO_EVENT 1
#define PN_E_INVALID_ARGUMENT (-1)
#define PN_E_STALE_NODE (-2)
#define PN_E_INVALID_TRANSACTION (-3)
#define PN_E_DEVICE_LOST (-4)
#define PN_E_UNSUPPORTED (-5)

#define PN_UI_ABI_MAJOR 1
/* Bump alongside PROTOCOL_VERSION in src/pywing/ui/protocol.py whenever
 * NodeKind/OpCode/ValueType or operation payload layout changes incompatibly.
 * Binaries built before pn_ui_get_protocol_version are treated as version 0. */
#define PN_UI_PROTOCOL_VERSION 2
#define PN_UI_ROOT_ID 1

#define PN_UI_FEATURE_CLIPBOARD (1u << 0)
#define PN_UI_FEATURE_UNDO (1u << 1)
#define PN_UI_FEATURE_SCROLL (1u << 2)
#define PN_UI_FEATURE_SCROLL_DRAG (1u << 3)

#define PN_FEEDBACK_HANDLED (1u << 0)
#define PN_FEEDBACK_NEEDS_FRAME (1u << 1)
#define PN_FEEDBACK_HAS_EVENTS (1u << 2)
#define PN_FEEDBACK_CAPTURE_POINTER (1u << 3)
#define PN_FEEDBACK_RELEASE_POINTER (1u << 4)

#define PN_FRAME_PRESENTED (1u << 0)
#define PN_FRAME_NEEDS_ANOTHER (1u << 1)
#define PN_FRAME_HAS_EVENTS (1u << 2)

typedef struct PnUiContext PnUiContext;

typedef struct PnUiString {
  const char* data;
  size_t size;
} PnUiString;

typedef struct PnUiRect {
  float x;
  float y;
  float width;
  float height;
} PnUiRect;

typedef struct PnUiColor {
  float r;
  float g;
  float b;
  float a;
} PnUiColor;

typedef struct PnUiTheme {
  uint32_t struct_size;
  PnUiColor window_background;
  PnUiColor surface_background;
  PnUiColor input_background;
  PnUiColor text_primary;
  PnUiColor text_secondary;
  PnUiColor accent;
  PnUiColor border;
  PnUiColor disabled_border;
  PnUiColor selection_background;
  PnUiColor scrollbar_thumb;
  PnUiColor scrollbar_thumb_active;
  float focus_ring_width;
  float border_width;
} PnUiTheme;

typedef struct PnUiError {
  uint32_t struct_size;
  PnStatus code;
  uint32_t operation_index;
  char message[256];
} PnUiError;

typedef enum PnUiRendererKind {
  PN_UI_RENDERER_DEFAULT = 0,
  PN_UI_RENDERER_D3D11 = 1,
  PN_UI_RENDERER_SOFTWARE = 2,
  PN_UI_RENDERER_METAL = 3,
} PnUiRendererKind;

typedef struct PnUiContextDesc {
  uint32_t struct_size;
  uint32_t abi_major;
  void* native_window;
  PnUiRendererKind renderer;
  uint32_t width_px;
  uint32_t height_px;
  float scale;
} PnUiContextDesc;

/* next_frame_ns: relative nanoseconds until the next frame is wanted; 0 = none. */
typedef struct PnUiUpdateResult {
  uint32_t struct_size;
  uint32_t change_flags;
  uint64_t next_frame_ns;
} PnUiUpdateResult;

typedef enum PnUiCursorKind {
  PN_CURSOR_AUTO = 0,
  PN_CURSOR_DEFAULT = 1,
  PN_CURSOR_POINTER = 2,
  PN_CURSOR_TEXT = 3,
  PN_CURSOR_RESIZE_H = 4,
  PN_CURSOR_RESIZE_V = 5
} PnUiCursorKind;

typedef enum PnUiInputType {
  PN_INPUT_POINTER_DOWN = 1,
  PN_INPUT_POINTER_MOVE = 2,
  PN_INPUT_POINTER_UP = 3,
  PN_INPUT_POINTER_CANCEL = 4,
  PN_INPUT_WHEEL = 5,
  PN_INPUT_KEY_DOWN = 6,
  PN_INPUT_KEY_UP = 7,
  PN_INPUT_TEXT = 8,
  PN_INPUT_COMPOSITION = 9,
  PN_INPUT_FOCUS_IN = 10,
  PN_INPUT_FOCUS_OUT = 11,
  PN_INPUT_POINTER_LEAVE = 12,
} PnUiInputType;

typedef struct PnUiInputEvent {
  uint32_t struct_size;
  PnUiInputType type;
  uint64_t timestamp_ns;
  PnNodeId reserved;
  float x;
  float y;
  float delta_x;
  float delta_y;
  uint32_t pointer_id;
  uint32_t button;
  uint32_t key;
  uint32_t modifiers;
  PnUiString text;
} PnUiInputEvent;

typedef struct PnUiFeedback {
  uint32_t struct_size;
  uint32_t flags;
  uint64_t next_frame_ns;
  uint32_t cursor;
} PnUiFeedback;

typedef enum PnUiValueType {
  PN_VALUE_NONE = 0,
  PN_VALUE_BOOL = 1,
  PN_VALUE_INT32 = 2,
  PN_VALUE_FLOAT64 = 3,
  PN_VALUE_ENUM = 4,
  PN_VALUE_STRING = 5,
  PN_VALUE_COLOR = 6,
  PN_VALUE_LENGTH = 7,
  PN_VALUE_INSETS = 8,
  PN_VALUE_POINT = 9,
} PnUiValueType;

typedef struct PnUiValue {
  PnUiValueType type;
  union {
    int32_t boolean;
    int32_t int32_value;
    double float64_value;
    uint32_t enum_value;
    PnUiString string;
    PnUiColor color;
    struct {
      uint32_t kind;
      float value;
    } length;
    struct {
      float left;
      float top;
      float right;
      float bottom;
    } insets;
    struct {
      float x;
      float y;
    } point;
  } data;
} PnUiValue;

typedef enum PnUiEventType {
  PN_EVENT_CLICK = 1,
  PN_EVENT_CHANGE = 2,
  PN_EVENT_SUBMIT = 3,
  PN_EVENT_FOCUS_CHANGED = 4,
  PN_EVENT_KEY = 5,
  PN_EVENT_POINTER = 6,
  PN_EVENT_CANVAS_DIRTY = 7,
  PN_EVENT_ACCESSIBILITY_ACTION = 8,
  PN_EVENT_SCROLL = 9,
  PN_EVENT_VIRTUAL_RANGE = 10
} PnUiEventType;

typedef struct PnUiEvent {
  uint32_t struct_size;
  PnUiEventType type;
  PnNodeId node;
  uint64_t sequence;
  uint32_t detail;
  PnUiValue value;
} PnUiEvent;

typedef struct PnUiFrameResult {
  uint32_t struct_size;
  uint32_t flags;
  uint64_t next_frame_ns;
} PnUiFrameResult;

PN_EXPORT uint32_t PN_CALL pn_ui_get_abi_major(void);
PN_EXPORT uint32_t PN_CALL pn_ui_get_protocol_version(void);
/* Static NUL-terminated string "pywing-build:<sha256>" embedded by build scripts. */
PN_EXPORT const char* PN_CALL pn_ui_get_build_stamp(void);
PN_EXPORT uint32_t PN_CALL pn_ui_get_features(void);

PN_EXPORT PnStatus PN_CALL pn_ui_create(
    const PnUiContextDesc* desc, PnUiContext** out_context, PnUiError* error);
PN_EXPORT void PN_CALL pn_ui_destroy(PnUiContext* context);
PN_EXPORT PnStatus PN_CALL pn_ui_resize(
    PnUiContext* context, uint32_t width_px, uint32_t height_px, float scale,
    PnUiError* error);
PN_EXPORT PnStatus PN_CALL pn_ui_apply(
    PnUiContext* context, const uint8_t* operations, size_t operations_size,
    PnUiUpdateResult* result, PnUiError* error);
PN_EXPORT PnStatus PN_CALL pn_ui_input(
    PnUiContext* context, const PnUiInputEvent* event, PnUiFeedback* feedback,
    PnUiError* error);
PN_EXPORT PnStatus PN_CALL pn_ui_next_event(
    PnUiContext* context, const PnUiEvent** out_event);
PN_EXPORT void PN_CALL pn_ui_event_release(
    PnUiContext* context, const PnUiEvent* event);
PN_EXPORT PnStatus PN_CALL pn_ui_frame(
    PnUiContext* context, uint64_t now_ns, PnUiFrameResult* result,
    PnUiError* error);
PN_EXPORT PnStatus PN_CALL pn_ui_get_node_bounds(
    PnUiContext* context, PnNodeId node, PnUiRect* out_bounds, PnUiError* error);
PN_EXPORT PnNodeId PN_CALL pn_ui_get_focused_node(PnUiContext* context);
PN_EXPORT PnStatus PN_CALL pn_ui_focus_node(
    PnUiContext* context, PnNodeId node, PnUiError* error);
PN_EXPORT PnStatus PN_CALL pn_ui_get_caret_rect(
    PnUiContext* context, PnNodeId node, PnUiRect* out_rect, PnUiError* error);
/* Programmatic text editing commands on a text input node. Command ids:
 * 1=undo, 2=redo, 3=select_all, 4=set_selection (a/b codepoint indices),
 * 5=insert_or_replace_selection (text_utf8), 6=set_text (text_utf8),
 * 7=replace_range (a/b codepoint indices, text_utf8),
 * 8=get_caret_char, 9=get_anchor_char. Result flag/index in *out_value. */
PN_EXPORT PnStatus PN_CALL pn_ui_text_command(
    PnUiContext* context, uint32_t node, int32_t command, int32_t a, int32_t b,
    const char* text_utf8, int32_t* out_value, PnUiError* error);
PN_EXPORT char* PN_CALL pn_ui_snapshot_json(PnUiContext* context, int full);
PN_EXPORT void PN_CALL pn_ui_free_buffer(void* buffer);
PN_EXPORT PnStatus PN_CALL pn_ui_capture_png(
    PnUiContext* context, const wchar_t* path, PnUiError* error);
PN_EXPORT PnStatus PN_CALL pn_ui_capture_png_utf8(
    PnUiContext* context, const char* path, PnUiError* error);

typedef void (*PnUiViewCallback)(void* user_data, int32_t type, float x, float y,
                                 float w, float h, uint32_t key,
                                 uint32_t modifiers, const char* text,
                                 size_t text_size);

typedef enum PnUiViewEventType {
  PN_VIEW_DRAW = 1,
  PN_VIEW_RESIZE = 2,
  PN_VIEW_POINTER_DOWN = 3,
  PN_VIEW_POINTER_MOVE = 4,
  PN_VIEW_POINTER_UP = 5,
  PN_VIEW_POINTER_CANCEL = 6,
  PN_VIEW_KEY_DOWN = 7,
  PN_VIEW_KEY_UP = 8,
  PN_VIEW_TEXT = 9,
  PN_VIEW_COMPOSITION = 10,
  PN_VIEW_WHEEL = 11,
} PnUiViewEventType;

PN_EXPORT PnStatus PN_CALL pn_ui_set_view_callback(
    PnUiContext* context, PnUiViewCallback callback, void* user_data);
PN_EXPORT PnStatus PN_CALL pn_ui_request_redraw(PnUiContext* context);

PN_EXPORT void PN_CALL pn_ui_get_default_theme(PnUiTheme* out_theme);
PN_EXPORT PnStatus PN_CALL pn_ui_set_theme(PnUiContext* context,
                                           const PnUiTheme* theme);

#ifdef __cplusplus
}
#endif
