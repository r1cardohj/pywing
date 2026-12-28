#pragma once

#include "ui_engine.h"

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <d2d1_1.h>
#include <d3d11.h>
#include <dwrite.h>
#include <dxgi1_2.h>
#include <windows.h>
#include <wrl.h>

#include <string>
#include <unordered_map>

namespace pywing::ui {

class Win32Renderer final : public Renderer {
 public:
  explicit Win32Renderer(void* hwnd);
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

 private:
  PnStatus create_target();
  IDWriteTextFormat* text_format(float font_size);
  void set_brush(const Color& color);

  HWND hwnd_;
  int clip_depth_ = 0;
  uint32_t width_px_ = 1;
  uint32_t height_px_ = 1;
  float scale_ = 1;
  Microsoft::WRL::ComPtr<ID3D11Device> d3d_device_;
  Microsoft::WRL::ComPtr<ID3D11DeviceContext> d3d_context_;
  Microsoft::WRL::ComPtr<IDXGISwapChain1> swap_chain_;
  Microsoft::WRL::ComPtr<ID2D1Factory1> d2d_factory_;
  Microsoft::WRL::ComPtr<ID2D1Device> d2d_device_;
  Microsoft::WRL::ComPtr<ID2D1DeviceContext> d2d_context_;
  Microsoft::WRL::ComPtr<ID2D1Bitmap1> target_;
  Microsoft::WRL::ComPtr<ID2D1SolidColorBrush> brush_;
  Microsoft::WRL::ComPtr<IDWriteFactory> dwrite_factory_;
  std::unordered_map<int, Microsoft::WRL::ComPtr<IDWriteTextFormat>> formats_;
};

}  // namespace pywing::ui
