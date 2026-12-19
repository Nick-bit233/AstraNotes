#include <windows.h>
#include <wrl.h>
#include <WebView2.h>
#include <QApplication>
#include <QDir>
#include <QFile>
#include <QFileDialog>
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

static void setupMedia() {
    const auto bin=QCoreApplication::applicationDirPath();
    QFile saved(bin+"/miacode.path");
    if (saved.exists() && !saved.open(QIODevice::ReadOnly)) fail("无法读取 MiaCode 路径文件");
    QStringList roots{qEnvironmentVariable("NDUA_MIACODE"),
                      saved.isOpen()?QString::fromUtf8(saved.readAll()).trimmed():QString(),
                      home+"/MiaCode/app/MiaCode.exe"};
    saved.close();
    auto resolve=[](QString path) {
        if (path.isEmpty()) return QString();
        auto dir=QFileInfo(path).absoluteDir();
        if (dir.exists("app/MiaCode.exe")) dir.cd("app");
        if (!dir.exists("MiaCode.exe") || !dir.exists("bassmix.dll") ||
            !dir.exists("../assets/skin/skinDX/tap.png")) return QString();
        return dir.absolutePath();
    };
    QString mia;
    for (const auto &path:roots) if (!(mia=resolve(path)).isEmpty()) break;
    if (mia.isEmpty() && !testing) {
        mia=resolve(QFileDialog::getOpenFileName(nullptr,"请选择已解压的 MiaCode 2.0.1 x64 主程序",{},
                                                "MiaCode (MiaCode.exe)"));
        if (!mia.isEmpty() && saved.open(QIODevice::WriteOnly|QIODevice::Truncate))
            saved.write((mia+"/MiaCode.exe").toUtf8());
    }
    if (mia.isEmpty()) fail("需要 MiaCode 2.0.1 Windows x64 及其完整 assets 目录。");
    // Runtime libraries belong to the user's own installation, outside the archive.
    for (auto name:{"bass.dll","bassmix.dll","bass_fx.dll","bassopus.dll","bassflac.dll","bass_aac.dll"}) {
        const auto dest=bin+"/"+name;
        if (!QFile::exists(dest) && !QFile::copy(mia+"/"+name,dest))
            fail("无法从本机 MiaCode 加载音频库。请把工作台解压到可写目录。");
    }
    assets=QDir::cleanPath(mia+"/../assets");
    qputenv("NDUA_MIACODE",(mia+"/MiaCode.exe").toUtf8());
    qputenv("PATH", (home+"/ffmpeg/bin;"+qEnvironmentVariable("PATH")+";"+mia+"/ffmpeg").toUtf8());
}

static QString launchServer() {
    QTemporaryDir temp;
    if (!temp.isValid()) fail("无法创建工作台通信目录");
    const auto ready=temp.filePath("port");
    QString python=home+"/runtime/python.exe";
    if (!QFile::exists(python)) python=home+"/.venv/Scripts/python.exe";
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
    if (!child.startDetached(&pid)) fail("无法启动本地 Python 服务，请检查工作台运行环境。");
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
        setWindowTitle("AstraNotes · MiaCode");
        resize(1440,900);
        setMinimumSize(960,660);
        setStyleSheet("background:#191827");
        winId();
        stage=new Stage(windowHandle(),assets,home+"/data");
        auto folder=QDir::toNativeSeparators(home+"/.local/webview-profile");
        if (!QDir().mkpath(folder)) fail("请在可写目录运行工作台");
        QPointer<Host> self(this);
        HRESULT hr=CreateCoreWebView2EnvironmentWithOptions(nullptr,
            reinterpret_cast<LPCWSTR>(folder.utf16()),nullptr,
            Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
            [self](HRESULT status,ICoreWebView2Environment *env) -> HRESULT {
                if (!self) return S_OK;
                if (FAILED(status)||!env) fail("WebView2 初始化失败，请检查运行时。");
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
    void resizeEvent(QResizeEvent *) override {fit();}
    void moveEvent(QMoveEvent *) override {if (controller) controller->NotifyParentWindowPositionChanged();}
};

int main(int argc,char **argv) {
    CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED);
    QApplication app(argc,argv);
    testing=app.arguments().contains("--smoke");
    home=QCoreApplication::applicationDirPath();
    if (QFile::exists(home+"/../../desktop_server.py") && !QFile::exists(home+"/desktop_server.py"))
        home=QDir::cleanPath(home+"/../..");
    if (!QFile::exists(home+"/desktop_server.py")) fail("缺少 desktop_server.py");
    if (testing && !QFile::exists(home+"/.smoke-workspace")) fail("仅允许在临时测试工程执行自检。");
    if (testing) qInstallMessageHandler([](QtMsgType,const QMessageLogContext&,const QString &str){
        QFile f(home+"/smoke-engine.log");
        if (f.open(QIODevice::Append)) f.write(str.toUtf8()+"\n");
    });
    setupMedia();
    base=launchServer();
    Host host;
    host.show();
    return app.exec();
}
