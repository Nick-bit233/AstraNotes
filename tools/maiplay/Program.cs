// SPDX-License-Identifier: GPL-3.0-only
// Local adapter for Rvosy/MaiPlay v0.2.2. Stdin is a single Simai body, never a path.
using System.Text;
using System.Text.Json;
using MaiPlay.Core;

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
try
{
    var input = JsonSerializer.Deserialize<Request>(Console.In.ReadToEnd())
        ?? throw new InvalidDataException("缺少谱面");
    var chart = SimaiParser.ParseChart(input.Text, input.First);
    if (chart.Notes.Count == 0) throw new InvalidDataException("尚未检测到音符");
    var options = new HumanPlannerOptions();
    var plan = HumanPlanner.Plan(chart, options);
    var diagnostics = plan.Diagnostics ?? throw new InvalidDataException("缺少运动诊断");
    var movement = diagnostics.Movement;
    var results = plan.Results.ToDictionary(e => e.Note.Id);
    if (results.Count != chart.Notes.Count) throw new InvalidDataException("逐音判定不完整");
    var gaps = plan.Gaps.ToDictionary(g => g.NoteId);
    var covered = diagnostics.CoveredDemands.ToDictionary(c => c.DemandId);
    var strokes = plan.Strokes.ToLookup(s => s.NoteId);
    var lines = new List<int> { 0 };
    for (int i = 0; i < input.Text.Length; i++)
        if (input.Text[i] == '\n') lines.Add(i + 1);

    var report = new
    {
        schema = 1, version = "0.2.2", buttonRadius = CabinetGeometry.ButtonRadius,
        fullChart = new
        {
            notes = chart.Notes.Count, plan.CriticalPerfectCount, plan.PerfectCount,
            plan.IsSolved, plan.IsExecutable, plan.IsAp, plan.IsApPlus, plan.IsDxScoreMax,
            plan.Achievement, dxScore = plan.DXScore, gaps = gaps.Count,
            collisions = movement.Collisions.Count, movement.SpeedLimitViolations,
            movement.ProjectedCrossingCount, movement.PeakSpeedMillimetersPerSecond,
            options.MotionModel.MaxSpeedMillimetersPerSecond
        },
        collisions = movement.Collisions.Intervals,
        speedViolations = plan.Tracks.SelectMany(t =>
            t.Frames.Zip(t.Frames.Skip(1), (a, b) => new
            {
                hand = Side(t.Hand), startTime = a.Time, endTime = b.Time,
                speed = options.MotionModel.Geometry.DistanceMillimeters(a.Position, b.Position)
                    / (b.Time - a.Time)
            }).Where(v => v.speed > options.MotionModel.MaxSpeedMillimetersPerSecond + 1e-9)),
        tracks = plan.Tracks.ToDictionary(t => Side(t.Hand), t => t.Frames.Select(f =>
            new double[] { f.Time, f.Position.X, f.Position.Y, f.Contacts.Count > 0 ? 1 : 0 })),
        notes = chart.Notes.Select(n =>
        {
            var index = lines.BinarySearch(n.SourceOffset);
            if (index < 0) index = ~index - 1;
            var e = results[n.Id];
            var slide = n.Kind == NoteKind.Slide;
            return new
            {
                n.Id, line = index + 1, col = n.SourceOffset - lines[index] + 1,
                time = slide ? n.SlideStartTime : n.Time, n.EndTime,
                kind = n.Kind switch
                {
                    NoteKind.Slide => n.SlidePath!.IsWifi ? "wifi" : "slide",
                    NoteKind.Tap when n.IsStar => "star",
                    NoteKind.TouchHold => "touch_hold",
                    _ => n.Kind.ToString().ToLowerInvariant()
                },
                pad = Target(n),
                n.StartPosition, n.IsBreak,
                grade = e.Grade == AchievementGrade.Perfect ? "Critical Perfect" : e.Grade.ToString(),
                judgement = PlaybackEvent.KindFor(e.Grade).ToString(), judgedAt = e.Time,
                e.DifferenceSeconds, e.Reason, gap = gaps.GetValueOrDefault(n.Id)?.Reason,
                coveredBy = covered.GetValueOrDefault(n.Id)?.ActionDemandIds,
                strokes = strokes[n.Id].Select(s => new
                {
                    hand = Side(s.Hand), s.Start, s.End, s.Method, channel = s.Channel.ToString(),
                    technique = s.Technique.ToString(), s.SweepFromNoteId
                })
            };
        })
    };
    // A plan with gaps or imperfect judgements is still a valid observation.
    Console.Write(JsonSerializer.Serialize(report, new JsonSerializerOptions
        { PropertyNamingPolicy = JsonNamingPolicy.CamelCase }));
    return 0;
}
catch (Exception error)
{
    Console.Error.WriteLine(error.Message);
    return 1;
}

static string Side(HandSide hand) => hand == HandSide.Left ? "L" : "R";

// Co-headed slides have the same Simai source. Identify the actual branch on each row.
static string Target(ChartNote note)
{
    if (note.SlidePath is not { } path)
        return note.TouchArea.Length > 0 ? note.TouchArea : note.StartPosition.ToString();
    return note.StartPosition + string.Concat(path.Segments.Select(s =>
        s.Shape + (s.Via > 0 ? s.Via.ToString() : "") + s.End));
}

record Request(string Text, double First);
