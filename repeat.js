// On repeat: how often you replay songs, the songs you got hooked on, and whether your
// listening as a whole looks hooked. Everything follows the header date range.
//
// The scoring functions at the top are pure (no DOM, no d3) so tests/test_repeat.mjs can run them.

import { bus, escapeHtml, fmtHours, fmtInt, fmtDate, fmtMonth, vibeColor } from "./util.js";

// ---------- scoring ----------

export const LEVELS = [
  { min: 0, name: "Casual", note: "music is there when you want it" },
  { min: 25, name: "Into it", note: "a real habit, with plenty of room to breathe" },
  { min: 50, name: "Hooked", note: "music is a big part of most days" },
  { min: 75, name: "On a loop", note: "you rarely go without it, and it shows" },
];
export const levelOf = (score) => [...LEVELS].reverse().find((l) => score >= l.min);

const clamp01 = (x) => Math.max(0, Math.min(1, x));
const ramp = (x, lo, hi) => clamp01((x - lo) / (hi - lo));

// One song inside days [d0, d1): its busiest week, longest loop, the spell it had you, and how it ended.
export function songStats(song, d0, d1) {
  const days = [], counts = [];
  for (let i = 0; i < song.d.length; i += 2) {
    if (song.d[i] >= d0 && song.d[i] < d1) { days.push(song.d[i]); counts.push(song.d[i + 1]); }
  }
  const plays = counts.reduce((a, b) => a + b, 0);
  if (!plays) return null;

  // plays per day from the first to the last play, then a rolling 7-day total
  const first = days[0], last = days[days.length - 1], span = last - first + 1;
  const daily = new Array(span).fill(0);
  days.forEach((d, i) => (daily[d - first] = counts[i]));
  const week = new Array(span).fill(0);
  let sum = 0, peakAt = 0, peakDay = 0;
  for (let t = 0; t < span; t++) {
    sum += daily[t] - (t >= 7 ? daily[t - 7] : 0);
    week[t] = sum;
    if (sum > week[peakAt]) peakAt = t;
    if (daily[t] > daily[peakDay]) peakDay = t;
  }
  const peakWeek = week[peakAt];

  // the spell: the stretch around the busiest week where the weekly count stays at half of it or more
  const bar = Math.max(3, peakWeek / 2);
  let lo = peakAt, hi = peakAt;
  while (lo > 0 && week[lo - 1] >= bar) lo--;
  while (hi < span - 1 && week[hi + 1] >= bar) hi++;
  const spellStart = Math.max(0, lo - 6), spellDays = hi - spellStart + 1;
  let spellPlays = 0;
  for (let t = spellStart; t <= hi; t++) spellPlays += daily[t];

  // what happened in the 30 days after the spell, if the range reaches that far
  const afterEnd = first + hi + 30;
  let after = null;
  if (afterEnd < d1) {
    after = 0;
    for (let t = hi + 1; t <= hi + 30 && t < span; t++) after += daily[t];
  }
  const drop = after == null || peakWeek < 3 ? null : clamp01(1 - after / 30 / (spellPlays / spellDays));

  let loop = 0, loopDay = null;
  for (let i = 0; i < (song.loops ?? []).length; i += 2) {
    const d = song.loops[i];
    if (d >= d0 && d < d1 && song.loops[i + 1] > loop) { loop = song.loops[i + 1]; loopDay = d; }
  }

  const score = Math.round(100 * (
    0.5 * ramp(peakWeek, 0, 20) +              // 20 plays in one week is as hooked as it gets
    0.25 * (loop >= 3 ? ramp(loop, 2, 6) : 0) + // six times back to back
    0.25 * (spellPlays / plays)                 // a binge, not a slow-burning favorite
  ));
  return {
    plays, first, last, peakWeek, peakWeekStart: first + Math.max(0, peakAt - 6),
    peakDay: first + peakDay, peakDayPlays: daily[peakDay],
    loop, loopDay, spellStart: first + spellStart, spellDays, spellPlays, after, drop, score,
    daily, // per day from `first`, for the sparkline
  };
}

// Listening as a whole inside days [d0, d1).
export function dependence({ dayMinutes, dayPlays, dayRepeats, dayLate }, d0, d1) {
  // ignore the days before the first play and after the last one in the range
  while (d0 < d1 && !dayMinutes[d0]) d0++;
  while (d1 > d0 && !dayMinutes[d1 - 1]) d1--;
  const n = d1 - d0;
  if (n <= 0) return null;
  let minutes = 0, active = 0, binge = 0, late = 0, plays = 0, repeats = 0, streak = 0, best = 0;
  for (let d = d0; d < d1; d++) {
    const m = dayMinutes[d];
    minutes += m;
    late += dayLate[d];
    plays += dayPlays[d];
    repeats += dayRepeats[d];
    if (m > 0) active++;
    if (m >= 240) binge++;
    streak = m > 0 ? streak + 1 : 0;
    best = Math.max(best, streak);
  }
  const perDay = minutes / n;
  const items = [
    { key: "dose", label: "Daily dose", value: fmtHours(perDay), note: "a day, on average", f: ramp(perDay, 15, 240) },
    { key: "days", label: "Days with music", value: `${Math.round((100 * active) / n)}%`, note: `${fmtInt(n - active)} quiet days`, f: ramp(active / n, 0.5, 1) },
    { key: "streak", label: "Longest streak", value: `${fmtInt(best)} days`, note: "without a day off", f: best <= 7 ? 0 : ramp(Math.log(best), Math.log(7), Math.log(180)) },
    { key: "binge", label: "Binge days", value: `${fmtInt(binge)}`, note: "days of 4 hours or more", f: ramp(binge / Math.max(active, 1), 0, 0.25) },
    { key: "late", label: "Late nights", value: `${Math.round((100 * late) / (minutes || 1))}%`, note: "of listening, midnight to 4am", f: ramp(late / (minutes || 1), 0.03, 0.25) },
    { key: "replay", label: "Replays", value: `${Math.round((100 * repeats) / (plays || 1))}%`, note: "of plays, a song from the week before", f: ramp(repeats / (plays || 1), 0.3, 0.8) },
  ];
  // escalation: the last 90 days against the year before them (when the range is long enough)
  if (n >= 180) {
    const avg = (a, b) => { let s = 0; for (let d = a; d < b; d++) s += dayMinutes[d]; return s / Math.max(1, b - a); };
    const recent = avg(d1 - 90, d1), before = avg(Math.max(d0, d1 - 455), d1 - 90);
    const ratio = before > 0 ? recent / before : 1;
    items.push({
      key: "trend", label: "Lately", value: ratio >= 1 ? `${ratio.toFixed(1)}×` : `${Math.round((1 - ratio) * 100)}% less`,
      note: "last 90 days vs the year before", f: ramp(ratio, 1, 2),
    });
  }
  const score = Math.round((100 * items.reduce((s, i) => s + i.f, 0)) / items.length);
  return { score, level: levelOf(score), items, days: n, perDay, active };
}

// How many songs you played once, a few times, or dozens of times, from the history index.
export const BUCKETS = [[1, 1], [2, 4], [5, 9], [10, 24], [25, 49], [50, 99], [100, Infinity]];
export function replayBuckets(tracks, i0, i1) {
  const per = [];
  for (const t of tracks) {
    let p = 0;
    for (let i = 0; i < t.h.length; i += 2) if (t.h[i] >= i0 && t.h[i] <= i1) p += t.h[i + 1];
    if (p) per.push(p);
  }
  per.sort((a, b) => b - a);
  const total = per.reduce((a, b) => a + b, 0);
  const buckets = BUCKETS.map(([lo, hi]) => {
    const inside = per.filter((p) => p >= lo && p <= hi);
    return { lo, hi, songs: inside.length, plays: inside.reduce((a, b) => a + b, 0) };
  });
  return {
    buckets, songs: per.length, plays: total,
    median: per.length ? per[Math.floor(per.length / 2)] : 0,
    once: per.filter((p) => p === 1).length,
    top10: per.slice(0, 10).reduce((a, b) => a + b, 0),
  };
}

// ---------- view ----------

const $ = (s) => document.querySelector(s);
let api, state;

export function init(a) {
  api = a;
  state = a.state;
  bus.on("range", () => state.view === "repeat" && render());
  let width = 0;
  new ResizeObserver(() => {
    const w = $("#view-repeat").clientWidth;
    if (state.view === "repeat" && Math.abs(w - width) > 2) {
      width = w;
      render();
    }
  }).observe($("#view-repeat"));
}

export function show() {
  render();
}

// the day indices [d0, d1) covered by the selected months
function dayRange() {
  const { firstDay, dayMinutes } = state.graph.habits;
  const months = state.graph.meta.months;
  const [i0, i1] = api.rangeIdx();
  const start = new Date(`${firstDay}T12:00:00`);
  const from = new Date(`${months[i0]}-01T12:00:00`);
  const to = new Date(`${months[i1]}-01T12:00:00`);
  to.setMonth(to.getMonth() + 1);
  const idx = (d) => Math.round((d - start) / 86400000);
  return [Math.max(0, idx(from)), Math.min(dayMinutes.length, idx(to))];
}

function dayISO(i) {
  const d = new Date(`${state.graph.habits.firstDay}T12:00:00`);
  d.setDate(d.getDate() + i);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
const dayLabel = (i) => fmtDate(dayISO(i));
const weeks = (days) => (days < 14 ? `${days} days` : `${Math.round(days / 7)} weeks`);

function render() {
  const g = state.graph;
  if (!g?.repeat) {
    $("#repeat-verdict").innerHTML = `<p class="muted">Rebuild your data to see this tab: <code>.venv/bin/python build_data.py</code></p>`;
    return;
  }
  const [d0, d1] = dayRange();
  renderVerdict(d0, d1);
  renderSongs(d0, d1);
  renderReplays(d0, d1);
}

function renderVerdict(d0, d1) {
  const g = state.graph;
  const res = dependence({ dayMinutes: g.habits.dayMinutes, ...g.repeat }, d0, d1);
  const el = $("#repeat-verdict");
  if (!res) { el.innerHTML = `<p class="muted">Nothing played in this range.</p>`; return; }
  const band = LEVELS.map((l, i) => `<span class="lvl${l === res.level ? " on" : ""}" style="left:${l.min}%;width:${(LEVELS[i + 1]?.min ?? 100) - l.min}%">${l.name}</span>`).join("");
  el.innerHTML = `
    <div class="verdict-top">
      <div>
        <p class="eyebrow">Your listening, overall</p>
        <h2 class="verdict-level">${escapeHtml(res.level.name)}</h2>
        <p class="verdict-note">${escapeHtml(res.level.note)}: ${fmtHours(res.perDay)} a day across ${fmtInt(res.days)} days, with music on ${Math.round((100 * res.active) / res.days)}% of them.</p>
      </div>
      <div class="verdict-score"><strong>${res.score}</strong><small>/ 100</small></div>
    </div>
    <div class="hook-meter" role="img" aria-label="Score ${res.score} of 100">
      ${band}<i style="left:${res.score}%"></i>
    </div>
    <dl class="habit-stats signals">${res.items.map((i) => `
      <div class="habit-stat" title="${Math.round(i.f * 100)}% of the way from relaxed to intense">
        <dt>${escapeHtml(i.label)}</dt><dd>${escapeHtml(i.value)}</dd><small>${escapeHtml(i.note)}</small>
        <span class="signal"><span style="width:${Math.round(i.f * 100)}%"></span></span>
      </div>`).join("")}
    </dl>
    <p class="fine">The score averages these signals, each scaled from relaxed to intense. It reads patterns in your plays, not how you feel, so it's a mirror and not a diagnosis.</p>`;
}

function renderSongs(d0, d1) {
  const g = state.graph;
  const rows = g.repeat.songs
    .map((s) => ({ s, st: songStats(s, d0, d1) }))
    .filter((r) => r.st && r.st.plays >= 5)
    .sort((a, b) => b.st.score - a.st.score || b.st.peakWeek - a.st.peakWeek)
    .slice(0, 10);
  const list = $("#repeat-songs");
  if (!rows.length) { list.innerHTML = `<li class="muted">No song was played five times or more in this range.</li>`; return; }
  list.innerHTML = rows.map(({ s, st }, i) => {
    const lvl = levelOf(st.score);
    const bits = [`<em>${fmtInt(st.peakWeek)}</em> plays in a week (${dayLabel(st.peakWeekStart)})`];
    if (st.loop >= 3) bits.push(`<em>${st.loop}</em> in a row`);
    bits.push(`hooked for <em>${weeks(st.spellDays)}</em>`);
    if (st.drop != null) bits.push(st.drop >= 0.95 ? "then <em>stopped</em>" : st.drop >= 0.6 ? `then dropped <em>${Math.round(st.drop * 100)}%</em>` : "and kept it in rotation");
    else bits.push("still going");
    return `<li>
      <span class="rank">${i + 1}</span>
      <span class="swatch" style="background:${vibeColor(s.v)}"></span>
      <div class="song"><strong>${escapeHtml(s.n)}</strong><span>${escapeHtml(s.a)} · ${fmtInt(st.plays)} plays</span>
        <small>${bits.join(" · ")}</small></div>
      <svg class="song-spark" data-i="${i}" aria-hidden="true"></svg>
      <span class="chip lvl-${LEVELS.indexOf(lvl)}" title="Song score: busiest week, longest loop, and how much of its play came in one spell">${lvl.name} · ${st.score}</span>
    </li>`;
  }).join("");
  list.querySelectorAll(".song-spark").forEach((svg) => {
    const { s, st } = rows[+svg.dataset.i];
    spark(svg, st, vibeColor(s.v));
  });
}

// weekly plays across the song's life in the range, with the spell shaded
function spark(svgEl, st, color) {
  const w = svgEl.clientWidth || 160, h = svgEl.clientHeight || 34;
  const wk = [];
  for (let t = 0; t < st.daily.length; t += 7) wk.push(st.daily.slice(t, t + 7).reduce((a, b) => a + b, 0));
  const svg = d3.select(svgEl).attr("viewBox", `0 0 ${w} ${h}`);
  svg.selectAll("*").remove();
  const x = d3.scaleLinear([0, Math.max(1, wk.length - 1)], [1, w - 1]);
  const y = d3.scaleLinear([0, d3.max(wk) || 1], [h - 2, 3]);
  const a = (st.spellStart - st.first) / 7, b = (st.spellStart - st.first + st.spellDays) / 7;
  svg.append("rect").attr("x", x(a)).attr("width", Math.max(2, x(b) - x(a))).attr("y", 0).attr("height", h)
    .attr("fill", color).attr("opacity", 0.14).attr("rx", 3);
  svg.append("path").attr("fill", "none").attr("stroke", color).attr("stroke-width", 1.6)
    .attr("d", d3.line().x((_, i) => x(i)).y(y).curve(d3.curveMonotoneX)(wk));
  svg.on("mousemove", (e) => api.showTip(
    `<strong>${dayLabel(st.first)} – ${dayLabel(st.last)}</strong><span class="muted">${fmtInt(st.plays)} plays · busiest day ${fmtInt(st.peakDayPlays)} plays (${dayLabel(st.peakDay)})</span>`, e))
    .on("mouseleave", api.hideTip);
}

function renderReplays(d0, d1) {
  const g = state.graph;
  const [i0, i1] = api.rangeIdx();
  const r = replayBuckets(state.history.tracks, i0, i1);
  let plays = 0, repeats = 0;
  for (let d = d0; d < d1; d++) { plays += g.repeat.dayPlays[d]; repeats += g.repeat.dayRepeats[d]; }
  $("#repeat-stats").innerHTML = [
    ["Songs played", fmtInt(r.songs), `${fmtInt(r.plays)} plays`],
    ["Played once", `${Math.round((100 * r.once) / (r.songs || 1))}%`, `${fmtInt(r.once)} songs, never again`],
    ["Typical song", `${fmtInt(r.median)} plays`, "the median"],
    ["Your top 10 songs", `${Math.round((100 * r.top10) / (r.plays || 1))}%`, "of all plays"],
    ["Replayed within a week", `${Math.round((100 * repeats) / (plays || 1))}%`, "of plays"],
  ].map(([label, value, note]) => `<div class="habit-stat"><dt>${label}</dt><dd>${escapeHtml(value)}</dd><small>${escapeHtml(note)}</small></div>`).join("");

  // histogram: songs per play-count bucket
  const el = $("#repeat-hist");
  const w = el.clientWidth || 600, h = 220, pad = { l: 8, r: 8, t: 22, b: 40 };
  const svg = d3.select(el).attr("viewBox", `0 0 ${w} ${h}`).attr("height", h);
  svg.selectAll("*").remove();
  const x = d3.scaleBand(r.buckets.map((_, i) => i), [pad.l, w - pad.r]).padding(0.22);
  const y = d3.scaleLinear([0, d3.max(r.buckets, (b) => b.songs) || 1], [h - pad.b, pad.t]);
  const label = (b) => (b.hi === Infinity ? `${b.lo}+` : b.lo === b.hi ? `${b.lo}` : `${b.lo}–${b.hi}`);
  const bars = svg.append("g").selectAll("g").data(r.buckets).join("g");
  bars.append("rect").attr("x", (_, i) => x(i)).attr("width", x.bandwidth()).attr("y", (b) => y(b.songs))
    .attr("height", (b) => h - pad.b - y(b.songs)).attr("rx", 6)
    .attr("fill", (_, i) => d3.interpolateRgb("#35d0c0", "#ff3d7f")(i / (r.buckets.length - 1)))
    .on("mousemove", (e, b) => api.showTip(`<strong>${label(b)} plays</strong><span class="muted">${fmtInt(b.songs)} songs · ${Math.round((100 * b.plays) / (r.plays || 1))}% of your plays</span>`, e))
    .on("mouseleave", api.hideTip);
  bars.append("text").attr("class", "axis-label").attr("text-anchor", "middle").attr("x", (_, i) => x(i) + x.bandwidth() / 2)
    .attr("y", (b) => y(b.songs) - 6).text((b) => fmtInt(b.songs));
  bars.append("text").attr("class", "axis-label").attr("text-anchor", "middle").attr("x", (_, i) => x(i) + x.bandwidth() / 2)
    .attr("y", h - pad.b + 16).text((b) => label(b));
  bars.append("text").attr("class", "axis-label faint").attr("text-anchor", "middle").attr("x", (_, i) => x(i) + x.bandwidth() / 2)
    .attr("y", h - pad.b + 31).text((b) => `${Math.round((100 * b.plays) / (r.plays || 1))}% of plays`);

  // replay share by month
  const months = g.meta.months, first = new Date(`${g.habits.firstDay}T12:00:00`);
  const byMonth = new Map();
  for (let d = d0; d < d1; d++) {
    const date = new Date(first);
    date.setDate(date.getDate() + d);
    const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
    const m = byMonth.get(key) ?? byMonth.set(key, { plays: 0, repeats: 0 }).get(key);
    m.plays += g.repeat.dayPlays[d];
    m.repeats += g.repeat.dayRepeats[d];
  }
  const series = months.slice(i0, i1 + 1).map((k) => ({ k, v: byMonth.get(k)?.plays ? byMonth.get(k).repeats / byMonth.get(k).plays : null }));
  const lineEl = $("#repeat-line");
  const lw = lineEl.clientWidth || 600, lh = 180, lp = { l: 36, r: 10, t: 12, b: 24 };
  const ls = d3.select(lineEl).attr("viewBox", `0 0 ${lw} ${lh}`).attr("height", lh);
  ls.selectAll("*").remove();
  const lx = d3.scalePoint(series.map((s) => s.k), [lp.l, lw - lp.r]);
  const ly = d3.scaleLinear([0, 1], [lh - lp.b, lp.t]);
  ls.append("g").attr("class", "axis").attr("transform", `translate(${lp.l},0)`)
    .call(d3.axisLeft(ly).ticks(4).tickFormat(d3.format(".0%")).tickSize(-(lw - lp.l - lp.r))).call((s) => s.select(".domain").remove())
    .call((s) => s.selectAll("line").attr("opacity", 0.12));
  const years = series.filter((s) => s.k.endsWith("-01")).map((s) => s.k);
  ls.append("g").selectAll("text").data(years.length > 1 ? years : [series[0]?.k].filter(Boolean)).join("text")
    .attr("class", "axis-label").attr("x", (k) => lx(k)).attr("y", lh - 6).attr("text-anchor", "middle")
    .text((k) => (years.length > 1 ? k.slice(0, 4) : fmtMonth(k)));
  const line = d3.line().defined((s) => s.v != null).x((s) => lx(s.k)).y((s) => ly(s.v)).curve(d3.curveMonotoneX);
  const area = d3.area().defined((s) => s.v != null).x((s) => lx(s.k)).y0(lh - lp.b).y1((s) => ly(s.v)).curve(d3.curveMonotoneX);
  ls.append("path").attr("d", area(series)).attr("fill", "#ff3d7f").attr("opacity", 0.12);
  ls.append("path").attr("d", line(series)).attr("fill", "none").attr("stroke", "#ff3d7f").attr("stroke-width", 2);
  ls.append("g").selectAll("rect").data(series).join("rect")
    .attr("x", (s) => lx(s.k) - (lx.step() || lw) / 2).attr("width", lx.step() || lw).attr("y", lp.t).attr("height", lh - lp.t - lp.b)
    .attr("fill", "transparent")
    .on("mousemove", (e, s) => api.showTip(`<strong>${fmtMonth(s.k)}</strong><span class="muted">${s.v == null ? "nothing played" : `${Math.round(s.v * 100)}% replays`}</span>`, e))
    .on("mouseleave", api.hideTip);
}
