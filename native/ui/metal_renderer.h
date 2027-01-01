#pragma once

#include "ui_engine.h"

#include <memory>
#include <vector>

namespace pywing::ui {

class MetalRenderer final : public Renderer {
 public:
  explicit MetalRenderer(void* native_window);
  ~MetalRenderer() override;

  MetalRenderer(const MetalRenderer&) = delete;
  MetalRenderer& operator=(const MetalRenderer&) = delete;

  PnStatus initialize(uint32_t width_px, uint32_t height_px, float scale) override;
  PnStatus resize(uint32_t width_px, uint32_t height_px, float scale) override;
  Size measure_text(const std::string& text, float font_size,
                    float max_width) override;
  Size measure_text_layout(const std::string& text,
                           const TextOptions& options, float max_width) override;
  void draw_text_layout(const std::string& text, const Rect& rect,
                        const TextOptions& options,
                        const Color& color) override;
  Rect text_caret_rect(const std::string& text, const Rect& rect,
                       const TextOptions& options,
                       size_t byte_offset) override;
  size_t hit_test_text_position(const std::string& text, const Rect& rect,
                                const TextOptions& options, float x,
                                float y) override;
  std::vector<Rect> text_selection_rects(
      const std::string& text, const Rect& rect, const TextOptions& options,
      size_t start_byte, size_t end_byte) override;
  void stroke_rect(const Rect& rect, const Color& color, float radius,
                   float stroke_width) override;
  void fill_ellipse(const Rect& rect, const Color& color) override;
  void stroke_ellipse(const Rect& rect, const Color& color,
                      float stroke_width) override;
  void draw_polyline(const std::vector<float>& points, const Color& color,
                     float stroke_width) override;
  void draw_image(const std::string& source, const Rect& rect, float radius,
                  float opacity = 1.0f) override;
  PnStatus begin_frame() override;
  void clear(const Color& color) override;
  void fill_rect(const Rect& rect, const Color& color, float radius) override;
  void draw_text(const std::string& text, const Rect& rect, float font_size,
                 const Color& color, bool centered) override;
  void push_clip(const Rect& rect) override;
  void pop_clip() override;
  std::string clipboard_text() override;
  void set_clipboard_text(const std::string& text) override;
  PnStatus end_frame() override;
  bool frame_skipped() const override;
  PnStatus capture_png(const char* path) override;
  void request_redraw() override;
  void set_event_callback(PnUiViewCallback callback, void* user_data) override;
  void attach_engine(Engine* engine) override;
  void set_transparent_background(bool enabled);

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace pywing::ui
