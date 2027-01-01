#pragma once

#include "ui_engine.h"

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <d2d1_1.h>
#include <d3d11.h>
#include <dcomp.h>
#include <dwrite.h>
#include <dxgi1_2.h>
#include <windows.h>
#include <wincodec.h>
#include <wrl.h>

#include <string>
#include <unordered_map>
#include <vector>

namespace pywing::ui {

class Win32Renderer final : public Renderer {
 public:
  explicit Win32Renderer(void* hwnd);
  ~Win32Renderer() override;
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
  void set_transparent_background(bool enabled);
  void set_composition_attached(bool attached);
  void fill_rect(const Rect& rect, const Color& color, float radius) override;
  void draw_text(const std::string& text, const Rect& rect, float font_size,
                 const Color& color, bool centered) override;
  void push_clip(const Rect& rect) override;
  void pop_clip() override;
  std::string clipboard_text() override;
  void set_clipboard_text(const std::string& text) override;
  PnStatus end_frame() override;
  PnStatus capture_png(const char* path) override;
  bool supports_partial_repaint() const override { return !transparent_background_; }
  void request_redraw() override;
  void set_event_callback(PnUiViewCallback callback, void* user_data) override;

 private:
  PnStatus create_target();
  struct FormatKey {
    int size_key = 0;
    int line_height_key = 0;
    bool wrap = false;
    int weight_key = 400;
    std::string family;
    bool operator==(const FormatKey& other) const {
      return size_key == other.size_key &&
             line_height_key == other.line_height_key && wrap == other.wrap &&
             weight_key == other.weight_key && family == other.family;
    }
  };
  struct FormatKeyHash {
    size_t operator()(const FormatKey& key) const {
      size_t hash = (std::hash<int>()(key.size_key) * 1315423911u) ^
                    (std::hash<int>()(key.line_height_key) * 2654435761u) ^
                    (key.wrap ? 0x9e3779b9u : 0u) ^
                    (std::hash<int>()(key.weight_key) * 0x85ebca6bu);
      hash ^= std::hash<std::string>()(key.family) + 0x9e3779b9 + (hash << 6) +
              (hash >> 2);
      return hash;
    }
  };
  IDWriteTextFormat* text_format(float font_size, bool wrap = false,
                                 float line_height = 0.0f, uint32_t weight = 400,
                                 const std::string& family = "");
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
  Microsoft::WRL::ComPtr<IDCompositionDevice> dcomp_device_;
  Microsoft::WRL::ComPtr<IDCompositionTarget> dcomp_target_;
  Microsoft::WRL::ComPtr<IDCompositionVisual> dcomp_visual_;
  bool transparent_background_ = false;
  bool composition_attached_ = true;
  Microsoft::WRL::ComPtr<ID2D1Bitmap1> target_;
  Microsoft::WRL::ComPtr<ID2D1Bitmap1> canvas_;
  Microsoft::WRL::ComPtr<ID2D1SolidColorBrush> brush_;
  Microsoft::WRL::ComPtr<IDWriteFactory> dwrite_factory_;
  Microsoft::WRL::ComPtr<IDWriteRenderingParams> text_rendering_params_;
  std::unordered_map<FormatKey, Microsoft::WRL::ComPtr<IDWriteTextFormat>,
                     FormatKeyHash> formats_;
  struct LayoutKey {
    std::string text;
    float font_size = 0;
    float line_height = 0;
    float width = 0;
    uint32_t align = 0;
    bool wrap = false;
    bool ellipsis = false;
    uint32_t max_lines = 0;
    uint32_t weight = 400;
    std::string family;
    bool operator==(const LayoutKey& other) const {
      return font_size == other.font_size && line_height == other.line_height &&
             width == other.width && align == other.align && wrap == other.wrap &&
             ellipsis == other.ellipsis && max_lines == other.max_lines &&
             text == other.text && weight == other.weight &&
             family == other.family;
    }
  };
  struct LayoutKeyHash {
    size_t operator()(const LayoutKey& key) const {
      size_t hash = std::hash<std::string>()(key.text);
      auto combine = [&](size_t value) {
        hash ^= value + 0x9e3779b9 + (hash << 6) + (hash >> 2);
      };
      combine(std::hash<float>()(key.font_size));
      combine(std::hash<float>()(key.line_height));
      combine(std::hash<float>()(key.width));
      combine(std::hash<uint32_t>()(key.align));
      combine(std::hash<int>()(static_cast<int>(key.wrap)));
      combine(std::hash<int>()(static_cast<int>(key.ellipsis)));
      combine(std::hash<uint32_t>()(key.max_lines));
      combine(std::hash<uint32_t>()(key.weight));
      combine(std::hash<std::string>()(key.family));
      return hash;
    }
  };
  struct CachedLayout {
    Microsoft::WRL::ComPtr<IDWriteTextLayout> layout;
    Size size;
    size_t byte_limit = 0;
  };
  Microsoft::WRL::ComPtr<IDWriteTextLayout> create_layout(
      const std::string& text, const TextOptions& options, float max_width,
      std::vector<Microsoft::WRL::ComPtr<ID2D1SolidColorBrush>>* out_brushes =
          nullptr,
      float base_alpha = 1.0f);
  CachedLayout layout_entry(const std::string& text,
                            const TextOptions& options, float max_width);
  float layout_origin_y(const CachedLayout& entry, const Rect& rect,
                        const TextOptions& options) const;
  std::unordered_map<LayoutKey, CachedLayout, LayoutKeyHash> text_layouts_;
  Microsoft::WRL::ComPtr<ID2D1StrokeStyle> stroke_style_;
  Microsoft::WRL::ComPtr<IWICImagingFactory> wic_factory_;
  struct CachedImage {
    Microsoft::WRL::ComPtr<ID2D1Bitmap1> bitmap;
    uint64_t size = 0;
    int64_t mtime = 0;
  };
  std::unordered_map<std::string, CachedImage> images_;
};

}  // namespace pywing::ui
