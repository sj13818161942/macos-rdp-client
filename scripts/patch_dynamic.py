#!/usr/bin/env python3
"""Add RDP display-control updates to FreeRDP 3.33.1's legacy Mac client.

Run after the window scaling patch embedded in build.sh. This is intentionally
version-pinned; assertions stop the build when upstream context changes.
"""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])

def replace_once(text, old, new):
    assert text.count(old) == 1, f'Expected one occurrence of {old!r}'
    return text.replace(old, new)

view_path = root / 'MRDPView.m'
view = view_path.read_text()
view = replace_once(view, '#import "Clipboard.h"', '''#import "Clipboard.h"
#include <freerdp/client/disp.h>
#include <math.h>

/* One session per MacFreeRDP process. Synchronize the channel pointer with
 * disconnect, which can run concurrently with the main-thread resize timer. */
static DispClientContext *macDisplayControl = NULL;
static BOOL macDisplayReady = FALSE;
static UINT32 macLastWidth = 0, macLastHeight = 0;
static UINT64 macDisplayMaxArea = 0;

static UINT macDisplayCaps(DispClientContext *disp, UINT32 n, UINT32 a, UINT32 b)
{
    @synchronized([MRDPView class]) {
        if (macDisplayControl == disp) {
            macDisplayReady = (n > 0);
            macDisplayMaxArea = (UINT64)a * (UINT64)b;
        }
    }
    dispatch_async(dispatch_get_main_queue(), ^{
        [[NSNotificationCenter defaultCenter] postNotificationName:@"MacRdpDisplayReady" object:nil];
    });
    return CHANNEL_RC_OK;
}

BOOL mac_request_display_resize(UINT32 width, UINT32 height)
{
    if (width < 200) width = 200;
    if (height < 200) height = 200;
    if (width > 8192) width = 8192;
    if (height > 8192) height = 8192;
    width -= width % 2;
    @synchronized([MRDPView class]) {
        if (!macDisplayReady || !macDisplayControl || !macDisplayControl->SendMonitorLayout) return FALSE;
        if (macDisplayMaxArea && (UINT64)width * height > macDisplayMaxArea) {
            double scale = sqrt((double)macDisplayMaxArea / ((double)width * height));
            width = ((UINT32)(width * scale)) & ~1U;
            height = (UINT32)(height * scale);
            if (width < 200 || height < 200) return FALSE;
        }
        if (width == macLastWidth && height == macLastHeight) return TRUE;
        DISPLAY_CONTROL_MONITOR_LAYOUT layout = { 0 };
        layout.Flags = DISPLAY_CONTROL_MONITOR_PRIMARY;
        layout.Width = width;
        layout.Height = height;
        layout.PhysicalWidth = (UINT32)(width * 25.4 / 75.0 + 0.5);
        layout.PhysicalHeight = (UINT32)(height * 25.4 / 75.0 + 0.5);
        layout.DesktopScaleFactor = 100;
        layout.DeviceScaleFactor = 100;
        NSLog(@"[RDP display] sending user resize %u x %u", width, height);
        UINT result = macDisplayControl->SendMonitorLayout(macDisplayControl, 1, &layout);
        if (result == CHANNEL_RC_OK) { macLastWidth = width; macLastHeight = height; }
        else NSLog(@"Display resize failed: %u", result);
        return result == CHANNEL_RC_OK;
    }
    return FALSE;
}''')

# Do not let the legacy fullscreen path override the explicitly requested
# initial remote resolution with NSScreen's size in logical points.
view = replace_once(view, '''\t\tif (!freerdp_settings_set_uint32(settings, FreeRDP_DesktopWidth, screenFrame.size.width))
\t\t\treturn -1;
\t\tif (!freerdp_settings_set_uint32(settings, FreeRDP_DesktopHeight, screenFrame.size.height))
\t\t\treturn -1;
''', '')
# The enclosing window is switched to fullscreen by mac_set_view_size. Avoid a
# second, competing fullscreen transition on the embedded view itself.
view = replace_once(view, '''\tif (freerdp_settings_get_bool(settings, FreeRDP_Fullscreen))
\t{
\t\t[self enterFullScreenMode:[NSScreen mainScreen] withOptions:nil];
\t}
\telse
\t{
\t\t[self exitFullScreenModeWithOptions:nil];
\t}
''', '')

connected = '''\tif (strcmp(e->name, CLIPRDR_SVC_CHANNEL_NAME) == 0)
\t{
\t\tmac_cliprdr_init(mfc, (CliprdrClientContext *)e->pInterface);
\t}'''
view = replace_once(view, connected, connected + '''
\telse if (strcmp(e->name, DISP_DVC_CHANNEL_NAME) == 0)
\t{
\t\t@synchronized([MRDPView class]) {
\t\t\tmacDisplayControl = (DispClientContext *)e->pInterface;
\t\t\tmacDisplayReady = FALSE;
\t\t\tmacLastWidth = macLastHeight = 0;
\t\t\tmacDisplayMaxArea = 0;
\t\t\tmacDisplayControl->DisplayControlCaps = macDisplayCaps;
\t\t}
\t}''')
disconnected = '''\tif (strcmp(e->name, CLIPRDR_SVC_CHANNEL_NAME) == 0)
\t{
\t\tmac_cliprdr_uninit(mfc, (CliprdrClientContext *)e->pInterface);
\t}'''
view = replace_once(view, disconnected, disconnected + '''
\telse if (strcmp(e->name, DISP_DVC_CHANNEL_NAME) == 0)
\t{
\t\t@synchronized([MRDPView class]) {
\t\t\tif (macDisplayControl == e->pInterface) {
\t\t\t\tmacDisplayReady = FALSE;
\t\t\t\tmacDisplayControl = NULL;
\t\t\t}
\t\t}
\t}''')
view = replace_once(view, '\tgdi_free(instance);', '''\t@synchronized([MRDPView class]) {
\t\tmacDisplayReady = FALSE;
\t\tmacDisplayControl = NULL;
\t\tif (view && view->bitmap_context) {
\t\t\tCGContextRelease(view->bitmap_context);
\t\t\tview->bitmap_context = NULL;
\t\t}
\t\tgdi_free(instance);
\t}''')

# Keep temporary scaling and mouse mapping correct while awaiting the server.
view = replace_once(view,
    'freerdp_settings_get_bool(mfc->common.context.settings, FreeRDP_SmartSizing) &&',
    '(freerdp_settings_get_bool(mfc->common.context.settings, FreeRDP_SmartSizing) ||\n'
    '\t     freerdp_settings_get_bool(mfc->common.context.settings, FreeRDP_DynamicResolutionUpdate)) &&')
view = replace_once(view, '\t[view setFrameSize:NSMakeSize(mfc->width, mfc->height)];',
                    '\t/* Keep the view at the user-selected window size. */')
anchor = '\tview->bitmap_context = mac_create_bitmap_context(instance->context);'
view = replace_once(view, anchor, anchor + '''
\tNSLog(@"[RDP display] connected framebuffer %u x %u",
\t      freerdp_settings_get_uint32(instance->context->settings, FreeRDP_DesktopWidth),
\t      freerdp_settings_get_uint32(instance->context->settings, FreeRDP_DesktopHeight));''')
anchor = '\tmfc->height = freerdp_settings_get_uint32(settings, FreeRDP_DesktopHeight);'
view = replace_once(view, anchor, anchor + '''
\tNSLog(@"[RDP display] server resized framebuffer %u x %u", mfc->width, mfc->height);''')
# The upstream resize releases the CGContext and reallocates its framebuffer on
# the RDP thread, while drawRect may access the old CGContext on the UI thread.
# Hold the same lock during framebuffer replacement and image snapshot/drawing.
start = view.index('- (void)drawRect:(NSRect)rect')
following = re.search(r'\n[-+]\s*\(', view[start + 1:])
assert following, 'Method following drawRect not found'
end = start + 1 + following.start()
draw = view[start:end]
anchor = '\tif (self->bitmap_context)\n\t{'
draw = replace_once(draw, anchor, '\t@synchronized([MRDPView class]) {\n' + anchor)
end_brace = draw.rfind('\n}')
assert end_brace >= 0, 'drawRect closing brace not found'
draw = draw[:end_brace] + '\n\t}' + draw[end_brace:]
view = view[:start] + draw + view[end:]
anchor = '\tCGContextRef old_context = view->bitmap_context;'
view = replace_once(view, anchor, '\t@synchronized([MRDPView class]) {\n' + anchor)
anchor = '\tmfc->client_width = mfc->width;'
view = replace_once(view, anchor, '\t}\n' + anchor)
# Ask again on connection, in case the capabilities notification came earlier.
anchor = '\t\t[view setIs_connected:1];'
view = replace_once(view, anchor, anchor + '''
\t\tdispatch_async(dispatch_get_main_queue(), ^{
\t\t\t[[NSNotificationCenter defaultCenter] postNotificationName:@"MacRdpDisplayReady" object:nil];
\t\t});''')
view_path.write_text(view)

client_path = root / 'mf_client.m'
client = client_path.read_text()
client = replace_once(client,
    '!freerdp_settings_get_bool(mfc->common.context.settings, FreeRDP_SmartSizing) ||',
    '(!freerdp_settings_get_bool(mfc->common.context.settings, FreeRDP_SmartSizing) &&\n'
    '\t     !freerdp_settings_get_bool(mfc->common.context.settings, FreeRDP_DynamicResolutionUpdate)) ||')
client_path.write_text(client)

delegate_path = root / 'cli' / 'AppDelegate.m'
delegate = delegate_path.read_text()
delegate = replace_once(delegate, '#import "AppDelegate.h"', '#import "AppDelegate.h"\n#include <math.h>')
anchor = '\t\tWINPR_ASSERT(settings);'
delegate = replace_once(delegate, anchor, anchor + '''
\t\tNSLog(@"[RDP display] initial request %u x %u",
\t\t      freerdp_settings_get_uint32(settings, FreeRDP_DesktopWidth),
\t\t      freerdp_settings_get_uint32(settings, FreeRDP_DesktopHeight));''')
delegate = replace_once(delegate, 'void mac_set_view_size(rdpContext *context, MRDPView *view);',
    'void mac_set_view_size(rdpContext *context, MRDPView *view);\n'
    'BOOL mac_request_display_resize(UINT32 width, UINT32 height);\n'
    'static BOOL macWindowBaselineSet = FALSE;\n'
    'static BOOL macWindowResizePending = FALSE;\n'
    'static BOOL macInitialFullscreenEntered = FALSE;\n'
    'static BOOL macUserIsResizing = FALSE;\n'
    'static BOOL macUserFullscreenChange = FALSE;\n'
    'static NSSize macWindowBaseline = { 0, 0 };')
delegate = replace_once(delegate, '''\t\tif (freerdp_settings_get_bool(settings, FreeRDP_Fullscreen))
\t\t{
\t\t\t(void)freerdp_settings_set_uint32(settings, FreeRDP_DesktopWidth,
\t\t\t                                  screenFrame.size.width);
\t\t\t(void)freerdp_settings_set_uint32(settings, FreeRDP_DesktopHeight,
\t\t\t                                  screenFrame.size.height);
\t\t}
''', '')
delegate = replace_once(delegate, '\t[[view window] setContentAspectRatio:innerRect.size];',
                        '\t/* The remote resolution follows the window aspect ratio. */')
anchor = '\t[mrdpView setNeedsDisplay:YES];\n}'
delegate = replace_once(delegate, anchor, '''\t[mrdpView setNeedsDisplay:YES];
\t/* Only live user resizing may request a remote size during this event. */
\tif (!macWindowBaselineSet || !macUserIsResizing || NSEqualSizes(area.size, macWindowBaseline)) return;
\tmacWindowBaseline = area.size;
\tmacWindowResizePending = TRUE;
\t[NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(rdpSendDisplaySize) object:nil];
\t[self performSelector:@selector(rdpSendDisplaySize) withObject:nil afterDelay:0.7];
}

- (void)rdpSendDisplaySize
{
\tif (!context || !mrdpView || !mrdpView.is_connected) return;
\tNSSize size = [[window contentView] bounds].size;
\tif (macWindowResizePending && size.width >= 1 && size.height >= 1 &&
\t    mac_request_display_resize((UINT32)size.width, (UINT32)size.height))
\t\tmacWindowResizePending = FALSE;
}

- (void)rdpQueueUserWindowChange
{
\tif (!context || !mrdpView || !mrdpView.is_connected || !macWindowBaselineSet) return;
\tNSSize size = [[window contentView] bounds].size;
\tif (size.width < 1 || size.height < 1 || NSEqualSizes(size, macWindowBaseline)) return;
\tmacWindowBaseline = size;
\tmacWindowResizePending = TRUE;
\t[NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(rdpSendDisplaySize) object:nil];
\t[self performSelector:@selector(rdpSendDisplaySize) withObject:nil afterDelay:0.7];
}

- (void)rdpUserResizeStarted:(NSNotification *)notification
{
\t(void)notification;
\tmacUserIsResizing = TRUE;
}

- (void)rdpUserResizeEnded:(NSNotification *)notification
{
\t(void)notification;
\tmacUserIsResizing = FALSE;
\t[self rdpQueueUserWindowChange];
}

- (void)rdpFullscreenWillChange:(NSNotification *)notification
{
\t(void)notification;
\tmacUserFullscreenChange = macWindowBaselineSet && mrdpView && mrdpView.is_connected;
}

- (void)rdpFullscreenDidChange:(NSNotification *)notification
{
\t(void)notification;
\tif (!macUserFullscreenChange) return;
\tmacUserFullscreenChange = FALSE;
\t[self rdpQueueUserWindowChange];
}

- (BOOL)windowShouldZoom:(NSWindow *)sender toFrame:(NSRect)frame
{
\t(void)sender; (void)frame;
\treturn NO;
}

- (void)rdpDisplayReady:(NSNotification *)notification
{
\tif ([[notification name] isEqualToString:NSWindowDidEnterFullScreenNotification])
\t\tmacInitialFullscreenEntered = TRUE;
\tif (!context || !mrdpView || !mrdpView.is_connected) return;
\tif (!macWindowBaselineSet && freerdp_settings_get_bool(context->settings, FreeRDP_Fullscreen) &&
\t    !macInitialFullscreenEntered) return;
\tif (!macWindowBaselineSet) {
\t\tmacWindowBaseline = [[window contentView] bounds].size;
\t\tmacWindowBaselineSet = TRUE;
\t}
\tif (macWindowResizePending) {
\t\t[NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(rdpSendDisplaySize) object:nil];
\t\t[self performSelector:@selector(rdpSendDisplaySize) withObject:nil afterDelay:0.7];
\t}
}''')
anchor = '\t                                           object:window];'
delegate = replace_once(delegate, anchor, anchor + '''
\t[[NSNotificationCenter defaultCenter] addObserver:self
\t                                         selector:@selector(rdpDisplayReady:)
\t                                             name:@"MacRdpDisplayReady" object:nil];''')
anchor = '\t                                             name:@"MacRdpDisplayReady" object:nil];'
delegate = replace_once(delegate, anchor, anchor + '''
\t[[NSNotificationCenter defaultCenter] addObserver:self
\t                                         selector:@selector(rdpDisplayReady:)
\t                                             name:NSWindowDidEnterFullScreenNotification object:window];''')
anchor = '\t                                             name:NSWindowDidEnterFullScreenNotification object:window];'
delegate = replace_once(delegate, anchor, anchor + '''
\t[[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(rdpUserResizeStarted:)
\t                                             name:NSWindowWillStartLiveResizeNotification object:window];
\t[[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(rdpUserResizeEnded:)
\t                                             name:NSWindowDidEndLiveResizeNotification object:window];
\t[[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(rdpFullscreenWillChange:)
\t                                             name:NSWindowWillEnterFullScreenNotification object:window];
\t[[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(rdpFullscreenWillChange:)
\t                                             name:NSWindowWillExitFullScreenNotification object:window];
\t[[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(rdpFullscreenDidChange:)
\t                                             name:NSWindowDidEnterFullScreenNotification object:window];
\t[[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(rdpFullscreenDidChange:)
\t                                             name:NSWindowDidExitFullScreenNotification object:window];
\tif (![window delegate]) [window setDelegate:(id<NSWindowDelegate>)self];
\t/* Disable the green zoom/full-screen button and system full-screen entry. */
\t[window setStyleMask:([window styleMask] & ~NSWindowStyleMaskResizable)];
\tNSWindowCollectionBehavior behavior = [window collectionBehavior];
\tbehavior &= ~(NSWindowCollectionBehaviorFullScreenPrimary | NSWindowCollectionBehaviorFullScreenAuxiliary);
\t[window setCollectionBehavior:(behavior | NSWindowCollectionBehaviorFullScreenNone)];
\t[[window standardWindowButton:NSWindowZoomButton] setEnabled:NO];''')
# Keep the initially requested desktop resolution, but fit its containing
# window inside a smaller screen's visible area in AppKit logical points.
anchor = '\touterRect.size = [[view window] frameRectForContentRect:innerRect].size;'
delegate = replace_once(delegate, anchor, '''\tNSWindow *rdpWindow = [view window];
\tNSScreen *screen = [rdpWindow screen] ?: [NSScreen mainScreen];
\tNSRect visible = [screen visibleFrame];
\tNSRect decoration = [rdpWindow frameRectForContentRect:NSZeroRect];
\tCGFloat availableHeight = MAX(1.0, visible.size.height - decoration.size.height);
\tCGFloat scale = MIN(1.0, MIN(visible.size.width / innerRect.size.width,
\t                               availableHeight / innerRect.size.height));
\tNSRect fitted = innerRect;
\tfitted.size.width = MAX(1.0, floor(innerRect.size.width * scale));
\tfitted.size.height = MAX(1.0, floor(innerRect.size.height * scale));
\touterRect.size = [rdpWindow frameRectForContentRect:fitted].size;
\touterRect.origin.x = MIN(MAX(outerRect.origin.x, NSMinX(visible)), NSMaxX(visible) - outerRect.size.width);
\touterRect.origin.y = MIN(MAX(outerRect.origin.y, NSMinY(visible)), NSMaxY(visible) - outerRect.size.height);''')
# A server response changes the framebuffer, not the user's window size.
start = delegate.index('void AppDelegate_ResizeWindowEventHandler(void *ctx, const ResizeWindowEventArgs *e)\n{')
head, tail = delegate[:start], delegate[start:]
tail = replace_once(tail, 'mac_set_view_size(context, mfc->view);',
                    '[_singleDelegate rdpWindowDidResize:nil];')
delegate = head + tail
# The session is always windowed, even if an external setting requests fullscreen.
delegate = replace_once(delegate, '''\tif (freerdp_settings_get_bool(context->settings, FreeRDP_Fullscreen))
\t\t[[view window] toggleFullScreen:nil];''', '')
delegate_path.write_text(delegate)
