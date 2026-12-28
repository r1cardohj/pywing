#pragma once

#include "ui_engine.h"

#include <memory>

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
  PnStatus capture_png(const char* path) override;
  void request_redraw() override;
  void set_event_callback(PnUiViewCallback callback, void* user_data) override;
  void attach_engine(Engine* engine) override;

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace pywing::ui
