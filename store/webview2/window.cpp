#define NOMINMAX
#include <windows.h>
#include <commdlg.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <wrl.h>
#include <WebView2.h>
#include <filesystem>
#include <string>
#include <vector>
#include <algorithm>
#include <cstdio>
#include "probe.h"

using namespace Microsoft::WRL;
using std::wstring;
namespace fs=std::filesystem;
constexpr wchar_t Home[]=L"https://toolman.invalid/index.html";
constexpr wchar_t Prefix[]=L"blob:https://toolman.invalid/";
constexpr wchar_t Title[]=L"PDF Toolman  |  PDF 大殺器";
constexpr UINT SAVE=WM_APP+1, FAIL=WM_APP+2;
static HWND win;
static wstring modeScript;
static bool smoke, loading=true, polling, initial=true;
static int exitCode=0;
static fs::path profile;
static std::vector<BYTE> page;
static ComPtr<ICoreWebView2Environment> env;
static ComPtr<ICoreWebView2Controller> controller;
// Single UI apartment, one new environment and GUID per launch.
static ComPtr<ICoreWebView2Environment5> exitSource;
static EventRegistrationToken exitToken{};
static UINT32 browserPid=0;
static bool watching=false, browserExited=false, closing=false;
static ComPtr<ICoreWebView2> web;
static ComPtr<ICoreWebView2DownloadStartingEventArgs> pending;
static ComPtr<ICoreWebView2Deferral> waitSave;
static ComPtr<ICoreWebView2DownloadOperation> operation;
static wstring active;
static EventRegistrationToken change{};
struct Text {
    LPWSTR p=nullptr;
    ~Text(){CoTaskMemFree(p);}
    wstring str()const{return p?p:L"";}
};
static void trace(const char* text){
    if(!smoke)return;
    FILE* f=nullptr;
    if(!fopen_s(&f,"probe.log","ab")&&f){fprintf(f,"%s\n",text);fclose(f);}
}
static HRESULT failed(HRESULT hr){
    char diagnostic[80];sprintf_s(diagnostic,"failure 0x%08X",static_cast<unsigned>(hr));trace(diagnostic);
    PostMessageW(win,FAIL,static_cast<WPARAM>(hr),0);
    return S_OK;
}
#define CHECK(x) do{HRESULT status_=(x);if(FAILED(status_))return failed(status_);}while(false)
static void resize(){
    RECT r{};GetClientRect(win,&r);
    if(controller)controller->put_Bounds(r);
}
static void report(const wchar_t* state){
    if(operation)operation->remove_StateChanged(change);
    trace(!wcscmp(state,L"ok")?"Save completed":(!wcscmp(state,L"cancel")?"Save cancelled":"Save failed"));
    operation.Reset();
    wstring js=L"window.dispatchEvent(new CustomEvent('toolman-save',{detail:{url:'"+active+L"',state:'"+state+L"'}}))";
    active.clear();
    if(web && FAILED(web->ExecuteScript(js.c_str(),nullptr)))failed(E_FAIL);
}
static bool localBlob(const wstring& u){
    if(u.compare(0,wcslen(Prefix),Prefix)!=0)return false;
    auto id=u.substr(wcslen(Prefix));
    return id.size()==36 && id.find_first_not_of(L"0123456789abcdefABCDEF-")==wstring::npos;
}
// Only this verified local document may request sequential downloads.
// The DownloadStarting gate still requires a local blob and per-file Save As.
static HRESULT permission(ICoreWebView2* sender,ICoreWebView2PermissionRequestedEventArgs* args){
    CHECK(args->put_State(COREWEBVIEW2_PERMISSION_STATE_DENY));
    ComPtr<ICoreWebView2PermissionRequestedEventArgs3> ephemeral;
    if(FAILED(args->QueryInterface(IID_PPV_ARGS(ephemeral.GetAddressOf())))||
       FAILED(ephemeral->put_SavesInProfile(FALSE))){
        trace("Permission denied: cannot enforce ephemeral scope");
        return S_OK;
    }
    COREWEBVIEW2_PERMISSION_KIND kind{};
    if(FAILED(args->get_PermissionKind(&kind))||
       kind!=COREWEBVIEW2_PERMISSION_KIND_MULTIPLE_AUTOMATIC_DOWNLOADS)return S_OK;
    Text source,request;
    if(!sender||loading||operation||pending||FAILED(sender->get_Source(&source.p))||
       FAILED(args->get_Uri(&request.p))||source.str()!=Home){
        trace("Sequential downloads denied: source or state");
        return S_OK;
    }
    const auto uri=request.str();
    if(uri!=Home&&uri!=L"https://toolman.invalid/"&&uri!=L"https://toolman.invalid"&&!localBlob(uri)){
        trace("Sequential downloads denied: request origin");
        return S_OK;
    }
    CHECK(args->put_State(COREWEBVIEW2_PERMISSION_STATE_ALLOW));
    trace("Sequential downloads allowed for verified local document only");
    return S_OK;
}
static void saveDialog(){
    if(!pending)return;
    trace("DownloadStarting received");
    Text suggested;
    pending->get_ResultFilePath(&suggested.p);
    wstring name=fs::path(suggested.str()).filename().wstring();
    wstring ext=fs::path(name).extension().wstring();
    const bool zip=ext==L".zip";
    trace(zip?"ZIP destination requested":(ext==L".pdf"?"PDF destination requested":"Unexpected file extension"));
    const bool valid=(zip||ext==L".pdf") && name.size()<240 && name.find_first_of(L":/\\") == wstring::npos;
    wchar_t dest[32768]={};
    bool cancel=false,ok=false;
    if(valid && smoke){
        ok=wcscpy_s(dest,zip?L"probe.zip":L"probe.pdf")==0;
        auto target=fs::current_path()/dest;
        ok=ok && !fs::exists(target) && wcscpy_s(dest,target.c_str())==0;
    }else if(valid){
        wcscpy_s(dest,name.c_str());
        OPENFILENAMEW dlg{};dlg.lStructSize=sizeof dlg;dlg.hwndOwner=win;
        dlg.lpstrFilter=zip?L"ZIP (*.zip)\0*.zip\0":L"PDF (*.pdf)\0*.pdf\0";
        dlg.lpstrFile=dest;dlg.nMaxFile=ARRAYSIZE(dest);dlg.lpstrDefExt=zip?L"zip":L"pdf";
        dlg.Flags=OFN_NOCHANGEDIR|OFN_OVERWRITEPROMPT|OFN_PATHMUSTEXIST|OFN_EXPLORER|OFN_NOREADONLYRETURN;
        if(GetSaveFileNameW(&dlg)){
            auto path=fs::path(dest);
            ok=_wcsicmp(path.extension().c_str(),ext.c_str())==0 && path.is_absolute()
                && !PathIsUNCW(dest) && !wcschr(dest+2,L':');
        }else cancel=CommDlgExtendedError()==0;
    }
    if(ok)ok=SUCCEEDED(pending->put_ResultFilePath(dest));
    if(ok)ok=SUCCEEDED(operation->add_StateChanged(
        Callback<ICoreWebView2StateChangedEventHandler>([](ICoreWebView2DownloadOperation* op,IUnknown*)->HRESULT{
            COREWEBVIEW2_DOWNLOAD_STATE state{};
            if(FAILED(op->get_State(&state))||state==COREWEBVIEW2_DOWNLOAD_STATE_INTERRUPTED){
                COREWEBVIEW2_DOWNLOAD_INTERRUPT_REASON reason{};
                if(SUCCEEDED(op->get_InterruptReason(&reason))){
                    char line[80];sprintf_s(line,"Download interrupted: reason=%d",static_cast<int>(reason));trace(line);
                }
                report(L"error");
            }
            else if(state==COREWEBVIEW2_DOWNLOAD_STATE_COMPLETED)report(L"ok");
            return S_OK;
        }).Get(),&change));
    if(!ok){trace("Rejected destination or extension");pending->put_Cancel(TRUE);}
    pending.Reset();
    auto def=waitSave;waitSave.Reset();
    if(FAILED(def->Complete())){failed(E_FAIL);return;}
    if(!ok)report(cancel?L"cancel":L"error");
}
static HRESULT download(ICoreWebView2*,ICoreWebView2DownloadStartingEventArgs* args){
    ComPtr<ICoreWebView2DownloadOperation> op;
    Text uri;
    trace("DownloadStarting event");
    args->put_Handled(TRUE);
    if(operation||FAILED(args->get_DownloadOperation(&op))||!op||
       FAILED(op->get_Uri(&uri.p))||!localBlob(uri.str())||FAILED(args->GetDeferral(&waitSave))){
        trace("Rejected download: unexpected blob, concurrent operation or missing deferral");
        args->put_Cancel(TRUE);return S_OK;
    }
    operation=op;active=uri.str();pending=args;
    PostMessageW(win,SAVE,0,0);
    return S_OK;
}
static HRESULT resource(ICoreWebView2*,ICoreWebView2WebResourceRequestedEventArgs* args){
    ComPtr<ICoreWebView2WebResourceRequest> req;
    Text uri,method;
    CHECK(args->get_Request(&req));
    CHECK(req->get_Uri(&uri.p));CHECK(req->get_Method(&method.p));
    auto u=uri.str();
    if(localBlob(u)){trace("PAGE blob");return S_OK;}
    if(u.rfind(L"data:",0)==0){trace("PAGE data");return S_OK;}
    COREWEBVIEW2_WEB_RESOURCE_CONTEXT context{};
    CHECK(args->get_ResourceContext(&context));
    bool yes=u==Home && method.str()==L"GET" && context==COREWEBVIEW2_WEB_RESOURCE_CONTEXT_DOCUMENT;
    if(yes)trace("PAGE document");
    else if(u.rfind(L"https://toolman.invalid/",0)==0 || u.rfind(L"about:",0)==0)
        trace("PAGE local_denied");
    else trace("PAGE external_denied");
    ComPtr<IStream> stream;
    if(yes)stream.Attach(SHCreateMemStream(page.data(),static_cast<UINT>(page.size())));
    ComPtr<ICoreWebView2WebResourceResponse> response;
    CHECK(env->CreateWebResourceResponse(stream.Get(),yes&&stream?200:403,yes&&stream?L"OK":L"Forbidden",
        L"Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff",&response));
    CHECK(args->put_Response(response.Get()));
    return S_OK;
}
static void cleanupNote(const char* stage, unsigned long code){
    char line[144];
    sprintf_s(line,"Profile cleanup: %s code=%lu (0x%08lX)",stage,code,code);
    trace(line);
}
static void watchBrowser(){
    HRESULT hr=web->get_BrowserProcessId(&browserPid);
    if(FAILED(hr)||!browserPid){cleanupNote("browser PID unavailable",hr);return;}
    hr=env.As(&exitSource);
    if(SUCCEEDED(hr)){
        hr=exitSource->add_BrowserProcessExited(
            Callback<ICoreWebView2BrowserProcessExitedEventHandler>(
            [](ICoreWebView2Environment*,ICoreWebView2BrowserProcessExitedEventArgs* args)->HRESULT{
                UINT32 id=0;
                if(args && SUCCEEDED(args->get_BrowserProcessId(&id)) && id && id==browserPid){
                    browserExited=true;
                    trace("Profile cleanup: matching BrowserProcessExited");
                }
                return S_OK;
            }).Get(),&exitToken);
    }
    watching=SUCCEEDED(hr);
    if(!watching)cleanupNote("exit event unavailable",hr);
}
// Pump the WebView2 STA after the main loop has consumed WM_QUIT.
static bool waitForBrowser(){
    if(!watching || !browserPid)return false;
    const ULONGLONG start=GetTickCount64();
    while(!browserExited){
        ULONGLONG elapsed=GetTickCount64()-start;
        if(elapsed>=15000){cleanupNote("exit event timeout",WAIT_TIMEOUT);return false;}
        DWORD result=MsgWaitForMultipleObjectsEx(0,nullptr,static_cast<DWORD>(15000-elapsed),
            QS_ALLINPUT,MWMO_INPUTAVAILABLE);
        if(result==WAIT_FAILED){cleanupNote("message wait failed",GetLastError());return false;}
        MSG next{};
        for(int n=0;n<64 && !browserExited && PeekMessageW(&next,nullptr,0,0,PM_REMOVE);++n){
            if(next.message==WM_QUIT)continue;
            TranslateMessage(&next);DispatchMessageW(&next);
        }
    }
    return true;
}
static bool removeSession(){
    if(profile.empty() || profile.filename().wstring().size()!=38 ||
       profile.parent_path().filename()!=L"PDFToolman")return false;
    const ULONGLONG start=GetTickCount64();
    DWORD delay=50;
    int attempts=0;
    for(;;){
        ++attempts;
        std::error_code err;
        fs::remove_all(profile,err);
        std::error_code check;
        const bool exists=fs::exists(profile,check);
        if(!err && !check && !exists){
            if(attempts>1)cleanupNote("removed after attempts",attempts);
            return true;
        }
        const unsigned long code=err?err.value():(check?check.value():ERROR_DIR_NOT_EMPTY);
        const ULONGLONG elapsed=GetTickCount64()-start;
        if(attempts==1 || elapsed>=6000)cleanupNote("remove or absence check failed",code);
        if(elapsed>=6000)return false;
        Sleep((std::min)(delay,static_cast<DWORD>(6000-elapsed)));
        delay=(std::min)(delay*2,500UL);
    }
}
static HRESULT bindView(HRESULT hr,ICoreWebView2Controller* c){
    if(closing){if(c)c->Close();return S_OK;}
    if(FAILED(hr)||!c)return failed(hr);
    trace("Controller ready");
    controller=c;resize();CHECK(c->get_CoreWebView2(&web));
    watchBrowser();
    ComPtr<ICoreWebView2Settings> settings;
    CHECK(web->get_Settings(&settings));
    CHECK(settings->put_AreDevToolsEnabled(FALSE));
    CHECK(settings->put_AreDefaultContextMenusEnabled(FALSE));
    CHECK(settings->put_AreHostObjectsAllowed(FALSE));
    CHECK(settings->put_IsWebMessageEnabled(FALSE));
    CHECK(settings->put_AreDefaultScriptDialogsEnabled(TRUE));
    ComPtr<ICoreWebView2Settings3> s3;CHECK(settings.As(&s3));
    CHECK(s3->put_AreBrowserAcceleratorKeysEnabled(FALSE));
    EventRegistrationToken t{};
    CHECK(web->add_NavigationStarting(Callback<ICoreWebView2NavigationStartingEventHandler>(
        [](ICoreWebView2*,ICoreWebView2NavigationStartingEventArgs* a)->HRESULT{
            Text url;a->get_Uri(&url.p);
            if(initial&&url.str()==Home){initial=false;return S_OK;}
            trace("PAGE navigation_denied");return a->put_Cancel(TRUE);
        }).Get(),&t));
    CHECK(web->add_NewWindowRequested(Callback<ICoreWebView2NewWindowRequestedEventHandler>(
        [](ICoreWebView2*,ICoreWebView2NewWindowRequestedEventArgs* a){trace("PAGE popup_denied");return a->put_Handled(TRUE);}).Get(),&t));
    CHECK(web->add_PermissionRequested(Callback<ICoreWebView2PermissionRequestedEventHandler>(permission).Get(),&t));
    CHECK(web->add_ProcessFailed(Callback<ICoreWebView2ProcessFailedEventHandler>(
        [](ICoreWebView2*,ICoreWebView2ProcessFailedEventArgs*){return failed(E_ABORT);}).Get(),&t));
    ComPtr<ICoreWebView2_22> latest;CHECK(web.As(&latest));
    CHECK(latest->AddWebResourceRequestedFilterWithRequestSourceKinds(L"*",COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL,COREWEBVIEW2_WEB_RESOURCE_REQUEST_SOURCE_KINDS_ALL));
    CHECK(web->add_WebResourceRequested(Callback<ICoreWebView2WebResourceRequestedEventHandler>(resource).Get(),&t));
    ComPtr<ICoreWebView2_4> v4;CHECK(web.As(&v4));
    CHECK(v4->add_DownloadStarting(Callback<ICoreWebView2DownloadStartingEventHandler>(download).Get(),&t));
    CHECK(web->add_NavigationCompleted(Callback<ICoreWebView2NavigationCompletedEventHandler>(
        [](ICoreWebView2*,ICoreWebView2NavigationCompletedEventArgs* a)->HRESULT{
            if(!loading)return S_OK;
            if(closing)return S_OK;
            BOOL ok=FALSE;a->get_IsSuccess(&ok);if(!ok)return failed(E_FAIL);
            loading=false;trace("Document loaded");
            if(smoke)SetTimer(win,2,350,nullptr);
            else KillTimer(win,1);
            controller->MoveFocus(COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC);
            return S_OK;
        }).Get(),&t));
    CHECK(c->put_IsVisible(TRUE));CHECK(web->Navigate(Home));return S_OK;
}
static LRESULT CALLBACK proc(HWND h,UINT msg,WPARAM w,LPARAM l){
    switch(msg){
    case WM_SIZE: resize();return 0;
    case WM_SETFOCUS: if(controller)controller->MoveFocus(COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC);return 0;
    case WM_DPICHANGED:{auto r=reinterpret_cast<RECT*>(l);SetWindowPos(h,nullptr,r->left,r->top,r->right-r->left,r->bottom-r->top,SWP_NOZORDER|SWP_NOACTIVATE);return 0;}
    case SAVE: saveDialog();return 0;
    case WM_TIMER:
        if(w==1){failed(HRESULT_FROM_WIN32(ERROR_TIMEOUT));return 0;}
        if(w==2 && !polling && web){
            polling=true;
            const wstring script=modeScript+Probe;
            if(FAILED(web->ExecuteScript(script.c_str(),Callback<ICoreWebView2ExecuteScriptCompletedHandler>(
                [](HRESULT hr,LPCWSTR result)->HRESULT{
                    polling=false;
                    if(closing)return S_OK;
                    if(FAILED(hr)||!result||!wcscmp(result,L"null")||!wcscmp(result,L"-1"))return failed(E_UNEXPECTED);
                    static wstring last;
                    if(last!=result){
                        last=result;
                        if(last==L"15")trace("Preview only ready");
                        if(last==L"14")trace("Idle control ready");
                        if(last==L"10")trace("Waiting for PDF worker");
                        if(last==L"11")trace("Waiting for thumbnails");
                        if(last==L"12")trace("Waiting for merge");
                        if(last==L"13")trace("Waiting for ZIP");
                    }
                    if(!wcscmp(result,L"1"))PostMessageW(win,WM_CLOSE,0,0);
                    return S_OK;
                }).Get())))failed(E_FAIL);
        }
        return 0;
    case FAIL:{
        KillTimer(h,1);KillTimer(h,2);
        exitCode=3;
        if(!smoke){
            wchar_t text[240];
            swprintf_s(text,L"無法執行 PDF Toolman（0x%08X）。請確認 Microsoft Edge WebView2 Runtime 已安裝且為最新版。",static_cast<unsigned>(w));
            MessageBoxW(h,text,Title,MB_ICONERROR);
        }
        DestroyWindow(h);return 0;
    }
    case WM_CLOSE:
        if(operation&&!exitCode){
            if(!pending && MessageBoxW(h,L"檔案正在儲存，要取消並離開嗎？",Title,MB_YESNO|MB_ICONQUESTION)==IDYES)operation->Cancel();
            else return 0;
        }
        DestroyWindow(h);return 0;
    case WM_DESTROY:PostQuitMessage(exitCode);return 0;
    }
    return DefWindowProcW(h,msg,w,l);
}
extern "C" int run_view(HINSTANCE inst,HANDLE file,BOOL test){
    smoke=test!=FALSE;
    if(smoke){
        wchar_t choice[32]={};
        DWORD len=GetEnvironmentVariableW(L"TOOLMAN_CI_MODE",choice,32);
        if(len>=32)return 4;
        const wstring mode(choice);
        if(mode==L"idle")modeScript=L"window.toolmanIdle=true;";
        else if(mode==L"preview")modeScript=L"window.tmMode='preview';";
        else if(mode==L"merge")modeScript=L"window.tmMode='merge';";
        else if(mode==L"split")modeScript=L"window.tmMode='split';";
        else if(mode!=L"full")return 4;
    }
    if(smoke && !GetEnvironmentVariableW(L"TOOLMAN_CI_PROBE",nullptr,0))return 4;
    LARGE_INTEGER n{},zero{};DWORD got=0;
    if(!GetFileSizeEx(file,&n)||n.QuadPart<=0||n.QuadPart>64*1024*1024||!SetFilePointerEx(file,zero,nullptr,FILE_BEGIN))return 2;
    page.resize(static_cast<size_t>(n.QuadPart));
    if(!ReadFile(file,page.data(),static_cast<DWORD>(page.size()),&got,nullptr)||got!=page.size())return 2;
    Text base;
    if(FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppData,0,nullptr,&base.p)))return 3;
    GUID id{};wchar_t unique[48];
    if(FAILED(CoCreateGuid(&id))||!StringFromGUID2(id,unique,48))return 3;
    profile=fs::path(base.str())/L"GEMAO"/L"PDFToolman"/unique;
    // Set by the embedded application manifest before this thread starts.
    if(smoke){
        if(!AreDpiAwarenessContextsEqual(GetThreadDpiAwarenessContext(),DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)){
            trace("DPI context mismatch");return 65;
        }
        trace("DPI PerMonitorV2 verified");
    }
    WNDCLASSW wc{};wc.lpfnWndProc=proc;wc.hInstance=inst;wc.hCursor=LoadCursorW(nullptr,IDC_ARROW);
    wc.hIcon=LoadIconW(inst,MAKEINTRESOURCEW(101));wc.lpszClassName=L"GemaoToolman";
    if(!RegisterClassW(&wc))return 3;
    win=CreateWindowExW(0,wc.lpszClassName,Title,WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1160,840,nullptr,nullptr,inst,nullptr);
    if(!win)return 3;
    trace("Window ready");
    ShowWindow(win,SW_SHOW);SetTimer(win,1,smoke?90000:45000,nullptr);
    HRESULT hr=CreateCoreWebView2EnvironmentWithOptions(nullptr,profile.c_str(),nullptr,
        Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
            [](HRESULT result,ICoreWebView2Environment* e)->HRESULT{
                if(closing)return S_OK;
                if(FAILED(result)||!e)return failed(result);
                env=e;
                CHECK(e->CreateCoreWebView2Controller(win,Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(bindView).Get()));
                return S_OK;
            }).Get());
    if(FAILED(hr))failed(hr);
    MSG m{};
    while(GetMessageW(&m,nullptr,0,0)>0){TranslateMessage(&m);DispatchMessageW(&m);}
    closing=true;
    if(operation)operation->remove_StateChanged(change);
    if(waitSave){if(pending)pending->put_Cancel(TRUE);waitSave->Complete();}
    waitSave.Reset();pending.Reset();operation.Reset();
    if(controller){
        HRESULT closeHr=controller->Close();
        if(FAILED(closeHr))cleanupNote("controller close failed",closeHr);
    }
    web.Reset();controller.Reset();
    const bool stopped=waitForBrowser();
    if(watching)exitSource->remove_BrowserProcessExited(exitToken);
    exitSource.Reset();env.Reset();
    bool removed=false;
    if(stopped)removed=removeSession();
    else{
        // Never delete a possibly active profile on timeout.
        trace("Profile cleanup: runtime exit not confirmed, deletion withheld");
    }
    if(removed)trace("Session profile removed");
    else{
        trace("Session profile cleanup not confirmed");
        if(!smoke)MessageBoxW(nullptr,L"無法確認本次 WebView2 暫存資料已清除。請先停止處理敏感資料，再聯絡資訊人員。",Title,MB_OK|MB_ICONWARNING);
        if(!exitCode)exitCode=5;
    }
    return exitCode;
}
