#pragma once

#include <QElapsedTimer>
#include <QJsonObject>
#include <QQuickWindow>
#include <QTimer>
#include <functional>
#include <memory>

class BassPreviewAudioBackend;
class PreviewRuntime;
class PreviewQuickSceneRoot;
class QMediaPlayer;
class QVideoSink;

class Stage final : public QQuickWindow {
public:
    explicit Stage(QWindow *parent, const QString &assets, const QString &projects);
    ~Stage() override;
    void command(const QJsonObject &msg);
    void detach();
    std::function<void(const QJsonObject &)> send;
private:
    void load(const QJsonObject &msg);
    void seek(double at);
    void pause();
    void play();
    void tick();
    void report(const QString &error = {});
    void levels();
    void mouseReleaseEvent(QMouseEvent *event) override;
    void keyPressEvent(QKeyEvent *event) override;

    QString projects_, project_, session_;
    PreviewRuntime *runtime_;
    PreviewQuickSceneRoot *scene_;
    std::unique_ptr<BassPreviewAudioBackend> audio_;
    QMediaPlayer *movie_;
    QVideoSink *frames_;
    QTimer ticker_;
    QElapsedTimer clock_, notify_;
    double start_=0, time_=0, duration_=0, rate_=1;
    bool sound_=true, playing_=false, ready_=false;
    quint64 sequence_=0, frameSerial_=0;
};
