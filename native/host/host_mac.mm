#import <AppKit/AppKit.h>
#import <Carbon/Carbon.h>
#import <WebKit/WebKit.h>
#import <objc/message.h>
#import <objc/runtime.h>

#include <dlfcn.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>

#include "pn_host.h"

extern "C" void pn_ui_internal_set_transparent_background(PnUiContext* context,
                                                         int enabled);

namespace {

NSString* ns_string(const char* text) {
  if (!text) return @"";
  NSString* value = [NSString stringWithUTF8String:text];
  return value ?: [[NSString alloc] initWithData:
      [[NSData alloc] initWithBytes:text length:std::strlen(text)]
      encoding:NSUTF8StringEncoding] ?: @"";
}

std::string utf8(NSString* text) {
  const char* value = text ? text.UTF8String : nullptr;
  return value ? std::string(value) : std::string();
}

char* copy_string(const std::string& value) {
  char* out = new char[value.size() + 1];
  std::memcpy(out, value.c_str(), value.size() + 1);
  return out;
}

uint64_t now_ns() {
  return static_cast<uint64_t>(
      std::chrono::duration_cast<std::chrono::nanoseconds>(
          std::chrono::steady_clock::now().time_since_epoch())
          .count());
}

CGFloat primary_screen_height() {
  NSArray<NSScreen*>* screens = NSScreen.screens;
  return screens.count ? screens.firstObject.frame.size.height : 0.0;
}

NSRect top_left_frame(NSWindow* window, double x, double y, double width,
                      double height) {
  (void)window;
  return NSMakeRect(x, primary_screen_height() - y - height, width, height);
}

NSRect top_left_rect_for_window(NSWindow* window) {
  if (!window) return NSZeroRect;
  NSRect frame = window.frame;
  return NSMakeRect(frame.origin.x,
                   primary_screen_height() - frame.origin.y - frame.size.height,
                   frame.size.width, frame.size.height);
}

std::string json_quote(const std::string& value) {
  static const char* hex = "0123456789abcdef";
  std::string out = "\"";
  for (unsigned char ch : value) {
    switch (ch) {
      case '\"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\b': out += "\\b"; break;
      case '\f': out += "\\f"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (ch < 0x20) {
          out += "\\u00";
          out += hex[(ch >> 4) & 0xf];
          out += hex[ch & 0xf];
        } else {
          out += static_cast<char>(ch);
        }
    }
  }
  out += "\"";
  return out;
}

NSString* json_string(id value) {
  if (!value || value == NSNull.null) return nil;
  if ([value isKindOfClass:NSString.class]) return value;
  if ([NSJSONSerialization isValidJSONObject:value]) {
    NSData* data = [NSJSONSerialization dataWithJSONObject:value options:0 error:nil];
    return data ? [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] : nil;
  }
  return [value description];
}

id parse_json(const char* text) {
  if (!text || !*text) return nil;
  NSData* data = [ns_string(text) dataUsingEncoding:NSUTF8StringEncoding];
  if (!data) return nil;
  return [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
}

struct OwnedEvent {
  PnUiEvent event{};
  std::string text;
};

struct EventBatch {
  std::vector<PnUiEvent> events;
  std::vector<std::string> strings;
};

struct OwnedWebEvent {
  int32_t type = 0;
  void* window = nullptr;
  std::string text;
  std::string source;
  uint64_t request_id = 0;
};

struct WebEventBatchStorage {
  PnHostWebEventBatch pub{};
  std::vector<PnHostWebEvent> events;
  std::vector<std::string> texts;
  std::vector<std::string> sources;
};

struct WebReply {
  bool done = false;
  int allow = 1;
  int status = 0;
  std::string headers;
  std::string file_path;
};

}  // namespace

@class PnWindowDelegate;
@class PnWebDelegate;
@class PnMenuHandler;
@class PnPopupHandler;
@class PnSplashView;

@interface PnSplashView : NSView
@property(nonatomic, strong) NSTextField* title_label;
@property(nonatomic, strong) NSTextField* subtitle_label;
@property(nonatomic, strong) NSProgressIndicator* spinner;
@end

struct PnHost {
  NSWindow* window = nil;
  void* window_handle = nullptr;
  PnUiContext* ctx = nullptr;
  WKWebView* webview = nil;
  PnWindowDelegate* window_delegate = nil;
  PnWebDelegate* web_delegate = nil;
  NSView* native_content = nil;
  NSView* glass_view = nil;
  NSView* content_container = nil;
  std::string window_material;
  PnSplashView* splash = nil;
  NSStatusItem* status_item = nil;
  float scale = 1.0f;
  bool primary = false;
  bool counted_live = false;
  bool loop_running = false;
  std::atomic<bool> close_interception{false};
  bool closed = false;
  bool destroyed = false;
  bool closed_event_sent = false;
  bool webview_background = false;
  bool always_on_top = false;
  bool browser_accel = true;
  std::string label;
  std::string theme = "system";
  std::string icon_path;
  std::atomic<bool> quitting{false};

  std::mutex apply_mutex;
  std::vector<std::vector<uint8_t>> apply_queue;
  std::mutex last_error_mutex;
  PnStatus last_error_status = PN_OK;
  std::string last_error_message;
  std::mutex theme_mutex;
  std::vector<PnUiTheme> theme_queue;
  std::mutex event_mutex;
  std::deque<OwnedEvent> event_queue;
  std::unique_ptr<EventBatch> out_batch;
  std::mutex input_mutex;
  std::deque<std::pair<PnUiInputEvent, std::string>> input_queue;
  std::atomic<bool> drain_scheduled{false};
  NSTimer* frame_timer = nil;
  uint64_t last_present_ns = 0;

  std::mutex web_wait_mutex;
  std::condition_variable web_wait_cv;
  uint64_t next_web_request_id = 1;
  std::unordered_map<uint64_t, WebReply> web_waiters;
  std::vector<EventHotKeyRef> hotkeys;
  std::unordered_map<int, EventHotKeyRef> hotkey_map;
};

namespace {

std::mutex g_hosts_mutex;
std::vector<PnHost*> g_hosts;
std::atomic<bool> g_app_quitting{false};
std::atomic<int> g_live_windows{0};
std::mutex g_web_event_mutex;
std::deque<OwnedWebEvent> g_web_event_queue;
std::unique_ptr<WebEventBatchStorage> g_web_out_batch;

void push_web_event(PnHost* host, OwnedWebEvent event) {
  if (!event.window && host) event.window = host->window_handle;
  std::lock_guard<std::mutex> lock(g_web_event_mutex);
  g_web_event_queue.push_back(std::move(event));
}

PnStatus sync_on_main(const std::function<PnStatus()>& operation,
                      double timeout_seconds = 10.0) {
  if (NSThread.isMainThread) {
    @try {
      return operation();
    } @catch (NSException* exception) {
      std::fprintf(stderr, "macOS host operation failed: %s\n",
                   exception.reason.UTF8String);
      return PN_E_DEVICE_LOST;
    }
  }
  auto work = std::make_shared<std::function<PnStatus()>>(operation);
  auto done = std::make_shared<std::atomic<bool>>(false);
  auto status = std::make_shared<std::atomic<PnStatus>>(PN_E_DEVICE_LOST);
  dispatch_async(dispatch_get_main_queue(), ^{
    @try {
      status->store((*work)());
    } @catch (NSException* exception) {
      std::fprintf(stderr, "macOS host operation failed: %s\n",
                   exception.reason.UTF8String);
      status->store(PN_E_DEVICE_LOST);
    }
    done->store(true);
  });
  auto deadline = std::chrono::steady_clock::now() +
                  std::chrono::milliseconds(static_cast<int64_t>(timeout_seconds * 1000.0));
  while (!done->load() &&
         (timeout_seconds <= 0 || std::chrono::steady_clock::now() < deadline)) {
    std::this_thread::sleep_for(std::chrono::milliseconds(2));
  }
  return done->load() ? status->load() : PN_E_DEVICE_LOST;
}

void clear_host_error(PnHost* host) {
  if (!host) return;
  std::lock_guard<std::mutex> lock(host->last_error_mutex);
  host->last_error_status = PN_OK;
  host->last_error_message.clear();
}

void record_host_error(PnHost* host, PnStatus status, const std::string& message) {
  if (!host) return;
  std::lock_guard<std::mutex> lock(host->last_error_mutex);
  if (status < 0) {
    host->last_error_status = status;
    host->last_error_message = message.empty()
                                   ? "native UI operation failed"
                                   : message;
  } else {
    host->last_error_status = PN_OK;
    host->last_error_message.clear();
  }
}

PnStatus status_on_ui(PnHost* host, const std::function<PnStatus()>& operation,
                      double timeout_seconds = 5.0) {
  if (!host || host->quitting.load()) return PN_E_DEVICE_LOST;
  return sync_on_main(operation, timeout_seconds);
}

[[maybe_unused]] bool run_on_ui(PnHost* host, const std::function<PnStatus()>& operation,
                                double timeout_seconds = 5.0) {
  return status_on_ui(host, operation, timeout_seconds) >= 0;
}

void drain_native_events(PnHost* host) {
  if (!host || !host->ctx) return;
  for (;;) {
    const PnUiEvent* source = nullptr;
    if (pn_ui_next_event(host->ctx, &source) != PN_OK || !source) break;
    OwnedEvent owned;
    owned.event = *source;
    if (source->value.type == PN_VALUE_STRING && source->value.data.string.data) {
      owned.text.assign(source->value.data.string.data,
                        source->value.data.string.size);
      owned.event.value.data.string.data = nullptr;
    }
    {
      std::lock_guard<std::mutex> lock(host->event_mutex);
      host->event_queue.push_back(std::move(owned));
    }
    pn_ui_event_release(host->ctx, source);
  }
}

void cancel_frame_timer(PnHost* host) {
  if (!host || !host->frame_timer) return;
  [host->frame_timer invalidate];
  host->frame_timer = nil;
}

void schedule_frame(PnHost* host, uint64_t next_ns, bool restart = false);

PnStatus render_frame(PnHost* host, PnUiFrameResult* frame) {
  uint64_t start_ns = now_ns();
  PnUiError error{};
  error.struct_size = sizeof(error);
  PnStatus st = pn_ui_frame(host->ctx, start_ns, frame, &error);
  if (st >= 0) {
    uint64_t elapsed_ns = now_ns() - start_ns;
    if (frame->flags & PN_FRAME_PRESENTED) host->last_present_ns = now_ns();
    drain_native_events(host);
    uint64_t delay_ns = 0;
    if (frame->next_frame_ns) {
      delay_ns = frame->next_frame_ns > elapsed_ns
                     ? frame->next_frame_ns - elapsed_ns
                     : 1000000ull;
    }
    schedule_frame(host, delay_ns, true);
  }
  return st;
}

void schedule_frame(PnHost* host, uint64_t next_ns, bool restart) {
  if (!host) return;
  if (!NSThread.isMainThread) {
    dispatch_async(dispatch_get_main_queue(), ^{
      schedule_frame(host, next_ns, restart);
    });
    return;
  }
  if (!next_ns || host->closed || host->quitting.load() || !host->ctx ||
      host->webview) {
    cancel_frame_timer(host);
    return;
  }
  NSTimeInterval delay = std::min(60.0, std::max(0.001, next_ns / 1.0e9));
  NSDate* fire_date = [NSDate dateWithTimeIntervalSinceNow:delay];
  if (!restart && host->frame_timer && host->frame_timer.valid) {
    NSDate* current_fire = host->frame_timer.fireDate;
    if (current_fire && [current_fire timeIntervalSinceDate:fire_date] < 0.001) {
      return;
    }
  }
  cancel_frame_timer(host);
  NSTimer* timer = [[NSTimer alloc] initWithFireDate:fire_date
                                           interval:0
                                            repeats:NO
                                              block:^(NSTimer* t) {
    if (host->frame_timer == t) host->frame_timer = nil;
    [t invalidate];
    if (host->closed || host->quitting.load() || !host->ctx || host->webview) {
      return;
    }
    PnUiFrameResult frame{};
    frame.struct_size = sizeof(frame);
    render_frame(host, &frame);
  }];
  host->frame_timer = timer;
  [[NSRunLoop mainRunLoop] addTimer:timer forMode:NSRunLoopCommonModes];
  [[NSRunLoop mainRunLoop] addTimer:timer forMode:NSEventTrackingRunLoopMode];
}

void do_frame(PnHost* host) {
  if (!host || !host->ctx || host->closed || host->webview || host->quitting.load()) {
    return;
  }
  PnUiFrameResult frame{};
  frame.struct_size = sizeof(frame);
  render_frame(host, &frame);
}

void apply_feedback(PnHost* host, const PnUiFeedback& feedback) {
  if (!host || !host->ctx) return;
  if ((feedback.flags & PN_FEEDBACK_NEEDS_FRAME) && host->window) {
    pn_ui_request_redraw(host->ctx);
  }
  switch (feedback.cursor) {
    case PN_CURSOR_POINTER: [NSCursor.pointingHandCursor set]; break;
    case PN_CURSOR_TEXT: [NSCursor.IBeamCursor set]; break;
    case PN_CURSOR_RESIZE_H: [NSCursor.resizeLeftRightCursor set]; break;
    case PN_CURSOR_RESIZE_V: [NSCursor.resizeUpDownCursor set]; break;
    default: [NSCursor.arrowCursor set]; break;
  }
  schedule_frame(host, feedback.next_frame_ns);
}

void send_input(PnHost* host, PnUiInputEvent event, const std::string& text = {}) {
  if (!host || !host->ctx || host->closed || host->webview || host->quitting.load()) return;
  event.struct_size = sizeof(event);
  if (!event.timestamp_ns) event.timestamp_ns = now_ns();
  event.text.data = text.empty() ? nullptr : text.data();
  event.text.size = text.size();
  PnUiFeedback feedback{};
  feedback.struct_size = sizeof(feedback);
  PnUiError error{};
  error.struct_size = sizeof(error);
  if (pn_ui_input(host->ctx, &event, &feedback, &error) >= 0) {
    apply_feedback(host, feedback);
    drain_native_events(host);
  }
}

void view_event_callback(void* user, int32_t type, float x, float y, float w,
                         float h, uint32_t key, uint32_t modifiers,
                         const char* text, size_t text_size) {
  auto* host = static_cast<PnHost*>(user);
  if (!host || host->closed || host->quitting.load() || host->webview || !host->ctx) return;
  if (type == PN_VIEW_DRAW) {
    if (host->frame_timer && host->frame_timer.valid && host->last_present_ns &&
        now_ns() - host->last_present_ns < 8000000ull) {
      return;
    }
    do_frame(host);
    return;
  }
  if (type == PN_VIEW_RESIZE) {
    host->scale = w > 0 ? w : 1.0f;
    PnUiError error{};
    error.struct_size = sizeof(error);
    pn_ui_resize(host->ctx, std::max(1u, static_cast<uint32_t>(std::lround(x))),
                 std::max(1u, static_cast<uint32_t>(std::lround(y))),
                 host->scale, &error);
    do_frame(host);
    return;
  }
  PnUiInputEvent event{};
  event.x = x;
  event.y = y;
  event.delta_x = (type == PN_VIEW_WHEEL) ? w : 0.0f;
  event.delta_y = (type == PN_VIEW_WHEEL) ? h : 0.0f;
  event.key = key;
  event.modifiers = modifiers;
  event.pointer_id = 1;
  switch (type) {
    case PN_VIEW_POINTER_DOWN: event.type = PN_INPUT_POINTER_DOWN; event.button = key ? key : 1; break;
    case PN_VIEW_POINTER_MOVE: event.type = PN_INPUT_POINTER_MOVE; break;
    case PN_VIEW_POINTER_UP: event.type = PN_INPUT_POINTER_UP; event.button = key ? key : 1; break;
    case PN_VIEW_POINTER_CANCEL: event.type = PN_INPUT_POINTER_CANCEL; break;
    case PN_VIEW_KEY_DOWN: event.type = PN_INPUT_KEY_DOWN; break;
    case PN_VIEW_KEY_UP: event.type = PN_INPUT_KEY_UP; break;
    case PN_VIEW_TEXT: event.type = PN_INPUT_TEXT; break;
    case PN_VIEW_COMPOSITION: event.type = PN_INPUT_COMPOSITION; break;
    case PN_VIEW_WHEEL: event.type = PN_INPUT_WHEEL; break;
    default: return;
  }
  send_input(host, event, text ? std::string(text, text_size) : std::string());
}

void drain_apply(PnHost* host) {
  if (!host || !host->ctx || host->closed || host->webview || host->quitting.load()) return;
  std::vector<std::vector<uint8_t>> chunks;
  {
    std::lock_guard<std::mutex> lock(host->apply_mutex);
    chunks.swap(host->apply_queue);
  }
  std::vector<PnUiTheme> themes;
  {
    std::lock_guard<std::mutex> lock(host->theme_mutex);
    themes.swap(host->theme_queue);
  }
  for (const auto& theme : themes) {
    PnUiTheme t = theme;
    t.struct_size = sizeof(t);
    pn_ui_set_theme(host->ctx, &t);
  }
  bool any = !themes.empty();
  uint64_t next_ns = 0;
  for (const auto& chunk : chunks) {
    PnUiUpdateResult result{};
    result.struct_size = sizeof(result);
    PnUiError error{};
    error.struct_size = sizeof(error);
    if (pn_ui_apply(host->ctx, chunk.data(), chunk.size(), &result, &error) < 0) {
      std::fprintf(stderr, "pn_ui_apply failed: %s\n", error.message);
    } else {
      any = any || result.change_flags != 0;
      if (result.next_frame_ns &&
          (!next_ns || result.next_frame_ns < next_ns)) {
        next_ns = result.next_frame_ns;
      }
    }
  }
  if (any && next_ns && host->frame_timer && host->frame_timer.valid) {
    drain_native_events(host);
    schedule_frame(host, next_ns);
  } else if (any) {
    do_frame(host);
  } else {
    drain_native_events(host);
  }
}

void drain_inputs(PnHost* host) {
  std::deque<std::pair<PnUiInputEvent, std::string>> pending;
  {
    std::lock_guard<std::mutex> lock(host->input_mutex);
    pending.swap(host->input_queue);
  }
  for (auto& item : pending) send_input(host, item.first, item.second);
}

void drain_host_queues(PnHost* host) {
  if (!host || !host->ctx || host->webview) return;
  drain_inputs(host);
  drain_apply(host);
}

void schedule_drain(PnHost* host) {
  if (!host || host->quitting.load()) return;
  if (host->drain_scheduled.exchange(true)) return;
  dispatch_async(dispatch_get_main_queue(), ^{
    host->drain_scheduled.store(false);
    drain_host_queues(host);
  });
}

void stop_running_app() {
  if (!NSThread.isMainThread) {
    dispatch_async(dispatch_get_main_queue(), ^{ stop_running_app(); });
    return;
  }
  [NSApp stop:nil];
  [NSApp postEvent:[NSEvent otherEventWithType:NSEventTypeApplicationDefined
                                     location:NSZeroPoint
                                modifierFlags:0
                                    timestamp:0
                                 windowNumber:0
                                      context:nil
                                      subtype:0
                                        data1:0
                                        data2:0]
           atStart:YES];
}

void close_window_teardown(PnHost* host, bool close_window);
PnStatus create_webview_impl(PnHost* host, const char* url, int devtools,
                             int context_menus, const char* bridge,
                             const char* scheme, int background);

}  // namespace

@interface PnWindowDelegate : NSObject <NSWindowDelegate>
@property(nonatomic, assign) PnHost* host;
- (instancetype)initWithHost:(PnHost*)host;
@end

@interface PnMenuHandler : NSObject
@property(nonatomic, assign) PnHost* host;
- (instancetype)initWithHost:(PnHost*)host;
- (void)run:(id)sender;
- (void)quit:(id)sender;
- (void)tray:(id)sender;
@end

@interface PnPopupHandler : NSObject
@property(nonatomic, assign) NSInteger selectedTag;
- (void)run:(id)sender;
@end

@implementation PnPopupHandler
- (void)run:(id)sender {
  self.selectedTag = [sender tag];
}
@end

@interface PnWebDelegate : NSObject <WKNavigationDelegate, WKUIDelegate,
                                     WKScriptMessageHandler, WKURLSchemeHandler>
@property(nonatomic, assign) PnHost* host;
- (instancetype)initWithHost:(PnHost*)host;
@end

@implementation PnWindowDelegate
- (instancetype)initWithHost:(PnHost*)host {
  self = [super init];
  if (self) _host = host;
  return self;
}
- (BOOL)windowShouldClose:(NSWindow*)sender {
  (void)sender;
  PnHost* host = self.host;
  if (!host || host->quitting.load() || g_app_quitting.load()) return YES;
  if (host->close_interception.load()) {
    OwnedWebEvent event;
    event.type = PN_HOST_CLOSE_REQUESTED;
    event.window = host->window_handle;
    push_web_event(host, std::move(event));
    return NO;
  }
  return YES;
}
- (void)windowWillClose:(NSNotification*)notification {
  (void)notification;
  close_window_teardown(self.host, false);
}
- (void)windowDidBecomeKey:(NSNotification*)notification {
  (void)notification;
  if (self.host && self.host->ctx && !self.host->webview) {
    PnUiInputEvent event{};
    event.type = PN_INPUT_FOCUS_IN;
    send_input(self.host, event);
  }
}
- (void)windowDidResignKey:(NSNotification*)notification {
  (void)notification;
  if (self.host && self.host->ctx && !self.host->webview) {
    PnUiInputEvent event{};
    event.type = PN_INPUT_FOCUS_OUT;
    send_input(self.host, event);
  }
}
@end

@implementation PnMenuHandler
- (instancetype)initWithHost:(PnHost*)host {
  self = [super init];
  if (self) _host = host;
  return self;
}
- (void)run:(id)sender {
  if (!self.host) return;
  OwnedWebEvent event;
  event.type = PN_HOST_MENU_COMMAND;
  event.window = self.host->window_handle;
  event.text = std::to_string([sender tag]);
  push_web_event(self.host, std::move(event));
}
- (void)quit:(id)sender {
  (void)sender;
  pn_host_post_quit(self.host);
}
- (void)tray:(id)sender {
  (void)sender;
  if (!self.host) return;
  NSEventType type = NSApp.currentEvent ? NSApp.currentEvent.type : NSEventTypeLeftMouseUp;
  OwnedWebEvent event;
  event.type = PN_HOST_TRAY_ICON;
  event.window = self.host->window_handle;
  event.text = (type == NSEventTypeRightMouseUp || type == NSEventTypeRightMouseDown)
                   ? "517"
                   : "514";
  push_web_event(self.host, std::move(event));
}
@end

@implementation PnSplashView
- (instancetype)initWithFrame:(NSRect)frame title:(NSString*)title
                     subtitle:(NSString*)subtitle {
  self = [super initWithFrame:frame];
  if (self) {
    self.wantsLayer = YES;
    self.layer.backgroundColor = [NSColor colorWithCalibratedRed:0.96 green:0.97 blue:0.98 alpha:1].CGColor;
    _title_label = [NSTextField labelWithString:title ?: @""];
    _title_label.font = [NSFont boldSystemFontOfSize:24];
    _title_label.alignment = NSTextAlignmentCenter;
    _title_label.frame = NSMakeRect(20, frame.size.height / 2 + 4, frame.size.width - 40, 34);
    _title_label.autoresizingMask = NSViewMinYMargin | NSViewMaxYMargin | NSViewWidthSizable;
    [self addSubview:_title_label];
    _subtitle_label = [NSTextField labelWithString:subtitle ?: @""];
    _subtitle_label.font = [NSFont systemFontOfSize:13];
    _subtitle_label.textColor = NSColor.secondaryLabelColor;
    _subtitle_label.alignment = NSTextAlignmentCenter;
    _subtitle_label.frame = NSMakeRect(20, frame.size.height / 2 - 28, frame.size.width - 40, 24);
    _subtitle_label.autoresizingMask = NSViewMinYMargin | NSViewMaxYMargin | NSViewWidthSizable;
    [self addSubview:_subtitle_label];
    _spinner = [[NSProgressIndicator alloc] initWithFrame:NSMakeRect(frame.size.width / 2 - 12, frame.size.height / 2 - 72, 24, 24)];
    _spinner.style = NSProgressIndicatorStyleSpinning;
    _spinner.autoresizingMask = NSViewMinXMargin | NSViewMaxXMargin | NSViewMinYMargin | NSViewMaxYMargin;
    [_spinner startAnimation:nil];
    [self addSubview:_spinner];
  }
  return self;
}
@end

@implementation PnWebDelegate
- (instancetype)initWithHost:(PnHost*)host {
  self = [super init];
  if (self) _host = host;
  return self;
}

- (void)userContentController:(WKUserContentController*)controller
      didReceiveScriptMessage:(WKScriptMessage*)message {
  (void)controller;
  PnHost* host = self.host;
  if (!host || host->quitting.load()) return;
  OwnedWebEvent event;
  event.type = PN_HOST_WEB_MESSAGE;
  event.window = host->window_handle;
  id body = message.body;
  if ([body isKindOfClass:NSString.class]) {
    event.text = utf8(body);
  } else if ([body isKindOfClass:NSNumber.class]) {
    event.text = utf8(json_string(body));
  } else {
    NSString* json = nil;
    if ([NSJSONSerialization isValidJSONObject:body]) {
      NSData* data = [NSJSONSerialization dataWithJSONObject:body options:0 error:nil];
      if (data) json = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    }
    event.text = utf8(json ?: [body description]);
  }
  NSURL* url = message.frameInfo.request.URL;
  event.source = url ? utf8(url.absoluteString) : "";
  push_web_event(host, std::move(event));
}

- (void)webView:(WKWebView*)webView
    decidePolicyForNavigationAction:(WKNavigationAction*)action
                    decisionHandler:(void (^)(WKNavigationActionPolicy))decisionHandler {
  (void)webView;
  PnHost* host = self.host;
  NSString* uri_string = action.request.URL.absoluteString;
  if (!action.targetFrame) {
    OwnedWebEvent event;
    event.type = PN_HOST_WEB_NEW_WINDOW;
    event.window = host ? host->window_handle : nullptr;
    event.text = utf8(uri_string);
    push_web_event(host, std::move(event));
    decisionHandler(WKNavigationActionPolicyCancel);
    return;
  }
  if (!action.targetFrame.mainFrame || !host) {
    decisionHandler(WKNavigationActionPolicyAllow);
    return;
  }
  if (host->quitting.load()) {
    decisionHandler(WKNavigationActionPolicyCancel);
    return;
  }

  int allow = 1;
  uint64_t request_id = 0;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    request_id = host->next_web_request_id++;
    if (!request_id) request_id = host->next_web_request_id++;
    host->web_waiters[request_id] = WebReply{};
  }
  OwnedWebEvent event;
  event.type = PN_HOST_WEB_NAVIGATION_STARTING;
  event.window = host->window_handle;
  event.text = utf8(uri_string);
  event.source = event.text;
  event.request_id = request_id;
  push_web_event(host, std::move(event));

  std::unique_lock<std::mutex> lock(host->web_wait_mutex);
  host->web_wait_cv.wait_for(lock, std::chrono::milliseconds(2000), [&] {
    auto it = host->web_waiters.find(request_id);
    return host->quitting.load() || (it != host->web_waiters.end() && it->second.done);
  });
  auto it = host->web_waiters.find(request_id);
  if (it != host->web_waiters.end() && it->second.done) allow = it->second.allow;
  host->web_waiters.erase(request_id);
  lock.unlock();
  decisionHandler(allow ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}

- (void)webView:(WKWebView*)webView didFinishNavigation:(WKNavigation*)navigation {
  (void)navigation;
  PnHost* host = self.host;
  if (!host) return;
  OwnedWebEvent event;
  event.type = PN_HOST_WEB_NAVIGATION_COMPLETED;
  event.window = host->window_handle;
  event.text = webView.URL ? utf8(webView.URL.absoluteString) : "";
  push_web_event(host, std::move(event));
}

- (WKWebView*)webView:(WKWebView*)webView
    createWebViewWithConfiguration:(WKWebViewConfiguration*)configuration
               forNavigationAction:(WKNavigationAction*)action
                    windowFeatures:(WKWindowFeatures*)windowFeatures {
  (void)webView;
  (void)configuration;
  (void)windowFeatures;
  OwnedWebEvent event;
  event.type = PN_HOST_WEB_NEW_WINDOW;
  event.window = self.host ? self.host->window_handle : nullptr;
  event.text = utf8(action.request.URL.absoluteString);
  push_web_event(self.host, std::move(event));
  return nil;
}

- (void)webView:(WKWebView*)webView
    startURLSchemeTask:(id<WKURLSchemeTask>)task {
  (void)webView;
  PnHost* host = self.host;
  if (!host) return;
  uint64_t request_id = 0;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    request_id = host->next_web_request_id++;
    if (!request_id) request_id = host->next_web_request_id++;
    host->web_waiters[request_id] = WebReply{};
  }
  OwnedWebEvent event;
  event.type = PN_HOST_WEB_RESOURCE_REQUESTED;
  event.window = host->window_handle;
  event.text = utf8(task.request.URL.absoluteString);
  event.request_id = request_id;
  push_web_event(host, std::move(event));

  std::unique_lock<std::mutex> lock(host->web_wait_mutex);
  host->web_wait_cv.wait_for(lock, std::chrono::milliseconds(3000), [&] {
    auto it = host->web_waiters.find(request_id);
    return host->quitting.load() || (it != host->web_waiters.end() && it->second.done);
  });
  WebReply reply;
  auto it = host->web_waiters.find(request_id);
  if (it != host->web_waiters.end()) reply = it->second;
  host->web_waiters.erase(request_id);
  lock.unlock();

  if (!reply.done) reply.status = 500;
  NSMutableDictionary<NSString*, NSString*>* fields = [NSMutableDictionary dictionary];
  for (NSString* line in [ns_string(reply.headers.c_str()) componentsSeparatedByString:@"\n"]) {
    NSRange colon = [line rangeOfString:@":"];
    if (colon.location == NSNotFound) continue;
    NSString* key = [line substringToIndex:colon.location];
    NSString* value = [[line substringFromIndex:colon.location + 1]
        stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if (key.length) fields[key] = value;
  }
  if (!fields[@"Content-Type"]) fields[@"Content-Type"] = @"application/octet-stream";
  if (!fields[@"Cache-Control"]) fields[@"Cache-Control"] = @"no-cache";
  NSInteger status = reply.status > 0 ? reply.status : 500;
  NSData* body = nil;
  if (!reply.file_path.empty()) {
    body = [NSData dataWithContentsOfFile:ns_string(reply.file_path.c_str())];
    if (!body) status = 404;
  }
  if (!body) body = [NSData data];
  NSHTTPURLResponse* response = [[NSHTTPURLResponse alloc]
      initWithURL:task.request.URL
       statusCode:status
      HTTPVersion:@"HTTP/1.1"
     headerFields:fields];
  @try {
    [task didReceiveResponse:response];
    [task didReceiveData:body];
    [task didFinish];
  } @catch (NSException*) {
  }
}

- (void)webView:(WKWebView*)webView stopURLSchemeTask:(id<WKURLSchemeTask>)task {
  (void)webView;
  (void)task;
}
@end

namespace {

void stop_splash(PnHost* host) {
  if (!host || !host->splash) return;
  [host->splash.spinner stopAnimation:nil];
  [host->splash removeFromSuperview];
  host->splash = nil;
}

void apply_webview_glass_background(PnHost* host) {
  if (!host || !host->webview || !host->glass_view) return;
  @try { [host->webview setValue:@NO forKey:@"drawsBackground"]; } @catch (NSException*) {}
  @try { [host->webview setValue:[NSColor clearColor] forKey:@"backgroundColor"]; } @catch (NSException*) {}
  if (@available(macOS 12.0, *)) {
    host->webview.underPageBackgroundColor = [NSColor clearColor];
  }
}

PnStatus apply_window_material_impl(PnHost* host, std::string material) {
  if (!host || !host->window) return PN_E_DEVICE_LOST;
  NSWindow* window = host->window;
  for (char& ch : material) {
    if (ch >= 'A' && ch <= 'Z') ch = static_cast<char>(ch - 'A' + 'a');
  }
  if (material.empty() || material == "none" || material == "off") {
    if (host->glass_view) {
      [host->glass_view removeFromSuperview];
      host->glass_view = nil;
    }
    host->window_material.clear();
    pn_ui_internal_set_transparent_background(host->ctx, 0);
    if (host->content_container) {
      NSView* target = host->webview ?: host->native_content;
      NSRect frame = window.contentView.bounds;
      if (target && target.superview == host->content_container) {
        [target removeFromSuperview];
        window.contentView = target;
        target.frame = frame;
        target.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
      }
      host->content_container = nil;
    }
    window.opaque = YES;
    window.backgroundColor = [NSColor windowBackgroundColor];
    if (window.styleMask & NSWindowStyleMaskTitled) {
      window.titlebarAppearsTransparent = NO;
      window.titleVisibility = NSWindowTitleVisible;
      if (@available(macOS 11.0, *)) window.titlebarSeparatorStyle = NSTitlebarSeparatorStyleAutomatic;
      window.styleMask &= ~NSWindowStyleMaskFullSizeContentView;
    }
    if (host->webview) {
      @try { [host->webview setValue:@YES forKey:@"drawsBackground"]; } @catch (NSException*) {}
    }
    pn_ui_request_redraw(host->ctx);
    do_frame(host);
    return PN_OK;
  }

  if (material != "glass" && material != "glass-clear" && material != "vibrancy") {
    return PN_E_INVALID_ARGUMENT;
  }

  if (!host->content_container) {
    NSView* current = window.contentView;
    if (!current) return PN_E_DEVICE_LOST;
    NSView* container = [[NSView alloc] initWithFrame:current.bounds];
    container.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    window.contentView = container;
    current.frame = container.bounds;
    current.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    [container addSubview:current];
    host->content_container = container;
  }

  if (host->glass_view) {
    [host->glass_view removeFromSuperview];
    host->glass_view = nil;
  }
  NSView* container = host->content_container;
  NSView* glass = nil;
  Class glass_cls = NSClassFromString(@"NSGlassEffectView");
  if (material != "vibrancy" && glass_cls) {
    if (@available(macOS 26.0, *)) {
      NSView* g = [[glass_cls alloc] initWithFrame:container.bounds];
      [g setValue:@(material == "glass-clear" ? 1 : 0) forKey:@"style"];
      [g setValue:@0.0 forKey:@"cornerRadius"];
      glass = g;
    }
  }
  if (!glass) {
    NSVisualEffectView* ve = [[NSVisualEffectView alloc] initWithFrame:container.bounds];
    ve.material = material == "vibrancy"
                      ? NSVisualEffectMaterialSidebar
                      : NSVisualEffectMaterialUnderWindowBackground;
    ve.blendingMode = NSVisualEffectBlendingModeBehindWindow;
    ve.state = NSVisualEffectStateActive;
    glass = ve;
  }
  glass.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
  NSView* anchor = nil;
  for (NSView* subview in container.subviews) {
    if (subview != glass) {
      anchor = subview;
      break;
    }
  }
  if (anchor) {
    [container addSubview:glass positioned:NSWindowBelow relativeTo:anchor];
  } else {
    [container addSubview:glass];
  }
  host->glass_view = glass;
  host->window_material = material;

  pn_ui_internal_set_transparent_background(host->ctx, 1);
  window.opaque = NO;
  window.backgroundColor = [NSColor clearColor];
  if (window.styleMask & NSWindowStyleMaskTitled) {
    window.titlebarAppearsTransparent = YES;
    window.titleVisibility = NSWindowTitleHidden;
    window.styleMask |= NSWindowStyleMaskFullSizeContentView;
    if (@available(macOS 11.0, *)) window.titlebarSeparatorStyle = NSTitlebarSeparatorStyleNone;
  }
  apply_webview_glass_background(host);
  pn_ui_request_redraw(host->ctx);
  do_frame(host);
  return PN_OK;
}

void close_webview_impl(PnHost* host) {
  if (!host || !host->webview) return;
  WKWebView* view = host->webview;
  host->webview = nil;
  view.navigationDelegate = nil;
  view.UIDelegate = nil;
  [view.configuration.userContentController removeScriptMessageHandlerForName:@"pywing"];
  [view stopLoading];
  [view removeFromSuperview];
  host->web_delegate = nil;
  host->webview_background = false;
  if (host->window && host->native_content && !host->closed) {
    if (host->content_container) {
      if (host->native_content.superview != host->content_container) {
        [host->content_container addSubview:host->native_content];
      }
      host->native_content.hidden = NO;
    } else {
      [host->window setContentView:host->native_content];
    }
    pn_ui_request_redraw(host->ctx);
    do_frame(host);
  }
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    host->web_wait_cv.notify_all();
  }
}

NSMenu* menu_from_json(id entries, NSObject* handler, int depth = 0) {
  if (![entries isKindOfClass:NSArray.class] || depth > 8) return nil;
  NSMenu* menu = [[NSMenu alloc] initWithTitle:@""];
  menu.autoenablesItems = NO;
  for (id raw in (NSArray*)entries) {
    if (raw == NSNull.null || ([raw isKindOfClass:NSDictionary.class] && [raw[@"separator"] boolValue])) {
      [menu addItem:NSMenuItem.separatorItem];
      continue;
    }
    if (![raw isKindOfClass:NSDictionary.class]) continue;
    NSDictionary* item_json = raw;
    NSString* title = json_string(item_json[@"text"] ?: item_json[@"label"]) ?: @"";
    NSMenuItem* item = [[NSMenuItem alloc] initWithTitle:title action:nil keyEquivalent:@""];
    item.enabled = ![item_json[@"enabled"] isKindOfClass:NSNumber.class] || [item_json[@"enabled"] boolValue];
    item.state = [item_json[@"checked"] boolValue] ? NSControlStateValueOn : NSControlStateValueOff;
    NSString* key_eq = json_string(item_json[@"keyEquivalent"]);
    if (key_eq.length) {
      item.keyEquivalent = key_eq.lowercaseString;
      item.keyEquivalentModifierMask = NSEventModifierFlagCommand;
    }
    NSArray* children = item_json[@"items"];
    if ([children isKindOfClass:NSArray.class]) {
      item.submenu = menu_from_json(children, handler, depth + 1);
      item.enabled = ![item_json[@"enabled"] isKindOfClass:NSNumber.class] || [item_json[@"enabled"] boolValue];
    } else {
      item.tag = [item_json[@"id"] integerValue];
      item.target = handler;
      item.action = @selector(run:);
    }
    [menu addItem:item];
  }
  return menu;
}

NSMenuItem* responder_item(NSString* title, SEL action, NSString* key) {
  return [[NSMenuItem alloc] initWithTitle:title action:action keyEquivalent:key ?: @""];
}

NSMenu* edit_menu() {
  NSMenu* menu = [[NSMenu alloc] initWithTitle:@"Edit"];
  [menu addItem:responder_item(@"Undo", @selector(undo:), @"z")];
  NSMenuItem* redo = responder_item(@"Redo", @selector(redo:), @"z");
  redo.keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagShift;
  [menu addItem:redo];
  [menu addItem:NSMenuItem.separatorItem];
  [menu addItem:responder_item(@"Cut", @selector(cut:), @"x")];
  [menu addItem:responder_item(@"Copy", @selector(copy:), @"c")];
  [menu addItem:responder_item(@"Paste", @selector(paste:), @"v")];
  [menu addItem:responder_item(@"Select All", @selector(selectAll:), @"a")];
  return menu;
}

NSMenu* window_menu() {
  NSMenu* menu = [[NSMenu alloc] initWithTitle:@"Window"];
  [menu addItem:responder_item(@"Minimize", @selector(performMiniaturize:), @"m")];
  [menu addItem:responder_item(@"Zoom", @selector(performZoom:), @"")];
  [menu addItem:NSMenuItem.separatorItem];
  [menu addItem:responder_item(@"Close Window", @selector(performClose:), @"w")];
  return menu;
}

void augment_app_menu(NSMenu* menu, PnMenuHandler* handler) {
  NSString* title = NSProcessInfo.processInfo.processName ?: @"pywing";
  NSMenuItem* about = [[NSMenuItem alloc] initWithTitle:[@"About " stringByAppendingString:title]
                                                action:@selector(orderFrontStandardAboutPanel:)
                                         keyEquivalent:@""];
  [menu insertItem:about atIndex:0];
  [menu insertItem:NSMenuItem.separatorItem atIndex:1];
  [menu insertItem:responder_item([@"Hide " stringByAppendingString:title], @selector(hide:), @"h") atIndex:2];
  NSMenuItem* others = responder_item(@"Hide Others", @selector(hideOtherApplications:), @"h");
  others.keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagOption;
  [menu insertItem:others atIndex:3];
  [menu insertItem:responder_item(@"Show All", @selector(unhideAllApplications:), @"") atIndex:4];
  BOOL has_quit = NO;
  for (NSMenuItem* item in menu.itemArray) {
    if ([item.title.lowercaseString hasPrefix:@"quit"]) has_quit = YES;
  }
  if (!has_quit) {
    [menu addItem:NSMenuItem.separatorItem];
    NSMenuItem* quit = [[NSMenuItem alloc] initWithTitle:[@"Quit " stringByAppendingString:title]
                                                 action:@selector(quit:)
                                          keyEquivalent:@"q"];
    quit.target = handler;
    [menu addItem:quit];
  }
}

void install_main_menu(PnHost* host, NSArray* payload) {
  PnMenuHandler* handler = [[PnMenuHandler alloc] initWithHost:host];
  NSMenu* root = [[NSMenu alloc] initWithTitle:@""];
  if (payload.count) {
    for (id row in payload) {
      if (![row isKindOfClass:NSDictionary.class]) continue;
      NSMenu* submenu = menu_from_json(row[@"items"] ?: @[], handler);
      if (!submenu) continue;
      NSString* title = json_string(row[@"text"]) ?: @"Menu";
      submenu.title = title;
      NSMenuItem* item = [[NSMenuItem alloc] initWithTitle:title action:nil keyEquivalent:@""];
      item.submenu = submenu;
      [root addItem:item];
    }
    if (root.numberOfItems) {
      NSInteger app_index = NSNotFound;
      NSInteger edit_index = NSNotFound;
      NSInteger window_index = NSNotFound;
      for (NSInteger i = 0; i < root.numberOfItems; ++i) {
        NSString* t = [root itemAtIndex:i].title.lowercaseString;
        if (app_index == NSNotFound && [t isEqualToString:@"app"]) app_index = i;
        if (edit_index == NSNotFound && [t isEqualToString:@"edit"]) edit_index = i;
        if (window_index == NSNotFound && [t isEqualToString:@"window"]) window_index = i;
      }
      if (app_index == NSNotFound || app_index != 0) {
        NSMenuItem* app_item = nil;
        if (app_index != NSNotFound) {
          app_item = [root itemAtIndex:app_index];
          [root removeItemAtIndex:app_index];
        } else {
          app_item = [[NSMenuItem alloc] initWithTitle:@"App" action:nil keyEquivalent:@""];
          app_item.submenu = [[NSMenu alloc] initWithTitle:@"App"];
        }
        [root insertItem:app_item atIndex:0];
        for (NSInteger i = 1; i < root.numberOfItems; ++i) {
          NSString* t = [root itemAtIndex:i].title.lowercaseString;
          if (edit_index == NSNotFound && [t isEqualToString:@"edit"]) edit_index = i;
          if (window_index == NSNotFound && [t isEqualToString:@"window"]) window_index = i;
        }
      }
      NSMenuItem* app_menu_item = [root itemAtIndex:0];
      augment_app_menu(app_menu_item.submenu, handler);
      if (edit_index == NSNotFound) {
        NSMenuItem* edit = [[NSMenuItem alloc] initWithTitle:@"Edit" action:nil keyEquivalent:@""];
        edit.submenu = edit_menu();
        [root insertItem:edit atIndex:std::min<NSInteger>(1, root.numberOfItems)];
        if (window_index != NSNotFound) ++window_index;
      }
      NSMenu* windows = nil;
      if (window_index != NSNotFound && window_index < root.numberOfItems) {
        windows = [root itemAtIndex:window_index].submenu;
        [windows addItem:NSMenuItem.separatorItem];
        [windows addItem:responder_item(@"Minimize", @selector(performMiniaturize:), @"m")];
        [windows addItem:responder_item(@"Close Window", @selector(performClose:), @"w")];
      } else {
        NSMenuItem* item = [[NSMenuItem alloc] initWithTitle:@"Window" action:nil keyEquivalent:@""];
        item.submenu = window_menu();
        windows = item.submenu;
        [root addItem:item];
      }
      NSApp.windowsMenu = windows;
    }
  } else {
    NSMenuItem* app_item = [[NSMenuItem alloc] initWithTitle:@"App" action:nil keyEquivalent:@""];
    app_item.submenu = [[NSMenu alloc] initWithTitle:@"App"];
    augment_app_menu(app_item.submenu, handler);
    [root addItem:app_item];
    NSMenuItem* edit = [[NSMenuItem alloc] initWithTitle:@"Edit" action:nil keyEquivalent:@""];
    edit.submenu = edit_menu();
    [root addItem:edit];
    NSMenuItem* windows = [[NSMenuItem alloc] initWithTitle:@"Window" action:nil keyEquivalent:@""];
    windows.submenu = window_menu();
    [root addItem:windows];
    NSApp.windowsMenu = windows.submenu;
  }
  NSApp.mainMenu = root;
  if (host && host->window) {
    objc_setAssociatedObject(host->window, "pywing.menu.handler", handler,
                             OBJC_ASSOCIATION_RETAIN_NONATOMIC);
  }
}

NSMenuItem* find_menu_item(NSMenu* menu, NSInteger tag) {
  if (!menu) return nil;
  for (NSMenuItem* item in menu.itemArray) {
    if (item.tag == tag && tag != 0) return item;
    if (item.submenu) {
      NSMenuItem* found = find_menu_item(item.submenu, tag);
      if (found) return found;
    }
  }
  return nil;
}

NSArray* normalize_menu_bar_payload(id parsed) {
  if (![parsed isKindOfClass:NSArray.class]) return @[];
  bool flat = false;
  for (id row in (NSArray*)parsed) {
    if ([row isKindOfClass:NSDictionary.class] && row[@"menu"]) { flat = true; break; }
  }
  if (!flat) return parsed;
  NSMutableArray* groups = [NSMutableArray array];
  NSMutableDictionary<NSString*, NSMutableArray*>* by_name = [NSMutableDictionary dictionary];
  for (id row in (NSArray*)parsed) {
    if (![row isKindOfClass:NSDictionary.class]) continue;
    NSString* menu_name = json_string(row[@"menu"]) ?: @"Menu";
    NSMutableArray* items = by_name[menu_name];
    if (!items) {
      items = [NSMutableArray array];
      by_name[menu_name] = items;
      [groups addObject:@{@"text": menu_name, @"items": items}];
    }
    [items addObject:row];
  }
  return groups;
}

void tray_remove_impl(PnHost* host) {
  if (!host || !host->status_item) return;
  [NSStatusBar.systemStatusBar removeStatusItem:host->status_item];
  host->status_item = nil;
}

void unregister_hotkey_id(PnHost* host, int id) {
  auto it = host->hotkey_map.find(id);
  if (it == host->hotkey_map.end()) return;
  EventHotKeyRef ref = it->second;
  UnregisterEventHotKey(ref);
  host->hotkey_map.erase(it);
  auto& vec = host->hotkeys;
  vec.erase(std::remove(vec.begin(), vec.end(), ref), vec.end());
}

void unregister_hotkeys(PnHost* host) {
  if (!host) return;
  for (EventHotKeyRef ref : host->hotkeys) UnregisterEventHotKey(ref);
  host->hotkeys.clear();
  host->hotkey_map.clear();
}

void close_window_teardown(PnHost* host, bool close_window) {
  if (!host) return;
  bool was_counted = host->counted_live;
  NSWindow* window = host->window;
  void* win_handle = host->window_handle ?: (__bridge void*)window;
  host->closed = true;
  host->quitting.store(true);
  [host->frame_timer invalidate];
  host->frame_timer = nil;
  stop_splash(host);
  close_webview_impl(host);
  tray_remove_impl(host);
  unregister_hotkeys(host);
  host->window.delegate = nil;
  host->window_delegate = nil;
  host->native_content = nil;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    host->web_wait_cv.notify_all();
  }
  if (host->ctx) {
    pn_ui_destroy(host->ctx);
    host->ctx = nullptr;
  }
  if (window && close_window) {
    [window close];
  }
  host->window = nil;
  if (was_counted) {
    host->counted_live = false;
    --g_live_windows;
  }
  {
    std::lock_guard<std::mutex> lock(g_hosts_mutex);
    auto it = std::find(g_hosts.begin(), g_hosts.end(), host);
    if (it != g_hosts.end()) g_hosts.erase(it);
  }
  if (!host->closed_event_sent) {
    host->closed_event_sent = true;
    OwnedWebEvent event;
    event.type = PN_HOST_WINDOW_CLOSED;
    event.window = win_handle;
    push_web_event(host, std::move(event));
  }
  if (g_live_windows.load() <= 0 || g_app_quitting.load()) {
    stop_running_app();
  }
}

OSStatus hotkey_handler(EventHandlerCallRef, EventRef event, void* user) {
  (void)user;
  EventHotKeyID hotkey{};
  if (GetEventParameter(event, kEventParamDirectObject, typeEventHotKeyID,
                        nullptr, sizeof(hotkey), nullptr, &hotkey) != noErr) {
    return noErr;
  }
  if (hotkey.signature != 'PYWG') return noErr;
  bool pressed = GetEventKind(event) == kEventHotKeyPressed;
  if (!pressed && GetEventKind(event) != kEventHotKeyReleased) return noErr;
  OwnedWebEvent out;
  out.type = PN_HOST_HOTKEY;
  {
    std::lock_guard<std::mutex> lock(g_hosts_mutex);
    for (PnHost* item : g_hosts) {
      if (item && item->hotkey_map.count(static_cast<int>(hotkey.id))) {
        out.window = item->window_handle;
        break;
      }
    }
  }
  int id = static_cast<int>(hotkey.id);
  out.text = std::to_string(pressed ? id : -id);
  push_web_event(nullptr, std::move(out));
  return noErr;
}

void ensure_hotkey_handler() {
  static EventHandlerRef handler = nullptr;
  if (handler) return;
  EventTypeSpec types[] = {
      {kEventClassKeyboard, kEventHotKeyPressed},
      {kEventClassKeyboard, kEventHotKeyReleased},
  };
  InstallEventHandler(GetApplicationEventTarget(), hotkey_handler, 2, types,
                      nullptr, &handler);
}

uint32_t win_vk_to_carbon(int vk) {
  if (vk >= 0x30 && vk <= 0x39) {
    static const uint32_t digits[] = {29, 18, 19, 20, 21, 23, 22, 26, 28, 25};
    return digits[vk - 0x30];
  }
  if (vk >= 0x41 && vk <= 0x5A) {
    static const uint32_t letters[] = {0, 11, 8, 2, 14, 3, 5, 4, 34, 38, 40, 37, 46, 45, 31, 35, 12, 15, 1, 17, 32, 9, 13, 7, 16, 6};
    return letters[vk - 0x41];
  }
  switch (vk) {
    case 0x20: return kVK_Space;
    case 0x0D: return kVK_Return;
    case 0x09: return kVK_Tab;
    case 0x1B: return kVK_Escape;
    case 0x08: return kVK_Delete;
    case 0x2E: return kVK_ForwardDelete;
    case 0x25: return kVK_LeftArrow;
    case 0x26: return kVK_UpArrow;
    case 0x27: return kVK_RightArrow;
    case 0x28: return kVK_DownArrow;
    case 0x24: return kVK_Home;
    case 0x23: return kVK_End;
    case 0x21: return kVK_PageUp;
    case 0x22: return kVK_PageDown;
    case 0x2D: return kVK_Help;
    case 0xBA: return kVK_ANSI_Semicolon;
    case 0xBB: return kVK_ANSI_Equal;
    case 0xBC: return kVK_ANSI_Comma;
    case 0xBD: return kVK_ANSI_Minus;
    case 0xBE: return kVK_ANSI_Period;
    case 0xBF: return kVK_ANSI_Slash;
    case 0xC0: return kVK_ANSI_Grave;
    case 0xDB: return kVK_ANSI_LeftBracket;
    case 0xDC: return kVK_ANSI_Backslash;
    case 0xDD: return kVK_ANSI_RightBracket;
    case 0xDE: return kVK_ANSI_Quote;
    default: break;
  }
  if (vk >= 0x70 && vk <= 0x7B) {
    static const uint32_t fkeys[] = {kVK_F1, kVK_F2, kVK_F3, kVK_F4, kVK_F5, kVK_F6,
                                     kVK_F7, kVK_F8, kVK_F9, kVK_F10, kVK_F11, kVK_F12};
    return fkeys[vk - 0x70];
  }
  return 0;
}

PnStatus hotkey_register_impl(PnHost* host, int id, int modifiers, int vk) {
  if (!host || id <= 0) return PN_E_INVALID_ARGUMENT;
  uint32_t carbon_mods = 0;
  bool carbon_flags = (modifiers & 0x1B00) != 0;  // cmdKey/shiftKey/optionKey/controlKey
  if (carbon_flags) {
    if (modifiers & cmdKey) carbon_mods |= cmdKey;
    if (modifiers & shiftKey) carbon_mods |= shiftKey;
    if (modifiers & optionKey) carbon_mods |= optionKey;
    if (modifiers & controlKey) carbon_mods |= controlKey;
  } else {
    if (modifiers & 0x0001) carbon_mods |= optionKey;       // MOD_ALT
    if (modifiers & 0x0002) carbon_mods |= controlKey;      // MOD_CONTROL
    if (modifiers & 0x0004) carbon_mods |= shiftKey;        // MOD_SHIFT
    if (modifiers & 0x0008) carbon_mods |= cmdKey;          // MOD_WIN / CMD
  }
  uint32_t keycode = carbon_flags ? static_cast<uint32_t>(vk) : win_vk_to_carbon(vk);
  if (carbon_flags && vk < 0) return PN_E_INVALID_ARGUMENT;
  if (!keycode && vk != kVK_ANSI_A) {
    if (!carbon_flags && vk >= 0 && vk < 128) keycode = static_cast<uint32_t>(vk);
    else return PN_E_INVALID_ARGUMENT;
  }

  ensure_hotkey_handler();
  unregister_hotkey_id(host, id);
  EventHotKeyID hotkey{'PYWG', static_cast<UInt32>(id)};
  EventHotKeyRef ref = nullptr;
  OSStatus status = RegisterEventHotKey(keycode, carbon_mods, hotkey,
                                        GetApplicationEventTarget(), 0, &ref);
  if (status != noErr || !ref) {
    std::fprintf(stderr, "RegisterEventHotKey failed id=%d status=%d\n", id, status);
    return PN_E_DEVICE_LOST;
  }
  host->hotkey_map[id] = ref;
  host->hotkeys.push_back(ref);
  return PN_OK;
}

PnStatus create_webview_impl(PnHost* host, const char* url, int devtools,
                             int context_menus, const char* bridge,
                             const char* scheme, int background) {
  if (!host || !host->window) return PN_E_INVALID_ARGUMENT;
  if (host->webview) return PN_OK;
  stop_splash(host);
  WKWebViewConfiguration* configuration = [[WKWebViewConfiguration alloc] init];
  WKUserContentController* content = configuration.userContentController;
  PnWebDelegate* delegate = [[PnWebDelegate alloc] initWithHost:host];
  host->web_delegate = delegate;
  [content addScriptMessageHandler:delegate name:@"pywing"];
  if (bridge && *bridge) {
    WKUserScript* script = [[WKUserScript alloc]
        initWithSource:ns_string(bridge)
         injectionTime:WKUserScriptInjectionTimeAtDocumentStart
      forMainFrameOnly:NO];
    [content addUserScript:script];
  }
  if (!context_menus) {
    WKUserScript* no_menu = [[WKUserScript alloc]
        initWithSource:@"document.addEventListener('contextmenu', function(e){ e.preventDefault(); }, true);"
         injectionTime:WKUserScriptInjectionTimeAtDocumentStart
      forMainFrameOnly:NO];
    [content addUserScript:no_menu];
  }
  @try {
    [configuration.preferences setValue:@(devtools != 0) forKey:@"developerExtrasEnabled"];
  } @catch (NSException*) {
  }
  if (scheme && *scheme) {
    [configuration setURLSchemeHandler:delegate forURLScheme:ns_string(scheme).lowercaseString];
  }
  WKWebView* view = [[WKWebView alloc] initWithFrame:host->window.contentView.bounds
                                      configuration:configuration];
  view.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
  view.navigationDelegate = delegate;
  view.UIDelegate = delegate;
  host->webview = view;
  cancel_frame_timer(host);
  if (@available(macOS 13.3, *)) {
    view.inspectable = devtools != 0;
  }
  host->webview_background = background != 0;
  if (host->glass_view && host->content_container) {
    [host->content_container addSubview:view];
    apply_webview_glass_background(host);
  } else {
    [host->window setContentView:view];
  }
  view.hidden = background != 0;
  NSString* target = ns_string(url);
  if (target.length == 0 || [target isEqualToString:@"about:blank"]) {
    [view loadHTMLString:@"<!doctype html><html><body></body></html>" baseURL:nil];
  } else {
    NSURL* nsurl = [NSURL URLWithString:target];
    if (!nsurl) {
      close_webview_impl(host);
      return PN_E_INVALID_ARGUMENT;
    }
    if (nsurl.isFileURL) {
      [view loadFileURL:nsurl allowingReadAccessToURL:nsurl.URLByDeletingLastPathComponent];
    } else {
      [view loadRequest:[NSURLRequest requestWithURL:nsurl]];
    }
  }
  return PN_OK;
}

PnStatus webview_navigate_impl(PnHost* host, const char* url) {
  if (!host || !host->webview || !url || !*url) return PN_E_INVALID_ARGUMENT;
  NSURL* nsurl = [NSURL URLWithString:ns_string(url)];
  if (!nsurl) return PN_E_INVALID_ARGUMENT;
  if (nsurl.isFileURL) {
    [host->webview loadFileURL:nsurl allowingReadAccessToURL:nsurl.URLByDeletingLastPathComponent];
  } else {
    [host->webview loadRequest:[NSURLRequest requestWithURL:nsurl]];
  }
  return PN_OK;
}

bool write_nsimage_png(NSImage* image, NSString* path) {
  if (!image || !path) return false;
  NSData* tiff = image.TIFFRepresentation;
  if (!tiff) return false;
  NSBitmapImageRep* rep = [NSBitmapImageRep imageRepWithData:tiff];
  if (!rep) return false;
  NSData* png = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
  if (!png) return false;
  return [png writeToFile:path atomically:YES];
}

PnStatus webview_capture_impl(PnHost* host, const char* path) {
  if (!host || !host->webview || !path || !*path) return PN_E_INVALID_ARGUMENT;
  WKSnapshotConfiguration* config = [[WKSnapshotConfiguration alloc] init];
  config.rect = host->webview.bounds;
  WKWebView* view = host->webview;
  NSString* file = ns_string(path);
  [view takeSnapshotWithConfiguration:config completionHandler:^(NSImage* image, NSError* error) {
    (void)error;
    if (!write_nsimage_png(image, file)) {
      std::fprintf(stderr, "webview snapshot write failed: %s\n", path);
    }
  }];
  return PN_OK;
}

}  // namespace

namespace {

void ensure_ns_application() {
  [NSApplication sharedApplication];
  bool accessory = [[NSBundle mainBundle].infoDictionary[@"LSUIElement"] boolValue];
  NSApplicationActivationPolicy policy = accessory
      ? NSApplicationActivationPolicyAccessory
      : NSApplicationActivationPolicyRegular;
  if (NSApp.activationPolicy != policy) [NSApp setActivationPolicy:policy];
}

PnHost* create_host_impl(const char* title_utf8, int width_px, int height_px,
                         float scale, bool primary) {
  ensure_ns_application();
  NSRect content_rect = NSMakeRect(0, 0, std::max(120, width_px),
                                  std::max(80, height_px));
  NSWindowStyleMask style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable |
                            NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable;
  NSWindow* window = [[NSWindow alloc] initWithContentRect:content_rect
                                                 styleMask:style
                                                   backing:NSBackingStoreBuffered
                                                     defer:NO];
  if (!window) return nullptr;
  window.releasedWhenClosed = NO;
  window.title = ns_string(title_utf8 ?: "pywing");
  window.acceptsMouseMovedEvents = YES;
  (void)scale;

  std::unique_ptr<PnHost> host(new PnHost());
  host->window = window;
  host->window_handle = (__bridge void*)window;
  host->primary = primary;
  host->scale = window.backingScaleFactor > 0 ? window.backingScaleFactor : 1.0f;
  NSPoint origin = window.frame.origin;
  NSScreen* screen = window.screen ?: NSScreen.mainScreen;
  if (screen) {
    NSRect visible = screen.visibleFrame;
    CGFloat sx = visible.origin.x + (visible.size.width - window.frame.size.width) / 2.0;
    CGFloat sy = visible.origin.y + (visible.size.height - window.frame.size.height) / 2.0;
    window.frameOrigin = NSMakePoint(std::round(sx), std::round(sy));
  } else {
    (void)origin;
  }

  host->window_delegate = [[PnWindowDelegate alloc] initWithHost:host.get()];
  window.delegate = host->window_delegate;

  NSRect backing = [window.contentView convertRectToBacking:window.contentView.bounds];
  host->scale = window.backingScaleFactor > 0 ? window.backingScaleFactor : host->scale;
  PnUiContextDesc desc{};
  desc.struct_size = sizeof(desc);
  desc.abi_major = PN_UI_ABI_MAJOR;
  desc.native_window = (__bridge void*)window;
  desc.renderer = PN_UI_RENDERER_DEFAULT;
  desc.width_px = std::max(1u, static_cast<uint32_t>(std::lround(backing.size.width)));
  desc.height_px = std::max(1u, static_cast<uint32_t>(std::lround(backing.size.height)));
  desc.scale = host->scale;
  PnUiError error{};
  error.struct_size = sizeof(error);
  if (pn_ui_create(&desc, &host->ctx, &error) != PN_OK || !host->ctx) {
    std::fprintf(stderr, "pn_ui_create failed: %s (%d)\n", error.message, error.code);
    window.delegate = nil;
    [window close];
    return nullptr;
  }
  host->native_content = window.contentView;
  pn_ui_set_view_callback(host->ctx, view_event_callback, host.get());

  install_main_menu(host.get(), nil);
  [window makeKeyAndOrderFront:nil];
  if (primary) [NSApp activateIgnoringOtherApps:YES];

  {
    std::lock_guard<std::mutex> lock(g_hosts_mutex);
    g_hosts.push_back(host.get());
  }
  host->counted_live = true;
  ++g_live_windows;
  PnHost* out = host.release();
  drain_host_queues(out);
  do_frame(out);
  return out;
}

PnStatus create_host_sync(const char* title_utf8, int width_px, int height_px,
                          float scale, bool primary, PnHost** out_host) {
  if (!out_host) return PN_E_INVALID_ARGUMENT;
  *out_host = nullptr;
  PnHost* created = nullptr;
  PnStatus status = sync_on_main([&]() -> PnStatus {
    created = create_host_impl(title_utf8, width_px, height_px, scale, primary);
    return created ? PN_OK : PN_E_DEVICE_LOST;
  });
  if (status == PN_OK) *out_host = created;
  return status;
}

PnHost* host_for_native_window(void* ptr) {
  if (!ptr) return nullptr;
  std::lock_guard<std::mutex> lock(g_hosts_mutex);
  for (PnHost* h : g_hosts) {
    if (!h || h->closed) continue;
    if (static_cast<void*>(h) == ptr || h->window_handle == ptr) return h;
    if (h->window && h->window.windowNumber > 0 &&
        ptr == reinterpret_cast<void*>(static_cast<intptr_t>(h->window.windowNumber))) {
      return h;
    }
  }
  return nullptr;
}

PnStatus dialog_impl(PnHost* host, int kind, const char* title_utf8,
                     const char* default_path_utf8, const char* filters_json_utf8,
                     std::string& out) {
  (void)host;
  out = "null";
  NSOpenPanel* open_panel = nil;
  NSSavePanel* panel = nil;
  if (kind == 1 || kind == 2 || kind == 4) {
    open_panel = [NSOpenPanel openPanel];
    panel = open_panel;
    open_panel.canChooseFiles = (kind != 4);
    open_panel.canChooseDirectories = (kind == 4);
    open_panel.allowsMultipleSelection = (kind == 2);
  } else if (kind == 3) {
    panel = [NSSavePanel savePanel];
  } else {
    return PN_E_INVALID_ARGUMENT;
  }
  if (title_utf8 && *title_utf8) panel.title = ns_string(title_utf8);

  if (default_path_utf8 && *default_path_utf8) {
    NSString* dp = ns_string(default_path_utf8);
    BOOL is_dir = NO;
    bool exists = [[NSFileManager defaultManager] fileExistsAtPath:dp isDirectory:&is_dir];
    if (exists && is_dir) {
      panel.directoryURL = [NSURL fileURLWithPath:dp isDirectory:YES];
    } else {
      panel.directoryURL = [NSURL fileURLWithPath:dp.stringByDeletingLastPathComponent];
      if (kind == 3) panel.nameFieldStringValue = dp.lastPathComponent;
    }
  }

  id filters = parse_json(filters_json_utf8);
  if ([filters isKindOfClass:NSArray.class]) {
    NSMutableArray<NSString*>* exts = [NSMutableArray array];
    bool all_files = false;
    for (id item in (NSArray*)filters) {
      if (![item isKindOfClass:NSDictionary.class]) continue;
      id patterns = item[@"patterns"] ?: item[@"extensions"];
      NSMutableArray* list = [NSMutableArray array];
      if ([patterns isKindOfClass:NSArray.class]) {
        [list addObjectsFromArray:(NSArray*)patterns];
      } else if ([patterns isKindOfClass:NSString.class]) {
        [list addObjectsFromArray:[(NSString*)patterns componentsSeparatedByString:@";"]];
      }
      for (id raw in list) {
        if (![raw isKindOfClass:NSString.class]) continue;
        NSString* p = [(NSString*)raw stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        if ([p isEqualToString:@"*"] || [p isEqualToString:@"*.*"] || [p isEqualToString:@".*"]) {
          all_files = true;
          break;
        }
        while ([p hasPrefix:@"*"]) p = [p substringFromIndex:1];
        while ([p hasPrefix:@"."]) p = [p substringFromIndex:1];
        if (p.length && ![exts containsObject:p]) [exts addObject:p];
      }
    }
    if (!all_files && exts.count) {
      @try { panel.allowedFileTypes = exts; } @catch (NSException*) {}
    }
  }

  NSInteger response = [panel runModal];
  if (kind == 2) {
    if (response != NSModalResponseOK || !open_panel.URLs.count) {
      out = "[]";
      return PN_OK;
    }
    std::string arr = "[";
    bool first = true;
    for (NSURL* url in open_panel.URLs) {
      if (!first) arr += ",";
      first = false;
      arr += json_quote(utf8(url.path));
    }
    arr += "]";
    out = arr;
    return PN_OK;
  }
  if (response == NSModalResponseOK && panel.URL && panel.URL.path) {
    out = json_quote(utf8(panel.URL.path));
  } else {
    out = "null";
  }
  return PN_OK;
}

NSString* applescript_escape(NSString* text) {
  NSMutableString* out = [NSMutableString string];
  for (NSUInteger i = 0; i < text.length; ++i) {
    unichar c = [text characterAtIndex:i];
    if (c == '\\') [out appendString:@"\\\\"];
    else if (c == '"') [out appendString:@"\\\""];
    else if (c == '\n' || c == '\r') [out appendString:@" "];
    else [out appendFormat:@"%C", c];
  }
  return out;
}

PnStatus notification_applescript(NSString* title, NSString* body) {
  NSString* script = [NSString stringWithFormat:
      @"display notification \"%@\" with title \"%@\"",
      applescript_escape(body), applescript_escape(title)];
  NSAppleScript* apple_script = [[NSAppleScript alloc] initWithSource:script];
  NSDictionary* error = nil;
  [apple_script executeAndReturnError:&error];
  return error ? PN_E_DEVICE_LOST : PN_OK;
}

PnStatus notification_impl(NSString* title, NSString* body) {
  NSBundle* main_bundle = NSBundle.mainBundle;
  NSString* bundle_id = main_bundle.bundleIdentifier;
  BOOL is_app_bundle = [main_bundle.bundlePath hasSuffix:@".app"];
  if (!bundle_id.length || !is_app_bundle) {
    return notification_applescript(title, body);
  }
  [[NSBundle bundleWithPath:@"/System/Library/Frameworks/UserNotifications.framework"] load];
  Class center_cls = NSClassFromString(@"UNUserNotificationCenter");
  Class content_cls = NSClassFromString(@"UNMutableNotificationContent");
  Class request_cls = NSClassFromString(@"UNNotificationRequest");
  Class sound_cls = NSClassFromString(@"UNNotificationSound");
  if (!center_cls || !content_cls || !request_cls) {
    return notification_applescript(title, body);
  }
  @try {
    id center = ((id(*)(Class, SEL))objc_msgSend)(center_cls, @selector(currentNotificationCenter));
    if (!center) return notification_applescript(title, body);
    id auth_block = ^(BOOL granted, NSError* error) { (void)granted; (void)error; };
    ((void(*)(id, SEL, NSUInteger, id))objc_msgSend)(
        center, @selector(requestAuthorizationWithOptions:completionHandler:), 7, auth_block);
    id content = ((id(*)(Class, SEL))objc_msgSend)((id)content_cls, @selector(alloc));
    content = ((id(*)(id, SEL))objc_msgSend)(content, @selector(init));
    ((void(*)(id, SEL, id))objc_msgSend)(content, @selector(setTitle:), title);
    ((void(*)(id, SEL, id))objc_msgSend)(content, @selector(setBody:), body);
    if (sound_cls) {
      id sound = ((id(*)(Class, SEL))objc_msgSend)(sound_cls, @selector(defaultSound));
      if (sound) ((void(*)(id, SEL, id))objc_msgSend)(content, @selector(setSound:), sound);
    }
    NSString* identifier = [[NSUUID UUID] UUIDString];
    id request = ((id(*)(Class, SEL, id, id, id))objc_msgSend)(
        request_cls, @selector(requestWithIdentifier:content:trigger:), identifier, content, nil);
    id complete_block = ^(NSError* error) {
      if (error) std::fprintf(stderr, "notification error: %s\n", error.localizedDescription.UTF8String);
    };
    ((void(*)(id, SEL, id, id))objc_msgSend)(
        center, @selector(addNotificationRequest:withCompletionHandler:), request, complete_block);
    return PN_OK;
  } @catch (NSException* exception) {
    std::fprintf(stderr, "UNUserNotificationCenter failed: %s\n", exception.reason.UTF8String);
    return notification_applescript(title, body);
  }
}

PnStatus window_action_impl(PnHost* host, int action, int value) {
  if (!host || !host->window) return PN_E_INVALID_ARGUMENT;
  NSWindow* w = host->window;
  switch (action) {
    case PN_HOST_WINDOW_SHOW:
      [w deminiaturize:nil];
      [w makeKeyAndOrderFront:nil];
      [NSApp activateIgnoringOtherApps:YES];
      return PN_OK;
    case PN_HOST_WINDOW_HIDE:
      [w orderOut:nil];
      return PN_OK;
    case PN_HOST_WINDOW_FOCUS:
      [w deminiaturize:nil];
      [w makeKeyAndOrderFront:nil];
      [NSApp activateIgnoringOtherApps:YES];
      return PN_OK;
    case PN_HOST_WINDOW_CLOSE:
      if (host->close_interception.load() && !host->quitting.load() && !g_app_quitting.load()) {
        OwnedWebEvent event;
        event.type = PN_HOST_CLOSE_REQUESTED;
        event.window = host->window_handle;
        push_web_event(host, std::move(event));
      } else {
        close_window_teardown(host, true);
      }
      return PN_OK;
    case PN_HOST_WINDOW_FORCE_CLOSE:
      close_window_teardown(host, true);
      return PN_OK;
    case PN_HOST_WINDOW_MINIMIZE:
      [w miniaturize:nil];
      return PN_OK;
    case PN_HOST_WINDOW_MAXIMIZE:
      if (!w.isZoomed) [w zoom:nil];
      return PN_OK;
    case PN_HOST_WINDOW_RESTORE:
      if (w.isMiniaturized) [w deminiaturize:nil];
      if (w.styleMask & NSWindowStyleMaskFullScreen) [w toggleFullScreen:nil];
      else if (w.isZoomed) [w zoom:nil];
      return PN_OK;
    case PN_HOST_WINDOW_FULLSCREEN: {
      bool want = value != 0;
      bool has = (w.styleMask & NSWindowStyleMaskFullScreen) != 0;
      if (want != has) [w toggleFullScreen:nil];
      return PN_OK;
    }
    case PN_HOST_WINDOW_DECORATIONS: {
      NSWindowStyleMask mask = w.styleMask;
      if (value) mask |= (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable);
      else mask &= ~(NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable);
      w.styleMask = mask;
      return PN_OK;
    }
    case PN_HOST_WINDOW_RESIZABLE: {
      NSWindowStyleMask mask = w.styleMask;
      if (value) mask |= NSWindowStyleMaskResizable;
      else mask &= ~NSWindowStyleMaskResizable;
      w.styleMask = mask;
      return PN_OK;
    }
    case PN_HOST_WINDOW_ALWAYS_ON_TOP:
      host->always_on_top = value != 0;
      w.level = value ? NSFloatingWindowLevel : NSNormalWindowLevel;
      return PN_OK;
    case PN_HOST_WINDOW_CENTER:
      [w center];
      return PN_OK;
    default:
      return PN_E_INVALID_ARGUMENT;
  }
}

std::string window_info_json_impl(PnHost* host) {
  NSWindow* w = host->window;
  NSRect r = top_left_rect_for_window(w);
  NSRect content = w.contentView ? w.contentView.bounds : NSZeroRect;
  bool fullscreen = (w.styleMask & NSWindowStyleMaskFullScreen) != 0;
  bool decorations = (w.styleMask & NSWindowStyleMaskTitled) != 0;
  bool resizable = (w.styleMask & NSWindowStyleMaskResizable) != 0;
  NSString* appearance_name = w.effectiveAppearance.name ?: @"";
  bool dark = [appearance_name containsString:@"Dark"];
  NSString* theme = host->theme.empty() ? @"system" : ns_string(host->theme.c_str());
  if (host->theme.empty() || host->theme == "system") {
    theme = dark ? @"dark" : @"light";
  }
  NSSize min_s = w.contentMinSize;
  NSSize max_s = w.contentMaxSize;
  id min_size = (min_s.width > 0 || min_s.height > 0)
      ? @{ @"width": @(min_s.width), @"height": @(min_s.height) }
      : (id)NSNull.null;
  id max_size = (max_s.width > 1000 || max_s.height > 1000)
      ? @{ @"width": @(max_s.width), @"height": @(max_s.height) }
      : (id)NSNull.null;
  intptr_t win_id = reinterpret_cast<intptr_t>(host->window_handle);
  NSDictionary* dict = @{
    @"id": @(win_id),
    @"hwnd": @(win_id),
    @"native_window": @(win_id),
    @"label": ns_string(host->label.c_str()),
    @"title": w.title ?: @"",
    @"bounds": @{
      @"x": @(std::llround(r.origin.x)),
      @"y": @(std::llround(r.origin.y)),
      @"width": @(std::llround(r.size.width)),
      @"height": @(std::llround(r.size.height)),
    },
    @"x": @(std::llround(r.origin.x)),
    @"y": @(std::llround(r.origin.y)),
    @"width": @(std::llround(r.size.width)),
    @"height": @(std::llround(r.size.height)),
    @"content_width": @(std::llround(content.size.width)),
    @"content_height": @(std::llround(content.size.height)),
    @"visible": @(w.visible && !w.isMiniaturized),
    @"focused": @(w.isKeyWindow),
    @"minimized": @(w.isMiniaturized),
    @"maximized": @(w.isZoomed && !fullscreen),
    @"fullscreen": @(fullscreen),
    @"decorations": @(decorations),
    @"resizable": @(resizable),
    @"always_on_top": @(w.level != NSNormalWindowLevel || host->always_on_top),
    @"theme": theme,
    @"min_size": min_size,
    @"max_size": max_size,
    @"min_width": @(min_s.width),
    @"min_height": @(min_s.height),
    @"icon": ns_string(host->icon_path.c_str()),
  };
  NSData* data = [NSJSONSerialization dataWithJSONObject:dict options:0 error:nil];
  if (!data) return "{}";
  return std::string(static_cast<const char*>(data.bytes), static_cast<size_t>(data.length));
}

}  // namespace


#define PN_HOST_FORWARD_IF_EXTERNAL(NAME, ...) \
  do { \
    auto local_fn = &NAME; \
    if (void* sym = dlsym(RTLD_DEFAULT, #NAME)) { \
      auto ext_fn = reinterpret_cast<decltype(local_fn)>(sym); \
      if (ext_fn != local_fn) return ext_fn(__VA_ARGS__); \
    } \
  } while (0)

extern "C" {

PnHost* PN_CALL pn_host_create_window(const char* title_utf8, int width_px,
                                      int height_px, float scale) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_create_window, title_utf8, width_px, height_px, scale);
  PnHost* host = nullptr;
  return create_host_sync(title_utf8, width_px, height_px, scale, true, &host) == PN_OK ? host : nullptr;
}

void* PN_CALL pn_host_create_child_window(PnHost* host, const char* title_utf8,
                                          int width_px, int height_px) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_create_child_window, host, title_utf8, width_px, height_px);
  if (!host) return nullptr;
  PnHost* child = nullptr;
  create_host_sync(title_utf8, width_px > 0 ? width_px : 720,
                   height_px > 0 ? height_px : 480, 0.0f, false, &child);
  return child;
}

void* PN_CALL pn_host_hwnd(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_hwnd, host);
  return (host && !host->closed) ? host->window_handle : nullptr;
}

int PN_CALL pn_host_run_loop(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_run_loop, host);
  if (!host || !host->window || !host->ctx) return 1;
  if (!NSThread.isMainThread) {
    std::fprintf(stderr, "pn_host_run_loop must be called on the main thread\n");
    return 1;
  }
  ensure_ns_application();
  host->loop_running = true;
  if (!NSApp.mainMenu) install_main_menu(host, nil);
  if (host->window && !host->closed) {
    [host->window makeKeyAndOrderFront:nil];
  }
  [NSApp activateIgnoringOtherApps:YES];
  drain_host_queues(host);
  do_frame(host);
  if (!g_app_quitting.load() && g_live_windows.load() > 0 && !host->closed) {
    [NSApp run];
  }
  host->loop_running = false;
  return 0;
}

void PN_CALL pn_host_post_apply(PnHost* host, const uint8_t* data, size_t size) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_post_apply, host, data, size);
  if (!host || !data || size == 0 || host->quitting.load()) return;
  {
    std::lock_guard<std::mutex> lock(host->apply_mutex);
    host->apply_queue.emplace_back(data, data + size);
  }
  schedule_drain(host);
}

size_t PN_CALL pn_host_take_events(PnHost* host, const PnUiEvent** out_events) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_take_events, host, out_events);
  if (out_events) *out_events = nullptr;
  if (!host || !out_events) return 0;
  std::lock_guard<std::mutex> lock(host->event_mutex);
  host->out_batch.reset();
  if (host->event_queue.empty()) return 0;
  size_t count = host->event_queue.size();
  std::unique_ptr<EventBatch> batch(new EventBatch());
  batch->events.resize(count);
  batch->strings.resize(count);
  for (size_t i = 0; i < count; ++i) {
    const OwnedEvent& front = host->event_queue.front();
    batch->events[i] = front.event;
    batch->strings[i] = front.text;
    host->event_queue.pop_front();
    if (batch->events[i].value.type == PN_VALUE_STRING) {
      batch->events[i].value.data.string.data =
          batch->strings[i].empty() ? nullptr : batch->strings[i].data();
      batch->events[i].value.data.string.size = batch->strings[i].size();
    }
  }
  *out_events = batch->events.data();
  host->out_batch = std::move(batch);
  return count;
}

void PN_CALL pn_host_release_events(PnHost* host, const PnUiEvent* events) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_release_events, host, events);
  (void)events;
  if (!host) return;
  std::lock_guard<std::mutex> lock(host->event_mutex);
  host->out_batch.reset();
}

void PN_CALL pn_host_post_theme(PnHost* host, const PnUiTheme* theme) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_post_theme, host, theme);
  if (!host || !theme || host->quitting.load()) return;
  {
    std::lock_guard<std::mutex> lock(host->theme_mutex);
    host->theme_queue.push_back(*theme);
  }
  schedule_drain(host);
}

int PN_CALL pn_host_should_quit(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_should_quit, host);
  return (host && host->quitting.load()) ? 1 : 0;
}

int PN_CALL pn_host_app_quitting(void) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_app_quitting);
  return g_app_quitting.load() ? 1 : 0;
}

PnStatus PN_CALL pn_host_set_close_interception(PnHost* window_host, int enabled) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_set_close_interception, window_host, enabled);
  if (!window_host) return PN_E_INVALID_ARGUMENT;
  window_host->close_interception.store(enabled != 0);
  return PN_OK;
}

void PN_CALL pn_host_post_quit(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_post_quit, host);
  g_app_quitting.store(true);
  std::vector<PnHost*> targets;
  {
    std::lock_guard<std::mutex> lock(g_hosts_mutex);
    targets = g_hosts;
  }
  if (host && std::find(targets.begin(), targets.end(), host) == targets.end()) {
    targets.push_back(host);
  }
  for (PnHost* item : targets) {
    if (!item) continue;
    item->quitting.store(true);
    std::lock_guard<std::mutex> lock(item->web_wait_mutex);
    item->web_wait_cv.notify_all();
  }
  auto work = std::make_shared<std::vector<PnHost*>>(std::move(targets));
  auto run = [work]() {
    for (PnHost* item : *work) close_window_teardown(item, true);
    stop_running_app();
  };
  if (NSThread.isMainThread) run();
  else dispatch_async(dispatch_get_main_queue(), run);
}

void PN_CALL pn_host_destroy(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_destroy, host);
  if (!host) return;
  sync_on_main([&]() -> PnStatus {
    close_window_teardown(host, true);
    host->destroyed = true;
    std::lock_guard<std::mutex> lock(host->event_mutex);
    host->event_queue.clear();
    host->out_batch.reset();
    return PN_OK;
  });
}

PnUiUpdateResult PN_CALL pn_host_apply_sync(PnHost* host, const uint8_t* data,
                                            size_t size) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_apply_sync, host, data, size);
  clear_host_error(host);
  PnUiUpdateResult out{};
  out.struct_size = sizeof(out);
  if (!host || !data || size == 0) {
    record_host_error(host, PN_E_INVALID_ARGUMENT, "invalid transaction buffer");
    return out;
  }
  std::vector<uint8_t> copy(data, data + size);
  std::string message;
  PnStatus status = status_on_ui(host, [&]() -> PnStatus {
    drain_host_queues(host);
    if (!host->ctx) return PN_E_DEVICE_LOST;
    PnUiError error{};
    error.struct_size = sizeof(error);
    PnStatus st = pn_ui_apply(host->ctx, copy.data(), copy.size(), &out, &error);
    if (st < 0) {
      message = error.message;
      std::fprintf(stderr, "pn_host_apply_sync failed: %s\n", error.message);
      out.change_flags = 0;
      return st;
    }
    out.struct_size = sizeof(out);
    if (out.next_frame_ns && host->frame_timer && host->frame_timer.valid) {
      drain_native_events(host);
      schedule_frame(host, out.next_frame_ns);
    } else if (out.change_flags || out.next_frame_ns) {
      do_frame(host);
    } else {
      drain_native_events(host);
    }
    return st;
  });
  record_host_error(host, status, message);
  return out;
}

PnUiFrameResult PN_CALL pn_host_frame_sync(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_frame_sync, host);
  clear_host_error(host);
  PnUiFrameResult out{};
  out.struct_size = sizeof(out);
  PnStatus status = status_on_ui(host, [&]() -> PnStatus {
    drain_host_queues(host);
    if (!host->ctx) return PN_E_DEVICE_LOST;
    PnStatus st = render_frame(host, &out);
    if (st >= 0) {
      out.struct_size = sizeof(out);
    } else {
      out.flags = 0;
    }
    return st;
  });
  record_host_error(host, status,
                    status < 0 ? "native frame render failed" : "");
  return out;
}

int32_t PN_CALL pn_host_take_last_error(PnHost* host, char* out_message,
                                       uint32_t capacity) {
  if (out_message && capacity > 0) out_message[0] = '\0';
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::lock_guard<std::mutex> lock(host->last_error_mutex);
  PnStatus status = host->last_error_status;
  if (out_message && capacity > 0 && !host->last_error_message.empty()) {
    std::strncpy(out_message, host->last_error_message.c_str(), capacity - 1);
    out_message[capacity - 1] = '\0';
  }
  host->last_error_status = PN_OK;
  host->last_error_message.clear();
  return static_cast<int32_t>(status);
}

PnUiFeedback PN_CALL pn_host_input_sync(PnHost* host, const PnUiInputEvent* event) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_input_sync, host, event);
  PnUiFeedback out{};
  out.struct_size = sizeof(out);
  if (!host || !event) return out;
  PnUiInputEvent ev = *event;
  std::string text;
  if (event->text.data && event->text.size > 0) {
    text.assign(event->text.data, event->text.size);
  }
  ev.text.data = text.empty() ? nullptr : text.data();
  ev.text.size = text.size();
  status_on_ui(host, [&]() -> PnStatus {
    if (!host->ctx) return PN_E_DEVICE_LOST;
    ev.struct_size = sizeof(ev);
    if (!ev.timestamp_ns) ev.timestamp_ns = now_ns();
    PnUiError error{};
    error.struct_size = sizeof(error);
    PnStatus st = pn_ui_input(host->ctx, &ev, &out, &error);
    if (st >= 0) {
      out.struct_size = sizeof(out);
      apply_feedback(host, out);
      drain_native_events(host);
    } else {
      out.flags = 0;
    }
    return st;
  });
  return out;
}

PnStatus PN_CALL pn_host_post_input(PnHost* host, const PnUiInputEvent* event) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_post_input, host, event);
  if (!host || !event || host->quitting.load()) return PN_E_INVALID_ARGUMENT;
  PnUiInputEvent ev = *event;
  std::string text;
  if (event->text.data && event->text.size > 0) {
    text.assign(event->text.data, event->text.size);
  }
  ev.struct_size = sizeof(ev);
  ev.text.data = nullptr;
  ev.text.size = text.size();
  {
    std::lock_guard<std::mutex> lock(host->input_mutex);
    host->input_queue.emplace_back(ev, std::move(text));
  }
  schedule_drain(host);
  return PN_OK;
}

PnStatus PN_CALL pn_host_snapshot_json(PnHost* host, int full, const char** out_text) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_snapshot_json, host, full, out_text);
  if (out_text) *out_text = nullptr;
  if (!host || !out_text) return PN_E_INVALID_ARGUMENT;
  char* snapshot = nullptr;
  PnStatus status = status_on_ui(host, [&]() -> PnStatus {
    drain_host_queues(host);
    if (!host->ctx) return PN_E_DEVICE_LOST;
    snapshot = pn_ui_snapshot_json(host->ctx, full);
    return snapshot ? PN_OK : PN_E_DEVICE_LOST;
  });
  if (status == PN_OK) *out_text = snapshot;
  else if (snapshot) pn_ui_free_buffer(snapshot);
  return status;
}

void PN_CALL pn_host_free_string(PnHost* host, const char* text) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_free_string, host, text);
  (void)host;
  if (text) pn_ui_free_buffer(const_cast<char*>(text));
}

PnStatus PN_CALL pn_host_node_bounds(PnHost* host, PnNodeId node, PnUiRect* out_rect) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_node_bounds, host, node, out_rect);
  if (!host || !out_rect) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->ctx) return PN_E_DEVICE_LOST;
    drain_host_queues(host);
    PnUiError error{};
    error.struct_size = sizeof(error);
    return pn_ui_get_node_bounds(host->ctx, node, out_rect, &error);
  });
}

PnStatus PN_CALL pn_host_caret_rect(PnHost* host, PnNodeId node, PnUiRect* out_rect) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_caret_rect, host, node, out_rect);
  if (!host || !out_rect) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->ctx) return PN_E_DEVICE_LOST;
    drain_host_queues(host);
    PnUiError error{};
    error.struct_size = sizeof(error);
    return pn_ui_get_caret_rect(host->ctx, node, out_rect, &error);
  });
}

PnNodeId PN_CALL pn_host_get_focused_node(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_get_focused_node, host);
  if (!host) return 0;
  PnNodeId focused = 0;
  status_on_ui(host, [&]() -> PnStatus {
    if (!host->ctx) return PN_E_DEVICE_LOST;
    focused = pn_ui_get_focused_node(host->ctx);
    return PN_OK;
  });
  return focused;
}

PnStatus PN_CALL pn_host_focus_node(PnHost* host, PnNodeId node) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_focus_node, host, node);
  if (!host) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->ctx) return PN_E_DEVICE_LOST;
    PnUiError error{};
    error.struct_size = sizeof(error);
    PnStatus st = pn_ui_focus_node(host->ctx, node, &error);
    if (st >= 0) {
      pn_ui_request_redraw(host->ctx);
      do_frame(host);
    }
    return st;
  });
}

PnStatus PN_CALL pn_host_set_theme(PnHost* host, const PnUiTheme* theme) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_set_theme, host, theme);
  if (!host || !theme) return PN_E_INVALID_ARGUMENT;
  PnUiTheme t = *theme;
  t.struct_size = sizeof(t);
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->ctx) return PN_E_DEVICE_LOST;
    PnStatus st = pn_ui_set_theme(host->ctx, &t);
    if (st >= 0) do_frame(host);
    return st;
  });
}

PnStatus PN_CALL pn_host_capture_png_utf8(PnHost* host, const char* path) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_capture_png_utf8, host, path);
  if (!host || !path || !*path) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    drain_host_queues(host);
    if (!host->ctx) return PN_E_DEVICE_LOST;
    PnUiError error{};
    error.struct_size = sizeof(error);
    return pn_ui_capture_png_utf8(host->ctx, path, &error);
  });
}

void PN_CALL pn_host_request_redraw(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_request_redraw, host);
  if (!host || host->quitting.load()) return;
  dispatch_async(dispatch_get_main_queue(), ^{
    if (!host->ctx || host->closed || host->quitting.load()) return;
    if (host->frame_timer && host->frame_timer.valid) {
      schedule_frame(host, 16 * 1000000ull);
      return;
    }
    pn_ui_request_redraw(host->ctx);
    do_frame(host);
  });
}

void PN_CALL pn_host_free(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_free, host);
  if (!host) return;
  if (!host->destroyed) pn_host_destroy(host);
  delete host;
}

PnStatus PN_CALL pn_host_webview_create(PnHost* host, const char* url_utf8,
                                        int devtools, int context_menus,
                                        const char* bridge_js_utf8,
                                        const char* scheme_utf8,
                                        const char* origin_utf8,
                                        int background_mode) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_create, host, url_utf8, devtools, context_menus, bridge_js_utf8, scheme_utf8, origin_utf8, background_mode);
  (void)origin_utf8;
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::string url = url_utf8 ?: "";
  std::string bridge = bridge_js_utf8 ?: "";
  std::string scheme = scheme_utf8 ?: "";
  return status_on_ui(host, [&]() -> PnStatus {
    return create_webview_impl(host, url.c_str(), devtools, context_menus,
                               bridge.c_str(), scheme.c_str(), background_mode);
  });
}

PnStatus PN_CALL pn_host_webview_navigate(PnHost* host, const char* url_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_navigate, host, url_utf8);
  if (!host || !url_utf8 || !*url_utf8) return PN_E_INVALID_ARGUMENT;
  std::string url = url_utf8;
  return status_on_ui(host, [&]() -> PnStatus {
    return webview_navigate_impl(host, url.c_str());
  });
}

PnStatus PN_CALL pn_host_webview_reload(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_reload, host);
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->webview) return PN_E_DEVICE_LOST;
    [host->webview reload:nil];
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_execute_script(PnHost* host, const char* js_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_execute_script, host, js_utf8);
  if (!host || !js_utf8) return PN_E_INVALID_ARGUMENT;
  std::string js = js_utf8;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->webview) return PN_E_DEVICE_LOST;
    [host->webview evaluateJavaScript:ns_string(js.c_str()) completionHandler:nil];
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_post_message(PnHost* host, const char* json_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_post_message, host, json_utf8);
  if (!host || !json_utf8) return PN_E_INVALID_ARGUMENT;
  std::string raw = json_utf8;
  std::string js = "(function(){try{var raw=" + json_quote(raw) +
      ";var msg=JSON.parse(raw);if(window.__pywingReceive){window.__pywingReceive(msg);}"
      "else{window.dispatchEvent(new MessageEvent('message',{data:msg}));}}catch(e){console.error(e);}})();";
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->webview) return PN_E_DEVICE_LOST;
    [host->webview evaluateJavaScript:ns_string(js.c_str()) completionHandler:nil];
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_document_uri(PnHost* host, const char** out_uri) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_document_uri, host, out_uri);
  if (out_uri) *out_uri = nullptr;
  if (!host || !out_uri) return PN_E_INVALID_ARGUMENT;
  std::string uri;
  PnStatus st = status_on_ui(host, [&]() -> PnStatus {
    if (!host->webview) return PN_E_DEVICE_LOST;
    uri = host->webview.URL ? utf8(host->webview.URL.absoluteString) : "";
    return PN_OK;
  });
  if (st != PN_OK) return st;
  *out_uri = copy_string(uri);
  return PN_OK;
}

PnStatus PN_CALL pn_host_webview_capture_preview(PnHost* host, const char* path_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_capture_preview, host, path_utf8);
  if (!host || !path_utf8 || !*path_utf8) return PN_E_INVALID_ARGUMENT;
  std::string path = path_utf8;
  return status_on_ui(host, [&]() -> PnStatus {
    return webview_capture_impl(host, path.c_str());
  });
}

PnStatus PN_CALL pn_host_webview_set_zoom(PnHost* host, float zoom) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_set_zoom, host, zoom);
  if (!host || zoom <= 0) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->webview) return PN_E_DEVICE_LOST;
    host->webview.pageZoom = zoom;
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_show_devtools(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_show_devtools, host);
  (void)host;
  std::fprintf(stderr, "pn_host_webview_show_devtools unsupported on macOS\n");
  return PN_E_UNSUPPORTED;
}

PnStatus PN_CALL pn_host_webview_close(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_close, host);
  if (!host) return PN_E_INVALID_ARGUMENT;
  return sync_on_main([&]() -> PnStatus {
    close_webview_impl(host);
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_set_background_mode(PnHost* host, int background) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_set_background_mode, host, background);
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->webview) return PN_E_DEVICE_LOST;
    host->webview_background = background != 0;
    host->webview.hidden = background != 0;
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_set_visible(PnHost* host, int visible) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_set_visible, host, visible);
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->webview) return PN_E_DEVICE_LOST;
    host->webview.hidden = !visible;
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_set_background(PnHost* host, int r, int g, int b) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_set_background, host, r, g, b);
  return status_on_ui(host, [&]() -> PnStatus {
    if (host && host->glass_view) {
      apply_webview_glass_background(host);
      return PN_OK;
    }
    NSColor* color = [NSColor colorWithCalibratedRed:std::min(255, std::max(0, r)) / 255.0
                                                green:std::min(255, std::max(0, g)) / 255.0
                                                 blue:std::min(255, std::max(0, b)) / 255.0
                                                alpha:1.0];
    if (host->window) host->window.backgroundColor = color;
    if (host->webview) {
      @try { [host->webview setValue:color forKey:@"backgroundColor"]; } @catch (NSException*) {}
      if (@available(macOS 12.0, *)) {
        host->webview.underPageBackgroundColor = color;
      }
    }
    return PN_OK;
  });
}

size_t PN_CALL pn_host_webview_take_events(PnHost* host, PnHostWebEventBatch** out_batch) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_take_events, host, out_batch);
  (void)host;
  if (out_batch) *out_batch = nullptr;
  if (!out_batch) return 0;
  std::lock_guard<std::mutex> lock(g_web_event_mutex);
  g_web_out_batch.reset();
  if (g_web_event_queue.empty()) return 0;
  std::unique_ptr<WebEventBatchStorage> storage(new WebEventBatchStorage());
  size_t count = g_web_event_queue.size();
  storage->events.resize(count);
  storage->texts.resize(count);
  storage->sources.resize(count);
  for (size_t i = 0; i < count; ++i) {
    const OwnedWebEvent& front = g_web_event_queue.front();
    storage->events[i].type = front.type;
    storage->events[i].window = front.window;
    storage->events[i].args = nullptr;
    storage->events[i].request_id = front.request_id;
    storage->texts[i] = front.text;
    storage->sources[i] = front.source;
    storage->events[i].text = storage->texts[i].c_str();
    storage->events[i].source = storage->sources[i].empty() ? nullptr : storage->sources[i].c_str();
    g_web_event_queue.pop_front();
  }
  storage->pub.events = storage->events.data();
  storage->pub.count = count;
  *out_batch = &storage->pub;
  g_web_out_batch = std::move(storage);
  return count;
}

void PN_CALL pn_host_webview_release_events(PnHost* host, PnHostWebEventBatch* batch) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_release_events, host, batch);
  (void)host;
  std::lock_guard<std::mutex> lock(g_web_event_mutex);
  if (!batch || (g_web_out_batch && batch == &g_web_out_batch->pub)) {
    g_web_out_batch.reset();
  }
}

PnStatus PN_CALL pn_host_webview_complete_navigation(PnHost* host, uint64_t request_id, int allow) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_complete_navigation, host, request_id, allow);
  if (!host || request_id == 0) return PN_E_INVALID_ARGUMENT;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    auto it = host->web_waiters.find(request_id);
    if (it == host->web_waiters.end()) return PN_E_INVALID_ARGUMENT;
    it->second.allow = allow ? 1 : 0;
    it->second.done = true;
  }
  host->web_wait_cv.notify_all();
  return PN_OK;
}

PnStatus PN_CALL pn_host_webview_complete_resource(PnHost* host, uint64_t request_id,
                                                   int status, const char* headers_utf8,
                                                   const char* file_path_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_complete_resource, host, request_id, status, headers_utf8, file_path_utf8);
  if (!host || request_id == 0) return PN_E_INVALID_ARGUMENT;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    auto it = host->web_waiters.find(request_id);
    if (it == host->web_waiters.end()) return PN_E_INVALID_ARGUMENT;
    it->second.status = status;
    it->second.headers = headers_utf8 ? headers_utf8 : "";
    it->second.file_path = file_path_utf8 ? file_path_utf8 : "";
    it->second.done = true;
  }
  host->web_wait_cv.notify_all();
  return PN_OK;
}

void PN_CALL pn_host_webview_respond_navigation(PnHost* host, void* hwnd,
                                                const char* uri_utf8, int allow) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_respond_navigation, host, hwnd, uri_utf8, allow);
  if (!host || !uri_utf8) return;
  uint64_t request_id = 0;
  {
    std::lock_guard<std::mutex> lock(host->web_wait_mutex);
    request_id = host->next_web_request_id++;
    if (!request_id) request_id = host->next_web_request_id++;
    host->web_waiters[request_id] = WebReply{};
  }
  OwnedWebEvent event;
  event.type = PN_HOST_WEB_NAVIGATION_STARTING;
  event.window = hwnd ?: host->window_handle;
  event.text = uri_utf8;
  event.source = event.text;
  event.request_id = request_id;
  push_web_event(host, std::move(event));
  std::unique_lock<std::mutex> lock(host->web_wait_mutex);
  host->web_wait_cv.wait_for(lock, std::chrono::milliseconds(2000), [&] {
    auto it = host->web_waiters.find(request_id);
    return host->quitting.load() || (it != host->web_waiters.end() && it->second.done);
  });
  (void)allow;
  host->web_waiters.erase(request_id);
}

void PN_CALL pn_host_webview_respond_resource(PnHost* host, void* args, int status,
                                              const char* headers_utf8,
                                              const char* file_path_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_respond_resource, host, args, status, headers_utf8, file_path_utf8);
  (void)host;
  (void)args;
  (void)status;
  (void)headers_utf8;
  (void)file_path_utf8;
}

int PN_CALL pn_host_menu_popup_at_cursor(PnHost* host, const char* items_json_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_menu_popup_at_cursor, host, items_json_utf8);
  return pn_host_menu_popup(host, items_json_utf8, 0, 0, 0);
}

int PN_CALL pn_host_menu_popup(PnHost* host, const char* items_json_utf8,
                               int has_pos, int x, int y) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_menu_popup, host, items_json_utf8, has_pos, x, y);
  if (!host || !items_json_utf8) return 0;
  std::string json = items_json_utf8;
  int result = 0;
  sync_on_main([&]() -> PnStatus {
    PnPopupHandler* handler = [[PnPopupHandler alloc] init];
    NSMenu* menu = nil;
    handler.selectedTag = 0;
    menu = menu_from_json(parse_json(json.c_str()), handler);
    if (!menu) return PN_E_INVALID_ARGUMENT;
    NSPoint pt = NSZeroPoint;
    if (has_pos) {
      pt = NSMakePoint(x, primary_screen_height() - y);
    } else {
      pt = NSEvent.mouseLocation;
    }
    [menu popUpMenuPositioningItem:nil atLocation:pt inView:nil];
    result = static_cast<int>(handler.selectedTag);
    return PN_OK;
  });
  return result;
}

PnStatus PN_CALL pn_host_menu_item_state(PnHost* host, uint32_t cmd, int has_checked,
                                         int checked, int has_enabled, int enabled) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_menu_item_state, host, cmd, has_checked, checked, has_enabled, enabled);
  if (!host) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    NSMenuItem* item = find_menu_item(NSApp.mainMenu, static_cast<NSInteger>(cmd));
    if (!item) return PN_E_INVALID_ARGUMENT;
    if (has_checked) item.state = checked ? NSControlStateValueOn : NSControlStateValueOff;
    if (has_enabled) item.enabled = enabled != 0;
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_menu_bar_set(PnHost* host, const char* items_json_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_menu_bar_set, host, items_json_utf8);
  if (!host || !items_json_utf8) return PN_E_INVALID_ARGUMENT;
  std::string json = items_json_utf8;
  return sync_on_main([&]() -> PnStatus {
    NSArray* normalized = normalize_menu_bar_payload(parse_json(json.c_str()));
    install_main_menu(host, normalized ?: @[]);
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_webview_set_browser_accelerator_keys(PnHost* host, int enabled) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_webview_set_browser_accelerator_keys, host, enabled);
  if (!host) return PN_E_INVALID_ARGUMENT;
  host->browser_accel = enabled != 0;
  return PN_OK;
}

PnStatus PN_CALL pn_host_tray_add(PnHost* host, const char* tooltip_utf8, const char* icon_path_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_tray_add, host, tooltip_utf8, icon_path_utf8);
  return status_on_ui(host, [&]() -> PnStatus {
    tray_remove_impl(host);
    NSStatusItem* item = [NSStatusBar.systemStatusBar statusItemWithLength:NSVariableStatusItemLength];
    NSStatusBarButton* button = item.button;
    button.toolTip = ns_string(tooltip_utf8 ?: "");
    NSImage* image = nil;
    if (icon_path_utf8 && *icon_path_utf8) {
      image = [[NSImage alloc] initWithContentsOfFile:ns_string(icon_path_utf8)];
    }
    if (!image) image = NSApp.applicationIconImage;
    if (image) {
      NSImage* small = [[NSImage alloc] initWithSize:NSMakeSize(18, 18)];
      [small lockFocus];
      [image drawInRect:NSMakeRect(0, 0, 18, 18) fromRect:NSZeroRect operation:NSCompositingOperationSourceOver fraction:1.0];
      [small unlockFocus];
      button.image = small;
    } else {
      button.title = button.toolTip.length ? button.toolTip : @"pywing";
    }
    PnMenuHandler* handler = [[PnMenuHandler alloc] initWithHost:host];
    button.target = handler;
    button.action = @selector(tray:);
    objc_setAssociatedObject(item, "pywing.tray.handler", handler, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    host->status_item = item;
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_tray_remove(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_tray_remove, host);
  return status_on_ui(host, [&]() -> PnStatus {
    tray_remove_impl(host);
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_register_hotkey(PnHost* host, int id, int modifiers, int vk) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_register_hotkey, host, id, modifiers, vk);
  return status_on_ui(host, [&]() -> PnStatus {
    return hotkey_register_impl(host, id, modifiers, vk);
  });
}

PnStatus PN_CALL pn_host_unregister_hotkey(PnHost* host, int id) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_unregister_hotkey, host, id);
  return status_on_ui(host, [&]() -> PnStatus {
    unregister_hotkey_id(host, id);
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_splash_start(PnHost* host, const char* title_utf8, const char* subtitle_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_splash_start, host, title_utf8, subtitle_utf8);
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::string title = title_utf8 ?: "";
  std::string subtitle = subtitle_utf8 ?: "";
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->window) return PN_E_DEVICE_LOST;
    stop_splash(host);
    NSRect frame = host->window.contentView.bounds;
    PnSplashView* view = [[PnSplashView alloc] initWithFrame:frame
                                                        title:ns_string(title.c_str())
                                                     subtitle:ns_string(subtitle.c_str())];
    view.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    [host->window.contentView addSubview:view];
    host->splash = view;
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_splash_stop(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_splash_stop, host);
  if (!host) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    stop_splash(host);
    return PN_OK;
  });
}

const char* PN_CALL pn_host_clipboard_text(PnHost* host) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_clipboard_text, host);
  if (!host) return nullptr;
  std::string text;
  bool ok = false;
  status_on_ui(host, [&]() -> PnStatus {
    NSString* value = [NSPasteboard.generalPasteboard stringForType:NSPasteboardTypeString];
    if (!value) return PN_E_DEVICE_LOST;
    text = utf8(value);
    ok = true;
    return PN_OK;
  });
  return ok ? copy_string(text) : nullptr;
}

PnStatus PN_CALL pn_host_set_clipboard_text(PnHost* host, const char* text_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_set_clipboard_text, host, text_utf8);
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::string text = text_utf8 ?: "";
  return status_on_ui(host, [&]() -> PnStatus {
    NSPasteboard* pb = NSPasteboard.generalPasteboard;
    [pb clearContents];
    [pb setString:ns_string(text.c_str()) forType:NSPasteboardTypeString];
    return PN_OK;
  });
}

int PN_CALL pn_host_window_is_alive(void* native_window) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_is_alive, native_window);
  PnHost* host = host_for_native_window(native_window);
  return (host && !host->closed && host->window) ? 1 : 0;
}

PnStatus PN_CALL pn_host_window_info_json(PnHost* host, const char** out_json) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_info_json, host, out_json);
  if (out_json) *out_json = nullptr;
  if (!host || !out_json) return PN_E_INVALID_ARGUMENT;
  std::string json;
  PnStatus st = status_on_ui(host, [&]() -> PnStatus {
    if (!host->window || host->closed) return PN_E_DEVICE_LOST;
    json = window_info_json_impl(host);
    return PN_OK;
  });
  if (st != PN_OK) return st;
  *out_json = copy_string(json);
  return PN_OK;
}

PnStatus PN_CALL pn_host_window_set_title(PnHost* host, const char* title_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_set_title, host, title_utf8);
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::string title = title_utf8 ?: "";
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->window) return PN_E_DEVICE_LOST;
    host->window.title = ns_string(title.c_str());
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_window_set_content_size(PnHost* host, int width, int height) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_set_content_size, host, width, height);
  if (!host || width <= 0 || height <= 0) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->window) return PN_E_DEVICE_LOST;
    [host->window setContentSize:NSMakeSize(width, height)];
    [host->window displayIfNeeded];
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_window_set_rect(PnHost* host, int has_position, int x, int y,
                                         int has_size, int width, int height) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_set_rect, host, has_position, x, y, has_size, width, height);
  if (!host) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->window || host->closed) return PN_E_DEVICE_LOST;
    NSRect cur = top_left_rect_for_window(host->window);
    CGFloat nx = has_position ? x : cur.origin.x;
    CGFloat ny = has_position ? y : cur.origin.y;
    CGFloat nw = has_size && width > 0 ? width : cur.size.width;
    CGFloat nh = has_size && height > 0 ? height : cur.size.height;
    [host->window setFrame:top_left_frame(host->window, nx, ny, nw, nh) display:YES animate:NO];
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_window_action(PnHost* host, int action, int value) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_action, host, action, value);
  if (!host) return PN_E_INVALID_ARGUMENT;
  if (action == PN_HOST_WINDOW_FORCE_CLOSE) {
    return sync_on_main([&]() -> PnStatus {
      if (!host->window || host->closed) return PN_OK;
      return window_action_impl(host, action, value);
    });
  }
  if (action == PN_HOST_WINDOW_CLOSE) {
    return sync_on_main([&]() -> PnStatus {
      if (!host->window || host->closed) return PN_OK;
      return window_action_impl(host, action, value);
    });
  }
  return status_on_ui(host, [&]() -> PnStatus {
    return window_action_impl(host, action, value);
  });
}

PnStatus PN_CALL pn_host_window_set_limits(PnHost* host, int maximum, int width, int height) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_set_limits, host, maximum, width, height);
  if (!host) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->window) return PN_E_DEVICE_LOST;
    if (!maximum) {
      host->window.contentMinSize = (width > 0 || height > 0)
          ? NSMakeSize(std::max(0, width), std::max(0, height)) : NSZeroSize;
    } else {
      host->window.contentMaxSize = (width > 0 || height > 0)
          ? NSMakeSize(width > 0 ? width : 100000, height > 0 ? height : 100000)
          : NSMakeSize(100000, 100000);
    }
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_window_set_appearance(PnHost* host, const char* theme_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_set_appearance, host, theme_utf8);
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::string theme = theme_utf8 ?: "system";
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->window) return PN_E_DEVICE_LOST;
    host->theme = theme;
    if (theme == "dark") {
      host->window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
    } else if (theme == "light") {
      host->window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameAqua];
    } else {
      host->window.appearance = nil;
    }
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_window_set_material(PnHost* host, const char* material_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_set_material, host, material_utf8);
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::string material = material_utf8 ?: "";
  return status_on_ui(host, [&]() -> PnStatus {
    return apply_window_material_impl(host, material);
  });
}

PnStatus PN_CALL pn_host_window_set_icon(PnHost* host, const char* path_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_set_icon, host, path_utf8);
  if (!host) return PN_E_INVALID_ARGUMENT;
  std::string path = path_utf8 ?: "";
  return status_on_ui(host, [&]() -> PnStatus {
    host->icon_path = path;
    if (path.empty()) {
      NSApp.applicationIconImage = nil;
      return PN_OK;
    }
    NSImage* image = [[NSImage alloc] initWithContentsOfFile:ns_string(path.c_str())];
    if (!image) return PN_E_INVALID_ARGUMENT;
    NSApp.applicationIconImage = image;
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_window_client_to_screen(PnHost* host, double x, double y,
                                                 int* out_x, int* out_y) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_window_client_to_screen, host, x, y, out_x, out_y);
  if (!host || !out_x || !out_y) return PN_E_INVALID_ARGUMENT;
  return status_on_ui(host, [&]() -> PnStatus {
    if (!host->window) return PN_E_DEVICE_LOST;
    NSView* cv = host->window.contentView;
    CGFloat h = cv ? cv.bounds.size.height : host->window.contentLayoutRect.size.height;
    NSPoint p = NSMakePoint(x, (cv && cv.isFlipped) ? y : (h - y));
    NSPoint in_win = cv ? [cv convertPoint:p toView:nil] : p;
    NSPoint scr = [host->window convertPointToScreen:in_win];
    *out_x = static_cast<int>(std::lround(scr.x));
    *out_y = static_cast<int>(std::lround(primary_screen_height() - scr.y));
    return PN_OK;
  });
}

PnStatus PN_CALL pn_host_dialog(PnHost* host, int kind, const char* title_utf8,
                                const char* default_path_utf8, const char* filters_json_utf8,
                                const char** out_json) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_dialog, host, kind, title_utf8, default_path_utf8, filters_json_utf8, out_json);
  if (out_json) *out_json = nullptr;
  if (!out_json) return PN_E_INVALID_ARGUMENT;
  std::string title = title_utf8 ?: "";
  std::string def_path = default_path_utf8 ?: "";
  std::string filters = filters_json_utf8 ?: "";
  std::string result;
  PnStatus st = sync_on_main([&]() -> PnStatus {
    return dialog_impl(host, kind, title.c_str(), def_path.c_str(), filters.c_str(), result);
  }, 0.0);
  if (st != PN_OK) return st;
  *out_json = copy_string(result);
  return PN_OK;
}

PnStatus PN_CALL pn_host_notification(PnHost* host, const char* title_utf8, const char* body_utf8) {
  PN_HOST_FORWARD_IF_EXTERNAL(pn_host_notification, host, title_utf8, body_utf8);
  (void)host;
  NSString* title = ns_string(title_utf8 ?: "");
  NSString* body = ns_string(body_utf8 ?: "");
  return sync_on_main([&]() -> PnStatus {
    return notification_impl(title, body);
  });
}

#undef PN_HOST_FORWARD_IF_EXTERNAL
}  // extern "C"
