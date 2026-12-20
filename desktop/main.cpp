#include <windows.h>
#include <wrl.h>
#include <WebView2.h>
#include <QApplication>
#include <QDir>
#include <QFile>
#include <QFileDialog>
#include <QIcon>
#include <QJsonDocument>
#include <QMessageBox>
#include <QPointer>
#include <QProcess>
#include <QQuickItem>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QThread>
#include <QUrl>
#include <QWidget>
#include "stage.h"
#include "setup.h"

using Microsoft::WRL::Callback;
using Microsoft::WRL::ComPtr;
static QString base, home, assets;
static bool testing = false;
static QString option(const QString &key) {
    const auto args = QCoreApplication::arguments();
    int i=args.indexOf(key);
    return i<0 ? QString() : args.value(i+1);
}

static void fail(const QString &reason) {
    if (testing) {
        QFile f(home+"/smoke-error.txt");
        if (f.open(QIODevice::WriteOnly)) f.write(reason.toUtf8());
    } else QMessageBox::critical(nullptr,"AstraNotes",reason);
    std::exit(1);
}

static void setupMedia(const QJsonObject &info) {
    const auto install=info["mia"].toObject();
    const auto exe=install["exe"].toString();
#ifdef ASTRA_LOCAL_BASS
    const auto bin=QCoreApplication::applicationDirPath();
    const auto mia=QFileInfo(exe).absolutePath();
    for (auto name:{"bass.dll","bassmix.dll","bass_fx.dll","bassopus.dll","bassflac.dll","bass_aac.dll"}) {
        const auto dest=bin+"/"+name;
        if (!QFile::exists(dest) && !QFile::copy(mia+"/"+name,dest))
            fail("无法从本机 MiaCode 加载音频库。请把工作台解压到可写目录。");
    }
#endif
    assets=QDir::fromNativeSeparators(install["assets"].toString());
    // The Windows CRT reads narrow environment strings in the current code page.
    // Keep the original UTF-16 paths for both Qt and child processes.
    _wputenv_s(L"NDUA_MIACODE",exe.toStdWString().c_str());
    _wputenv_s(L"MIACODE_PREVIEW_SFX_DIR",install["sound"].toString().toStdWString().c_str());
    _wputenv_s(L"ASTRA_SKIN",install["skin"].toString().toStdWString().c_str());
    QStringList dirs;
    for (auto key:{"ffmpeg","ffprobe"}) {
        const auto path=info[key].toString();
        if (!path.isEmpty()) dirs.append(QFileInfo(path).absolutePath());
    }
    dirs.removeDuplicates();
    dirs.append(qEnvironmentVariable("PATH"));
    _wputenv_s(L"PATH",dirs.join(';').toStdWString().c_str());
}

static QString launchServer() {
    QTemporaryDir temp;
    if (!temp.isValid()) fail("无法创建工作台通信目录");
    const auto ready=temp.filePath("port");
    const auto python=desktopPython(home);
    QProcess child;
    child.setWorkingDirectory(home);
    child.setProgram(python);
    child.setArguments({"-B",home+"/desktop_server.py",QString::number(GetCurrentProcessId()),ready});
    child.setCreateProcessArgumentsModifier([](QProcess::CreateProcessArguments *a){
        a->flags|=CREATE_NO_WINDOW;
    });
    child.setStandardOutputFile(QProcess::nullDevice());
    child.setStandardErrorFile(home+"/desktop-server.log");
    qint64 pid=0;
    if (!child.startDetached(&pid)) fail("工作台服务启动失败，请检查「安装与依赖」");
    HANDLE server=OpenProcess(SYNCHRONIZE,FALSE,DWORD(pid));
    for (int i=0; i<450; ++i) {
        if (server && WaitForSingleObject(server,0)==WAIT_OBJECT_0) break;
        QFile file(ready);
        if (file.exists() && file.open(QIODevice::ReadOnly)) {
            int port=file.readAll().toInt();
            if (port>0 && port<=65535) {
                if (server) CloseHandle(server);
                return "http://127.0.0.1:"+QString::number(port)+"/";
            }
        }
        QThread::msleep(100);
    }
    if (server) CloseHandle(server);
    fail("本地工作台启动失败，请查看 desktop-server.log。");
    return {};
}

class Host final : public QWidget {
    static constexpr UINT setupCommand=0x1020;
    static constexpr UINT aboutCommand=0x1010;
    ComPtr<ICoreWebView2Controller> controller;
    ComPtr<ICoreWebView2> web;
    Stage *stage=nullptr;
    QRect area;
    bool wasMaximized=false;
    bool startedTest=false;
    void fit() {
        RECT r{};
        GetClientRect(HWND(winId()),&r);
        if (controller) controller->put_Bounds(r);
    }
    void place(const QJsonObject &msg) {
        if (!msg["show"].toBool()) { stage->hide(); return; }
        const auto scale=msg["scale"].toDouble(1)/devicePixelRatioF();
        int size=qRound(msg["size"].toDouble()*scale);
        if (size<10 || size>qMax(width(),height())+2) {stage->hide();return;}
        area=QRect(qRound(msg["x"].toDouble()*scale),qRound(msg["y"].toDouble()*scale),size,size);
        const auto clip=QRect(0,qRound(msg["top"].toDouble()*scale),width(),
                              qRound(msg["height"].toDouble()*scale)).intersected(rect()).intersected(area);
        if (clip.isEmpty()) {stage->hide();return;}
        stage->setGeometry(area);
        stage->setMask(clip==area?QRegion():QRegion(clip.translated(-area.topLeft())));
        stage->show();
        stage->raise();
        if (testing && !startedTest) {
            startedTest=true;
            test();
        }
    }
    void message(ICoreWebView2WebMessageReceivedEventArgs *args) {
        LPWSTR source=nullptr;
        if (FAILED(args->get_Source(&source))) return;
        const QUrl url(QString::fromWCharArray(source));
        CoTaskMemFree(source);
        if (!url.toString().startsWith(base) || url.path()!="/") return;
        LPWSTR raw=nullptr;
        if (FAILED(args->get_WebMessageAsJson(&raw))) return;
        auto msg=QJsonDocument::fromJson(QString::fromWCharArray(raw).toUtf8()).object();
        CoTaskMemFree(raw);
        if (msg["op"]=="bounds") place(msg);
        else stage->command(msg);
    }
    void attach(ICoreWebView2Controller *view) {
        controller=view;
        if (FAILED(view->get_CoreWebView2(&web))) fail("无法初始化工作台页面");
        EventRegistrationToken token{};
        web->add_NavigationStarting(Callback<ICoreWebView2NavigationStartingEventHandler>(
            [this](ICoreWebView2*,ICoreWebView2NavigationStartingEventArgs *args){
                LPWSTR raw=nullptr;
                args->get_Uri(&raw);
                const auto url=QString::fromWCharArray(raw);
                CoTaskMemFree(raw);
                if (!url.startsWith(base)) args->put_Cancel(TRUE);
                else stage->detach();
                return S_OK;
            }).Get(),&token);
        web->add_WebMessageReceived(Callback<ICoreWebView2WebMessageReceivedEventHandler>(
            [this](ICoreWebView2*,ICoreWebView2WebMessageReceivedEventArgs *args) {
                message(args);
                return S_OK;
            }).Get(),&token);
        web->add_ContainsFullScreenElementChanged(
            Callback<ICoreWebView2ContainsFullScreenElementChangedEventHandler>(
            [this](ICoreWebView2 *sender,IUnknown*) {
                BOOL full=FALSE;
                sender->get_ContainsFullScreenElement(&full);
                if (full) {wasMaximized=isMaximized();showFullScreen();}
                else if (wasMaximized) showMaximized();
                else showNormal();
                return S_OK;
            }).Get(),&token);
        fit();
        stage->send=[this](const QJsonObject &msg){
            const auto json=QString::fromUtf8(QJsonDocument(msg).toJson(QJsonDocument::Compact));
            if (web) web->PostWebMessageAsJson(reinterpret_cast<LPCWSTR>(json.utf16()));
            if (testing) {
                QFile out(home+"/smoke.jsonl");
                if (out.open(QIODevice::Append)) out.write(json.toUtf8()+"\n");
            }
        };
        const auto pid=testing?QString("demo"):option("--project");
        QString url=base;
        if (QRegularExpression("^(demo|[0-9a-f]{12})$").match(pid).hasMatch()) url+="?id="+pid;
        web->Navigate(reinterpret_cast<LPCWSTR>(url.utf16()));
        if (testing) QTimer::singleShot(30000,this,[]{fail("原生预览自检超时");});
    }
    void test() {
        QTimer::singleShot(1000,this,[this]{
            web->ExecuteScript(L"document.getElementById('play').click()",nullptr);
        });
        QTimer::singleShot(2550,this,[this]{
            qDebug()<<"native size"<<stage->size()<<stage->contentItem()->size()<<stage->isExposed();
            stage->grabWindow().save(home+"/native.png");
            web->ExecuteScript(L"document.getElementById('play').click()",nullptr);
        });
        QTimer::singleShot(3000,this,[this]{
            web->ExecuteScript(L"document.getElementById('next').click()",nullptr);
        });
        QTimer::singleShot(3500,this,[this]{
            stage->grabWindow().save(home+"/paused.png");
            web->ExecuteScript(L"document.querySelector('.decision .secondary').click()",nullptr);
        });
        QTimer::singleShot(4500,this,[this]{
            web->ExecuteScript(L"(()=>{const speed=document.getElementById('speed');"
                               L"speed.value='0.5';speed.dispatchEvent(new Event('change'));"
                               L"document.getElementById('sfx').click();"
                               L"document.getElementById('play').click()})()",nullptr);
        });
        QTimer::singleShot(6100,this,[this]{
            stage->grabWindow().save(home+"/empty.png");
            web->ExecuteScript(L"document.getElementById('restore').click()",nullptr);
        });
        QTimer::singleShot(6900,this,[this]{
            close();
        });
    }
public:
    Host() {
        setWindowTitle(QStringLiteral("AstraNotes " ASTRA_VERSION " · MiaCode"));
        resize(1440,900);
        setMinimumSize(960,660);
        setStyleSheet("background:#191827");
        if (auto menu=GetSystemMenu(HWND(winId()),FALSE)) {
            AppendMenuW(menu,MF_SEPARATOR,0,nullptr);
            AppendMenuW(menu,MF_STRING,setupCommand,L"检查安装与依赖(&S)");
            AppendMenuW(menu,MF_STRING,aboutCommand,L"关于 AstraNotes 与许可(&A)");
        }
        stage=new Stage(windowHandle(),assets,home+"/data");
        auto folder=QDir::toNativeSeparators(home+"/.local/webview-profile");
        if (!QDir().mkpath(folder)) fail("请在可写目录运行工作台");
        QPointer<Host> self(this);
        HRESULT hr=CreateCoreWebView2EnvironmentWithOptions(nullptr,
            reinterpret_cast<LPCWSTR>(folder.utf16()),nullptr,
            Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
            [self](HRESULT status,ICoreWebView2Environment *env) -> HRESULT {
                if (!self) return S_OK;
                if (FAILED(status)||!env) fail("无法启动 WebView2。请修复或重新安装 Evergreen 运行时后重试。");
                return env->CreateCoreWebView2Controller(HWND(self->winId()),
                    Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
                    [self](HRESULT result,ICoreWebView2Controller *view) -> HRESULT {
                        if (!self) return S_OK;
                        if (FAILED(result)||!view) fail("无法创建 WebView2 窗口。");
                        self->attach(view);
                        return S_OK;
                    }).Get());
            }).Get());
        if (FAILED(hr)) fail("请安装 Microsoft Edge WebView2 Runtime 后重试。");
    }
    ~Host() override {
        stage->send={};
        if (controller) controller->Close();
        delete stage;
    }
    bool nativeEvent(const QByteArray &type,void *message,qintptr *result) override {
        auto msg=static_cast<MSG*>(message);
        if (msg->message==WM_SYSCOMMAND && (msg->wParam & 0xfff0)==setupCommand) {
            *result=0;
            QTimer::singleShot(0,this,[this]{checkInstallation(home,false,this);});
            return true;
        }
        if (msg->message==WM_SYSCOMMAND && (msg->wParam & 0xfff0)==aboutCommand) {
            *result=0;
            QTimer::singleShot(0,this,[this]{
                QMessageBox box(this);
                box.setWindowTitle("关于 AstraNotes");
                box.setIconPixmap(windowIcon().pixmap(64));
                box.setText(QStringLiteral("AstraNotes " ASTRA_VERSION " · Windows x64"));
                box.setInformativeText("© 2026 AstraNotes 贡献者\n"
                    "桌面发行版包含 MiaCode 2.0.1 代码，按 GPLv3 分发。"
                    "你可以按该许可修改和再分发本程序。程序不提供担保。\n\n"
                    "使用 Qt 6.10.2、FFmpeg 7.1.2（LGPL 2.1 或更高版本）和 WebView2。"
                    "完整声明见 THIRD_PARTY_NOTICES.md，源码见同版本 Release。");
                QFile license(home+"/LICENSE.txt");
                if (!license.exists()) license.setFileName(home+"/desktop/LICENSE");
                if (license.open(QIODevice::ReadOnly))
                    box.setDetailedText(QString::fromUtf8(license.readAll()));
                box.exec();
            });
            return true;
        }
        return QWidget::nativeEvent(type,message,result);
    }
    void resizeEvent(QResizeEvent *) override {fit();}
    void moveEvent(QMoveEvent *) override {if (controller) controller->NotifyParentWindowPositionChanged();}
};

int main(int argc,char **argv) {
    CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED);
    QApplication app(argc,argv);
    app.setApplicationName("AstraNotes");
    app.setApplicationVersion(ASTRA_VERSION);
    app.setWindowIcon(QIcon(":/AstraNotes.ico"));
    testing=app.arguments().contains("--smoke");
    home=QCoreApplication::applicationDirPath();
    if (!QFile::exists(home+"/runtime/python.exe") && QFile::exists(home+"/../../desktop_server.py") && !QFile::exists(home+"/desktop_server.py"))
        home=QDir::cleanPath(home+"/../..");
    if (testing && !QFile::exists(home+"/.smoke-workspace")) fail("仅允许在临时测试工程执行自检。");
    if (testing) qInstallMessageHandler([](QtMsgType,const QMessageLogContext&,const QString &str){
        QFile f(home+"/smoke-engine.log");
        if (f.open(QIODevice::Append)) f.write(str.toUtf8()+"\n");
    });
    const auto info=checkInstallation(home,testing);
    if (info.isEmpty()) return testing ? 1 : 0;
    setupMedia(info);
    base=launchServer();
    Host host;
    host.show();
    if (testing && (host.windowIcon().pixmap(32).isNull() ||
                    !SendMessageW(HWND(host.winId()),WM_GETICON,ICON_BIG,0)))
        fail("窗口图标加载失败");
    return app.exec();
}
