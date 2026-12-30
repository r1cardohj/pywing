#pragma once

#include "pn_ui.h"

#include <cstdint>
#include <functional>
#include <string>

namespace pywing::ui {

enum class ViewEventType : int32_t {
  kDraw = PN_VIEW_DRAW,
  kResize = PN_VIEW_RESIZE,
  kPointerDown = PN_VIEW_POINTER_DOWN,
  kPointerMove = PN_VIEW_POINTER_MOVE,
  kPointerUp = PN_VIEW_POINTER_UP,
  kPointerCancel = PN_VIEW_POINTER_CANCEL,
  kKeyDown = PN_VIEW_KEY_DOWN,
  kKeyUp = PN_VIEW_KEY_UP,
  kText = PN_VIEW_TEXT,
  kComposition = PN_VIEW_COMPOSITION,
  kWheel = PN_VIEW_WHEEL,
};

struct ViewEvent {
  ViewEventType type = ViewEventType::kDraw;
  float x = 0;
  float y = 0;
  float w = 0;
  float h = 0;
  uint32_t key = 0;
  uint32_t modifiers = 0;
  std::string text;
};

using ViewEventSink = std::function<void(const ViewEvent&)>;

}  // namespace pywing::ui
