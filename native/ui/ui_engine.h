#pragma once

#include "pn_ui.h"

#include <cstdint>
#include <deque>
#include <string>
#include <unordered_map>
#include <unordered_set>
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
  float point_x = 0;
  float point_y = 0;
};

struct TextSnapshot {
  std::string text;
  size_t caret = 0;
  size_t anchor = 0;
};

struct PropertyTransition {
  bool active = false;
  bool pending_start = false;
  Value from;
  Value to;
  Value current;
  uint64_t start_ns = 0;
  uint64_t duration_ns = 0;
};

struct Node {
  PnNodeId id = 0;
  uint32_t kind = 0;
  PnNodeId parent = 0;
  std::vector<PnNodeId> children;
  std::unordered_map<uint32_t, Value> properties;
  std::unordered_map<uint32_t, PropertyTransition> transitions;
  uint32_t event_mask = 0;
  size_t caret = 0;
  size_t anchor = 0;
  std::string composition;
  size_t composition_cursor = 0;
  float text_scroll = 0;
  float text_scroll_y = 0.0f;
  float goal_x = -1.0f;
  bool caret_scroll_pending = true;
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
  bool layout_subtree_dirty = true;
  bool measured_valid = false;
  float measured_aw = 0;
  float measured_ah = 0;
  int virtual_start = -1;
  int virtual_end = -1;
  float progress_display = -1.0f;
  float progress_from = 0.0f;
  double progress_anim_start_ns = 0.0;
  float progress_target = 0.0f;
  bool progress_seeded = false;
  bool progress_anim_pending = false;
  bool progress_anim_active = false;
  uint64_t overlay_seq = 0;
};

struct TextSpan {
  size_t start_byte = 0;
  size_t end_byte = 0;
  float font_size = 0.0f;
  uint32_t font_weight = 0;
  std::string font_family;
  Color color{};
  bool has_color = false;
};

struct TextOptions {
  float font_size = 16.0f;
  float line_height = 0.0f;
  uint32_t align = 0;    // 0 = left, 1 = center, 2 = right
  uint32_t valign = 0;   // 0 = top, 1 = center
  bool wrap = false;
  bool ellipsis = false;
  uint32_t max_lines = 0;  // 0 = unlimited
  uint32_t font_weight = 400;
  std::string font_family;
  std::vector<TextSpan> spans;
};

class Engine;

struct ThemeColors {
  Color window_background;
  Color surface_background;
  Color input_background;
  Color text_primary;
  Color text_secondary;
  Color accent;
  Color border;
  Color disabled_border;
  Color selection_background;
  Color scrollbar_thumb;
  Color scrollbar_thumb_active;
  float focus_ring_width = 2.0f;
  float border_width = 1.0f;
};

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
  virtual Size measure_text_layout(const std::string& text,
                                   const TextOptions& options, float max_width);
  virtual void draw_text_layout(const std::string& text, const Rect& rect,
                                const TextOptions& options,
                                const Color& color);
  virtual Rect text_caret_rect(const std::string& text, const Rect& rect,
                               const TextOptions& options, size_t byte_offset);
  virtual size_t hit_test_text_position(const std::string& text,
                                        const Rect& rect,
                                        const TextOptions& options, float x,
                                        float y);
  virtual std::vector<Rect> text_selection_rects(
      const std::string& text, const Rect& rect, const TextOptions& options,
      size_t start_byte, size_t end_byte);
  virtual void stroke_rect(const Rect& rect, const Color& color, float radius,
                           float stroke_width);
  virtual void fill_ellipse(const Rect& rect, const Color& color);
  virtual void stroke_ellipse(const Rect& rect, const Color& color,
                              float stroke_width);
  virtual void draw_polyline(const std::vector<float>& points,
                             const Color& color, float stroke_width);
  virtual void draw_image(const std::string& source, const Rect& rect,
                          float radius, float opacity = 1.0f) {
    (void)source; (void)rect; (void)radius; (void)opacity;
  }
  virtual void push_clip(const Rect& rect) { (void)rect; }
  virtual void pop_clip() {}
  virtual std::string clipboard_text() { return {}; }
  virtual void set_clipboard_text(const std::string& text) { (void)text; }
  virtual PnStatus end_frame() = 0;
  virtual PnStatus capture_png(const char* path) = 0;
  virtual bool supports_partial_repaint() const { return false; }
  virtual void request_redraw() {}
  virtual void set_event_callback(PnUiViewCallback callback, void* user_data) {
    (void)callback;
    (void)user_data;
  }
  virtual void attach_engine(Engine* engine) { (void)engine; }
  virtual bool frame_skipped() const { return false; }
};

struct EventData {
  PnUiEventType type = PN_EVENT_CLICK;
  PnNodeId node = 0;
  uint64_t sequence = 0;
  uint32_t detail = 0;
  Value value;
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
  PnStatus frame(PnUiFrameResult* result, PnUiError* error,
                 uint64_t now_ns = 0);
  void set_theme(const PnUiTheme& theme);
  void mark_full_damage();
  static PnUiTheme default_theme();
  bool next_event(EventData* event);
  PnStatus node_bounds(PnNodeId id, PnUiRect* out, PnUiError* error);
  PnStatus focus_node(PnNodeId id, PnUiError* error);
  PnNodeId focused_node() const { return focused_; }
  PnStatus caret_rect(PnNodeId id, PnUiRect* out, PnUiError* error);
  PnStatus text_command(PnNodeId id, int32_t command, int32_t a, int32_t b,
                        const std::string& text_utf8, int32_t* out_value,
                        PnUiError* error);
  std::string snapshot_json(bool full);

 private:
  void invalidate_layout();
  void mark_subtree_layout_dirty(Node& node);
  void add_damage(const Rect& rect);
  void damage_node(const Node& node);
  void layout();
  Size measure(Node& node, float available_width, float available_height);
  void arrange(Node& node, const Rect& bounds);
  void arrange_child(Node& child, const Rect& bounds);
  void paint(Node& node, const Rect& clip, bool overlay_pass = false);
  void paint_icon(const Node& node);
  void paint_scrollbars(Node& node, const Rect& inner);
  bool is_visible_in_tree(const Node* node) const;
  void update_progress_animations(uint64_t now_ns);
  bool has_active_progress_frame() const;
  void update_transitions(uint64_t now_ns);
  bool has_active_transitions() const;
  std::vector<Node*> ordered_children(Node& node, bool descending = false);
  void arrange_overlays(Node& node);
  void collect_overlay_roots(Node& node, std::vector<Node*>* out);
  void sync_overlay_sequences();
  std::vector<Node*> ordered_overlays();
  void layout_children(Node& parent, std::vector<Node*>* out);
  void sync_fragment_bounds(Node& node);
  bool set_scroll_offset(Node& node, float x, float y, PnUiFeedback* feedback = nullptr);
  void emit_scroll(Node& node);
  bool scrollbar_parts(const Node& node, const Rect& inner, Rect* v_thumb,
                       Rect* h_thumb) const;
  void update_bar_hover(float x, float y);
  Node* scrollbar_hit(Node& node, float x, float y, const Rect& clip,
                      bool* vertical, Rect* out_thumb, Rect* out_inner,
                      bool include_overlays = false);
  void arrange_scroll(Node& node, const Rect& bounds);
  Size measure_scroll_content(Node& node, float viewport_w, float viewport_h);
  bool is_virtual_scroll(const Node& node) const;
  void update_virtual_window(Node& node);
  void update_virtual_windows(Node& node);
  bool scroll_wheel(Node& node, float x, float y, const Rect& clip, float dx,
                    float dy, bool include_overlays = false);
  Node* find(PnNodeId id);
  const Node* find(PnNodeId id) const;
  Node* hit_test(float x, float y);
  Node* hit_test(Node& node, float x, float y, const Rect& clip,
                 bool include_overlays = false);
  PnNodeId clickable_ancestor(PnNodeId id) const;
  TextOptions text_options_for(const Node& node, bool button_like = false) const;
  bool is_button(const Node* node) const;
  bool is_enabled(const Node* node) const;
  bool is_focusable(const Node* node) const;
  void prune_interaction_state();
  void set_focus(PnNodeId id);
  void focus_next(int direction);
  void collect_focusable(PnNodeId id, std::vector<PnNodeId>* nodes) const;
  void queue_key(Node& node, uint32_t key, uint32_t modifiers, PnUiFeedback* feedback);
  bool set_slider_from_x(Node& node, float x, PnUiFeedback* feedback);
  void insert_text(Node& node, const std::string& text, PnUiFeedback* feedback);
  void collect_event_chain(PnNodeId target, uint32_t mask_bit,
                           std::vector<PnNodeId>* chain) const;
  void emit_bubbling(const EventData& base, PnNodeId target, uint32_t mask_bit);
  void emit_pointer_event(uint32_t input_type, float x, float y,
                          uint32_t button, uint32_t modifiers,
                          PnNodeId target_override = 0);
  Node* active_focus_scope();
  void sync_focus_scope();
  bool in_subtree(PnNodeId node_id, PnNodeId ancestor_id) const;
  void reset_caret_blink();
  void update_caret_blink();
  bool should_blink_caret() const;
  uint64_t next_frame_delay_ns();
  uint32_t cursor_at(float x, float y);
  void emit_change(Node& node);
  void update_text_scroll(Node& node, const std::string& visible_text, float font_size);
  void update_multiline_scroll(Node& node, const std::string& visible_text,
                               float font_size);
  std::string filter_input_text(const Node& node,
                                const std::string& input_text) const;
  bool indent_multiline(Node& node, bool outdent, int spaces);
  size_t caret_offset_at_point(Node& node, float x, float y);
  void set_caret_from_point(Node& node, float x, float y);
  void push_undo(Node& node);
  void undo_edit(Node& node);
  void redo_edit(Node& node);
  std::string selected_text(const Node& node) const;
  void collect_subtree(PnNodeId id, std::vector<PnNodeId>* ids) const;

  Renderer* renderer_;
  ThemeColors theme_;
  std::unordered_map<PnNodeId, Node> nodes_;
  PnNodeId root_child_ = 0;
  uint32_t width_px_ = 1;
  uint32_t height_px_ = 1;
  float scale_ = 1;
  bool layout_dirty_ = true;
  bool paint_dirty_ = true;
  bool full_damage_ = true;
  std::vector<Rect> damage_;
  std::vector<PnNodeId> transition_layout_dirty_nodes_;
  bool window_focused_ = true;
  PnNodeId hovered_ = 0;
  PnNodeId pressed_ = 0;
  PnNodeId selecting_ = 0;
  PnNodeId pointer_capture_node_ = 0;
  PnNodeId focus_scope_ = 0;
  std::vector<std::pair<PnNodeId, PnNodeId>> focus_scope_stack_;
  std::unordered_set<PnNodeId> active_overlay_ids_;
  uint64_t next_overlay_seq_ = 1;
  bool caret_blink_on_ = true;
  uint64_t caret_blink_deadline_ms_ = 0;
  float last_pointer_x_ = -1.0f;
  float last_pointer_y_ = -1.0f;
  PnNodeId bar_drag_node_ = 0;
  PnNodeId slider_drag_node_ = 0;
  PnNodeId bar_hover_node_ = 0;
  bool bar_drag_vertical_ = true;
  float bar_drag_grab_offset_ = 0;
  PnNodeId focused_ = 0;
  bool focus_visible_ = true;
  float paint_opacity_ = 1.0f;
  bool paint_hover_ = false;
  bool pointer_over_hover_item_ = false;
  uint64_t current_frame_ns_ = 0;
  uint64_t event_sequence_ = 0;
  std::deque<EventData> events_;
};

const char* message_for(PnStatus status);

}  // namespace pywing::ui
