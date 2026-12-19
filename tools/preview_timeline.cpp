// Read-only bridge from MiaCode's editor timeline to the web audio clock.
// Coordinates are in MiaCode's 540-unit field, relative to its centre.
#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include "core/chart/parser/SimaiParser.h"
#include "core/chart/model/TimelineMarkerOffset.h"

static QJsonArray path(const QVector<QPointF> &points)
{
    QJsonArray result;
    if (points.isEmpty()) return result;
    const int last = qMin(96, int(points.size() - 1));
    for (int i = 0; i <= last; ++i) {
        const auto &p = points.at(qRound(double(i) * (points.size() - 1) / qMax(1, last)));
        result.append(QJsonArray{qRound(p.x() * 10) / 10., qRound(p.y() * 10) / 10.});
    }
    return result;
}

int main(int argc, char **argv)
{
    using namespace miacode::timeline::offset;
    QCoreApplication app(argc, argv);
    QFile input, output;
    if (argc != 2 || !input.open(stdin, QIODevice::ReadOnly) || !output.open(stdout, QIODevice::WriteOnly))
        return 1;
    const auto parsed = SimaiParser::parseForTimeline(QString::fromUtf8(input.readAll()));
    const auto notes = shiftedNoteMarkers(parsed.noteMarkers, QString(argv[1]).toDouble(),
                                          NonFiniteHandling::PassThrough);
    QJsonObject paths;
    QJsonArray events;
    for (const auto &m : notes) {
        const bool slide = !m.slideSegmentKeys.isEmpty();
        QJsonObject note{{"type", m.type}, {"t", m.second}, {"lane", m.lane}};
        if (m.endSecond >= 0) note["end"] = m.endSecond;
        if (m.hsMultiplier != 1.) note["hs"] = m.hsMultiplier;
        if (slide ? m.headEach : m.isEach) note["each"] = true;
        if (slide ? m.headBreak : m.isBreak) note["brk"] = true;
        if (slide ? m.headEx : m.isEx) note["ex"] = true;
        if (m.tapUsesStarMaterial || (slide && !m.slideHeadUsesTapMaterial)) note["star"] = true;
        if (m.tapStarDouble) note["double"] = true;
        if (m.isFirework) note["firework"] = true;
        if (!m.touchPad.isEmpty())
            note["point"] = QJsonArray{m.touchPoint.x() - 270., m.touchPoint.y() - 270.};
        if (slide) {
            if (!m.hasHeadStar) note["headless"] = true;
            if (m.trackBreak) note["trackBreak"] = true;
            if (m.slideEach) note["trackEach"] = true;
            QJsonArray segments;
            for (int i = 0; i < m.slideSegmentKeys.size(); ++i) {
                const auto &key = m.slideSegmentKeys.at(i);
                segments.append(QJsonArray{key, m.slideSegmentShootSeconds.value(i),
                                          m.slideSegmentDurations.value(i)});
                if (paths.contains(key)) continue;
                QJsonArray lanes;
                if (m.type == "wifi") {
                    for (const auto &points : m.wifiLanePoints) lanes.append(path(points));
                } else {
                    lanes.append(path(m.slideSegmentPoints.value(i)));
                }
                paths.insert(key, lanes);
            }
            note["segments"] = segments;
        }
        events.append(note);
    }
    QJsonObject result{{"notes", events}, {"paths", paths}};
    if (!parsed.errors.isEmpty()) {
        const auto &e = parsed.errors.first();
        result["warning"] = QString("L%1 · %2").arg(e.line).arg(e.message.left(160));
    }
    output.write(QJsonDocument(result).toJson(QJsonDocument::Compact));
    return 0;
}
