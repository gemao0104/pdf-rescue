/* Native, visible-purpose launcher for the sibling index.html. No scripting,
   shell command strings, network calls, elevation, installation or registry writes. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <objbase.h>
#include <strsafe.h>

static int fail(const wchar_t *text, DWORD code) {
    wchar_t message[512];
    if (FAILED(StringCchPrintfW(message, ARRAYSIZE(message), L"%ls\nWindows 錯誤碼：%lu\n請完整解壓縮，並確認同一資料夾的 index.html 可正常開啟。", text, (unsigned long)code))) {
        MessageBoxW(NULL, text, L"PDF大殺器", MB_OK | MB_ICONERROR);
    } else {
        MessageBoxW(NULL, message, L"PDF大殺器", MB_OK | MB_ICONERROR);
    }
    return 1;
}
int WINAPI wWinMain(_In_ HINSTANCE instance, _In_opt_ HINSTANCE previous, _In_ PWSTR args, _In_ int show) {
    (void)instance; (void)previous; (void)args; (void)show;
    wchar_t directory[32768], target[32768];
    DWORD length = GetModuleFileNameW(NULL, directory, (DWORD)ARRAYSIZE(directory));
    if (length == 0 || length >= (DWORD)ARRAYSIZE(directory)) return fail(L"無法取得啟動程式所在位置。", GetLastError());
    wchar_t *slash = NULL;
    for (DWORD i = 0; i < length; ++i) {
        if (directory[i] == L'\\') slash = &directory[i];
    }
    if (!slash) return fail(L"無法判斷程式所在資料夾。", ERROR_INVALID_NAME);
    slash[1] = L'\0';
    if (FAILED(StringCchCopyW(target, ARRAYSIZE(target), directory)) || FAILED(StringCchCatW(target, ARRAYSIZE(target), L"index.html"))) return fail(L"檔案路徑過長。", ERROR_FILENAME_EXCED_RANGE);
    DWORD attributes = GetFileAttributesW(target);
    if (attributes == INVALID_FILE_ATTRIBUTES) return fail(L"找不到 index.html。", GetLastError());
    if (attributes & FILE_ATTRIBUTE_DIRECTORY) return fail(L"index.html 不是檔案。", ERROR_DIRECTORY);
    HRESULT hr = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    if (FAILED(hr)) return fail(L"Windows Shell 初始化失敗。", (DWORD)hr);
    SHELLEXECUTEINFOW info = {0};
    info.cbSize = (DWORD)sizeof(info);
    info.fMask = SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI;
    info.lpVerb = L"open";
    info.lpFile = target;
    info.lpDirectory = directory;
    info.nShow = SW_SHOWNORMAL;
    BOOL opened = ShellExecuteExW(&info);
    DWORD error = opened ? ERROR_SUCCESS : GetLastError();
    CoUninitialize();
    if (!opened) return fail(L"無法使用 Windows 預設程式開啟 PDF 大殺器。", error);
    return 0;
}
