#!/usr/bin/env python3
"""Adapt common macOS keyboard shortcuts in FreeRDP's legacy Mac client."""
from pathlib import Path
import sys

path = Path(sys.argv[1]) / 'MRDPView.m'
text = path.read_text()

def replace_once(old, new):
    global text
    assert text.count(old) == 1, f'Expected one occurrence of {old!r}'
    text = text.replace(old, new)

# Command is the macOS shortcut modifier, while Windows uses Control. Merge
# the flags so holding both physical keys does not leave Control stuck.
anchor = '\tDWORD modFlags = [event modifierFlags] & NSEventModifierFlagDeviceIndependentFlagsMask;'
replace_once(anchor, anchor + '''
\tif (modFlags & NSEventModifierFlagCommand)
\t\tmodFlags |= NSEventModifierFlagControl;
\tmodFlags &= ~NSEventModifierFlagCommand;''')

# AppKit routes Command shortcuts through key equivalents before keyDown:.
# Forward select-all ourselves, including key-up (macOS may not deliver a
# key-up event while Command remains held). Handle both key equivalents and
# direct keyDown delivery to avoid a stuck A when no key-up is sent.
# Command-left is macOS's equivalent
# of Home. Temporarily release the translated Control so it means Home rather
# than Control-Home, and restore it while Command remains held.
anchor = '- (void)keyDown:(NSEvent *)event\n{'
replace_once(anchor, '''- (BOOL)macSendHomeForEvent:(NSEvent *)event
{
\tNSUInteger relevant = [event modifierFlags] & (NSEventModifierFlagCommand |
\t    NSEventModifierFlagControl | NSEventModifierFlagOption | NSEventModifierFlagShift);
\t/* Apple virtual key code 123 is the physical Left Arrow key. */
\tif (!is_connected || relevant != NSEventModifierFlagCommand || [event keyCode] != 123)
\t\treturn NO;
\t[self flagsChanged:event];
\trdpInput *input = instance->context->input;
\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_RELEASE, RDP_SCANCODE_LCONTROL & 0xFF);
\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_DOWN | (RDP_SCANCODE_HOME & KBDEXT),
\t                                  RDP_SCANCODE_HOME & 0xFF);
\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_RELEASE | (RDP_SCANCODE_HOME & KBDEXT),
\t                                  RDP_SCANCODE_HOME & 0xFF);
\tfreerdp_input_send_keyboard_event(input, KBD_FLAGS_DOWN, RDP_SCANCODE_LCONTROL & 0xFF);
\treturn YES;
}

- (BOOL)macSendSelectAllForEvent:(NSEvent *)event
{
\tNSUInteger relevant = [event modifierFlags] & (NSEventModifierFlagCommand |
\t    NSEventModifierFlagControl | NSEventModifierFlagOption | NSEventModifierFlagShift);
\tNSString *chars = [[event charactersIgnoringModifiers] lowercaseString];
\tif (!is_connected || relevant != NSEventModifierFlagCommand || ![chars isEqualToString:@"a"])
\t\treturn NO;
\t[self flagsChanged:event];
\tDWORD keyCode = fixKeyCode([event keyCode], [chars characterAtIndex:0], mfc->appleKeyboardType);
\tDWORD vkcode = GetVirtualKeyCodeFromKeycode(keyCode, WINPR_KEYCODE_TYPE_APPLE);
\tDWORD scancode = GetVirtualScanCodeFromVirtualKeyCode(vkcode, 4);
\tDWORD ext = scancode & KBDEXT;
\tfreerdp_input_send_keyboard_event(instance->context->input, KBD_FLAGS_DOWN | ext, scancode & 0xFF);
\tfreerdp_input_send_keyboard_event(instance->context->input, KBD_FLAGS_RELEASE | ext, scancode & 0xFF);
\treturn YES;
}

- (BOOL)performKeyEquivalent:(NSEvent *)event
{
\tif ([self macSendHomeForEvent:event] || [self macSendSelectAllForEvent:event]) return YES;
\treturn [super performKeyEquivalent:event];
}

''' + anchor + '''
\tif ([self macSendHomeForEvent:event] || [self macSendSelectAllForEvent:event]) return;''')
path.write_text(text)
