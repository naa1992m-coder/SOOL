/* AIK3.exe — starts the app from the folder this program sits in (portable copy or installed copy).
 * Runs <dir>\Python\pythonw.exe -B -E -s "<dir>\app\app.py" and exits. */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    (void)inst; (void)prev; (void)args; (void)show;
    wchar_t dir[MAX_PATH * 2], py[MAX_PATH * 2], app[MAX_PATH * 2], cmd[MAX_PATH * 6];
    DWORD n = GetModuleFileNameW(NULL, dir, MAX_PATH * 2);
    if (n == 0 || n >= MAX_PATH * 2) return 1;
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    swprintf(py, MAX_PATH * 2, L"%ls\\Python\\pythonw.exe", dir);
    swprintf(app, MAX_PATH * 2, L"%ls\\app\\app.py", dir);
    if (GetFileAttributesW(py) == INVALID_FILE_ATTRIBUTES || GetFileAttributesW(app) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"\x0644\x0645 \x062A\x064F\x0639\x062B\x0631 \x0639\x0644\x0649 \x0645\x0644\x0641\x0627\x062A \x0627\x0644\x062A\x0637\x0628\x064A\x0642 \x0628\x062C\x0627\x0646\x0628 \x0647\x0630\x0627 \x0627\x0644\x0628\x0631\x0646\x0627\x0645\x062C.",
                    L"AIK3", MB_ICONERROR | MB_RTLREADING | MB_RIGHT);
        return 2;
    }
    swprintf(cmd, MAX_PATH * 6, L"\"%ls\" -B -E -s \"%ls\"", py, app);
    STARTUPINFOW si; PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si); si.cb = sizeof si;
    ZeroMemory(&pi, sizeof pi);
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"\x062A\x0639\x0630\x0631 \x062A\x0634\x063A\x064A\x0644 \x0643\x0033.", L"AIK3", MB_ICONERROR | MB_RTLREADING | MB_RIGHT);
        return 3;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
