#!/usr/bin/env python3
"""Reject Windows Zone.Identifier ADS in a redirected macOS drive.

FreeRDP 3.33.1 does not support named streams for Unix shared drives. Without
this guard, the Windows alternate-stream path is treated as an ordinary Unix
file name. Apply to the pinned FreeRDP source before compiling.
"""
from pathlib import Path
import sys

path = Path(sys.argv[1]) / 'channels' / 'drive' / 'client' / 'drive_main.c'
text = path.read_text(encoding='utf-8')

def replace_once(old, new):
    global text
    if text.count(old) != 1:
        raise ValueError(f'Expected one occurrence: {old!r}')
    text = text.replace(old, new)

anchor = 'static UINT drive_process_irp_create(DRIVE_DEVICE* drive, IRP* irp)\n{'
replace_once(anchor, '''/* Windows represents the download origin as a named NTFS stream.  The
 * Unix backend cannot represent it and must not create a fake ordinary file.
 * Only match the specific stream, allowing the optional :$DATA stream type.
 * Inspect the server-supplied UTF-16 length rather than assuming termination. */
static BOOL drive_is_zone_identifier_stream(const WCHAR* path, size_t units)
{
    static const char suffix[] = ":zone.identifier";
    static const char type[] = ":$data";
    if (!path) return FALSE;
    while (units && path[units - 1] == 0) units--;
    size_t colon = units;
    for (size_t i = units; i > 0; i--) {
        WCHAR ch = path[i - 1];
        if (ch == L'/' || ch == L'\\\\') break;
        if (ch == L':') colon = i - 1;
    }
    if (colon == units) return FALSE;
    size_t rem = units - colon;
    const size_t n = sizeof(suffix) - 1;
    const size_t t = sizeof(type) - 1;
    if (rem != n && rem != n + t) return FALSE;
    for (size_t i = 0; i < rem; i++) {
        WCHAR actual = path[colon + i];
        if (actual >= L'A' && actual <= L'Z') actual += (L'a' - L'A');
        char expected = (i < n) ? suffix[i] : type[i - n];
        if (actual != (WCHAR)expected) return FALSE;
    }
    return TRUE;
}

''' + anchor)

anchor = '\tconst WCHAR* path = Stream_ConstPointer(irp->input);\n\tUINT32 FileId = irp->devman->id_sequence++;'
replace_once(anchor, '''\tconst WCHAR* path = Stream_ConstPointer(irp->input);
#ifndef _WIN32
\tif (PathLength % sizeof(WCHAR) != 0) return ERROR_INVALID_DATA;
\tif (drive_is_zone_identifier_stream(path, PathLength / sizeof(WCHAR)))
\t{
\t\tirp->IoStatus = STATUS_NOT_SUPPORTED;
\t\tStream_Write_UINT32(irp->output, 0); /* FileId */
\t\tStream_Write_UINT8(irp->output, 0);  /* Information */
\t\treturn CHANNEL_RC_OK;
\t}
#endif
\tUINT32 FileId = irp->devman->id_sequence++;''')

path.write_text(text, encoding='utf-8')
