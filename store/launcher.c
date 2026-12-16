/* Native, visible-purpose launcher for the sibling index.html. No scripting,
   shell command strings, network calls, elevation, installation or registry writes. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <objbase.h>
#include <strsafe.h>
#include <bcrypt.h>
#include "expected_html.h"

/* Verify the exact Linux-tested HTML. Keep its read handle open until
   ShellExecuteEx returns; this is not a permanent browser sandbox. */
static BOOL verify_html(HANDLE file) {
    BCRYPT_ALG_HANDLE alg = NULL;
    BCRYPT_HASH_HANDLE hash = NULL;
    BYTE buffer[65536], digest[32];
    DWORD got = 0;
    ULONGLONG total = 0;
    LARGE_INTEGER size;
    BY_HANDLE_FILE_INFORMATION info;
    BOOL ok = FALSE;
    if (GetFileType(file) != FILE_TYPE_DISK ||
        !GetFileInformationByHandle(file, &info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) ||
        !GetFileSizeEx(file, &size) || size.QuadPart < 0 ||
        (ULONGLONG)size.QuadPart != EXPECTED_HTML_SIZE) goto done;
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) < 0) goto done;
    if (BCryptCreateHash(alg, &hash, NULL, 0, NULL, 0, 0) < 0) goto done;
    for (;;) {
        if (!ReadFile(file, buffer, (DWORD)sizeof(buffer), &got, NULL)) goto done;
        if (!got) break;
        total += got;
        if (total > EXPECTED_HTML_SIZE || BCryptHashData(hash, buffer, got, 0) < 0) goto done;
    }
    if (total != EXPECTED_HTML_SIZE || BCryptFinishHash(hash, digest, (ULONG)sizeof(digest), 0) < 0) goto done;
    {
        unsigned int diff = 0;
        for (size_t i = 0; i < sizeof(digest); ++i) diff |= (unsigned int)(digest[i] ^ EXPECTED_HTML_SHA256[i]);
        ok = (diff == 0);
    }
done:
    if (hash) BCryptDestroyHash(hash);
    if (alg) BCryptCloseAlgorithmProvider(alg, 0);
    return ok;
}

static int fail(const wchar_t *text, DWORD code) {
    wchar_t message[512];
    if (FAILED(StringCchPrintfW(message, ARRAYSIZE(message), L"%ls\nWindows 錯誤碼：%lu\n請重新下載可信的完整發布檔並解壓縮；不要略過完整性驗證。", text, (unsigned long)code))) {
        MessageBoxW(NULL, text, L"PDF大殺器", MB_OK | MB_ICONERROR);
    } else {
        MessageBoxW(NULL, message, L"PDF大殺器", MB_OK | MB_ICONERROR);
    }
    return 1;
}
int WINAPI wWinMain(_In_ HINSTANCE instance, _In_opt_ HINSTANCE previous, _In_ PWSTR args, _In_ int show) {
    (void)instance; (void)previous; (void)show;
    const BOOL verify_only = (lstrcmpW(args, L"--verify-only") == 0);
    wchar_t directory[32768], target[32768];
    DWORD length = GetModuleFileNameW(NULL, directory, (DWORD)ARRAYSIZE(directory));
    if (length == 0 || length >= (DWORD)ARRAYSIZE(directory)) return verify_only ? 2 : fail(L"無法取得啟動程式所在位置。", GetLastError());
    wchar_t *slash = NULL;
    for (DWORD i = 0; i < length; ++i) {
        if (directory[i] == L'\\') slash = &directory[i];
    }
    if (!slash) return verify_only ? 2 : fail(L"無法判斷程式所在資料夾。", ERROR_INVALID_NAME);
    slash[1] = L'\0';
    if (FAILED(StringCchCopyW(target, ARRAYSIZE(target), directory)) || FAILED(StringCchCatW(target, ARRAYSIZE(target), L"index.html"))) return verify_only ? 2 : fail(L"檔案路徑過長。", ERROR_FILENAME_EXCED_RANGE);
    HANDLE file = CreateFileW(target, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                              FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (file == INVALID_HANDLE_VALUE) return verify_only ? 2 : fail(L"無法讀取 index.html。", GetLastError());
    if (!verify_html(file)) {
        CloseHandle(file);
        return verify_only ? 2 : fail(L"完整性驗證失敗：index.html 與發布版本不符，已拒絕啟動。", ERROR_INVALID_DATA);
    }
    if (verify_only) { CloseHandle(file); return 0; }
    HRESULT hr = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    if (FAILED(hr)) { CloseHandle(file); return fail(L"Windows Shell 初始化失敗。", (DWORD)hr); }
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
    CloseHandle(file);
    if (!opened) return fail(L"無法使用 Windows 預設程式開啟 PDF 大殺器。", error);
    return 0;
}
