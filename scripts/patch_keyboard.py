#!/usr/bin/env python3
"""Experimental shortcut routing for an unpatched FreeRDP 3.33.1 Mac client.

Not used by the production build. Apply instead of patch_keyboard.py, after
patch_dynamic.py. Requires real macOS event-routing and RDP regression tests.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def replace_once(text, old, new):
    assert text.count(old) == 1, f'Expected one occurrence of {old!r}'
    return text.replace(old, new)

view_path = root / 'MRDPView.m'
view = view_path.read_text()

# A bare Command is local: don't emit either Windows or Control for it. Real
# Control continues through the upstream flagsChanged state machine unchanged.
anchor = '\tDWORD modFlags = [event modifierFlags] & NSEventModifierFlagDeviceIndependentFlagsMask;'
view = replace_once(view, anchor, anchor + '\n\tmodFlags &= ~NSEventModifierFlagCommand;')

# Track swallowed key-downs so key-up is swallowed even when Command has been
# released first. A single process uses one remote view, as in the app today.
anchor = '- (void)keyDown:(NSEvent *)event\n{'
view = replace_once(view, anchor, '''static NSMutableIndexSet *macConsumedShortcutKeys = nil;

- (BOOL)macHandleShortcutEvent:(NSEvent *)event
{
\tif (!is_connected || !instance || !instance->context || !instance->context->input)
\t\treturn NO;
\tif (!macConsumedShortcutKeys)
\t\tmacConsumedShortcutKeys = [[NSMutableIndexSet alloc] init];
\tNSUInteger code = [event keyCode];
\tif ([event type] == NSEventTypeKeyUp) {
\t\tif ([macConsumedShortcutKeys containsIndex:code]) {
\t\t\t[macConsumedShortcutKeys removeIndex:code];
\t\t\treturn YES;
\t\t}
\t\treturn NO;
\t}
\tif ([event type] != NSEventTypeKeyDown) return NO;
\tNSUInteger modifiers = [event modifierFlags] & (NSEventModifierFlagCommand |
\t    NSEventModifierFlagControl | NSEventModifierFlagOption | NSEventModifierFlagShift);
\tif (modifiers != NSEventModifierFlagCommand) return NO;
\tNSString *characters = [[event charactersIgnoringModifiers] lowercaseString];
\tBOOL isHome = code == 123; /* ANSI/ISO Apple Left Arrow */
\tBOOL supported = [characters length] == 1 &&
\t    [@"acvxzysf" rangeOfString:characters].location != NSNotFound;
\tif (!isHome && !supported) return NO;
\t[macConsumedShortcutKeys addIndex:code];
\tif ([event isARepeat]) return YES;
\t[self flagsChanged:event]; /* synchronize physical modifiers */
\trdpInput *input = instance->context->input;
\tif (isHome) {
\t\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_DOWN | (RDP_SCANCODE_HOME & KBDEXT),
\t\t                                  RDP_SCANCODE_HOME & 0xFF);
\t\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_RELEASE | (RDP_SCANCODE_HOME & KBDEXT),
\t\t                                  RDP_SCANCODE_HOME & 0xFF);
\t} else {
\t\tDWORD keyCode = fixKeyCode((DWORD)code, [characters characterAtIndex:0], mfc->appleKeyboardType);
\t\tDWORD vkcode = GetVirtualKeyCodeFromKeycode(keyCode, WINPR_KEYCODE_TYPE_APPLE);
\t\tDWORD scancode = GetVirtualScanCodeFromVirtualKeyCode(vkcode, 4);
\t\tDWORD ext = scancode & KBDEXT;
\t\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_DOWN, RDP_SCANCODE_LCONTROL & 0xFF);
\t\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_DOWN | ext, scancode & 0xFF);
\t\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_RELEASE | ext, scancode & 0xFF);
\t\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_RELEASE, RDP_SCANCODE_LCONTROL & 0xFF);
\t}
\treturn YES;
}

''' + anchor)
view = replace_once(view, '- (void)pause\n{', '''- (void)pause
{
\tdispatch_async(dispatch_get_main_queue(), ^{
\t\t[macConsumedShortcutKeys removeAllIndexes];
\t});''')
view_path.write_text(view)

delegate_path = root / 'cli' / 'AppDelegate.m'
delegate = delegate_path.read_text()
anchor = 'static AppDelegate *_singleDelegate = nil;'
delegate = replace_once(delegate, anchor, '''@interface MRDPView (MacShortcutRouting)
- (BOOL)macHandleShortcutEvent:(NSEvent *)event;
@end

static id macShortcutMonitor = nil;
''' + anchor)
anchor = '\tmfc->view = (void *)mrdpView;'
delegate = replace_once(delegate, anchor, anchor + '''
\tmacShortcutMonitor = [NSEvent addLocalMonitorForEventsMatchingMask:(NSEventMaskKeyDown | NSEventMaskKeyUp)
\t    handler:^NSEvent *(NSEvent *event) {
\t\tif ([event window] == window && [window firstResponder] == mrdpView &&
\t\t    [mrdpView macHandleShortcutEvent:event]) return nil;
\t\treturn event;
\t}];''')
anchor = '- (void)applicationWillTerminate:(NSNotification *)notification\n{'
delegate = replace_once(delegate, anchor, anchor + '''
\tif (macShortcutMonitor) {
\t\t[NSEvent removeMonitor:macShortcutMonitor];
\t\tmacShortcutMonitor = nil;
\t}''')
delegate_path.write_text(delegate)
