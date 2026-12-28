#pragma once

#include "pn_ui.h"

#include <cstdint>
#include <deque>
#include <string>
#include <unordered_map>
#include <vector>

namespace pywing::ui {

struct Size {
  float width = 0;
  float height = 0;
};

struct Rect {
  float x = 0;
  float y = 0;
  float width = 0;
  float height = 0;
};

struct Insets {
  float left = 0;
  float top = 0;
  float right = 0;
  float bottom = 0;
};

struct Color {
  float r = 0;
  float g = 0;
  float b = 0;
  float a = 1;
};

struct Length {
  uint32_t kind = 0;
  float value = 0;
};

struct Value {
  PnUiValueType type = PN_VALUE_NONE;
  bool boolean = false;
  int32_t int32_value = 0;
  double number = 0;
  uint32_t enum_value = 0;
  std::string string;
  Color color;
  Length length;
  Insets insets;
};

struct TextSnapshot {
  std::string text;
  size_t caret = 0;
  size_t anchor = 0;
};

struct Node {
  PnNodeId id = 0;
  uint32_t kind = 0;
  PnNodeId parent = 0;
  std::vector<PnNodeId> children;
  std::unordered_map<uint32_t, Value> properties;
  uint32_t event_mask = 0;
  size_t caret = 0;
  size_t anchor = 0;
  std::string composition;
  size_t composition_cursor = 0;
  float text_scroll = 0;
  std::vector<TextSnapshot> undo_stack;
  std::vector<TextSnapshot> redo_stack;
  float scroll_x = 0;
  float scroll_y = 0;
  bool hover_vbar = false;
  bool hover_hbar = false;
  bool drag_vbar = false;
  bool drag_hbar = false;
  Size content_size;
  Rect bounds;
  Size measured;
};

class Engine;

class Renderer {
 public:
  virtual ~Renderer() = default;
  virtual PnStatus initialize(uint32_t width_px, uint32_t height_px, float scale) = 0;
  virtual PnStatus resize(uint32_t width_px, uint32_t height_px, float scale) = 0;
  virtual Size measure_text(const std::string& text, float font_size,
                            float max_width) = 0;
  virtual PnStatus begin_frame() = 0;
  virtual void clear(const Color& color) = 0;
  virtual void fill_rect(const Rect& rect, const Color& color, float radius) = 0;
  virtual void draw_text(const std::string& text, const Rect& rect, float font_size,
                         const Color& color, bool centered) = 0;
  virtual void push_clip(const Rect& rect) { (void)rect; }
  virtual void pop_clip() {}
  virtual std::string clipboard_text() { return {}; }
  virtual void set_clipboard_text(const std::string& text) { (void)text; }
  virtual PnStatus end_frame() = 0;
  virtual PnStatus capture_png(const char* path) = 0;
  virtual void request_redraw() {}
  virtual void set_event_callback(PnUiViewCallback callback, void* user_data) {
    (void)callback;
    (void)user_data;
  }
  virtual void attach_engine(Engine* engine) { (void)engine; }
};

struct EventData {
  PnUiEventType type = PN_EVENT_CLICK;
  PnNodeId node = 0;
  uint64_t sequence = 0;
  uint32_t detail = 0;
  std::string text;
  uint32_t modifiers = 0;
};

class Engine {
 public:
  explicit Engine(Renderer* renderer);

  PnStatus apply(const uint8_t* data, size_t size, PnUiUpdateResult* result,
                 PnUiError* error);
  PnStatus resize(uint32_t width_px, uint32_t height_px, float scale,
                  PnUiError* error);
  PnStatus input(const PnUiInputEvent* event, PnUiFeedback* feedback,
                 PnUiError* error);
  PnStatus frame(PnUiFrameResult* result, PnUiError* error);
  bool next_event(EventData* event);
  PnStatus node_bounds(PnNodeId id, PnUiRect* out, PnUiError* error);
  PnNodeId focused_node() const { return focused_; }
  PnStatus caret_rect(PnNodeId id, PnUiRect* out, PnUiError* error);
  std::string snapshot_json(bool full);

 private:
  void invalidate_layout();
  void layout();
  Size measure(Node& node, float available_width, float available_height);
  void arrange(Node& node, const Rect& bounds);
  void paint(Node& node);
  void paint_scrollbars(Node& node, const Rect& inner);
  bool scrollbar_parts(const Node& node, const Rect& inner, Rect* v_thumb,
                       Rect* h_thumb) const;
  void update_bar_hover(float x, float y);
  Node* scrollbar_hit(Node& node, float x, float y, const Rect& clip,
                      bool* vertical, Rect* out_thumb, Rect* out_inner);
  void arrange_scroll(Node& node, const Rect& bounds);
  Size measure_scroll_content(Node& node, float viewport_w, float viewport_h);
  bool scroll_wheel(Node& node, float x, float y, const Rect& clip, float dx, float dy);
  Node* find(PnNodeId id);
  const Node* find(PnNodeId id) const;
  Node* hit_test(float x, float y);
  Node* hit_test(Node& node, float x, float y, const Rect& clip);
  bool is_button(const Node* node) const;
  bool is_focusable(const Node* node) const;
  void set_focus(PnNodeId id);
  void focus_next(int direction);
  void collect_focusable(PnNodeId id, std::vector<PnNodeId>* nodes) const;
  void queue_key(Node& node, uint32_t key, uint32_t modifiers, PnUiFeedback* feedback);
  void insert_text(Node& node, const std::string& text, PnUiFeedback* feedback);
  void emit_change(Node& node);
  void update_text_scroll(Node& node, const std::string& visible_text, float font_size);
  size_t caret_offset_for_x(Node& node, float x);
  void set_caret_from_x(Node& node, float x);
  void push_undo(Node& node);
  void undo_edit(Node& node);
  void redo_edit(Node& node);
  std::string selected_text(const Node& node) const;
  void collect_subtree(PnNodeId id, std::vector<PnNodeId>* ids) const;

  Renderer* renderer_;
  std::unordered_map<PnNodeId, Node> nodes_;
  PnNodeId root_child_ = 0;
  uint32_t width_px_ = 1;
  uint32_t height_px_ = 1;
  float scale_ = 1;
  bool layout_dirty_ = true;
  bool paint_dirty_ = true;
  PnNodeId hovered_ = 0;
  PnNodeId pressed_ = 0;
  PnNodeId selecting_ = 0;
  PnNodeId bar_drag_node_ = 0;
  PnNodeId bar_hover_node_ = 0;
  bool bar_drag_vertical_ = true;
  float bar_drag_grab_offset_ = 0;
  PnNodeId focused_ = 0;
  uint64_t event_sequence_ = 0;
  std::deque<EventData> events_;
};

const char* message_for(PnStatus status);

}  // namespace pywing::ui
