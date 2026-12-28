#import <AppKit/AppKit.h>
#import <CoreText/CoreText.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include "metal_renderer.h"

#include "png_writer.h"
#include "view_events.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <string>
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
)MSL";

struct DrawOp {
  enum Kind { kRect, kText } kind = kRect;
  pywing::ui::Rect rect;
  pywing::ui::Color color;
  pywing::ui::Rect clip;
  bool has_clip = false;
  float radius = 0;
  float font_size = 0;
  bool centered = false;
  std::string text;
};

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
  CAMetalLayer* layer = (CAMetalLayer*)self.layer;
  if (!layer) return;
  NSRect backing = [self convertRectToBacking:self.bounds];
  CGFloat scale = self.window ? self.window.backingScaleFactor : 1.0;
  if (scale <= 0) scale = 1.0;
  uint32_t width = static_cast<uint32_t>(std::max<CGFloat>(1, std::lround(backing.size.width)));
  uint32_t height = static_cast<uint32_t>(std::max<CGFloat>(1, std::lround(backing.size.height)));
  if (width == _last_width_px && height == _last_height_px && scale == _last_scale) return;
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
  Engine* engine = nullptr;
  ViewEventSink sink;
  uint32_t width_px = 1;
  uint32_t height_px = 1;
  float scale = 1;
  std::vector<DrawOp> ops;
  std::vector<pywing::ui::Rect> clip_stack;
  pywing::ui::Color clear_color{1, 1, 1, 1};
  bool frame_skipped = false;
  __strong id<CAMetalDrawable> drawable = nil;
  std::unordered_map<TextKey, TextMetrics, TextKeyHash> measure_cache;
  std::unordered_map<TextKey, TextTexture, TextKeyHash> texture_cache;
  std::unordered_map<int, CTFontRef> fonts;

  ~Impl() {
    for (auto& entry : fonts) CFRelease(entry.second);
  }

  CTFontRef font(float size_px) {
    int key = static_cast<int>(std::lround(std::clamp(size_px, 1.0f, 512.0f) * 10));
    auto it = fonts.find(key);
    if (it != fonts.end()) return it->second;
    CTFontRef font = CTFontCreateUIFontForLanguage(kCTFontUIFontSystem, key / 10.0, nullptr);
    if (!font) return nullptr;
    fonts.emplace(key, font);
    return font;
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
  impl_->queue = [impl_->device newCommandQueue];
  if (!impl_->queue) return PN_E_DEVICE_LOST;

  NSError* error = nil;
  id<MTLLibrary> library =
      [impl_->device newLibraryWithSource:[NSString stringWithUTF8String:kShaderSource]
                                 options:nil
                                   error:&error];
  if (!library) return PN_E_DEVICE_LOST;

  MTLRenderPipelineDescriptor* rect_descriptor = [[MTLRenderPipelineDescriptor alloc] init];
  rect_descriptor.vertexFunction = [library newFunctionWithName:@"rect_vertex"];
  rect_descriptor.fragmentFunction = [library newFunctionWithName:@"rect_fragment"];
  MTLRenderPipelineDescriptor* text_descriptor = [[MTLRenderPipelineDescriptor alloc] init];
  text_descriptor.vertexFunction = [library newFunctionWithName:@"text_vertex"];
  text_descriptor.fragmentFunction = [library newFunctionWithName:@"text_fragment"];
  for (MTLRenderPipelineDescriptor* descriptor in @[ rect_descriptor, text_descriptor ]) {
    descriptor.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
    descriptor.colorAttachments[0].blendingEnabled = YES;
    descriptor.colorAttachments[0].rgbBlendOperation = MTLBlendOperationAdd;
    descriptor.colorAttachments[0].sourceRGBBlendFactor = MTLBlendFactorOne;
    descriptor.colorAttachments[0].destinationRGBBlendFactor = MTLBlendFactorOneMinusSourceAlpha;
    descriptor.colorAttachments[0].sourceAlphaBlendFactor = MTLBlendFactorOne;
    descriptor.colorAttachments[0].destinationAlphaBlendFactor = MTLBlendFactorOneMinusSourceAlpha;
  }
  impl_->rect_pipeline = [impl_->device newRenderPipelineStateWithDescriptor:rect_descriptor
                                                                       error:&error];
  if (!impl_->rect_pipeline) return PN_E_DEVICE_LOST;
  impl_->text_pipeline = [impl_->device newRenderPipelineStateWithDescriptor:text_descriptor
                                                                       error:&error];
  if (!impl_->text_pipeline) return PN_E_DEVICE_LOST;
  return resize(width_px, height_px, scale);
}

PnStatus MetalRenderer::resize(uint32_t width_px, uint32_t height_px, float scale) {
  float new_scale = scale > 0 ? scale : 1.0f;
  if (new_scale != impl_->scale) {
    impl_->texture_cache.clear();
    impl_->measure_cache.clear();
  }
  impl_->width_px = std::max(1u, width_px);
  impl_->height_px = std::max(1u, height_px);
  impl_->scale = new_scale;
  impl_->layer.drawableSize = CGSizeMake(impl_->width_px, impl_->height_px);
  impl_->layer.contentsScale = new_scale;
  impl_->view.frame = NSMakeRect(0, 0, impl_->width_px / new_scale, impl_->height_px / new_scale);
  [impl_->view syncDrawableSize];
  return PN_OK;
}

Size MetalRenderer::measure_text(const std::string& text, float font_size, float max_width) {
  (void)max_width;
  TextMetrics metrics = impl_->metrics(text, font_size);
  return Size{metrics.width, metrics.height};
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
  impl_->clear_color = color;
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

void MetalRenderer::draw_text(const std::string& text, const Rect& rect, float font_size,
                              const Color& color, bool centered) {
  if (impl_->frame_skipped || text.empty() || rect.width <= 0 || rect.height <= 0) return;
  DrawOp op;
  op.kind = DrawOp::kText;
  op.text = text;
  op.rect = rect;
  op.font_size = font_size;
  op.color = color;
  op.centered = centered;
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
