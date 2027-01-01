#include "pn_ui.h"
#include "ui_engine.h"
#include <memory>

#include <algorithm>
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
constexpr uint32_t kImage = 8;
constexpr uint32_t kRichText = 9;
constexpr uint32_t kProgress = 10;

constexpr uint32_t kEventChange = 1 << 1;
constexpr uint32_t kEventSubmit = 1 << 2;
constexpr uint32_t kEventKey = 1 << 4;
constexpr uint32_t kEventScroll = 1 << 6;
constexpr uint32_t kEventClick = 1 << 0;

constexpr uint32_t kPropWidth = 0x0100;
constexpr uint32_t kPropHeight = 0x0101;
constexpr uint32_t kPropGap = 0x0102;
constexpr uint32_t kPropPadding = 0x0103;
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
constexpr uint32_t kPropOpacity = 0x011A;
constexpr uint32_t kPropShadow = 0x011B;
constexpr uint32_t kPropHoverFactor = 0x011C;
constexpr uint32_t kPropPressedFactor = 0x011D;
constexpr uint32_t kPropDisabledOpacity = 0x011E;
constexpr uint32_t kPropFocusOutlineOffset = 0x011F;
constexpr uint32_t kPropTransition = 0x0120;
constexpr uint32_t kPropFontWeight = 0x0308;
constexpr uint32_t kPropFontFamily = 0x0309;
constexpr uint32_t kPropTextSpans = 0x030A;
constexpr uint32_t kPropSelectable = 0x030B;
constexpr uint32_t kPropImageSource = 0x0402;
constexpr uint32_t kPropProgress = 0x0700;
constexpr uint32_t kPropProgressTrack = 0x0701;
constexpr uint32_t kPropProgressFill = 0x0702;
constexpr uint32_t kPropSliderValue = 0x0703;
constexpr uint32_t kPropSliderMin = 0x0704;
constexpr uint32_t kPropSliderMax = 0x0705;
constexpr uint32_t kPropSliderStep = 0x0706;
constexpr uint32_t kPropFocusable = 0x0501;
constexpr uint32_t kPropBackground = 0x0201;
constexpr uint32_t kPropHoverBackground = 0x0205;
constexpr uint32_t kPropHoverColor = 0x0206;
constexpr uint32_t kPropRadius = 0x0202;
constexpr uint32_t kPropReadOnly = 0x0502;
constexpr uint32_t kPropMultiline = 0x030C;
constexpr uint32_t kPropTabIndent = 0x030D;
constexpr uint32_t kPropTabWidth = 0x030E;
constexpr uint32_t kModShift = 1u;
constexpr uint32_t kModCtrl = 2u;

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
    if (text.find('\n') != std::string::npos) {
      ++measure_calls;
      measured_texts.push_back(text);
      measured_options.push_back(options);
      float char_w = options.font_size * 0.5f;
      float lh = options.line_height > 0 ? options.line_height : options.font_size * 1.2f;
      size_t lines = 0;
      float widest = 0.0f;
      size_t start = 0;
      while (true) {
        size_t nl = text.find('\n', start);
        size_t end = nl == std::string::npos ? text.size() : nl;
        size_t seg_len = end - start;
        size_t per_line = (options.wrap && max_width > 0 && max_width < 10000.0f)
                              ? std::max<size_t>(1, static_cast<size_t>(max_width / char_w))
                              : std::max<size_t>(1, seg_len);
        size_t chunks = seg_len == 0 ? 1 : (seg_len + per_line - 1) / per_line;
        lines += chunks;
        widest = std::max(widest, std::min(static_cast<float>(seg_len) * char_w,
                                           per_line * char_w));
        if (nl == std::string::npos) break;
        start = nl + 1;
      }
      float w = options.wrap ? std::min(widest, max_width) : widest;
      return {w, static_cast<float>(lines) * lh};
    }
    ++measure_calls;
    measured_texts.push_back(text);
    measured_options.push_back(options);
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
                        const pywing::ui::TextOptions& options,
                        const pywing::ui::Color& color) override {
    (void)rect;
    ++draw_calls;
    draw_log.push_back("text:" + text);
    drawn_texts.push_back(text);
    drawn_options.push_back(options);
    draw_colors.push_back(color);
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
  void stroke_rect(const pywing::ui::Rect& rect, const pywing::ui::Color& color,
                   float radius, float width) override {
    (void)radius;
    (void)width;
    ++stroke_calls;
    stroke_rects.push_back(rect);
    stroke_colors.push_back(color);
  }
  void fill_ellipse(const pywing::ui::Rect&, const pywing::ui::Color&) override {
    ++ellipse_calls;
  }
  void draw_polyline(const std::vector<float>&, const pywing::ui::Color&,
                     float) override {
    ++polyline_calls;
  }
  void fill_rect(const pywing::ui::Rect& rect, const pywing::ui::Color& color,
                 float radius) override {
    (void)radius;
    ++fill_calls;
    fill_rects.push_back(rect);
    fill_colors.push_back(color);
  }
  void draw_image(const std::string& source, const pywing::ui::Rect& rect,
                  float radius, float opacity) override {
    (void)radius;
    image_sources.push_back(source);
    image_rects.push_back(rect);
    image_opacities.push_back(opacity);
  }
  pywing::ui::Rect text_caret_rect(const std::string& text,
                                   const pywing::ui::Rect& rect,
                                   const pywing::ui::TextOptions& options,
                                   size_t byte_offset) override {
    if (text.find('\n') == std::string::npos) {
      return Renderer::text_caret_rect(text, rect, options, byte_offset);
    }
    byte_offset = std::min(byte_offset, text.size());
    float char_w = options.font_size * 0.5f;
    float lh = options.line_height > 0 ? options.line_height : options.font_size * 1.2f;
    size_t line_start = 0;
    size_t row = 0;
    for (size_t i = 0; i < byte_offset; ++i) {
      if (text[i] == '\n') {
        line_start = i + 1;
        ++row;
      }
    }
    return {rect.x + static_cast<float>(byte_offset - line_start) * char_w,
            rect.y + static_cast<float>(row) * lh, 1.0f, lh};
  }

  size_t hit_test_text_position(const std::string& text,
                                const pywing::ui::Rect& rect,
                                const pywing::ui::TextOptions& options,
                                float x, float y) override {
    if (text.find('\n') == std::string::npos) {
      return Renderer::hit_test_text_position(text, rect, options, x, y);
    }
    float char_w = options.font_size * 0.5f;
    float lh = options.line_height > 0 ? options.line_height : options.font_size * 1.2f;
    std::vector<std::pair<size_t, size_t>> lines;
    size_t start = 0;
    while (true) {
      size_t nl = text.find('\n', start);
      size_t end = nl == std::string::npos ? text.size() : nl;
      lines.emplace_back(start, end);
      if (nl == std::string::npos) break;
      start = nl + 1;
    }
    float local_y = std::max(0.0f, y - rect.y);
    int row = static_cast<int>(local_y / lh);
    row = std::clamp(row, 0, static_cast<int>(lines.size()) - 1);
    auto [ls, le] = lines[static_cast<size_t>(row)];
    int col = static_cast<int>(std::floor((x - rect.x) / char_w + 0.5f));
    col = std::clamp(col, 0, static_cast<int>(le - ls));
    return ls + static_cast<size_t>(col);
  }

  void draw_text(const std::string&, const pywing::ui::Rect&, float,
                 const pywing::ui::Color&, bool) override {
    ++draw_calls;
  }
  PnStatus end_frame() override {
    ++end_calls;
    return PN_OK;
  }
  bool frame_skipped() const override { return skip_frames; }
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
  bool skip_frames = false;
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
  std::vector<std::string> measured_texts;
  std::vector<pywing::ui::TextOptions> measured_options;
  std::vector<std::string> drawn_texts;
  std::vector<pywing::ui::TextOptions> drawn_options;
  std::vector<pywing::ui::Color> draw_colors;
  std::vector<pywing::ui::Rect> stroke_rects;
  std::vector<pywing::ui::Color> stroke_colors;
  std::vector<pywing::ui::Rect> fill_rects;
  std::vector<pywing::ui::Color> fill_colors;
  std::vector<std::string> image_sources;
  std::vector<pywing::ui::Rect> image_rects;
  std::vector<float> image_opacities;

  void clear_records() {
    measured_texts.clear();
    measured_options.clear();
    drawn_texts.clear();
    drawn_options.clear();
    draw_colors.clear();
    stroke_rects.clear();
    stroke_colors.clear();
    fill_rects.clear();
    fill_colors.clear();
    image_sources.clear();
    image_rects.clear();
    image_opacities.clear();
    clips.clear();
  }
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
  void fill_prop(uint64_t id, uint32_t prop) {
    begin(5, 32);
    u64(id);
    u32(prop);
    u32(PN_VALUE_LENGTH);
    u32(3);
    f32(0.0f);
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
  void insets_prop(uint64_t id, uint32_t prop, float l, float t, float r, float b) {
    begin(5, 40);
    u64(id);
    u32(prop);
    u32(PN_VALUE_INSETS);
    f32(l);
    f32(t);
    f32(r);
    f32(b);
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

bool test_unknown_node_kind_rejected_atomically() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 200, 1.0f, &error) == PN_OK);

  Tx good;
  good.create(2, kColumn);
  good.set_root(2);
  CHECK(apply_ok(engine, good));

  Tx bad;
  bad.create(3, kButton);
  bad.create(4, 99);
  bad.set_root(3);
  PnUiError tx_error{};
  tx_error.struct_size = sizeof(tx_error);
  PnUiUpdateResult result{};
  result.struct_size = sizeof(result);
  std::vector<uint8_t> data = bad.finish();
  PnStatus st = engine.apply(data.data(), data.size(), &result, &tx_error);
  CHECK(st == PN_E_INVALID_TRANSACTION);
  CHECK(std::string(tx_error.message).find("unsupported node kind") !=
        std::string::npos);

  PnUiRect rect{};
  CHECK(engine.node_bounds(3, &rect, &error) < 0);
  CHECK(engine.node_bounds(2, &rect, &error) == PN_OK);
  Tx follow_up;
  follow_up.create(5, kColumn);
  follow_up.set_root(5);
  CHECK(apply_ok(engine, follow_up));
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


bool test_text_padding_measure_and_update() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 200, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 400);
  tx.length_prop(2, kPropHeight, 200);
  tx.int_prop(2, 0x0104, 0);  // kPropAlign = kAlignStart (no cross stretch)
  tx.create(3, kText);
  tx.string_prop(3, kPropText, "Hello");
  tx.create(4, kText);
  tx.string_prop(4, kPropText, "Hello");
  tx.insets_prop(4, kPropPadding, 8.0f, 6.0f, 10.0f, 4.0f);
  tx.children(2, {3, 4});
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error) == PN_OK);

  PnUiRect r3{}, r4{};
  CHECK(engine.node_bounds(3, &r3, &error) == PN_OK);
  CHECK(engine.node_bounds(4, &r4, &error) == PN_OK);
  CHECK(std::abs((r4.width - r3.width) - 18.0f) < 0.01f);
  CHECK(std::abs((r4.height - r3.height) - 10.0f) < 0.01f);

  Tx tx2;
  tx2.insets_prop(4, kPropPadding, 20.0f, 2.0f, 20.0f, 2.0f);
  CHECK(apply_ok(engine, tx2));
  CHECK(engine.frame(&f, &error) == PN_OK);
  CHECK(engine.node_bounds(3, &r3, &error) == PN_OK);
  CHECK(engine.node_bounds(4, &r4, &error) == PN_OK);
  CHECK(std::abs((r4.width - r3.width) - 40.0f) < 0.01f);
  CHECK(std::abs((r4.height - r3.height) - 4.0f) < 0.01f);

  // New vector icon glyphs draw without errors.
  const char* names[] = {"search", "wifi", "bluetooth", "globe", "battery", "gear",
                         "sun", "moon", "display", "sound", "bell", "lock", "person",
                         "menu", "wallpaper", "accessibility", "hourglass", "info",
                         "chevron-left"};
  Tx tx3;
  uint64_t id = 10;
  std::vector<uint64_t> icons;
  for (const char* n : names) {
    tx3.create(id, 5);  // kIcon
    tx3.string_prop(id, kPropIcon, n);
    tx3.length_prop(id, kPropIconSize, 16);
    icons.push_back(id++);
  }
  tx3.children(2, icons);
  CHECK(apply_ok(engine, tx3));
  CHECK(engine.frame(&f, &error) == PN_OK);
  return true;
}


bool test_cross_axis_fill_under_center_align() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 100, 1.0f, &error) == PN_OK);
  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 300);
  tx.length_prop(2, kPropHeight, 100);
  tx.int_prop(2, 0x0104, 1);  // kPropAlign = kAlignCenter
  tx.create(3, kText);
  tx.string_prop(3, kPropText, "wide text content here");
  tx.fill_prop(3, kPropWidth);
  tx.children(2, {3});
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error) == PN_OK);
  PnUiRect r{};
  CHECK(engine.node_bounds(3, &r, &error) == PN_OK);
  CHECK(std::abs(r.width - 300.0f) < 0.01f);
  CHECK(std::abs(r.x) < 0.01f);
  return true;
}


bool test_wrapped_text_in_row_flex_sizes_parent_height() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(740, 700, 1.0f, &error) == PN_OK);

  // Root Row direction = 1
  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 740);
  tx.length_prop(2, kPropHeight, 700);
  tx.int_prop(2, 0x0106, 1);  // kPropDirection = row

  tx.create(3, kColumn);  // sidebar fixed width 232
  tx.length_prop(3, kPropWidth, 232);

  tx.create(4, kColumn);  // detail width fill, padding 20
  tx.fill_prop(4, kPropWidth);
  tx.insets_prop(4, kPropPadding, 20.0f, 20.0f, 20.0f, 20.0f);

  tx.create(5, kColumn);  // Card width fill, padding top 26 bottom 16, align center
  tx.fill_prop(5, kPropWidth);
  tx.insets_prop(5, kPropPadding, 24.0f, 26.0f, 24.0f, 16.0f);
  tx.int_prop(5, 0x0104, 1);  // kPropAlign = kAlignCenter

  tx.create(6, kText);  // wrapped long text width fill
  tx.string_prop(6, kPropText, std::string(160, 'W'));
  tx.bool_prop(6, kPropTextWrap, true);
  tx.fill_prop(6, kPropWidth);

  tx.children(5, {6});
  tx.children(4, {5});
  tx.children(2, {3, 4});
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error) == PN_OK);

  PnUiRect card{}, txt{};
  CHECK(engine.node_bounds(5, &card, &error) == PN_OK);
  CHECK(engine.node_bounds(6, &txt, &error) == PN_OK);
  // Text must wrap into at least 2 lines inside 420pt card inner width and fit inside card bounds.
  CHECK(txt.height > 20.0f);
  CHECK(txt.y + txt.height <= card.y + card.height + 0.5f);
  CHECK(std::abs((txt.y - card.y) - 26.0f) < 0.5f);
  CHECK(std::abs((card.y + card.height - (txt.y + txt.height)) - 16.0f) < 0.5f);
  return true;
}


bool test_slider_native_drag_and_change_event() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 80, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 300);
  tx.length_prop(2, kPropHeight, 80);
  tx.create(3, 11);  // kSlider
  tx.length_prop(3, kPropWidth, 220);
  tx.length_prop(3, kPropHeight, 24);
  tx.bool_prop(3, kPropFocusable, true);
  tx.float_prop(3, kPropSliderMin, 0.0);
  tx.float_prop(3, kPropSliderMax, 100.0);
  tx.float_prop(3, kPropSliderValue, 20.0);
  tx.color_prop(3, kPropProgressFill, 0.0f, 0.48f, 1.0f, 1.0f);
  tx.children(2, {3});
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error) == PN_OK);

  PnUiRect b{};
  CHECK(engine.node_bounds(3, &b, &error) == PN_OK);
  // Track travel is from x0 = b.x + 10 with span = width - 20. 50% target:
  float mid_x = b.x + b.width * 0.5f;
  float cy = b.y + b.height * 0.5f;

  PnUiInputEvent down{};
  down.struct_size = sizeof(down);
  down.type = PN_INPUT_POINTER_DOWN;
  down.x = mid_x;
  down.y = cy;
  down.button = 1;
  PnUiFeedback fb{};
  fb.struct_size = sizeof(fb);
  CHECK(engine.input(&down, &fb, &error) == PN_OK);
  CHECK((fb.flags & PN_FEEDBACK_CAPTURE_POINTER) != 0);
  CHECK((fb.flags & PN_FEEDBACK_HANDLED) != 0);

  // Drain pointer/click events until CHANGE
  pywing::ui::EventData ev{};
  bool got_change = false;
  double change_val = -1.0;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_CHANGE) {
      got_change = true;
      change_val = ev.value.number;
    }
  }
  CHECK(got_change);
  CHECK(std::abs(change_val - 50.0) < 0.6);

  PnUiInputEvent move{};
  move.struct_size = sizeof(move);
  move.type = PN_INPUT_POINTER_MOVE;
  move.x = b.x + 10.0f + (b.width - 20.0f) * 0.75f;
  move.y = cy;
  CHECK(engine.input(&move, &fb, &error) == PN_OK);
  got_change = false;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_CHANGE) {
      got_change = true;
      change_val = ev.value.number;
    }
  }
  CHECK(got_change);
  CHECK(std::abs(change_val - 75.0) < 0.5);

  PnUiInputEvent up{};
  up.struct_size = sizeof(up);
  up.type = PN_INPUT_POINTER_UP;
  up.x = move.x;
  up.y = cy;
  up.button = 1;
  CHECK(engine.input(&up, &fb, &error) == PN_OK);
  CHECK((fb.flags & PN_FEEDBACK_RELEASE_POINTER) != 0);

  // Frame draws slider without errors after drag.
  CHECK(engine.frame(&f, &error) == PN_OK);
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

bool has_stroke_width(const MockRenderer& renderer, float expected_width) {
  for (const auto& r : renderer.stroke_rects) {
    if (std::abs(r.width - expected_width) < 0.05f) return true;
  }
  return false;
}

bool send_mouse(pywing::ui::Engine& engine, PnUiInputType type, float x,
                float y, uint32_t button = 1, uint32_t modifiers = 0) {
  PnUiInputEvent event{};
  event.struct_size = sizeof(event);
  event.type = type;
  event.x = x;
  event.y = y;
  event.button = button;
  event.modifiers = modifiers;
  PnUiFeedback feedback{};
  PnUiError error{};
  return engine.input(&event, &feedback, &error) == PN_OK;
}

bool test_updater_primitives_layout_spans_and_snapshot() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(800, 400, 1.0f, &error) == PN_OK);

  const std::string fs(1, '\x1f');
  const std::string rs(1, '\x1e');
  std::string spans_prop =
      "Hello " + fs + "0" + fs + "0" + fs + "" + fs + "" + rs +
      std::string("\xE4\xB8\x96\xE7\x95\x8C") + fs + "18" + fs + "600" + fs +
      "Consolas" + fs + "#ff000080";

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 700);
  tx.length_prop(2, kPropHeight, 380);
  tx.int_prop(2, 0x0106, 1);  // direction row
  tx.int_prop(2, 0x0104, 0);  // align start (avoid cross-axis stretch)

  tx.create(10, kImage);
  tx.string_prop(10, kPropImageSource, "logo.png");
  tx.float_prop(10, kPropOpacity, 0.5);

  tx.create(11, kImage);
  tx.string_prop(11, kPropImageSource, "wide.png");
  tx.length_prop(11, kPropWidth, 120);
  tx.length_prop(11, kPropHeight, 48);

  tx.create(12, kProgress);
  tx.float_prop(12, kPropProgress, 0.25);
  tx.length_prop(12, kPropWidth, 200);

  tx.create(13, kRichText);
  tx.string_prop(13, kPropTextSpans, spans_prop);
  tx.float_prop(13, 0x0301, 14.0);
  tx.length_prop(13, kPropWidth, 220);
  tx.bool_prop(13, 0x030B, true);

  tx.set_root(2);
  tx.children(2, {10, 11, 12, 13});
  CHECK(apply_ok(engine, tx));

  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  auto b10 = bounds_of(engine, 10);
  auto b11 = bounds_of(engine, 11);
  auto b12 = bounds_of(engine, 12);
  CHECK(std::abs(b10.width - 64.0f) < 0.01f && std::abs(b10.height - 64.0f) < 0.01f);
  CHECK(std::abs(b11.width - 120.0f) < 0.01f && std::abs(b11.height - 48.0f) < 0.01f);
  CHECK(std::abs(b12.width - 200.0f) < 0.01f && std::abs(b12.height - 8.0f) < 0.01f);

  CHECK(!renderer.image_sources.empty());
  bool drew_logo = false;
  for (size_t i = 0; i < renderer.image_sources.size(); ++i) {
    if (renderer.image_sources[i] == "logo.png" &&
        std::abs(renderer.image_opacities[i] - 0.5f) < 0.001f) {
      drew_logo = true;
    }
  }
  CHECK(drew_logo);

  std::string plain = std::string("Hello ") + "\xE4\xB8\x96\xE7\x95\x8C";
  CHECK(!renderer.drawn_texts.empty());
  bool found_rich = false;
  for (size_t i = 0; i < renderer.drawn_texts.size(); ++i) {
    if (renderer.drawn_texts[i] != plain) continue;
    found_rich = true;
    const auto& opts = renderer.drawn_options[i];
    CHECK(opts.spans.size() == 2);
    CHECK(opts.spans[0].start_byte == 0 && opts.spans[0].end_byte == 6);
    CHECK(opts.spans[0].font_size == 0.0f && opts.spans[0].font_weight == 0);
    CHECK(!opts.spans[0].has_color && opts.spans[0].font_family.empty());
    CHECK(opts.spans[1].start_byte == 6 && opts.spans[1].end_byte == 12);
    CHECK(opts.spans[1].font_size > 17.99f && opts.spans[1].font_size < 18.01f);
    CHECK(opts.spans[1].font_weight == 600);
    CHECK(opts.spans[1].font_family == "Consolas");
    CHECK(opts.spans[1].has_color);
    CHECK(std::abs(opts.spans[1].color.r - 1.0f) < 0.001f);
    CHECK(opts.spans[1].color.g < 0.001f);
    CHECK(opts.spans[1].color.a > 0.49f && opts.spans[1].color.a < 0.51f);
  }
  CHECK(found_rich);
  CHECK(!renderer.measured_texts.empty());
  bool measured_rich = false;
  for (size_t i = 0; i < renderer.measured_texts.size(); ++i) {
    if (renderer.measured_texts[i] == plain) {
      measured_rich = true;
      CHECK(renderer.measured_options[i].spans.size() == 2);
    }
  }
  CHECK(measured_rich);

  std::string snap = engine.snapshot_json(true);
  CHECK(snap.find("\"role\":\"image\"") != std::string::npos);
  CHECK(snap.find("\"role\":\"progressbar\"") != std::string::npos);
  CHECK(snap.find("\"numeric_value\":0.250000") != std::string::npos);
  CHECK(snap.find("\"text\":\"" + plain + "\"") != std::string::npos);
  return true;
}

bool test_progress_animations_synthetic_time_and_visibility() {
  {
    MockRenderer renderer;
    pywing::ui::Engine engine(&renderer);
    PnUiError error{};
    CHECK(engine.resize(300, 100, 1.0f, &error) == PN_OK);
    Tx tx;
    tx.create(2, kProgress);
    tx.float_prop(2, kPropProgress, -1.0);
    tx.length_prop(2, kPropWidth, 200);
    tx.length_prop(2, kPropHeight, 8);
    tx.set_root(2);
    CHECK(apply_ok(engine, tx));

    PnUiFrameResult f{};
    CHECK(engine.frame(&f, &error, 1000000000ULL) == PN_OK);
    CHECK(f.next_frame_ns > 0);
    CHECK(renderer.fill_rects.size() >= 2);
    float first_x = renderer.fill_rects.back().x;

    renderer.clear_records();
    CHECK(engine.frame(&f, &error, 1300000000ULL) == PN_OK);
    CHECK(f.next_frame_ns > 0);
    CHECK(renderer.fill_rects.size() >= 2);
    float second_x = renderer.fill_rects.back().x;
    CHECK(std::abs(second_x - first_x) > 1.0f);
    float seg_width = renderer.fill_rects.back().width;
    CHECK(seg_width > 60.0f && seg_width < 90.0f);

    Tx hide;
    hide.bool_prop(2, kPropVisible, false);
    CHECK(apply_ok(engine, hide));
    renderer.clear_records();
    CHECK(engine.frame(&f, &error, 1400000000ULL) == PN_OK);
    CHECK(f.next_frame_ns == 0);
    CHECK(engine.frame(&f, &error, 1500000000ULL) == PN_OK);
    CHECK(f.next_frame_ns == 0);
    CHECK((f.flags & PN_FRAME_PRESENTED) == 0);
  }

  {
    MockRenderer renderer;
    pywing::ui::Engine engine(&renderer);
    PnUiError error{};
    CHECK(engine.resize(300, 100, 1.0f, &error) == PN_OK);
    Tx tx;
    tx.create(2, kProgress);
    tx.float_prop(2, kPropProgress, 0.0);
    tx.color_prop(2, kPropProgressFill, 0.0f, 0.48f, 1.0f, 1.0f);
    tx.length_prop(2, kPropWidth, 200);
    tx.length_prop(2, kPropHeight, 10);
    tx.set_root(2);
    CHECK(apply_ok(engine, tx));

    const uint64_t t0 = 10000000000ULL;
    PnUiFrameResult f{};
    CHECK(engine.frame(&f, &error, t0) == PN_OK);
    CHECK(f.next_frame_ns == 0);

    Tx update;
    update.float_prop(2, kPropProgress, 1.0);
    PnUiUpdateResult upd = apply_result(engine, update);
    CHECK((upd.change_flags & PN_FEEDBACK_NEEDS_FRAME) != 0);
    CHECK(upd.next_frame_ns > 0);

    renderer.clear_records();
    CHECK(engine.frame(&f, &error, t0) == PN_OK);
    CHECK(f.next_frame_ns > 0);

    renderer.clear_records();
    CHECK(engine.frame(&f, &error, t0 + 75000000ULL) == PN_OK);
    CHECK(f.next_frame_ns > 0);
    CHECK(!renderer.fill_rects.empty());
    float mid_w = renderer.fill_rects.back().width;
    CHECK(mid_w > 100.0f && mid_w < 199.0f);

    renderer.clear_records();
    CHECK(engine.frame(&f, &error, t0 + 160000000ULL) == PN_OK);
    CHECK(f.next_frame_ns == 0);
    CHECK(!renderer.fill_rects.empty());
    float end_w = renderer.fill_rects.back().width;
    CHECK(std::abs(end_w - 200.0f) < 0.01f);

    renderer.clear_records();
    CHECK(engine.frame(&f, &error, t0 + 200000000ULL) == PN_OK);
    CHECK(f.next_frame_ns == 0);
    CHECK((f.flags & PN_FRAME_PRESENTED) == 0);
  }
  return true;
}

bool test_button_factors_disabled_opacity_opacity_stack_and_focus_visible() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 200, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 300);
  tx.length_prop(2, kPropHeight, 200);
  tx.create(10, kButton);
  tx.string_prop(10, kPropText, "First");
  tx.color_prop(10, kPropColor, 1.0f, 1.0f, 1.0f, 1.0f);
  tx.color_prop(10, kPropBackground, 0.2f, 0.4f, 0.6f, 1.0f);
  tx.length_prop(10, kPropWidth, 100);
  tx.length_prop(10, kPropHeight, 40);
  tx.float_prop(10, kPropHoverFactor, 1.25);
  tx.float_prop(10, kPropPressedFactor, 0.5);
  tx.float_prop(10, kPropDisabledOpacity, 0.5);
  tx.float_prop(10, kPropFocusOutlineOffset, 3.0);
  tx.float_prop(10, kPropOpacity, 0.8);
  tx.mask(10, kEventClick);

  tx.create(11, kButton);
  tx.string_prop(11, kPropText, "Second");
  tx.length_prop(11, kPropWidth, 100);
  tx.length_prop(11, kPropHeight, 40);
  tx.mask(11, kEventClick);

  tx.set_root(2);
  tx.children(2, {10, 11});
  CHECK(apply_ok(engine, tx));

  PnUiFrameResult f{};
  CHECK(engine.focus_node(10, &error) == PN_OK);
  renderer.clear_records();
  CHECK(engine.frame(&f, &error) == PN_OK);
  CHECK(has_stroke_width(renderer, 106.0f));  // expanded by focus_outline_offset=3

  // Pointer click focuses button without keyboard focus-visible ring.
  CHECK(send_mouse(engine, PN_INPUT_POINTER_DOWN, 20.0f, 20.0f));
  CHECK(engine.focused_node() == 10);
  renderer.clear_records();
  CHECK(engine.frame(&f, &error) == PN_OK);
  CHECK(!has_stroke_width(renderer, 106.0f));

  // Pressed shade factor (0.5) on background with node opacity 0.8.
  bool pressed_found = false;
  for (size_t i = 0; i < renderer.fill_colors.size(); ++i) {
    const auto& c = renderer.fill_colors[i];
    if (std::abs(c.r - 0.1f) < 0.01f && std::abs(c.g - 0.2f) < 0.01f &&
        std::abs(c.b - 0.3f) < 0.01f && std::abs(c.a - 0.8f) < 0.01f) {
      pressed_found = true;
    }
  }
  CHECK(pressed_found);

  CHECK(send_mouse(engine, PN_INPUT_POINTER_UP, 20.0f, 20.0f));
  pywing::ui::EventData ev;
  int clicks = 0;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_CLICK && ev.node == 10) ++clicks;
  }
  CHECK(clicks == 1);

  // Hover shade factor (1.25).
  CHECK(send_mouse(engine, PN_INPUT_POINTER_MOVE, 30.0f, 20.0f, 0));
  renderer.clear_records();
  CHECK(engine.frame(&f, &error) == PN_OK);
  bool hover_found = false;
  for (const auto& c : renderer.fill_colors) {
    if (std::abs(c.r - 0.25f) < 0.01f && std::abs(c.g - 0.5f) < 0.01f &&
        std::abs(c.b - 0.75f) < 0.01f && std::abs(c.a - 0.8f) < 0.01f) {
      hover_found = true;
    }
  }
  CHECK(hover_found);

  // Disabled opacity uses normal background rgb and multiplies alpha by 0.5.
  Tx disable;
  disable.bool_prop(10, kPropEnabled, false);
  CHECK(apply_ok(engine, disable));
  renderer.clear_records();
  CHECK(engine.frame(&f, &error) == PN_OK);
  bool disabled_fill = false;
  for (const auto& c : renderer.fill_colors) {
    if (std::abs(c.r - 0.2f) < 0.01f && std::abs(c.g - 0.4f) < 0.01f &&
        std::abs(c.b - 0.6f) < 0.01f && std::abs(c.a - 0.4f) < 0.01f) {
      disabled_fill = true;
    }
  }
  CHECK(disabled_fill);
  bool disabled_text = false;
  for (size_t i = 0; i < renderer.drawn_texts.size(); ++i) {
    if (renderer.drawn_texts[i] == "First" &&
        std::abs(renderer.draw_colors[i].a - 0.4f) < 0.01f) {
      disabled_text = true;
    }
  }
  CHECK(disabled_text);

  // Re-enable and verify Tab keyboard navigation restores focus-visible ring.
  Tx enable;
  enable.bool_prop(10, kPropEnabled, true);
  CHECK(apply_ok(engine, enable));
  CHECK(engine.focus_node(11, &error) == PN_OK);
  CHECK(send_key(engine, 9, true, nullptr, 1u << 0));  // Shift+Tab wraps to 10
  CHECK(engine.focused_node() == 10);
  renderer.clear_records();
  CHECK(engine.frame(&f, &error) == PN_OK);
  CHECK(has_stroke_width(renderer, 106.0f));

  // Non-button focusable container also draws a focus ring when focus-visible.
  Tx box_tx;
  box_tx.create(20, kColumn);
  box_tx.length_prop(20, kPropWidth, 60);
  box_tx.length_prop(20, kPropHeight, 30);
  box_tx.bool_prop(20, 0x0501, true);  // kPropFocusable
  box_tx.length_prop(2, kPropHeight, 170);
  CHECK(apply_ok(engine, box_tx));
  Tx children_tx;
  children_tx.children(2, {10, 11, 20});
  CHECK(apply_ok(engine, children_tx));
  CHECK(engine.focus_node(20, &error) == PN_OK);
  renderer.clear_records();
  CHECK(engine.frame(&f, &error) == PN_OK);
  CHECK(has_stroke_width(renderer, 60.0f));
  return true;
}

bool test_selectable_text_mouse_drag_and_clipboard_copy() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 100, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kText);
  tx.string_prop(2, 0x0300, "hello world");
  tx.float_prop(2, 0x0301, 10.0);
  tx.bool_prop(2, kPropSelectable, true);
  tx.length_prop(2, kPropWidth, 200);
  tx.length_prop(2, kPropHeight, 30);
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error) == PN_OK);

  CHECK(send_mouse(engine, PN_INPUT_POINTER_DOWN, 2.0f, 5.0f));
  CHECK(send_mouse(engine, PN_INPUT_POINTER_MOVE, 27.0f, 5.0f, 0));
  CHECK(send_mouse(engine, PN_INPUT_POINTER_UP, 27.0f, 5.0f, 1));
  CHECK(renderer.clipboard.empty());
  CHECK(send_key(engine, 'c', true, nullptr, 2u));  // kModCtrl = 2
  CHECK(renderer.clipboard == "hello");

  // Ctrl+Shift+C and Ctrl+A select/copy behavior.
  CHECK(send_key(engine, 'C', true, nullptr, 2u | 1u));
  CHECK(renderer.clipboard == "hello");
  CHECK(send_key(engine, 'a', true, nullptr, 2u));
  CHECK(send_key(engine, 'c', true, nullptr, 2u));
  CHECK(renderer.clipboard == "hello world");

  renderer.clear_records();
  CHECK(engine.frame(&f, &error) == PN_OK);
  CHECK(!renderer.fill_colors.empty());  // selection highlight painted
  return true;
}

}  // namespace

bool test_property_transitions_interpolate_interrupt_and_idle() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 200, 1.0f, &error) == PN_OK);
  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 100.0f);
  tx.length_prop(2, kPropHeight, 40.0f);
  tx.float_prop(2, kPropOpacity, 1.0);
  tx.color_prop(2, kPropBackground, 1.0f, 0.0f, 0.0f, 1.0f);
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));

  const uint64_t t0 = 2000000000ULL;
  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error, t0) == PN_OK);
  CHECK(f.next_frame_ns == 0);

  // Setting transition duration alone is non-visual and schedules nothing.
  Tx cfg;
  cfg.float_prop(2, kPropTransition, 100.0);
  CHECK(apply_ok(engine, cfg));
  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) == 0);
  CHECK(f.next_frame_ns == 0);

  Tx anim;
  anim.float_prop(2, kPropOpacity, 0.0);
  anim.color_prop(2, kPropBackground, 0.0f, 0.0f, 1.0f, 1.0f);
  anim.length_prop(2, kPropWidth, 200.0f);
  PnUiUpdateResult upd = apply_result(engine, anim);
  CHECK((upd.change_flags & PN_FEEDBACK_NEEDS_FRAME) != 0);
  CHECK(upd.next_frame_ns > 0);

  // First frame after apply starts transition at t = 0 (initial visual values).
  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0) == PN_OK);
  CHECK(f.next_frame_ns > 0);
  CHECK(!renderer.fill_colors.empty());
  CHECK(std::abs(renderer.fill_colors.back().r - 1.0f) < 0.02f);
  CHECK(std::abs(renderer.fill_colors.back().a - 1.0f) < 0.02f);
  CHECK(std::abs(bounds_of(engine, 2).width - 100.0f) < 0.5f);

  // Halfway in time: cubic ease-out t=0.5 -> ease=0.875.
  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0 + 50000000ULL) == PN_OK);
  CHECK(f.next_frame_ns > 0);
  CHECK(std::abs(bounds_of(engine, 2).width - 187.5f) < 0.8f);
  CHECK(std::abs(renderer.fill_colors.back().a - 0.125f) < 0.02f);
  CHECK(std::abs(renderer.fill_colors.back().r - 0.125f) < 0.03f);
  CHECK(std::abs(renderer.fill_colors.back().b - 0.875f) < 0.03f);

  // Completion frame lands on exact target and immediately stops frame requests.
  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0 + 100000000ULL) == PN_OK);
  CHECK(f.next_frame_ns == 0);
  CHECK(std::abs(bounds_of(engine, 2).width - 200.0f) < 0.01f);
  CHECK(std::abs(renderer.fill_colors.back().a - 0.0f) < 0.01f);
  CHECK(std::abs(renderer.fill_colors.back().b - 1.0f) < 0.01f);

  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0 + 200000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) == 0);

  // Interrupt an in-flight opacity transition: starts from current visual value.
  Tx up;
  up.float_prop(2, kPropOpacity, 1.0);
  CHECK(apply_ok(engine, up));
  CHECK(engine.frame(&f, &error, t0 + 300000000ULL) == PN_OK);
  CHECK(engine.frame(&f, &error, t0 + 320000000ULL) == PN_OK);
  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0 + 340000000ULL) == PN_OK);
  float mid_alpha = renderer.fill_colors.back().a;
  CHECK(mid_alpha > 0.7f && mid_alpha < 0.85f);

  Tx down;
  down.float_prop(2, kPropOpacity, 0.0);
  CHECK(apply_ok(engine, down));
  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0 + 360000000ULL) == PN_OK);
  CHECK(std::abs(renderer.fill_colors.back().a - mid_alpha) < 0.01f);
  CHECK(engine.frame(&f, &error, t0 + 380000000ULL) == PN_OK);
  float redirected_alpha = renderer.fill_colors.back().a;
  CHECK(redirected_alpha < mid_alpha - 0.1f);
  CHECK(redirected_alpha > 0.1f);

  // Disabling transition snaps immediately with no scheduled frames.
  Tx off;
  off.float_prop(2, kPropTransition, 0.0);
  off.float_prop(2, kPropOpacity, 0.75);
  CHECK(apply_ok(engine, off));
  renderer.clear_records();
  CHECK(engine.frame(&f, &error, t0 + 400000000ULL) == PN_OK);
  CHECK(f.next_frame_ns == 0);
  CHECK(std::abs(renderer.fill_colors.back().a - 0.75f) < 0.01f);
  return true;
}

bool test_skipped_frame_preserves_damage_and_retries() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 100, 1.0f, &error) == PN_OK);
  Tx tx;
  tx.create(2, kProgress);
  tx.float_prop(2, kPropProgress, 0.25);
  tx.length_prop(2, kPropWidth, 200);
  tx.length_prop(2, kPropHeight, 10);
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));

  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error, 1000000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) != 0);
  CHECK(engine.frame(&f, &error, 1016000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) == 0);

  Tx paint_only;
  paint_only.color_prop(2, kPropBackground, 0.2f, 0.4f, 0.8f, 1.0f);
  CHECK(apply_ok(engine, paint_only));

  renderer.skip_frames = true;
  int begin_before = renderer.begin_calls;
  int end_before = renderer.end_calls;
  CHECK(engine.frame(&f, &error, 2000000000ULL) == PN_OK);
  CHECK(renderer.begin_calls == begin_before + 1);
  CHECK(renderer.end_calls == end_before);
  CHECK((f.flags & PN_FRAME_PRESENTED) == 0);
  CHECK((f.flags & PN_FRAME_NEEDS_ANOTHER) != 0);
  CHECK(f.next_frame_ns > 0);

  CHECK(engine.frame(&f, &error, 2016000000ULL) == PN_OK);
  CHECK(renderer.begin_calls == begin_before + 2);
  CHECK(renderer.end_calls == end_before);
  CHECK((f.flags & PN_FRAME_PRESENTED) == 0);

  renderer.skip_frames = false;
  int fills_before = renderer.fill_calls;
  CHECK(engine.frame(&f, &error, 2032000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) != 0);
  CHECK(renderer.fill_calls > fills_before);

  CHECK(engine.frame(&f, &error, 2048000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) == 0);

  Tx indet;
  indet.float_prop(2, kPropProgress, -1.0);
  CHECK(apply_ok(engine, indet));
  CHECK(engine.frame(&f, &error, 2064000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) != 0);
  CHECK(f.next_frame_ns > 0);

  renderer.skip_frames = true;
  begin_before = renderer.begin_calls;
  CHECK(engine.frame(&f, &error, 2080000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) == 0);
  CHECK((f.flags & PN_FRAME_NEEDS_ANOTHER) != 0);
  CHECK(f.next_frame_ns > 0);
  CHECK(engine.frame(&f, &error, 2096000000ULL) == PN_OK);
  CHECK(renderer.begin_calls == begin_before + 2);

  renderer.skip_frames = false;
  CHECK(engine.frame(&f, &error, 2112000000ULL) == PN_OK);
  CHECK((f.flags & PN_FRAME_PRESENTED) != 0);
  return true;
}

bool test_nested_overlays_paint_order_and_hit_test() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 500, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 600);
  tx.length_prop(2, kPropHeight, 500);
  // Modal-like outer overlay scrim with focus scope and click handler.
  tx.create(3, kColumn);
  tx.bool_prop(3, kPropOverlay, true);
  tx.bool_prop(3, kPropFocusScope, true);
  tx.int_prop(3, kPropZIndex, 200);
  tx.length_prop(3, kPropWidth, 600);
  tx.length_prop(3, kPropHeight, 500);
  tx.mask(3, kEventClick);

  tx.create(4, kColumn);  // card inside scrim
  tx.length_prop(4, kPropWidth, 320);
  tx.length_prop(4, kPropHeight, 220);

  tx.create(5, kColumn);  // non-overlay narrow wrapper (height 40)
  tx.length_prop(5, kPropWidth, 220);
  tx.length_prop(5, kPropHeight, 40);

  tx.create(6, kColumn);  // trigger row inside wrapper
  tx.length_prop(6, kPropWidth, 200);
  tx.length_prop(6, kPropHeight, 40);
  tx.mask(6, kEventClick);

  tx.create(9, kText);  // later sibling of wrapper inside card (should paint under nested popup)
  tx.string_prop(9, kPropText, "LATER_SIBLING");
  tx.length_prop(9, kPropWidth, 200);
  tx.length_prop(9, kPropHeight, 30);
  tx.mask(9, kEventClick);

  tx.create(7, kColumn);  // nested popup overlay anchored to trigger 6, extending below wrapper 5
  tx.bool_prop(7, kPropOverlay, true);
  tx.int_prop(7, kPropZIndex, 501);
  tx.int_prop(7, kPropAnchor, 6);
  tx.int_prop(7, kPropPlacement, 0);
  tx.length_prop(7, kPropWidth, 200);
  tx.length_prop(7, kPropHeight, 140);

  tx.create(8, kColumn);  // option row inside nested popup, outside wrapper 5 bounds
  tx.length_prop(8, kPropWidth, 180);
  tx.length_prop(8, kPropHeight, 32);
  tx.mask(8, kEventClick);
  tx.create(10, kText);
  tx.string_prop(10, kPropText, "OPTION_OVERLAY");
  tx.length_prop(10, kPropWidth, 120);
  tx.length_prop(10, kPropHeight, 20);

  tx.children(8, {10});
  tx.children(7, {8});
  tx.children(5, {6, 7});
  tx.children(4, {5, 9});
  tx.children(3, {4});
  tx.children(2, {3});
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));

  PnUiFrameResult f{};
  CHECK(engine.frame(&f, &error) == PN_OK);
  int later_idx = -1, option_idx = -1;
  for (size_t i = 0; i < renderer.drawn_texts.size(); ++i) {
    if (renderer.drawn_texts[i] == "LATER_SIBLING") later_idx = static_cast<int>(i);
    if (renderer.drawn_texts[i] == "OPTION_OVERLAY") option_idx = static_cast<int>(i);
  }
  CHECK(later_idx >= 0 && option_idx > later_idx);

  PnUiRect ob{};
  CHECK(engine.node_bounds(8, &ob, &error) == PN_OK);
  CHECK(ob.y + ob.height > 70.0f);  // option is outside wrapper 5's bounds (card top + 40)
  float cx = ob.x + ob.width * 0.5f;
  float cy = ob.y + ob.height * 0.5f;
  CHECK(click_at(engine, cx, cy));

  bool saw_option_click = false;
  pywing::ui::EventData ev{};
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_CLICK) {
      CHECK(ev.node == 8);
      saw_option_click = true;
    }
  }
  CHECK(saw_option_click);
  return true;
}

bool test_native_hover_background_and_descendant_color_no_python_events() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 150, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 300);
  tx.length_prop(2, kPropHeight, 150);
  tx.create(3, kColumn);  // Row-equivalent column option
  tx.length_prop(3, kPropWidth, 200);
  tx.length_prop(3, kPropHeight, 40);
  tx.color_prop(3, kPropBackground, 0.5f, 0.5f, 0.5f, 1.0f);
  tx.color_prop(3, kPropHoverBackground, 1.0f, 0.0f, 0.0f, 1.0f);
  tx.mask(3, kEventClick);  // clickable hit target, NO kEventPointer mask
  tx.create(4, kText);
  tx.string_prop(4, kPropText, "hover-item");
  tx.color_prop(4, kPropColor, 0.1f, 0.1f, 0.1f, 1.0f);
  tx.color_prop(4, kPropHoverColor, 1.0f, 1.0f, 1.0f, 1.0f);
  tx.length_prop(4, kPropWidth, 120);
  tx.length_prop(4, kPropHeight, 20);
  tx.children(3, {4});
  tx.children(2, {3});
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));

  auto draw_frame_and_record = [&]() -> std::pair<pywing::ui::Color, pywing::ui::Color> {
    renderer.clear_records();
    PnUiFrameResult f{};
    engine.frame(&f, &error);
    pywing::ui::Color bg{0, 0, 0, 0};
    for (const auto& c : renderer.fill_colors) {
      if (std::abs(c.r - 0.5f) < 0.05f || c.r > 0.9f) bg = c;
    }
    pywing::ui::Color fg = renderer.draw_colors.empty() ? pywing::ui::Color{} : renderer.draw_colors.back();
    return {bg, fg};
  };

  auto initial = draw_frame_and_record();
  CHECK(std::abs(initial.first.r - 0.5f) < 0.02f);
  CHECK(std::abs(initial.second.r - 0.1f) < 0.02f);

  PnUiInputEvent move{};
  move.struct_size = sizeof(move);
  move.type = PN_INPUT_POINTER_MOVE;
  move.x = 50.0f;
  move.y = 20.0f;
  PnUiFeedback fb{};
  fb.struct_size = sizeof(fb);
  CHECK(engine.input(&move, &fb, &error) == PN_OK);

  // Pure native hover must not emit pointer events to Python.
  pywing::ui::EventData ev{};
  CHECK(!engine.next_event(&ev));

  auto hovered = draw_frame_and_record();
  CHECK(hovered.first.r > 0.95f && hovered.first.g < 0.05f);
  CHECK(hovered.second.r > 0.95f && hovered.second.g > 0.95f);

  // Move outside the row restores normal colors immediately on next frame.
  move.x = 5.0f;
  move.y = 140.0f;
  CHECK(engine.input(&move, &fb, &error) == PN_OK);
  auto restored = draw_frame_and_record();
  CHECK(std::abs(restored.first.r - 0.5f) < 0.02f);
  CHECK(std::abs(restored.second.r - 0.1f) < 0.02f);
  return true;
}

bool test_active_and_hover_highlight_single_item_coalescing() {
  MockRenderer renderer;
  renderer.partial = true;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(300, 200, 1.0f, &error) == PN_OK);

  const uint32_t kPropActive = 0x050A;
  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 300);
  tx.length_prop(2, kPropHeight, 200);
  for (uint64_t id : {uint64_t(3), uint64_t(4)}) {
    tx.create(id, kColumn);
    tx.length_prop(id, kPropWidth, 200);
    tx.length_prop(id, kPropHeight, 40);
    tx.color_prop(id, kPropHoverBackground, 0.0f, 0.48f, 1.0f, 1.0f);
    tx.mask(id, kEventClick);
    tx.create(id + 10, kText);
    tx.string_prop(id + 10, kPropText, "item");
    tx.color_prop(id + 10, kPropColor, 0.1f, 0.1f, 0.1f, 1.0f);
    tx.color_prop(id + 10, kPropHoverColor, 1.0f, 1.0f, 1.0f, 1.0f);
    tx.length_prop(id + 10, kPropWidth, 100);
    tx.length_prop(id + 10, kPropHeight, 20);
    tx.children(id, {id + 10});
  }
  tx.bool_prop(3, kPropActive, true);
  tx.bool_prop(4, kPropActive, false);
  tx.children(2, {3, 4});
  tx.set_root(2);
  CHECK(apply_ok(engine, tx));

  auto measure = [&](float* blue_y_out) -> int {
    renderer.clear_records();
    PnUiFrameResult f{};
    engine.frame(&f, &error);
    int blue_count = 0, white_fg = 0;
    float by = -999.0f;
    for (size_t i = 0; i < renderer.fill_colors.size(); ++i) {
      const auto& c = renderer.fill_colors[i];
      if (c.b > 0.95f && c.r < 0.05f && c.g > 0.3f && c.g < 0.6f) {
        ++blue_count;
        by = renderer.fill_rects[i].y;
      }
    }
    for (const auto& c : renderer.draw_colors) {
      if (c.r > 0.95f && c.g > 0.95f && c.b > 0.95f) ++white_fg;
    }
    CHECK(white_fg == blue_count);  // text color always matches highlight count
    *blue_y_out = by;
    return blue_count;
  };

  float by = -1.0f;
  // No pointer over items: keyboard active row 3 (y=0) highlighted alone.
  CHECK(measure(&by) == 1);
  CHECK(std::abs(by - 0.0f) < 0.01f);

  // Move keyboard active to row 4 via property update.
  Tx switch_active;
  switch_active.bool_prop(3, kPropActive, false);
  switch_active.bool_prop(4, kPropActive, true);
  CHECK(apply_ok(engine, switch_active));
  CHECK(measure(&by) == 1);
  CHECK(std::abs(by - 40.0f) < 0.01f);

  // Hover row 3 while keyboard active is row 4 -> ONLY hovered row 3 highlighted.
  PnUiInputEvent move{};
  move.struct_size = sizeof(move);
  move.type = PN_INPUT_POINTER_MOVE;
  move.x = 50.0f;
  move.y = 20.0f;
  PnUiFeedback fb{};
  fb.struct_size = sizeof(fb);
  CHECK(engine.input(&move, &fb, &error) == PN_OK);
  CHECK(measure(&by) == 1);
  CHECK(std::abs(by - 0.0f) < 0.01f);

  // Pointer leaves menu items -> falls back to keyboard active row 4 (y=40).
  move.x = 280.0f;
  move.y = 180.0f;
  CHECK(engine.input(&move, &fb, &error) == PN_OK);
  CHECK(measure(&by) == 1);
  CHECK(std::abs(by - 40.0f) < 0.01f);
  return true;
}

bool test_overlay_stack_open_order_beats_declaration_order() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 600);
  tx.length_prop(2, kPropHeight, 400);

  // Modal B (11) declared BEFORE Modal A (10) in tree; both share z_index 200.
  for (uint64_t id : {11, 10}) {
    tx.create(id, kColumn);
    tx.bool_prop(id, kPropOverlay, true);
    tx.bool_prop(id, kPropFocusScope, true);
    tx.bool_prop(id, kPropVisible, false);
    tx.int_prop(id, kPropZIndex, 200);
    tx.length_prop(id, kPropWidth, 600);
    tx.length_prop(id, kPropHeight, 400);
    tx.mask(id, kEventClick);
  }
  tx.create(12, kText);
  tx.string_prop(12, kPropText, "TITLE_B");
  tx.length_prop(12, kPropWidth, 200);
  tx.length_prop(12, kPropHeight, 30);
  tx.create(13, kText);
  tx.string_prop(13, kPropText, "TITLE_A");
  tx.length_prop(13, kPropWidth, 200);
  tx.length_prop(13, kPropHeight, 30);
  tx.create(15, kButton);
  tx.string_prop(15, kPropText, "BTN_IN_A");
  tx.create(14, kButton);
  tx.string_prop(14, kPropText, "BTN_IN_B");
  tx.create(50, kButton);
  tx.string_prop(50, kPropText, "OUTER_INVOKER");
  tx.set_root(2);
  tx.children(2, {50, 11, 10});  // B declared before A
  tx.children(11, {12, 14});
  tx.children(10, {13, 15});
  CHECK(apply_ok(engine, tx));

  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(engine.focus_node(50, &error) == PN_OK);
  CHECK(engine.focused_node() == 50);

  // Open A then B: B is last opened, so B must be top despite declaration order.
  Tx open_a;
  open_a.bool_prop(10, kPropVisible, true);
  CHECK(apply_ok(engine, open_a));
  CHECK(engine.focused_node() == 15);
  CHECK(engine.focus_node(15, &error) == PN_OK);
  Tx open_b;
  open_b.bool_prop(11, kPropVisible, true);
  CHECK(apply_ok(engine, open_b));

  renderer.drawn_texts.clear();
  CHECK(engine.frame(&frame, &error) == PN_OK);
  int idx_a = -1, idx_b = -1;
  for (size_t i = 0; i < renderer.drawn_texts.size(); ++i) {
    if (renderer.drawn_texts[i] == "TITLE_A") idx_a = static_cast<int>(i);
    if (renderer.drawn_texts[i] == "TITLE_B") idx_b = static_cast<int>(i);
  }
  CHECK(idx_a >= 0 && idx_b > idx_a);

  CHECK(click_at(engine, 40.0f, 300.0f));
  bool saw_b_click = false, saw_a_click = false;
  pywing::ui::EventData ev{};
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_CLICK) {
      if (ev.node == 11) saw_b_click = true;
      if (ev.node == 10) saw_a_click = true;
    }
  }
  CHECK(saw_b_click && !saw_a_click);

  // Closing B restores focus into A, closing A returns to 15 (or original opener).
  Tx close_b;
  close_b.bool_prop(11, kPropVisible, false);
  CHECK(apply_ok(engine, close_b));
  CHECK(engine.focused_node() == 15);
  Tx close_a;
  close_a.bool_prop(10, kPropVisible, false);
  CHECK(apply_ok(engine, close_a));
  CHECK(engine.focused_node() == 50);
  return true;
}

bool test_nested_modal_stack_focus_restore_and_esc_isolation() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.length_prop(2, kPropWidth, 600);
  tx.length_prop(2, kPropHeight, 400);
  tx.create(20, kButton);
  tx.string_prop(20, kPropText, "OUTER_OPENER");

  // Modal A (30) with first focusable 31 and opener button 32.
  tx.create(30, kColumn);
  tx.bool_prop(30, kPropOverlay, true);
  tx.bool_prop(30, kPropFocusScope, true);
  tx.bool_prop(30, kPropVisible, false);
  tx.length_prop(30, kPropWidth, 600);
  tx.length_prop(30, kPropHeight, 400);
  tx.mask(30, kEventKey);
  tx.create(31, kButton);
  tx.string_prop(31, kPropText, "A_FIRST");
  tx.create(32, kButton);
  tx.string_prop(32, kPropText, "A_OPENER_OF_B");

  // Modal B (40) declared BEFORE A in tree, with input 41 and button 42.
  tx.create(40, kColumn);
  tx.bool_prop(40, kPropOverlay, true);
  tx.bool_prop(40, kPropFocusScope, true);
  tx.bool_prop(40, kPropVisible, false);
  tx.length_prop(40, kPropWidth, 600);
  tx.length_prop(40, kPropHeight, 400);
  tx.mask(40, kEventKey);
  tx.create(41, kTextInput);
  tx.string_prop(41, kPropText, "b");
  tx.mask(41, kEventKey);
  tx.create(42, kButton);
  tx.string_prop(42, kPropText, "B_OK");

  tx.set_root(2);
  tx.children(2, {20, 40, 30});
  tx.children(30, {31, 32});
  tx.children(40, {41, 42});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  CHECK(engine.focus_node(20, &error) == PN_OK);
  Tx open_a;
  open_a.bool_prop(30, kPropVisible, true);
  CHECK(apply_ok(engine, open_a));
  CHECK(engine.focused_node() == 31);
  CHECK(engine.focus_node(32, &error) == PN_OK);
  CHECK(engine.focused_node() == 32);

  Tx open_b;
  open_b.bool_prop(40, kPropVisible, true);
  CHECK(apply_ok(engine, open_b));
  CHECK(engine.focused_node() == 41);

  // Focus trap uses topmost scope B even though A is later in tree order.
  engine.focus_node(20, &error);
  CHECK(engine.focused_node() == 41 || engine.focused_node() == 42);

  // Escape bubbles only through focused input 41 -> modal B scrim 40, never modal A 30.
  pywing::ui::EventData ev{};
  while (engine.next_event(&ev)) {
  }
  CHECK(send_key(engine, 27, true));
  std::vector<pywing::ui::EventData> keys;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_KEY) keys.push_back(ev);
  }
  CHECK(keys.size() == 2);
  CHECK(keys[0].node == 41 && keys[1].node == 40);
  CHECK(keys[0].sequence == keys[1].sequence);

  // Close B -> focus returns to exact opener 32 inside A (not A's first focusable 31).
  Tx close_b;
  close_b.bool_prop(40, kPropVisible, false);
  CHECK(apply_ok(engine, close_b));
  CHECK(engine.focused_node() == 32);

  // Repeat open/close cycle to ensure stack bookkeeping stays intact.
  CHECK(apply_ok(engine, open_b));
  CHECK(engine.focused_node() == 41);
  CHECK(apply_ok(engine, close_b));
  CHECK(engine.focused_node() == 32);

  // Close A -> focus returns to original outer opener 20 (saved focus not overwritten).
  Tx close_a;
  close_a.bool_prop(30, kPropVisible, false);
  CHECK(apply_ok(engine, close_a));
  CHECK(engine.focused_node() == 20);
  return true;
}

bool test_no_focus_key_routes_to_root_and_bubbles() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(400, 300, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.mask(2, kEventKey);
  tx.create(20, kButton);
  tx.string_prop(20, kPropText, "Action");
  tx.mask(20, kEventKey);
  tx.set_root(2);
  tx.children(2, {20});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(engine.focused_node() == 0);

  pywing::ui::EventData event;
  while (engine.next_event(&event)) {
  }

  CHECK(send_key(engine, 'K', true, nullptr, 2u));
  std::vector<pywing::ui::EventData> keys;
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_KEY) keys.push_back(event);
  }
  CHECK(keys.size() == 1);
  CHECK(keys[0].node == 2);
  CHECK(keys[0].detail == 'K');
  CHECK(keys[0].value.int32_value == 2);

  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(engine.focused_node() == 20);
  while (engine.next_event(&event)) {
  }

  CHECK(send_key(engine, 'S', true, nullptr, 2u));
  keys.clear();
  while (engine.next_event(&event)) {
    if (event.type == PN_EVENT_KEY) keys.push_back(event);
  }
  CHECK(keys.size() == 2);
  CHECK(keys[0].node == 20 && keys[1].node == 2);
  CHECK(keys[0].sequence == keys[1].sequence);
  CHECK(keys[0].detail == 'S' && keys[1].detail == 'S');
  return true;
}

int text_cmd(pywing::ui::Engine& engine, uint64_t id, int32_t cmd, int32_t a = 0,
             int32_t b = 0, const std::string& text = "") {
  int32_t out = -999;
  PnUiError error{};
  PnStatus st = engine.text_command(id, cmd, a, b, text, &out, &error);
  if (st < 0) return -10000 - st;
  return out;
}

std::string full_input_text(pywing::ui::Engine& engine, MockRenderer& renderer,
                            uint64_t id) {
  PnUiError error{};
  int caret = text_cmd(engine, id, 8);
  int anchor = text_cmd(engine, id, 9);
  engine.focus_node(id, &error);
  send_key(engine, 'A', true, nullptr, kModCtrl);
  send_key(engine, 'C', true, nullptr, kModCtrl);
  std::string result = renderer.clipboard;
  text_cmd(engine, id, 4, anchor, caret);
  return result;
}

void setup_multiline_node(Tx& tx, uint64_t root, uint64_t id, float width = 300.0f,
                          float height = 120.0f) {
  tx.create(id, kTextInput);
  tx.length_prop(id, kPropWidth, width);
  tx.length_prop(id, kPropHeight, height);
  tx.bool_prop(id, kPropMultiline, true);
  tx.bool_prop(id, kPropTextWrap, true);
  tx.bool_prop(id, kPropTabIndent, true);
  tx.int_prop(id, kPropTabWidth, 4);
  tx.string_prop(id, kPropText, "");
  tx.children(root, {id});
  tx.set_root(root);
}

bool test_multiline_text_input_filter_and_newlines() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.create(20, kTextInput);
  tx.length_prop(20, kPropWidth, 300);
  tx.length_prop(20, kPropHeight, 36);
  tx.string_prop(20, kPropText, "");
  tx.create(21, kTextInput);
  tx.length_prop(21, kPropWidth, 300);
  tx.length_prop(21, kPropHeight, 120);
  tx.bool_prop(21, kPropMultiline, true);
  tx.bool_prop(21, kPropTextWrap, true);
  tx.int_prop(21, kPropTabWidth, 4);
  tx.string_prop(21, kPropText, "");
  tx.set_root(2);
  tx.children(2, {20, 21});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  CHECK(engine.focus_node(21, &error) == PN_OK);
  CHECK(send_text(engine, "line1\nline2\r\nline3\tend"));
  CHECK(full_input_text(engine, renderer, 21) == "line1\nline2\nline3    end");

  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(send_text(engine, "a\nb\tc"));
  CHECK(full_input_text(engine, renderer, 20) == "abc");
  return true;
}

bool test_multiline_enter_and_ctrl_submit() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.create(20, kTextInput);
  tx.length_prop(20, kPropWidth, 300);
  tx.length_prop(20, kPropHeight, 100);
  tx.bool_prop(20, kPropMultiline, true);
  tx.string_prop(20, kPropText, "hello");
  tx.mask(20, kEventChange | kEventSubmit);
  tx.create(21, kTextInput);
  tx.length_prop(21, kPropWidth, 300);
  tx.length_prop(21, kPropHeight, 36);
  tx.string_prop(21, kPropText, "single");
  tx.mask(21, kEventChange | kEventSubmit);
  tx.set_root(2);
  tx.children(2, {20, 21});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(text_cmd(engine, 20, 4, 5, 5) == 1);
  pywing::ui::EventData ev{};
  while (engine.next_event(&ev)) {
  }

  CHECK(send_key(engine, 13, true));
  CHECK(full_input_text(engine, renderer, 20) == "hello\n");
  bool saw_submit = false;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_SUBMIT) saw_submit = true;
  }
  CHECK(!saw_submit);

  CHECK(send_key(engine, 13, true, nullptr, kModCtrl));
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_SUBMIT && ev.node == 20) saw_submit = true;
  }
  CHECK(saw_submit);
  CHECK(full_input_text(engine, renderer, 20) == "hello\n");

  CHECK(engine.focus_node(21, &error) == PN_OK);
  while (engine.next_event(&ev)) {
  }
  CHECK(send_key(engine, 13, true));
  saw_submit = false;
  while (engine.next_event(&ev)) {
    if (ev.type == PN_EVENT_SUBMIT && ev.node == 21) saw_submit = true;
  }
  CHECK(saw_submit);
  CHECK(full_input_text(engine, renderer, 21) == "single");
  return true;
}

bool test_multiline_arrow_navigation_and_home_end() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  setup_multiline_node(tx, 2, 20);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(text_cmd(engine, 20, 6, 0, 0, "ab\nxyz\nq") == 1);
  CHECK(engine.focus_node(20, &error) == PN_OK);

  CHECK(text_cmd(engine, 20, 4, 1, 1) == 1);
  CHECK(send_key(engine, 40, true));  // Down
  CHECK(text_cmd(engine, 20, 8) == 4);
  CHECK(send_key(engine, 40, true));  // Down
  CHECK(text_cmd(engine, 20, 8) == 8);
  CHECK(send_key(engine, 38, true));  // Up
  CHECK(text_cmd(engine, 20, 8) == 4);

  // Horizontal arrow clears goal column; Up from col 2 on "xyz" goes to col 2 on "ab" (clamped 2).
  CHECK(send_key(engine, 39, true));  // Right -> byte 5
  CHECK(text_cmd(engine, 20, 8) == 5);
  CHECK(send_key(engine, 38, true));  // Up from x of byte 5 (col 2) -> line 1 end offset 2
  CHECK(text_cmd(engine, 20, 8) == 2);

  // Shift+Down extends selection while preserving anchor.
  CHECK(text_cmd(engine, 20, 4, 1, 1) == 1);
  CHECK(send_key(engine, 40, true, nullptr, kModShift));
  CHECK(text_cmd(engine, 20, 8) == 4);
  CHECK(text_cmd(engine, 20, 9) == 1);

  // Logical line Home/End and document Ctrl+Home/Ctrl+End.
  CHECK(text_cmd(engine, 20, 4, 4, 4) == 1);
  CHECK(send_key(engine, 36, true));
  CHECK(text_cmd(engine, 20, 8) == 3);
  CHECK(send_key(engine, 35, true));
  CHECK(text_cmd(engine, 20, 8) == 6);
  CHECK(send_key(engine, 36, true, nullptr, kModShift));
  CHECK(text_cmd(engine, 20, 8) == 3);
  CHECK(text_cmd(engine, 20, 9) == 6);

  CHECK(send_key(engine, 36, true, nullptr, kModCtrl));
  CHECK(text_cmd(engine, 20, 8) == 0);
  CHECK(send_key(engine, 35, true, nullptr, kModCtrl | kModShift));
  CHECK(text_cmd(engine, 20, 8) == 8);
  CHECK(text_cmd(engine, 20, 9) == 0);
  return true;
}

bool test_multiline_tab_indent_outdent_undo_and_focus() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  tx.create(20, kTextInput);
  tx.length_prop(20, kPropWidth, 300);
  tx.length_prop(20, kPropHeight, 120);
  tx.bool_prop(20, kPropMultiline, true);
  tx.bool_prop(20, kPropTabIndent, true);
  tx.int_prop(20, kPropTabWidth, 2);
  tx.string_prop(20, kPropText, "ab\ncd");
  tx.create(30, kButton);
  tx.string_prop(30, kPropText, "Next");
  tx.set_root(2);
  tx.children(2, {20, 30});
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(engine.focus_node(20, &error) == PN_OK);

  CHECK(text_cmd(engine, 20, 4, 0, 0) == 1);
  CHECK(send_key(engine, 9, true));
  CHECK(full_input_text(engine, renderer, 20) == "  ab\ncd");
  CHECK(engine.focused_node() == 20);
  CHECK(text_cmd(engine, 20, 1) == 1);  // single undo reverts whole indent
  CHECK(full_input_text(engine, renderer, 20) == "ab\ncd");
  CHECK(text_cmd(engine, 20, 2) == 1);
  CHECK(full_input_text(engine, renderer, 20) == "  ab\ncd");

  // Multi-line selection Shift+Tab outdents up to 4 leading spaces per line.
  CHECK(text_cmd(engine, 20, 6, 0, 0, "    one\n  two\nthree") == 1);
  Tx tabw;
  tabw.int_prop(20, kPropTabWidth, 4);
  CHECK(apply_ok(engine, tabw));
  CHECK(text_cmd(engine, 20, 4, 0, 19) == 1);
  CHECK(send_key(engine, 9, true, nullptr, kModShift));
  CHECK(full_input_text(engine, renderer, 20) == "one\ntwo\nthree");
  CHECK(text_cmd(engine, 20, 1) == 1);
  CHECK(full_input_text(engine, renderer, 20) == "    one\n  two\nthree");

  // tab_indent=False keeps Tab focus traversal even on multiline.
  Tx no_indent;
  no_indent.bool_prop(20, kPropTabIndent, false);
  CHECK(apply_ok(engine, no_indent));
  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(send_key(engine, 9, true));
  CHECK(engine.focused_node() == 30);

  // Read-only multiline with tab_indent=True falls back to focus traversal.
  Tx ro_tab;
  ro_tab.bool_prop(20, kPropTabIndent, true);
  ro_tab.bool_prop(20, kPropReadOnly, true);
  CHECK(apply_ok(engine, ro_tab));
  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(send_key(engine, 9, true));
  CHECK(engine.focused_node() == 30);
  return true;
}

bool test_text_command_unicode_selection_and_edits() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  setup_multiline_node(tx, 2, 20);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);
  CHECK(engine.focus_node(20, &error) == PN_OK);

  CHECK(text_cmd(engine, 20, 6, 0, 0, "你好\n世界") == 1);
  CHECK(text_cmd(engine, 20, 4, 0, 2) == 1);
  CHECK(text_cmd(engine, 20, 8) == 2);  // caret codepoint index
  CHECK(text_cmd(engine, 20, 9) == 0);  // anchor codepoint index
  renderer.clipboard.clear();
  CHECK(send_key(engine, 'C', true, nullptr, kModCtrl));
  CHECK(renderer.clipboard == "你好");

  CHECK(text_cmd(engine, 20, 4, 3, 5) == 1);
  CHECK(send_key(engine, 'C', true, nullptr, kModCtrl));
  CHECK(renderer.clipboard == "世界");

  // Reversed selection preserves anchor/caret order.
  CHECK(text_cmd(engine, 20, 4, 5, 3) == 1);
  CHECK(text_cmd(engine, 20, 8) == 3);
  CHECK(text_cmd(engine, 20, 9) == 5);

  // Replace selection in a single undo step, then undo/redo via commands.
  CHECK(text_cmd(engine, 20, 4, 0, 2) == 1);
  CHECK(text_cmd(engine, 20, 5, 0, 0, "Hi") == 1);
  CHECK(full_input_text(engine, renderer, 20) == "Hi\n世界");
  CHECK(text_cmd(engine, 20, 8) == 2);
  CHECK(text_cmd(engine, 20, 1) == 1);
  CHECK(full_input_text(engine, renderer, 20) == "你好\n世界");
  CHECK(text_cmd(engine, 20, 2) == 1);
  CHECK(full_input_text(engine, renderer, 20) == "Hi\n世界");

  // Replace selection with empty string deletes atomically.
  CHECK(text_cmd(engine, 20, 4, 0, 2) == 1);
  CHECK(text_cmd(engine, 20, 5, 0, 0, "") == 1);
  CHECK(full_input_text(engine, renderer, 20) == "\n世界");
  CHECK(text_cmd(engine, 20, 1) == 1);
  CHECK(full_input_text(engine, renderer, 20) == "Hi\n世界");

  // Command 7 replace_range by codepoint indices and command 3 select_all.
  CHECK(text_cmd(engine, 20, 7, 3, 5, "世界!") == 1);
  CHECK(full_input_text(engine, renderer, 20) == "Hi\n世界!");
  CHECK(text_cmd(engine, 20, 3) == 1);
  CHECK(text_cmd(engine, 20, 9) == 0);
  CHECK(text_cmd(engine, 20, 8) == 6);

  // Invalid command and non-text-input node fail cleanly.
  int32_t out = 0;
  CHECK(engine.text_command(20, 99, 0, 0, "", &out, &error) == PN_E_INVALID_ARGUMENT);
  CHECK(engine.text_command(2, 3, 0, 0, "", &out, &error) == PN_E_INVALID_ARGUMENT);
  return true;
}

bool test_multiline_wheel_scroll_caret_reveal_and_click_y() {
  MockRenderer renderer;
  pywing::ui::Engine engine(&renderer);
  PnUiError error{};
  CHECK(engine.resize(600, 400, 1.0f, &error) == PN_OK);

  Tx tx;
  tx.create(2, kColumn);
  setup_multiline_node(tx, 2, 20, 240.0f, 64.0f);
  tx.bool_prop(20, kPropTextWrap, false);
  CHECK(apply_ok(engine, tx));
  PnUiFrameResult frame{};
  CHECK(engine.frame(&frame, &error) == PN_OK);

  std::string lines;
  for (int i = 0; i < 12; ++i) {
    if (i) lines.push_back('\n');
    lines += "line" + std::to_string(i);
  }
  CHECK(text_cmd(engine, 20, 6, 0, 0, lines) == 1);
  CHECK(engine.focus_node(20, &error) == PN_OK);
  CHECK(text_cmd(engine, 20, 4, 0, 0) == 1);
  engine.frame(&frame, &error);

  pywing::ui::Rect r = bounds_of(engine, 20);
  PnUiRect caret_before{};
  CHECK(engine.caret_rect(20, &caret_before, &error) == PN_OK);

  PnUiInputEvent wheel{};
  wheel.struct_size = sizeof(wheel);
  wheel.type = PN_INPUT_WHEEL;
  wheel.x = r.x + 40.0f;
  wheel.y = r.y + 30.0f;
  wheel.delta_y = 60.0f;
  PnUiFeedback feedback{};
  CHECK(engine.input(&wheel, &feedback, &error) == PN_OK);
  CHECK((feedback.flags & PN_FEEDBACK_HANDLED) != 0);
  engine.frame(&frame, &error);

  PnUiRect caret_after_wheel{};
  CHECK(engine.caret_rect(20, &caret_after_wheel, &error) == PN_OK);
  CHECK(caret_after_wheel.y < caret_before.y - 10.0f);

  // Moving caret to document end auto-scrolls it back into the visible inner rect.
  CHECK(send_key(engine, 35, true, nullptr, kModCtrl));
  engine.frame(&frame, &error);
  PnUiRect caret_end{};
  CHECK(engine.caret_rect(20, &caret_end, &error) == PN_OK);
  CHECK(caret_end.y >= r.y && caret_end.y + caret_end.height <= r.y + r.height + 4.0f);

  // Clicking on the first line and third line uses pointer y, not vertical center.
  CHECK(text_cmd(engine, 20, 6, 0, 0, "aa\nbb\ncc") == 1);
  engine.frame(&frame, &error);
  float inner_x = r.x + 8.0f;
  float inner_y = r.y + 8.0f;
  float lh = 16.0f * 1.2f;
  CHECK(click_at(engine, inner_x + 1.0f, inner_y + lh * 2.0f + 2.0f));
  CHECK(text_cmd(engine, 20, 8) == 6);  // start of "cc" ("aa\nbb\n" is 6 bytes)
  CHECK(click_at(engine, inner_x + 1.0f, inner_y + 2.0f));
  CHECK(text_cmd(engine, 20, 8) == 0);

  // Drag selection across lines updates caret to pointer position.
  PnUiInputEvent down{};
  down.struct_size = sizeof(down);
  down.type = PN_INPUT_POINTER_DOWN;
  down.x = inner_x + 1.0f;
  down.y = inner_y + 2.0f;
  down.button = 1;
  engine.input(&down, &feedback, &error);
  PnUiInputEvent move = down;
  move.type = PN_INPUT_POINTER_MOVE;
  move.y = inner_y + lh + 4.0f;
  engine.input(&move, &feedback, &error);
  PnUiInputEvent up = move;
  up.type = PN_INPUT_POINTER_UP;
  engine.input(&up, &feedback, &error);
  CHECK(text_cmd(engine, 20, 8) >= 3);
  CHECK(text_cmd(engine, 20, 9) == 0);

  // Frame paints multiline selection and IME composition safely.
  Tx sel;
  sel.bool_prop(20, kPropTextWrap, true);
  CHECK(apply_ok(engine, sel));
  CHECK(text_cmd(engine, 20, 4, 1, 7) == 1);
  CHECK(engine.frame(&frame, &error) == PN_OK);
  PnUiInputEvent comp{};
  comp.struct_size = sizeof(comp);
  comp.type = PN_INPUT_COMPOSITION;
  std::string comp_text = "拼\n音";
  comp.text.data = comp_text.data();
  comp.text.size = comp_text.size();
  comp.key = 1;
  engine.input(&comp, &feedback, &error);
  CHECK(engine.frame(&frame, &error) == PN_OK);
  return true;
}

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
      {"nested_overlays_paint_order_and_hit_test",
       test_nested_overlays_paint_order_and_hit_test},
      {"overlay_stack_open_order_beats_declaration_order",
       test_overlay_stack_open_order_beats_declaration_order},
      {"nested_modal_stack_focus_restore_and_esc_isolation",
       test_nested_modal_stack_focus_restore_and_esc_isolation},
      {"native_hover_background_and_descendant_color_no_python_events",
       test_native_hover_background_and_descendant_color_no_python_events},
      {"active_and_hover_highlight_single_item_coalescing",
       test_active_and_hover_highlight_single_item_coalescing},
      {"text_padding_measure_and_update", test_text_padding_measure_and_update},
      {"cross_axis_fill_under_center_align", test_cross_axis_fill_under_center_align},
      {"wrapped_text_in_row_flex_sizes_parent_height", test_wrapped_text_in_row_flex_sizes_parent_height},
      {"unknown_node_kind_rejected_atomically", test_unknown_node_kind_rejected_atomically},
      {"slider_native_drag_and_change_event", test_slider_native_drag_and_change_event},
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
      {"updater_primitives_layout_spans_and_snapshot",
       test_updater_primitives_layout_spans_and_snapshot},
      {"progress_animations_synthetic_time_and_visibility",
       test_progress_animations_synthetic_time_and_visibility},
      {"skipped_frame_preserves_damage_and_retries",
       test_skipped_frame_preserves_damage_and_retries},
      {"property_transitions_interpolate_interrupt_and_idle",
       test_property_transitions_interpolate_interrupt_and_idle},
      {"button_factors_disabled_opacity_opacity_stack_and_focus_visible",
       test_button_factors_disabled_opacity_opacity_stack_and_focus_visible},
      {"selectable_text_mouse_drag_and_clipboard_copy",
       test_selectable_text_mouse_drag_and_clipboard_copy},
      {"no_focus_key_routes_to_root_and_bubbles",
       test_no_focus_key_routes_to_root_and_bubbles},
      {"multiline_text_input_filter_and_newlines",
       test_multiline_text_input_filter_and_newlines},
      {"multiline_enter_and_ctrl_submit", test_multiline_enter_and_ctrl_submit},
      {"multiline_arrow_navigation_and_home_end",
       test_multiline_arrow_navigation_and_home_end},
      {"multiline_tab_indent_outdent_undo_and_focus",
       test_multiline_tab_indent_outdent_undo_and_focus},
      {"text_command_unicode_selection_and_edits",
       test_text_command_unicode_selection_and_edits},
      {"multiline_wheel_scroll_caret_reveal_and_click_y",
       test_multiline_wheel_scroll_caret_reveal_and_click_y},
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
