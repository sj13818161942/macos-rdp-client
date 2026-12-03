#!/usr/bin/env python3
"""Add a show-password checkbox to FreeRDP 3.33.1's macOS login sheet.

Keep the secure XIB field as the default.  A regular field is placed on top
only while the user asks to see the password; nothing is saved to disk.
"""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


def replace_once(text, before, after):
    count = text.count(before)
    if count != 1:
        raise RuntimeError(f"expected one occurrence, found {count}: {before!r}")
    return text.replace(before, after, 1)


root = Path(sys.argv[1])
# Fail the build rather than accidentally shipping an unmasked default field.
nib = ET.parse(root / "PasswordDialog.xib")
outlets = [e for e in nib.iter("outlet") if e.get("property") == "passwordText"]
if len(outlets) != 1:
    raise RuntimeError("password field outlet not found")
fields = [e for e in nib.iter() if e.get("id") == outlets[0].get("destination")]
if len(fields) != 1 or fields[0].tag != "secureTextField":
    raise RuntimeError("password field must remain secure by default")

header_path = root / "PasswordDialog.h"
header = header_path.read_text(encoding="utf-8")
header = replace_once(header, "\tNSTextField *passwordText;\n", """\
\tNSTextField *passwordText;
\tNSTextField *visiblePasswordText;
\tNSButton *showPasswordButton;
""")
header_path.write_text(header, encoding="utf-8")

source_path = root / "PasswordDialog.m"
source = source_path.read_text(encoding="utf-8")
source = replace_once(source, "\t[self.window setTitle:self.serverHostname];", """\
\t/* Preserve the secure field from the nib; overlay a plain field only on request. */
\tNSView *container = [self.passwordText superview];
\tvisiblePasswordText = [[NSTextField alloc] initWithFrame:[self.passwordText frame]];
\t[visiblePasswordText setTranslatesAutoresizingMaskIntoConstraints:NO];
\t[visiblePasswordText setEditable:YES];
\t[visiblePasswordText setSelectable:YES];
\t[visiblePasswordText setBezeled:YES];
\t[visiblePasswordText setDrawsBackground:YES];
\t[visiblePasswordText setFont:[self.passwordText font]];
\t[[visiblePasswordText cell] setPlaceholderString:@"Password"];
\t[visiblePasswordText setHidden:YES];
\t[container addSubview:visiblePasswordText];

\tshowPasswordButton = [[NSButton alloc] initWithFrame:NSZeroRect];
\t[showPasswordButton setButtonType:NSSwitchButton];
\t[showPasswordButton setTitle:@"显示密码"];
\t[showPasswordButton setState:NSControlStateValueOff];
\t[showPasswordButton setTarget:self];
\t[showPasswordButton setAction:@selector(togglePasswordVisibility:)];
\t[showPasswordButton setTranslatesAutoresizingMaskIntoConstraints:NO];
\t[container addSubview:showPasswordButton];

\t[NSLayoutConstraint activateConstraints:@[
\t    [visiblePasswordText.leadingAnchor constraintEqualToAnchor:self.passwordText.leadingAnchor],
\t    [visiblePasswordText.trailingAnchor constraintEqualToAnchor:self.passwordText.trailingAnchor],
\t    [visiblePasswordText.topAnchor constraintEqualToAnchor:self.passwordText.topAnchor],
\t    [visiblePasswordText.bottomAnchor constraintEqualToAnchor:self.passwordText.bottomAnchor],
\t    [showPasswordButton.leadingAnchor constraintEqualToAnchor:self.passwordText.leadingAnchor],
\t    [showPasswordButton.topAnchor constraintEqualToAnchor:self.passwordText.bottomAnchor constant:12]
\t]];
\t[showPasswordButton setNextKeyView:[self.passwordText nextKeyView]];
\t[self.usernameText setNextKeyView:self.passwordText];
\t[self.passwordText setNextKeyView:showPasswordButton];
\t[visiblePasswordText setNextKeyView:showPasswordButton];
\t[self.window setTitle:self.serverHostname];""")
anchor = "- (IBAction)onOK:(NSObject *)sender"
source = replace_once(source, anchor, """\
/* A field editor can contain newer text than the control's committed value. */
- (NSString *)currentPasswordValue:(NSTextField *)field
{
\tNSText *editor = [field currentEditor];
\treturn editor ? [editor string] : [field stringValue];
}

- (void)togglePasswordVisibility:(id)sender
{
\t(void)sender;
\tBOOL show = [showPasswordButton state] == NSControlStateValueOn;
\tNSTextField *oldField = show ? self.passwordText : visiblePasswordText;
\tNSTextField *newField = show ? visiblePasswordText : self.passwordText;
\tNSText *editor = [oldField currentEditor];
\tBOOL wasEditing = editor != nil;
\tNSString *value = [[self currentPasswordValue:oldField] copy];
\tif (wasEditing)
\t\t[self.window makeFirstResponder:nil];
\t[newField setStringValue:value];
\t[value release];
\t[oldField setStringValue:@""];
\t[oldField setHidden:YES];
\t[newField setHidden:NO];
\t[self.usernameText setNextKeyView:newField];
\tif (wasEditing)
\t\t[self.window makeFirstResponder:newField];
}

""" + anchor)
source = replace_once(source, "\tself.password = self.passwordText.stringValue;", """\
\tNSTextField *activePasswordField = [showPasswordButton state] == NSControlStateValueOn
\t    ? visiblePasswordText : self.passwordText;
\tself.password = [self currentPasswordValue:activePasswordField];""")
source = replace_once(source, "\t[passwordText release];", """\
\t[passwordText release];
\t[visiblePasswordText release];
\t[showPasswordButton release];""")
source_path.write_text(source, encoding="utf-8")
