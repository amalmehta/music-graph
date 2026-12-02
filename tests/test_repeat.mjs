// The On repeat tab: what the pipeline counts (loops, replays, late nights) and how the page
// scores a song and your listening as a whole.
//
//     node tests/test_repeat.mjs .
//
// The pipeline half runs build_data.repeat_data on a handful of made-up plays, so it needs the
// project's .venv (or a python3 with networkx and numpy).

import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const root = resolve(process.argv[2] ?? ".");
const R = await import(pathToFileURL(join(root, "repeat.js")).href);
let ok = true;

function check(label, got, want = true) {
  const good = JSON.stringify(got) === JSON.stringify(want);
  ok &&= good;
  console.log(`${good ? "ok  " : "FAIL"} ${label}${good ? "" : `  (got ${JSON.stringify(got)}, wanted ${JSON.stringify(want)})`}`);
}

// ---- pipeline ----
const python = existsSync(join(root, ".venv/bin/python")) ? join(root, ".venv/bin/python") : "python3";
const out = JSON.parse(execFileSync(python, ["-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(root)})
from datetime import datetime, timedelta, timezone
import build_data as B
t0 = datetime(2025, 3, 3, 20, 0, tzinfo=timezone.utc)
plays, t = [], t0
def play(track, at, ms=180_000):
    plays.append(B.Play(at + timedelta(milliseconds=ms), ms, track, "Band", "", None, "trackdone", False))
    return at + timedelta(milliseconds=ms)
for _ in range(4): t = play("Loop Song", t)            # four back to back: one loop of 4
t = play("Other", t)
t = play("Loop Song", t)                                # replay, same day
t = play("Loop Song", t0 + timedelta(days=3))           # replay within the week
t = play("Loop Song", t0 + timedelta(days=12))          # not within a week of the last one
t = play("Night Song", datetime(2025, 3, 5, 1, 0, tzinfo=timezone.utc), 600_000)  # late night, 10 min
first = t0.date()
dp, dr, dl, songs = B.repeat_data(sorted(plays, key=lambda p: p.end), first, 20)
print(json.dumps({"plays": sum(dp), "repeats": sum(dr), "late": sum(dl), "songs": [[k, d, l] for k, d, l in songs]}))
`], { encoding: "utf8" }));
check("pipeline: every play is counted", out.plays, 9);
check("pipeline: replays within a week (3 in the loop, 1 later that day, 1 three days on)", out.repeats, 5);
check("pipeline: late-night minutes", out.late, 10);
check("pipeline: only songs with 5+ plays are kept", out.songs.map((s) => s[0]), ["loop song|band"]);
check("pipeline: the loop of 4 is recorded on day 0", out.songs[0][2], [0, 4]);
check("pipeline: play days are [day, count] pairs", out.songs[0][1], [0, 5, 3, 1, 12, 1]);

// ---- one song ----
// 14 plays in one week, 7 back to back, then two quiet months: a binge
const binge = { d: [100, 4, 101, 3, 102, 3, 104, 2, 106, 2, 150, 1, 170, 1], loops: [100, 7] };
const b = R.songStats(binge, 0, 400);
check("song: plays in range", b.plays, 16);
check("song: busiest week", b.peakWeek, 14);
check("song: longest loop", b.loop, 7);
check("song: the spell holds most of its plays", b.spellPlays, 14);
check("song: it fell away afterwards", b.drop >= 0.9);
check("song: a binge like this scores as hooked or more", b.score >= 50);

// one play a week for a year: a favorite, not an obsession
const steady = { d: Array.from({ length: 52 }, (_, i) => [i * 7, 1]).flat(), loops: [] };
const s = R.songStats(steady, 0, 400);
check("song: a slow-burning favorite stays casual", R.levelOf(s.score).name, "Casual");
check("song: the range cuts plays out", R.songStats(binge, 0, 103).plays, 10);
check("song: no plays in range gives nothing", R.songStats(binge, 200, 300), null);
check("song: the drop is unknown when the range ends too soon", R.songStats(binge, 0, 120).drop, null);

// ---- listening overall ----
const days = (n, f) => Array.from({ length: n }, (_, i) => f(i));
const light = R.dependence({
  dayMinutes: days(365, (i) => (i % 3 === 0 ? 30 : 0)), dayPlays: days(365, (i) => (i % 3 === 0 ? 8 : 0)),
  dayRepeats: days(365, (i) => (i % 3 === 0 ? 1 : 0)), dayLate: days(365, () => 0),
}, 0, 365);
check("overall: a little music every few days is casual", light.level.name, "Casual");
const heavy = R.dependence({
  dayMinutes: days(365, (i) => 200 + i), dayPlays: days(365, () => 60),
  dayRepeats: days(365, () => 45), dayLate: days(365, () => 60),
}, 0, 365);
check("overall: hours every day, late, rising and on repeat is on a loop", heavy.level.name, "On a loop");
check("overall: a long range adds the 'Lately' signal", heavy.items.map((i) => i.key).includes("trend"));
check("overall: leading silent days are trimmed", R.dependence({
  dayMinutes: [0, 0, 0, 60, 60], dayPlays: [0, 0, 0, 10, 10], dayRepeats: [0, 0, 0, 0, 0], dayLate: [0, 0, 0, 0, 0],
}, 0, 5).days, 2);

// ---- replay buckets ----
const tracks = [{ h: [0, 1] }, { h: [0, 3, 2, 1] }, { h: [1, 60, 5, 50] }, { h: [5, 9] }];
const r = R.replayBuckets(tracks, 0, 2);
check("buckets: songs counted in range", r.songs, 3);
check("buckets: played once", r.once, 1);
check("buckets: per bucket", r.buckets.map((x) => x.songs), [1, 1, 0, 0, 0, 1, 0]);
check("buckets: median", r.median, 4);

console.log(ok ? "PASS" : "FAILED");
process.exit(ok ? 0 : 1);
