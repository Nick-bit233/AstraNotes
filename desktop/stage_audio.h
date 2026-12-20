#pragma once

#include <QDir>
#include "audio/PreviewAudioSettings.h"
#include "core/scene/PreviewSfxTimeline.h"

#ifdef ASTRA_LOCAL_BASS
#include "audio/bass/BassPreviewAudioBackend.h"

// Optional development backend, excluded from portable builds.
class StageAudio {
    BassPreviewAudioBackend backend;
    quint64 sequence=0;
public:
    ~StageAudio() { backend.prepareForShutdown(); }
    void load(const QDir &folder) {
        backend.setChartPath(folder.filePath("maidata.txt"));
        if (!backend.audioEngineInitialized()) backend.reloadAssets(PreviewAudioSettings{});
    }
    void configureTimeline(const QVector<TimelineNoteMarker> &notes,double rate) {
        backend.configureTimeline(notes,rate,PreviewTimingSettings{});
    }
    void applyLevels(const PreviewAudioSettings &mix) { backend.applyLevels(mix); }
    bool hasBackgroundTrack() const { return backend.hasBackgroundTrack(); }
    double play(double at,double rate) {
        backend.setBackgroundTrackPlaybackRate(rate);
        backend.setPlaybackTransactionId(++sequence);
        return backend.startPreviewPlaybackTransaction(at,false,rate);
    }
    void pause() {
        backend.pausePreviewPlaybackTransaction();
        backend.stopSfxVoices();
    }
    void tick(double at) {
        backend.syncBackgroundTrack(at);
        backend.drainEvents(at);
    }
};
#else
#include <QAudioOutput>
#include <QMediaPlayer>
#include <QSoundEffect>

class StageAudio : public QObject {
public:
    StageAudio();
    void load(const QDir &folder);
    void configureTimeline(const QVector<TimelineNoteMarker> &notes,double rate);
    void applyLevels(const PreviewAudioSettings &mix);
    bool hasBackgroundTrack() const;
    double play(double at,double rate);
    void pause();
    void tick(double at);
private:
    QSoundEffect *voice(const QString &kind);
    QAudioOutput output_;
    QMediaPlayer music_;
    QHash<QString,QSoundEffect*> voices_;
    PreviewAudioSettings mix_;
    QVector<TimelineNoteMarker> notes_;
    QVector<miacode::preview_sfx_timeline::ScheduledPlayback> events_;
    QVector<miacode::preview_sfx_timeline::TouchholdSpan> holds_;
    qsizetype cursor_=0;
    int hold_=-1;
    double rate_=1, origin_=0;
    bool active_=false;
};
#endif
