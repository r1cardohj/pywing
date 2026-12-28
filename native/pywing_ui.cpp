#include "pn_ui.h"

#include "ui/ui_engine.h"
#include "ui/win32_renderer.h"

#include <cstdio>
#include <cstring>
#include <memory>
#include <new>
#include <string>
#include <new>

struct PnUiContext {
  explicit PnUiContext(HWND hwnd) : renderer(hwnd), engine(&renderer) {}

  pywing::ui::Win32Renderer renderer;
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
    std::unique_ptr<PnUiContext> context(
        new PnUiContext(static_cast<HWND>(desc->native_window)));
    PnStatus status = context->renderer.initialize(desc->width_px, desc->height_px,
                                                   desc->scale);
    if (status < 0) return fail(error, status, "graphics initialization failed");
    status = context->engine.resize(desc->width_px, desc->height_px, desc->scale, error);
    if (status < 0) return status;
    *out_context = context.release();
    return PN_OK;
  });
}

void pn_ui_destroy(PnUiContext* context) { delete context; }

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
  allocated->text = data.text;
  PnUiEvent* event = &allocated->event;
  event->struct_size = sizeof(PnUiEvent);
  event->type = static_cast<PnUiEventType>(data.type);
  event->node = data.node;
  event->sequence = data.sequence;
  event->detail = data.detail;
  if (!allocated->text.empty()) {
    event->value.type = PN_VALUE_STRING;
    event->value.data.string.data = allocated->text.data();
    event->value.data.string.size = allocated->text.size();
  } else if (data.type == PN_EVENT_KEY) {
    event->value.type = PN_VALUE_INT32;
    event->value.data.int32_value = static_cast<int32_t>(data.modifiers);
  } else {
    event->value.type = PN_VALUE_NONE;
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
  (void)now_ns;
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.frame(result, error);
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

PnStatus pn_ui_get_caret_rect(PnUiContext* context, PnNodeId node,
                              PnUiRect* out_rect, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context) return fail(error, PN_E_INVALID_ARGUMENT, "missing UI context");
    return context->engine.caret_rect(node, out_rect, error);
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

PnStatus pn_ui_capture_png(PnUiContext* context, const wchar_t* path, PnUiError* error) {
  return guarded(error, [&]() -> PnStatus {
    if (!context || !path) return fail(error, PN_E_INVALID_ARGUMENT, "missing screenshot input");
    PnUiFrameResult result{};
    PnStatus status = context->engine.frame(&result, error);
    if (status < 0) return status;
    return context->renderer.capture_png(path);
  });
}

}  // extern "C"
