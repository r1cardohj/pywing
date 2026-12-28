#include "win32_renderer.h"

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

Win32Renderer::Win32Renderer(HWND hwnd) : hwnd_(hwnd) {}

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
  desc.BufferCount = 2;
  desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL;
  desc.Scaling = DXGI_SCALING_STRETCH;
  hr = factory->CreateSwapChainForHwnd(d3d_device_.Get(), hwnd_, &desc, nullptr, nullptr,
                                       swap_chain_.GetAddressOf());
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
  PnStatus target_status = resize(width_px, height_px, scale);
  trace_native("d3d-initialize-complete");
  return target_status;
}

PnStatus Win32Renderer::create_target() {
  target_.Reset();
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
  d2d_context_->SetTarget(target_.Get());
  d2d_context_->SetDpi(96.0f * scale_, 96.0f * scale_);
  return PN_OK;
}

PnStatus Win32Renderer::resize(uint32_t width_px, uint32_t height_px, float scale) {
  trace_native("renderer-resize-begin");
  width_px_ = std::max(1u, width_px);
  height_px_ = std::max(1u, height_px);
  scale_ = scale > 0 ? scale : 1.0f;
  target_.Reset();
  d2d_context_->SetTarget(nullptr);
  HRESULT hr = swap_chain_->ResizeBuffers(0, width_px_, height_px_, DXGI_FORMAT_UNKNOWN, 0);
  if (FAILED(hr)) return hr;
  PnStatus status = create_target();
  trace_native("renderer-resize-complete");
  return status;
}

IDWriteTextFormat* Win32Renderer::text_format(float font_size) {
  int key = static_cast<int>(std::round(std::clamp(font_size, 1.0f, 512.0f) * 10));
  auto it = formats_.find(key);
  if (it != formats_.end()) return it->second.Get();
  ComPtr<IDWriteTextFormat> format;
  HRESULT hr = dwrite_factory_->CreateTextFormat(
      L"Segoe UI", nullptr, DWRITE_FONT_WEIGHT_NORMAL, DWRITE_FONT_STYLE_NORMAL,
      DWRITE_FONT_STRETCH_NORMAL, key / 10.0f, L"en-us", format.GetAddressOf());
  if (FAILED(hr)) return nullptr;
  format->SetWordWrapping(DWRITE_WORD_WRAPPING_NO_WRAP);
  auto [inserted, ok] = formats_.emplace(key, format);
  return inserted->second.Get();
}

Size Win32Renderer::measure_text(const std::string& text, float font_size,
                                 float max_width) {
  IDWriteTextFormat* format = text_format(font_size);
  if (!format) return Size{0, font_size * 1.2f};
  std::wstring wide = widen(text);
  ComPtr<IDWriteTextLayout> layout;
  HRESULT hr = dwrite_factory_->CreateTextLayout(
      wide.data(), static_cast<UINT32>(wide.size()), format,
      std::max(1.0f, max_width), 4096.0f, layout.GetAddressOf());
  if (FAILED(hr)) return Size{0, font_size * 1.2f};
  DWRITE_TEXT_METRICS metrics{};
  if (FAILED(layout->GetMetrics(&metrics))) return Size{0, font_size * 1.2f};
  return Size{metrics.widthIncludingTrailingWhitespace, std::max(metrics.height, font_size)};
}

void Win32Renderer::set_brush(const Color& color) {
  brush_->SetColor(d2d_color(color));
}

PnStatus Win32Renderer::begin_frame() {
  if (!target_) {
    PnStatus status = create_target();
    if (status < 0) return status;
  }
  d2d_context_->SetTarget(target_.Get());
  d2d_context_->SetDpi(96.0f * scale_, 96.0f * scale_);
  d2d_context_->SetTransform(D2D1::Matrix3x2F::Identity());
  d2d_context_->BeginDraw();
  return PN_OK;
}

void Win32Renderer::clear(const Color& color) {
  d2d_context_->Clear(d2d_color(color));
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

void Win32Renderer::draw_text(const std::string& text, const Rect& rect,
                              float font_size, const Color& color, bool centered) {
  if (rect.width <= 0 || rect.height <= 0) return;
  IDWriteTextFormat* format = text_format(font_size);
  if (!format) return;
  format->SetTextAlignment(centered ? DWRITE_TEXT_ALIGNMENT_CENTER
                                    : DWRITE_TEXT_ALIGNMENT_LEADING);
  format->SetParagraphAlignment(centered ? DWRITE_PARAGRAPH_ALIGNMENT_CENTER
                                         : DWRITE_PARAGRAPH_ALIGNMENT_NEAR);
  std::wstring wide = widen(text);
  ComPtr<IDWriteTextLayout> layout;
  HRESULT hr = dwrite_factory_->CreateTextLayout(
      wide.data(), static_cast<UINT32>(wide.size()), format, rect.width, rect.height,
      layout.GetAddressOf());
  if (FAILED(hr)) return;
  set_brush(color);
  d2d_context_->DrawTextLayout(D2D1::Point2F(rect.x, rect.y), layout.Get(), brush_.Get(),
                               D2D1_DRAW_TEXT_OPTIONS_CLIP);
}

PnStatus Win32Renderer::end_frame() {
  HRESULT hr = d2d_context_->EndDraw();
  if (hr == kRecreateTarget) {
    target_.Reset();
    return PN_E_DEVICE_LOST;
  }
  if (FAILED(hr)) return hr;
  hr = swap_chain_->Present(1, 0);
  if (hr == DXGI_ERROR_DEVICE_REMOVED || hr == DXGI_ERROR_DEVICE_RESET) {
    return PN_E_DEVICE_LOST;
  }
  if (FAILED(hr)) return hr;
  trace_native("frame-presented");
  return PN_OK;
}

namespace {

uint32_t crc32(const uint8_t* data, size_t size) {
  uint32_t crc = 0xFFFFFFFFu;
  for (size_t index = 0; index < size; ++index) {
    crc ^= data[index];
    for (int bit = 0; bit < 8; ++bit) {
      crc = (crc & 1) ? (crc >> 1) ^ 0xEDB88320u : (crc >> 1);
    }
  }
  return ~crc;
}

void append_u32_be(std::vector<uint8_t>& out, uint32_t value) {
  out.push_back(static_cast<uint8_t>((value >> 24) & 0xFF));
  out.push_back(static_cast<uint8_t>((value >> 16) & 0xFF));
  out.push_back(static_cast<uint8_t>((value >> 8) & 0xFF));
  out.push_back(static_cast<uint8_t>(value & 0xFF));
}

void append_chunk(std::vector<uint8_t>& out, const char type[4],
                  const std::vector<uint8_t>& data) {
  append_u32_be(out, static_cast<uint32_t>(data.size()));
  size_t crc_start = out.size();
  out.insert(out.end(), type, type + 4);
  out.insert(out.end(), data.begin(), data.end());
  append_u32_be(out, crc32(out.data() + crc_start, data.size() + 4));
}

}  // namespace

PnStatus Win32Renderer::capture_png(const std::wstring& path) {
  Microsoft::WRL::ComPtr<ID3D11Texture2D> backbuffer;
  HRESULT hr = swap_chain_->GetBuffer(0, IID_PPV_ARGS(backbuffer.GetAddressOf()));
  if (FAILED(hr)) return hr;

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

  std::vector<uint8_t> raw;
  raw.reserve(static_cast<size_t>(desc.Height) * (1 + desc.Width * 3));
  for (uint32_t y = 0; y < desc.Height; ++y) {
    const uint8_t* row = static_cast<const uint8_t*>(mapped.pData) + y * mapped.RowPitch;
    raw.push_back(0);
    for (uint32_t x = 0; x < desc.Width; ++x) {
      raw.push_back(row[x * 4 + 2]);
      raw.push_back(row[x * 4 + 1]);
      raw.push_back(row[x * 4]);
    }
  }
  d3d_context_->Unmap(staging.Get(), 0);

  std::vector<uint8_t> zlib;
  zlib.reserve(raw.size() + raw.size() / 65535 * 5 + 16);
  zlib.push_back(0x78);
  zlib.push_back(0x01);
  size_t offset = 0;
  while (offset < raw.size() || offset == 0) {
    size_t length = std::min<size_t>(65535, raw.size() - offset);
    bool last = offset + length >= raw.size();
    zlib.push_back(last ? 1 : 0);
    zlib.push_back(static_cast<uint8_t>(length & 0xFF));
    zlib.push_back(static_cast<uint8_t>((length >> 8) & 0xFF));
    uint16_t inverse = static_cast<uint16_t>(~length);
    zlib.push_back(static_cast<uint8_t>(inverse & 0xFF));
    zlib.push_back(static_cast<uint8_t>((inverse >> 8) & 0xFF));
    zlib.insert(zlib.end(), raw.begin() + offset, raw.begin() + offset + length);
    offset += length;
    if (last) break;
  }
  uint32_t a = 1;
  uint32_t b = 0;
  for (uint8_t byte : raw) {
    a = (a + byte) % 65521;
    b = (b + a) % 65521;
  }
  append_u32_be(zlib, (b << 16) | a);

  std::vector<uint8_t> png{0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A};
  std::vector<uint8_t> ihdr;
  append_u32_be(ihdr, desc.Width);
  append_u32_be(ihdr, desc.Height);
  ihdr.insert(ihdr.end(), {8, 2, 0, 0, 0});
  append_chunk(png, "IHDR", ihdr);
  append_chunk(png, "IDAT", zlib);
  append_chunk(png, "IEND", {});

  FILE* file = nullptr;
  if (_wfopen_s(&file, path.c_str(), L"wb") != 0 || !file) return -20;
  size_t written = fwrite(png.data(), 1, png.size(), file);
  int close_result = fclose(file);
  return written == png.size() && close_result == 0 ? PN_OK : -21;
}

}  // namespace pywing::ui
