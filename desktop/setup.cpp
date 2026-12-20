#include <windows.h>
#include <wrl.h>
#include <WebView2.h>
#include "setup.h"
#include <QApplication>
#include <QDesktopServices>
#include <QDialog>
#include <QDir>
#include <QFileDialog>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLabel>
#include <QMessageBox>
#include <QProcess>
#include <QPushButton>
#include <QSaveFile>
#include <QScreen>
#include <QScrollArea>
#include <QTemporaryFile>
#include <QUrl>
#include <QVBoxLayout>

QString desktopPython(const QString &home) {
    const auto runtime=home+"/runtime/python.exe";
    return QFile::exists(runtime) ? runtime : home+"/.venv/Scripts/python.exe";
}

namespace {
QString readText(const QString &path) {
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? QString::fromUtf8(file.readAll()).trimmed() : QString();
}

bool writable(const QString &dir) {
    QTemporaryFile probe(dir+"/.astra-XXXXXX");
    return QDir().mkpath(dir) && probe.open();
}

QJsonObject inspect(const QString &home, const QString &mia, const QString &media) {
    QProcess child;
    child.setWorkingDirectory(home);
    const auto legacy=readText(QApplication::applicationDirPath()+"/miacode.path");
    child.setCreateProcessArgumentsModifier([](QProcess::CreateProcessArguments *a){
        a->flags|=CREATE_NO_WINDOW;
    });
    child.start(desktopPython(home), {"-B",home+"/desktop_setup.py",mia,media,legacy});
    QJsonObject info;
    if (child.waitForFinished(8000) && child.exitCode()==0)
        info=QJsonDocument::fromJson(child.readAllStandardOutput()).object();
    else if (child.state()!=QProcess::NotRunning) {
        child.kill();
        child.waitForFinished();
    }
    QStringList missing;
    for (auto value:info["missing"].toArray()) missing.append(value.toString());
    if (info.isEmpty()) missing.append("Python / desktop_setup.py");
    info["damaged"]=missing.join("、");
    info["writable"]=writable(home) && writable(home+"/.local")
                   && (!QFile::exists(home+"/data") || writable(home+"/data"));
    LPWSTR version=nullptr;
    if (SUCCEEDED(GetAvailableCoreWebView2BrowserVersionString(nullptr,&version)) && version)
        info["webview"]=QString::fromWCharArray(version);
    CoTaskMemFree(version);
    return info;
}

QStringList required(const QJsonObject &info) {
    QStringList problems;
    if (!info["writable"].toBool()) problems.append("目录写入权限");
    if (!info["damaged"].toString().isEmpty()) problems.append("程序文件");
    if (info["webview"].toString().isEmpty()) problems.append("WebView2");
    if (info["mia"].toObject()["skin"].toString().isEmpty()) problems.append("MiaCode 与皮肤");
    return problems;
}

QLabel *label(const QString &text, const QString &style={}) {
    auto item=new QLabel;
    item->setTextFormat(Qt::PlainText);
    item->setText(text);
    item->setStyleSheet(style);
    item->setWordWrap(true);
    item->setTextInteractionFlags(Qt::TextSelectableByMouse);
    return item;
}

QPushButton *button(const QString &text) {
    auto item=new QPushButton(text);
    item->setAutoDefault(false);
    return item;
}
}

QJsonObject checkInstallation(const QString &home, bool testing, QWidget *parent) {
    const auto path=home+"/.local/desktop-setup.json";
    const auto saved=QJsonDocument::fromJson(readText(path).toUtf8()).object();
    QString mia=saved["mia"].toString(), media=saved["media"].toString();
    auto info=inspect(home,mia,media);
    if (testing) {
        if (required(info).isEmpty()) return info;
        QFile out(home+"/smoke-error.txt");
        if (out.open(QIODevice::WriteOnly)) out.write(QJsonDocument(info).toJson());
        return {};
    }
    if (!parent && !mia.isEmpty() && required(info).isEmpty()
            && !QApplication::arguments().contains("--setup")) return info;

    QDialog dialog(parent);
    dialog.setWindowTitle("AstraNotes  安装与依赖");
    dialog.setWindowFlag(Qt::WindowContextHelpButtonHint,false);
    dialog.setStyleSheet(R"(
        QDialog,QScrollArea,QWidget#list { background:#191827; border:0 }
        QLabel { color:#c6c5db; font:14px 'Microsoft YaHei UI'; background:transparent }
        QFrame#card { background:#26253a; border-radius:10px }
        QPushButton { background:#38374e; color:#f4f3ff; padding:7px 14px; border-radius:6px;
                      border:1px solid transparent; font:14px 'Microsoft YaHei UI' }
        QPushButton:hover { background:#504d6f }
        QPushButton:focus { border-color:#cec2ff }
        QPushButton#go { background:#bba8ff; color:#211935; font-weight:bold }
        QPushButton#go:hover { background:#d5caff }
        QPushButton:disabled, QPushButton#go:disabled { background:#312f44; color:#9e9bb3 }
        QScrollBar:vertical { background:#191827; width:10px }
        QScrollBar::handle:vertical { background:#56536c; min-height:30px; border-radius:5px }
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0 }
    )");
    auto layout=new QVBoxLayout(&dialog);
    layout->setContentsMargins(24,20,24,20);
    layout->setSpacing(12);
    auto head=new QHBoxLayout;
    auto logo=new QLabel;
    logo->setPixmap(QApplication::windowIcon().pixmap(48));
    head->addWidget(logo);
    head->addSpacing(6);
    auto title=new QVBoxLayout;
    title->addWidget(label(parent?"检查安装与依赖":"欢迎使用 AstraNotes","font-size:22px;font-weight:bold;color:white"));
    auto summary=label("");
    title->addWidget(summary);
    head->addLayout(title,1);
    head->addWidget(label(QApplication::applicationVersion(),"color:#bba8ff"));
    layout->addLayout(head);
    auto scroll=new QScrollArea;
    scroll->setWidgetResizable(true);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    layout->addWidget(scroll,1);
    auto actions=new QHBoxLayout;
    auto retry=button("重新检测"), cancel=button(parent?"取消":"退出");
    auto go=button(parent?"保存设置":"进入工作台");
    go->setObjectName("go");
    actions->addWidget(retry);
    actions->addStretch();
    actions->addWidget(cancel);
    actions->addWidget(go);
    layout->addLayout(actions);
    QObject::connect(cancel,&QPushButton::clicked,&dialog,&QDialog::reject);
    QObject::connect(go,&QPushButton::clicked,&dialog,[&]{
        QSaveFile out(path);
        QJsonObject config{{"mia",info["mia"].toObject()["exe"].toString()},{"media",media}};
        auto bytes=QJsonDocument(config).toJson();
        if (!out.open(QIODevice::WriteOnly) || out.write(bytes)!=bytes.size() || !out.commit()) {
            QMessageBox::warning(&dialog,"无法保存设置","请确认解压目录可写，并检查磁盘剩余空间。");
            return;
        }
        dialog.accept();
    });

    auto refresh=[&]{
        const auto missing=required(info);
        const auto installation=info["mia"].toObject();
        const bool ready=missing.isEmpty(), detected=info["damaged"].toString().isEmpty();
        const bool skin=!installation["skin"].toString().isEmpty();
        const auto ff=info["ffmpeg"].toString(), probe=info["ffprobe"].toString();
        go->setEnabled(ready);
        go->setDefault(ready);
        summary->setText(!ready ? "启动前请处理以下项目："+missing.join("、") :
            parent ? "修改路径后，请重新启动 AstraNotes。" :
            ff.isEmpty() ? "可以打开已有工程。导入音频还需要 FFmpeg。" : "已满足启动条件。可选工具可以稍后添加。");
        auto list=new QWidget;
        list->setObjectName("list");
        auto items=new QVBoxLayout(list);
        items->setContentsMargins(0,0,8,0);
        items->setSpacing(8);
        auto section=[&](const QString &text){
            items->addWidget(label(text,"color:#c9baff;font-weight:bold;padding:5px 0"));
        };
        auto row=[&](QString name,bool ok,QString detail,QString url={},QPushButton *choose=nullptr){
            auto card=new QFrame;
            card->setObjectName("card");
            auto line=new QHBoxLayout(card);
            line->setContentsMargins(15,10,15,10);
            auto description=new QVBoxLayout;
            auto heading=new QHBoxLayout;
            auto headingText=label(name,"font-weight:bold;color:#f6f5ff");
            headingText->setWordWrap(false);
            heading->addWidget(headingText);
            heading->addSpacing(4);
            auto status=label(ok?"已找到":name=="目录写入权限"?"无法写入":"未找到",
                              ok?"color:#7ce0be":"color:#ffcd85");
            status->setWordWrap(false);
            heading->addWidget(status);
            heading->addStretch();
            description->addLayout(heading);
            if (!detail.isEmpty()) description->addWidget(label(detail));
            line->addLayout(description,1);
            if (!url.isEmpty()) {
                auto link=button(url.contains("Nick-bit233")?"安装说明":"下载页");
                QObject::connect(link,&QPushButton::clicked,&dialog,[url]{QDesktopServices::openUrl(QUrl(url));});
                line->addWidget(link);
            }
            if (choose) line->addWidget(choose);
            items->addWidget(card);
        };
        section("启动所需");
        if (!info["writable"].toBool())
            row("目录写入权限",false,"请将整个压缩包解压到文档等可写目录，再运行 AstraNotes.exe。");
        if (!detected)
            row("内置运行环境",false,"无法加载 "+info["damaged"].toString()+"。请将免安装包完整解压到新目录。");
        if (detected) {
            auto select=button(skin?"更换程序":"选择程序");
            QObject::connect(select,&QPushButton::clicked,&dialog,[&]{
                auto file=QFileDialog::getOpenFileName(&dialog,"选择已解压的 MiaCode.exe",mia,"MiaCode (MiaCode.exe)");
                if (!file.isEmpty()) { mia=file; retry->click(); }
            });
            row("MiaCode 与皮肤",skin,skin ? QDir::toNativeSeparators(installation["exe"].toString()) :
                (installation.contains("exe") ? "未找到皮肤文件 tap.png。请保留完整的 assets 目录。" :
                 "下载 Windows x64 版并完整解压。若里面还有 7z 文件，请再解压一次，然后选择 MiaCode.exe。"),
                 skin?"":"https://github.com/Team-MiaCode/MiaCode/releases/latest",select);
        }
        auto version=info["webview"].toString();
        row("Microsoft Edge WebView2",!version.isEmpty(),version.isEmpty()?
            "安装 Evergreen 运行时（x64），完成后点「重新检测」。":version,
            version.isEmpty()?"https://developer.microsoft.com/microsoft-edge/webview2/":"");
        if (detected) {
            row("内置运行环境",true,"已检查程序文件和 Python 依赖。");
            section("音频导入与视频取帧");
            auto select=button("选择目录");
            QObject::connect(select,&QPushButton::clicked,&dialog,[&]{
                auto dir=QFileDialog::getExistingDirectory(&dialog,"选择放有 ffmpeg.exe 和 ffprobe.exe 的目录",media);
                if (!dir.isEmpty()) { media=dir; retry->click(); }
            });
            QStringList tools;
            if (ff.isEmpty()) tools.append("FFmpeg（导入音频）");
            if (probe.isEmpty()) tools.append("FFprobe（取帧和片段预览）");
            row(tools.size()==1 ? (ff.isEmpty()?"FFmpeg":"FFprobe") : "FFmpeg 和 FFprobe",
                tools.isEmpty(),tools.isEmpty() ? ff+"\n"+probe :
                "缺少 "+tools.join("、")+"。下载 Windows 版 FFmpeg，解压后选择含两个程序的 bin 目录。",
                tools.isEmpty()?"":"https://ffmpeg.org/download.html#build-windows",select);
            section("可选工具（可稍后安装）");
            const QString docs="https://github.com/Nick-bit233/AstraNotes#";
            if (skin) row("判定音",installation["sfx"].toBool(),installation["sfx"].toBool()?QString():
                        "请重新解压 MiaCode，保留 assets/SFX 中的音效文件。");
            row("谱面检查器 MuriDump",info["muri"].toBool(),info["muri"].toBool()?QString():
                "请重新解压免安装包，保留 .local 内的检查器和轨迹数据。");
            auto extra=[&](QString key,QString name,QString hint,QString target){
                bool ok=info[key].toBool();
                row(name,ok,ok?QString():hint,ok?QString():docs+target);
            };
            extra("maiplay","双手模拟 MaiPlay","安装 .NET 10，按源码说明构建 MaiPlay 并放入 .local/maiplay。","安装");
            extra("segments","参考片段库","用源码中的工具建立索引，保留 data/knowledge/segments 目录。","自动写谱");
            extra("stems","分轨试听","按说明准备独立的 Python 环境和 Demucs 模型权重。","分轨与歌词");
            extra("six","吉他和钢琴分轨","按六轨说明安装 HTDemucs 及对应权重。","分轨与歌词");
            extra("lyrics","歌词识别","按说明安装 faster-whisper 并下载本地语音模型。","分轨与歌词");
            items->addWidget(label("需要 AI 写谱时，进入工作台后在「模型接入」选择 Codex 或配置模型服务。"));
        }
        items->addStretch();
        if (auto previous=scroll->takeWidget()) previous->deleteLater();
        scroll->setWidget(list);
    };
    QObject::connect(retry,&QPushButton::clicked,&dialog,[&]{
        info=inspect(home,mia,media);
        refresh();
    });
    refresh();
    dialog.resize(QSize(730,790).boundedTo(dialog.screen()->availableGeometry().size()-QSize(48,78)));
    return dialog.exec()==QDialog::Accepted ? info : QJsonObject{};
}
