#include "win32_renderer.h"

#include <wincodec.h>

#pragma comment(lib, "windowscodecs.lib")
#pragma comment(lib, "dcomp.lib")

#include "png_writer.h"

#include "text_layout_utils.h"

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <mutex>
#include <vector>

#include <algorithm>
#include <cmath>
#include <string>

namespace pywing::ui {
namespace {

using Microsoft::WRL::ComPtr;
constexpr HRESULT kRecreateTarget = static_cast<HRESULT>(0x8899000CL);

std::wstring widen(const std::string& text) {
  if (text.empty()) return {};
  int length = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(),
                                   static_cast<int>(text.size()), nullptr, 0);
  if (length <= 0) {
    length = MultiByteToWideChar(CP_ACP, 0, text.data(), static_cast<int>(text.size()),
                                 nullptr, 0);
    std::wstring fallback(length, L'\0');
    MultiByteToWideChar(CP_ACP, 0, text.data(), static_cast<int>(text.size()),
                        fallback.data(), length);
    return fallback;
  }
  std::wstring result(length, L'\0');
  MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(),
                      static_cast<int>(text.size()), result.data(), length);
  return result;
}

D2D1_COLOR_F d2d_color(const Color& color) {
  return D2D1::ColorF(color.r, color.g, color.b, color.a);
}

D2D1_RECT_F d2d_rect(const Rect& rect) {
  return D2D1::RectF(rect.x, rect.y, rect.x + rect.width, rect.y + rect.height);
}

void trace_native(const char* label) {
  static const std::string output = []() {
    char* value = nullptr;
    size_t size = 0;
    std::string result;
    if (_dupenv_s(&value, &size, "PYWING_TRACE_OUT") == 0 && value) {
      result = value;
      free(value);
    }
    return result;
  }();
  static const bool enabled = []() {
    char* value = nullptr;
    size_t size = 0;
    bool on = false;
    if (_dupenv_s(&value, &size, "PYWING_TRACE") == 0 && value) {
      on = std::string(value) == "1";
      free(value);
    }
    return on;
  }();
  if (!enabled || output.empty()) return;
  static std::mutex mutex;
  std::lock_guard<std::mutex> lock(mutex);
  {
    std::ofstream file(output, std::ios::app);
    double now = std::chrono::duration<double>(
                     std::chrono::system_clock::now().time_since_epoch())
                     .count();
    file << std::fixed << std::setprecision(6) << now << '\t' << label << '\n';
  }
}

}  // namespace

Win32Renderer::Win32Renderer(void* hwnd) : hwnd_(static_cast<HWND>(hwnd)) {}

Win32Renderer::~Win32Renderer() {
  if (dcomp_visual_) dcomp_visual_->SetContent(nullptr);
  if (dcomp_target_) dcomp_target_->SetRoot(nullptr);
  if (dcomp_device_) dcomp_device_->Commit();
}

PnStatus Win32Renderer::initialize(uint32_t width_px, uint32_t height_px, float scale) {
  trace_native("d3d-initialize-begin");
  HRESULT hr = D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED,
                                 __uuidof(ID2D1Factory1), nullptr,
                                 reinterpret_cast<void**>(d2d_factory_.GetAddressOf()));
  if (FAILED(hr)) return hr;
  trace_native("d2d-factory-ready");
  hr = DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED, __uuidof(IDWriteFactory),
                           reinterpret_cast<IUnknown**>(dwrite_factory_.GetAddressOf()));
  if (FAILED(hr)) return hr;
  hr = dwrite_factory_->CreateCustomRenderingParams(
      2.0f, 0.5f, 1.0f, DWRITE_PIXEL_GEOMETRY_RGB, DWRITE_RENDERING_MODE_DEFAULT,
      text_rendering_params_.GetAddressOf());
  if (FAILED(hr)) return hr;
  trace_native("dwrite-factory-ready");

  UINT device_flags = D3D11_CREATE_DEVICE_BGRA_SUPPORT;
  D3D_FEATURE_LEVEL levels[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0,
                                D3D_FEATURE_LEVEL_10_1, D3D_FEATURE_LEVEL_10_0};
  hr = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, device_flags, levels,
                         ARRAYSIZE(levels), D3D11_SDK_VERSION, d3d_device_.GetAddressOf(),
                         nullptr, d3d_context_.GetAddressOf());
  if (FAILED(hr)) {
    hr = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, device_flags, levels,
                           ARRAYSIZE(levels), D3D11_SDK_VERSION,
                           d3d_device_.GetAddressOf(), nullptr,
                           d3d_context_.GetAddressOf());
  }
  if (FAILED(hr)) return hr;
  trace_native("d3d-device-ready");

  ComPtr<IDXGIDevice> dxgi_device;
  hr = d3d_device_.As(&dxgi_device);
  if (FAILED(hr)) return hr;
  ComPtr<IDXGIDevice1> dxgi_device1;
  if (SUCCEEDED(d3d_device_.As(&dxgi_device1))) {
    dxgi_device1->SetMaximumFrameLatency(1);
  }
  ComPtr<IDXGIAdapter> adapter;
  hr = dxgi_device->GetAdapter(adapter.GetAddressOf());
  if (FAILED(hr)) return hr;
  ComPtr<IDXGIFactory2> factory;
  hr = adapter->GetParent(IID_PPV_ARGS(factory.GetAddressOf()));
  if (FAILED(hr)) return hr;
  trace_native("dxgi-factory-ready");

  DXGI_SWAP_CHAIN_DESC1 desc{};
  desc.Width = std::max(1u, width_px);
  desc.Height = std::max(1u, height_px);
  desc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
  desc.SampleDesc.Count = 1;
  desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
  desc.BufferCount = 3;
  desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL;
  desc.Scaling = DXGI_SCALING_STRETCH;
  desc.AlphaMode = DXGI_ALPHA_MODE_PREMULTIPLIED;
  hr = factory->CreateSwapChainForComposition(d3d_device_.Get(), &desc, nullptr,
                                              swap_chain_.GetAddressOf());
  if (FAILED(hr)) return hr;
  hr = DCompositionCreateDevice(dxgi_device.Get(), IID_PPV_ARGS(dcomp_device_.GetAddressOf()));
  if (FAILED(hr)) return hr;
  hr = dcomp_device_->CreateTargetForHwnd(hwnd_, TRUE, dcomp_target_.GetAddressOf());
  if (FAILED(hr)) return hr;
  hr = dcomp_device_->CreateVisual(dcomp_visual_.GetAddressOf());
  if (FAILED(hr)) return hr;
  hr = dcomp_visual_->SetContent(swap_chain_.Get());
  if (FAILED(hr)) return hr;
  hr = dcomp_target_->SetRoot(dcomp_visual_.Get());
  if (FAILED(hr)) return hr;
  hr = dcomp_device_->Commit();
  if (FAILED(hr)) return hr;
  trace_native("swapchain-created");

  hr = D2D1CreateDevice(dxgi_device.Get(), nullptr, d2d_device_.GetAddressOf());
  if (FAILED(hr)) return hr;
  trace_native("d2d-device-ready");
  hr = d2d_device_->CreateDeviceContext(D2D1_DEVICE_CONTEXT_OPTIONS_NONE,
                                        d2d_context_.GetAddressOf());
  if (FAILED(hr)) return hr;
  hr = d2d_context_->CreateSolidColorBrush(D2D1::ColorF(D2D1::ColorF::Black),
                                           brush_.GetAddressOf());
  if (FAILED(hr)) return hr;
  trace_native("d2d-context-and-brush-ready");
  D2D1_STROKE_STYLE_PROPERTIES stroke_props = D2D1::StrokeStyleProperties(
      D2D1_CAP_STYLE_ROUND, D2D1_CAP_STYLE_ROUND, D2D1_CAP_STYLE_ROUND,
      D2D1_LINE_JOIN_ROUND, 10.0f, D2D1_DASH_STYLE_SOLID, 0.0f);
  ComPtr<ID2D1Factory> context_factory;
  d2d_context_->GetFactory(context_factory.GetAddressOf());
  if (context_factory) {
    context_factory->CreateStrokeStyle(
        stroke_props, nullptr, 0, stroke_style_.GetAddressOf());
  }
  PnStatus target_status = resize(width_px, height_px, scale);
  trace_native("d3d-initialize-complete");
  return target_status;
}

PnStatus Win32Renderer::create_target() {
  target_.Reset();
  canvas_.Reset();
  d2d_context_->SetTarget(nullptr);
  ComPtr<IDXGISurface> surface;
  HRESULT hr = swap_chain_->GetBuffer(0, IID_PPV_ARGS(surface.GetAddressOf()));
  if (FAILED(hr)) return hr;
  D2D1_BITMAP_PROPERTIES1 properties = D2D1::BitmapProperties1(
      D2D1_BITMAP_OPTIONS_TARGET | D2D1_BITMAP_OPTIONS_CANNOT_DRAW,
      D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED));
  hr = d2d_context_->CreateBitmapFromDxgiSurface(surface.Get(), &properties,
                                                 target_.GetAddressOf());
  if (FAILED(hr)) return hr;
  D2D1_BITMAP_PROPERTIES1 canvas_properties = D2D1::BitmapProperties1(
      D2D1_BITMAP_OPTIONS_TARGET,
      D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM,
                        transparent_background_ ? D2D1_ALPHA_MODE_PREMULTIPLIED
                                                : D2D1_ALPHA_MODE_IGNORE),
      96.0f * scale_, 96.0f * scale_);
  hr = d2d_context_->CreateBitmap(D2D1::SizeU(width_px_, height_px_), nullptr, 0,
                                  &canvas_properties, canvas_.GetAddressOf());
  if (FAILED(hr)) return hr;
  d2d_context_->SetTarget(canvas_.Get());
  d2d_context_->SetDpi(96.0f * scale_, 96.0f * scale_);
  d2d_context_->SetTextAntialiasMode(transparent_background_
                                         ? D2D1_TEXT_ANTIALIAS_MODE_GRAYSCALE
                                         : D2D1_TEXT_ANTIALIAS_MODE_CLEARTYPE);
  d2d_context_->SetTextRenderingParams(text_rendering_params_.Get());
  if (dcomp_device_) dcomp_device_->Commit();
  return PN_OK;
}

PnStatus Win32Renderer::resize(uint32_t width_px, uint32_t height_px, float scale) {
  trace_native("renderer-resize-begin");
  width_px = std::max(1u, width_px);
  height_px = std::max(1u, height_px);
  scale = scale > 0 ? scale : 1.0f;
  d2d_context_->SetTarget(nullptr);
  target_.Reset();
  canvas_.Reset();
  d2d_context_->Flush();
  if (dcomp_visual_) dcomp_visual_->SetContent(nullptr);
  if (dcomp_device_) dcomp_device_->Commit();
  d3d_context_->Flush();

  HRESULT hr = swap_chain_->ResizeBuffers(3, width_px, height_px,
                                         DXGI_FORMAT_B8G8R8A8_UNORM, 0);
  if (FAILED(hr)) {
    trace_native("resize-buffer-failed");
    if (dcomp_visual_) dcomp_visual_->SetContent(swap_chain_.Get());
    if (dcomp_device_) dcomp_device_->Commit();
    create_target();
    return hr;
  }
  width_px_ = width_px;
  height_px_ = height_px;
  scale_ = scale;
  PnStatus status = create_target();
  if (dcomp_visual_ && swap_chain_) {
    dcomp_visual_->SetContent(swap_chain_.Get());
  }
  if (dcomp_device_) dcomp_device_->Commit();
  trace_native("renderer-resize-complete");
  return status;
}

IDWriteTextFormat* Win32Renderer::text_format(float font_size, bool wrap,
                                              float line_height, uint32_t weight,
                                              const std::string& family) {
  FormatKey key{static_cast<int>(std::round(std::clamp(font_size, 1.0f, 512.0f) * 10)),
                static_cast<int>(std::round(line_height * 10.0f)), wrap,
                static_cast<int>(weight), family};
  auto it = formats_.find(key);
  if (it != formats_.end()) return it->second.Get();
  ComPtr<IDWriteTextFormat> format;
  std::wstring family_wide = family.empty() ? L"Segoe UI" : widen(family);
  HRESULT hr = dwrite_factory_->CreateTextFormat(
      family_wide.c_str(), nullptr, static_cast<DWRITE_FONT_WEIGHT>(weight),
      DWRITE_FONT_STYLE_NORMAL, DWRITE_FONT_STRETCH_NORMAL, key.size_key / 10.0f,
      L"zh-CN", format.GetAddressOf());
  if (FAILED(hr)) return nullptr;
  format->SetWordWrapping(wrap ? DWRITE_WORD_WRAPPING_WRAP : DWRITE_WORD_WRAPPING_NO_WRAP);
  if (line_height > 0.0f) {
    format->SetLineSpacing(DWRITE_LINE_SPACING_METHOD_UNIFORM, line_height,
                           line_height * 0.8f);
  }
  auto [inserted, ok] = formats_.emplace(key, format);
  return inserted->second.Get();
}

namespace {
DWRITE_TEXT_ALIGNMENT dwrite_align(uint32_t align) {
  if (align == 1) return DWRITE_TEXT_ALIGNMENT_CENTER;
  if (align == 2) return DWRITE_TEXT_ALIGNMENT_TRAILING;
  return DWRITE_TEXT_ALIGNMENT_LEADING;
}

std::vector<size_t> utf8_boundaries(const std::string& text) {
  std::vector<size_t> result;
  for (size_t i = 0; i <= text.size(); ++i) {
    if (i == text.size() || (static_cast<unsigned char>(text[i]) & 0xC0) != 0x80) {
      result.push_back(i);
    }
  }
  return result;
}

std::vector<uint32_t> u16_prefix_table(const std::string& text) {
  std::vector<uint32_t> table(text.size() + 1, 0);
  size_t index = 0;
  uint32_t units = 0;
  while (index < text.size()) {
    size_t len = utf8_char_length(static_cast<unsigned char>(text[index]));
    if (index + len > text.size()) len = 1;
    for (size_t k = 0; k < len; ++k) table[index + k] = units;
    units += (len == 4 ? 2 : 1);
    index += len;
  }
  table[text.size()] = units;
  return table;
}

bool span_u16_range(const std::vector<uint32_t>& u16_prefix, size_t text_size,
                    const TextSpan& span, DWRITE_TEXT_RANGE* range) {
  size_t start_byte = std::min(span.start_byte, text_size);
  size_t end_byte = std::min(span.end_byte, text_size);
  if (end_byte <= start_byte) return false;
  uint32_t start = u16_prefix[start_byte];
  uint32_t end = u16_prefix[end_byte];
  if (end <= start) return false;
  *range = DWRITE_TEXT_RANGE{start, end - start};
  return true;
}

void apply_span_effects(ID2D1DeviceContext* context, IDWriteTextLayout* layout,
                        const std::vector<uint32_t>& u16_prefix,
                        size_t text_size, const std::vector<TextSpan>& spans,
                        float base_alpha,
                        std::vector<ComPtr<ID2D1SolidColorBrush>>* out_brushes) {
  if (!out_brushes || !context || !layout) return;
  for (const TextSpan& span : spans) {
    if (!span.has_color) continue;
    DWRITE_TEXT_RANGE range{};
    if (!span_u16_range(u16_prefix, text_size, span, &range)) continue;
    Color c{span.color.r, span.color.g, span.color.b,
            std::clamp(span.color.a * base_alpha, 0.0f, 1.0f)};
    ComPtr<ID2D1SolidColorBrush> brush;
    if (SUCCEEDED(context->CreateSolidColorBrush(d2d_color(c),
                                                 brush.GetAddressOf())) &&
        brush) {
      layout->SetDrawingEffect(brush.Get(), range);
      out_brushes->push_back(std::move(brush));
    }
  }
}
}  // namespace

Microsoft::WRL::ComPtr<IDWriteTextLayout> Win32Renderer::create_layout(
    const std::string& text, const TextOptions& options, float max_width,
    std::vector<Microsoft::WRL::ComPtr<ID2D1SolidColorBrush>>* out_brushes,
    float base_alpha) {
  ComPtr<IDWriteTextLayout> layout;
  float width = std::max(1.0f, max_width);
  bool fixed_width = options.wrap || options.ellipsis || options.align != 0;
  float layout_box_width = fixed_width ? width : 1000000.0f;
  IDWriteTextFormat* format = text_format(
      options.font_size, options.wrap, options.line_height, options.font_weight,
      options.font_family);
  if (!format) return nullptr;
  std::wstring wide = widen(text);
  if (FAILED(dwrite_factory_->CreateTextLayout(
          wide.data(), static_cast<UINT32>(wide.size()), format,
          layout_box_width, 100000.0f, layout.GetAddressOf()))) {
    return nullptr;
  }
  layout->SetTextAlignment(dwrite_align(options.align));
  layout->SetParagraphAlignment(DWRITE_PARAGRAPH_ALIGNMENT_NEAR);
  if (!options.spans.empty()) {
    std::vector<uint32_t> u16_prefix = u16_prefix_table(text);
    for (const TextSpan& span : options.spans) {
      DWRITE_TEXT_RANGE range{};
      if (!span_u16_range(u16_prefix, text.size(), span, &range)) continue;
      if (span.font_size > 0.0f) layout->SetFontSize(span.font_size, range);
      if (span.font_weight > 0) {
        layout->SetFontWeight(
            static_cast<DWRITE_FONT_WEIGHT>(span.font_weight), range);
      }
      if (!span.font_family.empty()) {
        std::wstring family_wide = widen(span.font_family);
        layout->SetFontFamilyName(family_wide.c_str(), range);
      }
    }
    // Color drawing effects are applied per draw call so brush COM pointers never
    // outlive their lifetime; measure/layout only needs font metric ranges above.
    (void)base_alpha;
    (void)out_brushes;
  }
  return layout;
}

Win32Renderer::CachedLayout Win32Renderer::layout_entry(
    const std::string& text, const TextOptions& options, float max_width) {
  bool fixed_width = options.wrap || options.ellipsis || options.align != 0;
  float width = std::max(1.0f, max_width);
  bool use_cache = options.spans.empty();
  LayoutKey key{text, std::round(options.font_size * 10.0f) / 10.0f,
                std::round(options.line_height * 10.0f) / 10.0f,
                fixed_width ? std::round(width * 4.0f) / 4.0f : 0.0f,
                options.align, options.wrap, options.ellipsis,
                options.max_lines, options.font_weight, options.font_family};
  if (use_cache) {
    auto cached = text_layouts_.find(key);
    if (cached != text_layouts_.end()) return cached->second;
  }

  auto make_layout = [&](const std::string& content) -> ComPtr<IDWriteTextLayout> {
    return create_layout(content, options, width);
  };

  CachedLayout entry;
  std::string layout_text = text;
  size_t byte_limit = text.size();
  ComPtr<IDWriteTextLayout> layout = make_layout(layout_text);

  auto line_count_for = [](IDWriteTextLayout* l) -> UINT32 {
    UINT32 count = 0;
    l->GetLineMetrics(nullptr, 0, &count);
    return count;
  };
  auto measure_width = [&](const std::string& content) -> float {
    IDWriteTextFormat* format = text_format(options.font_size, false, 0.0f,
                                           options.font_weight,
                                           options.font_family);
    if (!format) return 0;
    std::wstring wide = widen(content);
    ComPtr<IDWriteTextLayout> temp;
    if (FAILED(dwrite_factory_->CreateTextLayout(
            wide.data(), static_cast<UINT32>(wide.size()), format, 1000000.0f,
            4096.0f, temp.GetAddressOf()))) {
      return 0;
    }
    DWRITE_TEXT_METRICS m{};
    temp->GetMetrics(&m);
    return m.widthIncludingTrailingWhitespace;
  };

  if (layout && options.ellipsis) {
    UINT32 lines = line_count_for(layout.Get());
    bool truncated_lines = options.max_lines > 0 && lines > options.max_lines;
    DWRITE_TEXT_METRICS initial_metrics{};
    layout->GetMetrics(&initial_metrics);
    bool too_wide =
        !options.wrap && initial_metrics.widthIncludingTrailingWhitespace > width + 0.5f;
    if (too_wide || truncated_lines) {
      size_t candidate_end = text.size();
      if (truncated_lines) {
        UINT32 visible_lines = options.max_lines;
        std::vector<DWRITE_LINE_METRICS> metrics(lines);
        UINT32 fetched = lines;
        layout->GetLineMetrics(metrics.data(), lines, &fetched);
        size_t u16_end = 0;
        for (UINT32 i = 0; i < visible_lines && i < fetched; ++i) {
          u16_end += metrics[i].length;
          if (i + 1 == visible_lines) u16_end -= metrics[i].newlineLength;
        }
        candidate_end = utf16_to_utf8_offset(text, u16_end);
      }
      std::vector<size_t> boundaries = utf8_boundaries(text);
      size_t hi_idx = 0;
      for (size_t i = 0; i < boundaries.size(); ++i) {
        if (boundaries[i] <= candidate_end) hi_idx = i;
      }
      size_t best = 0;
      size_t low = 0, high = hi_idx;
      while (low <= high) {
        size_t mid = (low + high) / 2;
        size_t candidate_byte = boundaries[mid];
        std::string candidate = text.substr(0, candidate_byte) + "\xE2\x80\xA6";
        if (measure_width(candidate) <= width + 0.25f) {
          best = candidate_byte;
          if (mid == hi_idx) break;
          low = mid + 1;
        } else {
          if (mid == 0) break;
          high = mid - 1;
        }
      }
      if (best < candidate_end) {
        byte_limit = best;
        layout_text = text.substr(0, best) + "\xE2\x80\xA6";
        layout = make_layout(layout_text);
      }
    }
  }

  entry.layout = layout;
  entry.byte_limit = byte_limit;
  if (layout) {
    DWRITE_TEXT_METRICS m{};
    layout->GetMetrics(&m);
    UINT32 lines = line_count_for(layout.Get());
    float height = m.height;
    if (options.max_lines > 0 && lines > options.max_lines) {
      std::vector<DWRITE_LINE_METRICS> metrics(lines);
      UINT32 fetched = lines;
      layout->GetLineMetrics(metrics.data(), lines, &fetched);
      float sum_h = 0;
      for (UINT32 i = 0; i < options.max_lines && i < fetched; ++i) sum_h += metrics[i].height;
      height = sum_h;
    }
    entry.size = Size{options.wrap ? std::min(m.width, width) : m.widthIncludingTrailingWhitespace,
                      std::max(height, options.font_size)};
  } else {
    entry.size = Size{0, options.font_size * 1.2f};
  }
  if (!use_cache) return entry;
  if (text_layouts_.size() >= 8192) text_layouts_.clear();
  auto [it, inserted] = text_layouts_.emplace(std::move(key), entry);
  (void)inserted;
  return it->second;
}

float Win32Renderer::layout_origin_y(const CachedLayout& entry, const Rect& rect,
                                     const TextOptions& options) const {
  if (options.valign == 1) return (rect.height - entry.size.height) * 0.5f;
  return 0.0f;
}

Size Win32Renderer::measure_text_layout(const std::string& text,
                                        const TextOptions& options, float max_width) {
  return layout_entry(text, options, max_width).size;
}

Size Win32Renderer::measure_text(const std::string& text, float font_size,
                                 float max_width) {
  TextOptions options;
  options.font_size = font_size;
  return measure_text_layout(text, options, max_width);
}

void Win32Renderer::draw_text_layout(const std::string& text, const Rect& rect,
                                     const TextOptions& options,
                                     const Color& color) {
  if (rect.width <= 0 || rect.height <= 0 || text.empty()) return;
  CachedLayout entry = layout_entry(text, options, rect.width);
  if (!entry.layout) return;
  float origin_y = layout_origin_y(entry, rect, options);
  set_brush(color);
  std::vector<ComPtr<ID2D1SolidColorBrush>> span_brushes;
  if (!options.spans.empty()) {
    std::vector<uint32_t> u16_prefix = u16_prefix_table(text);
    apply_span_effects(d2d_context_.Get(), entry.layout.Get(), u16_prefix,
                       text.size(), options.spans, color.a, &span_brushes);
  }
  push_clip(rect);
  float origin_x = std::floor(rect.x * scale_ + 0.5f) / scale_;
  float draw_y = std::floor((rect.y + origin_y) * scale_ + 0.5f) / scale_;
  d2d_context_->DrawTextLayout(
      D2D1::Point2F(origin_x, draw_y), entry.layout.Get(), brush_.Get(),
      static_cast<D2D1_DRAW_TEXT_OPTIONS>(2));
  pop_clip();
}

void Win32Renderer::draw_text(const std::string& text, const Rect& rect,
                              float font_size, const Color& color, bool centered) {
  TextOptions options;
  options.font_size = font_size;
  options.align = centered ? 1 : 0;
  options.valign = centered ? 1 : 0;
  draw_text_layout(text, rect, options, color);
}

Rect Win32Renderer::text_caret_rect(const std::string& text, const Rect& rect,
                                    const TextOptions& options, size_t byte_offset) {
  CachedLayout entry = layout_entry(text, options, rect.width);
  if (!entry.layout) return Rect{rect.x, rect.y, 1.0f, options.font_size * 1.2f};
  size_t clamped_byte = std::min(byte_offset, entry.byte_limit);
  UINT32 u16_pos = static_cast<UINT32>(
      utf8_to_utf16_offset(text, clamped_byte));
  float x = 0, y = 0;
  DWRITE_HIT_TEST_METRICS hit{};
  if (FAILED(entry.layout->HitTestTextPosition(u16_pos, FALSE, &x, &y, &hit))) {
    return Rect{rect.x, rect.y, 1.0f, options.font_size * 1.2f};
  }
  float origin_y = layout_origin_y(entry, rect, options);
  return Rect{rect.x + x, rect.y + origin_y + hit.top, 1.0f,
              std::max(hit.height, options.font_size)};
}

size_t Win32Renderer::hit_test_text_position(const std::string& text,
                                             const Rect& rect,
                                             const TextOptions& options, float x,
                                             float y) {
  CachedLayout entry = layout_entry(text, options, rect.width);
  if (!entry.layout) return 0;
  float origin_y = layout_origin_y(entry, rect, options);
  BOOL trailing = FALSE;
  BOOL inside = FALSE;
  DWRITE_HIT_TEST_METRICS hit{};
  if (FAILED(entry.layout->HitTestPoint(x - rect.x, y - rect.y - origin_y, &trailing,
                                        &inside, &hit))) {
    return 0;
  }
  size_t u16_pos = static_cast<size_t>(hit.textPosition) + (trailing ? 1 : 0);
  size_t total_u16 = utf8_to_utf16_offset(text, text.size());
  if (u16_pos > total_u16) u16_pos = total_u16;
  size_t byte_offset = utf16_to_utf8_offset(text, u16_pos);
  if (byte_offset > entry.byte_limit) byte_offset = entry.byte_limit;
  return std::min(byte_offset, text.size());
}

std::vector<Rect> Win32Renderer::text_selection_rects(
    const std::string& text, const Rect& rect, const TextOptions& options,
    size_t start_byte, size_t end_byte) {
  if (end_byte <= start_byte) return {};
  CachedLayout entry = layout_entry(text, options, rect.width);
  if (!entry.layout) return {};
  size_t s = std::min({start_byte, end_byte, entry.byte_limit});
  size_t e = std::min(end_byte, entry.byte_limit);
  if (e <= s) return {};
  UINT32 u16_start = static_cast<UINT32>(utf8_to_utf16_offset(text, s));
  UINT32 u16_end = static_cast<UINT32>(utf8_to_utf16_offset(text, e));
  UINT32 range_count = 0;
  entry.layout->HitTestTextRange(u16_start, u16_end - u16_start, 0, 0, nullptr, 0,
                                 &range_count);
  if (range_count == 0) return {};
  std::vector<DWRITE_HIT_TEST_METRICS> hits(range_count);
  if (FAILED(entry.layout->HitTestTextRange(u16_start, u16_end - u16_start, 0, 0,
                                            hits.data(), range_count, &range_count))) {
    return {};
  }
  float origin_y = layout_origin_y(entry, rect, options);
  std::vector<Rect> result;
  for (UINT32 i = 0; i < range_count; ++i) {
    result.push_back(Rect{rect.x + hits[i].left, rect.y + origin_y + hits[i].top,
                         hits[i].width, hits[i].height});
  }
  return result;
}

void Win32Renderer::stroke_rect(const Rect& rect, const Color& color, float radius,
                                float stroke_width) {
  if (rect.width <= 0 || rect.height <= 0 || stroke_width <= 0) return;
  float w = std::min(stroke_width, std::min(rect.width, rect.height) * 0.5f);
  float inset = w * 0.5f;
  D2D1_ROUNDED_RECT rounded{d2d_rect(Rect{rect.x + inset, rect.y + inset,
                                         rect.width - w, rect.height - w}),
                            std::max(0.0f, radius - inset),
                            std::max(0.0f, radius - inset)};
  set_brush(color);
  d2d_context_->DrawRoundedRectangle(rounded, brush_.Get(), w);
}

void Win32Renderer::fill_ellipse(const Rect& rect, const Color& color) {
  if (rect.width <= 0 || rect.height <= 0) return;
  D2D1_ELLIPSE ellipse{rect.x + rect.width * 0.5f, rect.y + rect.height * 0.5f,
                       rect.width * 0.5f, rect.height * 0.5f};
  set_brush(color);
  d2d_context_->FillEllipse(ellipse, brush_.Get());
}

void Win32Renderer::stroke_ellipse(const Rect& rect, const Color& color,
                                   float stroke_width) {
  if (rect.width <= 0 || rect.height <= 0 || stroke_width <= 0) return;
  float w = std::min(stroke_width, std::min(rect.width, rect.height) * 0.5f);
  D2D1_ELLIPSE ellipse{rect.x + rect.width * 0.5f, rect.y + rect.height * 0.5f,
                       std::max(0.0f, rect.width * 0.5f - w * 0.5f),
                       std::max(0.0f, rect.height * 0.5f - w * 0.5f)};
  set_brush(color);
  d2d_context_->DrawEllipse(ellipse, brush_.Get(), w);
}

void Win32Renderer::draw_polyline(const std::vector<float>& points,
                                  const Color& color, float stroke_width) {
  if (points.size() < 4 || stroke_width <= 0) return;
  set_brush(color);
  for (size_t i = 0; i + 3 < points.size(); i += 2) {
    d2d_context_->DrawLine(D2D1::Point2F(points[i], points[i + 1]),
                           D2D1::Point2F(points[i + 2], points[i + 3]),
                           brush_.Get(), stroke_width, stroke_style_.Get());
  }
}

void Win32Renderer::set_brush(const Color& color) {
  brush_->SetColor(d2d_color(color));
}

void Win32Renderer::draw_image(const std::string& source, const Rect& rect,
                               float radius, float opacity) {
  if (!d2d_context_ || !d2d_factory_ || source.empty() || rect.width <= 0.0f ||
      rect.height <= 0.0f || opacity <= 0.0f) {
    return;
  }
  if (!wic_factory_) {
    HRESULT hr = CoCreateInstance(
        CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER,
        IID_PPV_ARGS(wic_factory_.GetAddressOf()));
    if (hr == CO_E_NOTINITIALIZED) {
      CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
      hr = CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER,
                            IID_PPV_ARGS(wic_factory_.GetAddressOf()));
    }
    if (FAILED(hr) || !wic_factory_) return;
  }

  std::wstring wide_path = widen(source);
  WIN32_FILE_ATTRIBUTE_DATA attr{};
  uint64_t file_size = 0;
  int64_t mtime = 0;
  bool stat_ok = GetFileAttributesExW(wide_path.c_str(), GetFileExInfoStandard,
                                      &attr) != FALSE;
  if (stat_ok) {
    file_size = (static_cast<uint64_t>(attr.nFileSizeHigh) << 32) |
                attr.nFileSizeLow;
    mtime = (static_cast<int64_t>(attr.ftLastWriteTime.dwHighDateTime) << 32) |
            attr.ftLastWriteTime.dwLowDateTime;
  }

  auto cached = images_.find(source);
  if (cached != images_.end() && cached->second.size == file_size &&
      cached->second.mtime == mtime) {
    if (!cached->second.bitmap) return;
  } else {
    CachedImage decoded;
    decoded.size = file_size;
    decoded.mtime = mtime;
    ComPtr<IWICBitmapDecoder> decoder;
    ComPtr<IWICBitmapFrameDecode> frame;
    ComPtr<IWICFormatConverter> converter;
    UINT width = 0, height = 0;
    bool ok = stat_ok &&
              SUCCEEDED(wic_factory_->CreateDecoderFromFilename(
                  wide_path.c_str(), nullptr, GENERIC_READ,
                  WICDecodeMetadataCacheOnLoad, decoder.GetAddressOf())) &&
              SUCCEEDED(decoder->GetFrame(0, frame.GetAddressOf())) &&
              SUCCEEDED(wic_factory_->CreateFormatConverter(
                  converter.GetAddressOf())) &&
              SUCCEEDED(converter->Initialize(
                  frame.Get(), GUID_WICPixelFormat32bppPBGRA,
                  WICBitmapDitherTypeNone, nullptr, 0.0,
                  WICBitmapPaletteTypeMedianCut)) &&
              SUCCEEDED(converter->GetSize(&width, &height)) && width > 0 &&
              height > 0;
    if (ok) {
      UINT stride = width * 4;
      std::vector<uint8_t> pixels(static_cast<size_t>(stride) * height);
      ok = SUCCEEDED(converter->CopyPixels(nullptr, stride,
                                          static_cast<UINT>(pixels.size()),
                                          pixels.data()));
      if (ok) {
        D2D1_BITMAP_PROPERTIES1 props = D2D1::BitmapProperties1(
            D2D1_BITMAP_OPTIONS_NONE,
            D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM,
                              D2D1_ALPHA_MODE_PREMULTIPLIED));
        ok = SUCCEEDED(d2d_context_->CreateBitmap(
            D2D1::SizeU(width, height), pixels.data(), stride, &props,
            decoded.bitmap.GetAddressOf()));
      }
    }
    auto [it, inserted] = images_.insert_or_assign(source, std::move(decoded));
    (void)inserted;
    cached = it;
    if (!cached->second.bitmap) return;
  }

  D2D1_SIZE_F bmp_size = cached->second.bitmap->GetSize();
  if (bmp_size.width <= 0.0f || bmp_size.height <= 0.0f) return;
  ComPtr<ID2D1BitmapBrush1> brush;
  D2D1_BITMAP_BRUSH_PROPERTIES1 brush_props = D2D1::BitmapBrushProperties1(
      D2D1_EXTEND_MODE_CLAMP, D2D1_EXTEND_MODE_CLAMP,
      D2D1_INTERPOLATION_MODE_LINEAR);
  if (FAILED(d2d_context_->CreateBitmapBrush(cached->second.bitmap.Get(),
                                             &brush_props, nullptr,
                                             brush.GetAddressOf())) ||
      !brush) {
    return;
  }
  brush->SetInterpolationMode(D2D1_BITMAP_INTERPOLATION_MODE_LINEAR);
  brush->SetOpacity(std::clamp(opacity, 0.0f, 1.0f));
  brush->SetTransform(D2D1::Matrix3x2F::Scale(rect.width / bmp_size.width,
                                             rect.height / bmp_size.height) *
                      D2D1::Matrix3x2F::Translation(rect.x, rect.y));
  ComPtr<ID2D1RoundedRectangleGeometry> geometry;
  ComPtr<ID2D1Factory> ctx_factory;
  float r = std::max(0.0f, std::min(radius, std::min(rect.width, rect.height) * 0.5f));
  d2d_context_->GetFactory(ctx_factory.GetAddressOf());
  if (ctx_factory &&
      SUCCEEDED(ctx_factory->CreateRoundedRectangleGeometry(
          D2D1::RoundedRect(d2d_rect(rect), r, r), geometry.GetAddressOf())) &&
      geometry) {
    d2d_context_->FillGeometry(geometry.Get(), brush.Get());
  }
}

PnStatus Win32Renderer::begin_frame() {
  clip_depth_ = 0;
  if (!canvas_) {
    PnStatus status = create_target();
    if (status < 0) return status;
  }
  d2d_context_->SetTarget(canvas_.Get());
  d2d_context_->SetDpi(96.0f * scale_, 96.0f * scale_);
  d2d_context_->SetTransform(D2D1::Matrix3x2F::Identity());
  d2d_context_->SetTextAntialiasMode(transparent_background_
                                         ? D2D1_TEXT_ANTIALIAS_MODE_GRAYSCALE
                                         : D2D1_TEXT_ANTIALIAS_MODE_CLEARTYPE);
  d2d_context_->SetTextRenderingParams(text_rendering_params_.Get());
  d2d_context_->BeginDraw();
  return PN_OK;
}

void Win32Renderer::clear(const Color& color) {
  if (transparent_background_) {
    d2d_context_->Clear(D2D1::ColorF(0.0f, 0.0f, 0.0f, 0.0f));
    return;
  }
  d2d_context_->Clear(d2d_color(color));
}

void Win32Renderer::set_transparent_background(bool enabled) {
  if (transparent_background_ == enabled) return;
  transparent_background_ = enabled;
  if (d2d_context_ && swap_chain_) {
    target_.Reset();
    canvas_.Reset();
    d2d_context_->SetTarget(nullptr);
    d2d_context_->Flush();
    d3d_context_->Flush();
    create_target();
  }
  request_redraw();
}

void Win32Renderer::set_composition_attached(bool attached) {
  if (!dcomp_target_ || composition_attached_ == attached) return;
  composition_attached_ = attached;
  if (attached) {
    dcomp_target_->SetRoot(dcomp_visual_.Get());
  } else {
    dcomp_target_->SetRoot(nullptr);
  }
  if (dcomp_device_) dcomp_device_->Commit();
}

void Win32Renderer::fill_rect(const Rect& rect, const Color& color, float radius) {
  if (rect.width <= 0 || rect.height <= 0) return;
  set_brush(color);
  if (radius > 0) {
    D2D1_ROUNDED_RECT rounded{d2d_rect(rect), radius, radius};
    d2d_context_->FillRoundedRectangle(rounded, brush_.Get());
  } else {
    d2d_context_->FillRectangle(d2d_rect(rect), brush_.Get());
  }
}

void Win32Renderer::push_clip(const Rect& rect) {
  float left = std::floor(rect.x * scale_) / scale_;
  float top = std::floor(rect.y * scale_) / scale_;
  float right = std::ceil((rect.x + rect.width) * scale_) / scale_;
  float bottom = std::ceil((rect.y + rect.height) * scale_) / scale_;
  d2d_context_->PushAxisAlignedClip(
      D2D1::RectF(left, top, std::max(left, right), std::max(top, bottom)),
      D2D1_ANTIALIAS_MODE_ALIASED);
  ++clip_depth_;
}

void Win32Renderer::pop_clip() {
  if (clip_depth_ > 0) {
    d2d_context_->PopAxisAlignedClip();
    --clip_depth_;
  }
}

namespace {
bool open_clipboard_with_retry(HWND hwnd) {
  for (int attempt = 0; attempt < 6; ++attempt) {
    if (OpenClipboard(hwnd)) return true;
    Sleep(5);
  }
  return false;
}
}  // namespace

std::string Win32Renderer::clipboard_text() {
  if (!open_clipboard_with_retry(hwnd_)) return {};
  HANDLE data = GetClipboardData(CF_UNICODETEXT);
  std::wstring wide;
  if (data) {
    const wchar_t* ptr = static_cast<const wchar_t*>(GlobalLock(data));
    if (ptr) {
      wide = ptr;
      GlobalUnlock(data);
    }
  }
  CloseClipboard();
  if (wide.empty()) return {};
  int length = WideCharToMultiByte(CP_UTF8, 0, wide.data(),
                                   static_cast<int>(wide.size()), nullptr, 0, nullptr, nullptr);
  if (length <= 0) return {};
  std::string utf8(length, '\0');
  WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()),
                      utf8.data(), length, nullptr, nullptr);
  return utf8;
}

void Win32Renderer::set_clipboard_text(const std::string& text) {
  if (!open_clipboard_with_retry(hwnd_)) return;
  EmptyClipboard();
  if (!text.empty()) {
    std::wstring wide = widen(text);
    SIZE_T bytes = (wide.size() + 1) * sizeof(wchar_t);
    HGLOBAL handle = GlobalAlloc(GMEM_MOVEABLE, bytes);
    if (handle) {
      void* dest = GlobalLock(handle);
      if (dest) {
        std::memcpy(dest, wide.c_str(), bytes);
        GlobalUnlock(handle);
        if (SetClipboardData(CF_UNICODETEXT, handle)) {
          CloseClipboard();
          return;
        }
      }
      GlobalFree(handle);
    }
  }
  CloseClipboard();
}

PnStatus Win32Renderer::end_frame() {
  while (clip_depth_ > 0) pop_clip();
  HRESULT hr = d2d_context_->EndDraw();
  if (hr == kRecreateTarget) {
    target_.Reset();
    canvas_.Reset();
    return PN_E_DEVICE_LOST;
  }
  if (FAILED(hr)) return hr;

  target_.Reset();
  ComPtr<IDXGISurface> back_surface;
  hr = swap_chain_->GetBuffer(0, IID_PPV_ARGS(back_surface.GetAddressOf()));
  if (FAILED(hr)) {
    d2d_context_->SetTarget(canvas_.Get());
    return hr;
  }
  D2D1_BITMAP_PROPERTIES1 back_props = D2D1::BitmapProperties1(
      D2D1_BITMAP_OPTIONS_TARGET | D2D1_BITMAP_OPTIONS_CANNOT_DRAW,
      D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED));
  hr = d2d_context_->CreateBitmapFromDxgiSurface(
      back_surface.Get(), &back_props, target_.GetAddressOf());
  if (FAILED(hr)) {
    d2d_context_->SetTarget(canvas_.Get());
    return hr;
  }
  d2d_context_->SetTarget(target_.Get());
  d2d_context_->SetDpi(96.0f * scale_, 96.0f * scale_);
  d2d_context_->SetTransform(D2D1::Matrix3x2F::Identity());
  d2d_context_->BeginDraw();
  d2d_context_->Clear(transparent_background_
                          ? D2D1::ColorF(0.0f, 0.0f, 0.0f, 0.0f)
                          : D2D1::ColorF(0.0f, 0.0f, 0.0f, 1.0f));
  D2D1_RECT_F dest = d2d_rect(Rect{0.0f, 0.0f, width_px_ / scale_, height_px_ / scale_});
  d2d_context_->DrawBitmap(canvas_.Get(), &dest, 1.0f,
                           D2D1_BITMAP_INTERPOLATION_MODE_NEAREST_NEIGHBOR, &dest);
  hr = d2d_context_->EndDraw();
  d2d_context_->SetTarget(canvas_.Get());
  target_.Reset();
  if (hr == kRecreateTarget) {
    canvas_.Reset();
    return PN_E_DEVICE_LOST;
  }
  if (FAILED(hr)) return hr;

  hr = swap_chain_->Present(0, 0);
  if (dcomp_device_) dcomp_device_->Commit();
  if (hr == DXGI_ERROR_DEVICE_REMOVED || hr == DXGI_ERROR_DEVICE_RESET) {
    return PN_E_DEVICE_LOST;
  }
  if (FAILED(hr)) return hr;
  trace_native("frame-presented");
  return PN_OK;
}

void Win32Renderer::request_redraw() {
  InvalidateRect(hwnd_, nullptr, FALSE);
}

void Win32Renderer::set_event_callback(PnUiViewCallback callback, void* user_data) {
  (void)callback;
  (void)user_data;
}

PnStatus Win32Renderer::capture_png(const char* path_utf8) {
  const std::wstring path = widen(path_utf8 ? path_utf8 : "");
  if (!canvas_) return PN_E_INVALID_TRANSACTION;
  Microsoft::WRL::ComPtr<IDXGISurface> canvas_surface;
  HRESULT hr = canvas_->GetSurface(canvas_surface.GetAddressOf());
  if (FAILED(hr) || !canvas_surface) {
    return FAILED(hr) ? static_cast<PnStatus>(hr) : PN_E_INVALID_TRANSACTION;
  }
  Microsoft::WRL::ComPtr<ID3D11Texture2D> backbuffer;
  hr = canvas_surface->QueryInterface(IID_PPV_ARGS(backbuffer.GetAddressOf()));
  if (FAILED(hr)) return static_cast<PnStatus>(hr);

  D3D11_TEXTURE2D_DESC desc{};
  backbuffer->GetDesc(&desc);
  desc.Usage = D3D11_USAGE_STAGING;
  desc.BindFlags = 0;
  desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  desc.MiscFlags = 0;

  Microsoft::WRL::ComPtr<ID3D11Texture2D> staging;
  hr = d3d_device_->CreateTexture2D(&desc, nullptr, staging.GetAddressOf());
  if (FAILED(hr)) return hr;
  d3d_context_->CopyResource(staging.Get(), backbuffer.Get());

  D3D11_MAPPED_SUBRESOURCE mapped{};
  hr = d3d_context_->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &mapped);
  if (FAILED(hr)) return hr;

  std::vector<uint8_t> png = encode_png_bgrx(
      static_cast<const uint8_t*>(mapped.pData), desc.Width, desc.Height,
      static_cast<uint32_t>(mapped.RowPitch));
  d3d_context_->Unmap(staging.Get(), 0);

  FILE* file = nullptr;
  if (_wfopen_s(&file, path.c_str(), L"wb") != 0 || !file) return -20;
  return write_png_file(file, png) ? PN_OK : -21;
}

}  // namespace pywing::ui
