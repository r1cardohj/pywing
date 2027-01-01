#include "ui_engine.h"

#include "text_layout_utils.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <limits>
#include <unordered_set>

namespace pywing::ui {
namespace {

constexpr uint32_t kColumn = 1;
constexpr uint32_t kText = 2;
constexpr uint32_t kButton = 3;
constexpr uint32_t kTextInput = 4;
constexpr uint32_t kScroll = 5;
constexpr uint32_t kFragment = 6;
constexpr uint32_t kIcon = 7;
constexpr uint32_t kImage = 8;
constexpr uint32_t kRichText = 9;
constexpr uint32_t kProgress = 10;
constexpr uint32_t kSlider = 11;
constexpr uint32_t kEventClick = 1 << 0;
constexpr uint32_t kEventChange = 1 << 1;
constexpr uint32_t kEventSubmit = 1 << 2;
constexpr uint32_t kEventFocus = 1 << 3;
constexpr uint32_t kEventKey = 1 << 4;
constexpr uint32_t kEventPointer = 1 << 5;
constexpr uint32_t kEventScroll = 1 << 6;

constexpr uint32_t kModShift = 1 << 0;
constexpr uint32_t kModCtrl = 1 << 1;
constexpr uint32_t kModRepeat = 1 << 20;

constexpr uint32_t kPropVisible = 0x0001;
constexpr uint32_t kPropEnabled = 0x0002;
constexpr uint32_t kPropWidth = 0x0100;
constexpr uint32_t kPropHeight = 0x0101;
constexpr uint32_t kPropGap = 0x0102;
constexpr uint32_t kPropPadding = 0x0103;
constexpr uint32_t kPropAlign = 0x0104;
constexpr uint32_t kPropJustify = 0x0105;
constexpr uint32_t kPropDirection = 0x0106;
constexpr uint32_t kPropMinWidth = 0x0107;
constexpr uint32_t kPropMinHeight = 0x0108;
constexpr uint32_t kPropMaxWidth = 0x0109;
constexpr uint32_t kPropMaxHeight = 0x010A;
constexpr uint32_t kPropMargin = 0x010B;
constexpr uint32_t kPropFlexGrow = 0x010C;
constexpr uint32_t kPropFlexShrink = 0x010D;
constexpr uint32_t kPropFlexBasis = 0x010E;
constexpr uint32_t kPropAlignSelf = 0x010F;
constexpr uint32_t kPropWrap = 0x0110;
constexpr uint32_t kPropAlignContent = 0x0111;
constexpr uint32_t kPropZIndex = 0x0112;
constexpr uint32_t kPropOverlay = 0x0113;
constexpr uint32_t kPropX = 0x0114;
constexpr uint32_t kPropY = 0x0115;
constexpr uint32_t kPropAnchor = 0x0116;
constexpr uint32_t kPropPlacement = 0x0117;
constexpr uint32_t kPropPlacementAlign = 0x0118;
constexpr uint32_t kPropPlacementOffset = 0x0119;
constexpr uint32_t kPropOpacity = 0x011A;
constexpr uint32_t kPropShadow = 0x011B;
constexpr uint32_t kPropHoverFactor = 0x011C;
constexpr uint32_t kPropPressedFactor = 0x011D;
constexpr uint32_t kPropDisabledOpacity = 0x011E;
constexpr uint32_t kPropFocusOutlineOffset = 0x011F;
constexpr uint32_t kPropTransition = 0x0120;
constexpr uint32_t kPropColor = 0x0200;
constexpr uint32_t kPropBackground = 0x0201;
constexpr uint32_t kPropRadius = 0x0202;
constexpr uint32_t kPropBorderColor = 0x0203;
constexpr uint32_t kPropBorderWidth = 0x0204;
constexpr uint32_t kPropHoverBackground = 0x0205;
constexpr uint32_t kPropHoverColor = 0x0206;
constexpr uint32_t kPropText = 0x0300;
constexpr uint32_t kPropFontSize = 0x0301;
constexpr uint32_t kPropPlaceholder = 0x0302;
constexpr uint32_t kPropTextAlign = 0x0303;
constexpr uint32_t kPropTextWrap = 0x0304;
constexpr uint32_t kPropEllipsis = 0x0305;
constexpr uint32_t kPropLineHeight = 0x0306;
constexpr uint32_t kPropTextValign = 0x0307;
constexpr uint32_t kPropFontWeight = 0x0308;
constexpr uint32_t kPropFontFamily = 0x0309;
constexpr uint32_t kPropTextSpans = 0x030A;
constexpr uint32_t kPropSelectable = 0x030B;
constexpr uint32_t kPropMultiline = 0x030C;
constexpr uint32_t kPropTabIndent = 0x030D;
constexpr uint32_t kPropTabWidth = 0x030E;
constexpr uint32_t kPropIcon = 0x0400;
constexpr uint32_t kPropIconSize = 0x0401;
constexpr uint32_t kPropImageSource = 0x0402;
constexpr uint32_t kPropFocusable = 0x0501;
constexpr uint32_t kPropReadOnly = 0x0502;
constexpr uint32_t kPropFocusScope = 0x0503;
constexpr uint32_t kPropCursor = 0x0504;
constexpr uint32_t kPropRole = 0x0505;
constexpr uint32_t kPropChecked = 0x0506;
constexpr uint32_t kPropExpanded = 0x0507;
constexpr uint32_t kPropSelected = 0x0508;
constexpr uint32_t kPropNumericValue = 0x0509;
constexpr uint32_t kPropActive = 0x050A;
constexpr uint64_t kCaretBlinkMs = 530;
constexpr uint32_t kPropScrollAxis = 0x0600;
constexpr uint32_t kPropShowScrollbar = 0x0601;
constexpr uint32_t kPropScrollX = 0x0602;
constexpr uint32_t kPropScrollY = 0x0603;
constexpr uint32_t kPropItemCount = 0x0604;
constexpr uint32_t kPropItemExtent = 0x0605;
constexpr uint32_t kPropOverscan = 0x0606;
constexpr uint32_t kPropItemIndex = 0x0607;
constexpr uint32_t kPropItemGap = 0x0608;
constexpr uint32_t kPropProgress = 0x0700;
constexpr uint32_t kPropProgressTrack = 0x0701;
constexpr uint32_t kPropProgressFill = 0x0702;
constexpr uint32_t kPropSliderValue = 0x0703;
constexpr uint32_t kPropSliderMin = 0x0704;
constexpr uint32_t kPropSliderMax = 0x0705;
constexpr uint32_t kPropSliderStep = 0x0706;

constexpr uint32_t kAlignStart = 0;
constexpr uint32_t kAlignCenter = 1;
constexpr uint32_t kAlignEnd = 2;
constexpr uint32_t kAlignStretch = 3;
constexpr uint32_t kAlignAuto = 4;
constexpr uint32_t kAlignContentStretch = 6;

PnStatus fail(PnUiError* error, PnStatus status, uint32_t operation,
              const char* message) {
  if (error) {
    error->struct_size = sizeof(PnUiError);
    error->code = status;
    error->operation_index = operation;
    std::snprintf(error->message, sizeof(error->message), "%s", message);
  }
  return status;
}

struct Reader {
  const uint8_t* data;
  size_t size;
  size_t offset = 0;

  template <typename T>
  bool read(T* value) {
    if (offset + sizeof(T) > size) return false;
    std::memcpy(value, data + offset, sizeof(T));
    offset += sizeof(T);
    return true;
  }

  bool string(std::string* value) {
    uint32_t length = 0;
    if (!read(&length) || offset + length > size) return false;
    value->assign(reinterpret_cast<const char*>(data + offset), length);
    offset += length;
    return true;
  }
};

struct Operation {
  uint32_t opcode = 0;
  PnNodeId node = 0;
  uint32_t kind = 0;
  uint32_t property = 0;
  uint32_t mask = 0;
  std::vector<PnNodeId> children;
  Value value;
};

bool parse_value(Reader* reader, Value* value) {
  uint32_t type = 0;
  if (!reader->read(&type)) return false;
  value->type = static_cast<PnUiValueType>(type);
  switch (value->type) {
    case PN_VALUE_NONE:
      return true;
    case PN_VALUE_BOOL: {
      int32_t raw = 0;
      if (!reader->read(&raw)) return false;
      value->boolean = raw != 0;
      value->int32_value = raw;
      return true;
    }
    case PN_VALUE_INT32:
      return reader->read(&value->int32_value);
    case PN_VALUE_FLOAT64:
      return reader->read(&value->number);
    case PN_VALUE_ENUM:
      return reader->read(&value->enum_value);
    case PN_VALUE_STRING:
      return reader->string(&value->string);
    case PN_VALUE_COLOR:
      return reader->read(&value->color.r) && reader->read(&value->color.g) &&
             reader->read(&value->color.b) && reader->read(&value->color.a);
    case PN_VALUE_LENGTH:
      return reader->read(&value->length.kind) && reader->read(&value->length.value);
    case PN_VALUE_INSETS:
      return reader->read(&value->insets.left) && reader->read(&value->insets.top) &&
             reader->read(&value->insets.right) && reader->read(&value->insets.bottom);
    case PN_VALUE_POINT:
      return reader->read(&value->point_x) && reader->read(&value->point_y);
    default:
      return false;
  }
}

bool parse_operations(const uint8_t* data, size_t size,
                      std::vector<Operation>* operations, uint32_t* bad_index) {
  size_t offset = 0;
  while (offset < size) {
    *bad_index = static_cast<uint32_t>(operations->size());
    if (size - offset < 8) return false;
    uint32_t operation_size = 0;
    uint16_t opcode = 0;
    uint16_t flags = 0;
    std::memcpy(&operation_size, data + offset, sizeof(operation_size));
    std::memcpy(&opcode, data + offset + 4, sizeof(opcode));
    std::memcpy(&flags, data + offset + 6, sizeof(flags));
    if (operation_size < 8 || operation_size > size - offset) return false;
    Reader reader{data + offset + 8, operation_size - 8};
    Operation operation;
    operation.opcode = opcode;
    switch (opcode) {
      case 1:
        if (!reader.read(&operation.node) || !reader.read(&operation.kind)) return false;
        break;
      case 2:
      case 3:
        if (!reader.read(&operation.node)) return false;
        break;
      case 4: {
        uint32_t count = 0;
        if (!reader.read(&operation.node) || !reader.read(&count) ||
            count > reader.size / sizeof(PnNodeId)) {
          return false;
        }
        operation.children.resize(count);
        for (auto& child : operation.children) {
          if (!reader.read(&child)) return false;
        }
        break;
      }
      case 5:
        if (!reader.read(&operation.node) || !reader.read(&operation.property) ||
            !parse_value(&reader, &operation.value)) {
          return false;
        }
        break;
      case 6:
        if (!reader.read(&operation.node) || !reader.read(&operation.property)) {
          return false;
        }
        break;
      case 7:
        if (!reader.read(&operation.node) || !reader.read(&operation.mask)) return false;
        break;
      default:
        return false;
    }
    if (reader.offset != reader.size) return false;
    *bad_index = static_cast<uint32_t>(operations->size());
    operations->push_back(std::move(operation));
    offset += operation_size;
  }
  return true;
}

const Value* property(const Node& node, uint32_t id) {
  auto it = node.properties.find(id);
  return it == node.properties.end() ? nullptr : &it->second;
}

const Value* transition_value(const Node& node, uint32_t id) {
  auto it = node.transitions.find(id);
  if (it == node.transitions.end() || !it->second.active) return nullptr;
  return &it->second.current;
}

double number(const Node& node, uint32_t id, double fallback) {
  if (const Value* tv = transition_value(node, id)) {
    if (tv->type == PN_VALUE_FLOAT64) return tv->number;
  }
  const Value* value = property(node, id);
  if (!value) return fallback;
  if (value->type == PN_VALUE_FLOAT64) return value->number;
  if (value->type == PN_VALUE_INT32) return value->int32_value;
  if (value->type == PN_VALUE_ENUM) return value->enum_value;
  return fallback;
}

uint32_t enumeration(const Node& node, uint32_t id, uint32_t fallback) {
  const Value* value = property(node, id);
  if (!value) return fallback;
  if (value->type == PN_VALUE_ENUM) return value->enum_value;
  if (value->type == PN_VALUE_INT32) return static_cast<uint32_t>(value->int32_value);
  return fallback;
}

std::vector<std::string> split_delimited(const std::string& raw, char sep) {
  std::vector<std::string> parts;
  size_t start = 0;
  while (true) {
    size_t pos = raw.find(sep, start);
    if (pos == std::string::npos) {
      parts.push_back(raw.substr(start));
      break;
    }
    parts.push_back(raw.substr(start, pos - start));
    start = pos + 1;
  }
  return parts;
}

bool parse_hex_color(const std::string& raw, Color* out) {
  if (raw.size() != 7 && raw.size() != 9) return false;
  if (raw[0] != '#') return false;
  auto nibble = [](char c) -> int {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
  };
  float channels[4] = {0, 0, 0, 1};
  size_t count = raw.size() == 9 ? 4 : 3;
  for (size_t i = 0; i < count; ++i) {
    int hi = nibble(raw[1 + i * 2]);
    int lo = nibble(raw[2 + i * 2]);
    if (hi < 0 || lo < 0) return false;
    channels[i] = static_cast<float>((hi << 4) | lo) / 255.0f;
  }
  *out = Color{channels[0], channels[1], channels[2], channels[3]};
  return true;
}

std::vector<TextSpan> parse_text_spans(const std::string& raw,
                                       std::string* plain_out) {
  std::vector<TextSpan> spans;
  if (raw.empty()) return spans;
  std::string plain;
  for (const std::string& record : split_delimited(raw, '\x1e')) {
    std::vector<std::string> fields = split_delimited(record, '\x1f');
    TextSpan span;
    std::string span_text = fields[0];
    span.start_byte = plain.size();
    plain += span_text;
    span.end_byte = plain.size();
    if (fields.size() > 1 && !fields[1].empty()) {
      span.font_size = std::strtof(fields[1].c_str(), nullptr);
    }
    if (fields.size() > 2 && !fields[2].empty()) {
      long weight = std::strtol(fields[2].c_str(), nullptr, 10);
      if (weight > 0) span.font_weight = static_cast<uint32_t>(weight);
    }
    if (fields.size() > 3) span.font_family = fields[3];
    if (fields.size() > 4 && !fields[4].empty()) {
      span.has_color = parse_hex_color(fields[4], &span.color);
    }
    spans.push_back(std::move(span));
  }
  if (plain_out) *plain_out = std::move(plain);
  return spans;
}

std::string string_property(const Node& node, uint32_t id) {
  const Value* value = property(node, id);
  return value && value->type == PN_VALUE_STRING ? value->string : std::string();
}

std::string text(const Node& node) {
  if (node.kind == kRichText) {
    const Value* spans_prop = property(node, kPropTextSpans);
    if (spans_prop && spans_prop->type == PN_VALUE_STRING) {
      std::string plain;
      parse_text_spans(spans_prop->string, &plain);
      return plain;
    }
  }
  const Value* value = property(node, kPropText);
  return value && value->type == PN_VALUE_STRING ? value->string : std::string();
}

Color color(const Node& node, uint32_t id, Color fallback) {
  if (const Value* tv = transition_value(node, id)) {
    if (tv->type == PN_VALUE_COLOR) return tv->color;
  }
  const Value* value = property(node, id);
  return value && value->type == PN_VALUE_COLOR ? value->color : fallback;
}

Length length(const Node& node, uint32_t id) {
  if (const Value* tv = transition_value(node, id)) {
    if (tv->type == PN_VALUE_LENGTH) return tv->length;
  }
  const Value* value = property(node, id);
  return value && value->type == PN_VALUE_LENGTH ? value->length : Length{};
}

Insets insets(const Node& node, uint32_t id) {
  const Value* value = property(node, id);
  return value && value->type == PN_VALUE_INSETS ? value->insets : Insets{};
}

bool boolean(const Node& node, uint32_t id, bool fallback) {
  const Value* value = property(node, id);
  return value && value->type == PN_VALUE_BOOL ? value->boolean : fallback;
}

float resolve_length(Length value, float available, float content) {
  switch (value.kind) {
    case 1:
      return std::max(0.0f, value.value);
    case 2:
      return std::max(0.0f, available * value.value);
    case 3:
      return std::max(0.0f, available);
    default:
      return std::max(0.0f, content);
  }
}

float intrinsic_length(Length value, float available, float content) {
  if (value.kind == 3) return std::max(0.0f, content);
  return resolve_length(value, available, content);
}

float minimum_size(const Node& node, float available, uint32_t min_prop) {
  Length minimum = length(node, min_prop);
  if (minimum.kind == 1 || minimum.kind == 2) {
    return resolve_length(minimum, available, 0);
  }
  return 0;
}

float maximum_size(const Node& node, float available, uint32_t max_prop) {
  Length maximum = length(node, max_prop);
  if (maximum.kind == 1 || maximum.kind == 2) {
    return resolve_length(maximum, available, 0);
  }
  return std::numeric_limits<float>::infinity();
}

float constrain_size(const Node& node, float value, float available,
                     uint32_t min_prop, uint32_t max_prop) {
  return std::max(minimum_size(node, available, min_prop),
                  std::min(value, maximum_size(node, available, max_prop)));
}

struct FlexItem {
  Node* node = nullptr;
  float base_main = 0;
  float main = 0;
  float cross = 0;
  float grow = 0;
  float shrink = 1;
  float margin_start = 0;
  float margin_end = 0;
  float cross_margin_start = 0;
  float cross_margin_end = 0;
};

void justify_spacing(uint32_t mode, float free, size_t count, float* start,
                     float* between) {
  *start = 0;
  *between = 0;
  if (count == 0) return;
  switch (mode) {
    case 1:
      *start = free / 2.0f;
      break;
    case 2:
      *start = free;
      break;
    case 3:
      if (count > 1) *between = free / (count - 1);
      break;
    case 4:
      *between = free / count;
      *start = *between / 2.0f;
      break;
    case 5:
      *between = free / (count + 1);
      *start = *between;
      break;
    default:
      break;
  }
}

bool contains(const Rect& rect, float x, float y) {
  return x >= rect.x && y >= rect.y && x < rect.x + rect.width &&
         y < rect.y + rect.height;
}

Rect intersect_rect(const Rect& a, const Rect& b) {
  float x0 = std::max(a.x, b.x);
  float y0 = std::max(a.y, b.y);
  float x1 = std::min(a.x + a.width, b.x + b.width);
  float y1 = std::min(a.y + a.height, b.y + b.height);
  return Rect{x0, y0, std::max(0.0f, x1 - x0), std::max(0.0f, y1 - y0)};
}

bool rect_equal(const Rect& a, const Rect& b) {
  return std::abs(a.x - b.x) < 0.001f && std::abs(a.y - b.y) < 0.001f &&
         std::abs(a.width - b.width) < 0.001f && std::abs(a.height - b.height) < 0.001f;
}

Rect merge_rect(const Rect& a, const Rect& b) {
  float x0 = std::min(a.x, b.x);
  float y0 = std::min(a.y, b.y);
  float x1 = std::max(a.x + a.width, b.x + b.width);
  float y1 = std::max(a.y + a.height, b.y + b.height);
  return Rect{x0, y0, std::max(0.0f, x1 - x0), std::max(0.0f, y1 - y0)};
}

bool values_equal(const Value& a, const Value& b) {
  if (a.type != b.type) return false;
  switch (a.type) {
    case PN_VALUE_NONE:
      return true;
    case PN_VALUE_BOOL:
      return a.boolean == b.boolean;
    case PN_VALUE_INT32:
      return a.int32_value == b.int32_value;
    case PN_VALUE_FLOAT64:
      return a.number == b.number;
    case PN_VALUE_ENUM:
      return a.enum_value == b.enum_value;
    case PN_VALUE_STRING:
      return a.string == b.string;
    case PN_VALUE_COLOR:
      return a.color.r == b.color.r && a.color.g == b.color.g &&
             a.color.b == b.color.b && a.color.a == b.color.a;
    case PN_VALUE_LENGTH:
      return a.length.kind == b.length.kind &&
             std::abs(a.length.value - b.length.value) < 0.0001f;
    case PN_VALUE_INSETS:
      return std::abs(a.insets.left - b.insets.left) < 0.0001f &&
             std::abs(a.insets.top - b.insets.top) < 0.0001f &&
             std::abs(a.insets.right - b.insets.right) < 0.0001f &&
             std::abs(a.insets.bottom - b.insets.bottom) < 0.0001f;
    case PN_VALUE_POINT:
      return std::abs(a.point_x - b.point_x) < 0.0001f &&
             std::abs(a.point_y - b.point_y) < 0.0001f;
  }
  return false;
}

bool property_layout_affecting(uint32_t prop) {
  if (prop == kPropVisible || prop == kPropOverlay || prop == kPropX ||
      prop == kPropY) {
    return true;
  }
  if (prop >= 0x0100 && prop <= 0x0111) return true;
  switch (prop) {
    case kPropText:
    case kPropFontSize:
    case kPropPlaceholder:
    case kPropTextAlign:
    case kPropTextWrap:
    case kPropMultiline:
    case kPropEllipsis:
    case kPropLineHeight:
    case kPropTextValign:
    case kPropFontWeight:
    case kPropFontFamily:
    case kPropTextSpans:
    case kPropIconSize:
    case kPropImageSource:
    case kPropScrollAxis:
    case kPropItemCount:
    case kPropItemExtent:
    case kPropItemIndex:
    case kPropItemGap:
      return true;
    default:
      return false;
  }
}

bool property_non_visual(uint32_t prop) {
  return prop == kPropFocusable || prop == kPropReadOnly ||
         prop == kPropFocusScope || prop == kPropCursor || prop == kPropRole ||
         prop == kPropChecked || prop == kPropExpanded || prop == kPropSelected ||
         prop == kPropNumericValue || prop == kPropOverscan ||
         prop == kPropTransition;
}

double value_as_number(const Value& value) {
  if (value.type == PN_VALUE_FLOAT64) return value.number;
  if (value.type == PN_VALUE_INT32) return static_cast<double>(value.int32_value);
  if (value.type == PN_VALUE_ENUM) return static_cast<double>(value.enum_value);
  return 0.0;
}

bool is_transitionable_prop_candidate(uint32_t prop) {
  return prop == kPropColor || prop == kPropBackground ||
         prop == kPropBorderColor || prop == kPropProgressTrack ||
         prop == kPropProgressFill || prop == kPropOpacity ||
         prop == kPropRadius || prop == kPropBorderWidth || prop == kPropX ||
         prop == kPropY || prop == kPropWidth || prop == kPropHeight;
}

bool is_transitionable_value(uint32_t prop, const Value& from, const Value& to) {
  if (to.type == PN_VALUE_COLOR) {
    return from.type == PN_VALUE_COLOR &&
           (prop == kPropColor || prop == kPropBackground ||
            prop == kPropBorderColor || prop == kPropProgressTrack ||
            prop == kPropProgressFill);
  }
  if (to.type == PN_VALUE_LENGTH) {
    return from.type == PN_VALUE_LENGTH &&
           (prop == kPropWidth || prop == kPropHeight) &&
           from.length.kind == to.length.kind &&
           (to.length.kind == 1 || to.length.kind == 2);
  }
  bool from_num = from.type == PN_VALUE_FLOAT64 || from.type == PN_VALUE_INT32;
  bool to_num = to.type == PN_VALUE_FLOAT64 || to.type == PN_VALUE_INT32;
  if (!from_num || !to_num) return false;
  return prop == kPropOpacity || prop == kPropRadius ||
         prop == kPropBorderWidth || prop == kPropX || prop == kPropY;
}

uint64_t steady_now_ms() {
  return static_cast<uint64_t>(
      std::chrono::duration_cast<std::chrono::milliseconds>(
          std::chrono::steady_clock::now().time_since_epoch())
          .count());
}

uint64_t steady_now_ns() {
  return static_cast<uint64_t>(
      std::chrono::duration_cast<std::chrono::nanoseconds>(
          std::chrono::steady_clock::now().time_since_epoch())
          .count());
}

Color shade(Color value, float multiplier) {
  value.r = std::clamp(value.r * multiplier, 0.0f, 1.0f);
  value.g = std::clamp(value.g * multiplier, 0.0f, 1.0f);
  value.b = std::clamp(value.b * multiplier, 0.0f, 1.0f);
  return value;
}

size_t next_utf8(const std::string& text, size_t position) {
  if (position >= text.size()) return text.size();
  size_t next = position + 1;
  while (next < text.size() && (static_cast<unsigned char>(text[next]) & 0xC0) == 0x80) {
    ++next;
  }
  return next;
}

size_t previous_utf8(const std::string& text, size_t position) {
  if (position == 0) return 0;
  size_t previous = std::min(position, text.size()) - 1;
  while (previous > 0 &&
         (static_cast<unsigned char>(text[previous]) & 0xC0) == 0x80) {
    --previous;
  }
  return previous;
}

bool has_selection(const Node& node) { return node.caret != node.anchor; }

bool erase_selection(Node& node) {
  if (!has_selection(node)) return false;
  size_t start = std::min(node.caret, node.anchor);
  size_t end = std::max(node.caret, node.anchor);
  std::string& content = node.properties[kPropText].string;
  content = content.substr(0, start) + content.substr(end);
  node.caret = node.anchor = start;
  return true;
}

std::string placeholder(const Node& node) {
  const Value* value = property(node, kPropPlaceholder);
  return value && value->type == PN_VALUE_STRING ? value->string : std::string();
}

size_t byte_offset_for_chars(const std::string& text, size_t characters) {
  size_t offset = 0;
  for (size_t index = 0; index < characters && offset < text.size(); ++index) {
    offset = next_utf8(text, offset);
  }
  return offset;
}

size_t codepoint_count_of(const std::string& text) {
  size_t count = 0;
  for (size_t offset = 0; offset < text.size(); offset = next_utf8(text, offset)) {
    ++count;
  }
  return count;
}

size_t codepoint_index_for_byte(const std::string& text, size_t byte_offset) {
  size_t limit = std::min(byte_offset, text.size());
  size_t count = 0;
  size_t offset = 0;
  while (offset < limit) {
    offset = next_utf8(text, offset);
    ++count;
  }
  return count;
}

EventData simple_event(PnUiEventType type, PnNodeId node, uint64_t sequence,
                       uint32_t detail = 0) {
  EventData event;
  event.type = type;
  event.node = node;
  event.sequence = sequence;
  event.detail = detail;
  return event;
}

EventData string_event(PnUiEventType type, PnNodeId node, uint64_t sequence,
                       const std::string& text) {
  EventData event = simple_event(type, node, sequence);
  event.value.type = PN_VALUE_STRING;
  event.value.string = text;
  return event;
}

EventData key_event(PnNodeId node, uint64_t sequence, uint32_t key,
                    uint32_t modifiers) {
  EventData event = simple_event(PN_EVENT_KEY, node, sequence, key);
  event.value.type = PN_VALUE_INT32;
  event.value.int32_value = static_cast<int32_t>(modifiers);
  return event;
}

struct CompositionDisplay {
  std::string text;
  size_t caret = 0;
  size_t underline_start = 0;
  size_t underline_end = 0;
};

CompositionDisplay composition_display(const Node& node) {
  std::string content = text(node);
  CompositionDisplay display;
  if (node.composition.empty()) {
    display.text = std::move(content);
    display.caret = std::min(node.caret, display.text.size());
    return display;
  }
  size_t start = has_selection(node) ? std::min(node.caret, node.anchor) : node.caret;
  size_t end = has_selection(node) ? std::max(node.caret, node.anchor) : node.caret;
  start = std::min(start, content.size());
  end = std::min(std::max(end, start), content.size());
  display.text = content.substr(0, start) + node.composition + content.substr(end);
  size_t cursor = byte_offset_for_chars(node.composition, node.composition_cursor);
  display.caret = start + cursor;
  display.underline_start = start;
  display.underline_end = start + node.composition.size();
  return display;
}

bool is_utf8_continuation(char ch) {
  return (static_cast<unsigned char>(ch) & 0xC0) == 0x80;
}

size_t remap_text_position(const std::string& old_text,
                           const std::string& new_text, size_t pos) {
  size_t old_len = old_text.size();
  size_t new_len = new_text.size();
  pos = std::min(pos, old_len);
  size_t prefix = 0;
  size_t max_prefix = std::min(old_len, new_len);
  while (prefix < max_prefix && old_text[prefix] == new_text[prefix]) ++prefix;
  while (prefix > 0 && prefix < old_len && is_utf8_continuation(old_text[prefix])) {
    --prefix;
  }
  size_t suffix = 0;
  while (suffix < old_len - prefix && suffix < new_len - prefix &&
         old_text[old_len - 1 - suffix] == new_text[new_len - 1 - suffix]) {
    ++suffix;
  }
  while (suffix > 0 && is_utf8_continuation(old_text[old_len - suffix])) {
    --suffix;
  }
  size_t mapped = 0;
  if (pos >= old_len - suffix) {
    long long delta = static_cast<long long>(new_len) - static_cast<long long>(old_len);
    long long candidate = static_cast<long long>(pos) + delta;
    long long lo = static_cast<long long>(prefix);
    long long hi = static_cast<long long>(new_len);
    mapped = static_cast<size_t>(std::clamp(candidate, lo, hi));
  } else if (pos <= prefix) {
    mapped = pos;
  } else {
    mapped = prefix + (new_len - prefix - suffix);
  }
  mapped = std::min(mapped, new_len);
  while (mapped > 0 && mapped < new_len && is_utf8_continuation(new_text[mapped])) {
    --mapped;
  }
  return mapped;
}

Rect text_input_box(const Node& node, float content_width, float font_size,
                    float scroll_x) {
  float inner_x = node.bounds.x + 8.0f - scroll_x;
  float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
  float text_y =
      node.bounds.y + std::max(4.0f, (node.bounds.height - font_size * 1.2f) * 0.5f);
  float box_h = std::max(font_size * 1.25f, font_size * 1.2f);
  return Rect{inner_x, text_y, std::max(visible_w, content_width + 16.0f), box_h};
}

Rect multiline_content_box(const Node& node, float full_w, float full_h, bool wrap) {
  float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
  float visible_h = std::max(1.0f, node.bounds.height - 16.0f);
  float box_w = wrap ? visible_w : std::max(visible_w, full_w + 8.0f);
  float box_h = wrap ? std::max(visible_h, full_h)
                     : std::max(visible_h, full_h + 8.0f);
  return Rect{node.bounds.x + 8.0f - node.text_scroll,
              node.bounds.y + 8.0f - node.text_scroll_y, box_w, box_h};
}

EventData scroll_event(const Node& node, uint64_t sequence) {
  EventData event = simple_event(PN_EVENT_SCROLL, node.id, sequence);
  event.value.type = PN_VALUE_POINT;
  event.value.point_x = node.scroll_x;
  event.value.point_y = node.scroll_y;
  return event;
}

}  // namespace

PnUiTheme Engine::default_theme() {
  PnUiTheme theme{};
  theme.struct_size = sizeof(PnUiTheme);
  auto set_color = [](PnUiColor& target, float r, float g, float b, float a) {
    target.r = r;
    target.g = g;
    target.b = b;
    target.a = a;
  };
  set_color(theme.window_background, 1, 1, 1, 1);
  set_color(theme.surface_background, 1, 1, 1, 1);
  set_color(theme.input_background, 1, 1, 1, 1);
  set_color(theme.text_primary, 0.067f, 0.094f, 0.153f, 1);
  set_color(theme.text_secondary, 0.58f, 0.64f, 0.72f, 1);
  set_color(theme.accent, 0.15f, 0.39f, 0.92f, 1);
  set_color(theme.border, 0.58f, 0.65f, 0.72f, 1);
  set_color(theme.disabled_border, 0.75f, 0.78f, 0.82f, 1);
  set_color(theme.selection_background, 0.75f, 0.86f, 1, 1);
  set_color(theme.scrollbar_thumb, 0.45f, 0.48f, 0.52f, 0.55f);
  set_color(theme.scrollbar_thumb_active, 0.34f, 0.37f, 0.42f, 0.85f);
  theme.focus_ring_width = 2.0f;
  theme.border_width = 1.0f;
  return theme;
}

namespace {
ThemeColors to_theme_colors(const PnUiTheme& c) {
  auto col = [](const PnUiColor& v) { return Color{v.r, v.g, v.b, v.a}; };
  return ThemeColors{col(c.window_background), col(c.surface_background),
                     col(c.input_background), col(c.text_primary),
                     col(c.text_secondary), col(c.accent), col(c.border),
                     col(c.disabled_border), col(c.selection_background),
                     col(c.scrollbar_thumb), col(c.scrollbar_thumb_active),
                     c.focus_ring_width, c.border_width};
}
}  // namespace

void Engine::set_theme(const PnUiTheme& theme) {
  theme_ = to_theme_colors(theme);
  mark_full_damage();
}

Engine::Engine(Renderer* renderer)
    : renderer_(renderer), theme_(to_theme_colors(default_theme())) {
  Node root;
  root.id = PN_UI_ROOT_ID;
  root.kind = kColumn;
  nodes_.emplace(root.id, std::move(root));
}

Size Renderer::measure_text_layout(const std::string& text,
                                   const TextOptions& options, float max_width) {
  return measure_text(text, options.font_size, max_width);
}

void Renderer::draw_text_layout(const std::string& text, const Rect& rect,
                                const TextOptions& options,
                                const Color& color) {
  draw_text(text, rect, options.font_size, color,
            options.align == 1 && options.valign == 1);
}

Rect Renderer::text_caret_rect(const std::string& text, const Rect& rect,
                               const TextOptions& options, size_t byte_offset) {
  byte_offset = std::min(byte_offset, text.size());
  Size before = measure_text(text.substr(0, byte_offset), options.font_size, 1000000);
  float y = rect.y + (options.valign == 1 ? std::max(0.0f, rect.height - options.font_size) * 0.5f : 0.0f);
  return Rect{rect.x + before.width, y, 1.0f, options.font_size * 1.25f};
}

size_t Renderer::hit_test_text_position(const std::string& text, const Rect& rect,
                                        const TextOptions& options, float x,
                                        float y) {
  (void)y;
  float local_x = x - rect.x;
  size_t best = 0;
  float best_distance = std::numeric_limits<float>::infinity();
  for (size_t offset = 0;; offset = next_utf8(text, offset)) {
    float width = measure_text(text.substr(0, offset), options.font_size, 1000000).width;
    float distance = std::abs(width - local_x);
    if (distance < best_distance) {
      best_distance = distance;
      best = offset;
    }
    if (offset >= text.size()) break;
  }
  return best;
}

std::vector<Rect> Renderer::text_selection_rects(
    const std::string& text, const Rect& rect, const TextOptions& options,
    size_t start_byte, size_t end_byte) {
  if (end_byte <= start_byte) return {};
  Rect first = text_caret_rect(text, rect, options, start_byte);
  Rect last = text_caret_rect(text, rect, options, end_byte);
  return {Rect{first.x, first.y, std::max(0.0f, last.x - first.x), first.height}};
}

void Renderer::stroke_rect(const Rect& rect, const Color& color, float radius,
                           float stroke_width) {
  (void)radius;
  float width = std::max(0.5f, std::min(stroke_width, std::min(rect.width, rect.height) * 0.5f));
  if (rect.width <= 0 || rect.height <= 0) return;
  fill_rect(Rect{rect.x, rect.y, rect.width, width}, color, 0);
  fill_rect(Rect{rect.x, rect.y + rect.height - width, rect.width, width}, color, 0);
  fill_rect(Rect{rect.x, rect.y + width, width, rect.height - 2 * width}, color, 0);
  fill_rect(Rect{rect.x + rect.width - width, rect.y + width, width,
                rect.height - 2 * width}, color, 0);
}

void Renderer::fill_ellipse(const Rect&, const Color&) {}

void Renderer::stroke_ellipse(const Rect&, const Color&, float) {}

void Renderer::draw_polyline(const std::vector<float>&, const Color&, float) {}

Node* Engine::find(PnNodeId id) {
  auto it = nodes_.find(id);
  return it == nodes_.end() ? nullptr : &it->second;
}

const Node* Engine::find(PnNodeId id) const {
  auto it = nodes_.find(id);
  return it == nodes_.end() ? nullptr : &it->second;
}

TextOptions Engine::text_options_for(const Node& node, bool button_like) const {
  TextOptions options;
  options.font_size = static_cast<float>(number(node, kPropFontSize, button_like ? 14 : 16));
  options.line_height = static_cast<float>(number(node, kPropLineHeight, 0));
  options.align = enumeration(node, kPropTextAlign, button_like ? 1 : 0);
  options.valign = enumeration(node, kPropTextValign, button_like ? 1 : 0);
  options.wrap = button_like ? false : boolean(node, kPropTextWrap, false);
  options.ellipsis = boolean(node, kPropEllipsis, button_like);
  options.max_lines = 0;
  options.font_weight = static_cast<uint32_t>(
      std::clamp(number(node, kPropFontWeight, 400.0), 1.0, 1000.0));
  options.font_family = string_property(node, kPropFontFamily);
  const Value* spans_prop = property(node, kPropTextSpans);
  if (spans_prop && spans_prop->type == PN_VALUE_STRING) {
    options.spans = parse_text_spans(spans_prop->string, nullptr);
  }
  return options;
}

void Engine::invalidate_layout() {
  layout_dirty_ = true;
  paint_dirty_ = true;
  if (Node* root = find(PN_UI_ROOT_ID)) root->layout_subtree_dirty = true;
}

void Engine::mark_subtree_layout_dirty(Node& node) {
  layout_dirty_ = true;
  paint_dirty_ = true;
  Node* current = &node;
  size_t steps = 0;
  while (current) {
    current->layout_subtree_dirty = true;
    if (!current->parent || current->parent == current->id) break;
    current = find(current->parent);
    if (++steps > nodes_.size()) break;
  }
}

void Engine::add_damage(const Rect& rect) {
  Rect screen{0, 0, width_px_ / scale_, height_px_ / scale_};
  Rect padded{rect.x - 2.0f, rect.y - 2.0f, rect.width + 4.0f, rect.height + 4.0f};
  Rect clipped = intersect_rect(padded, screen);
  if (clipped.width <= 0.0f || clipped.height <= 0.0f) return;
  paint_dirty_ = true;
  if (full_damage_) return;
  damage_.push_back(clipped);
  if (damage_.size() > 16) {
    Rect merged = damage_[0];
    for (size_t i = 1; i < damage_.size(); ++i) merged = merge_rect(merged, damage_[i]);
    damage_.assign(1, merged);
  }
}

void Engine::damage_node(const Node& node) {
  paint_dirty_ = true;
  add_damage(node.bounds);
}

void Engine::mark_full_damage() {
  full_damage_ = true;
  paint_dirty_ = true;
  damage_.clear();
}

void Engine::collect_subtree(PnNodeId id, std::vector<PnNodeId>* ids) const {
  const Node* node = find(id);
  if (!node) return;
  ids->push_back(id);
  for (PnNodeId child : node->children) collect_subtree(child, ids);
}

PnStatus Engine::apply(const uint8_t* data, size_t size, PnUiUpdateResult* result,
                       PnUiError* error) {
  if (!data && size) return fail(error, PN_E_INVALID_ARGUMENT, 0, "missing operations");
  std::vector<Operation> operations;
  uint32_t bad_index = 0;
  if (!parse_operations(data, size, &operations, &bad_index)) {
    return fail(error, PN_E_INVALID_TRANSACTION, bad_index, "invalid operation buffer");
  }

  std::unordered_set<PnNodeId> alive;
  std::unordered_map<PnNodeId, PnNodeId> parent_of;
  std::unordered_map<PnNodeId, std::vector<PnNodeId>> children_of;
  alive.reserve(nodes_.size() + operations.size());
  parent_of.reserve(nodes_.size() + operations.size());
  children_of.reserve(nodes_.size() + operations.size());
  for (const auto& [id, node] : nodes_) {
    alive.insert(id);
    parent_of[id] = node.parent;
    children_of[id] = node.children;
  }
  PnNodeId simulated_root_child = root_child_;

  auto detach_simulated = [&](PnNodeId child_id) {
    auto parent_it = parent_of.find(child_id);
    if (parent_it == parent_of.end() || parent_it->second == 0) return;
    auto siblings_it = children_of.find(parent_it->second);
    if (siblings_it != children_of.end()) {
      auto& siblings = siblings_it->second;
      siblings.erase(std::remove(siblings.begin(), siblings.end(), child_id),
                     siblings.end());
    }
    parent_it->second = 0;
  };

  for (size_t index = 0; index < operations.size(); ++index) {
    const Operation& op = operations[index];
    auto fail_tx = [&](PnStatus status, const char* message) {
      return fail(error, status, static_cast<uint32_t>(index), message);
    };
    if (op.opcode == 1) {
      if (op.node <= PN_UI_ROOT_ID || alive.count(op.node) ||
          (op.kind != kColumn && op.kind != kText && op.kind != kButton &&
           op.kind != kTextInput && op.kind != kScroll && op.kind != kFragment &&
           op.kind != kIcon && op.kind != kImage && op.kind != kRichText &&
           op.kind != kProgress && op.kind != kSlider)) {
        return fail_tx(PN_E_INVALID_TRANSACTION, "invalid node creation (unsupported node kind; host and Python protocol versions may differ)");
      }
      alive.insert(op.node);
      parent_of[op.node] = 0;
      children_of[op.node] = {};
      continue;
    }
    if (!alive.count(op.node)) {
      return fail_tx(PN_E_STALE_NODE, "stale node id");
    }
    if (op.opcode == 2) {
      if (op.node == PN_UI_ROOT_ID) {
        return fail_tx(PN_E_INVALID_TRANSACTION, "cannot destroy root");
      }
      std::vector<PnNodeId> removed;
      std::vector<PnNodeId> stack{op.node};
      while (!stack.empty()) {
        PnNodeId id = stack.back();
        stack.pop_back();
        if (!alive.count(id)) continue;
        removed.push_back(id);
        for (PnNodeId child : children_of[id]) stack.push_back(child);
      }
      detach_simulated(op.node);
      if (std::find(removed.begin(), removed.end(), simulated_root_child) != removed.end()) {
        simulated_root_child = 0;
      }
      for (PnNodeId id : removed) {
        alive.erase(id);
        parent_of.erase(id);
        children_of.erase(id);
      }
    } else if (op.opcode == 3) {
      if (op.node == PN_UI_ROOT_ID) {
        return fail_tx(PN_E_INVALID_TRANSACTION, "cannot use root as root child");
      }
      detach_simulated(op.node);
      for (PnNodeId old_child : children_of[PN_UI_ROOT_ID]) {
        if (old_child != op.node && parent_of.count(old_child)) {
          parent_of[old_child] = 0;
        }
      }
      children_of[PN_UI_ROOT_ID] = {op.node};
      parent_of[op.node] = PN_UI_ROOT_ID;
      simulated_root_child = op.node;
    } else if (op.opcode == 4) {
      if (op.node == PN_UI_ROOT_ID) {
        return fail_tx(PN_E_INVALID_TRANSACTION, "root children must use SET_ROOT_CHILD");
      }
      std::unordered_set<PnNodeId> unique;
      for (PnNodeId child : op.children) {
        if (child == PN_UI_ROOT_ID || !alive.count(child) ||
            !unique.insert(child).second) {
          return fail_tx(PN_E_INVALID_TRANSACTION, "invalid child list");
        }
        size_t steps = 0;
        for (PnNodeId ancestor = op.node; ancestor != 0 && steps <= alive.size();
             ancestor = parent_of[ancestor], ++steps) {
          if (ancestor == child) {
            return fail_tx(PN_E_INVALID_TRANSACTION, "child list creates a cycle");
          }
        }
        if (steps > alive.size()) {
          return fail_tx(PN_E_INVALID_TRANSACTION, "invalid parent chain");
        }
      }
      std::vector<PnNodeId> old_children = children_of[op.node];
      for (PnNodeId child : op.children) detach_simulated(child);
      for (PnNodeId old_child : old_children) {
        if (!unique.count(old_child) && parent_of.count(old_child) &&
            parent_of[old_child] == op.node) {
          parent_of[old_child] = 0;
        }
      }
      children_of[op.node] = op.children;
      for (PnNodeId child : op.children) parent_of[child] = op.node;
    }
  }

  bool dirty_layout = false;
  bool scope_changed = false;
  std::vector<PnNodeId> scroll_updates;
  PnNodeId prev_hover = hovered_;
  PnNodeId prev_pressed = pressed_;
  for (const Operation& op : operations) {
    if (op.opcode == 1) {
      Node node;
      node.id = op.node;
      node.kind = op.kind;
      nodes_.emplace(node.id, std::move(node));
    } else if (op.opcode == 2) {
      Node* node = find(op.node);
      if (!node) {
        return fail(error, PN_E_STALE_NODE, 0, "node disappeared during transaction");
      }
      scope_changed = true;
      Rect removed_bounds = node->bounds;
      PnNodeId parent_id = node->parent;
      std::vector<PnNodeId> ids;
      collect_subtree(op.node, &ids);
      std::unordered_set<PnNodeId> subtree(ids.begin(), ids.end());
      if (subtree.count(focused_)) set_focus(0);
      if (node->parent) {
        Node* parent = find(node->parent);
        if (parent) {
          parent->children.erase(
              std::remove(parent->children.begin(), parent->children.end(), op.node),
              parent->children.end());
        }
      }
      for (PnNodeId id : ids) {
        nodes_.erase(id);
        if (hovered_ == id) hovered_ = 0;
        if (pressed_ == id) pressed_ = 0;
        if (selecting_ == id) selecting_ = 0;
        if (bar_drag_node_ == id) bar_drag_node_ = 0;
        if (bar_hover_node_ == id) bar_hover_node_ = 0;
        if (slider_drag_node_ == id) slider_drag_node_ = 0;
        if (pointer_capture_node_ == id) pointer_capture_node_ = 0;
      }
      if (root_child_ == op.node) root_child_ = 0;
      dirty_layout = true;
      add_damage(removed_bounds);
      if (Node* parent = find(parent_id)) {
        mark_subtree_layout_dirty(*parent);
        add_damage(parent->bounds);
      }
    } else if (op.opcode == 3) {
      Node* root = find(PN_UI_ROOT_ID);
      Node* target = find(op.node);
      if (!root || !target) {
        return fail(error, PN_E_STALE_NODE, 0, "root child target missing");
      }
      if (target->parent && target->parent != PN_UI_ROOT_ID) {
        if (Node* old_parent = find(target->parent)) {
          old_parent->children.erase(
              std::remove(old_parent->children.begin(), old_parent->children.end(), op.node),
              old_parent->children.end());
        }
      }
      for (PnNodeId old_id : root->children) {
        if (old_id != op.node) {
          if (Node* old_child = find(old_id)) old_child->parent = 0;
        }
      }
      root->children = {op.node};
      root_child_ = op.node;
      target->parent = PN_UI_ROOT_ID;
      dirty_layout = true;
      mark_full_damage();
    } else if (op.opcode == 4) {
      Node* parent = find(op.node);
      if (!parent) {
        return fail(error, PN_E_STALE_NODE, 0, "child list parent missing");
      }
      std::vector<PnNodeId> old_children = parent->children;
      if (old_children == op.children) continue;
      for (PnNodeId old_child_id : old_children) {
        if (Node* old_child = find(old_child_id)) {
          if (old_child->parent == op.node) old_child->parent = 0;
        }
      }
      for (PnNodeId child_id : op.children) {
        Node* child = find(child_id);
        if (!child) {
          return fail(error, PN_E_STALE_NODE, 0, "child node missing during execution");
        }
        if (child->parent && child->parent != op.node) {
          if (Node* old_parent = find(child->parent)) {
            old_parent->children.erase(
                std::remove(old_parent->children.begin(), old_parent->children.end(), child_id),
                old_parent->children.end());
          }
        }
        child->parent = op.node;
      }
      parent->children = op.children;
      dirty_layout = true;
      scope_changed = true;
      mark_subtree_layout_dirty(*parent);
      add_damage(parent->bounds);
    } else if (op.opcode == 5) {
      Node* target = find(op.node);
      if (!target) return fail(error, PN_E_STALE_NODE, 0, "property target missing");
      const Value* current = property(*target, op.property);
      if (current && values_equal(*current, op.value)) continue;
      if (op.property == kPropFocusScope || op.property == kPropVisible) {
        scope_changed = true;
      }
      if (op.property == kPropItemCount || op.property == kPropItemExtent ||
          op.property == kPropItemGap) {
        target->virtual_start = -1;
        target->virtual_end = -1;
      }

      if (target->kind == kScroll &&
          (op.property == kPropScrollX || op.property == kPropScrollY) &&
          (op.value.type == PN_VALUE_FLOAT64 || op.value.type == PN_VALUE_INT32)) {
        float incoming = op.value.type == PN_VALUE_FLOAT64
                             ? static_cast<float>(op.value.number)
                             : static_cast<float>(op.value.int32_value);
        float current_offset = op.property == kPropScrollX ? target->scroll_x
                                                           : target->scroll_y;
        if (std::abs(static_cast<double>(current_offset) - incoming) < 0.001) continue;
        target->properties[op.property] = op.value;
        if (op.property == kPropScrollX) target->scroll_x = incoming;
        else target->scroll_y = incoming;
        scroll_updates.push_back(target->id);
        damage_node(*target);
        continue;
      }

      if (is_transitionable_prop_candidate(op.property)) {
        double duration_ms = number(*target, kPropTransition, 0.0);
        auto existing = target->transitions.find(op.property);
        if (duration_ms > 0.0 && current &&
            is_transitionable_value(op.property, *current, op.value)) {
          Value from_value = (existing != target->transitions.end() &&
                              existing->second.active)
                                 ? existing->second.current
                                 : *current;
          PropertyTransition& tr = target->transitions[op.property];
          double duration_ns =
              std::clamp(duration_ms, 1.0, 60000.0) * 1000000.0;
          tr.active = true;
          tr.pending_start = true;
          tr.from = from_value;
          tr.to = op.value;
          tr.current = from_value;
          tr.duration_ns = static_cast<uint64_t>(duration_ns);
        } else if (existing != target->transitions.end()) {
          existing->second.active = false;
        }
      }
      if (op.property == kPropText && target->kind == kTextInput) {
        if (op.value.type != PN_VALUE_STRING) continue;
        std::string old_text = text(*target);
        push_undo(*target);
        size_t next_caret = remap_text_position(old_text, op.value.string, target->caret);
        size_t next_anchor = remap_text_position(old_text, op.value.string, target->anchor);
        target->properties[op.property] = op.value;
        target->caret = next_caret;
        target->anchor = next_anchor;
        target->goal_x = -1.0f;
        target->caret_scroll_pending = true;
        target->composition.clear();
        target->composition_cursor = 0;
      } else {
        target->properties[op.property] = op.value;
      }
      if (op.property == kPropProgress && target->kind == kProgress) {
        float next_value = static_cast<float>(number(*target, kPropProgress, 0.0));
        if (!target->progress_seeded) {
          target->progress_display =
              next_value < 0.0f ? 0.0f : std::clamp(next_value, 0.0f, 1.0f);
          target->progress_from = target->progress_display;
          target->progress_target = next_value;
          target->progress_seeded = true;
          target->progress_anim_pending = false;
          target->progress_anim_active = false;
        } else {
          target->progress_from = target->progress_display;
          target->progress_target = next_value;
          target->progress_anim_pending = next_value >= 0.0f;
          target->progress_anim_active = false;
          if (next_value < 0.0f) target->progress_display = -1.0f;
        }
      }
      if (property_layout_affecting(op.property)) {
        dirty_layout = true;
        mark_subtree_layout_dirty(*target);
        damage_node(*target);
      } else if (!property_non_visual(op.property)) {
        damage_node(*target);
        if (op.property == kPropZIndex || op.property == kPropEnabled) {
          if (Node* parent = find(target->parent)) add_damage(parent->bounds);
        }
      }
    } else if (op.opcode == 6) {
      Node* target = find(op.node);
      if (!target) return fail(error, PN_E_STALE_NODE, 0, "property target missing");
      auto it = target->properties.find(op.property);
      if (it == target->properties.end()) continue;
      target->properties.erase(it);
      target->transitions.erase(op.property);
      if (op.property == kPropProgress && target->kind == kProgress) {
        target->progress_seeded = false;
        target->progress_anim_pending = false;
        target->progress_anim_active = false;
        target->progress_display = 0.0f;
      }
      if (op.property == kPropFocusScope || op.property == kPropVisible) {
        scope_changed = true;
      }
      if (op.property == kPropItemCount || op.property == kPropItemExtent ||
          op.property == kPropItemGap) {
        target->virtual_start = -1;
        target->virtual_end = -1;
      }
      if (target->kind == kScroll &&
          (op.property == kPropScrollX || op.property == kPropScrollY)) {
        if (op.property == kPropScrollX) target->scroll_x = 0.0f;
        else target->scroll_y = 0.0f;
        scroll_updates.push_back(target->id);
        damage_node(*target);
        continue;
      }
      if (property_layout_affecting(op.property)) {
        dirty_layout = true;
        mark_subtree_layout_dirty(*target);
        damage_node(*target);
      } else if (!property_non_visual(op.property)) {
        damage_node(*target);
        if (op.property == kPropZIndex || op.property == kPropEnabled) {
          if (Node* parent = find(target->parent)) add_damage(parent->bounds);
        }
      }
    } else if (op.opcode == 7) {
      Node* target = find(op.node);
      if (!target) return fail(error, PN_E_STALE_NODE, 0, "event target missing");
      target->event_mask = op.mask;
    }
  }

  for (PnNodeId id : scroll_updates) {
    if (Node* scroll = find(id)) {
      arrange_scroll(*scroll, scroll->bounds);
      sync_fragment_bounds(*scroll);
      arrange_overlays(*scroll);
      update_virtual_window(*scroll);
      add_damage(scroll->bounds);
    }
  }
  sync_overlay_sequences();
  prune_interaction_state();
  if (scope_changed || focus_scope_ != 0 || !focus_scope_stack_.empty()) {
    sync_focus_scope();
  }
  if (hovered_ != prev_hover) {
    if (Node* old_node = find(prev_hover)) damage_node(*old_node);
    if (Node* new_node = find(hovered_)) damage_node(*new_node);
  }
  if (pressed_ != prev_pressed) {
    if (Node* old_node = find(prev_pressed)) damage_node(*old_node);
    if (Node* new_node = find(pressed_)) damage_node(*new_node);
  }
  if (dirty_layout) invalidate_layout();
  if (result) {
    result->struct_size = sizeof(PnUiUpdateResult);
    bool needs_frame = paint_dirty_ || layout_dirty_ || full_damage_ || !damage_.empty();
    result->change_flags = (needs_frame ? PN_FEEDBACK_NEEDS_FRAME : 0u) |
                           (events_.empty() ? 0u : PN_FEEDBACK_HAS_EVENTS);
    result->next_frame_ns = next_frame_delay_ns();
  }
  return PN_OK;
}

PnStatus Engine::resize(uint32_t width_px, uint32_t height_px, float scale,
                        PnUiError* error) {
  width_px_ = std::max(1u, width_px);
  height_px_ = std::max(1u, height_px);
  scale_ = scale > 0 ? scale : 1.0f;
  PnStatus status = renderer_->resize(width_px_, height_px_, scale_);
  if (status < 0) return fail(error, status, 0, "renderer resize failed");
  invalidate_layout();
  mark_full_damage();
  return PN_OK;
}

Size Engine::measure(Node& node, float available_width, float available_height) {
  if (!node.layout_subtree_dirty && node.measured_valid &&
      std::abs(node.measured_aw - available_width) < 0.01f &&
      std::abs(node.measured_ah - available_height) < 0.01f) {
    return node.measured;
  }
  Size desired;
  if (node.kind == kText || node.kind == kRichText) {
    TextOptions options = text_options_for(node);
    Insets pad = insets(node, kPropPadding);
    Length wl = length(node, kPropWidth);
    float text_max_width = available_width;
    if (wl.kind == 1 || wl.kind == 2) {
      text_max_width = resolve_length(wl, available_width, available_width);
    }
    text_max_width = std::max(1.0f, text_max_width - pad.left - pad.right);
    desired = renderer_->measure_text_layout(text(node), options, text_max_width);
    desired.width += pad.left + pad.right;
    desired.height += pad.top + pad.bottom;
  } else if (node.kind == kIcon) {
    float icon_size = static_cast<float>(number(node, kPropIconSize, 16));
    desired = Size{icon_size, icon_size};
  } else if (node.kind == kImage) {
    float icon_size = static_cast<float>(number(node, kPropIconSize, 64));
    desired = Size{icon_size, icon_size};
  } else if (node.kind == kProgress) {
    desired = Size{0.0f, 8.0f};
  } else if (node.kind == kButton || node.kind == kTextInput) {
    std::string content = node.kind == kTextInput && text(node).empty()
                              ? placeholder(node)
                              : text(node);
    TextOptions measure_options = node.kind == kTextInput
                                      ? text_options_for(node)
                                      : text_options_for(node, true);
    desired = renderer_->measure_text_layout(content, measure_options, available_width);
    if (node.kind == kButton) {
      desired.width += 32;
      desired.height = std::max(36.0f, desired.height + 16);
    } else if (node.kind == kTextInput) {
      if (boolean(node, kPropMultiline, false)) {
        measure_options.wrap = boolean(node, kPropTextWrap, true);
        float measure_w = std::max(40.0f, available_width - 16.0f);
        Size measured = renderer_->measure_text_layout(content, measure_options, measure_w);
        desired.width = std::max(180.0f, measured.width + 16.0f);
        desired.height = std::max(36.0f, measured.height + 16.0f);
      } else {
        desired.width = std::max(180.0f, desired.width + 32);
        desired.height = std::max(36.0f, desired.height + 16);
      }
    }
  } else if (node.kind == kScroll) {
    Insets padding = insets(node, kPropPadding);
    float inner_w = std::max(0.0f, available_width - padding.left - padding.right);
    float inner_h = std::max(0.0f, available_height - padding.top - padding.bottom);
    Size content = measure_scroll_content(node, inner_w, inner_h);
    desired.width = content.width + padding.left + padding.right;
    desired.height = content.height + padding.top + padding.bottom;
  } else {
    uint32_t direction = enumeration(node, kPropDirection, 0);
    bool horizontal = direction == 1 || direction == 3;
    Insets padding = insets(node, kPropPadding);
    float inner_width = std::max(0.0f, available_width - padding.left - padding.right);
    float inner_height = std::max(0.0f, available_height - padding.top - padding.bottom);
    float gap = static_cast<float>(number(node, kPropGap, 0));
    float main_content = 0;
    float cross_content = 0;
    std::vector<Node*> children;
    layout_children(node, &children);
    size_t count = 0;
    for (Node* child : children) {
      Size child_size = measure(*child, inner_width, inner_height);
      Insets margin = insets(*child, kPropMargin);
      float child_main = horizontal ? child_size.width : child_size.height;
      float child_cross = horizontal ? child_size.height : child_size.width;
      float main_margin = horizontal ? margin.left + margin.right : margin.top + margin.bottom;
      float cross_margin = horizontal ? margin.top + margin.bottom : margin.left + margin.right;
      main_content += child_main + main_margin;
      cross_content = std::max(cross_content, child_cross + cross_margin);
      ++count;
    }
    if (count > 1) main_content += gap * (count - 1);
    desired.width = horizontal ? main_content : cross_content;
    desired.height = horizontal ? cross_content : main_content;
    desired.width += padding.left + padding.right;
    desired.height += padding.top + padding.bottom;
  }
  float width = intrinsic_length(length(node, kPropWidth), available_width, desired.width);
  float height = intrinsic_length(length(node, kPropHeight), available_height, desired.height);
  node.measured.width = constrain_size(node, width, available_width, kPropMinWidth, kPropMaxWidth);
  node.measured.height = constrain_size(node, height, available_height, kPropMinHeight, kPropMaxHeight);
  node.measured_valid = true;
  node.measured_aw = available_width;
  node.measured_ah = available_height;
  return node.measured;
}

void Engine::arrange_child(Node& child, const Rect& bounds) {
  if (!child.layout_subtree_dirty && rect_equal(child.bounds, bounds)) return;
  arrange(child, bounds);
}

void Engine::arrange(Node& node, const Rect& bounds) {
  Rect old_bounds = node.bounds;
  bool moved = !rect_equal(old_bounds, bounds);
  bool subtree_dirty = node.layout_subtree_dirty;
  node.bounds = bounds;
  if (moved) {
    add_damage(old_bounds);
    add_damage(bounds);
  }
  if (node.kind == kScroll) {
    if (subtree_dirty || moved) {
      arrange_scroll(node, bounds);
      node.layout_subtree_dirty = false;
    }
    return;
  }
  if (node.kind != kColumn) {
    node.layout_subtree_dirty = false;
    return;
  }
  if (!subtree_dirty && !moved) return;
  uint32_t direction = enumeration(node, kPropDirection, 0);
  bool horizontal = direction == 1 || direction == 3;
  bool reverse = direction == 2 || direction == 3;
  Insets padding = insets(node, kPropPadding);
  Rect inner{bounds.x + padding.left, bounds.y + padding.top,
             std::max(0.0f, bounds.width - padding.left - padding.right),
             std::max(0.0f, bounds.height - padding.top - padding.bottom)};
  float inner_main = horizontal ? inner.width : inner.height;
  float inner_cross = horizontal ? inner.height : inner.width;
  float gap = static_cast<float>(number(node, kPropGap, 0));
  uint32_t align = enumeration(node, kPropAlign, kAlignStretch);
  uint32_t justify = enumeration(node, kPropJustify, kAlignStart);
  uint32_t wrap_mode = enumeration(node, kPropWrap, 0);

  std::vector<FlexItem> items;
  std::vector<Node*> children;
  layout_children(node, &children);
  for (Node* child : children) {
    Length main_length = length(*child, horizontal ? kPropWidth : kPropHeight);
    Length cross_length = length(*child, horizontal ? kPropHeight : kPropWidth);
    Length basis = length(*child, kPropFlexBasis);
    Insets margin = insets(*child, kPropMargin);
    FlexItem item;
    item.node = child;
    if (basis.kind == 1 || basis.kind == 2) {
      item.base_main = resolve_length(basis, inner_main, 0);
    } else if (basis.kind == 3) {
      item.base_main = 0;
    } else if (main_length.kind == 1 || main_length.kind == 2) {
      item.base_main = resolve_length(main_length, inner_main, 0);
    } else if (main_length.kind == 3) {
      item.base_main = 0;
    } else {
      item.base_main = horizontal ? child->measured.width : child->measured.height;
    }
    item.main = item.base_main;
    item.main = constrain_size(*child, item.main, inner_main,
                               horizontal ? kPropMinWidth : kPropMinHeight,
                               horizontal ? kPropMaxWidth : kPropMaxHeight);
    bool fill_item = basis.kind == 3 || (basis.kind == 0 && main_length.kind == 3);
    item.grow = static_cast<float>(number(*child, kPropFlexGrow, fill_item ? 1 : 0));
    item.shrink = static_cast<float>(number(*child, kPropFlexShrink, 1));

    float cross = horizontal ? child->measured.height : child->measured.width;
    if (cross_length.kind == 1 || cross_length.kind == 2) {
      cross = resolve_length(cross_length, inner_cross, cross);
    }
    item.cross = constrain_size(*child, cross, inner_cross,
                                horizontal ? kPropMinHeight : kPropMinWidth,
                                horizontal ? kPropMaxHeight : kPropMaxWidth);
    if (horizontal) {
      item.margin_start = reverse ? margin.right : margin.left;
      item.margin_end = reverse ? margin.left : margin.right;
      item.cross_margin_start = margin.top;
      item.cross_margin_end = margin.bottom;
    } else {
      item.margin_start = reverse ? margin.bottom : margin.top;
      item.margin_end = reverse ? margin.top : margin.bottom;
      item.cross_margin_start = margin.left;
      item.cross_margin_end = margin.right;
    }
    items.push_back(item);
  }

  std::vector<std::vector<FlexItem>> lines;
  if (!items.empty()) {
    if (wrap_mode == 0) {
      lines.push_back(items);
    } else {
      std::vector<FlexItem> current;
      float used = 0;
      for (const FlexItem& item : items) {
        float outer = item.base_main + item.margin_start + item.margin_end;
        float next = used + (current.empty() ? 0 : gap) + outer;
        if (!current.empty() && next > inner_main) {
          lines.push_back(current);
          current.clear();
          used = 0;
        }
        current.push_back(item);
        used += outer + (current.size() > 1 ? gap : 0);
      }
      if (!current.empty()) lines.push_back(current);
    }
  }

  uint32_t line_align_content = enumeration(node, kPropAlignContent, kAlignContentStretch);
  std::vector<float> line_crosses;
  std::vector<float> line_positions;
  for (auto& line : lines) {
    float fixed_outer = 0;
    for (const FlexItem& item : line) {
      fixed_outer += item.main + item.margin_start + item.margin_end;
    }
    float total_gap = line.size() > 1 ? gap * (line.size() - 1) : 0;
    std::vector<bool> frozen(line.size(), false);
    for (size_t pass = 0; pass <= line.size() + 1; ++pass) {
      float remaining = inner_main - fixed_outer - total_gap;
      fixed_outer = 0;
      for (const FlexItem& item : line) fixed_outer += item.main + item.margin_start + item.margin_end;
      remaining = inner_main - fixed_outer - total_gap;
      if (std::abs(remaining) < 0.001f) break;
      float weight_sum = 0;
      for (size_t index = 0; index < line.size(); ++index) {
        if (frozen[index]) continue;
        float weight = remaining > 0 ? line[index].grow
                                     : line[index].shrink * line[index].base_main;
        weight_sum += std::max(0.0f, weight);
      }
      if (weight_sum <= 0) break;
      bool changed = false;
      for (size_t index = 0; index < line.size(); ++index) {
        FlexItem& item = line[index];
        if (frozen[index]) continue;
        float weight = remaining > 0 ? item.grow : item.shrink * item.base_main;
        weight = std::max(0.0f, weight);
        if (weight == 0) {
          frozen[index] = true;
          continue;
        }
        float target = item.main + remaining * weight / weight_sum;
        float constrained = constrain_size(*item.node, target, inner_main,
                                           horizontal ? kPropMinWidth : kPropMinHeight,
                                           horizontal ? kPropMaxWidth : kPropMaxHeight);
        if (std::abs(constrained - item.main) > 0.001f) changed = true;
        if (std::abs(constrained - target) > 0.01f) frozen[index] = true;
        item.main = constrained;
      }
      if (!changed) break;
    }
    float natural_cross = 0;
    for (const FlexItem& item : line) {
      natural_cross = std::max(natural_cross,
                               item.cross + item.cross_margin_start + item.cross_margin_end);
    }
    line_crosses.push_back(natural_cross);
  }

  float cross_gap = lines.size() > 1 ? gap * (lines.size() - 1) : 0;
  if (lines.size() == 1) {
    line_crosses[0] = inner_cross;
    line_positions.push_back(0);
  } else if (!lines.empty()) {
    float natural_total = cross_gap;
    for (float cross : line_crosses) natural_total += cross;
    float free_cross = inner_cross - natural_total;
    float line_start = 0;
    float extra_between = 0;
    if (line_align_content == kAlignContentStretch && free_cross > 0) {
      float addition = free_cross / lines.size();
      for (float& cross : line_crosses) cross += addition;
    } else {
      justify_spacing(line_align_content, free_cross, lines.size(), &line_start, &extra_between);
    }
    float cursor = line_start;
    for (float cross : line_crosses) {
      line_positions.push_back(cursor);
      cursor += cross + cross_gap + extra_between;
    }
  }

  if (!horizontal && !lines.empty()) {
    auto subtree_has_wrap_text = [&](auto&& self, const Node& n) -> bool {
      if ((n.kind == kText || n.kind == kRichText) &&
          boolean(n, kPropTextWrap, false)) return true;
      for (PnNodeId child_id : n.children) {
        if (Node* child = find(child_id)) {
          if (self(self, *child)) return true;
        }
      }
      return false;
    };
    bool adjusted_main = false;
    for (size_t line_index = 0; line_index < lines.size(); ++line_index) {
      auto& line = lines[line_index];
      float line_cross = line_crosses[line_index];
      for (FlexItem& item : line) {
        if (length(*item.node, kPropHeight).kind != 0 ||
            !subtree_has_wrap_text(subtree_has_wrap_text, *item.node)) continue;
        Length cross_length = length(*item.node, kPropWidth);
        uint32_t self_align = enumeration(*item.node, kPropAlignSelf, kAlignAuto);
        uint32_t eff_align = self_align == kAlignAuto ? align : self_align;
        float cross_w = item.cross;
        if (eff_align == kAlignStretch && (cross_length.kind == 0 || cross_length.kind == 3)) {
          cross_w = constrain_size(*item.node,
                                   line_cross - item.cross_margin_start - item.cross_margin_end,
                                   inner_cross, kPropMinWidth, kPropMaxWidth);
        } else if (cross_length.kind == 3) {
          cross_w = constrain_size(*item.node,
                                   inner_cross - item.cross_margin_start - item.cross_margin_end,
                                   inner_cross, kPropMinWidth, kPropMaxWidth);
        }
        Size remeasured = measure(*item.node, std::max(1.0f, cross_w), inner_main);
        float new_main = constrain_size(*item.node, remeasured.height, inner_main,
                                        kPropMinHeight, kPropMaxHeight);
        if (std::abs(new_main - item.main) > 0.01f) {
          item.main = new_main;
          adjusted_main = true;
        }
      }
    }
    if (adjusted_main && length(node, kPropHeight).kind == 0) {
      float total_main = 0;
      for (size_t line_index = 0; line_index < lines.size(); ++line_index) {
        const auto& line = lines[line_index];
        float line_main = line.size() > 1 ? gap * (line.size() - 1) : 0;
        for (const FlexItem& item : line) {
          line_main += item.main + item.margin_start + item.margin_end;
        }
        total_main += line_main;
      }
      if (lines.size() > 1) total_main += (lines.size() - 1) * gap;
      float corrected_h = total_main + padding.top + padding.bottom;
      if (std::abs(corrected_h - node.bounds.height) > 0.01f) {
        add_damage(node.bounds);
        node.bounds.height = std::max(0.0f, corrected_h);
        add_damage(node.bounds);
        node.measured.height = node.bounds.height;
      }
    }
  }

  for (size_t line_index = 0; line_index < lines.size(); ++line_index) {
    auto& line = lines[line_index];
    float outer_total = 0;
    for (const FlexItem& item : line) {
      outer_total += item.main + item.margin_start + item.margin_end;
    }
    float main_gap = line.size() > 1 ? gap * (line.size() - 1) : 0;
    float free_main = inner_main - outer_total - main_gap;
    float start = 0;
    float extra_between = 0;
    justify_spacing(justify, free_main, line.size(), &start, &extra_between);
    float cursor = start;
    for (FlexItem& item : line) {
      float outer = item.main + item.margin_start + item.margin_end;
      float physical_outer = reverse ? inner_main - (cursor + outer) : cursor;
      float main_offset = physical_outer + (reverse ? item.margin_end : item.margin_start);
      float line_cross = line_crosses[line_index];
      float cross_offset = line_positions[line_index];
      float cross_pos = item.cross_margin_start;
      float cross_size = item.cross;
      uint32_t self_align = enumeration(*item.node, kPropAlignSelf, kAlignAuto);
      uint32_t effective_align = self_align == kAlignAuto ? align : self_align;
      Length cross_length = length(*item.node, horizontal ? kPropHeight : kPropWidth);
      bool can_stretch = cross_length.kind == 0 || cross_length.kind == 3;
      if (effective_align == kAlignStretch && can_stretch) {
        cross_size = constrain_size(*item.node,
                                    line_cross - item.cross_margin_start - item.cross_margin_end,
                                    inner_cross,
                                    horizontal ? kPropMinHeight : kPropMinWidth,
                                    horizontal ? kPropMaxHeight : kPropMaxWidth);
        cross_pos = item.cross_margin_start;
      } else if (cross_length.kind == 3) {
        cross_size = constrain_size(*item.node,
                                    inner_cross - item.cross_margin_start - item.cross_margin_end,
                                    inner_cross,
                                    horizontal ? kPropMinHeight : kPropMinWidth,
                                    horizontal ? kPropMaxHeight : kPropMaxWidth);
      } else if (effective_align == kAlignCenter) {
        cross_pos = (line_cross - cross_size) / 2.0f;
      } else if (effective_align == kAlignEnd) {
        cross_pos = line_cross - cross_size - item.cross_margin_end;
      }
      cross_offset += cross_pos;
      if (wrap_mode == 2) {
        cross_offset = inner_cross - cross_offset - cross_size;
      }
      float x = horizontal ? inner.x + main_offset : inner.x + cross_offset;
      float y = horizontal ? inner.y + cross_offset : inner.y + main_offset;
      float width = horizontal ? item.main : cross_size;
      float height = horizontal ? cross_size : item.main;
      if ((item.node->kind == kText || item.node->kind == kRichText) &&
          boolean(*item.node, kPropTextWrap, false) &&
          length(*item.node, kPropHeight).kind == 0) {
        Size ts = renderer_->measure_text_layout(text(*item.node),
                                                 text_options_for(*item.node), width);
        height = ts.height;
        if (!horizontal) {
          item.main = height;
          outer = item.main + item.margin_start + item.margin_end;
          main_offset = (reverse ? inner_main - (cursor + outer) : cursor) +
                        (reverse ? item.margin_end : item.margin_start);
        }
      }
      arrange_child(*item.node, Rect{x, y, width, height});
      cursor += outer + gap + extra_between;
    }
  }
  node.layout_subtree_dirty = false;
}

void Engine::layout() {
  if (!layout_dirty_) return;
  Node* root = find(PN_UI_ROOT_ID);
  float width = width_px_ / scale_;
  float height = height_px_ / scale_;
  measure(*root, width, height);
  arrange(*root, Rect{0, 0, width, height});
  sync_fragment_bounds(*root);
  arrange_overlays(*root);
  sync_fragment_bounds(*root);
  update_virtual_windows(*root);
  layout_dirty_ = false;
}

void Engine::arrange_overlays(Node& node) {
  float screen_w = width_px_ / scale_;
  float screen_h = height_px_ / scale_;
  for (PnNodeId child_id : node.children) {
    Node* child = find(child_id);
    if (!child || !boolean(*child, kPropVisible, true)) continue;
    if (boolean(*child, kPropOverlay, false)) {
      measure(*child, screen_w, screen_h);
      float x = static_cast<float>(number(*child, kPropX, 0));
      float y = static_cast<float>(number(*child, kPropY, 0));
      float w = resolve_length(length(*child, kPropWidth), screen_w, child->measured.width);
      float h = resolve_length(length(*child, kPropHeight), screen_h, child->measured.height);
      if (w <= 0) w = child->measured.width;
      if (h <= 0) h = child->measured.height;

      PnNodeId anchor_id = static_cast<PnNodeId>(
          std::max(0.0, number(*child, kPropAnchor, 0.0)));
      Node* anchor = anchor_id ? find(anchor_id) : nullptr;
      bool anchor_visible = anchor != nullptr;
      if (anchor) {
        const Node* cur = anchor;
        size_t steps = 0;
        while (cur && steps <= nodes_.size()) {
          if (!boolean(*cur, kPropVisible, true)) {
            anchor_visible = false;
            break;
          }
          if (!cur->parent || cur->parent == cur->id) break;
          cur = find(cur->parent);
          ++steps;
        }
      }
      if (anchor && anchor_visible) {
        uint32_t placement = static_cast<uint32_t>(
            std::max(0.0, number(*child, kPropPlacement, 0.0)));
        uint32_t align = static_cast<uint32_t>(
            std::max(0.0, number(*child, kPropPlacementAlign, 0.0)));
        float offset = static_cast<float>(number(*child, kPropPlacementOffset, 4.0));
        const Rect& a = anchor->bounds;

        auto cross_pos = [&](float a_start, float a_size, float size) {
          if (align == 1) return a_start + (a_size - size) * 0.5f;
          if (align == 2) return a_start + a_size - size;
          return a_start;
        };
        if (placement == 0) {
          x = cross_pos(a.x, a.width, w);
          y = a.y + a.height + offset;
          if (y + h > screen_h - 4.0f && a.y - h - offset >= 4.0f) {
            y = a.y - h - offset;
          }
        } else if (placement == 1) {
          x = cross_pos(a.x, a.width, w);
          y = a.y - h - offset;
          if (y < 4.0f && a.y + a.height + h + offset <= screen_h - 4.0f) {
            y = a.y + a.height + offset;
          }
        } else if (placement == 2) {
          x = a.x - w - offset;
          y = cross_pos(a.y, a.height, h);
          if (x < 4.0f && a.x + a.width + w + offset <= screen_w - 4.0f) {
            x = a.x + a.width + offset;
          }
        } else {
          x = a.x + a.width + offset;
          y = cross_pos(a.y, a.height, h);
          if (x + w > screen_w - 4.0f && a.x - w - offset >= 4.0f) {
            x = a.x - w - offset;
          }
        }
        x = std::clamp(x, 0.0f, std::max(0.0f, screen_w - w));
        y = std::clamp(y, 0.0f, std::max(0.0f, screen_h - h));
        arrange_child(*child, Rect{x, y, w, h});
      } else {
        // Non-anchored overlays are positioned in window client coordinates.
        arrange_child(*child, Rect{x, y, w, h});
      }
    }
    arrange_overlays(*child);
  }
}

void Engine::collect_overlay_roots(Node& node, std::vector<Node*>* out) {
  if (!boolean(node, kPropVisible, true)) return;
  if (node.id != PN_UI_ROOT_ID && boolean(node, kPropOverlay, false)) {
    out->push_back(&node);
  }
  for (PnNodeId child_id : node.children) {
    if (Node* child = find(child_id)) collect_overlay_roots(*child, out);
  }
}

void Engine::sync_overlay_sequences() {
  std::unordered_set<PnNodeId> current_active;
  std::vector<PnNodeId> visible_order;
  std::function<void(Node&)> walk = [&](Node& node) {
    if (!boolean(node, kPropVisible, true)) return;
    if (node.id != PN_UI_ROOT_ID &&
        (boolean(node, kPropOverlay, false) ||
         boolean(node, kPropFocusScope, false))) {
      visible_order.push_back(node.id);
      current_active.insert(node.id);
    }
    for (PnNodeId child_id : node.children) {
      if (Node* child = find(child_id)) walk(*child);
    }
  };
  if (Node* root = find(PN_UI_ROOT_ID)) walk(*root);
  for (PnNodeId id : visible_order) {
    Node* node = find(id);
    if (!node) continue;
    if (!active_overlay_ids_.count(id) || node->overlay_seq == 0) {
      node->overlay_seq = next_overlay_seq_++;
    }
  }
  active_overlay_ids_.swap(current_active);
}

std::vector<Node*> Engine::ordered_overlays() {
  sync_overlay_sequences();
  std::vector<Node*> overlays;
  if (Node* tree_root = find(PN_UI_ROOT_ID)) {
    collect_overlay_roots(*tree_root, &overlays);
  }
  std::stable_sort(overlays.begin(), overlays.end(), [](const Node* a, const Node* b) {
    int za = static_cast<int>(number(*a, kPropZIndex, 0));
    int zb = static_cast<int>(number(*b, kPropZIndex, 0));
    if (za != zb) return za < zb;
    return a->overlay_seq < b->overlay_seq;
  });
  return overlays;
}

std::vector<Node*> Engine::ordered_children(Node& node, bool descending) {
  std::vector<Node*> result;
  for (PnNodeId child_id : node.children) {
    if (Node* child = find(child_id)) result.push_back(child);
  }
  std::stable_sort(result.begin(), result.end(), [](const Node* a, const Node* b) {
    int za = static_cast<int>(number(*a, kPropZIndex, 0));
    int zb = static_cast<int>(number(*b, kPropZIndex, 0));
    return za < zb;
  });
  if (descending) std::reverse(result.begin(), result.end());
  return result;
}

void Engine::layout_children(Node& parent, std::vector<Node*>* out) {
  for (PnNodeId id : parent.children) {
    Node* child = find(id);
    if (!child || !boolean(*child, kPropVisible, true)) continue;
    if (boolean(*child, kPropOverlay, false)) continue;
    if (child->kind == kFragment) layout_children(*child, out);
    else out->push_back(child);
  }
}

void Engine::sync_fragment_bounds(Node& node) {
  for (PnNodeId child_id : node.children) {
    if (Node* child = find(child_id)) sync_fragment_bounds(*child);
  }
  if (node.kind != kFragment) return;
  bool any = false;
  float min_x = node.bounds.x, min_y = node.bounds.y;
  float max_x = min_x, max_y = min_y;
  for (PnNodeId child_id : node.children) {
    Node* child = find(child_id);
    if (!child || !boolean(*child, kPropVisible, true)) continue;
    const Rect& b = child->bounds;
    if (!any) {
      min_x = b.x;
      min_y = b.y;
      max_x = b.x + b.width;
      max_y = b.y + b.height;
      any = true;
    } else {
      min_x = std::min(min_x, b.x);
      min_y = std::min(min_y, b.y);
      max_x = std::max(max_x, b.x + b.width);
      max_y = std::max(max_y, b.y + b.height);
    }
  }
  if (any) {
    node.bounds = Rect{min_x, min_y, std::max(0.0f, max_x - min_x),
                      std::max(0.0f, max_y - min_y)};
  } else {
    node.bounds.width = 0;
    node.bounds.height = 0;
  }
}

bool Engine::is_virtual_scroll(const Node& node) const {
  return node.kind == kScroll && number(node, kPropItemExtent, 0.0) > 0.0;
}

Size Engine::measure_scroll_content(Node& node, float viewport_w, float viewport_h) {
  uint32_t axis = enumeration(node, kPropScrollAxis, 0);
  bool horizontal = axis == 1;
  float child_aw = axis == 0 ? viewport_w : 1000000.0f;
  float child_ah = axis == 1 ? viewport_h : 1000000.0f;
  if (is_virtual_scroll(node)) {
    float extent = static_cast<float>(number(node, kPropItemExtent, 0.0));
    int count = std::max(0, static_cast<int>(number(node, kPropItemCount, 0.0)));
    float item_gap = static_cast<float>(number(node, kPropItemGap, 0.0));
    std::vector<Node*> children;
    layout_children(node, &children);
    float cross = 0.0f;
    for (Node* child : children) {
      Size s = measure(*child, child_aw, child_ah);
      Insets m = insets(*child, kPropMargin);
      cross = std::max(cross, horizontal ? s.height + m.top + m.bottom
                                        : s.width + m.left + m.right);
    }
    float total_main = count > 0 ? count * extent + (count - 1) * item_gap : 0.0f;
    return horizontal ? Size{total_main, cross} : Size{cross, total_main};
  }
  float total_w = 0, total_h = 0;
  std::vector<Node*> children;
  layout_children(node, &children);
  for (Node* child : children) {
    Size s = measure(*child, child_aw, child_ah);
    Insets m = insets(*child, kPropMargin);
    if (horizontal) {
      total_w += s.width + m.left + m.right;
      total_h = std::max(total_h, s.height + m.top + m.bottom);
    } else {
      total_w = std::max(total_w, s.width + m.left + m.right);
      total_h += s.height + m.top + m.bottom;
    }
  }
  return Size{total_w, total_h};
}

void Engine::arrange_scroll(Node& node, const Rect& bounds) {
  float prev_x = node.scroll_x, prev_y = node.scroll_y;
  node.bounds = bounds;
  uint32_t axis = enumeration(node, kPropScrollAxis, 0);
  bool horizontal = axis == 1;
  Insets padding = insets(node, kPropPadding);
  Rect inner{bounds.x + padding.left, bounds.y + padding.top,
             std::max(0.0f, bounds.width - padding.left - padding.right),
             std::max(0.0f, bounds.height - padding.top - padding.bottom)};

  struct Placed {
    Node* node;
    float x, y, w, h;
  };
  std::vector<Placed> placed;
  float content_w = 0, content_h = 0, cursor = 0;
  std::vector<Node*> children;
  layout_children(node, &children);
  if (is_virtual_scroll(node)) {
    float extent = static_cast<float>(number(node, kPropItemExtent, 0.0));
    int count = std::max(0, static_cast<int>(number(node, kPropItemCount, 0.0)));
    float item_gap = std::max(0.0f, static_cast<float>(number(node, kPropItemGap, 0.0)));
    float stride = extent + item_gap;
    for (Node* child : children) {
      int index = static_cast<int>(number(*child, kPropItemIndex, -1.0));
      if (index < 0 || index >= count) continue;
      Length wl = length(*child, kPropWidth);
      Insets m = insets(*child, kPropMargin);
      if (horizontal) {
        float h = child->measured.height;
        Length hl = length(*child, kPropHeight);
        if (hl.kind == 0 || hl.kind == 3) {
          h = constrain_size(*child, inner.height - m.top - m.bottom, inner.height,
                             kPropMinHeight, kPropMaxHeight);
        }
        content_w = count > 0 ? count * stride - item_gap : 0.0f;
        content_h = std::max(content_h, h + m.top + m.bottom);
        placed.push_back(Placed{child, inner.x + index * stride + m.left, inner.y + m.top,
                               extent - m.left - m.right, h});
      } else {
        float w = child->measured.width;
        if (axis != 2 && (wl.kind == 0 || wl.kind == 3)) {
          w = constrain_size(*child, inner.width - m.left - m.right, inner.width,
                             kPropMinWidth, kPropMaxWidth);
        }
        content_w = std::max(content_w, w + m.left + m.right);
        content_h = count > 0 ? count * stride - item_gap : 0.0f;
        placed.push_back(Placed{child, inner.x + m.left,
                               inner.y + index * stride + m.top, w,
                               std::max(0.0f, extent - m.top - m.bottom)});
      }
    }
    node.content_size = Size{content_w, content_h};
    float max_sx = std::max(0.0f, content_w - inner.width);
    float max_sy = std::max(0.0f, content_h - inner.height);
    node.scroll_x = std::clamp(node.scroll_x, 0.0f, max_sx);
    node.scroll_y = std::clamp(node.scroll_y, 0.0f, max_sy);
    for (const Placed& item : placed) {
      arrange_child(*item.node,
                    Rect{item.x - node.scroll_x, item.y - node.scroll_y, item.w, item.h});
    }
    if (prev_x != node.scroll_x || prev_y != node.scroll_y) emit_scroll(node);
    return;
  }
  for (Node* child : children) {
    Length wl = length(*child, kPropWidth);
    Length hl = length(*child, kPropHeight);
    float w = child->measured.width, h = child->measured.height;
    Insets m = insets(*child, kPropMargin);
    if (horizontal) {
      if (hl.kind == 0 || hl.kind == 3) {
        h = constrain_size(*child, inner.height - m.top - m.bottom, inner.height,
                           kPropMinHeight, kPropMaxHeight);
      }
      content_w += w + m.left + m.right;
      content_h = std::max(content_h, h + m.top + m.bottom);
      placed.push_back(Placed{child, inner.x + m.left + cursor, inner.y + m.top, w, h});
      cursor += w + m.left + m.right;
    } else {
      if (axis != 2 && (wl.kind == 0 || wl.kind == 3)) {
        w = constrain_size(*child, inner.width - m.left - m.right, inner.width,
                           kPropMinWidth, kPropMaxWidth);
      }
      content_w = std::max(content_w, w + m.left + m.right);
      content_h += h + m.top + m.bottom;
      placed.push_back(Placed{child, inner.x + m.left, inner.y + m.top + cursor, w, h});
      cursor += h + m.top + m.bottom;
    }
  }

  node.content_size = Size{content_w, content_h};
  float max_sx = std::max(0.0f, content_w - inner.width);
  float max_sy = std::max(0.0f, content_h - inner.height);
  node.scroll_x = std::clamp(node.scroll_x, 0.0f, max_sx);
  node.scroll_y = std::clamp(node.scroll_y, 0.0f, max_sy);

  for (const Placed& item : placed) {
    arrange_child(*item.node, Rect{item.x - node.scroll_x, item.y - node.scroll_y, item.w, item.h});
  }
  if (prev_x != node.scroll_x || prev_y != node.scroll_y) emit_scroll(node);
}

void Engine::update_virtual_window(Node& node) {
  if (!is_virtual_scroll(node)) return;
  Insets padding = insets(node, kPropPadding);
  float inner_h = std::max(0.0f, node.bounds.height - padding.top - padding.bottom);
  float extent = static_cast<float>(number(node, kPropItemExtent, 0.0));
  float item_gap = std::max(0.0f, static_cast<float>(number(node, kPropItemGap, 0.0)));
  float stride = std::max(1.0f, extent + item_gap);
  int count = std::max(0, static_cast<int>(number(node, kPropItemCount, 0.0)));
  int overscan = std::max(0, static_cast<int>(number(node, kPropOverscan, 3.0)));
  if (count <= 0) {
    if (node.virtual_start != 0 || node.virtual_end != 0) {
      node.virtual_start = 0;
      node.virtual_end = 0;
      EventData ev = simple_event(PN_EVENT_VIRTUAL_RANGE, node.id, ++event_sequence_, 0);
      ev.value.type = PN_VALUE_INT32;
      ev.value.int32_value = 0;
      events_.push_back(ev);
    }
    return;
  }
  int first = std::max(0, std::min(count - 1, static_cast<int>(std::floor(node.scroll_y / stride))));
  int last = std::min(count, static_cast<int>(
                                 std::ceil((node.scroll_y + inner_h) / stride)));
  int start = std::max(0, first - overscan);
  int end = std::min(count, std::max(first, last) + overscan);
  if (start != node.virtual_start || end != node.virtual_end) {
    node.virtual_start = start;
    node.virtual_end = end;
    EventData ev = simple_event(PN_EVENT_VIRTUAL_RANGE, node.id, ++event_sequence_,
                                static_cast<uint32_t>(start));
    ev.value.type = PN_VALUE_INT32;
    ev.value.int32_value = end;
    events_.push_back(ev);
  }
}

void Engine::update_virtual_windows(Node& node) {
  update_virtual_window(node);
  for (PnNodeId child_id : node.children) {
    if (Node* child = find(child_id)) update_virtual_windows(*child);
  }
}

void Engine::emit_scroll(Node& node) {
  if (!(node.event_mask & kEventScroll)) return;
  events_.push_back(scroll_event(node, ++event_sequence_));
}

bool Engine::set_scroll_offset(Node& node, float x, float y, PnUiFeedback* feedback) {
  Insets padding = insets(node, kPropPadding);
  float inner_w = std::max(0.0f, node.bounds.width - padding.left - padding.right);
  float inner_h = std::max(0.0f, node.bounds.height - padding.top - padding.bottom);
  float max_sx = std::max(0.0f, node.content_size.width - inner_w);
  float max_sy = std::max(0.0f, node.content_size.height - inner_h);
  float next_x = std::clamp(x, 0.0f, max_sx);
  float next_y = std::clamp(y, 0.0f, max_sy);
  if (std::abs(next_x - node.scroll_x) < 0.01f &&
      std::abs(next_y - node.scroll_y) < 0.01f) {
    return false;
  }
  node.scroll_x = next_x;
  node.scroll_y = next_y;
  arrange_scroll(node, node.bounds);
  sync_fragment_bounds(node);
  arrange_overlays(node);
  update_virtual_window(node);
  emit_scroll(node);
  damage_node(node);
  if (feedback) feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
  return true;
}

bool Engine::scrollbar_parts(const Node& node, const Rect& inner, Rect* v_thumb,
                             Rect* h_thumb) const {
  if (!boolean(node, kPropShowScrollbar, true)) return false;
  bool any = false;
  if (v_thumb) *v_thumb = Rect{};
  if (h_thumb) *h_thumb = Rect{};
  if (node.content_size.height > inner.height + 1.0f && inner.height > 8.0f) {
    float max_s = std::max(0.0f, node.content_size.height - inner.height);
    float thumb_h =
        std::min(inner.height, std::max(24.0f, inner.height * inner.height / node.content_size.height));
    float frac = max_s > 0.0f ? std::clamp(node.scroll_y / max_s, 0.0f, 1.0f) : 0.0f;
    float thick = (node.drag_vbar || node.hover_vbar) ? 7.0f : 4.0f;
    if (v_thumb) {
      *v_thumb = Rect{inner.x + inner.width - thick - 2.0f,
                      inner.y + (inner.height - thumb_h) * frac, thick, thumb_h};
    }
    any = true;
  }
  if (node.content_size.width > inner.width + 1.0f && inner.width > 8.0f) {
    float max_s = std::max(0.0f, node.content_size.width - inner.width);
    float thumb_w =
        std::min(inner.width, std::max(24.0f, inner.width * inner.width / node.content_size.width));
    float frac = max_s > 0.0f ? std::clamp(node.scroll_x / max_s, 0.0f, 1.0f) : 0.0f;
    float thick = (node.drag_hbar || node.hover_hbar) ? 7.0f : 4.0f;
    if (h_thumb) {
      *h_thumb = Rect{inner.x + (inner.width - thumb_w) * frac,
                      inner.y + inner.height - thick - 2.0f, thumb_w, thick};
    }
    any = true;
  }
  return any;
}

void Engine::paint_scrollbars(Node& node, const Rect& inner) {
  Rect v_thumb, h_thumb;
  if (!scrollbar_parts(node, inner, &v_thumb, &h_thumb)) return;
  Color normal = theme_.scrollbar_thumb;
  Color active = theme_.scrollbar_thumb_active;
  normal.a *= paint_opacity_;
  active.a *= paint_opacity_;
  if (v_thumb.height > 0) {
    renderer_->fill_rect(v_thumb, (node.drag_vbar || node.hover_vbar) ? active : normal,
                         v_thumb.width / 2.0f);
  }
  if (h_thumb.width > 0) {
    renderer_->fill_rect(h_thumb, (node.drag_hbar || node.hover_hbar) ? active : normal,
                         h_thumb.height / 2.0f);
  }
}

void Engine::update_bar_hover(float x, float y) {
  Node* root_node = find(root_child_);
  if (!root_node) return;
  Rect bounds{0, 0, width_px_ / scale_, height_px_ / scale_};
  bool vertical = true;
  Node* hover_bar =
      scrollbar_hit(*root_node, x, y, bounds, &vertical, nullptr, nullptr);
  bool changed = bar_hover_node_ != (hover_bar ? hover_bar->id : 0);
  if (Node* prev = find(bar_hover_node_)) {
    if (prev->hover_vbar || prev->hover_hbar) {
      if (!hover_bar || prev->id != hover_bar->id) {
        prev->hover_vbar = false;
        prev->hover_hbar = false;
        changed = true;
      }
    }
  }
  if (hover_bar) {
    bool v = vertical, h = !vertical;
    if (hover_bar->hover_vbar != v || hover_bar->hover_hbar != h) changed = true;
    hover_bar->hover_vbar = v;
    hover_bar->hover_hbar = h;
  } else if (Node* prev = find(bar_hover_node_)) {
    prev->hover_vbar = false;
    prev->hover_hbar = false;
  }
  PnNodeId previous_bar = bar_hover_node_;
  bar_hover_node_ = hover_bar ? hover_bar->id : 0;
  if (changed) {
    paint_dirty_ = true;
    if (Node* prev = find(previous_bar)) damage_node(*prev);
    if (Node* cur = find(bar_hover_node_)) damage_node(*cur);
  }
}

Node* Engine::scrollbar_hit(Node& node, float x, float y, const Rect& clip,
                            bool* vertical, Rect* out_thumb, Rect* out_inner,
                            bool include_overlays) {
  if (!boolean(node, kPropVisible, true)) return nullptr;
  Insets node_padding = insets(node, kPropPadding);
  Rect scroll_inner{
      node.bounds.x + node_padding.left, node.bounds.y + node_padding.top,
      std::max(0.0f, node.bounds.width - node_padding.left - node_padding.right),
      std::max(0.0f, node.bounds.height - node_padding.top - node_padding.bottom)};
  Rect visible = intersect_rect(
      clip, node.kind == kScroll ? scroll_inner : node.bounds);
  if (visible.width <= 0 || visible.height <= 0 || !contains(visible, x, y)) return nullptr;
  const Rect& child_clip = node.kind == kScroll ? visible : clip;
  (void)include_overlays;
  for (Node* child : ordered_children(node, true)) {
    if (boolean(*child, kPropOverlay, false)) continue;
    if (Node* hit = scrollbar_hit(*child, x, y, child_clip, vertical, out_thumb,
                                  out_inner, include_overlays)) {
      return hit;
    }
  }
  if (node.kind != kScroll || !is_enabled(&node)) return nullptr;
  const Rect& inner = scroll_inner;
  Rect v_thumb, h_thumb;
  scrollbar_parts(node, inner, &v_thumb, &h_thumb);
  Rect v_zone{inner.x + inner.width - 14.0f, inner.y, 14.0f, inner.height};
  Rect h_zone{inner.x, inner.y + inner.height - 14.0f, inner.width, 14.0f};
  if (v_thumb.height > 0 && contains(v_zone, x, y)) {
    if (vertical) *vertical = true;
    if (out_thumb) *out_thumb = v_thumb;
    if (out_inner) *out_inner = inner;
    return &node;
  }
  if (h_thumb.width > 0 && contains(h_zone, x, y)) {
    if (vertical) *vertical = false;
    if (out_thumb) *out_thumb = h_thumb;
    if (out_inner) *out_inner = inner;
    return &node;
  }
  return nullptr;
}

bool Engine::scroll_wheel(Node& node, float x, float y, const Rect& clip, float dx,
                          float dy, bool include_overlays) {
  if (!boolean(node, kPropVisible, true)) return false;
  Insets padding = insets(node, kPropPadding);
  Rect scroll_inner{
      node.bounds.x + padding.left, node.bounds.y + padding.top,
      std::max(0.0f, node.bounds.width - padding.left - padding.right),
      std::max(0.0f, node.bounds.height - padding.top - padding.bottom)};
  Rect visible = intersect_rect(
      clip, node.kind == kScroll ? scroll_inner : node.bounds);
  if (visible.width <= 0 || visible.height <= 0 || !contains(visible, x, y)) return false;
  const Rect& child_clip = node.kind == kScroll ? visible : clip;
  (void)include_overlays;
  for (Node* child : ordered_children(node, true)) {
    if (boolean(*child, kPropOverlay, false)) continue;
    if (scroll_wheel(*child, x, y, child_clip, dx, dy, include_overlays)) return true;
  }
  if (node.kind != kScroll) return false;

  uint32_t axis = enumeration(node, kPropScrollAxis, 0);
  float vw = std::max(1.0f, scroll_inner.width);
  float vh = std::max(1.0f, scroll_inner.height);
  float use_dx = (axis == 1 || axis == 2) ? dx : 0.0f;
  float use_dy = (axis == 0 || axis == 2) ? dy : 0.0f;
  if (axis == 1 && use_dx == 0.0f) use_dx = dy;

  float max_sx = std::max(0.0f, node.content_size.width - vw);
  float max_sy = std::max(0.0f, node.content_size.height - vh);
  float next_x = std::clamp(node.scroll_x + use_dx, 0.0f, max_sx);
  float next_y = std::clamp(node.scroll_y + use_dy, 0.0f, max_sy);
  return set_scroll_offset(node, next_x, next_y);
}

void Engine::paint_icon(const Node& node) {
  bool use_hover = paint_hover_ && property(node, kPropHoverColor) != nullptr;
  Color icon_color = color(node, use_hover ? kPropHoverColor : kPropColor, theme_.text_primary);
  icon_color.a *= paint_opacity_;
  const Rect& r = node.bounds;
  float size = std::min(r.width, r.height);
  if (size <= 0) return;
  float stroke = std::max(1.2f, size * 0.1f);
  std::string name;
  const Value* prop = property(node, kPropIcon);
  if (prop && prop->type == PN_VALUE_STRING) name = prop->string;

  auto emit_line = [&](std::initializer_list<float> coords) {
    renderer_->draw_polyline(std::vector<float>(coords), icon_color, stroke);
  };
  const float cx = r.x + r.width * 0.5f;
  const float cy = r.y + r.height * 0.5f;
  const float kPi = 3.14159265358979323846f;
  auto emit_arc = [&](float center_x, float center_y, float radius,
                      float deg_start, float deg_end) {
    std::vector<float> pts;
    int steps = 16;
    for (int i = 0; i <= steps; ++i) {
      float t = deg_start + (deg_end - deg_start) * (static_cast<float>(i) / steps);
      float rad = t * kPi / 180.0f;
      pts.push_back(center_x + std::cos(rad) * radius);
      pts.push_back(center_y + std::sin(rad) * radius);
    }
    if (pts.size() >= 4) renderer_->draw_polyline(pts, icon_color, stroke);
  };
  if (name == "check") {
    emit_line({r.x + r.width * 0.20f, r.y + r.height * 0.54f,
               r.x + r.width * 0.43f, r.y + r.height * 0.76f,
               r.x + r.width * 0.82f, r.y + r.height * 0.26f});
  } else if (name == "chevron-down") {
    emit_line({r.x + r.width * 0.24f, r.y + r.height * 0.36f,
               r.x + r.width * 0.50f, r.y + r.height * 0.64f,
               r.x + r.width * 0.76f, r.y + r.height * 0.36f});
  } else if (name == "chevron-left") {
    emit_line({r.x + r.width * 0.64f, r.y + r.height * 0.24f,
               r.x + r.width * 0.36f, r.y + r.height * 0.50f,
               r.x + r.width * 0.64f, r.y + r.height * 0.76f});
  } else if (name == "chevron-up") {
    emit_line({r.x + r.width * 0.24f, r.y + r.height * 0.64f,
               r.x + r.width * 0.50f, r.y + r.height * 0.36f,
               r.x + r.width * 0.76f, r.y + r.height * 0.64f});
  } else if (name == "chevron-right") {
    emit_line({r.x + r.width * 0.36f, r.y + r.height * 0.24f,
               r.x + r.width * 0.64f, r.y + r.height * 0.50f,
               r.x + r.width * 0.36f, r.y + r.height * 0.76f});
  } else if (name == "close") {
    emit_line({r.x + r.width * 0.26f, r.y + r.height * 0.26f,
               r.x + r.width * 0.74f, r.y + r.height * 0.74f});
    emit_line({r.x + r.width * 0.74f, r.y + r.height * 0.26f,
               r.x + r.width * 0.26f, r.y + r.height * 0.74f});
  } else if (name == "circle" || name == "dot") {
    float inset = name == "dot" ? size * 0.25f : size * 0.1f;
    renderer_->fill_ellipse(Rect{r.x + inset, r.y + inset, r.width - 2 * inset,
                                r.height - 2 * inset}, icon_color);
  } else if (name == "radio") {
    float inset = size * 0.12f;
    renderer_->stroke_ellipse(Rect{r.x + inset, r.y + inset, r.width - 2 * inset,
                                  r.height - 2 * inset}, icon_color, stroke);
  } else if (name == "search") {
    float rad = size * 0.28f;
    renderer_->stroke_ellipse(Rect{cx - rad - size * 0.05f, cy - rad - size * 0.05f,
                                   rad * 2, rad * 2}, icon_color, stroke);
    emit_line({cx + size * 0.12f, cy + size * 0.12f,
               r.x + r.width * 0.84f, r.y + r.height * 0.84f});
  } else if (name == "wifi") {
    emit_arc(cx, cy + size * 0.24f, size * 0.40f, 222.0f, 318.0f);
    emit_arc(cx, cy + size * 0.24f, size * 0.27f, 224.0f, 316.0f);
    renderer_->fill_ellipse(Rect{cx - size * 0.075f, cy + size * 0.17f,
                                 size * 0.15f, size * 0.15f}, icon_color);
  } else if (name == "bluetooth") {
    emit_line({cx, r.y + r.height * 0.12f, cx, r.y + r.height * 0.88f});
    emit_line({cx, r.y + r.height * 0.12f, r.x + r.width * 0.72f, r.y + r.height * 0.32f,
               r.x + r.width * 0.26f, r.y + r.height * 0.68f, cx, r.y + r.height * 0.88f});
    emit_line({cx, r.y + r.height * 0.88f, r.x + r.width * 0.72f, r.y + r.height * 0.68f,
               r.x + r.width * 0.26f, r.y + r.height * 0.32f, cx, r.y + r.height * 0.12f});
  } else if (name == "globe" || name == "network") {
    float inset = size * 0.1f;
    renderer_->stroke_ellipse(Rect{r.x + inset, r.y + inset, r.width - 2 * inset,
                                  r.height - 2 * inset}, icon_color, stroke * 0.85f);
    renderer_->stroke_ellipse(Rect{cx - size * 0.2f, r.y + inset, size * 0.4f,
                                  r.height - 2 * inset}, icon_color, stroke * 0.8f);
    emit_line({r.x + inset, cy, r.x + r.width - inset, cy});
  } else if (name == "battery") {
    renderer_->stroke_rect(Rect{r.x + size * 0.08f, r.y + size * 0.26f,
                                size * 0.72f, size * 0.48f}, icon_color, 2.5f, stroke * 0.85f);
    renderer_->fill_rect(Rect{r.x + size * 0.18f, r.y + size * 0.36f,
                              size * 0.48f, size * 0.28f}, icon_color, 1.0f);
    renderer_->fill_rect(Rect{r.x + size * 0.83f, r.y + size * 0.4f,
                              size * 0.08f, size * 0.2f}, icon_color, 1.0f);
  } else if (name == "gear" || name == "general" || name == "settings") {
    renderer_->stroke_ellipse(Rect{cx - size * 0.29f, cy - size * 0.29f,
                                   size * 0.58f, size * 0.58f}, icon_color, stroke * 1.8f);
    for (int i = 0; i < 12; ++i) {
      float a = i * 30.0f * kPi / 180.0f;
      renderer_->draw_polyline(
          std::vector<float>{cx + std::cos(a) * size * 0.32f, cy + std::sin(a) * size * 0.32f,
                             cx + std::cos(a) * size * 0.44f, cy + std::sin(a) * size * 0.44f},
          icon_color, stroke * 1.15f);
    }
    renderer_->stroke_ellipse(Rect{cx - size * 0.15f, cy - size * 0.15f,
                                   size * 0.30f, size * 0.30f}, icon_color, stroke * 1.2f);
    for (int i = 0; i < 3; ++i) {
      float a = (270.0f + i * 120.0f) * kPi / 180.0f;
      renderer_->draw_polyline(
          std::vector<float>{cx + std::cos(a) * size * 0.15f, cy + std::sin(a) * size * 0.15f,
                             cx + std::cos(a) * size * 0.24f, cy + std::sin(a) * size * 0.24f},
          icon_color, stroke * 1.2f);
    }
  } else if (name == "sun" || name == "brightness") {
    renderer_->stroke_ellipse(Rect{cx - size * 0.2f, cy - size * 0.2f,
                                   size * 0.4f, size * 0.4f}, icon_color, stroke * 0.85f);
    for (int i = 0; i < 8; ++i) {
      float a = i * 45.0f * kPi / 180.0f;
      emit_line({cx + std::cos(a) * size * 0.32f, cy + std::sin(a) * size * 0.32f,
                 cx + std::cos(a) * size * 0.44f, cy + std::sin(a) * size * 0.44f});
    }
  } else if (name == "moon" || name == "focus") {
    emit_arc(cx + size * 0.04f, cy - size * 0.02f, size * 0.36f, 65.0f, 295.0f);
    emit_arc(cx + size * 0.22f, cy - size * 0.08f, size * 0.32f, 115.0f, 252.0f);
  } else if (name == "display") {
    renderer_->stroke_rect(Rect{r.x + size * 0.08f, r.y + size * 0.18f,
                                size * 0.84f, size * 0.58f}, icon_color, 2.5f, stroke * 0.85f);
    emit_line({cx, r.y + size * 0.76f, cx, r.y + size * 0.88f});
    emit_line({r.x + size * 0.3f, r.y + size * 0.88f, r.x + size * 0.7f, r.y + size * 0.88f});
  } else if (name == "sound" || name == "speaker") {
    emit_line({r.x + size * 0.12f, r.y + size * 0.38f, r.x + size * 0.3f, r.y + size * 0.38f,
               r.x + size * 0.52f, r.y + size * 0.18f, r.x + size * 0.52f, r.y + size * 0.82f,
               r.x + size * 0.3f, r.y + size * 0.62f, r.x + size * 0.12f, r.y + size * 0.62f,
               r.x + size * 0.12f, r.y + size * 0.38f});
    emit_arc(r.x + size * 0.52f, cy, size * 0.2f, -50.0f, 50.0f);
    emit_arc(r.x + size * 0.52f, cy, size * 0.34f, -50.0f, 50.0f);
  } else if (name == "bell" || name == "notifications") {
    emit_arc(cx, cy - size * 0.02f, size * 0.28f, 180.0f, 360.0f);
    emit_line({r.x + size * 0.22f, cy - size * 0.02f, r.x + size * 0.22f, r.y + size * 0.62f,
               r.x + size * 0.78f, r.y + size * 0.62f, r.x + size * 0.78f, cy - size * 0.02f});
    emit_line({r.x + size * 0.18f, r.y + size * 0.64f, r.x + size * 0.82f, r.y + size * 0.64f});
    renderer_->fill_ellipse(Rect{cx - size * 0.07f, r.y + size * 0.7f,
                                 size * 0.14f, size * 0.14f}, icon_color);
  } else if (name == "lock") {
    renderer_->stroke_rect(Rect{r.x + size * 0.22f, r.y + size * 0.44f,
                                size * 0.56f, size * 0.42f}, icon_color, 2.0f, stroke * 0.85f);
    emit_arc(cx, r.y + size * 0.42f, size * 0.18f, 180.0f, 360.0f);
  } else if (name == "person" || name == "user") {
    renderer_->stroke_ellipse(Rect{cx - size * 0.17f, r.y + size * 0.12f,
                                   size * 0.34f, size * 0.34f}, icon_color, stroke * 0.85f);
    emit_arc(cx, r.y + size * 0.84f, size * 0.32f, 200.0f, 340.0f);
  } else if (name == "menu" || name == "list") {
    emit_line({r.x + size * 0.18f, r.y + size * 0.28f, r.x + size * 0.82f, r.y + size * 0.28f});
    emit_line({r.x + size * 0.18f, cy, r.x + size * 0.82f, cy});
    emit_line({r.x + size * 0.18f, r.y + size * 0.72f, r.x + size * 0.82f, r.y + size * 0.72f});
  } else if (name == "wallpaper" || name == "image") {
    renderer_->stroke_rect(Rect{r.x + size * 0.1f, r.y + size * 0.18f,
                                size * 0.8f, size * 0.64f}, icon_color, 2.0f, stroke * 0.85f);
    emit_line({r.x + size * 0.16f, r.y + size * 0.78f, r.x + size * 0.38f, r.y + size * 0.48f,
               r.x + size * 0.54f, r.y + size * 0.66f, r.x + size * 0.68f, r.y + size * 0.5f,
               r.x + size * 0.84f, r.y + size * 0.78f});
  } else if (name == "accessibility") {
    renderer_->stroke_ellipse(Rect{r.x + size * 0.08f, r.y + size * 0.08f,
                                   size * 0.84f, size * 0.84f}, icon_color, stroke * 0.75f);
    renderer_->fill_ellipse(Rect{cx - size * 0.08f, r.y + size * 0.22f,
                                 size * 0.16f, size * 0.16f}, icon_color);
    emit_line({r.x + size * 0.26f, r.y + size * 0.44f, cx, r.y + size * 0.48f,
               r.x + size * 0.74f, r.y + size * 0.44f});
    emit_line({cx, r.y + size * 0.48f, r.x + size * 0.34f, r.y + size * 0.74f});
    emit_line({cx, r.y + size * 0.48f, r.x + size * 0.66f, r.y + size * 0.74f});
  } else if (name == "hourglass" || name == "time") {
    emit_line({r.x + size * 0.24f, r.y + size * 0.14f, r.x + size * 0.76f, r.y + size * 0.14f,
               r.x + size * 0.24f, r.y + size * 0.86f, r.x + size * 0.76f, r.y + size * 0.86f,
               r.x + size * 0.24f, r.y + size * 0.14f});
  } else if (name == "drive" || name == "storage") {
    emit_line({r.x + size * 0.2f, r.y + size * 0.2f, r.x + size * 0.8f, r.y + size * 0.2f});
    emit_line({r.x + size * 0.2f, r.y + size * 0.2f, r.x + size * 0.12f, r.y + size * 0.64f});
    emit_line({r.x + size * 0.8f, r.y + size * 0.2f, r.x + size * 0.88f, r.y + size * 0.64f});
    renderer_->stroke_rect(Rect{r.x + size * 0.12f, r.y + size * 0.62f,
                                size * 0.76f, size * 0.22f}, icon_color, 2.0f, stroke * 0.85f);
  } else if (name == "info") {
    renderer_->stroke_ellipse(Rect{r.x + size * 0.1f, r.y + size * 0.1f,
                                   size * 0.8f, size * 0.8f}, icon_color, stroke * 0.8f);
    emit_line({cx, r.y + size * 0.44f, cx, r.y + size * 0.7f});
    renderer_->fill_ellipse(Rect{cx - size * 0.06f, r.y + size * 0.26f,
                                 size * 0.12f, size * 0.12f}, icon_color);
  }
}

namespace {
struct PaintOpacityScope {
  float& slot;
  float saved;
  PaintOpacityScope(float& s, float factor) : slot(s), saved(s) { slot = s * factor; }
  ~PaintOpacityScope() { slot = saved; }
};

struct PaintHoverScope {
  bool& slot;
  bool saved;
  PaintHoverScope(bool& s, bool on) : slot(s), saved(s) { slot = s || on; }
  ~PaintHoverScope() { slot = saved; }
};
}  // namespace

void Engine::paint(Node& node, const Rect& clip, bool overlay_pass) {
  if (!boolean(node, kPropVisible, true)) return;
  if (!overlay_pass && boolean(node, kPropOverlay, false)) return;
  if (node.kind == kScroll || node.kind == kText || node.kind == kRichText ||
      node.kind == kButton || node.kind == kTextInput || node.kind == kIcon ||
      node.kind == kImage || node.kind == kProgress) {
    Rect own_visible = intersect_rect(node.bounds, clip);
    if (own_visible.width <= 0 || own_visible.height <= 0) return;
  }
  PaintOpacityScope opacity_scope(
      paint_opacity_,
      std::clamp(static_cast<float>(number(node, kPropOpacity, 1.0)), 0.0f, 1.0f));
  bool has_hover_style = property(node, kPropHoverBackground) != nullptr ||
                         property(node, kPropHoverColor) != nullptr;
  bool self_highlighted =
      is_enabled(&node) && has_hover_style &&
      ((node.id == hovered_) ||
       (boolean(node, kPropActive, false) && !pointer_over_hover_item_));
  PaintHoverScope hover_scope(paint_hover_, self_highlighted);
  float local_alpha = paint_opacity_;
  auto alpha_color = [&](Color c) {
    c.a = std::clamp(c.a * local_alpha, 0.0f, 1.0f);
    return c;
  };
  float radius = static_cast<float>(number(node, kPropRadius, 0));
  float border_width = static_cast<float>(number(node, kPropBorderWidth, 0.0));
  const Value* explicit_border_color = property(node, kPropBorderColor);
  auto draw_border = [&]() {
    if (border_width > 0) {
      Color bc = explicit_border_color ? color(node, kPropBorderColor, theme_.border)
                                       : theme_.border;
      renderer_->stroke_rect(node.bounds, alpha_color(bc), radius, border_width);
    }
  };
  auto draw_focus_ring = [&](float base_radius) {
    if (focused_ != node.id || !focus_visible_) return;
    float offset = static_cast<float>(number(node, kPropFocusOutlineOffset, 0.0));
    Rect ring_rect{node.bounds.x - offset, node.bounds.y - offset,
                   node.bounds.width + 2.0f * offset,
                   node.bounds.height + 2.0f * offset};
    renderer_->stroke_rect(ring_rect, alpha_color(theme_.accent),
                           std::max(0.0f, base_radius + offset),
                           std::max(2.0f, theme_.focus_ring_width));
  };
  if (boolean(node, kPropShadow, false)) {
    renderer_->fill_rect(Rect{node.bounds.x, node.bounds.y + 1.0f,
                              node.bounds.width, node.bounds.height},
                         Color{0, 0, 0, 0.08f * local_alpha}, radius);
  }

  if (node.kind == kScroll) {
    Color background = color(node, kPropBackground, theme_.surface_background);
    if (property(node, kPropBackground)) {
      renderer_->fill_rect(node.bounds, alpha_color(background), radius);
    }
    Insets padding = insets(node, kPropPadding);
    Rect inner{node.bounds.x + padding.left, node.bounds.y + padding.top,
               std::max(0.0f, node.bounds.width - padding.left - padding.right),
               std::max(0.0f, node.bounds.height - padding.top - padding.bottom)};
    renderer_->push_clip(inner);
    Rect child_clip = intersect_rect(clip, inner);
    for (Node* child : ordered_children(node)) {
      if (boolean(*child, kPropOverlay, false)) continue;
      paint(*child, child_clip, overlay_pass);
    }
    renderer_->pop_clip();
    draw_border();
    paint_scrollbars(node, inner);
    if (is_focusable(&node)) draw_focus_ring(radius);
    return;
  }
  bool enabled = is_enabled(&node);
  if (node.kind == kButton) {
    Color background = color(node, kPropBackground, theme_.accent);
    if (!enabled) {
      float disabled_opacity = static_cast<float>(
          number(node, kPropDisabledOpacity, 0.0));
      if (property(node, kPropDisabledOpacity) && disabled_opacity > 0.0f) {
        local_alpha *= std::clamp(disabled_opacity, 0.0f, 1.0f);
      } else {
        Color disabled{0.55f, 0.6f, 0.68f, 1};
        background = Color{background.r * 0.45f + disabled.r * 0.55f,
                           background.g * 0.45f + disabled.g * 0.55f,
                           background.b * 0.45f + disabled.b * 0.55f, 1};
      }
    } else if (node.id == pressed_) {
      background = shade(background, static_cast<float>(
          number(node, kPropPressedFactor, 0.78)));
    } else if (node.id == hovered_) {
      background = shade(background, static_cast<float>(
          number(node, kPropHoverFactor, 1.08)));
    }
    float btn_radius = static_cast<float>(number(node, kPropRadius, 6));
    renderer_->fill_rect(node.bounds, alpha_color(background), btn_radius);
    draw_border();
    draw_focus_ring(btn_radius);
    renderer_->push_clip(node.bounds);
    renderer_->draw_text_layout(text(node), node.bounds,
                                text_options_for(node, true),
                                alpha_color(color(node, kPropColor, Color{1, 1, 1, 1})));
    renderer_->pop_clip();
  } else if (node.kind == kTextInput) {
    float font_size = static_cast<float>(number(node, kPropFontSize, 16));
    bool focused = focused_ == node.id;
    float input_radius = static_cast<float>(number(node, kPropRadius, 6));
    Color background = color(node, kPropBackground, theme_.input_background);
    renderer_->fill_rect(node.bounds, alpha_color(background), input_radius);
    Color border_color = explicit_border_color
                             ? color(node, kPropBorderColor, theme_.border)
                             : (!enabled ? theme_.disabled_border
                                         : focused ? theme_.accent : theme_.border);
    float input_border_w = static_cast<float>(number(node, kPropBorderWidth, theme_.border_width));
    renderer_->stroke_rect(node.bounds, alpha_color(border_color), input_radius,
                           focused ? std::max(1.5f, input_border_w) : input_border_w);

    float inner_x = node.bounds.x + 8.0f;
    float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
    CompositionDisplay display = composition_display(node);
    if (boolean(node, kPropMultiline, false)) {
      TextOptions options = text_options_for(node);
      bool wrap = boolean(node, kPropTextWrap, true);
      options.wrap = wrap;
      update_multiline_scroll(node, display.text, font_size);
      Size full = renderer_->measure_text_layout(
          display.text, options, wrap ? visible_w : 1000000.0f);
      Rect box = multiline_content_box(node, full.width, full.height, wrap);
      bool has_composition = !node.composition.empty();
      Rect clip_rect{inner_x, node.bounds.y + 4.0f, visible_w,
                     std::max(1.0f, node.bounds.height - 8.0f)};
      renderer_->push_clip(clip_rect);
      if (has_selection(node) && !has_composition && !display.text.empty()) {
        size_t start = std::min({node.caret, node.anchor, display.text.size()});
        size_t end = std::min(std::max(node.caret, node.anchor), display.text.size());
        for (const Rect& sel : renderer_->text_selection_rects(display.text, box, options, start, end)) {
          renderer_->fill_rect(sel, alpha_color(theme_.selection_background), 0);
        }
      }
      if (!display.text.empty()) {
        renderer_->draw_text_layout(display.text, box, options,
                                    alpha_color(color(node, kPropColor, theme_.text_primary)));
      } else {
        renderer_->draw_text_layout(placeholder(node),
                                    Rect{inner_x, node.bounds.y + 8.0f, visible_w,
                                         std::max(1.0f, node.bounds.height - 16.0f)},
                                    options, alpha_color(theme_.text_secondary));
      }
      if (has_composition) {
        Rect start_caret = renderer_->text_caret_rect(
            display.text, box, options, std::min(display.underline_start, display.text.size()));
        Rect end_caret = renderer_->text_caret_rect(
            display.text, box, options, std::min(display.underline_end, display.text.size()));
        float underline_w = std::abs(end_caret.y - start_caret.y) < 1.0f
                                ? std::max(0.0f, end_caret.x - start_caret.x)
                                : std::max(0.0f, inner_x + visible_w - start_caret.x);
        if (underline_w > 0.0f) {
          renderer_->fill_rect(Rect{start_caret.x, start_caret.y + start_caret.height - 1.0f,
                                    underline_w, 1.2f},
                               alpha_color(theme_.accent), 0);
        }
      }
      if (window_focused_ && focused &&
          (has_composition || (!has_selection(node) && caret_blink_on_))) {
        Rect caret = renderer_->text_caret_rect(
            display.text, box, options, std::min(display.caret, display.text.size()));
        float cx = std::clamp(caret.x, inner_x, inner_x + visible_w - 1.5f);
        float top = std::max(caret.y, clip_rect.y);
        float bottom = std::min(caret.y + caret.height, clip_rect.y + clip_rect.height);
        if (bottom > top) {
          renderer_->fill_rect(Rect{cx, top, 1.5f, bottom - top}, alpha_color(theme_.accent), 0);
        }
      }
      renderer_->pop_clip();
    } else {
      if (!focused) node.text_scroll = 0.0f;
      TextOptions options = text_options_for(node);
      options.wrap = false;
      Size full = renderer_->measure_text_layout(display.text, options, 1000000.0f);
      update_text_scroll(node, display.text, font_size);
      float scroll = node.text_scroll;
      Rect box = text_input_box(node, full.width, font_size, scroll);
      bool has_composition = !node.composition.empty();
      renderer_->push_clip(Rect{inner_x, node.bounds.y + 2.0f, visible_w,
                                std::max(1.0f, node.bounds.height - 4.0f)});
      if (has_selection(node) && !has_composition && !display.text.empty()) {
        size_t start = std::min(node.caret, node.anchor);
        size_t end = std::max(node.caret, node.anchor);
        for (const Rect& sel : renderer_->text_selection_rects(display.text, box, options, start, end)) {
          renderer_->fill_rect(sel, alpha_color(theme_.selection_background), 0);
        }
      }
      if (!display.text.empty()) {
        renderer_->draw_text_layout(display.text, box, options,
                                    alpha_color(color(node, kPropColor, theme_.text_primary)));
      } else {
        renderer_->draw_text_layout(placeholder(node),
                                    Rect{inner_x, box.y, visible_w, box.height},
                                    options, alpha_color(theme_.text_secondary));
      }
      if (has_composition) {
        Rect start_caret = renderer_->text_caret_rect(
            display.text, box, options, std::min(display.underline_start, display.text.size()));
        Rect end_caret = renderer_->text_caret_rect(
            display.text, box, options, std::min(display.underline_end, display.text.size()));
        renderer_->fill_rect(Rect{start_caret.x, end_caret.y + end_caret.height - 2.0f,
                                  std::max(0.0f, end_caret.x - start_caret.x), 1.2f},
                             alpha_color(theme_.accent), 0);
      }
      if (window_focused_ && focused &&
          (has_composition || (!has_selection(node) && caret_blink_on_))) {
        Rect caret = renderer_->text_caret_rect(
            display.text, box, options, std::min(display.caret, display.text.size()));
        float cx = std::clamp(caret.x, inner_x, inner_x + visible_w - 1.5f);
        renderer_->fill_rect(Rect{cx, caret.y, 1.5f, caret.height}, alpha_color(theme_.accent), 0);
      }
      renderer_->pop_clip();
    }
  } else if (node.kind == kText || node.kind == kRichText) {
    Color background = color(node, kPropBackground, theme_.surface_background);
    if (property(node, kPropBackground)) {
      renderer_->fill_rect(node.bounds, alpha_color(background), radius);
    }
    Insets pad = insets(node, kPropPadding);
    Rect text_rect{node.bounds.x + pad.left, node.bounds.y + pad.top,
                   std::max(0.0f, node.bounds.width - pad.left - pad.right),
                   std::max(0.0f, node.bounds.height - pad.top - pad.bottom)};
    std::string content = text(node);
    TextOptions options = text_options_for(node);
    if (boolean(node, kPropSelectable, false) && has_selection(node) &&
        !content.empty()) {
      size_t start = std::min({node.caret, node.anchor, content.size()});
      size_t end = std::min(std::max(node.caret, node.anchor), content.size());
      if (end > start) {
        for (const Rect& sel : renderer_->text_selection_rects(content, text_rect,
                                                               options, start, end)) {
          renderer_->fill_rect(sel, alpha_color(theme_.selection_background), 0);
        }
      }
    }
    bool use_hover_color = paint_hover_ && property(node, kPropHoverColor) != nullptr;
    renderer_->push_clip(text_rect);
    renderer_->draw_text_layout(
        content, text_rect, options,
        alpha_color(color(node, use_hover_color ? kPropHoverColor : kPropColor, theme_.text_primary)));
    renderer_->pop_clip();
    draw_border();
  } else if (node.kind == kImage) {
    renderer_->draw_image(string_property(node, kPropImageSource), node.bounds,
                          radius, paint_opacity_);
    draw_border();
  } else if (node.kind == kProgress) {
    Color track_color = property(node, kPropProgressTrack)
                            ? color(node, kPropProgressTrack, theme_.border)
                            : (property(node, kPropBackground)
                                   ? color(node, kPropBackground, theme_.border)
                                   : theme_.border);
    Color fill_color = property(node, kPropProgressFill)
                           ? color(node, kPropProgressFill, theme_.accent)
                           : theme_.accent;
    float track_radius = property(node, kPropRadius)
                             ? radius
                             : node.bounds.height * 0.5f;
    renderer_->fill_rect(node.bounds, alpha_color(track_color), track_radius);
    float progress_value = static_cast<float>(number(node, kPropProgress, 0.0));
    if (progress_value < 0.0f) {
      uint64_t now_ns = current_frame_ns_ ? current_frame_ns_ : steady_now_ns();
      double seconds = static_cast<double>(now_ns) / 1.0e9;
      double phase = std::fmod(seconds, 1.2) / 1.2;
      float seg_w = node.bounds.width * 0.38f;
      float bar_x = node.bounds.x - seg_w +
                    (node.bounds.width + seg_w) * static_cast<float>(phase);
      renderer_->push_clip(node.bounds);
      renderer_->fill_rect(Rect{bar_x, node.bounds.y, seg_w, node.bounds.height},
                           alpha_color(fill_color), track_radius);
      renderer_->pop_clip();
    } else {
      float displayed = node.progress_seeded
                            ? node.progress_display
                            : std::clamp(progress_value, 0.0f, 1.0f);
      float bar_w = node.bounds.width * std::clamp(displayed, 0.0f, 1.0f);
      if (bar_w > 0.0f) {
        float fill_r = std::min(track_radius, bar_w * 0.5f);
        renderer_->push_clip(node.bounds);
        renderer_->fill_rect(Rect{node.bounds.x, node.bounds.y, bar_w,
                                  node.bounds.height},
                             alpha_color(fill_color), fill_r);
        renderer_->pop_clip();
      }
    }
    draw_border();
  } else if (node.kind == kSlider) {
    const float thumb_w = 20.0f;
    const float thumb_h = 16.0f;
    const float track_h = 6.0f;
    const float inset = thumb_w * 0.5f;
    float minv = static_cast<float>(number(node, kPropSliderMin, 0.0));
    float maxv = static_cast<float>(number(node, kPropSliderMax, 1.0));
    float val = static_cast<float>(number(node, kPropSliderValue, minv));
    float ratio = maxv > minv ? std::clamp((val - minv) / (maxv - minv), 0.0f, 1.0f) : 0.0f;
    float x0 = node.bounds.x + inset;
    float span = std::max(0.0f, node.bounds.width - 2.0f * inset);
    float cy = node.bounds.y + node.bounds.height * 0.5f;
    float thumb_cx = x0 + ratio * span;

    Color track_color = property(node, kPropProgressTrack)
                            ? color(node, kPropProgressTrack, theme_.border)
                            : Color{0.87f, 0.87f, 0.87f, 1.0f};
    Color fill_color = property(node, kPropProgressFill)
                           ? color(node, kPropProgressFill, theme_.accent)
                           : Color{0.0f, 0.478f, 1.0f, 1.0f};
    renderer_->fill_rect(Rect{node.bounds.x, cy - track_h * 0.5f, node.bounds.width, track_h},
                         alpha_color(track_color), track_h * 0.5f);
    float fill_w = std::max(track_h, (thumb_cx - node.bounds.x));
    if (node.bounds.width > 0.0f) {
      fill_w = std::min(fill_w, node.bounds.width);
      renderer_->fill_rect(Rect{node.bounds.x, cy - track_h * 0.5f, fill_w, track_h},
                           alpha_color(fill_color), track_h * 0.5f);
    }
    float rw = thumb_w * 0.5f;
    float rh = thumb_h * 0.5f;
    renderer_->fill_ellipse(Rect{thumb_cx - rw, cy - rh + 2.0f, thumb_w, thumb_h},
                            Color{0.0f, 0.0f, 0.0f, 0.15f * local_alpha});
    renderer_->fill_ellipse(Rect{thumb_cx - rw - 0.4f, cy - rh - 0.4f, thumb_w + 0.8f, thumb_h + 0.8f},
                            Color{0.0f, 0.0f, 0.0f, 0.07f * local_alpha});
    renderer_->fill_ellipse(Rect{thumb_cx - rw, cy - rh, thumb_w, thumb_h},
                            Color{1.0f, 1.0f, 1.0f, 1.0f * local_alpha});
  } else {
    bool use_hover_bg = paint_hover_ && property(node, kPropHoverBackground) != nullptr;
    if (use_hover_bg || property(node, kPropBackground)) {
      renderer_->fill_rect(
          node.bounds,
          alpha_color(color(node, use_hover_bg ? kPropHoverBackground : kPropBackground, theme_.surface_background)),
          radius);
    }
    if (node.kind == kIcon) paint_icon(node);
    draw_border();
  }
  for (Node* child : ordered_children(node)) {
    if (boolean(*child, kPropOverlay, false)) continue;
    paint(*child, clip, overlay_pass);
  }
  if (node.kind != kButton && node.kind != kTextInput && is_focusable(&node)) {
    draw_focus_ring(radius);
  }
}

bool Engine::is_visible_in_tree(const Node* node) const {
  const Node* current = node;
  size_t steps = 0;
  while (current) {
    if (!boolean(*current, kPropVisible, true)) return false;
    if (!current->parent || current->parent == current->id) break;
    if (++steps > nodes_.size()) return false;
    current = find(current->parent);
  }
  return node != nullptr;
}

void Engine::update_progress_animations(uint64_t now_ns) {
  for (auto& [id, node] : nodes_) {
    (void)id;
    if (node.kind != kProgress) continue;
    float target = static_cast<float>(number(node, kPropProgress, 0.0));
    if (!node.progress_seeded) {
      node.progress_target = target;
      node.progress_from =
          target < 0.0f ? 0.0f : std::clamp(target, 0.0f, 1.0f);
      node.progress_display = node.progress_from;
      node.progress_seeded = true;
      node.progress_anim_pending = false;
      node.progress_anim_active = false;
    }
    if (target < 0.0f) {
      node.progress_display = -1.0f;
      node.progress_anim_pending = false;
      node.progress_anim_active = false;
      if (is_visible_in_tree(&node)) damage_node(node);
      continue;
    }
    float clamped_target = std::clamp(target, 0.0f, 1.0f);
    if (node.progress_anim_pending) {
      node.progress_anim_start_ns = static_cast<double>(now_ns);
      node.progress_anim_pending = false;
      node.progress_anim_active = true;
    }
    if (node.progress_anim_active) {
      double elapsed =
          static_cast<double>(now_ns) >= node.progress_anim_start_ns
              ? static_cast<double>(now_ns) - node.progress_anim_start_ns
              : 0.0;
      double t = std::clamp(elapsed / 150000000.0, 0.0, 1.0);
      double ease = 1.0 - (1.0 - t) * (1.0 - t) * (1.0 - t);
      node.progress_display = static_cast<float>(
          node.progress_from + (clamped_target - node.progress_from) * ease);
      if (t >= 1.0) {
        node.progress_display = clamped_target;
        node.progress_anim_active = false;
      }
      if (is_visible_in_tree(&node)) damage_node(node);
    } else {
      node.progress_display = clamped_target;
    }
  }
}

bool Engine::has_active_progress_frame() const {
  for (const auto& [id, node] : nodes_) {
    (void)id;
    if (node.kind != kProgress || !is_visible_in_tree(&node)) continue;
    if (number(node, kPropProgress, 0.0) < 0.0) return true;
    if (node.progress_anim_pending || node.progress_anim_active) return true;
  }
  return false;
}

void Engine::update_transitions(uint64_t now_ns) {
  for (auto& [id, node] : nodes_) {
    (void)id;
    if (node.transitions.empty()) continue;
    bool layout_touched = false;
    for (auto& [prop, tr] : node.transitions) {
      if (!tr.active) continue;
      if (tr.pending_start) {
        tr.start_ns = now_ns;
        tr.pending_start = false;
      }
      double elapsed = now_ns > tr.start_ns
                           ? static_cast<double>(now_ns - tr.start_ns)
                           : 0.0;
      double t = tr.duration_ns > 0
                     ? std::clamp(elapsed / static_cast<double>(tr.duration_ns),
                                  0.0, 1.0)
                     : 1.0;
      double inv = 1.0 - t;
      double ease = 1.0 - inv * inv * inv;
      if (tr.to.type == PN_VALUE_COLOR) {
        const Color& from_c = tr.from.color;
        const Color& to_c = tr.to.color;
        double a = from_c.a + (to_c.a - from_c.a) * ease;
        double r = from_c.r * from_c.a +
                   (to_c.r * to_c.a - from_c.r * from_c.a) * ease;
        double g = from_c.g * from_c.a +
                   (to_c.g * to_c.a - from_c.g * from_c.a) * ease;
        double b = from_c.b * from_c.a +
                   (to_c.b * to_c.a - from_c.b * from_c.a) * ease;
        if (a > 1e-6) {
          r /= a;
          g /= a;
          b /= a;
        } else {
          r = to_c.r;
          g = to_c.g;
          b = to_c.b;
        }
        tr.current.type = PN_VALUE_COLOR;
        tr.current.color = Color{
            static_cast<float>(std::clamp(r, 0.0, 1.0)),
            static_cast<float>(std::clamp(g, 0.0, 1.0)),
            static_cast<float>(std::clamp(b, 0.0, 1.0)),
            static_cast<float>(std::clamp(a, 0.0, 1.0))};
      } else if (tr.to.type == PN_VALUE_LENGTH) {
        tr.current.type = PN_VALUE_LENGTH;
        tr.current.length = Length{
            tr.to.length.kind,
            static_cast<float>(tr.from.length.value +
                               (tr.to.length.value - tr.from.length.value) *
                                   ease)};
      } else {
        double from_n = value_as_number(tr.from);
        double to_n = value_as_number(tr.to);
        tr.current.type = PN_VALUE_FLOAT64;
        tr.current.number = from_n + (to_n - from_n) * ease;
        if (prop == kPropOpacity) {
          tr.current.number = std::clamp(tr.current.number, 0.0, 1.0);
        }
      }
      if (t >= 1.0) {
        tr.active = false;
        tr.current = tr.to;
      }
      if (is_visible_in_tree(&node)) {
        if (property_layout_affecting(prop)) {
          layout_touched = true;
        } else {
          damage_node(node);
        }
      }
    }
    if (layout_touched) {
      mark_subtree_layout_dirty(node);
      if (is_visible_in_tree(&node)) {
        damage_node(node);
        if (Node* parent = find(node.parent)) add_damage(parent->bounds);
        transition_layout_dirty_nodes_.push_back(node.id);
      }
    }
  }
}

bool Engine::has_active_transitions() const {
  for (const auto& [id, node] : nodes_) {
    (void)id;
    if (node.transitions.empty()) continue;
    bool any_active = false;
    for (const auto& [prop, tr] : node.transitions) {
      (void)prop;
      if (tr.active) {
        any_active = true;
        break;
      }
    }
    if (any_active && is_visible_in_tree(&node)) return true;
  }
  return false;
}

PnStatus Engine::frame(PnUiFrameResult* result, PnUiError* error,
                       uint64_t now_ns) {
  current_frame_ns_ = now_ns != 0 ? now_ns : steady_now_ns();
  update_transitions(current_frame_ns_);
  update_progress_animations(current_frame_ns_);
  layout();
  pointer_over_hover_item_ = false;
  if (Node* hv = find(hovered_)) {
    if (is_enabled(hv) && property(*hv, kPropHoverBackground) != nullptr) {
      pointer_over_hover_item_ = true;
    }
  }
  if (!transition_layout_dirty_nodes_.empty()) {
    for (PnNodeId id : transition_layout_dirty_nodes_) {
      if (Node* node = find(id)) {
        damage_node(*node);
        if (Node* parent = find(node->parent)) add_damage(parent->bounds);
      }
    }
    transition_layout_dirty_nodes_.clear();
  }
  update_caret_blink();
  if (!paint_dirty_ && !layout_dirty_ && !full_damage_ && damage_.empty()) {
    if (result) {
      result->struct_size = sizeof(PnUiFrameResult);
      result->flags = events_.empty() ? 0u : PN_FRAME_HAS_EVENTS;
      result->next_frame_ns = next_frame_delay_ns();
    }
    return PN_OK;
  }
  Rect screen{0, 0, width_px_ / scale_, height_px_ / scale_};
  bool partial = renderer_->supports_partial_repaint() && !full_damage_ && !damage_.empty();
  Rect paint_clip = screen;
  if (partial) {
    paint_clip = damage_[0];
    for (size_t i = 1; i < damage_.size(); ++i) {
      paint_clip = merge_rect(paint_clip, damage_[i]);
    }
    paint_clip = intersect_rect(paint_clip, screen);
  }
  auto complete_skipped_frame = [&]() -> PnStatus {
    if (result) {
      result->struct_size = sizeof(PnUiFrameResult);
      result->flags = (events_.empty() ? 0u : PN_FRAME_HAS_EVENTS) |
                      PN_FRAME_NEEDS_ANOTHER;
      result->next_frame_ns = next_frame_delay_ns();
      if (result->next_frame_ns == 0 || result->next_frame_ns > 16000000ull) {
        result->next_frame_ns = 16000000ull;
      }
    }
    return PN_OK;
  };
  PnStatus status = renderer_->begin_frame();
  if (status < 0) return fail(error, status, 0, "begin frame failed");
  if (renderer_->frame_skipped()) return complete_skipped_frame();
  if (partial) {
    renderer_->push_clip(paint_clip);
    renderer_->fill_rect(paint_clip, theme_.window_background, 0.0f);
  } else {
    renderer_->clear(theme_.window_background);
  }
  if (root_child_) {
    if (Node* root = find(root_child_)) paint(*root, partial ? paint_clip : screen, false);
  }
  for (Node* overlay : ordered_overlays()) {
    paint(*overlay, partial ? paint_clip : screen, true);
  }
  if (partial) renderer_->pop_clip();
  status = renderer_->end_frame();
  if (status < 0) return fail(error, status, 0, "present frame failed");
  if (renderer_->frame_skipped()) return complete_skipped_frame();
  paint_dirty_ = false;
  full_damage_ = false;
  damage_.clear();
  if (result) {
    result->struct_size = sizeof(PnUiFrameResult);
    result->flags = PN_FRAME_PRESENTED | (events_.empty() ? 0 : PN_FRAME_HAS_EVENTS);
    result->next_frame_ns = next_frame_delay_ns();
  }
  return PN_OK;
}

bool Engine::is_button(const Node* node) const {
  return node && node->kind == kButton && is_enabled(node);
}

bool Engine::is_enabled(const Node* node) const {
  const Node* current = node;
  size_t steps = 0;
  while (current) {
    if (!boolean(*current, kPropEnabled, true)) return false;
    if (!current->parent || current->parent == current->id) break;
    if (++steps > nodes_.size()) return false;
    current = find(current->parent);
  }
  return node != nullptr;
}

bool Engine::is_focusable(const Node* node) const {
  if (!node || !is_enabled(node)) return false;
  const Node* current = node;
  size_t steps = 0;
  while (current) {
    if (!boolean(*current, kPropVisible, true)) return false;
    if (!current->parent || current->parent == current->id) break;
    if (++steps > nodes_.size()) return false;
    current = find(current->parent);
  }
  bool selectable_text = (node->kind == kText || node->kind == kRichText) &&
                         boolean(*node, kPropSelectable, false);
  return boolean(*node, kPropFocusable,
                 node->kind == kButton || node->kind == kTextInput ||
                     selectable_text || boolean(*node, kPropFocusScope, false));
}

void Engine::prune_interaction_state() {
  if (focused_ && !is_focusable(find(focused_))) set_focus(0);
  if (hovered_ && !is_enabled(find(hovered_))) hovered_ = 0;
  if (pressed_ && !is_enabled(find(pressed_))) pressed_ = 0;
  if (selecting_ && !is_enabled(find(selecting_))) selecting_ = 0;
  if (bar_drag_node_ && !is_enabled(find(bar_drag_node_))) bar_drag_node_ = 0;
}

void Engine::set_focus(PnNodeId id) {
  if (id && !is_focusable(find(id))) return;
  if (focused_ == id) return;
  if (Node* previous = find(focused_)) {
    previous->composition.clear();
    previous->composition_cursor = 0;
    damage_node(*previous);
    if (previous->event_mask & kEventFocus) {
      events_.push_back(simple_event(PN_EVENT_FOCUS_CHANGED, previous->id,
                                    ++event_sequence_, 0));
    }
  }
  focused_ = id;
  if (Node* current = find(focused_)) {
    damage_node(*current);
    if (current->event_mask & kEventFocus) {
      events_.push_back(simple_event(PN_EVENT_FOCUS_CHANGED, current->id,
                                    ++event_sequence_, 1));
    }
  }
  reset_caret_blink();
  paint_dirty_ = true;
}

void Engine::collect_focusable(PnNodeId id, std::vector<PnNodeId>* nodes) const {
  const Node* node = find(id);
  if (!node || !boolean(*node, kPropVisible, true)) return;
  if (is_focusable(node)) nodes->push_back(id);
  for (PnNodeId child : node->children) collect_focusable(child, nodes);
}

void Engine::focus_next(int direction) {
  std::vector<PnNodeId> nodes;
  if (Node* scope = active_focus_scope()) {
    collect_focusable(scope->id, &nodes);
    if (nodes.size() > 1) {
      nodes.erase(std::remove(nodes.begin(), nodes.end(), scope->id), nodes.end());
    }
  } else {
    collect_focusable(PN_UI_ROOT_ID, &nodes);
  }
  if (nodes.empty()) {
    set_focus(0);
    return;
  }
  auto it = std::find(nodes.begin(), nodes.end(), focused_);
  size_t index = 0;
  if (it != nodes.end()) {
    size_t current = static_cast<size_t>(std::distance(nodes.begin(), it));
    index = direction > 0 ? (current + 1) % nodes.size()
                          : (current + nodes.size() - 1) % nodes.size();
  } else if (direction < 0) {
    index = nodes.size() - 1;
  }
  focus_visible_ = true;
  set_focus(nodes[index]);
  sync_focus_scope();
}

PnStatus Engine::focus_node(PnNodeId id, PnUiError* error) {
  layout();
  if (id != 0) {
    Node* target = find(id);
    if (!target) return fail(error, PN_E_STALE_NODE, 0, "focus target is stale");
    if (!is_focusable(target)) {
      return fail(error, PN_E_INVALID_ARGUMENT, 0, "node is not focusable");
    }
  }
  focus_visible_ = true;
  set_focus(id);
  reset_caret_blink();
  sync_focus_scope();
  return PN_OK;
}

void Engine::collect_event_chain(PnNodeId target, uint32_t mask_bit,
                                 std::vector<PnNodeId>* chain) const {
  chain->clear();
  PnNodeId current = target;
  size_t steps = 0;
  while (current && steps <= nodes_.size()) {
    const Node* node = find(current);
    if (!node) break;
    if (node->event_mask & mask_bit) chain->push_back(current);
    if (!node->parent || node->parent == current) break;
    current = node->parent;
    ++steps;
  }
}

void Engine::emit_bubbling(const EventData& base, PnNodeId target,
                           uint32_t mask_bit) {
  std::vector<PnNodeId> chain;
  collect_event_chain(target, mask_bit, &chain);
  if (chain.empty()) return;
  uint64_t sequence = ++event_sequence_;
  for (PnNodeId id : chain) {
    EventData copy = base;
    copy.node = id;
    copy.sequence = sequence;
    events_.push_back(std::move(copy));
  }
}

void Engine::emit_pointer_event(uint32_t input_type, float x, float y,
                                uint32_t button, uint32_t modifiers,
                                PnNodeId target_override) {
  PnNodeId target = target_override;
  if (!target) {
    if (pointer_capture_node_ && find(pointer_capture_node_)) {
      target = pointer_capture_node_;
    } else if (Node* hit = hit_test(x, y)) {
      target = hit->id;
    }
  }
  if (!target || !find(target)) return;
  EventData event = simple_event(PN_EVENT_POINTER, target, 0);
  event.detail = ((modifiers & 0xFFFFu) << 16) | ((button & 0xFFu) << 8) |
                 (input_type & 0xFFu);
  event.value.type = PN_VALUE_POINT;
  event.value.point_x = x;
  event.value.point_y = y;
  emit_bubbling(event, target, kEventPointer);
}

bool Engine::in_subtree(PnNodeId node_id, PnNodeId ancestor_id) const {
  if (node_id == 0 || ancestor_id == 0) return false;
  PnNodeId current = node_id;
  size_t steps = 0;
  while (current && steps <= nodes_.size()) {
    if (current == ancestor_id) return true;
    const Node* node = find(current);
    if (!node || !node->parent || node->parent == current) break;
    current = node->parent;
    ++steps;
  }
  return false;
}

Node* Engine::active_focus_scope() {
  sync_overlay_sequences();
  Node* best = nullptr;
  std::function<void(Node*)> walk = [&](Node* node) {
    if (!node || !boolean(*node, kPropVisible, true)) return;
    if (node->id != PN_UI_ROOT_ID && boolean(*node, kPropFocusScope, false)) {
      if (!best) {
        best = node;
      } else {
        int zb = static_cast<int>(number(*best, kPropZIndex, 0));
        int zn = static_cast<int>(number(*node, kPropZIndex, 0));
        if (zn > zb || (zn == zb && node->overlay_seq >= best->overlay_seq)) {
          best = node;
        }
      }
    }
    for (Node* child : ordered_children(*node)) walk(child);
  };
  if (Node* root = find(PN_UI_ROOT_ID)) walk(root);
  return best;
}

void Engine::sync_focus_scope() {
  auto focus_into_scope = [&](Node* target_scope) {
    std::vector<PnNodeId> focusables;
    collect_focusable(target_scope->id, &focusables);
    PnNodeId pick = target_scope->id;
    for (PnNodeId id : focusables) {
      if (id != target_scope->id) {
        pick = id;
        break;
      }
    }
    set_focus(pick);
  };

  Node* scope = active_focus_scope();
  PnNodeId next_scope = scope ? scope->id : 0;
  if (next_scope != focus_scope_) {
    PnNodeId restore_focus = 0;
    bool have_restore = false;
    int existing_index = -1;
    if (next_scope != 0) {
      for (int i = static_cast<int>(focus_scope_stack_.size()) - 1; i >= 0; --i) {
        if (focus_scope_stack_[i].first == next_scope) {
          existing_index = i;
          break;
        }
      }
    }

    if (next_scope == 0) {
      while (!focus_scope_stack_.empty()) {
        restore_focus = focus_scope_stack_.back().second;
        have_restore = true;
        focus_scope_stack_.pop_back();
      }
    } else if (existing_index >= 0) {
      while (static_cast<int>(focus_scope_stack_.size()) > existing_index + 1) {
        restore_focus = focus_scope_stack_.back().second;
        have_restore = true;
        focus_scope_stack_.pop_back();
      }
    } else {
      focus_scope_stack_.emplace_back(next_scope, focused_);
    }
    focus_scope_ = next_scope;

    if (next_scope != 0) {
      if (have_restore && restore_focus && is_focusable(find(restore_focus)) &&
          in_subtree(restore_focus, next_scope)) {
        set_focus(restore_focus);
      } else if (!in_subtree(focused_, next_scope)) {
        focus_into_scope(scope);
      }
    } else if (have_restore && restore_focus && is_focusable(find(restore_focus))) {
      set_focus(restore_focus);
    } else if (focused_ && !is_focusable(find(focused_))) {
      set_focus(0);
    }
  }
  if (focus_scope_ != 0 && !in_subtree(focused_, focus_scope_)) {
    if (Node* active = find(focus_scope_)) focus_into_scope(active);
  }
}

void Engine::reset_caret_blink() {
  caret_blink_on_ = true;
  caret_blink_deadline_ms_ = steady_now_ms() + kCaretBlinkMs;
}

void Engine::update_caret_blink() {
  uint64_t now = steady_now_ms();
  if (!should_blink_caret()) {
    if (!caret_blink_on_) {
      caret_blink_on_ = true;
      if (Node* focused = find(focused_)) damage_node(*focused);
    }
    caret_blink_deadline_ms_ = 0;
    return;
  }
  if (caret_blink_deadline_ms_ == 0) {
    caret_blink_on_ = true;
    caret_blink_deadline_ms_ = now + kCaretBlinkMs;
    return;
  }
  if (now >= caret_blink_deadline_ms_) {
    caret_blink_on_ = !caret_blink_on_;
    caret_blink_deadline_ms_ = now + kCaretBlinkMs;
    if (Node* focused = find(focused_)) damage_node(*focused);
  }
}

bool Engine::should_blink_caret() const {
  if (!window_focused_ || focused_ == 0) return false;
  const Node* node = find(focused_);
  return node && node->kind == kTextInput && is_enabled(node) &&
         !has_selection(*node);
}

uint64_t Engine::next_frame_delay_ns() {
  if (has_active_progress_frame() || has_active_transitions()) {
    return 16 * 1000000ull;
  }
  if (!should_blink_caret()) return 0;
  uint64_t now = steady_now_ms();
  if (caret_blink_deadline_ms_ == 0) return kCaretBlinkMs * 1000000ull;
  if (now >= caret_blink_deadline_ms_) return 16 * 1000000ull;
  return (caret_blink_deadline_ms_ - now) * 1000000ull;
}

uint32_t Engine::cursor_at(float x, float y) {
  Node* hit = hit_test(x, y);
  if (!hit) return PN_CURSOR_DEFAULT;
  size_t steps = 0;
  for (Node* cur = hit; cur && steps <= nodes_.size(); ++steps) {
    double explicit_cursor = number(*cur, kPropCursor, 0.0);
    if (explicit_cursor > 0) return static_cast<uint32_t>(explicit_cursor);
    if (!cur->parent || cur->parent == cur->id) break;
    cur = find(cur->parent);
  }
  if (hit->kind == kTextInput ||
      ((hit->kind == kText || hit->kind == kRichText) &&
       boolean(*hit, kPropSelectable, false))) {
    return is_enabled(hit) ? PN_CURSOR_TEXT : PN_CURSOR_DEFAULT;
  }
  if (is_button(hit) || clickable_ancestor(hit->id) != 0) return PN_CURSOR_POINTER;
  return PN_CURSOR_DEFAULT;
}

PnNodeId Engine::clickable_ancestor(PnNodeId id) const {
  PnNodeId current = id;
  size_t steps = 0;
  while (current && steps <= nodes_.size()) {
    const Node* node = find(current);
    if (!node) return 0;
    if ((node->event_mask & kEventClick) && is_enabled(node)) return current;
    if (!node->parent || node->parent == current) break;
    current = node->parent;
    ++steps;
  }
  return 0;
}

void Engine::emit_change(Node& node) {
  if (node.event_mask & kEventChange) {
    events_.push_back(
        string_event(PN_EVENT_CHANGE, node.id, ++event_sequence_, text(node)));
  }
  reset_caret_blink();
  mark_subtree_layout_dirty(node);
  damage_node(node);
}

std::string Engine::filter_input_text(const Node& node,
                                     const std::string& input_text) const {
  std::string filtered;
  if (!boolean(node, kPropMultiline, false)) {
    for (unsigned char ch : input_text) {
      if (ch >= 32 && ch != 127) filtered.push_back(static_cast<char>(ch));
    }
    return filtered;
  }
  int spaces = std::clamp(static_cast<int>(number(node, kPropTabWidth, 4.0)), 1, 32);
  std::string normalized;
  normalized.reserve(input_text.size());
  for (size_t i = 0; i < input_text.size(); ++i) {
    unsigned char ch = static_cast<unsigned char>(input_text[i]);
    if (ch == '\r') {
      if (i + 1 < input_text.size() && input_text[i + 1] == '\n') ++i;
      normalized.push_back('\n');
    } else {
      normalized.push_back(static_cast<char>(ch));
    }
  }
  for (unsigned char ch : normalized) {
    if (ch == '\n' || (ch >= 32 && ch != 127)) {
      filtered.push_back(static_cast<char>(ch));
    } else if (ch == '\t') {
      filtered.append(static_cast<size_t>(spaces), ' ');
    }
  }
  return filtered;
}

void Engine::insert_text(Node& node, const std::string& input_text,
                         PnUiFeedback* feedback) {
  if (node.kind != kTextInput || boolean(node, kPropReadOnly, false) ||
      !is_enabled(&node)) {
    return;
  }
  std::string filtered = filter_input_text(node, input_text);
  if (filtered.empty()) return;
  push_undo(node);
  node.composition.clear();
  node.composition_cursor = 0;
  erase_selection(node);
  node.properties[kPropText].type = PN_VALUE_STRING;
  std::string& content = node.properties[kPropText].string;
  content.insert(node.caret, filtered);
  node.caret = node.anchor = node.caret + filtered.size();
  node.goal_x = -1.0f;
  node.caret_scroll_pending = true;
  emit_change(node);
  if (feedback) feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
}

bool Engine::indent_multiline(Node& node, bool outdent, int spaces) {
  spaces = std::clamp(spaces, 1, 32);
  node.properties[kPropText].type = PN_VALUE_STRING;
  std::string& content = node.properties[kPropText].string;
  if (!outdent) {
    std::string pad(static_cast<size_t>(spaces), ' ');
    push_undo(node);
    node.composition.clear();
    node.composition_cursor = 0;
    erase_selection(node);
    content.insert(node.caret, pad);
    node.caret = node.anchor = node.caret + pad.size();
    node.goal_x = -1.0f;
    node.caret_scroll_pending = true;
    return true;
  }
  if (content.empty()) return false;
  size_t sel_start = std::min({node.caret, node.anchor, content.size()});
  size_t sel_end = std::min(std::max(node.caret, node.anchor), content.size());
  size_t block_start = 0;
  if (sel_start > 0) {
    size_t nl = content.rfind('\n', sel_start - 1);
    block_start = nl == std::string::npos ? 0 : nl + 1;
  }
  size_t scan_end = sel_end;
  if (sel_end > sel_start && scan_end > 0 && content[scan_end - 1] == '\n') --scan_end;
  size_t next_nl = content.find('\n', scan_end);
  size_t block_end = next_nl == std::string::npos ? content.size() : next_nl;

  struct LineEdit {
    size_t orig_start;
    size_t orig_end;
    size_t removed;
    size_t new_start;
  };
  std::vector<LineEdit> edits;
  std::string new_block;
  size_t cursor = block_start;
  size_t new_cursor = block_start;
  while (true) {
    size_t nl = content.find('\n', cursor);
    size_t line_end = (nl == std::string::npos || nl > block_end) ? block_end : nl;
    size_t removed = 0;
    if (cursor < line_end && content[cursor] == '\t') {
      removed = 1;
    } else {
      while (removed < static_cast<size_t>(spaces) &&
             cursor + removed < line_end && content[cursor + removed] == ' ') {
        ++removed;
      }
    }
    edits.push_back(LineEdit{cursor, line_end, removed, new_cursor});
    new_block.append(content, cursor + removed, line_end - cursor - removed);
    new_cursor += line_end - cursor - removed;
    if (line_end >= block_end) break;
    new_block.push_back('\n');
    new_cursor += 1;
    cursor = line_end + 1;
  }

  std::string old_block = content.substr(block_start, block_end - block_start);
  if (new_block == old_block) return false;

  auto map_pos = [&](size_t pos) -> size_t {
    pos = std::clamp(pos, block_start, block_end);
    for (const LineEdit& e : edits) {
      if (pos <= e.orig_end) {
        size_t local = pos - e.orig_start;
        return e.new_start + (local <= e.removed ? 0 : local - e.removed);
      }
    }
    return block_start + new_block.size();
  };

  size_t new_caret = map_pos(node.caret);
  size_t new_anchor = map_pos(node.anchor);
  push_undo(node);
  content.replace(block_start, block_end - block_start, new_block);
  node.caret = new_caret;
  node.anchor = new_anchor;
  node.composition.clear();
  node.composition_cursor = 0;
  node.goal_x = -1.0f;
  node.caret_scroll_pending = true;
  return true;
}

void Engine::queue_key(Node& node, uint32_t key, uint32_t modifiers,
                       PnUiFeedback* feedback) {
  if (!is_enabled(&node)) return;
  bool changed = false;
  bool handled = false;
  bool shift = (modifiers & kModShift) != 0;
  bool ctrl = (modifiers & kModCtrl) != 0;
  size_t old_caret = node.caret;
  size_t old_anchor = node.anchor;
  if (node.kind == kTextInput) {
    std::string& content = node.properties[kPropText].string;
    node.caret = std::min(node.caret, content.size());
    node.anchor = std::min(node.anchor, content.size());
    old_caret = node.caret;
    old_anchor = node.anchor;
    uint32_t key_upper = (key >= 'a' && key <= 'z') ? key - 32 : key;
    bool read_only = boolean(node, kPropReadOnly, false);
    bool multiline = boolean(node, kPropMultiline, false);
    if (ctrl && key_upper == 'A') {
      node.anchor = 0;
      node.caret = content.size();
      handled = true;
    } else if (ctrl && key_upper == 'C') {
      if (has_selection(node)) renderer_->set_clipboard_text(selected_text(node));
      handled = true;
    } else if (ctrl && key_upper == 'X') {
      if (!read_only && has_selection(node)) {
        renderer_->set_clipboard_text(selected_text(node));
        push_undo(node);
        erase_selection(node);
        node.composition.clear();
        node.composition_cursor = 0;
        changed = true;
      }
      handled = true;
    } else if (ctrl && key_upper == 'V') {
      if (!read_only) {
        std::string filtered = filter_input_text(node, renderer_->clipboard_text());
        if (!filtered.empty()) {
          push_undo(node);
          node.composition.clear();
          node.composition_cursor = 0;
          erase_selection(node);
          content.insert(node.caret, filtered);
          node.caret = node.anchor = node.caret + filtered.size();
          changed = true;
        }
      }
      handled = true;
    } else if (ctrl && key_upper == 'Z') {
      if (shift) redo_edit(node);
      else undo_edit(node);
      handled = true;
    } else if (ctrl && key_upper == 'Y') {
      redo_edit(node);
      handled = true;
    } else if (key == 9 && multiline && boolean(node, kPropTabIndent, false)) {
      if (!read_only) {
        int spaces = std::clamp(static_cast<int>(number(node, kPropTabWidth, 4.0)), 1, 32);
        if (indent_multiline(node, shift, spaces)) changed = true;
      }
      handled = true;
    } else if (key == 8) {  // Backspace
      if (!read_only) {
        if (has_selection(node)) {
          push_undo(node);
          changed = erase_selection(node);
        } else if (node.caret > 0) {
          push_undo(node);
          size_t previous = previous_utf8(content, node.caret);
          content.erase(previous, node.caret - previous);
          node.caret = node.anchor = previous;
          changed = true;
        }
        handled = true;
      }
    } else if (key == 46) {  // Delete
      if (!read_only) {
        if (has_selection(node)) {
          push_undo(node);
          changed = erase_selection(node);
        } else if (node.caret < content.size()) {
          push_undo(node);
          size_t next = next_utf8(content, node.caret);
          content.erase(node.caret, next - node.caret);
          changed = true;
        }
        handled = true;
      }
    } else if (key == 37) {  // Left
      size_t target = (!shift && has_selection(node))
                          ? std::min(node.caret, node.anchor)
                          : previous_utf8(content, node.caret);
      node.caret = target;
      if (!shift) node.anchor = target;
      handled = true;
    } else if (key == 39) {  // Right
      size_t target = (!shift && has_selection(node))
                          ? std::max(node.caret, node.anchor)
                          : next_utf8(content, node.caret);
      node.caret = target;
      if (!shift) node.anchor = target;
      handled = true;
    } else if (key == 36) {  // Home
      size_t target = 0;
      if (multiline && !ctrl) {
        size_t pos = std::min(node.caret, content.size());
        size_t nl = pos > 0 ? content.rfind('\n', pos - 1) : std::string::npos;
        target = nl == std::string::npos ? 0 : nl + 1;
      }
      node.caret = target;
      if (!shift) node.anchor = target;
      handled = true;
    } else if (key == 35) {  // End
      size_t target = content.size();
      if (multiline && !ctrl) {
        size_t pos = std::min(node.caret, content.size());
        size_t nl = content.find('\n', pos);
        target = nl == std::string::npos ? content.size() : nl;
      }
      node.caret = target;
      if (!shift) node.anchor = target;
      handled = true;
    } else if ((key == 38 || key == 40) && multiline) {  // Up / Down
      float font_size = static_cast<float>(number(node, kPropFontSize, 16));
      bool wrap = boolean(node, kPropTextWrap, true);
      TextOptions options = text_options_for(node);
      options.wrap = wrap;
      float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
      Size full = renderer_->measure_text_layout(
          content, options, wrap ? visible_w : 1000000.0f);
      Rect box = multiline_content_box(node, full.width, full.height, wrap);
      Rect caret = renderer_->text_caret_rect(content, box, options, node.caret);
      float line_h = options.line_height > 0.0f ? options.line_height : font_size * 1.2f;
      float line_step = std::max(std::max(caret.height, line_h), 1.0f);
      float tx = node.goal_x >= 0.0f ? node.goal_x : caret.x;
      float ty = key == 38 ? (caret.y - line_step)
                           : (caret.y + line_step + 1.0f);
      size_t target = std::min(
          renderer_->hit_test_text_position(content, box, options, tx, ty),
          content.size());
      while (target > 0 && target < content.size() && is_utf8_continuation(content[target])) {
        --target;
      }
      node.goal_x = tx;
      node.caret = target;
      if (!shift) node.anchor = target;
      handled = true;
    } else if (key == 13) {  // Return
      if (multiline) {
        if (ctrl) {
          if (node.event_mask & kEventSubmit) {
            events_.push_back(simple_event(PN_EVENT_SUBMIT, node.id, ++event_sequence_));
          }
        } else if (!read_only) {
          insert_text(node, "\n", feedback);
        }
      } else if (node.event_mask & kEventSubmit) {
        events_.push_back(simple_event(PN_EVENT_SUBMIT, node.id, ++event_sequence_));
      }
      handled = true;
    }
    if (handled && (key != 38 && key != 40)) node.goal_x = -1.0f;
    if (handled) node.caret_scroll_pending = true;
  } else if ((node.kind == kText || node.kind == kRichText) &&
             boolean(node, kPropSelectable, false)) {
    const std::string content = text(node);
    uint32_t key_upper = (key >= 'a' && key <= 'z') ? key - 32 : key;
    if (ctrl && key_upper == 'A') {
      node.anchor = 0;
      node.caret = content.size();
      handled = true;
    } else if (ctrl && key_upper == 'C') {
      if (has_selection(node)) renderer_->set_clipboard_text(selected_text(node));
      handled = true;
    }
  } else if (node.kind == kButton && (key == 13 || key == 32)) {
    if ((node.event_mask & kEventClick) && (modifiers & kModRepeat) == 0) {
      events_.push_back(simple_event(PN_EVENT_CLICK, node.id, ++event_sequence_));
    }
    handled = true;
  }
  if (changed) emit_change(node);
  if (node.kind == kTextInput) {
    if (node.caret != old_caret || node.anchor != old_anchor) {
      reset_caret_blink();
      damage_node(node);
    }
  } else if (handled) {
    damage_node(node);
  }
  emit_bubbling(key_event(node.id, 0, key, modifiers), node.id, kEventKey);
  if (feedback && (handled || node.event_mask & kEventKey)) {
    feedback->flags |= PN_FEEDBACK_HANDLED;
  }
}

void Engine::update_text_scroll(Node& node, const std::string& visible_text, float font_size) {
  if (boolean(node, kPropMultiline, false)) {
    update_multiline_scroll(node, visible_text, font_size);
    return;
  }
  float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
  CompositionDisplay display = composition_display(node);
  size_t caret_offset = std::min(display.caret, visible_text.size());
  TextOptions options = text_options_for(node);
  options.wrap = false;
  float full_w = renderer_->measure_text_layout(visible_text, options, 1000000.0f).width;
  float max_scroll = std::max(0.0f, full_w - visible_w + 4.0f);
  node.text_scroll = std::clamp(node.text_scroll, 0.0f, max_scroll);
  Rect zero_box = text_input_box(node, full_w, font_size, 0.0f);
  Rect caret = renderer_->text_caret_rect(visible_text, zero_box, options, caret_offset);
  float inner_x = node.bounds.x + 8.0f;
  float caret_px = caret.x - inner_x;
  if (caret_px - node.text_scroll > visible_w - 2.0f) {
    node.text_scroll = std::min(max_scroll, caret_px - visible_w + 4.0f);
  } else if (caret_px - node.text_scroll < 0.0f) {
    node.text_scroll = std::clamp(std::max(0.0f, caret_px - 4.0f), 0.0f, max_scroll);
  }
}

void Engine::push_undo(Node& node) {
  if (node.undo_stack.size() >= 100) node.undo_stack.erase(node.undo_stack.begin());
  const std::string current = text(node);
  if (!node.undo_stack.empty() && node.undo_stack.back().text == current) {
    node.redo_stack.clear();
    return;
  }
  node.undo_stack.push_back(TextSnapshot{current, node.caret, node.anchor});
  node.redo_stack.clear();
}

void Engine::undo_edit(Node& node) {
  if (node.undo_stack.empty() || boolean(node, kPropReadOnly, false)) return;
  node.redo_stack.push_back(TextSnapshot{text(node), node.caret, node.anchor});
  TextSnapshot snapshot = node.undo_stack.back();
  node.undo_stack.pop_back();
  node.properties[kPropText].type = PN_VALUE_STRING;
  node.properties[kPropText].string = std::move(snapshot.text);
  node.caret = std::min(snapshot.caret, node.properties[kPropText].string.size());
  node.anchor = std::min(snapshot.anchor, node.properties[kPropText].string.size());
  node.composition.clear();
  node.composition_cursor = 0;
  node.goal_x = -1.0f;
  node.caret_scroll_pending = true;
  emit_change(node);
  paint_dirty_ = true;
}

void Engine::redo_edit(Node& node) {
  if (node.redo_stack.empty() || boolean(node, kPropReadOnly, false)) return;
  node.undo_stack.push_back(TextSnapshot{text(node), node.caret, node.anchor});
  TextSnapshot snapshot = node.redo_stack.back();
  node.redo_stack.pop_back();
  node.properties[kPropText].string = std::move(snapshot.text);
  node.caret = std::min(snapshot.caret, node.properties[kPropText].string.size());
  node.anchor = std::min(snapshot.anchor, node.properties[kPropText].string.size());
  node.composition.clear();
  node.composition_cursor = 0;
  node.goal_x = -1.0f;
  node.caret_scroll_pending = true;
  emit_change(node);
  paint_dirty_ = true;
}

std::string Engine::selected_text(const Node& node) const {
  if (!has_selection(node)) return {};
  const std::string content = text(node);
  size_t start = std::min(node.caret, node.anchor);
  size_t end = std::max(node.caret, node.anchor);
  start = std::min(start, content.size());
  end = std::min(end, content.size());
  return content.substr(start, end - start);
}

void Engine::update_multiline_scroll(Node& node, const std::string& visible_text,
                                     float font_size) {
  (void)font_size;
  bool wrap = boolean(node, kPropTextWrap, true);
  TextOptions options = text_options_for(node);
  options.wrap = wrap;
  float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
  float visible_h = std::max(1.0f, node.bounds.height - 16.0f);
  Size full = renderer_->measure_text_layout(
      visible_text, options, wrap ? visible_w : 1000000.0f);
  float max_sx = wrap ? 0.0f : std::max(0.0f, full.width - visible_w);
  float max_sy = std::max(0.0f, full.height - visible_h + 2.0f);
  node.text_scroll = std::clamp(node.text_scroll, 0.0f, max_sx);
  node.text_scroll_y = std::clamp(node.text_scroll_y, 0.0f, max_sy);
  if (!wrap) {
    if (max_sx == 0.0f) node.text_scroll = 0.0f;
  } else {
    node.text_scroll = 0.0f;
  }
  if (!node.caret_scroll_pending) return;

  Rect box0{node.bounds.x + 8.0f, node.bounds.y + 8.0f,
            multiline_content_box(node, full.width, full.height, wrap).width,
            multiline_content_box(node, full.width, full.height, wrap).height};
  size_t caret_off = std::min(node.caret, visible_text.size());
  Rect caret = renderer_->text_caret_rect(visible_text, box0, options, caret_off);
  float inner_x = node.bounds.x + 8.0f;
  float inner_y = node.bounds.y + 8.0f;
  float cx = caret.x - inner_x;
  float cy = caret.y - inner_y;
  float ch = std::max(1.0f, caret.height);
  if (cy - node.text_scroll_y < 0.0f) {
    node.text_scroll_y = std::max(0.0f, cy - 2.0f);
  } else if (cy + ch - node.text_scroll_y > visible_h) {
    node.text_scroll_y = std::clamp(cy + ch - visible_h + 2.0f, 0.0f, max_sy);
  }
  if (!wrap) {
    if (cx - node.text_scroll < 0.0f) {
      node.text_scroll = std::max(0.0f, cx - 4.0f);
    } else if (cx + 2.0f - node.text_scroll > visible_w) {
      node.text_scroll = std::clamp(cx + 2.0f - visible_w, 0.0f, max_sx);
    }
  }
  node.caret_scroll_pending = false;
}

size_t Engine::caret_offset_at_point(Node& node, float x, float y) {
  const std::string content = text(node);
  CompositionDisplay display = composition_display(node);
  float font_size = static_cast<float>(number(node, kPropFontSize, 16));
  bool multiline = boolean(node, kPropMultiline, false);
  update_text_scroll(node, display.text, font_size);
  TextOptions options = text_options_for(node);
  options.wrap = multiline ? boolean(node, kPropTextWrap, true) : false;
  float max_w = options.wrap ? std::max(1.0f, node.bounds.width - 16.0f) : 1000000.0f;
  Size full = renderer_->measure_text_layout(display.text, options, max_w);
  Rect box = multiline
                 ? multiline_content_box(node, full.width, full.height, options.wrap)
                 : text_input_box(node, full.width, font_size, node.text_scroll);
  float local_y = multiline ? y : box.y + box.height * 0.5f;
  size_t best = renderer_->hit_test_text_position(display.text, box, options, x, local_y);
  best = std::min(best, display.text.size());
  if (node.composition.empty()) return std::min(best, content.size());

  size_t comp_start = has_selection(node) ? std::min(node.caret, node.anchor) : node.caret;
  comp_start = std::min(comp_start, content.size());
  size_t comp_end = comp_start + node.composition.size();
  if (best <= comp_start) return std::min(best, content.size());
  if (best >= comp_end) return std::min(best - node.composition.size(), content.size());
  return comp_start;
}

void Engine::set_caret_from_point(Node& node, float x, float y) {
  if (node.kind != kTextInput) return;
  size_t offset = caret_offset_at_point(node, x, y);
  node.caret = node.anchor = offset;
  node.goal_x = -1.0f;
  node.caret_scroll_pending = true;
  reset_caret_blink();
  damage_node(node);
}

Node* Engine::hit_test(Node& node, float x, float y, const Rect& clip,
                       bool include_overlays) {
  if (!boolean(node, kPropVisible, true) || !contains(node.bounds, x, y) ||
      !contains(clip, x, y)) {
    return nullptr;
  }
  Rect child_clip = clip;
  if (node.kind == kScroll) {
    Insets pad = insets(node, kPropPadding);
    Rect inner{node.bounds.x + pad.left, node.bounds.y + pad.top,
               std::max(0.0f, node.bounds.width - pad.left - pad.right),
               std::max(0.0f, node.bounds.height - pad.top - pad.bottom)};
    child_clip = intersect_rect(clip, inner);
  }
  (void)include_overlays;
  for (Node* child : ordered_children(node, true)) {
    if (boolean(*child, kPropOverlay, false)) continue;
    if (Node* hit = hit_test(*child, x, y, child_clip, include_overlays)) return hit;
  }
  if (!is_enabled(&node)) return nullptr;
  bool clickable = (node.event_mask & kEventClick) != 0;
  bool selectable_text = (node.kind == kText || node.kind == kRichText) &&
                         boolean(node, kPropSelectable, false);
  return (is_focusable(&node) || is_button(&node) || clickable ||
          selectable_text || (node.event_mask & kEventPointer) != 0)
             ? &node
             : nullptr;
}

Node* Engine::hit_test(float x, float y) {
  Node* root = find(root_child_);
  Rect bounds{0, 0, width_px_ / scale_, height_px_ / scale_};
  std::vector<Node*> overlays = ordered_overlays();
  for (auto it = overlays.rbegin(); it != overlays.rend(); ++it) {
    if (Node* hit = hit_test(**it, x, y, bounds, true)) return hit;
  }
  return root ? hit_test(*root, x, y, bounds, false) : nullptr;
}

bool Engine::set_slider_from_x(Node& node, float x, PnUiFeedback* feedback) {
  double minv = number(node, kPropSliderMin, 0.0);
  double maxv = number(node, kPropSliderMax, 1.0);
  if (maxv <= minv) return false;
  float inset = 10.0f;
  float x0 = node.bounds.x + inset;
  float span = std::max(1.0f, node.bounds.width - 2.0f * inset);
  float ratio = std::clamp((x - x0) / span, 0.0f, 1.0f);
  double v = minv + static_cast<double>(ratio) * (maxv - minv);
  double step = number(node, kPropSliderStep, 0.0);
  if (step > 0.0) {
    v = minv + std::round((v - minv) / step) * step;
    v = std::clamp(v, minv, maxv);
  }
  v = std::round(v * 1e6) / 1e6;
  double old = number(node, kPropSliderValue, minv);
  damage_node(node);
  if (std::abs(v - old) > 1e-9) {
    Value& prop = node.properties[kPropSliderValue];
    prop.type = PN_VALUE_FLOAT64;
    prop.number = v;
    EventData ev = simple_event(PN_EVENT_CHANGE, node.id, ++event_sequence_);
    ev.value.type = PN_VALUE_FLOAT64;
    ev.value.number = v;
    events_.push_back(ev);
  }
  if (feedback) feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
  return true;
}

PnStatus Engine::input(const PnUiInputEvent* event, PnUiFeedback* feedback,
                       PnUiError* error) {
  if (!event || !feedback) return fail(error, PN_E_INVALID_ARGUMENT, 0, "missing input");
  layout();
  feedback->struct_size = sizeof(PnUiFeedback);
  feedback->flags = 0;
  feedback->next_frame_ns = 0;
  feedback->cursor = 0;
  PnNodeId previous_hover = hovered_;
  PnNodeId previous_pressed = pressed_;
  PnNodeId previous_focus = focused_;
  Node* hit = hit_test(event->x, event->y);

  if (event->type == PN_INPUT_POINTER_MOVE || event->type == PN_INPUT_POINTER_DOWN ||
      event->type == PN_INPUT_POINTER_UP || event->type == PN_INPUT_WHEEL) {
    last_pointer_x_ = event->x;
    last_pointer_y_ = event->y;
  }
  if (event->type == PN_INPUT_POINTER_DOWN) {
    emit_pointer_event(PN_INPUT_POINTER_DOWN, event->x, event->y, event->button,
                       event->modifiers);
    if (hit && bar_drag_node_ == 0 && hit->kind != kSlider) {
      std::vector<PnNodeId> chain;
      collect_event_chain(hit->id, kEventPointer, &chain);
      if (!chain.empty()) {
        pointer_capture_node_ = hit->id;
        feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER;
      }
    }
  } else if (event->type == PN_INPUT_POINTER_MOVE) {
    emit_pointer_event(PN_INPUT_POINTER_MOVE, event->x, event->y, 0,
                       event->modifiers);
  } else if (event->type == PN_INPUT_POINTER_UP) {
    emit_pointer_event(PN_INPUT_POINTER_UP, event->x, event->y, event->button,
                       event->modifiers);
    if (pointer_capture_node_ != 0) {
      pointer_capture_node_ = 0;
      feedback->flags |= PN_FEEDBACK_RELEASE_POINTER;
    }
  } else if (event->type == PN_INPUT_POINTER_CANCEL) {
    emit_pointer_event(PN_INPUT_POINTER_CANCEL, event->x, event->y, 0,
                       event->modifiers);
    pointer_capture_node_ = 0;
  }

  if (event->type == PN_INPUT_WHEEL) {
    float dx = event->delta_x, dy = event->delta_y;
    if ((event->modifiers & kModShift) != 0 && dx == 0.0f) {
      dx = dy;
      dy = 0.0f;
    }
    Rect screen{0, 0, width_px_ / scale_, height_px_ / scale_};
    bool scrolled = false;
    std::vector<Node*> overlays = ordered_overlays();
    for (auto it = overlays.rbegin(); it != overlays.rend() && !scrolled; ++it) {
      scrolled = scroll_wheel(**it, event->x, event->y, screen, dx, dy, true);
    }
    if (hit && hit->kind == kTextInput && is_enabled(hit) &&
        boolean(*hit, kPropMultiline, false)) {
      bool wrap = boolean(*hit, kPropTextWrap, true);
      TextOptions options = text_options_for(*hit);
      options.wrap = wrap;
      float visible_w = std::max(1.0f, hit->bounds.width - 16.0f);
      float visible_h = std::max(1.0f, hit->bounds.height - 16.0f);
      Size full = renderer_->measure_text_layout(
          text(*hit), options, wrap ? visible_w : 1000000.0f);
      float max_sx = wrap ? 0.0f : std::max(0.0f, full.width - visible_w);
      float max_sy = std::max(0.0f, full.height - visible_h + 2.0f);
      float next_x = hit->text_scroll;
      float next_y = hit->text_scroll_y;
      if (std::abs(dy) > 0.0f && max_sy > 0.0f) {
        next_y = std::clamp(next_y + dy, 0.0f, max_sy);
      }
      if (std::abs(dx) > 0.0f && max_sx > 0.0f) {
        next_x = std::clamp(next_x + dx, 0.0f, max_sx);
      } else if (std::abs(dy) > 0.0f && max_sy <= 0.0f && max_sx > 0.0f) {
        next_x = std::clamp(next_x + dy, 0.0f, max_sx);
      }
      if (next_x != hit->text_scroll || next_y != hit->text_scroll_y) {
        hit->text_scroll = next_x;
        hit->text_scroll_y = next_y;
        damage_node(*hit);
        scrolled = true;
      }
    }
    if (!scrolled) {
      if (Node* root_node = find(root_child_)) {
        scrolled = scroll_wheel(*root_node, event->x, event->y, screen, dx, dy, false);
      }
    }
    if (scrolled) feedback->flags |= PN_FEEDBACK_HANDLED;
  } else if (event->type == PN_INPUT_POINTER_MOVE && slider_drag_node_ != 0) {
    if (Node* snode = find(slider_drag_node_)) {
      if (is_enabled(snode)) set_slider_from_x(*snode, event->x, feedback);
    }
  } else if (event->type == PN_INPUT_POINTER_MOVE && bar_drag_node_ != 0) {
    if (Node* bar_node = find(bar_drag_node_)) {
      Insets padding = insets(*bar_node, kPropPadding);
      Rect inner{bar_node->bounds.x + padding.left, bar_node->bounds.y + padding.top,
                 std::max(0.0f, bar_node->bounds.width - padding.left - padding.right),
                 std::max(0.0f, bar_node->bounds.height - padding.top - padding.bottom)};
      Rect v_thumb, h_thumb;
      scrollbar_parts(*bar_node, inner, &v_thumb, &h_thumb);
      float pos = bar_drag_vertical_ ? event->y : event->x;
      float origin = bar_drag_vertical_ ? inner.y : inner.x;
      float view_len = bar_drag_vertical_ ? inner.height : inner.width;
      float thumb_len = bar_drag_vertical_ ? v_thumb.height : h_thumb.width;
      float travel = view_len - thumb_len;
      float max_s = bar_drag_vertical_
                        ? std::max(0.0f, bar_node->content_size.height - inner.height)
                        : std::max(0.0f, bar_node->content_size.width - inner.width);
      float thumb_start = travel > 0.0f ? pos - origin - bar_drag_grab_offset_ : 0.0f;
      float value = travel > 0.0f ? (thumb_start / travel) * max_s : 0.0f;
      if (bar_drag_vertical_) {
        set_scroll_offset(*bar_node, bar_node->scroll_x, value, feedback);
      } else {
        set_scroll_offset(*bar_node, value, bar_node->scroll_y, feedback);
      }
      feedback->flags |= PN_FEEDBACK_HANDLED;
    } else {
      bar_drag_node_ = 0;
    }
  } else if (event->type == PN_INPUT_POINTER_LEAVE) {
    hovered_ = 0;
    update_bar_hover(-1.0f, -1.0f);
  } else if (event->type == PN_INPUT_POINTER_MOVE) {
    hovered_ = hit ? hit->id : 0;
    if (selecting_) {
      Node* selected_node = find(selecting_);
      if (selected_node && selected_node->kind == kTextInput && focused_ == selecting_) {
        selected_node->caret = caret_offset_at_point(*selected_node, event->x, event->y);
        selected_node->caret_scroll_pending = true;
        damage_node(*selected_node);
        feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
      } else if (selected_node &&
                 (selected_node->kind == kText || selected_node->kind == kRichText) &&
                 boolean(*selected_node, kPropSelectable, false)) {
        std::string content = text(*selected_node);
        size_t pos = renderer_->hit_test_text_position(
            content, selected_node->bounds, text_options_for(*selected_node),
            event->x, event->y);
        selected_node->caret = std::min(pos, content.size());
        damage_node(*selected_node);
        feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
      } else {
        selecting_ = 0;
      }
    }
    update_bar_hover(event->x, event->y);
  } else if (event->type == PN_INPUT_POINTER_DOWN && event->button == 1 &&
             hit && hit->kind == kSlider && is_enabled(hit)) {
    focus_visible_ = false;
    pressed_ = 0;
    selecting_ = 0;
    bar_drag_node_ = 0;
    slider_drag_node_ = hit->id;
    set_focus(hit->id);
    hovered_ = hit->id;
    set_slider_from_x(*hit, event->x, feedback);
    feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER | PN_FEEDBACK_HANDLED;
  } else if (event->type == PN_INPUT_POINTER_DOWN && event->button == 1) {
    focus_visible_ = false;
    if (focused_) {
      if (Node* prev_focused = find(focused_)) damage_node(*prev_focused);
    }
    selecting_ = 0;
    bool handled_bar = false;
    if (Node* root_node = find(root_child_)) {
      Rect bounds{0, 0, width_px_ / scale_, height_px_ / scale_};
      bool vertical = true;
      Rect thumb, inner;
      Node* bar_node = nullptr;
      std::vector<Node*> overlays = ordered_overlays();
      for (auto it = overlays.rbegin(); it != overlays.rend() && !bar_node; ++it) {
        bar_node = scrollbar_hit(**it, event->x, event->y, bounds, &vertical,
                                  &thumb, &inner, true);
      }
      if (!bar_node) {
        bar_node = scrollbar_hit(*root_node, event->x, event->y, bounds, &vertical,
                                  &thumb, &inner, false);
      }
      if (bar_node) {
        handled_bar = true;
        pressed_ = 0;
        Rect grab{thumb.x - 4.0f, thumb.y, thumb.width + 8.0f, thumb.height};
        if (vertical) grab = Rect{thumb.x - 5.0f, thumb.y, thumb.width + 10.0f, thumb.height};
        else grab = Rect{thumb.x, thumb.y - 5.0f, thumb.width, thumb.height + 10.0f};
        if (contains(grab, event->x, event->y)) {
          bar_drag_node_ = bar_node->id;
          bar_drag_vertical_ = vertical;
          bar_drag_grab_offset_ =
              vertical ? (event->y - thumb.y) : (event->x - thumb.x);
          bar_node->drag_vbar = vertical;
          bar_node->drag_hbar = !vertical;
          bar_node->hover_vbar = false;
          bar_node->hover_hbar = false;
          bar_hover_node_ = 0;
          feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER;
        } else {
          float page = (vertical ? inner.height : inner.width) * 0.85f;
          bool before = vertical ? (event->y < thumb.y) : (event->x < thumb.x);
          float delta = before ? -page : page;
          if (vertical) {
            set_scroll_offset(*bar_node, bar_node->scroll_x,
                              bar_node->scroll_y + delta, feedback);
          } else {
            set_scroll_offset(*bar_node, bar_node->scroll_x + delta,
                              bar_node->scroll_y, feedback);
          }
        }
        damage_node(*bar_node);
        feedback->flags |= PN_FEEDBACK_HANDLED;
      }
    }
    if (!handled_bar) {
      if (hit) {
        set_focus(hit->id);
        hovered_ = hit->id;
        PnNodeId click_id = clickable_ancestor(hit->id);
        if (click_id != 0 || is_button(hit)) {
          pressed_ = click_id != 0 ? click_id : hit->id;
          feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER;
        } else if (hit->kind == kTextInput) {
          set_caret_from_point(*hit, event->x, event->y);
          selecting_ = hit->id;
          feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER;
        } else if ((hit->kind == kText || hit->kind == kRichText) &&
                   boolean(*hit, kPropSelectable, false)) {
          std::string content = text(*hit);
          size_t pos = renderer_->hit_test_text_position(
              content, hit->bounds, text_options_for(*hit), event->x, event->y);
          hit->caret = hit->anchor = std::min(pos, content.size());
          selecting_ = hit->id;
          feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER | PN_FEEDBACK_HANDLED;
          damage_node(*hit);
        }
      } else {
        pressed_ = 0;
        set_focus(0);
      }
      feedback->flags |= PN_FEEDBACK_HANDLED;
    }
  } else if (event->type == PN_INPUT_POINTER_UP && slider_drag_node_ != 0) {
    slider_drag_node_ = 0;
    feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_RELEASE_POINTER;
  } else if (event->type == PN_INPUT_POINTER_UP && bar_drag_node_ != 0) {
    if (Node* bar_node = find(bar_drag_node_)) {
      bar_node->drag_vbar = false;
      bar_node->drag_hbar = false;
      damage_node(*bar_node);
    }
    bar_drag_node_ = 0;
    update_bar_hover(event->x, event->y);
    feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_RELEASE_POINTER;
  } else if (event->type == PN_INPUT_POINTER_UP && event->button == 1 && pressed_) {
    PnNodeId activated = pressed_;
    pressed_ = 0;
    feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_RELEASE_POINTER;
    Node* source = find(activated);
    if (source && (source->event_mask & kEventClick) && hit &&
        (hit->id == activated || in_subtree(hit->id, activated))) {
      events_.push_back(simple_event(PN_EVENT_CLICK, activated, ++event_sequence_));
    }
  } else if (event->type == PN_INPUT_POINTER_UP && event->button == 1 && selecting_) {
    selecting_ = 0;
    feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_RELEASE_POINTER;
  } else if (event->type == PN_INPUT_POINTER_CANCEL) {
    if (slider_drag_node_) {
      slider_drag_node_ = 0;
      feedback->flags |= PN_FEEDBACK_RELEASE_POINTER;
    }
    if (bar_drag_node_) {
      if (Node* bar_node = find(bar_drag_node_)) {
        bar_node->drag_vbar = false;
        bar_node->drag_hbar = false;
        damage_node(*bar_node);
      }
      bar_drag_node_ = 0;
    }
    pressed_ = 0;
    selecting_ = 0;
    hovered_ = 0;
    feedback->flags |= PN_FEEDBACK_RELEASE_POINTER;
    } else if (event->type == PN_INPUT_FOCUS_IN) {
    window_focused_ = true;
    mark_full_damage();
  } else if (event->type == PN_INPUT_FOCUS_OUT) {
    window_focused_ = false;
    bool had_capture = pressed_ != 0 || selecting_ != 0 || bar_drag_node_ != 0 || slider_drag_node_ != 0;
    pressed_ = 0;
    selecting_ = 0;
    bar_drag_node_ = 0;
    slider_drag_node_ = 0;
    bar_hover_node_ = 0;
    hovered_ = 0;
    if (Node* focused = find(focused_)) {
      focused->composition.clear();
      focused->composition_cursor = 0;
    }
    for (auto& [id, node] : nodes_) {
      (void)id;
      node.hover_vbar = false;
      node.hover_hbar = false;
      node.drag_vbar = false;
      node.drag_hbar = false;
    }
    mark_full_damage();
    if (had_capture) feedback->flags |= PN_FEEDBACK_RELEASE_POINTER;
  } else if (event->type == PN_INPUT_KEY_DOWN) {
    Node* focused = find(focused_);
    bool composing = focused && focused->kind == kTextInput &&
                     !focused->composition.empty();
    if (!composing && event->key == 9) {
      bool tab_indent = focused && focused->kind == kTextInput &&
                        boolean(*focused, kPropMultiline, false) &&
                        boolean(*focused, kPropTabIndent, false) &&
                        !boolean(*focused, kPropReadOnly, false) &&
                        is_enabled(focused);
      if (tab_indent) {
        queue_key(*focused, event->key, event->modifiers, feedback);
      } else {
        focus_next((event->modifiers & kModShift) ? -1 : 1);
        feedback->flags |= PN_FEEDBACK_HANDLED;
      }
    } else if (!composing) {
      Node* target = (focused && is_enabled(focused)) ? focused : find(root_child_);
      if (target) queue_key(*target, event->key, event->modifiers, feedback);
    }
  } else if (event->type == PN_INPUT_KEY_UP) {
    // KEY events are emitted once per keydown; repeat is flagged via kModRepeat.
  } else if (event->type == PN_INPUT_TEXT) {
    if (Node* focused = find(focused_)) {
      std::string input_text = event->text.data && event->text.size
                                   ? std::string(event->text.data, event->text.size)
                                   : std::string();
      insert_text(*focused, input_text, feedback);
    }
  } else if (event->type == PN_INPUT_COMPOSITION) {
    if (Node* focused = find(focused_)) {
      if (focused->kind == kTextInput && is_enabled(focused) &&
          !boolean(*focused, kPropReadOnly, false)) {
        focused->composition = event->text.data && event->text.size
                                   ? std::string(event->text.data, event->text.size)
                                   : std::string();
        focused->composition_cursor = event->key;
        focused->caret_scroll_pending = true;
        reset_caret_blink();
        damage_node(*focused);
        feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
      }
    }
  }
  if (event->type == PN_INPUT_POINTER_DOWN && hit &&
      !(feedback->flags & PN_FEEDBACK_HANDLED)) {
    feedback->flags |= PN_FEEDBACK_HANDLED;
  }
  if (hovered_ != previous_hover) {
    if (Node* prev = find(previous_hover)) damage_node(*prev);
    if (Node* cur = find(hovered_)) damage_node(*cur);
  }
  if (pressed_ != previous_pressed) {
    if (Node* prev = find(previous_pressed)) damage_node(*prev);
    if (Node* cur = find(pressed_)) damage_node(*cur);
  }
  if (focused_ != previous_focus) {
    if (Node* cur = find(focused_)) damage_node(*cur);
  }
  if (paint_dirty_ || full_damage_) {
    feedback->flags |= PN_FEEDBACK_NEEDS_FRAME;
  }
  if (event->type == PN_INPUT_POINTER_LEAVE || last_pointer_x_ < 0) {
    feedback->cursor = PN_CURSOR_DEFAULT;
  } else {
    feedback->cursor = cursor_at(last_pointer_x_, last_pointer_y_);
  }
  feedback->next_frame_ns = next_frame_delay_ns();
  if (!events_.empty()) feedback->flags |= PN_FEEDBACK_HAS_EVENTS;
  return PN_OK;
}

bool Engine::next_event(EventData* event) {
  if (events_.empty()) return false;
  *event = events_.front();
  events_.pop_front();
  return true;
}

PnStatus Engine::node_bounds(PnNodeId id, PnUiRect* out, PnUiError* error) {
  if (!out) return fail(error, PN_E_INVALID_ARGUMENT, 0, "missing bounds output");
  layout();
  const Node* node = find(id);
  if (!node) return fail(error, PN_E_STALE_NODE, 0, "stale node id");
  out->x = node->bounds.x;
  out->y = node->bounds.y;
  out->width = node->bounds.width;
  out->height = node->bounds.height;
  return PN_OK;
}

std::string Engine::snapshot_json(bool full) {
  (void)full;
  layout();
  std::string out = "[";
  bool first = true;
  std::function<void(const Node*, int)> write_node;
  auto escape = [](std::string& target, const std::string& value) {
    target.push_back('"');
    const char hex[] = "0123456789abcdef";
    for (unsigned char ch : value) {
      if (ch == '"' || ch == '\\') {
        target.push_back('\\');
        target.push_back(static_cast<char>(ch));
      } else if (ch < 0x20) {
        target.append("\\u00");
        target.push_back(hex[ch >> 4]);
        target.push_back(hex[ch & 0x0F]);
      } else {
        target.push_back(static_cast<char>(ch));
      }
    }
    target.push_back('"');
  };
  write_node = [&](const Node* node, int depth) {
    if (!node || !boolean(*node, kPropVisible, true)) return;
    std::string role = node->kind == kButton   ? "button"
                       : node->kind == kText || node->kind == kRichText ? "text"
                       : node->kind == kTextInput ? "textbox"
                       : node->kind == kScroll   ? "scroll"
                       : node->kind == kIcon     ? "icon"
                       : node->kind == kImage    ? "image"
                       : node->kind == kProgress ? "progressbar"
                                                 : "group";
    if (const Value* role_prop = property(*node, kPropRole)) {
      if (role_prop->type == PN_VALUE_STRING && !role_prop->string.empty()) {
        role = role_prop->string;
      }
    }
    if (!first) out.push_back(',');
    first = false;
    out.append("{\"id\":");
    out.append(std::to_string(node->id));
    out.append(",\"parent\":");
    out.append(std::to_string(node->parent));
    out.append(",\"depth\":");
    out.append(std::to_string(depth));
    out.append(",\"kind\":");
    out.append(std::to_string(node->kind));
    out.append(",\"role\":");
    escape(out, role);
    out.append(",\"text\":");
    escape(out, text(*node));
    out.append(",\"value\":");
    escape(out, node->kind == kTextInput ? text(*node) : std::string());
    out.append(",\"placeholder\":");
    escape(out, placeholder(*node));
    out.append(",\"bounds\":{");
    out.append("\"x\":");
    out.append(std::to_string(node->bounds.x));
    out.append(",\"y\":");
    out.append(std::to_string(node->bounds.y));
    out.append(",\"width\":");
    out.append(std::to_string(node->bounds.width));
    out.append(",\"height\":");
    out.append(std::to_string(node->bounds.height));
    out.append("},\"enabled\":");
    out.append(boolean(*node, kPropEnabled, true) ? "true" : "false");
    out.append(",\"focusable\":");
    out.append(is_focusable(node) ? "true" : "false");
    out.append(",\"focused\":");
    out.append(focused_ == node->id ? "true" : "false");
    if (property(*node, kPropChecked)) {
      out.append(",\"checked\":");
      out.append(boolean(*node, kPropChecked, false) ? "true" : "false");
    }
    if (property(*node, kPropExpanded)) {
      out.append(",\"expanded\":");
      out.append(boolean(*node, kPropExpanded, false) ? "true" : "false");
    }
    if (property(*node, kPropSelected)) {
      out.append(",\"selected\":");
      out.append(boolean(*node, kPropSelected, false) ? "true" : "false");
    }
    if (property(*node, kPropNumericValue) || node->kind == kProgress || node->kind == kSlider) {
      out.append(",\"numeric_value\":");
      out.append(std::to_string(number(*node,
                                      node->kind == kProgress &&
                                              !property(*node, kPropNumericValue)
                                          ? kPropProgress
                                          : kPropNumericValue,
                                      0)));
    }
    out.append(",\"composing\":");
    out.append(node->composition.empty() ? "false" : "true");
    out.append(",\"scroll_x\":");
    out.append(std::to_string(node->scroll_x));
    out.append(",\"scroll_y\":");
    out.append(std::to_string(node->scroll_y));
    out.push_back('}');
    for (PnNodeId child : node->children) write_node(find(child), depth + 1);
  };
  for (PnNodeId child : find(PN_UI_ROOT_ID)->children) {
    write_node(find(child), 0);
  }
  out.push_back(']');
  return out;
}

PnStatus Engine::caret_rect(PnNodeId id, PnUiRect* out, PnUiError* error) {
  if (!out) return fail(error, PN_E_INVALID_ARGUMENT, 0, "missing caret output");
  layout();
  Node* node = find(id);
  if (!node || node->kind != kTextInput) {
    return fail(error, PN_E_INVALID_ARGUMENT, 0, "node is not a text input");
  }
  float font_size = static_cast<float>(number(*node, kPropFontSize, 16));
  CompositionDisplay display = composition_display(*node);
  bool multiline = boolean(*node, kPropMultiline, false);
  TextOptions options = text_options_for(*node);
  options.wrap = multiline ? boolean(*node, kPropTextWrap, true) : false;
  update_text_scroll(*node, display.text, font_size);
  float max_w = options.wrap ? std::max(1.0f, node->bounds.width - 16.0f) : 1000000.0f;
  Size full = renderer_->measure_text_layout(display.text, options, max_w);
  Rect box = multiline
                 ? multiline_content_box(*node, full.width, full.height, options.wrap)
                 : text_input_box(*node, full.width, font_size, node->text_scroll);
  Rect caret = renderer_->text_caret_rect(display.text, box, options,
                                         std::min(display.caret, display.text.size()));
  float inner_x = node->bounds.x + 8.0f;
  float visible_w = std::max(1.0f, node->bounds.width - 16.0f);
  out->x = std::clamp(caret.x, inner_x, inner_x + visible_w - 1.5f);
  out->y = caret.y;
  out->width = 2;
  out->height = caret.height;
  return PN_OK;
}

PnStatus Engine::text_command(PnNodeId id, int32_t command, int32_t a, int32_t b,
                              const std::string& text_utf8, int32_t* out_value,
                              PnUiError* error) {
  if (!out_value) {
    return fail(error, PN_E_INVALID_ARGUMENT, 0, "missing text command output");
  }
  *out_value = 0;
  Node* node = find(id);
  if (!node || node->kind != kTextInput) {
    return fail(error, PN_E_INVALID_ARGUMENT, 0, "node is not a text input");
  }
  bool read_only = boolean(*node, kPropReadOnly, false);
  std::string& content = node->properties[kPropText].string;
  switch (command) {
    case 1:
      if (!read_only && !node->undo_stack.empty()) {
        undo_edit(*node);
        node->goal_x = -1.0f;
        node->caret_scroll_pending = true;
        damage_node(*node);
        *out_value = 1;
      }
      return PN_OK;
    case 2:
      if (!read_only && !node->redo_stack.empty()) {
        redo_edit(*node);
        node->goal_x = -1.0f;
        node->caret_scroll_pending = true;
        damage_node(*node);
        *out_value = 1;
      }
      return PN_OK;
    case 3:
      node->anchor = 0;
      node->caret = content.size();
      node->composition.clear();
      node->composition_cursor = 0;
      node->caret_scroll_pending = true;
      reset_caret_blink();
      damage_node(*node);
      *out_value = 1;
      return PN_OK;
    case 4: {
      size_t count = codepoint_count_of(content);
      int64_t ca = std::clamp<int64_t>(a, 0, static_cast<int64_t>(count));
      int64_t cb = std::clamp<int64_t>(b, 0, static_cast<int64_t>(count));
      node->anchor = byte_offset_for_chars(content, static_cast<size_t>(ca));
      node->caret = byte_offset_for_chars(content, static_cast<size_t>(cb));
      node->composition.clear();
      node->composition_cursor = 0;
      node->goal_x = -1.0f;
      node->caret_scroll_pending = true;
      reset_caret_blink();
      damage_node(*node);
      *out_value = 1;
      return PN_OK;
    }
    case 5: {
      if (read_only) return PN_OK;
      std::string filtered = filter_input_text(*node, text_utf8);
      if (filtered.empty() && !has_selection(*node)) {
        return PN_OK;
      }
      push_undo(*node);
      node->composition.clear();
      node->composition_cursor = 0;
      erase_selection(*node);
      node->properties[kPropText].type = PN_VALUE_STRING;
      std::string& target = node->properties[kPropText].string;
      target.insert(node->caret, filtered);
      node->caret = node->anchor = node->caret + filtered.size();
      node->goal_x = -1.0f;
      node->caret_scroll_pending = true;
      emit_change(*node);
      paint_dirty_ = true;
      *out_value = 1;
      return PN_OK;
    }
    case 6: {
      if (read_only) return PN_OK;
      std::string filtered = filter_input_text(*node, text_utf8);
      if (filtered == content) return PN_OK;
      push_undo(*node);
      Value& prop = node->properties[kPropText];
      prop.type = PN_VALUE_STRING;
      prop.string = std::move(filtered);
      node->caret = node->anchor = prop.string.size();
      node->composition.clear();
      node->composition_cursor = 0;
      node->goal_x = -1.0f;
      node->caret_scroll_pending = true;
      emit_change(*node);
      paint_dirty_ = true;
      *out_value = 1;
      return PN_OK;
    }
    case 7: {
      if (read_only) return PN_OK;
      size_t count = codepoint_count_of(content);
      int64_t ca = std::clamp<int64_t>(a, 0, static_cast<int64_t>(count));
      int64_t cb = std::clamp<int64_t>(b, 0, static_cast<int64_t>(count));
      size_t ba = byte_offset_for_chars(content, static_cast<size_t>(ca));
      size_t bb = byte_offset_for_chars(content, static_cast<size_t>(cb));
      size_t start = std::min(ba, bb);
      size_t end = std::max(ba, bb);
      std::string filtered = filter_input_text(*node, text_utf8);
      if (start == end && filtered.empty()) return PN_OK;
      push_undo(*node);
      node->properties[kPropText].type = PN_VALUE_STRING;
      content.replace(start, end - start, filtered);
      node->caret = node->anchor = start + filtered.size();
      node->composition.clear();
      node->composition_cursor = 0;
      node->goal_x = -1.0f;
      node->caret_scroll_pending = true;
      emit_change(*node);
      paint_dirty_ = true;
      *out_value = 1;
      return PN_OK;
    }
    case 8:
      *out_value = static_cast<int32_t>(
          codepoint_index_for_byte(content, std::min(node->caret, content.size())));
      return PN_OK;
    case 9:
      *out_value = static_cast<int32_t>(
          codepoint_index_for_byte(content, std::min(node->anchor, content.size())));
      return PN_OK;
    default:
      return fail(error, PN_E_INVALID_ARGUMENT, 0, "unknown text command");
  }
}

const char* message_for(PnStatus status) {
  switch (status) {
    case PN_E_INVALID_ARGUMENT:
      return "invalid argument";
    case PN_E_STALE_NODE:
      return "stale node";
    case PN_E_INVALID_TRANSACTION:
      return "invalid transaction";
    case PN_E_DEVICE_LOST:
      return "graphics device lost";
    default:
      return "native UI operation failed";
  }
}

}  // namespace pywing::ui
