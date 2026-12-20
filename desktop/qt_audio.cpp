#include "stage_audio.h"
#include <QCoreApplication>

namespace timeline = miacode::preview_sfx_timeline;

StageAudio::StageAudio() {
    music_.setAudioOutput(&output_);
    if (QCoreApplication::arguments().contains("--smoke")) {
        connect(&music_,&QMediaPlayer::positionChanged,this,[this](qint64 ms){
            if (music_.isPlaying()) qInfo()<<"music"<<music_.playbackRate()<<ms;
        });
    }
    connect(&music_,&QMediaPlayer::mediaStatusChanged,this,[this](auto status){
        if (status==QMediaPlayer::LoadedMedia && active_)
            music_.setPosition(qRound64(origin_*1000));
    });
}

void StageAudio::load(const QDir &folder) {
    music_.setSource(QUrl::fromLocalFile(folder.filePath("track.mp3")));
}

bool StageAudio::hasBackgroundTrack() const {
    return !music_.source().isEmpty() && music_.error()==QMediaPlayer::NoError;
}

QSoundEffect *StageAudio::voice(const QString &kind) {
    if (auto sound=voices_.value(kind)) return sound;
    auto sound=new QSoundEffect(this);
    if (QCoreApplication::arguments().contains("--smoke")) {
        connect(sound,&QSoundEffect::playingChanged,this,[sound,kind]{
            if (sound->isPlaying() && sound->status()==QSoundEffect::Ready)
                qInfo()<<"sfx"<<kind;
        });
    }
    const auto path=miacode::preview_sfx::assetFilePathForKind(
        qEnvironmentVariable("MIACODE_PREVIEW_SFX_DIR"),kind);
    sound->setSource(QUrl::fromLocalFile(path));
    voices_.insert(kind,sound);
    return sound;
}

void StageAudio::configureTimeline(const QVector<TimelineNoteMarker> &notes,double rate) {
    notes_=notes;
    rate_=rate;
    QVector<timeline::Event> events;
    timeline::buildTimeline(notes_,rate,PreviewTimingSettings{},&events,&holds_);
    events_=timeline::buildScheduledPlaybacks(events);
    // Resolve samples before playback. MiaCode uses a single voice per kind.
    for (const auto &event:events_) voice(event.kind);
    if (!holds_.isEmpty()) voice("touchhold");
}

void StageAudio::applyLevels(const PreviewAudioSettings &mix) {
    mix_=mix;
    output_.setVolume(previewTrackVolume(mix));
    for (auto sound:voices_) sound->stop();
    hold_=-1;
}

double StageAudio::play(double at,double rate) {
    if (rate!=rate_) configureTimeline(notes_,rate);
    origin_=at;
    cursor_=0;
    while (cursor_<events_.size() &&
           !timeline::scheduledPlaybackSurvivesTimelineOriginClamp(events_[cursor_],at))
        ++cursor_;
    active_=true;
    music_.setPlaybackRate(rate);
    music_.setPosition(qRound64(at*1000));
    music_.play();
    tick(at);
    return at;
}

void StageAudio::pause() {
    active_=false;
    music_.pause();
    for (auto sound:voices_) sound->stop();
    hold_=-1;
}

void StageAudio::tick(double at) {
    const auto target=qRound64(at*1000);
    if (music_.isPlaying() && music_.isSeekable() && qAbs(music_.position()-target)>150)
        music_.setPosition(target);
    auto trigger=[this](const QString &kind,double gain){
        const auto level=previewSfxVolumeForKind(mix_,kind)*gain;
        if (level<=0) return;
        auto sound=voice(kind);
        sound->setVolume(qMin(1.,level));
        sound->play();
    };
    while (cursor_<events_.size() && events_[cursor_].second<=at) {
        const auto &event=events_[cursor_++];
        if (event.nextSameKindSecond<0 || event.nextSameKindSecond>at)
            trigger(event.kind,event.gain);
    }
    const int owner=timeline::touchholdOwnerSpanIndexAt(holds_,at);
    if (owner!=hold_) {
        if (hold_>=0) voice("touchhold")->stop();
        if (owner>=0) trigger("touchhold",1.);
        hold_=owner;
    }
}
