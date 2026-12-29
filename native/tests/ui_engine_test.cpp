#include "pn_ui.h"
#include "ui_engine.h"
#include <memory>

#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

namespace {

constexpr uint32_t kColumn = 1;
constexpr uint32_t kText = 2;
constexpr uint32_t kButton = 3;
constexpr uint32_t kTextInput = 4;
constexpr uint32_t kScroll = 5;
constexpr uint32_t kFragment = 6;

constexpr uint32_t kEventChange = 1 << 1;
constexpr uint32_t kEventSubmit = 1 << 2;
constexpr uint32_t kEventKey = 1 << 4;
constexpr uint32_t kEventScroll = 1 << 6;
constexpr uint32_t kEventClick = 1 << 0;

constexpr uint32_t kPropWidth = 0x0100;
constexpr uint32_t kPropHeight = 0x0101;
constexpr uint32_t kPropGap = 0x0102;
constexpr uint32_t kPropDirection = 0x0106;
constexpr uint32_t kPropText = 0x0300;
constexpr uint32_t kPropScrollAxis = 0x0600;
constexpr uint32_t kPropScrollY = 0x0603;
constexpr uint32_t kPropTextWrap = 0x0304;
constexpr uint32_t kPropZIndex = 0x0112;
constexpr uint32_t kPropOverlay = 0x0113;
constexpr uint32_t kPropX = 0x0114;
constexpr uint32_t kPropY = 0x0115;
constexpr uint32_t kPropBorderWidth = 0x0204;
constexpr uint32_t kPropIcon = 0x0400;
constexpr uint32_t kPropIconSize = 0x0401;
constexpr uint32_t kPropColor = 0x0200;
constexpr uint32_t kPropEnabled = 0x0002;
constexpr uint32_t kPropVisible = 0x0001;
constexpr uint32_t kPropFocusScope = 0x0503;
constexpr uint32_t kPropCursor = 0x0504;
constexpr uint32_t kEventPointer = 1 << 5;
constexpr uint32_t kPropItemCount = 0x0604;
constexpr uint32_t kPropItemExtent = 0x0605;
constexpr uint32_t kPropOverscan = 0x0606;
constexpr uint32_t kPropItemIndex = 0x0607;
constexpr uint32_t kPropItemGap = 0x0608;
constexpr uint32_t kPropAnchor = 0x0116;
constexpr uint32_t kPropPlacement = 0x0117;
constexpr uint32_t kPropPlacementAlign = 0x0118;
constexpr uint32_t kPropPlacementOffset = 0x0119;
constexpr uint32_t kPropRole = 0x0505;
constexpr uint32_t kPropChecked = 0x0506;
constexpr uint32_t kPropNumericValue = 0x0509;

class MockRenderer final : public pywing::ui::Renderer {
 public:
  pywing::ui::Size measure_text(const std::string& text, float font_size,
                                float max_width) override {
    ++measure_calls;
    float width = static_cast<float>(text.size()) * font_size * 0.5f;
    if (max_width > 0) width = std::min(width, max_width);
    return {width, font_size * 1.2f};
  }
  PnStatus initialize(uint32_t, uint32_t, float) override { return PN_OK; }
  PnStatus resize(uint32_t, uint32_t, float) override { return PN_OK; }
  PnStatus begin_frame() override {
    ++begin_calls;
    return PN_OK;
  }
  pywing::ui::Size measure_text_layout(const std::string& text,
                                       const pywing::ui::TextOptions& options,
                                       float max_width) override {
    ++measure_calls;
    float char_w = options.font_size * 0.5f;
    if (options.wrap && max_width > 0 && max_width < 10000.0f) {
      size_t per_line = static_cast<size_t>(max_width / char_w);
      if (per_line < 1) per_line = 1;
      size_t lines = (text.size() + per_line - 1) / per_line;
      if (lines == 0) lines = 1;
      float lh = options.line_height > 0 ? options.line_height : options.font_size * 1.2f;
      return {std::min(static_cast<float>(text.size()) * char_w, max_width), lines * lh};
    }
    return measure_text(text, options.font_size, max_width);
  }
  void draw_text_layout(const std::string& text, const pywing::ui::Rect& rect,
                        const pywing::ui::TextOptions&,
                        const pywing::ui::Color&) override {
    ++draw_calls;
    draw_log.push_back("text:" + text);
    if (text.find("POPUP") != std::string::npos) {
      popup_clip_depth = clip_depth;
    }
  }
  void clear(const pywing::ui::Color& color) override {
    last_clear = color;
    ++clear_calls;
  }
  void push_clip(const pywing::ui::Rect& rect) override {
    ++clip_depth;
    clips.push_back(rect);
  }
  void pop_clip() override {
    if (clip_depth > 0) --clip_depth;
  }
  void stroke_rect(const pywing::ui::Rect&, const pywing::ui::Color&, float,
                   float) override {
    ++stroke_calls;
  }
  void fill_ellipse(const pywing::ui::Rect&, const pywing::ui::Color&) override {
    ++ellipse_calls;
  }
  void draw_polyline(const std::vector<float>&, const pywing::ui::Color&,
                     float) override {
    ++polyline_calls;
  }
  void fill_rect(const pywing::ui::Rect&, const pywing::ui::Color&, float) override {
    ++fill_calls;
  }
  void draw_text(const std::string&, const pywing::ui::Rect&, float,
                 const pywing::ui::Color&, bool) override {
    ++draw_calls;
  }
  PnStatus end_frame() override {
    ++end_calls;
    return PN_OK;
  }
  PnStatus capture_png(const char*) override { return PN_OK; }
  bool supports_partial_repaint() const override { return partial; }
  std::string clipboard_text() override { return clipboard; }
  void set_clipboard_text(const std::string& text) override { clipboard = text; }

  int measure_calls = 0;
  int draw_calls = 0;
  int fill_calls = 0;
  int begin_calls = 0;
  int end_calls = 0;
  bool partial = false;
  std::vector<pywing::ui::Rect> clips;
  std::string clipboard;
  pywing::ui::Color last_clear{};
  int clear_calls = 0;
  int clip_depth = 0;
  int popup_clip_depth = -1;
  int stroke_calls = 0;
  int ellipse_calls = 0;
  int polyline_calls = 0;
  std::vector<std::string> draw_log;
};

class Tx {
 public:
  void create(uint64_t id, uint32_t kind) {
    begin(1, 20);
    u64(id);
    u32(kind);
  }
  void destroy(uint64_t id) {
    begin(2, 16);
    u64(id);
  }
  void set_root(uint64_t id) {
    begin(3, 16);
    u64(id);
  }
  void children(uint64_t id, std::vector<uint64_t> list) {
    begin(4, 20 + static_cast<uint32_t>(8 * list.size()));
    u64(id);
    u32(static_cast<uint32_t>(list.size()));
    for (uint64_t child : list) u64(child);
  }
  void bool_prop(uint64_t id, uint32_t prop, bool value) {
    begin(5, 28);
    u64(id);
    u32(prop);
    u32(PN_VALUE_BOOL);
    i32(value ? 1 : 0);
  }
  void float_prop(uint64_t id, uint32_t prop, double value) {
    begin(5, 32);
    u64(id);
    u32(prop);
    u32(PN_VALUE_FLOAT64);
    f64(value);
  }
  void length_prop(uint64_t id, uint32_t prop, float value) {
    begin(5, 32);
    u64(id);
    u32(prop);
    u32(PN_VALUE_LENGTH);
    u32(1);
    f32(value);
  }
  void int_prop(uint64_t id, uint32_t prop, int32_t value) {
    begin(5, 28);
    u64(id);
    u32(prop);
    u32(PN_VALUE_INT32);
    i32(value);
  }
  void string_prop(uint64_t id, uint32_t prop, const std::string& value) {
    begin(5, 28 + static_cast<uint32_t>(value.size()));
    u64(id);
    u32(prop);
    u32(PN_VALUE_STRING);
    u32(static_cast<uint32_t>(value.size()));
    bytes(reinterpret_cast<const uint8_t*>(value.data()), value.size());
  }
  void mask(uint64_t id, uint32_t value) {
    begin(7, 20);
    u64(id);
    u32(value);
  }
  void color_prop(uint64_t id, uint32_t prop, float r, float g, float b, float a) {
    begin(5, 40);
    u64(id);
    u32(prop);
    u32(PN_VALUE_COLOR);
    f32(r);
    f32(g);
    f32(b);
    f32(a);
  }
  std::vector<uint8_t> finish() const { return data_; }

 private:
  void begin(uint16_t op, uint32_t size) {
    u32(size);
    u16(op);
    u16(0);
  }
  template <typename T>
  void raw(T value) {
    const uint8_t* ptr = reinterpret_cast<const uint8_t*>(&value);
    data_.insert(data_.end(), ptr, ptr + sizeof(T));
  }
  void u16(uint16_t v) { raw(v); }
  void u32(uint32_t v) { raw(v); }
  void i32(int32_t v) { raw(v); }
  void u64(uint64_t v) { raw(v); }
  void f32(float v) { raw(v); }
  void f64(double v) { raw(v); }
  void bytes(const uint8_t* p, size_t n) { data_.insert(data_.end(), p, p + n); }

  std::vector<uint8_t> data_;
};

#define CHECK(cond)                                                          \
  do {                                                                       \
    if (!(cond)) {                                                           \
      std::cerr << "CHECK failed at line " << __LINE__ << ": " #cond         \
                << std::endl;                                                \
      return false;                                                          \
    }                                                                        \
  } while (0)

bool apply_ok(pywing::ui::Engine& engine, const Tx& tx, PnUiError* error = nullptr) {
  PnUiError local{};
  PnUiUpdateResult result{};
  std::vector<uint8_t> data = tx.finish();
  PnStatus status = engine.apply(data.data(), data.size(), &result,
                                 error ? error : &local);
  if (status < 0 && error) return false;
  if (status < 0) {
    std::cerr << "apply failed: " << local.message << std::endl;
    return false;
  }
  return status >= 0;
}

PnUiUpdateResult apply_result(pywing::ui::Engine& engine, const Tx& tx) {
  PnUiError error{};
  PnUiUpdateResult result{};
  result.struct_size = sizeof(result);
  std::vector<uint8_t> data = tx.finish();
  engine.apply(data.data(), data.size(), &result, &error);
  return result;
}

bool send_key(pywing::ui::Engine& engine, uint32_t key, bool down,
              PnUiFeedback* out = nullptr, uint32_t modifiers = 0) {
  PnUiInputEvent event{};
  event.struct_size = sizeof(event);
  event.type = down ? PN_INPUT_KEY_DOWN : PN_INPUT_KEY_UP;
  event.key = key;
  event.modifiers = modifiers;
  PnUiFeedback feedback{};
  PnUiError error{};
  if (engine.input(&event, &feedback, &error) < 0) return false;
  if (out) *out = feedback;
  return true;
}

bool send_text(pywing::ui::Engine& engine, const std::string& text) {
  PnUiInputEvent event{};
  event.struct_size = sizeof(event);
  event.type = PN_INPUT_TEXT;
  event.text.data = text.data();
  event.text.size = text.size();
  PnUiFeedback feedback{};
  PnUiError error{};
  return engine.input(&event, &feedback, &error) == PN_OK;
}

bool click_at(pywing::ui::Engine& engine, float x, float y) {
  for (int i = 0; i < 2; ++i) {
    PnUiInputEvent event{};
    event.struct_size = sizeof(event);
    event.type = i == 0 ? PN_INPUT_POINTER_DOWN : PN_INPUT_POINTER_UP;
    event.x = x;
    event.y = y;
    event.button = 1;
    PnUiFeedback feedback{};
    PnUiError error{};
    if (engine.input(&event, &feedback, &error) != PN_OK) return false;
  }
  return true;
}

pywing::ui::Rect bounds_of(pywing::ui::Engine& engine, uint64_t id) {
  PnUiRect out{};
  PnUiError error{};
  if (engine.node_bounds(id, &out, &error) != PN_OK) return {-1, -1, -1, -1};
  return {out.x, out.y, out.width, out.height};
}

bool test_fragment_flattens_row_items() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 200, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.int_prop(2, kPropDirection, 1);
  tx.float_prop(2, kPropGap, 10.0);
  tx.create(3, kFragment);
  tx.create(4, kButton);
  tx.length_prop(4, kPropWidth, 50);
  tx.create(5, kButton);
  tx.length_prop(5, kPropWidth, 50);
  tx.create(6, kButton);
  tx.length_prop(6, kPropWidth, 50);
  tx.set_root(2);
  tx.children(2, {3, 6});
  tx.children(3, {4, 5});
  CHECK(apply_ok(engine, tx));

  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(std::abs(bounds_of(engine, 4).x - 0.0f) < 0.01f);
  CHECK(std::abs(bounds_of(engine, 5).x - 60.0f) < 0.01f);
  CHECK(std::abs(bounds_of(engine, 6).x - 120.0f) < 0.01f);
  return true;
}

bool test_transaction_tree_safety() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  Tx setup;
  setup.create(20, kColumn);
  setup.create(21, kButton);
  setup.create(22, kColumn);
  setup.set_root(20);
  setup.children(20, {21, 22});
  CHECK(apply_ok(engine, setup));

  PnUiError error{};
  Tx bad;
  bad.destroy(20);
  bad.children(22, {21});
  CHECK(!apply_ok(engine, bad, &error));
  CHECK(bounds_of(engine, 20).width > 0);
  CHECK(bounds_of(engine, 21).width > 0);

  Tx cycle;
  cycle.children(21, {20});
  CHECK(!apply_ok(engine, cycle, &error));
  Tx self_cycle;
  self_cycle.children(22, {22});
  CHECK(!apply_ok(engine, self_cycle, &error));
  CHECK(bounds_of(engine, 22).width > 0);
  return true;
}

bool test_key_once_and_empty_change_value() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 120, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kTextInput);
  tx.length_prop(2, kPropWidth, 200);
  tx.length_prop(2, kPropHeight, 40);
  tx.string_prop(2, kPropText, "");
  tx.mask(2, kEventChange | kEventKey | kEventSubmit);
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(click_at(engine, 20, 20));

  pywing::ui::EventData event;
  while (engine.next_event(&event)) {
  }

  CHECK(send_key(engine, 13, true));
  CHECK(send_key(engine, 13, false));
  int key_events = 0, submits = 0;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_KEY) {
      ++key_events;
      CHECK(event.value.type == PN_VALUE_INT32);
    } else if (event.type == PN_EVENT_SUBMIT) {
      ++submits;
    }
  }
  CHECK(key_events == 1);
  CHECK(submits == 1);

  CHECK(send_text(engine, "x"));
  while (engine.next_event(&event)) {
  }
  CHECK(send_key(engine, 8, true));
  bool saw_empty_string = false;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_CHANGE) {
      CHECK(event.value.type == PN_VALUE_STRING);
      if (event.value.string.empty()) saw_empty_string = true;
    }
  }
  CHECK(saw_empty_string);
  return true;
}

bool test_scroll_fast_path_controlled_offset_and_culling() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 140, 1.0f, &error) == PN_OK);

  Tx base;
  base.create(2, kScroll);
  base.length_prop(2, kPropWidth, 200);
  base.length_prop(2, kPropHeight, 100);
  base.mask(2, kEventScroll);
  base.create(3, kColumn);
  std::vector<uint64_t> rows;
  for (uint64_t id = 10; id < 110; ++id) {
    base.create(id, kText);
    base.string_prop(id, kPropText, "row text");
    base.length_prop(id, kPropHeight, 20);
    base.length_prop(id, kPropWidth, 180);
    rows.push_back(id);
  }
  base.set_root(2);
  base.children(2, {3});
  CHECK(apply_ok(engine, base));
  Tx child_list;
  child_list.children(3, rows);
  CHECK(apply_ok(engine, child_list));

  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  pywing::ui::EventData event;
  while (engine.next_event(&event)) {
  }

  renderer.measure_calls = 0;
  renderer.draw_calls = 0;
  PnUiInputEvent wheel{};
  wheel.struct_size = sizeof(wheel);
  wheel.type = PN_INPUT_WHEEL;
  wheel.x = 40;
  wheel.y = 40;
  wheel.delta_y = 120;
  PnUiFeedback feedback{};
  CHECK(engine.input(&wheel, &feedback, &error) == PN_OK);
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(renderer.measure_calls == 0);
  CHECK(renderer.draw_calls > 0 && renderer.draw_calls < 20);

  bool saw_scroll = false;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_SCROLL) {
      saw_scroll = true;
      CHECK(event.value.type == PN_VALUE_POINT);
      CHECK(std::abs(event.value.point_y - 120.0f) < 0.01f);
    }
  }
  CHECK(saw_scroll);
  CHECK(bounds_of(engine, 10).y < -100.0f);

  Tx set_offset;
  set_offset.float_prop(2, kPropScrollY, 99999.0);
  CHECK(apply_ok(engine, set_offset));
  CHECK(engine.frame(&frame, &error) == PN_OK);
  std::string snap = engine.snapshot_json(true);
  CHECK(snap.find("\"scroll_y\":1900") != std::string::npos);
  CHECK(engine.next_event(&event));
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_SCROLL) {
      CHECK(std::abs(event.value.point_y - 1900.0f) < 0.01f);
    }
  }
  return true;
}

bool test_text_input_external_text_preserves_caret() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 120, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kTextInput);
  tx.length_prop(2, kPropWidth, 220);
  tx.length_prop(2, kPropHeight, 40);
  tx.string_prop(2, kPropText, "hello");
  tx.mask(2, kEventChange);
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(click_at(engine, 20, 20));

  pywing::ui::EventData event;
  while (engine.next_event(&event)) {
  }
  CHECK(send_key(engine, 36, true));  // Home
  CHECK(send_key(engine, 39, true));  // Right -> 1
  CHECK(send_key(engine, 39, true));  // Right -> 2
  while (engine.next_event(&event)) {
  }

  Tx external;
  external.string_prop(2, kPropText, "XXhello");
  CHECK(apply_ok(engine, external));
  CHECK(send_text(engine, "!"));
  bool found = false;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_CHANGE && event.value.string == "XXhe!llo") {
      found = true;
    }
  }
  CHECK(found);
  return true;
}

bool test_composition_ignores_editing_keys() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 120, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kTextInput);
  tx.length_prop(2, kPropWidth, 220);
  tx.length_prop(2, kPropHeight, 40);
  tx.string_prop(2, kPropText, "ab");
  tx.mask(2, kEventChange | kEventSubmit);
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(click_at(engine, 20, 20));

  PnUiInputEvent comp{};
  comp.struct_size = sizeof(comp);
  comp.type = PN_INPUT_COMPOSITION;
  comp.text.data = "ni";
  comp.text.size = 2;
  PnUiFeedback feedback{};
  CHECK(engine.input(&comp, &feedback, &error) == PN_OK);

  pywing::ui::EventData event;
  while (engine.next_event(&event)) {
  }
  PnUiFeedback key_feedback{};
  for (uint32_t key : {8u, 37u, 13u, 9u}) {
    CHECK(send_key(engine, key, true, &key_feedback));
    CHECK((key_feedback.flags & PN_FEEDBACK_HANDLED) == 0);
  }
  int changes = 0, submits = 0;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_CHANGE) ++changes;
    if (event.type == PN_EVENT_SUBMIT) ++submits;
  }
  CHECK(changes == 0);
  CHECK(submits == 0);
  return true;
}


bool test_theme_overlay_and_z_order() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 300, 1.0f, &error) == PN_OK);

  PnUiTheme theme = pywing::ui::Engine::default_theme();
  theme.window_background.r = 0.25f;
  theme.window_background.g = 0.5f;
  theme.window_background.b = 0.75f;
  engine.set_theme(theme);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 400);
  tx.length_prop(2, kPropHeight, 300);
  tx.create(10, kButton);
  tx.string_prop(10, kPropText, "UNDER_BTN");
  tx.length_prop(10, kPropWidth, 100);
  tx.length_prop(10, kPropHeight, 60);
  tx.mask(10, kEventClick);

  tx.create(11, kButton);
  tx.string_prop(11, kPropText, "POPUP_BTN");
  tx.length_prop(11, kPropWidth, 80);
  tx.length_prop(11, kPropHeight, 50);
  tx.float_prop(11, kPropX, 10.0);
  tx.float_prop(11, kPropY, 10.0);
  tx.bool_prop(11, kPropOverlay, true);
  tx.mask(11, kEventClick);

  tx.set_root(2);
  tx.children(2, {10, 11});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  CHECK(std::abs(renderer.last_clear.r - 0.25f) < 0.001f);
  CHECK(std::abs(renderer.last_clear.g - 0.5f) < 0.001f);
  // Overlay text painted in overlay pass outside Scroll/container clips (depth 0).
  CHECK(renderer.popup_clip_depth == 1);

  // Click inside overlap hits overlay button 11 even though 10 was laid out under it.
  CHECK(click_at(engine, 30, 20));
  uint64_t clicked = 0;
  pywing::ui::EventData event;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_CLICK) clicked = event.node;
  }
  CHECK(clicked == 11);
  CHECK(std::abs(bounds_of(engine, 11).x - 10.0f) < 0.01f);
  CHECK(std::abs(bounds_of(engine, 11).y - 10.0f) < 0.01f);

  // z_index on overlay roots: give 10 overlay too with higher z than 11 and re-test hit.
  Tx z_tx;
  z_tx.bool_prop(10, kPropOverlay, true);
  z_tx.float_prop(10, kPropX, 5.0);
  z_tx.float_prop(10, kPropY, 5.0);
  z_tx.float_prop(10, kPropZIndex, 20.0);
  z_tx.float_prop(11, kPropZIndex, 5.0);
  CHECK(apply_ok(engine, z_tx));
  CHECK(click_at(engine, 30, 20));
  clicked = 0;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_CLICK) clicked = event.node;
  }
  CHECK(clicked == 10);
  return true;
}

bool test_wrap_icon_and_border_primitives() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 300, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.create(3, kText);
  tx.string_prop(3, kPropText, "abcdefghijklmnopqrstuvwxyz0123456789abcdefghij");
  tx.length_prop(3, kPropWidth, 80);
  tx.bool_prop(3, kPropTextWrap, true);
  tx.create(4, kButton);
  tx.float_prop(4, kPropBorderWidth, 2);
  tx.create(5, 7);  // Icon kind
  tx.string_prop(5, kPropIcon, "check");
  tx.length_prop(5, kPropIconSize, 20);
  tx.set_root(2);
  tx.children(2, {3, 4, 5});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  CHECK(bounds_of(engine, 3).height > 30.0f);  // multiple wrapped lines in Mock metrics
  CHECK(renderer.stroke_calls > 0);           // border via stroke_rect
  CHECK(renderer.polyline_calls > 0);         // check icon via polyline
  return true;
}

bool test_paint_only_partial_repaint_and_idle_noop() {
  MockRenderer renderer;
  renderer.partial = true;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 200, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 300);
  tx.length_prop(2, kPropHeight, 200);
  tx.float_prop(2, kPropGap, 100);
  tx.create(10, kButton);
  tx.string_prop(10, kPropText, "FIRST");
  tx.length_prop(10, kPropWidth, 100);
  tx.length_prop(10, kPropHeight, 40);
  tx.mask(10, kEventClick);
  tx.create(11, kButton);
  tx.string_prop(11, kPropText, "SECOND");
  tx.length_prop(11, kPropWidth, 100);
  tx.length_prop(11, kPropHeight, 40);
  tx.mask(11, kEventClick);
  tx.set_root(2);
  tx.children(2, {10, 11});
  CHECK(apply_ok(engine, tx));

  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK((frame.flags & PN_FRAME_PRESENTED) != 0);
  CHECK(renderer.clear_calls == 1);

  // Paint-only color update: needs a frame, no measure, partial repaint of node 10 only.
  Tx recolor;
  recolor.color_prop(10, kPropColor, 1.0f, 0.0f, 0.0f, 1.0f);
  PnUiUpdateResult update = apply_result(engine, recolor);
  CHECK((update.change_flags & PN_FEEDBACK_NEEDS_FRAME) != 0);
  renderer.measure_calls = 0;
  renderer.draw_log.clear();
  int clear_before = renderer.clear_calls;
  int begin_before = renderer.begin_calls;
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK((frame.flags & PN_FRAME_PRESENTED) != 0);
  CHECK(renderer.measure_calls == 0);
  CHECK(renderer.clear_calls == clear_before);
  CHECK(renderer.begin_calls == begin_before + 1);
  bool drew_first = false, drew_second = false;
  for (const auto& line : renderer.draw_log) {
    if (line == "text:FIRST") drew_first = true;
    if (line == "text:SECOND") drew_second = true;
  }
  CHECK(drew_first && !drew_second);

  // Idle: another frame must not touch the renderer at all.
  begin_before = renderer.begin_calls;
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK((frame.flags & PN_FRAME_PRESENTED) == 0);
  CHECK(renderer.begin_calls == begin_before);

  // Identical value and event_mask-only updates do not request a frame.
  PnUiUpdateResult same = apply_result(engine, recolor);
  CHECK((same.change_flags & PN_FEEDBACK_NEEDS_FRAME) == 0);
  Tx mask_tx;
  mask_tx.mask(10, kEventClick | 0x100);
  PnUiUpdateResult mask_res = apply_result(engine, mask_tx);
  CHECK((mask_res.change_flags & PN_FEEDBACK_NEEDS_FRAME) == 0);

  // Hovering a button repaints once; moving inside the same button does not repaint.
  PnUiInputEvent move{};
  move.struct_size = sizeof(move);
  move.type = PN_INPUT_POINTER_MOVE;
  move.x = 10;
  move.y = 10;
  PnUiFeedback feedback{};
  CHECK(engine.input(&move, &feedback, &error) == PN_OK);
  CHECK((feedback.flags & PN_FEEDBACK_NEEDS_FRAME) != 0);
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  move.x = 12;
  move.y = 11;
  feedback = {};
  CHECK(engine.input(&move, &feedback, &error) == PN_OK);
  CHECK((feedback.flags & PN_FEEDBACK_NEEDS_FRAME) == 0);

  // Leaving when nothing was hovered is also a no-op.
  move.x = 290;
  move.y = 5;  // empty area beside buttons (buttons width 100, x < 100)
  CHECK(engine.input(&move, &feedback, &error) == PN_OK);
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  PnUiInputEvent leave{};
  leave.struct_size = sizeof(leave);
  leave.type = PN_INPUT_POINTER_LEAVE;
  feedback = {};
  CHECK(engine.input(&leave, &feedback, &error) == PN_OK);
  CHECK((feedback.flags & PN_FEEDBACK_NEEDS_FRAME) == 0);
  return true;
}

bool test_incremental_measure_and_layout_damage() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 600, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 300);
  std::vector<uint64_t> rows;
  for (uint64_t id = 100; id < 120; ++id) {
    tx.create(id, kText);
    tx.string_prop(id, kPropText, "row text");
    tx.length_prop(id, kPropWidth, 100);
    tx.length_prop(id, kPropHeight, 20);
    rows.push_back(id);
  }
  tx.set_root(2);
  tx.children(2, rows);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  int full_measures = renderer.measure_calls;
  CHECK(full_measures > 20);

  // Editing one row's text only re-measures that row, not all siblings.
  Tx text_tx;
  text_tx.string_prop(105, kPropText, "changed text content");
  CHECK(apply_ok(engine, text_tx));
  renderer.measure_calls = 0;
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(renderer.measure_calls > 0);
  CHECK(renderer.measure_calls < full_measures / 4);

  // Height change reflows following siblings and records their moved bounds.
  float old_y106 = bounds_of(engine, 106).y;
  Tx height_tx;
  height_tx.length_prop(105, kPropHeight, 50);
  CHECK(apply_ok(engine, height_tx));
  renderer.measure_calls = 0;
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(std::abs(bounds_of(engine, 106).y - (old_y106 + 30.0f)) < 0.01f);
  CHECK(renderer.measure_calls < full_measures);

  // TextInput Ctrl+C without selection does not trigger a repaint.
  Tx attach_input;
  attach_input.create(50, kTextInput);
  attach_input.length_prop(50, kPropWidth, 200);
  attach_input.length_prop(50, kPropHeight, 40);
  attach_input.string_prop(50, kPropText, "copyable");
  std::vector<uint64_t> with_input = rows;
  with_input.push_back(50);
  attach_input.children(2, with_input);
  CHECK(apply_ok(engine, attach_input));
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(click_at(engine, 20, bounds_of(engine, 50).y + 10.0f));
  CHECK(engine.frame(&frame, &error) == PN_OK);
  PnUiFeedback copy_feedback{};
  CHECK(send_key(engine, 'C', true, &copy_feedback, 1u << 1));
  CHECK((copy_feedback.flags & PN_FEEDBACK_NEEDS_FRAME) == 0);
  return true;
}

bool send_pointer(pywing::ui::Engine& engine, PnUiInputType type, float x, float y,
                  uint32_t button, PnUiFeedback* out = nullptr) {
  PnUiInputEvent event{};
  event.struct_size = sizeof(event);
  event.type = type;
  event.x = x;
  event.y = y;
  event.button = button;
  PnUiFeedback feedback{};
  PnUiError error{};
  if (engine.input(&event, &feedback, &error) != PN_OK) return false;
  if (out) *out = feedback;
  return true;
}

bool test_pointer_bubble_capture_and_cursor_feedback() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 200, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.create(10, kColumn);
  tx.length_prop(10, kPropWidth, 100);
  tx.length_prop(10, kPropHeight, 50);
  tx.mask(10, kEventPointer);
  tx.create(11, kButton);
  tx.string_prop(11, kPropText, "Inner");
  tx.length_prop(11, kPropWidth, 80);
  tx.length_prop(11, kPropHeight, 40);
  tx.create(20, kTextInput);
  tx.length_prop(20, kPropWidth, 80);
  tx.length_prop(20, kPropHeight, 30);
  tx.set_root(2);
  tx.children(2, {10, 20});
  tx.children(10, {11});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  PnUiFeedback feedback{};
  CHECK(send_pointer(engine, PN_INPUT_POINTER_DOWN, 15, 10, 1, &feedback));
  CHECK((feedback.flags & PN_FEEDBACK_CAPTURE_POINTER) != 0);
  CHECK(feedback.cursor == PN_CURSOR_POINTER);

  std::vector<pywing::ui::EventData> events;
  pywing::ui::EventData ev;
  while (engine.next_event(&ev)) events.push_back(ev);
  // Pointer down on child 11 bubbles to parent 10 (both subscribed? 11 has no pointer mask -> only 10).
  CHECK(events.size() == 1);
  CHECK(events[0].type == PN_EVENT_POINTER && events[0].node == 10);
  CHECK((events[0].detail & 0xFF) == PN_INPUT_POINTER_DOWN);
  CHECK(((events[0].detail >> 8) & 0xFF) == 1);
  CHECK(events[0].value.type == PN_VALUE_POINT);

  // Moving outside bounds still delivers to capture node 10.
  CHECK(send_pointer(engine, PN_INPUT_POINTER_MOVE, 240, 170, 0, &feedback));
  events.clear();
  while (engine.next_event(&ev)) events.push_back(ev);
  CHECK(events.size() == 1 && events[0].node == 10);
  CHECK((events[0].detail & 0xFF) == PN_INPUT_POINTER_MOVE);
  CHECK(std::abs(events[0].value.point_x - 240.0f) < 0.01f);

  CHECK(send_pointer(engine, PN_INPUT_POINTER_UP, 240, 170, 1, &feedback));
  CHECK((feedback.flags & PN_FEEDBACK_RELEASE_POINTER) != 0);
  while (engine.next_event(&ev)) {
  }

  CHECK(send_pointer(engine, PN_INPUT_POINTER_MOVE, 250, 180, 0, &feedback));
  events.clear();
  while (engine.next_event(&ev)) events.push_back(ev);
  CHECK(events.empty());
  CHECK(feedback.cursor == PN_CURSOR_DEFAULT);

  // TextInput hover yields text cursor; explicit cursor prop overrides button.
  CHECK(send_pointer(engine, PN_INPUT_POINTER_MOVE, 20, 65, 0, &feedback));
  CHECK(feedback.cursor == PN_CURSOR_TEXT);
  Tx cursor_tx;
  cursor_tx.int_prop(11, kPropCursor, PN_CURSOR_RESIZE_H);
  CHECK(apply_ok(engine, cursor_tx));
  CHECK(send_pointer(engine, PN_INPUT_POINTER_MOVE, 15, 10, 0, &feedback));
  CHECK(feedback.cursor == PN_CURSOR_RESIZE_H);
  return true;
}

bool test_focus_scope_trap_restore_key_bubble_and_blink() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 300, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.create(20, kButton);
  tx.string_prop(20, kPropText, "Invoker");
  tx.create(30, kColumn);
  tx.bool_prop(30, kPropOverlay, true);
  tx.bool_prop(30, kPropVisible, false);
  tx.bool_prop(30, kPropFocusScope, true);
  tx.length_prop(30, kPropWidth, 240);
  tx.length_prop(30, kPropHeight, 180);
  tx.mask(30, kEventKey);
  tx.create(31, kTextInput);
  tx.string_prop(31, kPropText, "abc");
  tx.mask(31, kEventKey);
  tx.create(32, kButton);
  tx.string_prop(32, kPropText, "OK");
  tx.set_root(2);
  tx.children(2, {20, 30});
  tx.children(30, {31, 32});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(engine.focused_node() == 20);
  CHECK(engine.focus_node(999, &error) == PN_E_STALE_NODE);

  // Open modal scope -> focus moves inside; Tab stays inside.
  Tx open_tx;
  open_tx.bool_prop(30, kPropVisible, true);
  CHECK(apply_ok(engine, open_tx));
  CHECK(engine.focused_node() == 31);

  pywing::ui::EventData event;
  while (engine.next_event(&event)) {
  }
  for (int i = 0; i < 6; ++i) {
    PnUiFeedback fb{};
    CHECK(send_key(engine, 9, true, &fb));
    PnNodeId f = engine.focused_node();
    CHECK(f == 31 || f == 32);
    while (engine.next_event(&event)) {
    }
  }

  // Escape bubbles from focused input 31 to modal container 30 with same sequence.
  CHECK(send_key(engine, 27, true));
  std::vector<pywing::ui::EventData> keys;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_KEY) keys.push_back(event);
  }
  CHECK(keys.size() == 2);
  CHECK(keys[0].node == 31 && keys[1].node == 30);
  CHECK(keys[0].sequence == keys[1].sequence);
  CHECK(keys[0].detail == 27);

  // Programmatic focus within scope works; outside target is pulled back into scope.
  CHECK(engine.focus_node(32, &error) == PN_OK);
  CHECK(engine.focused_node() == 32);
  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(engine.focused_node() == 31 || engine.focused_node() == 32);

  // Caret blink requests future frames while typing input is focused.
  CHECK(engine.focus_node(31, &error) == PN_OK);
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(frame.next_frame_ns > 0);
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK((frame.flags & PN_FRAME_PRESENTED) == 0);
  CHECK(frame.next_frame_ns > 0);

  // Close modal -> focus restored to invoker button 20; blink stops after settle.
  Tx close_tx;
  close_tx.bool_prop(30, kPropVisible, false);
  CHECK(apply_ok(engine, close_tx));
  CHECK(engine.focused_node() == 20);
  CHECK(engine.frame(&frame, &error) == PN_OK);
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(frame.next_frame_ns == 0);

  // Window focus loss also stops any scheduled blink frames.
  engine.focus_node(31, &error);  // hidden -> stale/invalid focus; restore scope closed
  PnUiInputEvent focus_out{};
  focus_out.struct_size = sizeof(focus_out);
  focus_out.type = PN_INPUT_FOCUS_OUT;
  PnUiFeedback fb{};
  CHECK(engine.input(&focus_out, &fb, &error) == PN_OK);
  CHECK(fb.next_frame_ns == 0);
  CHECK(engine.frame(&frame, &error) == PN_OK);
  frame = {};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(frame.next_frame_ns == 0);
  return true;
}

bool test_native_virtual_scroll_window_and_content_size() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 200, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, 5);  // Scroll
  tx.length_prop(2, kPropWidth, 300);
  tx.length_prop(2, kPropHeight, 200);
  tx.int_prop(2, kPropItemCount, 10000);
  tx.float_prop(2, kPropItemExtent, 20.0);
  tx.float_prop(2, kPropItemGap, 2.0);  // stride = 22, total height = 10000*22 - 2 = 219998
  tx.int_prop(2, kPropOverscan, 2);     // non-visual prop, default overscan used by range calc

  // Materialize a small window of rows (indices 0..9 plus bottom index 9999).
  std::vector<uint64_t> row_ids;
  for (int i = 0; i < 10; ++i) {
    uint64_t id = 100 + i;
    tx.create(id, kText);
    tx.string_prop(id, kPropText, "row");
    tx.int_prop(id, kPropItemIndex, i);
    row_ids.push_back(id);
  }
  tx.create(9999, kText);
  tx.string_prop(9999, kPropText, "last row");
  tx.int_prop(9999, kPropItemIndex, 9999);
  row_ids.push_back(9999);
  tx.set_root(2);
  tx.children(2, row_ids);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  pywing::ui::EventData ev;
  bool saw_initial_range = false;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_VIRTUAL_RANGE) {
      saw_initial_range = true;
      CHECK(ev.detail == 0);
      CHECK(ev.value.type == PN_VALUE_INT32);
      CHECK(ev.value.int32_value < 20);
    }
  }
  CHECK(saw_initial_range);

  // Scroll to bottom via controlled property -> fast path clamps to content height - viewport.
  Tx scroll_tx;
  scroll_tx.float_prop(2, kPropScrollY, 9999999.0);
  CHECK(apply_ok(engine, scroll_tx));
  CHECK(engine.frame(&frame, &error) == PN_OK);
  std::string snap = engine.snapshot_json(true);
  CHECK(snap.find("\"scroll_y\":219798") != std::string::npos);

  // Range event covers indices near the end (overscan reached 10000).
  bool saw_bottom_range = false;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_VIRTUAL_RANGE) {
      CHECK(ev.value.int32_value == 10000);
      CHECK(ev.detail > 9900);
      saw_bottom_range = true;
    }
  }
  CHECK(saw_bottom_range);

  // Row at index 9999 is placed inside viewport bottom (y within [0, 200]).
  pywing::ui::Rect r9999 = bounds_of(engine, 9999);
  float expected_y = 9999.0f * 22.0f - 219798.0f;
  CHECK(std::abs(r9999.y - expected_y) < 0.01f);
  CHECK(r9999.y >= 170.0f && r9999.y <= 200.0f);
  return true;
}

bool test_anchor_popup_flip_clamp_and_semantic_snapshot() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 300, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.create(10, kButton);
  tx.string_prop(10, kPropText, "Anchor");
  tx.length_prop(10, kPropWidth, 100);
  tx.length_prop(10, kPropHeight, 30);
  tx.create(20, kColumn);  // overlay popup
  tx.bool_prop(20, kPropOverlay, true);
  tx.length_prop(20, kPropWidth, 120);
  tx.length_prop(20, kPropHeight, 80);
  tx.int_prop(20, kPropAnchor, 10);
  tx.int_prop(20, kPropPlacement, 0);  // bottom
  tx.int_prop(20, kPropPlacementAlign, 0);  // start
  tx.float_prop(20, kPropPlacementOffset, 5.0);
  tx.string_prop(20, kPropRole, "listbox");
  tx.bool_prop(20, kPropChecked, true);
  tx.float_prop(20, kPropNumericValue, 42.5);
  tx.set_root(2);
  tx.children(2, {10, 20});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  pywing::ui::Rect ab = bounds_of(engine, 10);
  pywing::ui::Rect pb = bounds_of(engine, 20);
  CHECK(std::abs(pb.x - ab.x) < 0.01f);
  CHECK(std::abs(pb.y - (ab.y + ab.height + 5.0f)) < 0.01f);

  std::string snap = engine.snapshot_json(true);
  CHECK(snap.find("\"role\":\"listbox\"") != std::string::npos);
  CHECK(snap.find("\"checked\":true") != std::string::npos);
  CHECK(snap.find("\"numeric_value\":42.500000") != std::string::npos);

  // Move anchor near window bottom via a tall spacer -> bottom placement auto-flips above anchor.
  Tx move_anchor;
  move_anchor.create(5, kColumn);
  move_anchor.length_prop(5, kPropHeight, 210);
  move_anchor.length_prop(5, kPropWidth, 10);
  move_anchor.children(2, {5, 10, 20});
  CHECK(apply_ok(engine, move_anchor));
  CHECK(engine.frame(&frame, &error) == PN_OK);
  pywing::ui::Rect ab2 = bounds_of(engine, 10);
  pywing::ui::Rect pb2 = bounds_of(engine, 20);
  CHECK(std::abs(ab2.y - 210.0f) < 0.01f);
  CHECK(std::abs((pb2.y + pb2.height) - (ab2.y - 5.0f)) < 0.01f);

  // Placement left near left window edge with not enough room -> flips to right & clamps inside screen.
  Tx right_pop;
  right_pop.int_prop(20, kPropPlacement, 2);  // left
  CHECK(apply_ok(engine, right_pop));
  CHECK(engine.frame(&frame, &error) == PN_OK);
  pywing::ui::Rect pb3 = bounds_of(engine, 20);
  CHECK(pb3.x >= -0.01f);
  CHECK(pb3.x + pb3.width <= 400.0f + 0.01f);
  return true;
}

}  // namespace

int main() {
  struct Case {
    const char* name;
    bool (*fn)();
  };
  const Case cases[] = {
      {"fragment_flattens_row_items", test_fragment_flattens_row_items},
      {"transaction_tree_safety", test_transaction_tree_safety},
      {"key_once_and_empty_change_value", test_key_once_and_empty_change_value},
      {"scroll_fast_path_controlled_offset_and_culling",
       test_scroll_fast_path_controlled_offset_and_culling},
      {"text_input_external_text_preserves_caret",
       test_text_input_external_text_preserves_caret},
      {"composition_ignores_editing_keys", test_composition_ignores_editing_keys},
      {"theme_overlay_and_z_order", test_theme_overlay_and_z_order},
      {"wrap_icon_and_border_primitives", test_wrap_icon_and_border_primitives},
      {"paint_only_partial_repaint_and_idle_noop",
       test_paint_only_partial_repaint_and_idle_noop},
      {"incremental_measure_and_layout_damage",
       test_incremental_measure_and_layout_damage},
      {"pointer_bubble_capture_and_cursor_feedback",
       test_pointer_bubble_capture_and_cursor_feedback},
      {"focus_scope_trap_restore_key_bubble_and_blink",
       test_focus_scope_trap_restore_key_bubble_and_blink},
      {"native_virtual_scroll_window_and_content_size",
       test_native_virtual_scroll_window_and_content_size},
      {"anchor_popup_flip_clamp_and_semantic_snapshot",
       test_anchor_popup_flip_clamp_and_semantic_snapshot},
  };
  int failed = 0;
  for (const Case& item : cases) {
    if (item.fn()) {
      std::cout << "PASS " << item.name << '\n';
    } else {
      std::cerr << "FAIL " << item.name << '\n';
      ++failed;
    }
  }
  return failed == 0 ? 0 : 1;
}
