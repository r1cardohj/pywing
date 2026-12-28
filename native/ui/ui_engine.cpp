#include "ui_engine.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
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
constexpr uint32_t kEventClick = 1 << 0;
constexpr uint32_t kEventChange = 1 << 1;
constexpr uint32_t kEventSubmit = 1 << 2;
constexpr uint32_t kEventFocus = 1 << 3;
constexpr uint32_t kEventKey = 1 << 4;

constexpr uint32_t kModShift = 1 << 0;
constexpr uint32_t kModCtrl = 1 << 1;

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
constexpr uint32_t kPropColor = 0x0200;
constexpr uint32_t kPropBackground = 0x0201;
constexpr uint32_t kPropRadius = 0x0202;
constexpr uint32_t kPropText = 0x0300;
constexpr uint32_t kPropFontSize = 0x0301;
constexpr uint32_t kPropPlaceholder = 0x0302;
constexpr uint32_t kPropFocusable = 0x0501;
constexpr uint32_t kPropReadOnly = 0x0502;
constexpr uint32_t kPropScrollAxis = 0x0600;
constexpr uint32_t kPropShowScrollbar = 0x0601;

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
    default:
      return false;
  }
}

bool parse_operations(const uint8_t* data, size_t size,
                      std::vector<Operation>* operations, uint32_t* bad_index) {
  size_t offset = 0;
  while (offset < size) {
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
    operations->push_back(std::move(operation));
    offset += operation_size;
    *bad_index = static_cast<uint32_t>(operations->size());
  }
  return true;
}

const Value* property(const Node& node, uint32_t id) {
  auto it = node.properties.find(id);
  return it == node.properties.end() ? nullptr : &it->second;
}

double number(const Node& node, uint32_t id, double fallback) {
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

std::string text(const Node& node) {
  const Value* value = property(node, kPropText);
  return value && value->type == PN_VALUE_STRING ? value->string : std::string();
}

Color color(const Node& node, uint32_t id, Color fallback) {
  const Value* value = property(node, id);
  return value && value->type == PN_VALUE_COLOR ? value->color : fallback;
}

Length length(const Node& node, uint32_t id) {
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

}  // namespace

Engine::Engine(Renderer* renderer) : renderer_(renderer) {
  Node root;
  root.id = PN_UI_ROOT_ID;
  root.kind = kColumn;
  nodes_.emplace(root.id, std::move(root));
}

Node* Engine::find(PnNodeId id) {
  auto it = nodes_.find(id);
  return it == nodes_.end() ? nullptr : &it->second;
}

const Node* Engine::find(PnNodeId id) const {
  auto it = nodes_.find(id);
  return it == nodes_.end() ? nullptr : &it->second;
}

void Engine::invalidate_layout() {
  layout_dirty_ = true;
  paint_dirty_ = true;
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
  alive.reserve(nodes_.size() + operations.size());
  for (const auto& [id, node] : nodes_) alive.insert(id);
  for (size_t index = 0; index < operations.size(); ++index) {
    const Operation& op = operations[index];
    if (op.opcode == 1) {
      if (op.node <= PN_UI_ROOT_ID || alive.count(op.node) ||
          (op.kind != kColumn && op.kind != kText && op.kind != kButton &&
           op.kind != kTextInput && op.kind != kScroll)) {
        return fail(error, PN_E_INVALID_TRANSACTION, static_cast<uint32_t>(index),
                    "invalid node creation");
      }
      alive.insert(op.node);
      continue;
    }
    if (!alive.count(op.node)) {
      return fail(error, PN_E_STALE_NODE, static_cast<uint32_t>(index), "stale node id");
    }
    if (op.opcode == 2) {
      if (op.node == PN_UI_ROOT_ID) {
        return fail(error, PN_E_INVALID_TRANSACTION, static_cast<uint32_t>(index),
                    "cannot destroy root");
      }
      alive.erase(op.node);
    } else if (op.opcode == 4) {
      std::unordered_set<PnNodeId> unique;
      for (PnNodeId child : op.children) {
        if (child == PN_UI_ROOT_ID || !alive.count(child) || !unique.insert(child).second) {
          return fail(error, PN_E_INVALID_TRANSACTION, static_cast<uint32_t>(index),
                      "invalid child list");
        }
      }
    }
  }

  for (const Operation& op : operations) {
    if (op.opcode == 1) {
      Node node;
      node.id = op.node;
      node.kind = op.kind;
      nodes_.emplace(node.id, std::move(node));
    } else if (op.opcode == 2) {
      Node* node = find(op.node);
      if (node && node->parent) {
        Node* parent = find(node->parent);
        if (parent) {
          parent->children.erase(
              std::remove(parent->children.begin(), parent->children.end(), op.node),
              parent->children.end());
        }
      }
      std::vector<PnNodeId> ids;
      collect_subtree(op.node, &ids);
      for (PnNodeId id : ids) {
        nodes_.erase(id);
        if (hovered_ == id) hovered_ = 0;
        if (pressed_ == id) pressed_ = 0;
      }
      if (root_child_ == op.node) root_child_ = 0;
      bool focused_deleted = false;
      for (PnNodeId id : ids) {
        if (focused_ == id) focused_deleted = true;
      }
      if (focused_deleted) {
        focused_ = 0;
        focus_next(1);
      }
    } else if (op.opcode == 3) {
      root_child_ = op.node;
      Node* root = find(PN_UI_ROOT_ID);
      root->children = {op.node};
      find(op.node)->parent = PN_UI_ROOT_ID;
    } else if (op.opcode == 4) {
      Node* parent = find(op.node);
      for (PnNodeId old_child : parent->children) {
        if (Node* child = find(old_child)) child->parent = 0;
      }
      parent->children = op.children;
      for (PnNodeId child_id : op.children) {
        Node* child = find(child_id);
        if (child->parent && child->parent != op.node) {
          Node* old_parent = find(child->parent);
          if (old_parent) {
            old_parent->children.erase(
                std::remove(old_parent->children.begin(), old_parent->children.end(), child_id),
                old_parent->children.end());
          }
        }
        child->parent = op.node;
      }
    } else if (op.opcode == 5) {
      Node* target = find(op.node);
      const Value* current_text = property(*target, kPropText);
      if (op.property == kPropText && target->kind == kTextInput && current_text &&
          current_text->type == PN_VALUE_STRING && op.value.type == PN_VALUE_STRING &&
          current_text->string == op.value.string) {
        continue;
      }
      target->properties[op.property] = op.value;
      if (op.property == kPropText && target->kind == kTextInput) {
        target->composition.clear();
        target->composition_cursor = 0;
        target->undo_stack.clear();
        target->redo_stack.clear();
        target->caret = target->anchor = text(*target).size();
      }
    } else if (op.opcode == 6) {
      find(op.node)->properties.erase(op.property);
    } else if (op.opcode == 7) {
      find(op.node)->event_mask = op.mask;
    }
  }

  invalidate_layout();
  if (result) {
    result->struct_size = sizeof(PnUiUpdateResult);
    result->change_flags = PN_FEEDBACK_NEEDS_FRAME |
                           (events_.empty() ? 0 : PN_FEEDBACK_HAS_EVENTS);
    result->next_frame_ns = 0;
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
  return PN_OK;
}

Size Engine::measure(Node& node, float available_width, float available_height) {
  float font_size = static_cast<float>(number(node, kPropFontSize, 16));
  Size desired;
  if (node.kind == kText || node.kind == kButton || node.kind == kTextInput) {
    std::string content = node.kind == kTextInput && text(node).empty()
                              ? placeholder(node)
                              : text(node);
    desired = renderer_->measure_text(content, font_size, available_width);
    if (node.kind == kButton) {
      desired.width += 32;
      desired.height = std::max(36.0f, desired.height + 16);
    } else if (node.kind == kTextInput) {
      desired.width = std::max(180.0f, desired.width + 32);
      desired.height = std::max(36.0f, desired.height + 16);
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
    size_t count = 0;
    for (PnNodeId child_id : node.children) {
      Node* child = find(child_id);
      if (!child || !boolean(*child, kPropVisible, true)) continue;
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
  return node.measured;
}

void Engine::arrange(Node& node, const Rect& bounds) {
  node.bounds = bounds;
  if (node.kind == kScroll) {
    arrange_scroll(node, bounds);
    return;
  }
  if (node.kind != kColumn) return;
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
  for (PnNodeId child_id : node.children) {
    Node* child = find(child_id);
    if (!child || !boolean(*child, kPropVisible, true)) continue;
    measure(*child, inner.width, inner.height);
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
      arrange(*item.node, Rect{x, y, width, height});
      cursor += outer + gap + extra_between;
    }
  }
}

void Engine::layout() {
  if (!layout_dirty_) return;
  Node* root = find(PN_UI_ROOT_ID);
  float width = width_px_ / scale_;
  float height = height_px_ / scale_;
  measure(*root, width, height);
  arrange(*root, Rect{0, 0, width, height});
  layout_dirty_ = false;
}

Size Engine::measure_scroll_content(Node& node, float viewport_w, float viewport_h) {
  uint32_t axis = enumeration(node, kPropScrollAxis, 0);
  bool horizontal = axis == 1;
  float child_aw = axis == 0 ? viewport_w : 1000000.0f;
  float child_ah = axis == 1 ? viewport_h : 1000000.0f;
  float total_w = 0, total_h = 0;
  for (PnNodeId id : node.children) {
    Node* child = find(id);
    if (!child || !boolean(*child, kPropVisible, true)) continue;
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
  for (PnNodeId id : node.children) {
    Node* child = find(id);
    if (!child || !boolean(*child, kPropVisible, true)) continue;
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
      if (wl.kind == 0 || wl.kind == 3) {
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
    arrange(*item.node, Rect{item.x - node.scroll_x, item.y - node.scroll_y, item.w, item.h});
  }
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
  Color normal{0.45f, 0.48f, 0.52f, 0.55f};
  Color active{0.34f, 0.37f, 0.42f, 0.85f};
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
  bar_hover_node_ = hover_bar ? hover_bar->id : 0;
  if (changed) paint_dirty_ = true;
}

Node* Engine::scrollbar_hit(Node& node, float x, float y, const Rect& clip,
                            bool* vertical, Rect* out_thumb, Rect* out_inner) {
  if (!boolean(node, kPropVisible, true)) return nullptr;
  Rect visible = intersect_rect(clip, node.bounds);
  if (visible.width <= 0 || visible.height <= 0 || !contains(visible, x, y)) return nullptr;
  const Rect& child_clip = node.kind == kScroll ? visible : clip;
  for (auto it = node.children.rbegin(); it != node.children.rend(); ++it) {
    Node* child = find(*it);
    if (child) {
      if (Node* hit = scrollbar_hit(*child, x, y, child_clip, vertical, out_thumb, out_inner)) {
        return hit;
      }
    }
  }
  if (node.kind != kScroll) return nullptr;
  Insets padding = insets(node, kPropPadding);
  Rect inner{node.bounds.x + padding.left, node.bounds.y + padding.top,
             std::max(0.0f, node.bounds.width - padding.left - padding.right),
             std::max(0.0f, node.bounds.height - padding.top - padding.bottom)};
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
                          float dy) {
  if (!boolean(node, kPropVisible, true)) return false;
  Rect visible = intersect_rect(clip, node.bounds);
  if (visible.width <= 0 || visible.height <= 0 || !contains(visible, x, y)) return false;
  const Rect& child_clip = node.kind == kScroll ? visible : clip;
  for (auto it = node.children.rbegin(); it != node.children.rend(); ++it) {
    Node* child = find(*it);
    if (child && scroll_wheel(*child, x, y, child_clip, dx, dy)) return true;
  }
  if (node.kind != kScroll) return false;

  uint32_t axis = enumeration(node, kPropScrollAxis, 0);
  Insets padding = insets(node, kPropPadding);
  float vw = std::max(1.0f, node.bounds.width - padding.left - padding.right);
  float vh = std::max(1.0f, node.bounds.height - padding.top - padding.bottom);
  float use_dx = (axis == 1 || axis == 2) ? dx : 0.0f;
  float use_dy = (axis == 0 || axis == 2) ? dy : 0.0f;
  if (axis == 1 && use_dx == 0.0f) use_dx = dy;

  float max_sx = std::max(0.0f, node.content_size.width - vw);
  float max_sy = std::max(0.0f, node.content_size.height - vh);
  float next_x = std::clamp(node.scroll_x + use_dx, 0.0f, max_sx);
  float next_y = std::clamp(node.scroll_y + use_dy, 0.0f, max_sy);
  if (std::abs(next_x - node.scroll_x) < 0.01f &&
      std::abs(next_y - node.scroll_y) < 0.01f) {
    return false;
  }
  node.scroll_x = next_x;
  node.scroll_y = next_y;
  invalidate_layout();
  paint_dirty_ = true;
  return true;
}

void Engine::paint(Node& node) {
  if (!boolean(node, kPropVisible, true)) return;
  Color background = color(node, kPropBackground, Color{1, 1, 1, 1});
  if (node.kind == kScroll) {
    layout();
    if (property(node, kPropBackground)) {
      renderer_->fill_rect(node.bounds, background,
                           static_cast<float>(number(node, kPropRadius, 0)));
    }
    Insets padding = insets(node, kPropPadding);
    Rect inner{node.bounds.x + padding.left, node.bounds.y + padding.top,
               std::max(0.0f, node.bounds.width - padding.left - padding.right),
               std::max(0.0f, node.bounds.height - padding.top - padding.bottom)};
    renderer_->push_clip(inner);
    for (PnNodeId child_id : node.children) {
      if (Node* child = find(child_id)) paint(*child);
    }
    renderer_->pop_clip();
    paint_scrollbars(node, inner);
    return;
  }
  if (node.kind == kButton) {
    if (node.id == pressed_) background = shade(background, 0.78f);
    else if (node.id == hovered_) background = shade(background, 1.08f);
    float radius = static_cast<float>(number(node, kPropRadius, 6));
    if (focused_ == node.id) {
      renderer_->fill_rect(node.bounds, Color{0.15f, 0.39f, 0.92f, 1}, radius);
      renderer_->fill_rect(Rect{node.bounds.x + 2, node.bounds.y + 2,
                                node.bounds.width - 4, node.bounds.height - 4},
                           background, radius);
    } else {
      renderer_->fill_rect(node.bounds, background, radius);
    }
    renderer_->draw_text(text(node), node.bounds,
                         static_cast<float>(number(node, kPropFontSize, 14)),
                         color(node, kPropColor, Color{1, 1, 1, 1}), true);
  } else if (node.kind == kTextInput) {
    float font_size = static_cast<float>(number(node, kPropFontSize, 16));
    bool focused = focused_ == node.id;
    Color border = focused ? Color{0.15f, 0.39f, 0.92f, 1}
                           : Color{0.58f, 0.65f, 0.72f, 1};
    renderer_->fill_rect(node.bounds, border, 6);
    renderer_->fill_rect(Rect{node.bounds.x + 1, node.bounds.y + 1,
                              node.bounds.width - 2, node.bounds.height - 2},
                         background, 5);
    float text_y = node.bounds.y + std::max(4.0f, (node.bounds.height - font_size * 1.2f) / 2);
    float text_h = font_size * 1.25f;
    float inner_x = node.bounds.x + 8.0f;
    float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
    if (!focused) node.text_scroll = 0.0f;
    CompositionDisplay display = composition_display(node);
    update_text_scroll(node, display.text, font_size);
    float scroll = node.text_scroll;
    bool has_composition = !node.composition.empty();
    renderer_->push_clip(Rect{inner_x, node.bounds.y + 2.0f, visible_w,
                              std::max(1.0f, node.bounds.height - 4.0f)});
    if (has_selection(node) && !has_composition && !display.text.empty()) {
      size_t start = std::min(node.caret, node.anchor);
      size_t end = std::max(node.caret, node.anchor);
      Size before = renderer_->measure_text(display.text.substr(0, start), font_size, 100000);
      Size selected = renderer_->measure_text(display.text.substr(start, end - start), font_size, 100000);
      renderer_->fill_rect(Rect{inner_x - scroll + before.width, text_y, selected.width, text_h},
                           Color{0.75f, 0.86f, 1, 1}, 0);
    }
    if (!display.text.empty()) {
      Size full = renderer_->measure_text(display.text, font_size, 1000000);
      renderer_->draw_text(display.text,
                           Rect{inner_x - scroll, text_y, std::max(visible_w, full.width + 32.0f), text_h},
                           font_size, color(node, kPropColor, Color{0.06f, 0.09f, 0.16f, 1}), false);
    } else {
      renderer_->draw_text(placeholder(node),
                           Rect{inner_x, text_y, visible_w, text_h},
                           font_size, Color{0.58f, 0.64f, 0.72f, 1}, false);
    }
    if (has_composition) {
      Size underline_before = renderer_->measure_text(
          display.text.substr(0, display.underline_start), font_size, 100000);
      Size underline = renderer_->measure_text(
          display.text.substr(display.underline_start,
                              display.underline_end - display.underline_start),
          font_size, 100000);
      renderer_->fill_rect(
          Rect{inner_x - scroll + underline_before.width, text_y + text_h - 1,
               underline.width, 1.2f},
          Color{0.15f, 0.39f, 0.92f, 1}, 0);
    }
    if (focused && (has_composition || !has_selection(node))) {
      Size before = renderer_->measure_text(display.text.substr(0, display.caret), font_size, 100000);
      float x = std::clamp(inner_x - scroll + before.width, inner_x, inner_x + visible_w - 1.5f);
      renderer_->fill_rect(Rect{x, text_y, 1.5f, text_h}, Color{0.15f, 0.39f, 0.92f, 1}, 0);
    }
    renderer_->pop_clip();
  } else if (node.kind == kText) {
    renderer_->draw_text(text(node), node.bounds,
                         static_cast<float>(number(node, kPropFontSize, 16)),
                         color(node, kPropColor, Color{0.067f, 0.094f, 0.153f, 1}), false);
  } else if (property(node, kPropBackground)) {
    renderer_->fill_rect(node.bounds, background, 0);
  }
  for (PnNodeId child_id : node.children) {
    if (Node* child = find(child_id)) paint(*child);
  }
}

PnStatus Engine::frame(PnUiFrameResult* result, PnUiError* error) {
  layout();
  PnStatus status = renderer_->begin_frame();
  if (status < 0) return fail(error, status, 0, "begin frame failed");
  renderer_->clear(Color{1, 1, 1, 1});
  if (root_child_) {
    if (Node* root = find(root_child_)) paint(*root);
  }
  status = renderer_->end_frame();
  if (status < 0) return fail(error, status, 0, "present frame failed");
  paint_dirty_ = false;
  if (result) {
    result->struct_size = sizeof(PnUiFrameResult);
    result->flags = PN_FRAME_PRESENTED | (events_.empty() ? 0 : PN_FRAME_HAS_EVENTS);
    result->next_frame_ns = 0;
  }
  return PN_OK;
}

bool Engine::is_button(const Node* node) const {
  return node && node->kind == kButton && boolean(*node, kPropEnabled, true);
}

bool Engine::is_focusable(const Node* node) const {
  if (!node || !boolean(*node, kPropVisible, true) ||
      !boolean(*node, kPropEnabled, true)) {
    return false;
  }
  return boolean(*node, kPropFocusable,
                 node->kind == kButton || node->kind == kTextInput);
}

void Engine::set_focus(PnNodeId id) {
  if (id && !is_focusable(find(id))) return;
  if (focused_ == id) return;
  if (Node* previous = find(focused_)) {
    previous->composition.clear();
    previous->composition_cursor = 0;
    if (previous->event_mask & kEventFocus) {
      events_.push_back(EventData{PN_EVENT_FOCUS_CHANGED, previous->id,
                                 ++event_sequence_, 0, {}, 0});
    }
  }
  focused_ = id;
  if (Node* current = find(focused_)) {
    if (current->event_mask & kEventFocus) {
      events_.push_back(EventData{PN_EVENT_FOCUS_CHANGED, current->id,
                                 ++event_sequence_, 1, {}, 0});
    }
  }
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
  collect_focusable(PN_UI_ROOT_ID, &nodes);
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
  set_focus(nodes[index]);
}

void Engine::emit_change(Node& node) {
  if (node.event_mask & kEventChange) {
    EventData event{PN_EVENT_CHANGE, node.id, ++event_sequence_, 0, text(node), 0};
    events_.push_back(std::move(event));
  }
  invalidate_layout();
}

void Engine::insert_text(Node& node, const std::string& input_text,
                         PnUiFeedback* feedback) {
  if (node.kind != kTextInput || boolean(node, kPropReadOnly, false)) return;
  std::string filtered;
  for (unsigned char ch : input_text) {
    if (ch >= 32 && ch != 127) filtered.push_back(static_cast<char>(ch));
  }
  if (filtered.empty()) return;
  push_undo(node);
  node.composition.clear();
  node.composition_cursor = 0;
  erase_selection(node);
  std::string& content = node.properties[kPropText].string;
  content.insert(node.caret, filtered);
  node.caret = node.anchor = node.caret + filtered.size();
  emit_change(node);
  if (feedback) feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
}

void Engine::queue_key(Node& node, uint32_t key, uint32_t modifiers,
                       PnUiFeedback* feedback) {
  bool changed = false;
  bool handled = false;
  bool shift = (modifiers & kModShift) != 0;
  bool ctrl = (modifiers & kModCtrl) != 0;
  if (node.kind == kTextInput) {
    std::string& content = node.properties[kPropText].string;
    node.caret = std::min(node.caret, content.size());
    node.anchor = std::min(node.anchor, content.size());
    uint32_t key_upper = (key >= 'a' && key <= 'z') ? key - 32 : key;
    bool read_only = boolean(node, kPropReadOnly, false);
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
        std::string filtered;
        for (unsigned char ch : renderer_->clipboard_text()) {
          if (ch >= 32 && ch != 127) filtered.push_back(static_cast<char>(ch));
        }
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
      node.caret = 0;
      if (!shift) node.anchor = 0;
      handled = true;
    } else if (key == 35) {  // End
      node.caret = content.size();
      if (!shift) node.anchor = node.caret;
      handled = true;
    } else if (key == 13) {  // Return
      if (node.event_mask & kEventSubmit) {
        events_.push_back(EventData{PN_EVENT_SUBMIT, node.id, ++event_sequence_, 0, {}, 0});
      }
      handled = true;
    }
  } else if (node.kind == kButton && (key == 13 || key == 32)) {
    if (node.event_mask & kEventClick) {
      events_.push_back(EventData{PN_EVENT_CLICK, node.id, ++event_sequence_, 0, {}, 0});
    }
    handled = true;
  }
  if (changed) emit_change(node);
  if (handled) paint_dirty_ = true;
  if (node.event_mask & kEventKey) {
    EventData event{PN_EVENT_KEY, node.id, ++event_sequence_, key, {}, modifiers};
    events_.push_back(std::move(event));
  }
  if (feedback && (handled || node.event_mask & kEventKey)) {
    feedback->flags |= PN_FEEDBACK_HANDLED;
  }
}

void Engine::update_text_scroll(Node& node, const std::string& visible_text, float font_size) {
  float visible_w = std::max(1.0f, node.bounds.width - 16.0f);
  size_t caret_offset = std::min(node.caret, visible_text.size());
  if (!node.composition.empty()) {
    CompositionDisplay display = composition_display(node);
    caret_offset = std::min(display.caret, visible_text.size());
  }
  float caret_px =
      renderer_->measure_text(visible_text.substr(0, caret_offset), font_size, 1000000).width;
  float text_px = renderer_->measure_text(visible_text, font_size, 1000000).width;
  float max_scroll = std::max(0.0f, text_px - visible_w);
  node.text_scroll = std::clamp(node.text_scroll, 0.0f, max_scroll);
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

size_t Engine::caret_offset_for_x(Node& node, float x) {
  const std::string content = text(node);
  const std::string visible_text = composition_display(node).text;
  float font_size = static_cast<float>(number(node, kPropFontSize, 16));
  update_text_scroll(node, visible_text, font_size);
  float target_x = x - (node.bounds.x + 8.0f - node.text_scroll);
  size_t best = 0;
  float best_distance = std::numeric_limits<float>::infinity();
  for (size_t offset = 0;; offset = next_utf8(visible_text, offset)) {
    float width =
        renderer_->measure_text(visible_text.substr(0, offset), font_size, 1000000).width;
    float distance = std::abs(width - target_x);
    if (distance < best_distance) {
      best_distance = distance;
      best = offset;
    }
    if (offset >= visible_text.size()) break;
  }
  return std::min(best, content.size());
}

void Engine::set_caret_from_x(Node& node, float x) {
  if (node.kind != kTextInput) return;
  size_t offset = caret_offset_for_x(node, x);
  node.caret = node.anchor = offset;
  paint_dirty_ = true;
}

Node* Engine::hit_test(Node& node, float x, float y, const Rect& clip) {
  if (!boolean(node, kPropVisible, true) || !contains(node.bounds, x, y) ||
      !contains(clip, x, y)) {
    return nullptr;
  }
  Rect child_clip = node.kind == kScroll ? intersect_rect(clip, node.bounds) : clip;
  for (auto it = node.children.rbegin(); it != node.children.rend(); ++it) {
    if (Node* child = find(*it)) {
      if (Node* hit = hit_test(*child, x, y, child_clip)) return hit;
    }
  }
  return is_focusable(&node) ? &node : nullptr;
}

Node* Engine::hit_test(float x, float y) {
  Node* root = find(root_child_);
  Rect bounds{0, 0, width_px_ / scale_, height_px_ / scale_};
  return root ? hit_test(*root, x, y, bounds) : nullptr;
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

  if (event->type == PN_INPUT_WHEEL) {
    float dx = event->delta_x, dy = event->delta_y;
    if ((event->modifiers & kModShift) != 0 && dx == 0.0f) {
      dx = dy;
      dy = 0.0f;
    }
    if (Node* root_node = find(root_child_)) {
      Rect bounds{0, 0, width_px_ / scale_, height_px_ / scale_};
      if (scroll_wheel(*root_node, event->x, event->y, bounds, dx, dy)) {
        feedback->flags |= PN_FEEDBACK_HANDLED;
      }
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
      if (bar_drag_vertical_) bar_node->scroll_y = std::clamp(value, 0.0f, max_s);
      else bar_node->scroll_x = std::clamp(value, 0.0f, max_s);
      invalidate_layout();
      paint_dirty_ = true;
      feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
    } else {
      bar_drag_node_ = 0;
    }
  } else if (event->type == PN_INPUT_POINTER_MOVE) {
    hovered_ = hit ? hit->id : 0;
    if (selecting_) {
      Node* selected_node = find(selecting_);
      if (selected_node && selected_node->kind == kTextInput && focused_ == selecting_) {
        selected_node->caret = caret_offset_for_x(*selected_node, event->x);
        paint_dirty_ = true;
        feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
      } else {
        selecting_ = 0;
      }
    }
    update_bar_hover(event->x, event->y);
  } else if (event->type == PN_INPUT_POINTER_DOWN && event->button == 1) {
    selecting_ = 0;
    bool handled_bar = false;
    if (Node* root_node = find(root_child_)) {
      Rect bounds{0, 0, width_px_ / scale_, height_px_ / scale_};
      bool vertical = true;
      Rect thumb, inner;
      Node* bar_node =
          scrollbar_hit(*root_node, event->x, event->y, bounds, &vertical, &thumb, &inner);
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
          float max_s = vertical
                            ? std::max(0.0f, bar_node->content_size.height - inner.height)
                            : std::max(0.0f, bar_node->content_size.width - inner.width);
          float page = (vertical ? inner.height : inner.width) * 0.85f;
          bool before = vertical ? (event->y < thumb.y) : (event->x < thumb.x);
          float delta = before ? -page : page;
          if (vertical) bar_node->scroll_y = std::clamp(bar_node->scroll_y + delta, 0.0f, max_s);
          else bar_node->scroll_x = std::clamp(bar_node->scroll_x + delta, 0.0f, max_s);
          invalidate_layout();
        }
        paint_dirty_ = true;
        feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
      }
    }
    if (!handled_bar) {
      if (hit) {
        set_focus(hit->id);
        hovered_ = hit->id;
        if (is_button(hit)) {
          pressed_ = hit->id;
          feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER;
        } else if (hit->kind == kTextInput) {
          set_caret_from_x(*hit, event->x);
          selecting_ = hit->id;
          feedback->flags |= PN_FEEDBACK_CAPTURE_POINTER;
        }
      } else {
        pressed_ = 0;
        set_focus(0);
      }
      feedback->flags |= PN_FEEDBACK_HANDLED;
    }
  } else if (event->type == PN_INPUT_POINTER_UP && bar_drag_node_ != 0) {
    if (Node* bar_node = find(bar_drag_node_)) {
      bar_node->drag_vbar = false;
      bar_node->drag_hbar = false;
      paint_dirty_ = true;
    }
    bar_drag_node_ = 0;
    update_bar_hover(event->x, event->y);
    feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_RELEASE_POINTER |
                       PN_FEEDBACK_NEEDS_FRAME;
  } else if (event->type == PN_INPUT_POINTER_UP && event->button == 1 && pressed_) {
    PnNodeId activated = pressed_;
    pressed_ = 0;
    feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_RELEASE_POINTER;
    Node* source = find(activated);
    if (hit && hit->id == activated && source && (source->event_mask & kEventClick)) {
      events_.push_back(EventData{PN_EVENT_CLICK, activated, ++event_sequence_, 0, {}, 0});
    }
  } else if (event->type == PN_INPUT_POINTER_UP && event->button == 1 && selecting_) {
    selecting_ = 0;
    feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_RELEASE_POINTER;
  } else if (event->type == PN_INPUT_POINTER_CANCEL) {
    if (bar_drag_node_) {
      if (Node* bar_node = find(bar_drag_node_)) {
        bar_node->drag_vbar = false;
        bar_node->drag_hbar = false;
      }
      bar_drag_node_ = 0;
    }
    pressed_ = 0;
    selecting_ = 0;
    hovered_ = 0;
    feedback->flags |= PN_FEEDBACK_RELEASE_POINTER;
  } else if (event->type == PN_INPUT_KEY_DOWN) {
    if (event->key == 9) {
      focus_next((event->modifiers & kModShift) ? -1 : 1);
      feedback->flags |= PN_FEEDBACK_HANDLED;
    } else if (Node* focused = find(focused_)) {
      queue_key(*focused, event->key, event->modifiers, feedback);
    }
  } else if (event->type == PN_INPUT_KEY_UP) {
    if (Node* focused = find(focused_)) {
      if (focused->event_mask & kEventKey) {
        EventData key_event{PN_EVENT_KEY, focused->id, ++event_sequence_, event->key, {},
                            event->modifiers};
        events_.push_back(std::move(key_event));
        feedback->flags |= PN_FEEDBACK_HANDLED;
      }
    }
  } else if (event->type == PN_INPUT_TEXT) {
    if (Node* focused = find(focused_)) {
      std::string input_text = event->text.data && event->text.size
                                   ? std::string(event->text.data, event->text.size)
                                   : std::string();
      insert_text(*focused, input_text, feedback);
    }
  } else if (event->type == PN_INPUT_COMPOSITION) {
    if (Node* focused = find(focused_)) {
      if (focused->kind == kTextInput &&
          !boolean(*focused, kPropReadOnly, false)) {
        focused->composition = event->text.data && event->text.size
                                   ? std::string(event->text.data, event->text.size)
                                   : std::string();
        focused->composition_cursor = event->key;
        paint_dirty_ = true;
        feedback->flags |= PN_FEEDBACK_HANDLED | PN_FEEDBACK_NEEDS_FRAME;
      }
    }
  }
  if (hit) feedback->flags |= PN_FEEDBACK_HANDLED;
  if (hovered_ != previous_hover || pressed_ != previous_pressed ||
      focused_ != previous_focus || paint_dirty_) {
    paint_dirty_ = true;
    feedback->flags |= PN_FEEDBACK_NEEDS_FRAME;
  }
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
    const char* role = node->kind == kButton ? "button"
                       : node->kind == kText ? "text"
                       : node->kind == kTextInput ? "textbox"
                       : node->kind == kScroll   ? "scroll"
                                                 : "group";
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
  update_text_scroll(*node, display.text, font_size);
  float offset = renderer_->measure_text(display.text.substr(0, display.caret), font_size, 1000000).width;
  float y = node->bounds.y + std::max(4.0f, (node->bounds.height - font_size * 1.2f) / 2);
  float inner_x = node->bounds.x + 8.0f;
  float visible_w = std::max(1.0f, node->bounds.width - 16.0f);
  out->x = std::clamp(inner_x + offset - node->text_scroll, inner_x, inner_x + visible_w - 2.0f);
  out->y = y;
  out->width = 2;
  out->height = font_size * 1.25f;
  return PN_OK;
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
