// Optional offline accelerator. Reuse the same MiaCode parser and JSON conversion
// as MuriDump, with a fresh analysis per score and a shared Qt resource loader.
#define main muri_dump_main
#include "devtools/MuriDump.cpp"
#undef main

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QFile input, output;
    if (!input.open(stdin, QIODevice::ReadOnly) || !output.open(stdout, QIODevice::WriteOnly))
        return 1;
    const auto charts = QJsonDocument::fromJson(input.readAll()).array();
    for (const auto &item : charts) {
        const auto parsed = SimaiParser::parseForTimeline(item.toString(), {});
        const auto &notes = parsed.noteMarkers;
        const auto counts = countTimelineChartNotes(notes);
        QJsonArray markers, errors, warnings, states;
        for (const auto &e : parsed.errors) errors.append(jsonFromParseMessage(e));
        for (const auto &e : parsed.warnings) warnings.append(jsonFromParseMessage(e));
        if (parsed.ok && !notes.isEmpty()) {
            const auto report = MuriAnalyzer::analyze(notes);
            for (const auto &s : report.markerStates)
                if (s.earlyCleared) states.append(jsonFromMarkerState(s));
            for (const auto &m : notes) markers.append(jsonFromMarker(m));
        }
        QJsonObject summary{{"tap_count", counts.tapCount}, {"hold_count", counts.holdCount},
                            {"slide_count", counts.slideCount}, {"touch_count", counts.touchCount},
                            {"break_count", counts.breakCount}, {"note_count", counts.noteCount}};
        QJsonObject row{{"ok", parsed.ok}, {"summary", summary}, {"markers", markers},
                        {"marker_states", states},
                        {"parse", QJsonObject{{"errors", errors}, {"warnings", warnings}}}};
        output.write(QJsonDocument(row).toJson(QJsonDocument::Compact));
        output.write("\n");
    }
    return output.flush() ? 0 : 1;
}
