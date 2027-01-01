#import <AppKit/AppKit.h>
#import <CoreText/CoreText.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include "metal_renderer.h"

#include "png_writer.h"
#include "text_layout_utils.h"
#include "view_events.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <sys/stat.h>
#include <unordered_map>
#include <vector>

using pywing::ui::Engine;
using pywing::ui::ViewEvent;
using pywing::ui::ViewEventSink;
using pywing::ui::ViewEventType;

namespace {

const char* kShaderSource = R"MSL(
#include <metal_stdlib>
using namespace metal;

struct RectUniform {
  float4 rect;
  float4 color;
  float2 viewport;
  float radius;
  float aa;
};

struct RectOut {
  float4 position [[position]];
  float2 point;
};

vertex RectOut rect_vertex(uint vid [[vertex_id]],
                           constant RectUniform& u [[buffer(0)]]) {
  const float2 offsets[6] = {{0, 0}, {1, 0}, {0, 1}, {0, 1}, {1, 0}, {1, 1}};
  float2 p = u.rect.xy + offsets[vid] * u.rect.zw;
  RectOut out;
  out.position = float4(p.x / u.viewport.x * 2 - 1, 1 - p.y / u.viewport.y * 2, 0, 1);
  out.point = p;
  return out;
}

fragment float4 rect_fragment(RectOut in [[stage_in]],
                              constant RectUniform& u [[buffer(0)]]) {
  float2 half_size = u.rect.zw * 0.5;
  float r = min(u.radius, min(half_size.x, half_size.y));
  float2 q = abs(in.point - (u.rect.xy + half_size)) - (half_size - float2(r, r));
  float d = length(max(q, float2(0, 0))) + min(max(q.x, q.y), 0.0) - r;
  float coverage = clamp(0.5 - d / u.aa, 0.0, 1.0);
  float a = u.color.a * coverage;
  return float4(u.color.rgb * a, a);
}

struct TextUniform {
  float4 rect;
  float4 color;
  float2 viewport;
};

struct TextOut {
  float4 position [[position]];
  float2 uv;
};

vertex TextOut text_vertex(uint vid [[vertex_id]],
                           constant TextUniform& u [[buffer(0)]]) {
  const float2 offsets[6] = {{0, 0}, {1, 0}, {0, 1}, {0, 1}, {1, 0}, {1, 1}};
  float2 offset = offsets[vid];
  float2 p = u.rect.xy + offset * u.rect.zw;
  TextOut out;
  out.position = float4(p.x / u.viewport.x * 2 - 1, 1 - p.y / u.viewport.y * 2, 0, 1);
  out.uv = offset;
  return out;
}

fragment float4 text_fragment(TextOut in [[stage_in]],
                              constant TextUniform& u [[buffer(0)]],
                              texture2d<float> tex [[texture(0)]]) {
  constexpr sampler s(filter::linear);
  float a = tex.sample(s, in.uv).a * u.color.a;
  return float4(u.color.rgb * a, a);
}

fragment float4 span_text_fragment(TextOut in [[stage_in]],
                                   constant TextUniform& u [[buffer(0)]],
                                   texture2d<float> tex [[texture(0)]]) {
  constexpr sampler s(filter::linear);
  return tex.sample(s, in.uv) * u.color.a;
}

struct ImageUniform {
  float4 rect;
  float4 color;
  float4 viewport;  // vw, vh, radius, aa
  float4 uv_rect;   // u0, v0, u_span, v_span
};

fragment float4 image_fragment(RectOut in [[stage_in]],
                               constant ImageUniform& u [[buffer(0)]],
                               texture2d<float> tex [[texture(0)]]) {
  constexpr sampler s(filter::linear, address::clamp_to_edge);
  float2 tuv = (in.point - u.rect.xy) / max(u.rect.zw, float2(0.0001));
  float2 uv = u.uv_rect.xy + tuv * u.uv_rect.zw;
  float4 sampled = tex.sample(s, uv);
  float coverage = 1.0;
  float2 half_size = u.rect.zw * 0.5;
  float r = min(max(u.viewport.z, 0.0), min(half_size.x, half_size.y));
  if (r > 0.0) {
    float2 q = abs(in.point - (u.rect.xy + half_size)) - (half_size - float2(r, r));
    float d = length(max(q, float2(0, 0))) + min(max(q.x, q.y), 0.0) - r;
    coverage = clamp(0.5 - d / max(u.viewport.w, 0.0001), 0.0, 1.0);
  }
  return sampled * (u.color.a * coverage);
}

struct ShapeUniform {
  float4 rect;
  float4 color;
  float2 viewport;
  float radius;
  float aa;
  float stroke_width;
  uint shape_kind;
  float2 p0;
  float2 p1;
  float pad0;
  float pad1;
};

vertex RectOut shape_vertex(uint vid [[vertex_id]],
                            constant ShapeUniform& u [[buffer(0)]]) {
  const float2 offsets[6] = {{0, 0}, {1, 0}, {0, 1}, {0, 1}, {1, 0}, {1, 1}};
  float2 p = u.rect.xy + offsets[vid] * u.rect.zw;
  RectOut out;
  out.position = float4(p.x / u.viewport.x * 2 - 1, 1 - p.y / u.viewport.y * 2, 0, 1);
  out.point = p;
  return out;
}

fragment float4 shape_fragment(RectOut in [[stage_in]],
                               constant ShapeUniform& u [[buffer(0)]]) {
  float d = 0.0;
  if (u.shape_kind == 2) {
    float2 pa = in.point - u.p0;
    float2 ba = u.p1 - u.p0;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 0.00001), 0.0, 1.0);
    d = length(pa - ba * h) - u.stroke_width * 0.5;
  } else if (u.shape_kind == 1) {
    float2 center = u.rect.xy + u.rect.zw * 0.5;
    float2 radii = max(u.rect.zw * 0.5, float2(0.5, 0.5));
    d = (length((in.point - center) / radii) - 1.0) * min(radii.x, radii.y);
    if (u.stroke_width > 0.0) {
      d = abs(d + u.stroke_width * 0.5) - u.stroke_width * 0.5;
    }
  } else {
    float2 half_size = u.rect.zw * 0.5;
    float r = min(u.radius, min(half_size.x, half_size.y));
    float2 q = abs(in.point - (u.rect.xy + half_size)) - (half_size - float2(r, r));
    d = length(max(q, float2(0, 0))) + min(max(q.x, q.y), 0.0) - r;
    if (u.stroke_width > 0.0) {
      d = abs(d + u.stroke_width * 0.5) - u.stroke_width * 0.5;
    }
  }
  float coverage = clamp(0.5 - d / u.aa, 0.0, 1.0);
  float a = u.color.a * coverage;
  return float4(u.color.rgb * a, a);
}
)MSL";

struct MetalTextLine {
  size_t byte_start = 0;
  size_t byte_end = 0;
  size_t u16_start = 0;
  size_t u16_count = 0;
  float y = 0;
  float width = 0;
  float height = 0;
  float baseline = 0;
  float ascent = 0;
  float caret_height = 0;
  CTLineRef line = nullptr;
  CFAttributedStringRef attr = nullptr;
  bool truncated = false;
};

struct MetalTextLayout {
  size_t id = 0;
  pywing::ui::TextOptions options;
  float layout_width = 0;
  pywing::ui::Size size;
  size_t byte_limit = 0;
  bool has_colored_spans = false;
  struct SpanColorRange {
    size_t u16_start = 0;
    size_t u16_end = 0;
    pywing::ui::Color color;
  };
  std::vector<SpanColorRange> span_colors;
  std::vector<MetalTextLine> lines;
  ~MetalTextLayout() {
    for (auto& item : lines) {
      if (item.line) CFRelease(item.line);
      if (item.attr) CFRelease(item.attr);
    }
  }
};

struct ShapeUniform {
  float rect[4];
  float color[4];
  float viewport[2];
  float radius;
  float aa;
  float stroke_width;
  uint32_t shape_kind;
  float p0[2];
  float p1[2];
  float pad0;
  float pad1;
};
static_assert(sizeof(ShapeUniform) == 80, "ShapeUniform size mismatch");

bool same_text_span(const pywing::ui::TextSpan& a,
                    const pywing::ui::TextSpan& b) {
  return a.start_byte == b.start_byte && a.end_byte == b.end_byte &&
         a.font_size == b.font_size && a.font_weight == b.font_weight &&
         a.font_family == b.font_family && a.has_color == b.has_color &&
         (!a.has_color || (a.color.r == b.color.r && a.color.g == b.color.g &&
                           a.color.b == b.color.b && a.color.a == b.color.a));
}

struct FontKey {
  int size_px_key = 0;
  uint32_t weight = 400;
  std::string family;
  bool operator==(const FontKey& other) const {
    return size_px_key == other.size_px_key && weight == other.weight &&
           family == other.family;
  }
};

struct FontKeyHash {
  size_t operator()(const FontKey& key) const {
    size_t hash = std::hash<int>()(key.size_px_key);
    hash ^= std::hash<uint32_t>()(key.weight) + 0x9e3779b9 + (hash << 6) + (hash >> 2);
    hash ^= std::hash<std::string>()(key.family) + 0x9e3779b9 + (hash << 6) + (hash >> 2);
    return hash;
  }
};

struct MetalLayoutKey {
  std::string text;
  int font_px_key = 0;
  int line_height_key = 0;
  int width_key = 0;
  uint32_t align = 0;
  bool wrap = false;
  bool ellipsis = false;
  uint32_t max_lines = 0;
  uint32_t font_weight = 400;
  std::string font_family;
  std::vector<pywing::ui::TextSpan> spans;
  bool operator==(const MetalLayoutKey& other) const {
    if (text != other.text || font_px_key != other.font_px_key ||
        line_height_key != other.line_height_key ||
        width_key != other.width_key || align != other.align ||
        wrap != other.wrap || ellipsis != other.ellipsis ||
        max_lines != other.max_lines || font_weight != other.font_weight ||
        font_family != other.font_family ||
        spans.size() != other.spans.size()) {
      return false;
    }
    for (size_t i = 0; i < spans.size(); ++i) {
      if (!same_text_span(spans[i], other.spans[i])) return false;
    }
    return true;
  }
};

struct MetalLayoutKeyHash {
  size_t operator()(const MetalLayoutKey& key) const {
    size_t hash = std::hash<std::string>()(key.text);
    auto combine = [&](size_t value) {
      hash ^= value + 0x9e3779b9 + (hash << 6) + (hash >> 2);
    };
    combine(std::hash<int>()(key.font_px_key));
    combine(std::hash<int>()(key.line_height_key));
    combine(std::hash<int>()(key.width_key));
    combine(std::hash<uint32_t>()(key.align));
    combine(std::hash<int>()(static_cast<int>(key.wrap)));
    combine(std::hash<int>()(static_cast<int>(key.ellipsis)));
    combine(std::hash<uint32_t>()(key.max_lines));
    combine(std::hash<uint32_t>()(key.font_weight));
    combine(std::hash<std::string>()(key.font_family));
    for (const auto& span : key.spans) {
      combine(std::hash<size_t>()(span.start_byte));
      combine(std::hash<size_t>()(span.end_byte));
      combine(std::hash<float>()(span.font_size));
      combine(std::hash<uint32_t>()(span.font_weight));
      combine(std::hash<std::string>()(span.font_family));
      combine(std::hash<int>()(span.has_color ? 1 : 0));
      if (span.has_color) {
        combine(std::hash<float>()(span.color.r));
        combine(std::hash<float>()(span.color.g));
        combine(std::hash<float>()(span.color.b));
        combine(std::hash<float>()(span.color.a));
      }
    }
    return hash;
  }
};

struct LineTextureKey {
  size_t layout_id = 0;
  size_t line_index = 0;
  uint32_t base_color_key = 0;
  bool operator==(const LineTextureKey& other) const {
    return layout_id == other.layout_id && line_index == other.line_index &&
           base_color_key == other.base_color_key;
  }
};

struct LineTextureKeyHash {
  size_t operator()(const LineTextureKey& key) const {
    size_t hash = key.layout_id ^ (std::hash<size_t>()(key.line_index) * 0x9e3779b97f4a7c15ULL);
    return hash ^ (std::hash<uint32_t>()(key.base_color_key) * 0x517cc1b727220a95ULL);
  }
};

struct DrawOp {
  enum Kind { kRect, kText, kTextLayout, kShape, kImage } kind = kRect;
  pywing::ui::Rect rect;
  pywing::ui::Color color;
  pywing::ui::Rect clip;
  bool has_clip = false;
  float radius = 0;
  float font_size = 0;
  bool centered = false;
  std::string text;
  float stroke_width = 0;
  uint32_t shape_kind = 0;
  float p0x = 0, p0y = 0, p1x = 0, p1y = 0;
  float opacity = 1.0f;
  float uv[4] = {0, 0, 1, 1};
  __strong id<MTLTexture> texture = nil;
  std::shared_ptr<const MetalTextLayout> layout;
};

struct ImageUniform {
  float rect[4];
  float color[4];
  float viewport[4];
  float uv_rect[4];
};
static_assert(sizeof(ImageUniform) == 64, "ImageUniform size mismatch");

struct RectUniform {
  float rect[4];
  float color[4];
  float viewport[2];
  float radius;
  float aa;
};

struct TextUniform {
  float rect[4];
  float color[4];
  float viewport[2];
};

struct TextKey {
  std::string text;
  int size_key = 0;
  bool operator==(const TextKey& other) const {
    return size_key == other.size_key && text == other.text;
  }
};

struct TextKeyHash {
  size_t operator()(const TextKey& key) const {
    size_t hash = std::hash<std::string>()(key.text);
    return hash ^ (std::hash<int>()(key.size_key) + 0x9e3779b9 + (hash << 6) + (hash >> 2));
  }
};

struct TextMetrics {
  float width = 0;
  float height = 0;
};

struct TextTexture {
  __strong id<MTLTexture> texture = nil;
  float logical_width = 0;
  float logical_height = 0;
  float baseline_from_top = 0;
  float pad_x = 0;
};

size_t utf16_prefix_codepoints(NSString* text, NSUInteger length) {
  NSUInteger end = std::min(length, text.length);
  size_t count = 0;
  for (NSUInteger index = 0; index < end; ++index) {
    unichar unit = [text characterAtIndex:index];
    if (unit >= 0xD800 && unit <= 0xDBFF && index + 1 < end) {
      unichar low = [text characterAtIndex:index + 1];
      if (low >= 0xDC00 && low <= 0xDFFF) ++index;
    }
    ++count;
  }
  return count;
}

uint32_t modifier_flags(NSEventModifierFlags flags) {
  uint32_t modifiers = 0;
  if (flags & NSEventModifierFlagShift) modifiers |= 1;
  if (flags & (NSEventModifierFlagControl | NSEventModifierFlagCommand)) modifiers |= 2;
  if (flags & NSEventModifierFlagOption) modifiers |= 4;
  return modifiers;
}

uint32_t key_for_code(unsigned short key_code) {
  switch (key_code) {
    case 0x33: return 8;    // backspace
    case 0x75: return 46;   // forward delete
    case 0x24:
    case 0x4C: return 13;   // return / keypad enter
    case 0x30: return 9;    // tab
    case 0x35: return 27;   // escape
    case 0x31: return 32;   // space
    case 0x7B: return 37;
    case 0x7C: return 39;
    case 0x7D: return 40;
    case 0x7E: return 38;
    case 0x73: return 36;   // home
    case 0x77: return 35;   // end
    case 0x74: return 33;   // page up
    case 0x79: return 34;   // page down
    case 0x7A: return 112;  // F1
    case 0x78: return 113;  // F2
    case 0x63: return 114;  // F3
    case 0x76: return 115;  // F4
    case 0x60: return 116;  // F5
    case 0x61: return 117;  // F6
    case 0x62: return 118;  // F7
    case 0x64: return 119;  // F8
    case 0x65: return 120;  // F9
    case 0x6D: return 121;  // F10
    case 0x67: return 122;  // F11
    case 0x6F: return 123;  // F12
    default: break;
  }
  return 0;
}

uint32_t key_for_event(NSEvent* event) {
  uint32_t mapped = key_for_code(event.keyCode);
  if (mapped) return mapped;
  NSString* characters = [event.charactersIgnoringModifiers uppercaseString];
  if (characters.length != 1) return 0;
  unichar unit = [characters characterAtIndex:0];
  if ((unit >= 'A' && unit <= 'Z') || (unit >= '0' && unit <= '9')) return unit;
  if (unit >= 32 && unit < 127) return unit;
  return 0;
}

uint32_t key_for_selector(SEL selector) {
  if (selector == @selector(deleteBackward:)) return 8;
  if (selector == @selector(deleteForward:)) return 46;
  if (selector == @selector(insertNewline:)) return 13;
  if (selector == @selector(insertTab:)) return 9;
  if (selector == @selector(insertBacktab:)) return 9;
  if (selector == @selector(cancelOperation:)) return 27;
  if (selector == @selector(moveLeft:) || selector == @selector(moveLeftAndModifySelection:)) return 37;
  if (selector == @selector(moveRight:) || selector == @selector(moveRightAndModifySelection:)) return 39;
  if (selector == @selector(moveUp:) || selector == @selector(moveUpAndModifySelection:)) return 38;
  if (selector == @selector(moveDown:) || selector == @selector(moveDownAndModifySelection:)) return 40;
  if (selector == @selector(moveToBeginningOfDocument:) ||
      selector == @selector(moveToBeginningOfLine:) ||
      selector == @selector(moveToLeftEndOfLine:)) return 36;
  if (selector == @selector(moveToEndOfDocument:) || selector == @selector(moveToEndOfLine:) ||
      selector == @selector(moveToRightEndOfLine:)) return 35;
  if (selector == @selector(pageUp:) || selector == @selector(scrollPageUp:)) return 33;
  if (selector == @selector(pageDown:) || selector == @selector(scrollPageDown:)) return 34;
  return 0;
}

}  // namespace

@interface PnUiMetalView : NSView <NSTextInputClient> {
  ViewEventSink _sink;
  Engine* _engine;
  uint32_t _last_width_px;
  uint32_t _last_height_px;
  BOOL _syncing_drawable_size;
  float _last_scale;
  uint32_t _last_key;
  uint32_t _last_modifiers;
  NSUInteger _marked_length;
  BOOL _has_marked_text;
  BOOL _redraw_scheduled;
  NSRange _selected_range;
  NSRange _marked_range;
  __strong NSString* _marked_text;
  NSUInteger _text_length;
  BOOL _client_callback_in_event;
}

- (void)setSink:(const ViewEventSink&)sink;
- (void)setEngine:(Engine*)engine;
- (void)clearInputState;
- (void)syncDrawableSize;
- (void)scheduleRedraw;

@end

@implementation PnUiMetalView

- (instancetype)initWithFrame:(NSRect)frame {
  self = [super initWithFrame:frame];
  if (self) {
    self.wantsLayer = YES;
    _engine = nullptr;
    _last_scale = 1;
    _selected_range = NSMakeRange(0, 0);
    _marked_range = NSMakeRange(NSNotFound, 0);
    _marked_text = @"";
  }
  return self;
}

- (CALayer*)makeBackingLayer {
  return [CAMetalLayer layer];
}

- (BOOL)isFlipped {
  return YES;
}

- (BOOL)acceptsFirstResponder {
  return YES;
}

- (BOOL)acceptsFirstMouse:(NSEvent*)event {
  (void)event;
  return YES;
}

- (void)setSink:(const ViewEventSink&)sink {
  _sink = sink;
}

- (void)setEngine:(Engine*)engine {
  _engine = engine;
}


- (void)clearInputState {
  _sink = nullptr;
  _engine = nullptr;
}

- (void)emit:(const ViewEvent&)event {
  if (_sink) _sink(event);
}

- (void)syncDrawableSize {
  if (_syncing_drawable_size) return;
  CAMetalLayer* layer = (CAMetalLayer*)self.layer;
  if (!layer) return;
  NSRect backing = [self convertRectToBacking:self.bounds];
  CGFloat scale = self.window ? self.window.backingScaleFactor : 1.0;
  if (scale <= 0) scale = 1.0;
  uint32_t width = static_cast<uint32_t>(std::max<CGFloat>(1, std::lround(backing.size.width)));
  uint32_t height = static_cast<uint32_t>(std::max<CGFloat>(1, std::lround(backing.size.height)));
  if (width == _last_width_px && height == _last_height_px && scale == _last_scale) return;
  _syncing_drawable_size = YES;
  _last_width_px = width;
  _last_height_px = height;
  _last_scale = static_cast<float>(scale);
  layer.drawableSize = backing.size;
  layer.contentsScale = scale;
  ViewEvent event;
  event.type = ViewEventType::kResize;
  event.x = static_cast<float>(width);
  event.y = static_cast<float>(height);
  event.w = static_cast<float>(scale);
  [self emit:event];
  _syncing_drawable_size = NO;
}

- (void)setFrameSize:(NSSize)size {
  [super setFrameSize:size];
  [self syncDrawableSize];
}

- (void)viewDidChangeBackingProperties {
  [super viewDidChangeBackingProperties];
  [self syncDrawableSize];
}

- (BOOL)wantsUpdateLayer {
  return YES;
}

- (void)updateLayer {
  ViewEvent event;
  event.type = ViewEventType::kDraw;
  [self emit:event];
}

- (void)drawRect:(NSRect)dirtyRect {
  (void)dirtyRect;
  ViewEvent event;
  event.type = ViewEventType::kDraw;
  [self emit:event];
}

- (void)scheduleRedraw {
  if (_redraw_scheduled) return;
  _redraw_scheduled = YES;
  __weak PnUiMetalView* weak_self = self;
  dispatch_async(dispatch_get_main_queue(), ^{
    PnUiMetalView* strong_self = weak_self;
    if (!strong_self) return;
    strong_self->_redraw_scheduled = NO;
    ViewEvent event;
    event.type = ViewEventType::kDraw;
    [strong_self emit:event];
  });
}

- (NSPoint)logicalPoint:(NSEvent*)event {
  return [self convertPoint:event.locationInWindow fromView:nil];
}

- (void)mouseDown:(NSEvent*)event {
  [self.window makeFirstResponder:self];
  NSPoint point = [self logicalPoint:event];
  ViewEvent input;
  input.type = ViewEventType::kPointerDown;
  input.x = point.x;
  input.y = point.y;
  input.key = 1;
  [self emit:input];
}

- (void)mouseUp:(NSEvent*)event {
  NSPoint point = [self logicalPoint:event];
  ViewEvent input;
  input.type = ViewEventType::kPointerUp;
  input.x = point.x;
  input.y = point.y;
  input.key = 1;
  [self emit:input];
}

- (void)sendPointerMove:(NSEvent*)event {
  NSPoint point = [self logicalPoint:event];
  ViewEvent input;
  input.type = ViewEventType::kPointerMove;
  input.x = point.x;
  input.y = point.y;
  [self emit:input];
}

- (void)mouseMoved:(NSEvent*)event {
  [self sendPointerMove:event];
}

- (void)mouseDragged:(NSEvent*)event {
  [self sendPointerMove:event];
}

- (void)scrollWheel:(NSEvent*)event {
  NSPoint point = [self logicalPoint:event];
  // Trackpad deltas are already in points; line-based mouse deltas need scaling.
  // Negative scrollingDelta means content moves up (offset increases), matching
  // NSScrollView's scroll offset convention.
  float factor = event.hasPreciseScrollingDeltas ? 1.0f : 16.0f;
  ViewEvent input;
  input.type = ViewEventType::kWheel;
  input.x = point.x;
  input.y = point.y;
  input.w = static_cast<float>(-event.scrollingDeltaX) * factor;
  input.h = static_cast<float>(-event.scrollingDeltaY) * factor;
  input.modifiers = modifier_flags(event.modifierFlags);
  [self emit:input];
}

- (void)keyDown:(NSEvent*)event {
  _client_callback_in_event = NO;
  BOOL handled = [[self inputContext] handleEvent:event];
  BOOL is_command_key = (event.modifierFlags & (NSEventModifierFlagCommand | NSEventModifierFlagControl)) != 0;
  if (_client_callback_in_event || (handled && !is_command_key)) return;
  uint32_t key = key_for_event(event);
  uint32_t modifiers = modifier_flags(event.modifierFlags);
  _last_key = key;
  _last_modifiers = modifiers;
  if (key) {
    ViewEvent key_event;
    key_event.type = ViewEventType::kKeyDown;
    key_event.key = key;
    key_event.modifiers = modifiers;
    [self emit:key_event];
  }
  if ((modifiers & 2) == 0) {
    NSString* characters = event.characters;
    NSUInteger length = characters.length;
    if (length > 0 && key != 9 && key != 13 && key != 27 && key != 46) {
      std::string text;
      for (NSUInteger index = 0; index < length; ++index) {
        unichar unit = [characters characterAtIndex:index];
        if (unit < 32 || unit == 127 || (unit >= 0xF700 && unit <= 0xF8FF)) continue;
        const char* utf8 = [[NSString stringWithCharacters:&unit length:1] UTF8String];
        if (utf8) text += utf8;
      }
      if (!text.empty()) {
        ViewEvent text_event;
        text_event.type = ViewEventType::kText;
        text_event.text = text;
        [self emit:text_event];
      }
    }
  }
}

- (void)keyUp:(NSEvent*)event {
  ViewEvent input;
  input.type = ViewEventType::kKeyUp;
  input.key = key_for_event(event);
  input.modifiers = modifier_flags(event.modifierFlags);
  [self emit:input];
}

- (void)sendCommandKey:(uint32_t)key modifiers:(uint32_t)modifiers {
  ViewEvent input;
  input.type = ViewEventType::kKeyDown;
  input.key = key;
  input.modifiers = modifiers;
  [self emit:input];
}

- (void)selectAll:(id)sender {
  (void)sender;
  [self sendCommandKey:'A' modifiers:2];  // engine kModCtrl
}

- (void)copy:(id)sender {
  (void)sender;
  [self sendCommandKey:'C' modifiers:2];
}

- (void)cut:(id)sender {
  (void)sender;
  [self sendCommandKey:'X' modifiers:2];
}

- (void)paste:(id)sender {
  (void)sender;
  [self sendCommandKey:'V' modifiers:2];
}

- (void)undo:(id)sender {
  (void)sender;
  [self sendCommandKey:'Z' modifiers:2];
}

- (void)redo:(id)sender {
  (void)sender;
  [self sendCommandKey:'Z' modifiers:2 | 1];  // kModCtrl | kModShift
}

- (void)doCommandBySelector:(SEL)selector {
  uint32_t key = key_for_selector(selector);
  if (!key) return;
  uint32_t modifiers = _last_modifiers;
  if (selector == @selector(insertBacktab:) ||
      selector == @selector(moveLeftAndModifySelection:) ||
      selector == @selector(moveRightAndModifySelection:)) {
    modifiers |= 1;
  }
  ViewEvent input;
  input.type = ViewEventType::kKeyDown;
  input.key = key;
  input.modifiers = modifiers;
  [self emit:input];
}

- (void)insertText:(id)string {
  [self insertText:string replacementRange:NSMakeRange(NSNotFound, 0)];
}

- (void)insertText:(id)string replacementRange:(NSRange)replacementRange {
  _client_callback_in_event = YES;
  NSString* text = [string isKindOfClass:[NSAttributedString class]] ? [string string] : string;
  if (!text) text = @"";
  NSUInteger removed = 0;
  NSUInteger insert_pos = _selected_range.location;
  if (replacementRange.location != NSNotFound) {
    insert_pos = replacementRange.location;
    removed = replacementRange.length;
  } else if (_has_marked_text) {
    insert_pos = _marked_range.location;
    removed = _marked_range.length;
  }
  if (insert_pos > _text_length) insert_pos = _text_length;
  if (insert_pos + removed > _text_length) removed = _text_length - insert_pos;
  _text_length = _text_length - removed + text.length;
  _has_marked_text = NO;
  _marked_length = 0;
  _marked_text = @"";
  _marked_range = NSMakeRange(NSNotFound, 0);
  _selected_range = NSMakeRange(insert_pos + text.length, 0);
  ViewEvent input;
  input.type = ViewEventType::kText;
  input.text = text.UTF8String ?: "";
  [self emit:input];
  [[self inputContext] invalidateCharacterCoordinates];
}

- (void)setMarkedText:(id)string
        selectedRange:(NSRange)selectedRange
     replacementRange:(NSRange)replacementRange {
  _client_callback_in_event = YES;
  NSString* text = [string isKindOfClass:[NSAttributedString class]] ? [string string] : string;
  if (!text) text = @"";
  NSUInteger base = _has_marked_text ? _marked_range.location : _selected_range.location;
  if (!_has_marked_text && replacementRange.location != NSNotFound) {
    base = replacementRange.location;
  }
  NSUInteger removed = _has_marked_text
                           ? _marked_range.length
                           : (replacementRange.location != NSNotFound ? replacementRange.length : 0);
  if (base > _text_length) base = _text_length;
  if (base + removed > _text_length) removed = _text_length - base;
  _text_length = _text_length - removed + text.length;
  _marked_length = text.length;
  _has_marked_text = _marked_length > 0;
  _marked_range = _has_marked_text ? NSMakeRange(base, _marked_length) : NSMakeRange(NSNotFound, 0);
  _marked_text = text;
  NSUInteger sel_offset = selectedRange.location == NSNotFound ? _marked_length : selectedRange.location;
  _selected_range = selectedRange.location == NSNotFound
                        ? NSMakeRange(base + _marked_length, 0)
                        : NSMakeRange(base + selectedRange.location, selectedRange.length);
  ViewEvent input;
  input.type = ViewEventType::kComposition;
  input.text = text.UTF8String ?: "";
  if (sel_offset > _marked_length) sel_offset = _marked_length;
  input.key = static_cast<uint32_t>(utf16_prefix_codepoints(text, sel_offset));
  [self emit:input];
  [[self inputContext] invalidateCharacterCoordinates];
}

- (void)unmarkText {
  _client_callback_in_event = YES;
  _has_marked_text = NO;
  _marked_length = 0;
  _marked_text = @"";
  _marked_range = NSMakeRange(NSNotFound, 0);
  ViewEvent input;
  input.type = ViewEventType::kComposition;
  input.text = "";
  [self emit:input];
}

- (BOOL)hasMarkedText {
  return _has_marked_text;
}

- (NSRange)markedRange {
  return _has_marked_text ? _marked_range : NSMakeRange(NSNotFound, 0);
}

- (NSRange)selectedRange {
  return _selected_range;
}

- (NSArray*)validAttributesForMarkedText {
  return @[
    NSMarkedClauseSegmentAttributeName,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSBackgroundColorAttributeName,
    NSUnderlineStyleAttributeName,
  ];
}

- (NSAttributedString*)attributedSubstringForProposedRange:(NSRange)range
                                               actualRange:(NSRangePointer)actualRange {
  if (_has_marked_text) {
    NSUInteger location = _marked_range.location;
    NSUInteger length = _marked_range.length;
    if (actualRange) *actualRange = _marked_range;
    if (range.location != NSNotFound && range.location >= location &&
        range.location + range.length <= location + length) {
      NSUInteger offset = range.location - location;
      NSUInteger span = std::min(range.length, _marked_text.length - offset);
      return [[NSAttributedString alloc] initWithString:
               [_marked_text substringWithRange:NSMakeRange(offset, span)]];
    }
    if (range.location == NSNotFound || range.location <= location) {
      return [[NSAttributedString alloc] initWithString:_marked_text];
    }
    return nil;
  }
  if (actualRange) *actualRange = NSMakeRange(_text_length, 0);
  return [[NSAttributedString alloc] initWithString:@""];
}

- (NSUInteger)characterIndexForPoint:(NSPoint)point {
  (void)point;
  return 0;
}

- (NSRect)firstRectForCharacterRange:(NSRange)range actualRange:(NSRangePointer)actualRange {
  if (actualRange) *actualRange = range;
  NSRect rect = self.bounds;
  if (_engine) {
    PnNodeId focused = _engine->focused_node();
    PnUiRect caret{};
    if (focused && _engine->caret_rect(focused, &caret, nullptr) == PN_OK) {
      rect = NSMakeRect(caret.x, caret.y, caret.width, caret.height);
    }
  }
  NSRect windowRect = [self convertRect:rect toView:nil];
  return self.window ? [self.window convertRectToScreen:windowRect] : windowRect;
}

- (void)dealloc {
  _sink = nullptr;
  _engine = nullptr;
}

@end

struct pywing::ui::MetalRenderer::Impl {
  __strong PnUiMetalView* view = nil;
  __strong CAMetalLayer* layer = nil;
  __strong id<MTLDevice> device = nil;
  __strong id<MTLCommandQueue> queue = nil;
  __strong id<MTLRenderPipelineState> rect_pipeline = nil;
  __strong id<MTLRenderPipelineState> text_pipeline = nil;
  __strong id<MTLRenderPipelineState> span_text_pipeline = nil;
  __strong id<MTLRenderPipelineState> image_pipeline = nil;
  __strong id<MTLRenderPipelineState> shape_pipeline = nil;
  Engine* engine = nullptr;
  ViewEventSink sink;
  uint32_t width_px = 1;
  uint32_t height_px = 1;
  float scale = 1;
  std::vector<DrawOp> ops;
  std::vector<pywing::ui::Rect> clip_stack;
  pywing::ui::Color clear_color{1, 1, 1, 1};
  bool transparent_background = false;
  bool frame_skipped = false;
  __strong id<CAMetalDrawable> drawable = nil;
  std::unordered_map<TextKey, TextMetrics, TextKeyHash> measure_cache;
  std::unordered_map<TextKey, TextTexture, TextKeyHash> texture_cache;
  std::unordered_map<FontKey, CTFontRef, FontKeyHash> fonts;
  std::unordered_map<MetalLayoutKey, std::shared_ptr<MetalTextLayout>,
                     MetalLayoutKeyHash> text_layouts;
  std::unordered_map<LineTextureKey, TextTexture, LineTextureKeyHash>
      line_textures;
  struct CachedImage {
    __strong id<MTLTexture> texture = nil;
    uint64_t size = 0;
    int64_t mtime = 0;
    int pixel_width = 0;
    int pixel_height = 0;
  };
  std::unordered_map<std::string, CachedImage> images;
  size_t next_layout_id = 1;

  ~Impl() {
    clear_fonts();
  }

  void clear_fonts() {
    for (auto& entry : fonts) CFRelease(entry.second);
    fonts.clear();
  }

  static CGFloat ns_weight_for_css(uint32_t weight) {
    static const double kCss[] = {100, 200, 300, 400, 500, 600, 700, 800, 900};
    static const double kNs[] = {-0.8, -0.6, -0.4, 0.0, 0.23, 0.3, 0.4, 0.56, 0.62};
    double w = std::clamp<double>(weight == 0 ? 400 : weight, 100.0, 900.0);
    for (int i = 0; i < 8; ++i) {
      if (w <= kCss[i + 1]) {
        double t = (w - kCss[i]) / (kCss[i + 1] - kCss[i]);
        return static_cast<CGFloat>(kNs[i] + t * (kNs[i + 1] - kNs[i]));
      }
    }
    return static_cast<CGFloat>(kNs[8]);
  }

  static std::string normalize_font_name(const std::string& name) {
    std::string out;
    for (unsigned char c : name) {
      if (c == ' ' || c == '-' || c == '_') continue;
      out.push_back(static_cast<char>(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c));
    }
    return out;
  }

  CTFontRef create_font(float size_px, uint32_t weight,
                        const std::string& family) {
    CGFloat ns_w = ns_weight_for_css(weight);
    auto system_font = [&]() -> CTFontRef {
      NSFont* f = [NSFont systemFontOfSize:size_px weight:ns_w];
      return f ? static_cast<CTFontRef>(CFRetain((__bridge CFTypeRef)f)) : nullptr;
    };
    NSString* family_ns = [[NSString alloc] initWithBytes:family.data()
                                                  length:family.size()
                                                encoding:NSUTF8StringEncoding];
    std::string norm_family = normalize_font_name(family);
    if (family.empty() || !family_ns || norm_family == "segoeui" ||
        norm_family == "systemui" || norm_family == "applesystemuifont") {
      return system_font();
    }

    std::vector<NSString*> candidates = {family_ns};
    if (norm_family == "consolas") {
      candidates.push_back(@"SF Mono");
      candidates.push_back(@"Menlo");
      candidates.push_back(@"Monaco");
    } else if (norm_family == "monaco") {
      candidates.push_back(@"Menlo");
    }

    for (size_t ci = 0; ci < candidates.size(); ++ci) {
      NSString* resolved_ns = candidates[ci];
      NSDictionary* traits = @{
        (__bridge NSString*)kCTFontWeightTrait : @(ns_w)
      };
      NSDictionary* attrs = @{
        (__bridge NSString*)kCTFontFamilyNameAttribute : resolved_ns,
        (__bridge NSString*)kCTFontTraitsAttribute : traits
      };
      CTFontDescriptorRef desc = CTFontDescriptorCreateWithAttributes(
          (__bridge CFDictionaryRef)attrs);
      if (!desc) continue;
      CTFontRef font_ref = CTFontCreateWithFontDescriptor(desc, size_px, nullptr);
      CFRelease(desc);
      if (!font_ref) continue;

      CFStringRef resolved_family = CTFontCopyFamilyName(font_ref);
      CFStringRef ps_name = CTFontCopyPostScriptName(font_ref);
      char fam_buf[256] = {0};
      char ps_buf[256] = {0};
      if (resolved_family) {
        CFStringGetCString(resolved_family, fam_buf, sizeof(fam_buf), kCFStringEncodingUTF8);
        CFRelease(resolved_family);
      }
      if (ps_name) {
        CFStringGetCString(ps_name, ps_buf, sizeof(ps_buf), kCFStringEncodingUTF8);
        CFRelease(ps_name);
      }
      std::string got_family = normalize_font_name(fam_buf);
      std::string got_ps = normalize_font_name(ps_buf);
      const char* candidate_utf8 = [resolved_ns UTF8String];
      std::string want = normalize_font_name(
          candidate_utf8 ? std::string(candidate_utf8) : std::string());
      if (got_family == want || got_ps == want) {
        return font_ref;
      }
      CFRelease(font_ref);
    }
    return system_font();
  }

  CTFontRef font(float size_px, uint32_t weight = 400,
                 const std::string& family = "") {
    float clamped_size = std::clamp(size_px, 1.0f, 512.0f);
    uint32_t w = std::clamp<uint32_t>(weight == 0 ? 400 : weight, 1, 1000);
    FontKey key{static_cast<int>(std::lround(clamped_size * 10)), w, family};
    auto it = fonts.find(key);
    if (it != fonts.end()) return it->second;
    CTFontRef font_ref = create_font(key.size_px_key / 10.0, w, family);
    if (!font_ref) return nullptr;
    fonts.emplace(key, font_ref);
    return font_ref;
  }

  CFAttributedStringRef attributed_text(
      const std::string& text, const pywing::ui::TextOptions& options,
      std::vector<MetalTextLayout::SpanColorRange>* out_span_colors) {
    CTFontRef base_font = font(options.font_size * scale, options.font_weight,
                               options.font_family);
    if (!base_font) return nullptr;
    NSString* string = [[NSString alloc] initWithBytes:text.data()
                                              length:text.size()
                                            encoding:NSUTF8StringEncoding];
    if (!string) string = @"";
    NSDictionary* attributes = @{
      (__bridge NSString*)kCTFontAttributeName : (__bridge id)base_font,
      (__bridge NSString*)kCTForegroundColorAttributeName :
          (__bridge id)CGColorGetConstantColor(kCGColorWhite),
    };
    NSMutableAttributedString* attributed =
        [[NSMutableAttributedString alloc] initWithString:string
                                              attributes:attributes];
    if (!options.spans.empty()) {
      NSUInteger length = string.length;
      CGColorSpaceRef color_space = CGColorSpaceCreateDeviceRGB();
      for (const pywing::ui::TextSpan& span : options.spans) {
        size_t b0 = std::min(span.start_byte, text.size());
        size_t b1 = std::min(span.end_byte, text.size());
        size_t u0 = std::min<size_t>(
            pywing::ui::utf8_to_utf16_offset(text, b0), length);
        size_t u1 = std::min<size_t>(
            pywing::ui::utf8_to_utf16_offset(text, b1), length);
        if (u1 <= u0) continue;
        NSRange range = NSMakeRange(u0, u1 - u0);
        float span_size =
            span.font_size > 0.0f ? span.font_size : options.font_size;
        uint32_t span_weight =
            span.font_weight > 0 ? span.font_weight : options.font_weight;
        const std::string& span_family = !span.font_family.empty()
                                             ? span.font_family
                                             : options.font_family;
        CTFontRef span_font =
            font(span_size * scale, span_weight, span_family);
        if (span_font) {
          [attributed addAttribute:(__bridge NSString*)kCTFontAttributeName
                             value:(__bridge id)span_font
                             range:range];
        }
        if (span.has_color) {
          CGFloat components[4] = {
              static_cast<CGFloat>(std::clamp(span.color.r, 0.0f, 1.0f)),
              static_cast<CGFloat>(std::clamp(span.color.g, 0.0f, 1.0f)),
              static_cast<CGFloat>(std::clamp(span.color.b, 0.0f, 1.0f)),
              static_cast<CGFloat>(std::clamp(span.color.a, 0.0f, 1.0f))};
          CGColorRef cg_color =
              CGColorCreate(color_space, components);
          if (cg_color) {
            [attributed
                addAttribute:(__bridge NSString*)
                                 kCTForegroundColorAttributeName
                       value:(__bridge id)cg_color
                       range:range];
            CGColorRelease(cg_color);
          }
          if (out_span_colors) {
            out_span_colors->push_back(
                MetalTextLayout::SpanColorRange{u0, u1, span.color});
          }
        }
      }
      CGColorSpaceRelease(color_space);
    }
    CFAttributedStringRef result = CFAttributedStringCreateCopy(
        kCFAllocatorDefault, (__bridge CFAttributedStringRef)attributed);
    return result;
  }

  CFAttributedStringRef attributed_line(const std::string& text, CTFontRef font) {
    NSString* string = [[NSString alloc] initWithBytes:text.data()
                                               length:text.size()
                                             encoding:NSUTF8StringEncoding];
    if (!string) string = @"";
    NSDictionary* attributes = @{
      (__bridge NSString*)kCTFontAttributeName : (__bridge id)font,
      (__bridge NSString*)kCTForegroundColorAttributeName :
          (__bridge id)CGColorGetConstantColor(kCGColorWhite),
    };
    NSAttributedString* attributed =
        [[NSAttributedString alloc] initWithString:string attributes:attributes];
    return CFAttributedStringCreateCopy(kCFAllocatorDefault, (__bridge CFAttributedStringRef)attributed);
  }

  TextMetrics metrics(const std::string& text, float font_size) {
    TextKey key{text, static_cast<int>(std::lround(font_size * scale * 10))};
    auto it = measure_cache.find(key);
    if (it != measure_cache.end()) return it->second;
    TextMetrics result{0, font_size};
    CTFontRef font_ref = font(font_size * scale);
    if (!font_ref) return result;
    CFAttributedStringRef attr = attributed_line(text, font_ref);
    if (!attr) return result;
    CTLineRef line = CTLineCreateWithAttributedString(attr);
    CFRelease(attr);
    if (!line) return result;
    CGFloat ascent = 0, descent = 0, leading = 0;
    double width = CTLineGetTypographicBounds(line, &ascent, &descent, &leading);
    result.width = static_cast<float>(width / scale);
    result.height = std::max(static_cast<float>((ascent + descent + leading) / scale), font_size);
    CFRelease(line);
    if (measure_cache.size() > 4096) measure_cache.clear();
    measure_cache.emplace(key, result);
    return result;
  }

  TextTexture* text_texture(const std::string& text, float font_size) {
    TextKey key{text, static_cast<int>(std::lround(font_size * scale * 10))};
    auto it = texture_cache.find(key);
    if (it != texture_cache.end()) return &it->second;
    CTFontRef font_ref = font(font_size * scale);
    if (!font_ref) return nullptr;
    CFAttributedStringRef attr = attributed_line(text, font_ref);
    if (!attr) return nullptr;
    CTLineRef line = CTLineCreateWithAttributedString(attr);
    CFRelease(attr);
    if (!line) return nullptr;
    CGFloat ascent = 0, descent = 0, leading = 0;
    double width = CTLineGetTypographicBounds(line, &ascent, &descent, &leading);
    uint32_t width_px = std::max(1u, static_cast<uint32_t>(std::ceil(width)));
    uint32_t height_px =
        std::max(1u, static_cast<uint32_t>(std::ceil(ascent + descent + leading)));
    std::vector<uint8_t> pixels(static_cast<size_t>(width_px) * height_px * 4, 0);
    CGColorSpaceRef color_space = CGColorSpaceCreateDeviceRGB();
    CGContextRef context = CGBitmapContextCreate(
        pixels.data(), width_px, height_px, 8, static_cast<size_t>(width_px) * 4, color_space,
        kCGImageAlphaPremultipliedLast | kCGBitmapByteOrder32Big);
    if (context) {
      CGContextSetRGBFillColor(context, 1, 1, 1, 1);
      CGContextSetTextPosition(context, 0, descent);
      CTLineDraw(line, context);
      CGContextRelease(context);
    }
    CFRelease(line);
    CGColorSpaceRelease(color_space);

    MTLTextureDescriptor* descriptor =
        [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                          width:width_px
                                                         height:height_px
                                                      mipmapped:NO];
    descriptor.usage = MTLTextureUsageShaderRead;
    descriptor.storageMode = MTLStorageModeShared;
    id<MTLTexture> texture = [device newTextureWithDescriptor:descriptor];
    if (!texture) return nullptr;
    [texture replaceRegion:MTLRegionMake2D(0, 0, width_px, height_px)
               mipmapLevel:0
                 withBytes:pixels.data()
               bytesPerRow:static_cast<NSUInteger>(width_px) * 4];
    if (texture_cache.size() > 2048) texture_cache.clear();
    TextTexture entry;
    entry.texture = texture;
    entry.logical_width = width_px / scale;
    entry.logical_height = height_px / scale;
    entry.baseline_from_top = static_cast<float>((height_px - descent) / scale);
    auto [inserted, ok] = texture_cache.emplace(key, entry);
    (void)ok;
    return &inserted->second;
  }

  std::shared_ptr<MetalTextLayout> text_layout_entry(
      const std::string& text, const pywing::ui::TextOptions& options,
      float max_width) {
    float layout_width = std::max(1.0f, max_width);
    bool width_dependent = options.wrap || options.ellipsis;
    MetalLayoutKey key{
        text,
        static_cast<int>(std::lround(options.font_size * scale * 10)),
        static_cast<int>(std::lround(options.line_height * scale * 10)),
        width_dependent ? static_cast<int>(std::lround(layout_width * scale * 10)) : 0,
        options.align,
        options.wrap,
        options.ellipsis,
        options.max_lines,
        options.font_weight,
        options.font_family,
        options.spans};
    auto cached = text_layouts.find(key);
    if (cached != text_layouts.end()) return cached->second;

    auto entry = std::make_shared<MetalTextLayout>();
    entry->id = next_layout_id++;
    entry->options = options;
    entry->layout_width = layout_width;
    entry->byte_limit = text.size();

    CTFontRef font_ref = font(options.font_size * scale, options.font_weight,
                              options.font_family);
    CFAttributedStringRef attr =
        font_ref ? attributed_text(text, options, &entry->span_colors) : nullptr;
    entry->has_colored_spans = !entry->span_colors.empty();
    if (!font_ref || !attr) {
      entry->size = pywing::ui::Size{0, options.font_size * 1.2f};
      if (text_layouts.size() >= 4096) text_layouts.clear();
      text_layouts.emplace(key, entry);
      return entry;
    }

    NSString* string = [[NSString alloc] initWithBytes:text.data()
                                               length:text.size()
                                             encoding:NSUTF8StringEncoding];
    if (!string) string = @"";
    NSUInteger u16_length = string.length;
    std::vector<size_t> u16_to_byte(u16_length + 1, 0);
    {
      size_t byte_i = 0;
      size_t u16_i = 0;
      while (byte_i < text.size() && u16_i < u16_length) {
        u16_to_byte[u16_i] = byte_i;
        size_t clen = pywing::ui::utf8_char_length(
            static_cast<unsigned char>(text[byte_i]));
        if (byte_i + clen > text.size()) clen = 1;
        size_t units = clen == 4 ? 2 : 1;
        if (units == 2 && u16_i + 1 < u16_length) u16_to_byte[u16_i + 1] = byte_i;
        u16_i += units;
        byte_i += clen;
      }
      for (size_t rest = u16_i; rest <= u16_length; ++rest) u16_to_byte[rest] = byte_i;
      u16_to_byte[u16_length] = text.size();
    }

    float font_ascent = static_cast<float>(CTFontGetAscent(font_ref) / scale);
    float font_descent = static_cast<float>(CTFontGetDescent(font_ref) / scale);
    float font_leading = static_cast<float>(CTFontGetLeading(font_ref) / scale);
    CTTypesetterRef typesetter = CTTypesetterCreateWithAttributedString(attr);
    float max_width_px = layout_width * scale;

    auto make_ct_line = [&](NSUInteger u16_start, NSUInteger count) -> CTLineRef {
      CFAttributedStringRef slice = CFAttributedStringCreateWithSubstring(
          kCFAllocatorDefault, attr, CFRangeMake(u16_start, count));
      if (!slice) return nullptr;
      CTLineRef line = CTLineCreateWithAttributedString(slice);
      CFRelease(slice);
      return line;
    };

    auto append_line = [&](NSUInteger start_u16, NSUInteger count_u16) {
      CTLineRef line = make_ct_line(start_u16, count_u16);
      if (!line) return;
      CGFloat a = 0, d = 0, l = 0;
      double width_px = CTLineGetTypographicBounds(line, &a, &d, &l);
      if (options.wrap && max_width_px > 0 &&
          width_px > max_width_px + 1.0 && count_u16 > 1) {
        NSUInteger lo = 1, hi = count_u16 - 1, best = 1;
        while (lo <= hi) {
          NSUInteger mid = (lo + hi) / 2;
          CTLineRef probe = make_ct_line(start_u16, mid);
          if (!probe) break;
          CGFloat pa = 0, pd = 0, pl = 0;
          double pw = CTLineGetTypographicBounds(probe, &pa, &pd, &pl);
          CFRelease(probe);
          if (pw <= max_width_px) {
            best = mid;
            lo = mid + 1;
          } else {
            if (mid == 0) break;
            hi = mid - 1;
          }
        }
        if (best < count_u16) {
          CFRelease(line);
          line = make_ct_line(start_u16, best);
          if (!line) return;
          width_px = CTLineGetTypographicBounds(line, &a, &d, &l);
          count_u16 = best;
        }
      }
      CFAttributedStringRef slice = CFAttributedStringCreateWithSubstring(
          kCFAllocatorDefault, attr, CFRangeMake(start_u16, count_u16));
      float a_l = a / scale, d_l = d / scale, l_l = l / scale;
      if (count_u16 == 0) {
        a_l = font_ascent;
        d_l = font_descent;
        l_l = font_leading;
      }
      float natural_h = std::max(a_l + d_l + l_l, options.font_size);
      float line_h = options.line_height > 0 ? options.line_height : natural_h;
      float natural_box_offset = (line_h - (a_l + d_l + l_l)) * 0.5f;
      MetalTextLine item;
      item.byte_start = u16_to_byte[std::min(start_u16, u16_length)];
      item.byte_end = u16_to_byte[std::min(start_u16 + count_u16, u16_length)];
      item.u16_start = static_cast<size_t>(start_u16);
      item.u16_count = static_cast<size_t>(count_u16);
      item.width = static_cast<float>(width_px / scale);
      item.height = line_h;
      item.baseline = natural_box_offset + a_l + l_l;
      item.ascent = a_l;
      item.caret_height = std::max(a_l + d_l, font_ascent + font_descent);
      item.line = line;
      item.attr = slice;
      entry->lines.push_back(item);
    };

    NSUInteger paragraph_start = 0;
    while (paragraph_start <= u16_length) {
      NSUInteger paragraph_end = paragraph_start;
      while (paragraph_end < u16_length &&
             [string characterAtIndex:paragraph_end] != '\n') {
        ++paragraph_end;
      }
      NSUInteger next_paragraph =
          paragraph_end < u16_length ? paragraph_end + 1 : u16_length + 1;

      if (paragraph_start == paragraph_end) {
        append_line(paragraph_start, 0);
      } else {
        NSUInteger cursor = paragraph_start;
        while (cursor < paragraph_end) {
          NSUInteger take = paragraph_end - cursor;
          if (options.wrap && max_width_px > 0 && typesetter) {
            NSUInteger suggested = CTTypesetterSuggestLineBreak(
                typesetter, cursor, max_width_px);
            if (suggested == 0) {
              suggested = CTTypesetterSuggestClusterBreak(
                  typesetter, cursor, max_width_px);
            }
            if (suggested > 0) take = std::min<NSUInteger>(suggested, take);
          }
          NSUInteger visible_take = take;
          while (visible_take > 0 &&
                 [string characterAtIndex:cursor + visible_take - 1] == '\r') {
            --visible_take;
          }
          append_line(cursor, visible_take);
          cursor += take;
        }
      }

      if (paragraph_end == u16_length) break;
      paragraph_start = next_paragraph;
    }



    bool trim_to_max_lines = options.max_lines > 0 &&
                             entry->lines.size() > options.max_lines;
    if (trim_to_max_lines) {
      for (size_t i = options.max_lines; i < entry->lines.size(); ++i) {
        if (entry->lines[i].line) CFRelease(entry->lines[i].line);
        if (entry->lines[i].attr) CFRelease(entry->lines[i].attr);
      }
      entry->lines.resize(options.max_lines);
    }

    if (options.ellipsis && !entry->lines.empty()) {
      MetalTextLine& last = entry->lines.back();
      bool needs_ellipsis = trim_to_max_lines ||
                            (!options.wrap && last.width > layout_width + 0.5f);
      if (needs_ellipsis) {
        CFAttributedStringRef ell_attr = attributed_line("\xE2\x80\xA6", font_ref);
        if (ell_attr) {
          CTLineRef ell_line = CTLineCreateWithAttributedString(ell_attr);
          CFRelease(ell_attr);
          if (ell_line) {
            CTLineRef truncated = CTLineCreateTruncatedLine(
                last.line, max_width_px, kCTLineTruncationEnd, ell_line);
            CFRelease(ell_line);
            if (truncated) {
              CFRelease(last.line);
              last.line = truncated;
              last.truncated = true;
              CGFloat a = 0, d = 0, l = 0;
              double w = CTLineGetTypographicBounds(truncated, &a, &d, &l);
              last.width = static_cast<float>(w / scale);
            }
          }
        }
      }
    }

    if (typesetter) CFRelease(typesetter);
    CFRelease(attr);

    float total_h = 0;
    float max_w = 0;
    for (MetalTextLine& item : entry->lines) {
      item.y = total_h;
      total_h += item.height;
      max_w = std::max(max_w, item.width);
    }
    entry->size = pywing::ui::Size{options.wrap ? std::min(max_w, layout_width) : max_w,
                                  total_h};
    if (text_layouts.size() >= 4096) text_layouts.clear();
    text_layouts.emplace(key, entry);
    return entry;
  }

  TextTexture* line_texture(const MetalTextLayout& layout, size_t index,
                            const pywing::ui::Color& base_color) {
    if (index >= layout.lines.size() || !layout.lines[index].line) return nullptr;
    uint32_t base_color_key = 0;
    if (layout.has_colored_spans) {
      auto to8 = [](float v) -> uint32_t {
        return static_cast<uint32_t>(
            std::lround(std::clamp(v, 0.0f, 1.0f) * 255.0f));
      };
      base_color_key = (to8(base_color.r) << 16) | (to8(base_color.g) << 8) |
                       to8(base_color.b);
    }
    LineTextureKey key{layout.id, index, base_color_key};
    auto it = line_textures.find(key);
    if (it != line_textures.end()) return &it->second;
    const MetalTextLine& line_item = layout.lines[index];
    CTLineRef line = line_item.line;
    CGFloat ascent = 0, descent = 0, leading = 0;
    double width = CTLineGetTypographicBounds(line, &ascent, &descent, &leading);
    uint32_t pad_x_px = std::max(2u, static_cast<uint32_t>(std::ceil(2.0f * scale)));
    uint32_t width_px =
        std::min<uint32_t>(8192u, std::max(1u, static_cast<uint32_t>(std::ceil(width)) + 2 * pad_x_px));
    uint32_t height_px =
        std::max(1u, static_cast<uint32_t>(std::ceil(ascent + descent + leading)));
    std::vector<uint8_t> pixels(static_cast<size_t>(width_px) * height_px * 4, 0);
    CGColorSpaceRef color_space = CGColorSpaceCreateDeviceRGB();
    CGContextRef context = CGBitmapContextCreate(
        pixels.data(), width_px, height_px, 8, static_cast<size_t>(width_px) * 4,
        color_space, kCGImageAlphaPremultipliedLast | kCGBitmapByteOrder32Big);
    CTLineRef owned_draw_line = nullptr;
    if (context) {
      if (!layout.has_colored_spans || !line_item.attr) {
        CGContextSetRGBFillColor(context, 1, 1, 1, 1);
        CGContextSetTextPosition(context, pad_x_px, descent);
        CTLineDraw(line, context);
      } else {
        CFIndex attr_length = CFAttributedStringGetLength(line_item.attr);
        CFMutableAttributedStringRef copy = CFAttributedStringCreateMutableCopy(
            kCFAllocatorDefault, attr_length, line_item.attr);
        if (copy && attr_length > 0) {
          CGFloat base_comps[4] = {
              std::clamp(base_color.r, 0.0f, 1.0f),
              std::clamp(base_color.g, 0.0f, 1.0f),
              std::clamp(base_color.b, 0.0f, 1.0f), 1.0};
          CGColorRef base_cg = CGColorCreate(color_space, base_comps);
          CFRange full_range = CFRangeMake(0, attr_length);
          if (base_cg) {
            CFAttributedStringSetAttribute(
                copy, full_range, kCTForegroundColorAttributeName, base_cg);
            CGColorRelease(base_cg);
          }
          size_t slice_u16_start = line_item.u16_start;
          size_t slice_u16_end = slice_u16_start + line_item.u16_count;
          for (const auto& sc : layout.span_colors) {
            size_t s0 = std::max(sc.u16_start, slice_u16_start);
            size_t s1 = std::min(sc.u16_end, slice_u16_end);
            if (s1 <= s0) continue;
            CGFloat comps[4] = {
                std::clamp(sc.color.r, 0.0f, 1.0f),
                std::clamp(sc.color.g, 0.0f, 1.0f),
                std::clamp(sc.color.b, 0.0f, 1.0f),
                std::clamp(sc.color.a, 0.0f, 1.0f)};
            CGColorRef span_cg = CGColorCreate(color_space, comps);
            if (span_cg) {
              CFAttributedStringSetAttribute(
                  copy, CFRangeMake(s0 - slice_u16_start, s1 - s0),
                  kCTForegroundColorAttributeName, span_cg);
              CGColorRelease(span_cg);
            }
          }
          owned_draw_line = CTLineCreateWithAttributedString(copy);
          CFRelease(copy);
        }
        CTLineRef final_line = owned_draw_line ? owned_draw_line : line;
        CTLineRef truncated_line = nullptr;
        if (line_item.truncated) {
          CTFontRef base_f = font(layout.options.font_size * scale,
                                  layout.options.font_weight,
                                  layout.options.font_family);
          CFAttributedStringRef ell_attr =
              base_f ? attributed_line("\xE2\x80\xA6", base_f) : nullptr;
          CTLineRef ell_line = ell_attr
                                   ? CTLineCreateWithAttributedString(ell_attr)
                                   : nullptr;
          if (ell_line) {
            truncated_line = CTLineCreateTruncatedLine(
                final_line, layout.layout_width * scale, kCTLineTruncationEnd,
                ell_line);
            CFRelease(ell_line);
          }
          if (ell_attr) CFRelease(ell_attr);
          if (truncated_line) final_line = truncated_line;
        }
        CGContextSetTextPosition(context, pad_x_px, descent);
        CTLineDraw(final_line, context);
        if (truncated_line) CFRelease(truncated_line);
        if (owned_draw_line) CFRelease(owned_draw_line);
      }
      CGContextRelease(context);
    }
    CGColorSpaceRelease(color_space);

    MTLTextureDescriptor* descriptor =
        [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                          width:width_px
                                                         height:height_px
                                                      mipmapped:NO];
    descriptor.usage = MTLTextureUsageShaderRead;
    descriptor.storageMode = MTLStorageModeShared;
    id<MTLTexture> texture = [device newTextureWithDescriptor:descriptor];
    if (!texture) return nullptr;
    [texture replaceRegion:MTLRegionMake2D(0, 0, width_px, height_px)
               mipmapLevel:0
                 withBytes:pixels.data()
               bytesPerRow:static_cast<NSUInteger>(width_px) * 4];
    if (line_textures.size() > 4096) line_textures.clear();
    TextTexture entry;
    entry.texture = texture;
    entry.logical_width = width_px / scale;
    entry.logical_height = height_px / scale;
    entry.baseline_from_top = static_cast<float>((height_px - descent) / scale);
    entry.pad_x = pad_x_px / scale;
    auto [inserted, ok] = line_textures.emplace(key, entry);
    (void)ok;
    return &inserted->second;
  }

  static float align_offset(float line_width, float box_width, uint32_t align) {
    if (align == 1) return (box_width - line_width) * 0.5f;
    if (align == 2) return box_width - line_width;
    return 0.0f;
  }

  static size_t line_index_for_offset(const MetalTextLayout& entry, size_t byte_offset) {
    if (entry.lines.empty()) return 0;
    for (size_t i = 0; i < entry.lines.size(); ++i) {
      const MetalTextLine& line = entry.lines[i];
      if (byte_offset < line.byte_end || (i + 1 == entry.lines.size() && byte_offset <= line.byte_end)) {
        return i;
      }
    }
    return entry.lines.size() - 1;
  }

  bool current_clip(pywing::ui::Rect& out) const {
    if (clip_stack.empty()) return false;
    out = clip_stack[0];
    for (size_t i = 1; i < clip_stack.size(); ++i) {
      float x0 = std::max(out.x, clip_stack[i].x);
      float y0 = std::max(out.y, clip_stack[i].y);
      float x1 = std::min(out.x + out.width, clip_stack[i].x + clip_stack[i].width);
      float y1 = std::min(out.y + out.height, clip_stack[i].y + clip_stack[i].height);
      out = pywing::ui::Rect{x0, y0, std::max(0.0f, x1 - x0), std::max(0.0f, y1 - y0)};
    }
    return true;
  }

  MTLScissorRect to_scissor(const pywing::ui::Rect& rect) const {
    float x0 = std::clamp(std::floor(rect.x * scale), 0.0f, static_cast<float>(width_px));
    float y0 = std::clamp(std::floor(rect.y * scale), 0.0f, static_cast<float>(height_px));
    float x1 = std::clamp(std::ceil((rect.x + rect.width) * scale), 0.0f, static_cast<float>(width_px));
    float y1 =
        std::clamp(std::ceil((rect.y + rect.height) * scale), 0.0f, static_cast<float>(height_px));
    return MTLScissorRect{static_cast<NSUInteger>(x0), static_cast<NSUInteger>(y0),
                          static_cast<NSUInteger>(std::max(0.0f, x1 - x0)),
                          static_cast<NSUInteger>(std::max(0.0f, y1 - y0))};
  }

  CachedImage decode_image(const std::string& source, uint64_t file_size,
                           int64_t mtime, bool stat_ok) {
    CachedImage decoded;
    decoded.size = file_size;
    decoded.mtime = mtime;
    if (!stat_ok || !device) return decoded;
    NSString* path = [[NSString alloc] initWithBytes:source.data()
                                             length:source.size()
                                           encoding:NSUTF8StringEncoding];
    if (!path) return decoded;
    NSImage* image = [[NSImage alloc] initWithContentsOfFile:path];
    if (!image) return decoded;

    CGFloat best_w = 0, best_h = 0;
    for (NSImageRep* rep in image.representations) {
      if (rep.pixelsWide > 0 && rep.pixelsHigh > 0 &&
          static_cast<CGFloat>(rep.pixelsWide) * rep.pixelsHigh >
              best_w * best_h) {
        best_w = rep.pixelsWide;
        best_h = rep.pixelsHigh;
      }
    }
    CGFloat proposed_w = best_w > 0 ? best_w : image.size.width;
    CGFloat proposed_h = best_h > 0 ? best_h : image.size.height;
    if (proposed_w <= 0 || proposed_h <= 0) return decoded;
    NSRect proposed = NSMakeRect(0, 0, proposed_w, proposed_h);
    CGImageRef cg = [image CGImageForProposedRect:&proposed
                                          context:nil
                                            hints:nil];
    if (!cg) return decoded;
    size_t src_w = CGImageGetWidth(cg);
    size_t src_h = CGImageGetHeight(cg);
    if (src_w == 0 || src_h == 0) return decoded;

    double shrink = std::min(1.0, 8192.0 / static_cast<double>(
                                             std::max(src_w, src_h)));
    size_t width_px = std::max<size_t>(1, static_cast<size_t>(std::llround(src_w * shrink)));
    size_t height_px = std::max<size_t>(1, static_cast<size_t>(std::llround(src_h * shrink)));
    std::vector<uint8_t> pixels(width_px * height_px * 4, 0);
    CGColorSpaceRef color_space = CGColorSpaceCreateDeviceRGB();
    CGContextRef context = CGBitmapContextCreate(
        pixels.data(), width_px, height_px, 8, width_px * 4, color_space,
        kCGImageAlphaPremultipliedFirst | kCGBitmapByteOrder32Little);
    if (!context) {
      CGColorSpaceRelease(color_space);
      return decoded;
    }
    CGContextSetBlendMode(context, kCGBlendModeCopy);
    CGContextDrawImage(context, CGRectMake(0, 0, width_px, height_px), cg);
    CGContextRelease(context);
    CGColorSpaceRelease(color_space);

    MTLTextureDescriptor* descriptor =
        [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                          width:width_px
                                                         height:height_px
                                                      mipmapped:NO];
    descriptor.usage = MTLTextureUsageShaderRead;
    descriptor.storageMode = MTLStorageModeShared;
    id<MTLTexture> texture = [device newTextureWithDescriptor:descriptor];
    if (!texture) return decoded;
    [texture replaceRegion:MTLRegionMake2D(0, 0, width_px, height_px)
               mipmapLevel:0
                 withBytes:pixels.data()
               bytesPerRow:width_px * 4];
    decoded.texture = texture;
    decoded.pixel_width = static_cast<int>(width_px);
    decoded.pixel_height = static_cast<int>(height_px);
    return decoded;
  }

  void render_to(id<MTLTexture> target, bool present) {
    if (!target || !queue) return;
    id<MTLCommandBuffer> command_buffer = [queue commandBuffer];
    MTLRenderPassDescriptor* pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = target;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake(
        clear_color.r, clear_color.g, clear_color.b, clear_color.a);
    id<MTLRenderCommandEncoder> encoder =
        [command_buffer renderCommandEncoderWithDescriptor:pass];
    MTLScissorRect full_scissor{0, 0, width_px, height_px};
    [encoder setScissorRect:full_scissor];
    const float viewport[2] = {width_px / scale, height_px / scale};
    for (const DrawOp& op : ops) {
      if (op.kind == DrawOp::kRect) {
        RectUniform uniforms{{op.rect.x, op.rect.y, op.rect.width, op.rect.height},
                             {op.color.r, op.color.g, op.color.b, op.color.a},
                             {viewport[0], viewport[1]},
                             op.radius,
                             1.0f / scale};
        [encoder setRenderPipelineState:rect_pipeline];
        [encoder setScissorRect:op.has_clip ? to_scissor(op.clip) : full_scissor];
        [encoder setVertexBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder setFragmentBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
      } else if (op.kind == DrawOp::kShape) {
        ShapeUniform uniforms{};
        uniforms.rect[0] = op.rect.x;
        uniforms.rect[1] = op.rect.y;
        uniforms.rect[2] = op.rect.width;
        uniforms.rect[3] = op.rect.height;
        uniforms.color[0] = op.color.r;
        uniforms.color[1] = op.color.g;
        uniforms.color[2] = op.color.b;
        uniforms.color[3] = op.color.a;
        uniforms.viewport[0] = viewport[0];
        uniforms.viewport[1] = viewport[1];
        uniforms.radius = op.radius;
        uniforms.aa = 1.0f / scale;
        uniforms.stroke_width = op.stroke_width;
        uniforms.shape_kind = op.shape_kind;
        uniforms.p0[0] = op.p0x;
        uniforms.p0[1] = op.p0y;
        uniforms.p1[0] = op.p1x;
        uniforms.p1[1] = op.p1y;
        MTLScissorRect scissor = op.has_clip ? to_scissor(op.clip) : full_scissor;
        [encoder setRenderPipelineState:shape_pipeline];
        [encoder setScissorRect:scissor];
        [encoder setVertexBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder setFragmentBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
      } else if (op.kind == DrawOp::kImage) {
        if (!op.texture) continue;
        ImageUniform uniforms{};
        uniforms.rect[0] = op.rect.x;
        uniforms.rect[1] = op.rect.y;
        uniforms.rect[2] = op.rect.width;
        uniforms.rect[3] = op.rect.height;
        uniforms.color[0] = 1.0f;
        uniforms.color[1] = 1.0f;
        uniforms.color[2] = 1.0f;
        uniforms.color[3] = op.opacity;
        uniforms.viewport[0] = viewport[0];
        uniforms.viewport[1] = viewport[1];
        uniforms.viewport[2] = op.radius;
        uniforms.viewport[3] = 1.0f / scale;
        for (int i = 0; i < 4; ++i) uniforms.uv_rect[i] = op.uv[i];
        [encoder setRenderPipelineState:image_pipeline];
        [encoder setScissorRect:op.has_clip ? to_scissor(op.clip) : full_scissor];
        [encoder setVertexBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder setFragmentBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder setFragmentTexture:op.texture atIndex:0];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
      } else if (op.kind == DrawOp::kTextLayout) {
        if (!op.layout || op.layout->lines.empty()) continue;
        const MetalTextLayout& layout = *op.layout;
        float origin_y = layout.options.valign == 1
                             ? (op.rect.height - layout.size.height) * 0.5f
                             : 0.0f;
        pywing::ui::Rect clip_rect = op.rect;
        if (op.has_clip) {
          float x0 = std::max(op.rect.x, op.clip.x);
          float y0 = std::max(op.rect.y, op.clip.y);
          float x1 = std::min(op.rect.x + op.rect.width, op.clip.x + op.clip.width);
          float y1 = std::min(op.rect.y + op.rect.height, op.clip.y + op.clip.height);
          clip_rect = pywing::ui::Rect{x0, y0, std::max(0.0f, x1 - x0),
                                       std::max(0.0f, y1 - y0)};
        }
        if (clip_rect.width <= 0 || clip_rect.height <= 0) continue;
        MTLScissorRect scissor = to_scissor(clip_rect);
        [encoder setRenderPipelineState:layout.has_colored_spans
                                            ? span_text_pipeline
                                            : text_pipeline];
        [encoder setScissorRect:scissor];
        for (size_t index = 0; index < layout.lines.size(); ++index) {
          const MetalTextLine& line = layout.lines[index];
          if (line.width <= 0.001f) continue;
          TextTexture* tex = line_texture(layout, index, op.color);
          if (!tex || !tex->texture) continue;
          float line_x = align_offset(line.width, op.rect.width, layout.options.align);
          float target_baseline =
              op.rect.y + origin_y + line.y + line.baseline;
          float x = op.rect.x + line_x - tex->pad_x;
          float y = target_baseline - tex->baseline_from_top;
          TextUniform uniforms{{x, y, tex->logical_width, tex->logical_height},
                               {op.color.r, op.color.g, op.color.b, op.color.a},
                               {viewport[0], viewport[1]}};
          [encoder setVertexBytes:&uniforms length:sizeof(uniforms) atIndex:0];
          [encoder setFragmentBytes:&uniforms length:sizeof(uniforms) atIndex:0];
          [encoder setFragmentTexture:tex->texture atIndex:0];
          [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
        }
      } else {
        TextTexture* entry = text_texture(op.text, op.font_size);
        if (!entry) continue;
        float x = op.centered ? op.rect.x + (op.rect.width - entry->logical_width) / 2 : op.rect.x;
        float y = 0;
        if (op.centered) {
          y = op.rect.y + (op.rect.height - entry->logical_height) / 2;
        } else {
          CTFontRef base_font = font(op.font_size * scale);
          float base_ascent =
              base_font ? static_cast<float>(CTFontGetAscent(base_font) / scale) : op.font_size * 0.8f;
          float base_descent =
              base_font ? static_cast<float>(CTFontGetDescent(base_font) / scale) : op.font_size * 0.2f;
          float baseline_in_rect =
              (op.rect.height - (base_ascent + base_descent)) * 0.5f + base_ascent;
          y = op.rect.y + baseline_in_rect - entry->baseline_from_top;
        }
        TextUniform uniforms{{x, y, entry->logical_width, entry->logical_height},
                             {op.color.r, op.color.g, op.color.b, op.color.a},
                             {viewport[0], viewport[1]}};
        pywing::ui::Rect clip_rect = op.rect;
        if (op.has_clip) {
          clip_rect = op.clip;
        } else {
          clip_rect.y -= 4.0f;
          clip_rect.height += 8.0f;
        }
        MTLScissorRect scissor = to_scissor(clip_rect);
        [encoder setRenderPipelineState:text_pipeline];
        [encoder setScissorRect:scissor];
        [encoder setVertexBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder setFragmentBytes:&uniforms length:sizeof(uniforms) atIndex:0];
        [encoder setFragmentTexture:entry->texture atIndex:0];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
      }
    }
    [encoder endEncoding];
    if (present && drawable) [command_buffer presentDrawable:drawable];
    [command_buffer commit];
    if (!present) [command_buffer waitUntilCompleted];
  }
};

namespace pywing::ui {

MetalRenderer::MetalRenderer(void* native_window) : impl_(std::make_unique<Impl>()) {
  NSWindow* window = (__bridge NSWindow*)native_window;
  PnUiMetalView* view = [[PnUiMetalView alloc] initWithFrame:NSMakeRect(0, 0, 100, 100)];
  view.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
  impl_->view = view;
  impl_->layer = (CAMetalLayer*)view.layer;
  [window setContentView:view];
  [window setAcceptsMouseMovedEvents:YES];
  [window makeFirstResponder:view];
  [view syncDrawableSize];
}

MetalRenderer::~MetalRenderer() {
  [impl_->view clearInputState];
  [impl_->view removeFromSuperview];
}

PnStatus MetalRenderer::initialize(uint32_t width_px, uint32_t height_px, float scale) {
  impl_->device = MTLCreateSystemDefaultDevice();
  if (!impl_->device) return PN_E_DEVICE_LOST;
  impl_->layer.device = impl_->device;
  impl_->layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
  impl_->layer.framebufferOnly = NO;
  impl_->layer.opaque = YES;
  impl_->layer.allowsNextDrawableTimeout = NO;
  impl_->queue = [impl_->device newCommandQueue];
  if (!impl_->queue) return PN_E_DEVICE_LOST;

  NSError* error = nil;
  id<MTLLibrary> library =
      [impl_->device newLibraryWithSource:[NSString stringWithUTF8String:kShaderSource]
                                 options:nil
                                   error:&error];
  if (!library) return PN_E_DEVICE_LOST;

  auto make_pipeline = [&](NSString* vertex_name,
                           NSString* fragment_name) -> id<MTLRenderPipelineState> {
    MTLRenderPipelineDescriptor* descriptor =
        [[MTLRenderPipelineDescriptor alloc] init];
    descriptor.vertexFunction = [library newFunctionWithName:vertex_name];
    descriptor.fragmentFunction = [library newFunctionWithName:fragment_name];
    descriptor.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
    descriptor.colorAttachments[0].blendingEnabled = YES;
    descriptor.colorAttachments[0].rgbBlendOperation = MTLBlendOperationAdd;
    descriptor.colorAttachments[0].sourceRGBBlendFactor = MTLBlendFactorOne;
    descriptor.colorAttachments[0].destinationRGBBlendFactor =
        MTLBlendFactorOneMinusSourceAlpha;
    descriptor.colorAttachments[0].sourceAlphaBlendFactor = MTLBlendFactorOne;
    descriptor.colorAttachments[0].destinationAlphaBlendFactor =
        MTLBlendFactorOneMinusSourceAlpha;
    return [impl_->device newRenderPipelineStateWithDescriptor:descriptor
                                                         error:&error];
  };
  impl_->rect_pipeline = make_pipeline(@"rect_vertex", @"rect_fragment");
  impl_->text_pipeline = make_pipeline(@"text_vertex", @"text_fragment");
  impl_->span_text_pipeline =
      make_pipeline(@"text_vertex", @"span_text_fragment");
  impl_->image_pipeline = make_pipeline(@"rect_vertex", @"image_fragment");
  impl_->shape_pipeline = make_pipeline(@"shape_vertex", @"shape_fragment");
  if (!impl_->rect_pipeline || !impl_->text_pipeline ||
      !impl_->span_text_pipeline || !impl_->image_pipeline ||
      !impl_->shape_pipeline) {
    return PN_E_DEVICE_LOST;
  }
  return resize(width_px, height_px, scale);
}

PnStatus MetalRenderer::resize(uint32_t width_px, uint32_t height_px, float scale) {
  float new_scale = scale > 0 ? scale : 1.0f;
  if (new_scale != impl_->scale) {
    impl_->texture_cache.clear();
    impl_->measure_cache.clear();
    impl_->line_textures.clear();
    impl_->text_layouts.clear();
    impl_->clear_fonts();
  }
  impl_->width_px = std::max(1u, width_px);
  impl_->height_px = std::max(1u, height_px);
  impl_->scale = new_scale;
  impl_->layer.drawableSize = CGSizeMake(impl_->width_px, impl_->height_px);
  impl_->layer.contentsScale = new_scale;
  return PN_OK;
}

Size MetalRenderer::measure_text(const std::string& text, float font_size,
                                 float max_width) {
  TextOptions options;
  options.font_size = font_size;
  return measure_text_layout(text, options, max_width);
}

Size MetalRenderer::measure_text_layout(const std::string& text,
                                        const TextOptions& options, float max_width) {
  auto entry = impl_->text_layout_entry(text, options, max_width);
  return entry->size;
}

bool MetalRenderer::frame_skipped() const {
  return impl_->frame_skipped;
}

PnStatus MetalRenderer::begin_frame() {
  impl_->ops.clear();
  impl_->clip_stack.clear();
  impl_->frame_skipped = false;
  impl_->drawable = nil;
  if (!impl_->queue || impl_->width_px == 0 || impl_->height_px == 0) {
    impl_->frame_skipped = true;
    return PN_OK;
  }
  impl_->drawable = [impl_->layer nextDrawable];
  if (!impl_->drawable) impl_->frame_skipped = true;
  return PN_OK;
}

void MetalRenderer::clear(const Color& color) {
  if (impl_->frame_skipped) return;
  impl_->clear_color = impl_->transparent_background
                           ? Color{0.0f, 0.0f, 0.0f, 0.0f}
                           : color;
}

void MetalRenderer::set_transparent_background(bool enabled) {
  impl_->transparent_background = enabled;
  impl_->layer.opaque = enabled ? NO : YES;
  if (enabled) impl_->clear_color = Color{0.0f, 0.0f, 0.0f, 0.0f};
}

void MetalRenderer::fill_rect(const Rect& rect, const Color& color, float radius) {
  if (impl_->frame_skipped || rect.width <= 0 || rect.height <= 0) return;
  DrawOp op;
  op.kind = DrawOp::kRect;
  op.rect = rect;
  op.color = color;
  op.radius = radius;
  op.has_clip = impl_->current_clip(op.clip);
  impl_->ops.push_back(std::move(op));
}

void MetalRenderer::draw_text(const std::string& text, const Rect& rect,
                              float font_size, const Color& color, bool centered) {
  TextOptions options;
  options.font_size = font_size;
  options.align = centered ? 1 : 0;
  options.valign = centered ? 1 : 0;
  draw_text_layout(text, rect, options, color);
}

void MetalRenderer::draw_text_layout(const std::string& text, const Rect& rect,
                                     const TextOptions& options,
                                     const Color& color) {
  if (impl_->frame_skipped || text.empty() || rect.width <= 0 || rect.height <= 0) {
    return;
  }
  auto layout = impl_->text_layout_entry(text, options, rect.width);
  DrawOp op;
  op.kind = DrawOp::kTextLayout;
  op.rect = rect;
  op.color = color;
  op.layout = std::move(layout);
  op.has_clip = impl_->current_clip(op.clip);
  impl_->ops.push_back(std::move(op));
}

Rect MetalRenderer::text_caret_rect(const std::string& text, const Rect& rect,
                                    const TextOptions& options,
                                    size_t byte_offset) {
  auto entry = impl_->text_layout_entry(text, options, rect.width);
  if (entry->lines.empty()) return Rect{rect.x, rect.y, 1.0f, options.font_size * 1.2f};
  size_t index = Impl::line_index_for_offset(*entry, byte_offset);
  const MetalTextLine& line = entry->lines[index];
  size_t byte = std::min(std::max(byte_offset, line.byte_start), line.byte_end);
  size_t local_byte = byte - line.byte_start;
  std::string line_text = text.substr(line.byte_start, line.byte_end - line.byte_start);
  CFIndex u16 = static_cast<CFIndex>(
      pywing::ui::utf8_to_utf16_offset(line_text, local_byte));
  CGFloat offset = CTLineGetOffsetForStringIndex(line.line, u16, nullptr);
  float origin_y = options.valign == 1 ? (rect.height - entry->size.height) * 0.5f : 0.0f;
  float line_x = Impl::align_offset(line.width, rect.width, options.align);
  return Rect{rect.x + line_x + static_cast<float>(offset / impl_->scale),
              rect.y + origin_y + line.y + line.baseline - line.ascent,
              1.0f, line.caret_height};
}

size_t MetalRenderer::hit_test_text_position(const std::string& text,
                                             const Rect& rect,
                                             const TextOptions& options, float x,
                                             float y) {
  auto entry = impl_->text_layout_entry(text, options, rect.width);
  if (entry->lines.empty()) return 0;
  float origin_y = options.valign == 1 ? (rect.height - entry->size.height) * 0.5f : 0.0f;
  float local_y = y - rect.y - origin_y;
  size_t index = entry->lines.size() - 1;
  for (size_t i = 0; i < entry->lines.size(); ++i) {
    const MetalTextLine& item = entry->lines[i];
    if (local_y < item.y + item.height) {
      index = i;
      break;
    }
  }
  const MetalTextLine& line = entry->lines[index];
  float line_x = Impl::align_offset(line.width, rect.width, options.align);
  CGFloat local_x_px = static_cast<CGFloat>((x - rect.x - line_x) * impl_->scale);
  CFIndex u16_rel = CTLineGetStringIndexForPosition(
      line.line, CGPointMake(local_x_px, 0.0));
  std::string line_text = text.substr(line.byte_start, line.byte_end - line.byte_start);
  size_t local_byte = pywing::ui::utf16_to_utf8_offset(line_text,
      static_cast<size_t>(u16_rel < 0 ? 0 : u16_rel));
  return std::min(text.size(), line.byte_start + local_byte);
}

std::vector<Rect> MetalRenderer::text_selection_rects(
    const std::string& text, const Rect& rect, const TextOptions& options,
    size_t start_byte, size_t end_byte) {
  std::vector<Rect> result;
  if (end_byte <= start_byte) return result;
  auto entry = impl_->text_layout_entry(text, options, rect.width);
  for (size_t i = 0; i < entry->lines.size(); ++i) {
    const MetalTextLine& line = entry->lines[i];
    size_t s = std::max(start_byte, line.byte_start);
    size_t e = std::min(end_byte, line.byte_end);
    if (e <= s) continue;
    Rect first = text_caret_rect(text, rect, options, s);
    Rect last = text_caret_rect(text, rect, options, e);
    result.push_back(Rect{first.x, first.y, std::max(1.0f, last.x - first.x),
                         first.height});
  }
  return result;
}

void MetalRenderer::stroke_rect(const Rect& rect, const Color& color, float radius,
                                float stroke_width) {
  if (impl_->frame_skipped || rect.width <= 0 || rect.height <= 0 || stroke_width <= 0) {
    return;
  }
  DrawOp op;
  op.kind = DrawOp::kShape;
  op.shape_kind = 0;
  op.rect = rect;
  op.color = color;
  op.radius = radius;
  op.stroke_width = stroke_width;
  op.has_clip = impl_->current_clip(op.clip);
  impl_->ops.push_back(std::move(op));
}

void MetalRenderer::fill_ellipse(const Rect& rect, const Color& color) {
  if (impl_->frame_skipped || rect.width <= 0 || rect.height <= 0) return;
  DrawOp op;
  op.kind = DrawOp::kShape;
  op.shape_kind = 1;
  op.rect = rect;
  op.color = color;
  op.stroke_width = 0;
  op.has_clip = impl_->current_clip(op.clip);
  impl_->ops.push_back(std::move(op));
}

void MetalRenderer::stroke_ellipse(const Rect& rect, const Color& color,
                                   float stroke_width) {
  if (impl_->frame_skipped || rect.width <= 0 || rect.height <= 0 || stroke_width <= 0) {
    return;
  }
  DrawOp op;
  op.kind = DrawOp::kShape;
  op.shape_kind = 1;
  op.rect = rect;
  op.color = color;
  op.stroke_width = stroke_width;
  op.has_clip = impl_->current_clip(op.clip);
  impl_->ops.push_back(std::move(op));
}

void MetalRenderer::draw_polyline(const std::vector<float>& points,
                                  const Color& color, float stroke_width) {
  if (impl_->frame_skipped || points.size() < 4 || stroke_width <= 0) return;
  for (size_t i = 0; i + 3 < points.size(); i += 2) {
    float x0 = points[i], y0 = points[i + 1], x1 = points[i + 2], y1 = points[i + 3];
    float margin = stroke_width * 0.5f + 2.0f;
    DrawOp op;
    op.kind = DrawOp::kShape;
    op.shape_kind = 2;
    op.rect = Rect{std::min(x0, x1) - margin, std::min(y0, y1) - margin,
                   std::abs(x1 - x0) + margin * 2.0f,
                   std::abs(y1 - y0) + margin * 2.0f};
    op.color = color;
    op.stroke_width = stroke_width;
    op.p0x = x0;
    op.p0y = y0;
    op.p1x = x1;
    op.p1y = y1;
    op.has_clip = impl_->current_clip(op.clip);
    impl_->ops.push_back(std::move(op));
  }
}

void MetalRenderer::draw_image(const std::string& source, const Rect& rect,
                               float radius, float opacity) {
  if (impl_->frame_skipped || source.empty() || rect.width <= 0.0f ||
      rect.height <= 0.0f || opacity <= 0.0f || !impl_->device) {
    return;
  }
  struct stat st{};
  bool stat_ok = ::stat(source.c_str(), &st) == 0 && S_ISREG(st.st_mode);
  uint64_t file_size = stat_ok ? static_cast<uint64_t>(st.st_size) : 0;
  int64_t mtime =
      stat_ok ? static_cast<int64_t>(st.st_mtimespec.tv_sec) * 1000000000LL +
                    st.st_mtimespec.tv_nsec
              : 0;

  auto cached = impl_->images.find(source);
  if (cached != impl_->images.end() &&
      (cached->second.size != file_size || cached->second.mtime != mtime)) {
    impl_->images.erase(cached);
    cached = impl_->images.end();
  }
  if (cached == impl_->images.end()) {
    if (impl_->images.size() >= 512) impl_->images.clear();
    impl_->images.emplace(source, impl_->decode_image(source, file_size, mtime, stat_ok));
    cached = impl_->images.find(source);
  }
  if (cached == impl_->images.end() || !cached->second.texture ||
      cached->second.pixel_width <= 0 || cached->second.pixel_height <= 0) {
    return;
  }

  float img_w = static_cast<float>(cached->second.pixel_width);
  float img_h = static_cast<float>(cached->second.pixel_height);
  float img_aspect = img_w / img_h;
  float rect_aspect = rect.width / rect.height;
  float u_span = 1.0f, v_span = 1.0f, u0 = 0.0f, v0 = 0.0f;
  if (img_aspect > rect_aspect) {
    u_span = rect_aspect / img_aspect;
    u0 = (1.0f - u_span) * 0.5f;
  } else if (img_aspect < rect_aspect) {
    v_span = img_aspect / rect_aspect;
    v0 = (1.0f - v_span) * 0.5f;
  }

  DrawOp op;
  op.kind = DrawOp::kImage;
  op.rect = rect;
  op.opacity = std::clamp(opacity, 0.0f, 1.0f);
  op.radius = std::max(0.0f, std::min(radius, std::min(rect.width, rect.height) * 0.5f));
  op.uv[0] = u0;
  op.uv[1] = v0;
  op.uv[2] = u_span;
  op.uv[3] = v_span;
  op.texture = cached->second.texture;
  op.has_clip = impl_->current_clip(op.clip);
  impl_->ops.push_back(std::move(op));
}

void MetalRenderer::push_clip(const Rect& rect) {
  impl_->clip_stack.push_back(rect);
}

void MetalRenderer::pop_clip() {
  if (!impl_->clip_stack.empty()) impl_->clip_stack.pop_back();
}

std::string MetalRenderer::clipboard_text() {
  NSPasteboard* pasteboard = [NSPasteboard generalPasteboard];
  NSString* string = [pasteboard stringForType:NSPasteboardTypeString];
  return string && string.UTF8String ? std::string(string.UTF8String) : std::string();
}

void MetalRenderer::set_clipboard_text(const std::string& text) {
  NSPasteboard* pasteboard = [NSPasteboard generalPasteboard];
  [pasteboard clearContents];
  NSString* string =
      [[NSString alloc] initWithBytes:text.data() length:text.size() encoding:NSUTF8StringEncoding];
  if (string) [pasteboard setString:string forType:NSPasteboardTypeString];
}

PnStatus MetalRenderer::end_frame() {
  if (impl_->frame_skipped) return PN_OK;
  impl_->render_to(impl_->drawable.texture, true);
  impl_->drawable = nil;
  return PN_OK;
}

PnStatus MetalRenderer::capture_png(const char* path) {
  if (!path) return PN_E_INVALID_ARGUMENT;
  MTLTextureDescriptor* descriptor =
      [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                        width:impl_->width_px
                                                       height:impl_->height_px
                                                    mipmapped:NO];
  descriptor.usage = MTLTextureUsageRenderTarget;
  descriptor.storageMode = MTLStorageModeShared;
  id<MTLTexture> target = [impl_->device newTextureWithDescriptor:descriptor];
  if (!target) return PN_E_DEVICE_LOST;
  impl_->render_to(target, false);
  std::vector<uint8_t> pixels(static_cast<size_t>(impl_->width_px) * impl_->height_px * 4);
  [target getBytes:pixels.data()
       bytesPerRow:static_cast<NSUInteger>(impl_->width_px) * 4
        fromRegion:MTLRegionMake2D(0, 0, impl_->width_px, impl_->height_px)
       mipmapLevel:0];
  std::vector<uint8_t> png =
      encode_png_bgrx(pixels.data(), impl_->width_px, impl_->height_px, impl_->width_px * 4);
  FILE* file = std::fopen(path, "wb");
  if (!file) return -20;
  return write_png_file(file, png) ? PN_OK : -21;
}

void MetalRenderer::request_redraw() {
  [impl_->view scheduleRedraw];
}

void MetalRenderer::set_event_callback(PnUiViewCallback callback, void* user_data) {
  if (callback) {
    impl_->sink = [callback, user_data](const ViewEvent& event) {
      callback(user_data, static_cast<int32_t>(event.type), event.x, event.y, event.w, event.h,
               event.key, event.modifiers, event.text.empty() ? nullptr : event.text.c_str(),
               event.text.size());
    };
  } else {
    impl_->sink = nullptr;
  }
  [impl_->view setSink:impl_->sink];
}

void MetalRenderer::attach_engine(Engine* engine) {
  impl_->engine = engine;
  [impl_->view setEngine:engine];
}

}  // namespace pywing::ui
