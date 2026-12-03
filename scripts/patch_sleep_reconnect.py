#!/usr/bin/env python3
"""Add wake-triggered RDP reconnection to FreeRDP 3.33.1's Mac client.

Apply to client/Mac after the project's other Mac patches. This patch only
signals the worker from NSWorkspace; all FreeRDP calls run on the worker.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def replace_once(text, old, new):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f'expected one occurrence, found {count}: {old!r}')
    return text.replace(old, new, 1)

header_path = root / 'mfreerdp.h'
header = header_path.read_text()
header = replace_once(header, '\tHANDLE stopEvent;\n', '''\tHANDLE stopEvent;
\t/* Manual-reset notifications for worker and callbacks. */
\tHANDLE wakeReconnectEvent;
\tHANDLE reconnectingEvent;
''')
header_path.write_text(header)

client_path = root / 'mf_client.m'
client = client_path.read_text()
client = replace_once(client, '\tcontext->instance->PreConnect = mac_pre_connect;', '''\tmfc->wakeReconnectEvent = CreateEvent(nullptr, TRUE, FALSE, nullptr);
\tmfc->reconnectingEvent = CreateEvent(nullptr, TRUE, FALSE, nullptr);
\tif (!mfc->wakeReconnectEvent || !mfc->reconnectingEvent)
\t{
\t\tif (mfc->wakeReconnectEvent)
\t\t\t(void)CloseHandle(mfc->wakeReconnectEvent);
\t\tif (mfc->reconnectingEvent)
\t\t\t(void)CloseHandle(mfc->reconnectingEvent);
\t\t(void)CloseHandle(mfc->stopEvent);
\t\treturn FALSE;
\t}
\tcontext->instance->PreConnect = mac_pre_connect;''')
client = replace_once(client, '\t(void)CloseHandle(mfc->stopEvent);\n}', '''\t(void)CloseHandle(mfc->wakeReconnectEvent);
\t(void)CloseHandle(mfc->reconnectingEvent);
\t(void)CloseHandle(mfc->stopEvent);
}''')
client = replace_once(client, '\tfreerdp_client_common_stop(context);', '''\t(void)SetEvent(mfc->stopEvent);
\tfreerdp_client_common_stop(context);''')
client_path.write_text(client)

view_path = root / 'MRDPView.m'
view = view_path.read_text()
view = replace_once(view, '#import "freerdp/client/cmdline.h"', '#import "freerdp/client/cmdline.h"\n#import "freerdp/client.h"')
view = replace_once(view, 'static DWORD WINAPI mac_client_thread(void *param);', r'''static BOOL mac_retry_connection(freerdp *instance, mfContext *mfc)
{
    /* All transport calls happen on this worker. Closing the window sets
     * stopEvent before aborting any in-flight connect. Backoff is interruptible. */
    const UINT32 info = freerdp_error_info(instance);
    BOOL connected = FALSE;
    if (info != ERRINFO_SUCCESS && info != ERRINFO_GRAPHICS_SUBSYSTEM_FAILED)
        goto done;
    (void)SetEvent(mfc->reconnectingEvent);
    [[NSApp delegate] performSelectorOnMainThread:@selector(macShowReconnecting)
                                      withObject:nil waitUntilDone:NO];
    for (unsigned int attempt = 0; attempt < 20; attempt++)
    {
        if (WaitForSingleObject(mfc->stopEvent, 2000) == WAIT_OBJECT_0)
            break;
        if (freerdp_reconnect(instance))
        {
            connected = TRUE;
            break;
        }
        switch (freerdp_get_last_error(instance->context))
        {
            case FREERDP_ERROR_CONNECT_CANCELLED:
            case FREERDP_ERROR_CONNECT_LOGON_FAILURE:
            case FREERDP_ERROR_CONNECT_CLIENT_REVOKED:
            case FREERDP_ERROR_CONNECT_WRONG_PASSWORD:
            case FREERDP_ERROR_CONNECT_ACCESS_DENIED:
            case FREERDP_ERROR_CONNECT_ACCOUNT_RESTRICTION:
            case FREERDP_ERROR_CONNECT_ACCOUNT_LOCKED_OUT:
            case FREERDP_ERROR_CONNECT_ACCOUNT_EXPIRED:
            case FREERDP_ERROR_CONNECT_ACCOUNT_DISABLED:
            case FREERDP_ERROR_CONNECT_PASSWORD_MUST_CHANGE:
            case FREERDP_ERROR_CONNECT_NO_OR_MISSING_CREDENTIALS:
                goto done;
            default:
                break;
        }
    }
done:
    (void)ResetEvent(mfc->reconnectingEvent);
    [[NSApp delegate] performSelectorOnMainThread:@selector(macHideReconnecting)
                                      withObject:nil waitUntilDone:NO];
    if (!connected && WaitForSingleObject(mfc->stopEvent, 0) != WAIT_OBJECT_0)
        [[NSApp delegate] performSelectorOnMainThread:@selector(rdpConnectError:)
                                          withObject:@"远程连接已断开，自动重连失败。请检查网络后重新连接。"
                                       waitUntilDone:NO];
    return connected;
}

static DWORD WINAPI mac_client_thread(void *param);''')
view = replace_once(view, '\t\t[view setIs_connected:1];', '''\t\t[view setIs_connected:1];
\t\t/* A wake during the login dialog must not restart a fresh connection. */
\t\t(void)ResetEvent(mfc->wakeReconnectEvent);
\t\t/* Bound each network connection attempt; do not persist any password. */
\t\t(void)freerdp_settings_set_uint32(settings, FreeRDP_TcpConnectTimeout, 5000);
''')
view = replace_once(view, '\t\tevents[nCount++] = inputEvent;\n\n\t\tnCountBase', '\t\tevents[nCount++] = inputEvent;\n\t\tevents[nCount++] = mfc->wakeReconnectEvent;\n\n\t\tnCountBase')
view = replace_once(view, '''\t\t\tif (WaitForSingleObject(inputEvent, 0) == WAIT_OBJECT_0)
\t\t\t{
\t\t\t\tinput_activity_cb(instance);
\t\t\t}''', '''\t\t\tif (WaitForSingleObject(mfc->wakeReconnectEvent, 0) == WAIT_OBJECT_0)
\t\t\t{
\t\t\t\t(void)ResetEvent(mfc->wakeReconnectEvent);
\t\t\t\t/* Network sockets may remain half-open after sleep; don't wait for
\t\t\t\t * a TCP timeout. freerdp_reconnect closes the old transport itself. */
\t\t\t\tBOOL connected = mac_retry_connection(instance, mfc);
\t\t\t\tif (connected)
\t\t\t\t\tcontinue;
\t\t\t\tWLog_ERR(TAG, "Reconnection after wake failed");
\t\t\t\tbreak;
\t\t\t}

\t\t\tif (WaitForSingleObject(inputEvent, 0) == WAIT_OBJECT_0)
\t\t\t{
\t\t\t\tinput_activity_cb(instance);
\t\t\t}''')
view = replace_once(view, '''\t\t\t\tif (!freerdp_check_event_handles(context))
\t\t\t\t{
\t\t\t\t\tWLog_ERR(TAG, "freerdp_check_event_handles failed");
\t\t\t\t\tbreak;
\t\t\t\t}''', '''\t\t\t\tif (!freerdp_check_event_handles(context))
\t\t\t\t{
\t\t\t\t\tBOOL connected = mac_retry_connection(instance, mfc);
\t\t\t\t\tif (connected)
\t\t\t\t\t\tcontinue;
\t\t\t\t\tWLog_ERR(TAG, "freerdp_check_event_handles failed; reconnect failed");
\t\t\t\t\tbreak;
\t\t\t\t}''')
view_path.write_text(view)

delegate_path = root / 'cli' / 'AppDelegate.m'
delegate = delegate_path.read_text()
delegate = replace_once(delegate, '\t[self CreateContext];\n', '''\t[self CreateContext];
\t[[[NSWorkspace sharedWorkspace] notificationCenter]
\t    addObserver:self selector:@selector(macWorkspaceDidWake:)
\t           name:NSWorkspaceDidWakeNotification object:nil];
''')
delegate = replace_once(delegate, '- (void)applicationWillBecomeActive:(NSNotification *)notification', '''static NSString *macTitleBeforeReconnect = nil;

- (void)macShowReconnecting
{
\t[macTitleBeforeReconnect release];
\tmacTitleBeforeReconnect = [[window title] copy];
\t[window setTitle:@"正在重新连接远程桌面…"];
}

- (void)macHideReconnecting
{
\tif (macTitleBeforeReconnect)
\t{
\t\t[window setTitle:macTitleBeforeReconnect];
\t\t[macTitleBeforeReconnect release];
\t\tmacTitleBeforeReconnect = nil;
\t}
}

- (void)macWorkspaceDidWake:(NSNotification *)notification
{
\t(void)notification;
\tif (context)
\t{
\t\tmfContext *mfc = (mfContext *)context;
\t\t(void)SetEvent(mfc->wakeReconnectEvent);
\t}
}

- (void)applicationWillBecomeActive:(NSNotification *)notification''')
delegate = replace_once(delegate, '\tNSLog(@"Stopping...\\n");', '''\t[[[NSWorkspace sharedWorkspace] notificationCenter] removeObserver:self
\t    name:NSWorkspaceDidWakeNotification object:nil];
\tNSLog(@"Stopping...\\n");''')
delegate = replace_once(delegate, '''\tif (_singleDelegate)
\t{
\t\tif (e->result != 0)''', '''\tif (_singleDelegate)
\t{
\t\tmfContext *mfc = (mfContext *)context;
\t\tif (WaitForSingleObject(mfc->reconnectingEvent, 0) == WAIT_OBJECT_0)
\t\t\treturn;
\t\tif (e->result != 0)''')
delegate = replace_once(delegate, '''\tNSLog(@"ErrorInfo event code:%d\\n", e->code);

\tif (_singleDelegate)''', '''\tNSLog(@"ErrorInfo event code:%d\\n", e->code);
\trdpContext *context = (rdpContext *)ctx;
\tmfContext *mfc = (mfContext *)context;
\tif (WaitForSingleObject(mfc->reconnectingEvent, 0) == WAIT_OBJECT_0)
\t\treturn;

\tif (_singleDelegate)''')
delegate_path.write_text(delegate)
