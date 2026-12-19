#include "stage.h"

#include <QDir>
#include <QFileInfo>
#include <QKeyEvent>
#include <QMediaPlayer>
#include <QMouseEvent>
#include <QRegularExpression>
#include <QVideoSink>
#include <QVideoFrame>
#include <cmath>
#include "audio/bass/BassPreviewAudioBackend.h"
#include "audio/PreviewAudioSettings.h"
#include "core/chart/parser/SimaiParser.h"
#include "core/chart/model/TimelineMarkerOffset.h"
#include "core/video/AssetPaths.h"
#include "core/video/PreviewTimingSettings.h"
#include "preview/runtime/PreviewRuntime.h"
#include "preview/quick_scene/PreviewQuickSceneRoot.h"
#include "preview/quick_scene/PreviewQuickHudLayer.h"

Stage::Stage(QWindow *parent, const QString &assets, const QString &projects)
    : QQuickWindow(parent), projects_(projects) {
    setFlags(Qt::FramelessWindowHint | Qt::WindowDoesNotAcceptFocus);
    setColor(Qt::black);
    miacode::assets::setAssetRoot(assets);
    qputenv("MIACODE_PREVIEW_SFX_DIR", (assets+"/SFX").toUtf8());
    runtime_ = new PreviewRuntime(this);
    runtime_->setSkinDirectory(assets+"/skin/skinDX");
    runtime_->setOutlineVariant(PreviewOutlineVariant::Line);
    runtime_->setOutlineImagePath(assets+"/background/outline_line.png");
    scene_ = new PreviewQuickSceneRoot(contentItem());
    scene_->setRuntime(runtime_);
    auto *hud = new PreviewQuickHudLayer(contentItem());
    hud->setRuntimeObject(runtime_);
    hud->setZ(2);
    auto resizeScene = [this,hud]{
        scene_->setSize(contentItem()->size());
        hud->setSize(contentItem()->size());
    };
    connect(contentItem(), &QQuickItem::widthChanged, this, resizeScene);
    connect(contentItem(), &QQuickItem::heightChanged, this, resizeScene);
    resizeScene();

    audio_ = std::make_unique<BassPreviewAudioBackend>();
    movie_ = new QMediaPlayer(this);
    frames_ = new QVideoSink(this);
    movie_->setVideoSink(frames_);
    connect(frames_, &QVideoSink::videoFrameChanged, this, [this](const QVideoFrame &frame){
        if (!frame.isValid() || movie_->source().isEmpty()) return;
        // MiaCode's internal scene layer samples a resolved image. Convert once
        // per decoded frame, independently of the higher-frequency note clock.
        const auto image=frame.toImage();
        if (!image.isNull())
            runtime_->setResolvedStageVideoFrame(frame,image,false,++frameSerial_,0.);
    });
    connect(movie_, &QMediaPlayer::mediaStatusChanged, this, [this](QMediaPlayer::MediaStatus status){
        if (status==QMediaPlayer::LoadedMedia && !playing_)
            movie_->setPosition(qRound64(time_*1000));
    });
    connect(&ticker_, &QTimer::timeout, this, &Stage::tick);
    ticker_.setTimerType(Qt::PreciseTimer);
    ticker_.setInterval(8);
}

Stage::~Stage() {
    detach();
    audio_->prepareForShutdown();
    runtime_->clearVisibleHostWindow(this);
    scene_->setRuntime(nullptr);
    releaseResources();
}

void Stage::detach() {
    hide();
    pause();
    ready_=false;
    session_.clear();
}

void Stage::load(const QJsonObject &msg) {
    using namespace miacode::timeline::offset;
    pause();
    ready_=false;
    session_=msg["session"].toString();
    const auto pid=msg["project"].toString();
    const auto text=msg["body"].toString();
    const auto first=msg["first"].toDouble();
    duration_=msg["duration"].toDouble();
    if (!QRegularExpression("^(demo|[0-9a-f]{12})$").match(pid).hasMatch() ||
        text.size()>180000 || text.contains('&') || first<0 || first>=duration_ ||
        duration_>602 || duration_<=0) return report("预览参数无效");
    const QDir folder(QDir(projects_).filePath(pid));
    if (!folder.exists("track.mp3")) return report("找不到工程音频");
    const auto parsed = SimaiParser::parseForTimeline(text);
    const auto notes = shiftedNoteMarkers(parsed.noteMarkers,first,NonFiniteHandling::PassThrough);
    runtime_->setNoteMarkers(notes);
    runtime_->setChartInfo(msg["title"].toString(),msg["artist"].toString(),
                           msg["difficulty"].toString(),msg["designer"].toString());
    sound_=msg["sound"].toBool(true);
    rate_=qBound(.5,msg["rate"].toDouble(1),1.);
    if (project_!=pid) {
        project_=pid;
        movie_->setSource({});
        runtime_->setMediaFrame(QImage());
        const bool pv=folder.exists("pv.mp4");
        runtime_->setStageMediaAvailable(pv || folder.exists("bg.jpg"));
        if (folder.exists("bg.jpg")) runtime_->setMediaFrame(QImage(folder.filePath("bg.jpg")));
        if (pv) movie_->setSource(QUrl::fromLocalFile(folder.filePath("pv.mp4")));
        // MiaCode resolves the audio from the chart's directory. Never write a maidata file.
        audio_->setChartPath(folder.filePath("maidata.txt"));
        if (!audio_->audioEngineInitialized()) audio_->reloadAssets(PreviewAudioSettings{});
    }
    levels();
    audio_->configureTimeline(notes, rate_, PreviewTimingSettings{});
    ready_=true;
    seek(msg["at"].toDouble());
    if (!parsed.errors.empty()) report("谱面存在语法错误，仅显示已解析的音符");
    if (!audio_->hasBackgroundTrack()) report("MiaCode 未能加载音轨，请检查音频输出设备");
}

void Stage::levels() {
    PreviewAudioSettings settings;
    if (!sound_) settings.toggleAllNonTrackMuted();
    audio_->applyLevels(settings);
}

void Stage::seek(double at) {
    pause();
    time_=qBound(0.,at,duration_);
    runtime_->setPlayheadSeconds(time_);
    if (!movie_->source().isEmpty()) movie_->setPosition(qRound64(time_*1000));
    report();
}

void Stage::play() {
    if (!ready_ || playing_) return;
    if (!audio_->hasBackgroundTrack()) return report("MiaCode 音频未就绪");
    if (time_>=duration_-.03) time_=0;
    audio_->setPlaybackTransactionId(++sequence_);
    start_=audio_->startPreviewPlaybackTransaction(time_,false,rate_);
    clock_.start();
    if (!movie_->source().isEmpty()) {
        movie_->setPlaybackRate(rate_);
        movie_->setPosition(qRound64(start_*1000));
        movie_->play();
    }
    playing_=true;
    ticker_.start();
    report();
}

void Stage::pause() {
    ticker_.stop();
    if (!playing_) return;
    playing_=false;
    movie_->pause();
    audio_->pausePreviewPlaybackTransaction();
    audio_->stopSfxVoices();
    report();
}

void Stage::tick() {
    if (!playing_) return;
    // As in MiaCode 2.0.1's TimelineFlow, the running master is monotonic.
    // BASS's authoritativeSecond() is a snapshot at transport transitions.
    time_=qBound(0.,start_+clock_.nsecsElapsed()*1e-9*rate_,duration_);
    audio_->syncBackgroundTrack(time_);
    audio_->drainEvents(time_);
    runtime_->setPlayheadSeconds(time_);
    if (notify_.elapsed()>=33) {
        if (movie_->isPlaying() && std::abs(movie_->position()-time_*1000)>120)
            movie_->setPosition(qRound64(time_*1000));
        report();
    }
    if (time_>=duration_-.005) {
        time_=duration_;
        runtime_->setPlayheadSeconds(time_);
        pause();
    }
}

void Stage::command(const QJsonObject &msg) {
    auto op=msg["op"].toString();
    if (op=="load") return load(msg);
    if (!ready_ || msg["session"].toString()!=session_) return;
    if (op=="play") play();
    else if (op=="pause") pause();
    else if (op=="seek") seek(msg["at"].toDouble());
    else if (op=="sound") {sound_=msg["value"].toBool(); levels();}
    else if (op=="rate") {
        const bool resume=playing_;
        pause();
        rate_=qBound(.5,msg["value"].toDouble(1),1.);
        audio_->setBackgroundTrackPlaybackRate(rate_);
        if (resume) play();
    }
}

void Stage::report(const QString &error) {
    notify_.restart();
    if (send) send({{"type","clock"},{"session",session_},{"at",time_},{"playing",playing_},
                    {"ready",ready_},{"error",error}});
}

void Stage::mouseReleaseEvent(QMouseEvent *event) {
    if (event->button()==Qt::LeftButton && send) send({{"type","toggle"}});
}
void Stage::keyPressEvent(QKeyEvent *event) {
    if (event->key()==Qt::Key_Space && send) send({{"type","toggle"}});
    else QQuickWindow::keyPressEvent(event);
}
