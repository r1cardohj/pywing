#include "pn_ui.h"

#if defined(__has_include)
#if __has_include("pywing_build_stamp.h")
#include "pywing_build_stamp.h"
#endif
#endif
#ifndef PYWING_NATIVE_BUILD_STAMP
#define PYWING_NATIVE_BUILD_STAMP "pywing-build:unstamped"
#endif

#include "ui/ui_engine.h"
#if defined(_WIN32)
#include "ui/win32_renderer.h"
using NativeUiRenderer = pywing::ui::Win32Renderer;
#elif defined(__APPLE__)
#include "ui/metal_renderer.h"
using NativeUiRenderer = pywing::ui::MetalRenderer;
#endif

#include <cstdio>
#include <cstring>
#include <memory>
#include <new>
#include <string>

struct PnUiContext {
  explicit PnUiContext(void* native_window)
      : renderer(native_window), engine(&renderer) {
    renderer.attach_engine(&engine);
  }

  NativeUiRenderer renderer;
  pywing::ui::Engine engine;
};

namespace {

struct PnAllocatedEvent {
  PnUiEvent event;
  std::string text;
};

PnStatus fail(PnUiError* error, PnStatus status, const char* message) {
  if (error) {
    error->struct_size = sizeof(PnUiError);
    error->code = status;
    error->operation_index = 0;
    std::snprintf(error->message, sizeof(error->message), "%s", message);
  }
  return status;
}

template <typename Fn>
PnStatus guarded(PnUiError* error, Fn&& fn) {
  try {
    return fn();
  } catch (const std::bad_alloc&) {
    return fail(error, PN_E_INVALID_TRANSACTION, "out of memory");
  } catch (const std::exception& exception) {
    return fail(error, PN_E_INVALID_TRANSACTION, exception.what());
  } catch (...) {
    return fail(error, PN_E_INVALID_TRANSACTION, "unexpected native UI error");
  }
}

}  // namespace

extern "C" {

uint32_t pn_ui_get_abi_major(void) { return PN_UI_ABI_MAJOR; }

uint32_t pn_ui_get_protocol_version(void) { return PN_UI_PROTOCOL_VERSION; }

const char* pn_ui_get_build_stamp(void) { return PYWING_NATIVE_BUILD_STAMP; }

uint32_t pn_ui_get_features(void) {
  return PN_UI_FEATURE_CLIPBOARD | PN_UI_FEATURE_UNDO | PN_UI_FEATURE_SCROLL |
         PN_UI_FEATURE_SCROLL_DRAG;
}

PnStatus pn_ui_create(const PnUiContextDesc* desc, PnUiContext** out_context,
                      PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!desc || !out_context || !desc->native_window ||
        desc->struct_size < sizeof(PnUiContextDesc)) {
      return fail(error, PN_E_INVALID_ARGUMENT, "invalid UI context description");
    }
    *out_context = nullptr;
    if (desc->abi_major != PN_UI_ABI_MAJOR) {
      return fail(error, PN_E_UNSUPPORTED, "native UI ABI major version mismatch");
    }
    if (desc->renderer == PN_UI_RENDERER_SOFTWARE) {
      return fail(error, PN_E_UNSUPPORTED, "software renderer is not available yet");
    }
#if defined(__APPLE__)
    if (desc->renderer != PN_UI_RENDERER_DEFAULT &&
        desc->renderer != PN_UI_RENDERER_METAL) {
      return fail(error, PN_E_UNSUPPORTED, "renderer is not supported on macOS");
    }
#endif
    std::unique_ptr<PnUiContext> context(new PnUiContext(desc->native_window));
    PnStatus status = context->renderer.initialize(desc->width_px, desc->height_px,
                                                   desc->scale);
    if (status < 0) return fail(error, status, "graphics initialization failed");
    status = context->engine.resize(desc->width_px, desc->height_px, desc->scale, error);
    if (status < 0) return status;
    *out_context = context.release();
    return PN_OK;
  });
}

void pn_ui_destroy(PnUiContext* context) {
  if (context) context->renderer.set_event_callback(nullptr, nullptr);
  delete context;
}

PnStatus pn_ui_resize(PnUiContext* context, uint32_t width_px, uint32_t height_px,
                      float scale, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.resize(width_px, height_px, scale, error);
  });
}

PnStatus pn_ui_apply(PnUiContext* context, const uint8_t* operations,
                     size_t operations_size, PnUiUpdateResult* result,
                     PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.apply(operations, operations_size, result, error);
  });
}

PnStatus pn_ui_input(PnUiContext* context, const PnUiInputEvent* event,
                     PnUiFeedback* feedback, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.input(event, feedback, error);
  });
}

PnStatus pn_ui_next_event(PnUiContext* context, const PnUiEvent** out_event) {
  if (!context || !out_event) return PN_E_INVALID_ARGUMENT;
  *out_event = nullptr;
  pywing::ui::EventData data;
  if (!context->engine.next_event(&data)) return PN_NO_EVENT;
  PnAllocatedEvent* allocated = new (std::nothrow) PnAllocatedEvent{};
  if (!allocated) return PN_E_INVALID_TRANSACTION;
  allocated->text = data.value.string;
  PnUiEvent* event = &allocated->event;
  event->struct_size = sizeof(PnUiEvent);
  event->type = static_cast<PnUiEventType>(data.type);
  event->node = data.node;
  event->sequence = data.sequence;
  event->detail = data.detail;
  event->value.type = data.value.type;
  switch (data.value.type) {
    case PN_VALUE_BOOL:
      event->value.data.boolean = data.value.boolean ? 1 : 0;
      break;
    case PN_VALUE_INT32:
      event->value.data.int32_value = data.value.int32_value;
      break;
    case PN_VALUE_FLOAT64:
      event->value.data.float64_value = data.value.number;
      break;
    case PN_VALUE_ENUM:
      event->value.data.enum_value = data.value.enum_value;
      break;
    case PN_VALUE_STRING:
      event->value.data.string.data =
          allocated->text.empty() ? nullptr : allocated->text.data();
      event->value.data.string.size = allocated->text.size();
      break;
    case PN_VALUE_COLOR:
      event->value.data.color.r = data.value.color.r;
      event->value.data.color.g = data.value.color.g;
      event->value.data.color.b = data.value.color.b;
      event->value.data.color.a = data.value.color.a;
      break;
    case PN_VALUE_LENGTH:
      event->value.data.length.kind = data.value.length.kind;
      event->value.data.length.value = data.value.length.value;
      break;
    case PN_VALUE_INSETS:
      event->value.data.insets.left = data.value.insets.left;
      event->value.data.insets.top = data.value.insets.top;
      event->value.data.insets.right = data.value.insets.right;
      event->value.data.insets.bottom = data.value.insets.bottom;
      break;
    case PN_VALUE_POINT:
      event->value.data.point.x = data.value.point_x;
      event->value.data.point.y = data.value.point_y;
      break;
    default:
      event->value.type = PN_VALUE_NONE;
      break;
  }
  *out_event = event;
  return PN_OK;
}

void pn_ui_event_release(PnUiContext* context, const PnUiEvent* event) {
  (void)context;
  delete reinterpret_cast<PnAllocatedEvent*>(const_cast<PnUiEvent*>(event));
}

PnStatus pn_ui_frame(PnUiContext* context, uint64_t now_ns, PnUiFrameResult* result,
                     PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.frame(result, error, now_ns);
  });
}

PnStatus pn_ui_get_node_bounds(PnUiContext* context, PnNodeId node,
                               PnUiRect* out_bounds, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.node_bounds(node, out_bounds, error);
  });
}

PnNodeId pn_ui_get_focused_node(PnUiContext* context) {
  return context ? context->engine.focused_node() : 0;
}

PnStatus pn_ui_focus_node(PnUiContext* context, PnNodeId node, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.focus_node(node, error);
  });
}

PnStatus pn_ui_get_caret_rect(PnUiContext* context, PnNodeId node,
                              PnUiRect* out_rect, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.caret_rect(node, out_rect, error);
  });
}

PnStatus pn_ui_text_command(PnUiContext* context, uint32_t node,
                            int32_t command, int32_t a, int32_t b,
                            const char* text_utf8, int32_t* out_value,
                            PnUiError* error) {
  if (out_value) *out_value = 0;
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.text_command(
        static_cast<PnNodeId>(node), command, a, b,
        text_utf8 ? std::string(text_utf8) : std::string(), out_value, error);
  });
}

char* pn_ui_snapshot_json(PnUiContext* context, int full) {
  if (!context) return nullptr;
  try {
    std::string text = context->engine.snapshot_json(full != 0);
    char* buffer = new (std::nothrow) char[text.size() + 1];
    if (!buffer) return nullptr;
    std::memcpy(buffer, text.c_str(), text.size() + 1);
    return buffer;
  } catch (...) {
    return nullptr;
  }
}

void pn_ui_free_buffer(void* buffer) { delete[] static_cast<char*>(buffer); }

PnStatus pn_ui_capture_png_utf8(PnUiContext* context, const char* path, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context || !path) return fail(error, PN_E_INVALID_ARGUMENT, "missing screenshot input");
    PnUiFrameResult result{};
    PnStatus status = context->engine.frame(&result, error);
    if (status < 0) return status;
    return context->renderer.capture_png(path);
  });
}

PnStatus pn_ui_capture_png(PnUiContext* context, const wchar_t* path, PnUiError* error) {
  if (!path) return fail(error, PN_E_INVALID_ARGUMENT, "missing screenshot input");
  std::string utf8;
  const wchar_t* cursor = path;
  while (*cursor) {
    uint32_t codepoint = static_cast<uint32_t>(*cursor++);
    if constexpr (sizeof(wchar_t) == 2) {
      if (codepoint >= 0xD800 && codepoint <= 0xDBFF && *cursor >= 0xDC00 &&
          *cursor <= 0xDFFF) {
        codepoint = 0x10000 + ((codepoint - 0xD800) << 10) +
                    (static_cast<uint32_t>(*cursor++) - 0xDC00);
      }
    }
    if (codepoint < 0x80) {
      utf8.push_back(static_cast<char>(codepoint));
    } else if (codepoint < 0x800) {
      utf8.push_back(static_cast<char>(0xC0 | (codepoint >> 6)));
      utf8.push_back(static_cast<char>(0x80 | (codepoint & 0x3F)));
    } else if (codepoint < 0x10000) {
      utf8.push_back(static_cast<char>(0xE0 | (codepoint >> 12)));
      utf8.push_back(static_cast<char>(0x80 | ((codepoint >> 6) & 0x3F)));
      utf8.push_back(static_cast<char>(0x80 | (codepoint & 0x3F)));
    } else {
      utf8.push_back(static_cast<char>(0xF0 | (codepoint >> 18)));
      utf8.push_back(static_cast<char>(0x80 | ((codepoint >> 12) & 0x3F)));
      utf8.push_back(static_cast<char>(0x80 | ((codepoint >> 6) & 0x3F)));
      utf8.push_back(static_cast<char>(0x80 | (codepoint & 0x3F)));
    }
  }
  return pn_ui_capture_png_utf8(context, utf8.c_str(), error);
}

PnStatus pn_ui_set_view_callback(PnUiContext* context, PnUiViewCallback callback,
                                 void* user_data) {
  if (!context) return PN_E_INVALID_ARGUMENT;
  context->renderer.set_event_callback(callback, user_data);
  return PN_OK;
}

void pn_ui_get_default_theme(PnUiTheme* out_theme) {
  if (!out_theme) return;
  *out_theme = pywing::ui::Engine::default_theme();
}

PnStatus pn_ui_set_theme(PnUiContext* context, const PnUiTheme* theme) {
  if (!context || !theme) return fail(nullptr, PN_E_INVALID_ARGUMENT, "missing theme");
  if (theme->struct_size < sizeof(PnUiTheme)) {
    return PN_E_INVALID_ARGUMENT;
  }
  context->engine.set_theme(*theme);
  context->renderer.request_redraw();
  return PN_OK;
}

PnStatus pn_ui_request_redraw(PnUiContext* context) {
  if (!context) return PN_E_INVALID_ARGUMENT;
  context->renderer.request_redraw();
  return PN_OK;
}

extern "C" void pn_ui_internal_set_transparent_background(PnUiContext* context,
                                                         int enabled) {
  if (context) {
    context->renderer.set_transparent_background(enabled != 0);
    context->engine.mark_full_damage();
    context->renderer.request_redraw();
  }
}

extern "C" void pn_ui_internal_mark_full_damage(PnUiContext* context) {
  if (context) context->engine.mark_full_damage();
}

extern "C" void pn_ui_internal_set_composition_attached(PnUiContext* context,
                                                       int attached) {
#if defined(_WIN32)
  if (context) context->renderer.set_composition_attached(attached != 0);
#else
  (void)context;
  (void)attached;
#endif
}

}  // extern "C"
