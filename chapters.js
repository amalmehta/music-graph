// Chapters: the periods of your life in music, where you were, and which songs stuck (and why).

import { bus, vibeColor, escapeHtml, fmtDate, fmtMonth, fmtHours, fmtInt, store, postJSON, toast, dense, norm } from "./util.js";

const $ = (s) => document.querySelector(s);
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const TRIP_COLOR = "#ffb03a";
const LIFELINES = 14;

let api, state, life, trackByKey;
let selected = null; // { type: "chapter" | "place" | "song", id }
const names = { chapter: store.get("chapter-names", {}), place: store.get("place-names", {}) };

const region = (() => {
  try {
    const d = new Intl.DisplayNames(["en"], { type: "region" });
    return (cc) => { try { return d.of(cc) ?? cc; } catch { return cc; } };
  } catch {
    return (cc) => cc;
  }
})();

// "2019–20", "2023", or "2019–2026" when the centuries differ
function years(a, b) {
  const y0 = a.slice(0, 4), y1 = b.slice(0, 4);
  return y0 === y1 ? y0 : y0.slice(0, 2) === y1.slice(0, 2) ? `${y0}–${y1.slice(2)}` : `${y0}–${y1}`;
}
const monthOf = (iso) => fmtMonth(iso.slice(0, 7));
const pct = (x) => `${Math.round(x * 100)}%`;
const isSample = () => state.graph.meta.sample;

// ---------- names (auto, or your own) ----------

export function placeName(id) {
  if (names.place[id]) return names.place[id];
  const p = life.places[id];
  if (!p) return "Somewhere";
  const where = region(p.country);
  return {
    trip: `${where} trip · ${monthOf(p.first)}`,
    home: `Home · ${where} · ${years(p.first, p.last)}`,
    work: `Work · ${where} · ${years(p.first, p.last)}`,
    place: `${where} · ${years(p.first, p.last)}`,
    roam: `On the go · ${where}`,
    country: where,
  }[p.kind] ?? where;
}

const moved = () => new Set(life.chapters.map((c) => life.places[c.places[0]?.[0]]?.country).filter(Boolean)).size > 1;

// short: without the years, for the timeline band that already shows them
export function chapterName(id, { short = false } = {}) {
  if (names.chapter[id]) return names.chapter[id];
  const c = life.chapters[id], months = state.graph.meta.months;
  const span = short ? "" : ` · ${years(months[c.i0], months[c.i1])}`;
  const top = c.places[0]?.[0];
  if (top != null && names.place[top]) return `${names.place[top]}${span}`;
  if (top != null && moved()) return `${region(life.places[top].country)}${span}`;
  const vibe = definingVibe(c);
  return vibe != null ? `${api.vibeName(vibe)}${span}` : `Chapter ${id + 1}${span}`;
}

// the vibe this chapter leaned into most, compared with the rest of your listening
function definingVibe(c) {
  const v = d3.greatest(c.vibes.filter(([, share]) => share >= 0.15), ([, , lift]) => lift);
  return v ? v[0] : c.vibes[0]?.[0];
}

function rename(kind, id, value) {
  const auto = (kind === "place" ? placeName : chapterName)(id);
  if (value && value.trim() && value.trim() !== auto) names[kind][id] = value.trim().slice(0, 48);
  else if (!value || !value.trim()) delete names[kind][id];
  store.set(`${kind}-names`, names[kind]);
  bus.emit("life-names");
}

// ---------- why a song stuck ----------

const placeKind = (id) => life.places[id]?.kind;

// One sentence per piece of evidence, for the song panel.
function whySentence([code, ...v]) {
  switch (code) {
    case "found": return v[2] >= 0
      ? `First played ${fmtDate(v[1])}, at ${placeName(v[2])} (chapter ${v[0] + 1}).`
      : `First played ${fmtDate(v[1])}, in chapter ${v[0] + 1}: ${chapterName(v[0])}.`;
    case "span": return `Still in your rotation ${v[0]} years after you found it.`;
    case "chapters": return `Played in ${v[0] === v[1] ? `all ${v[1]}` : `${v[0]} of your ${v[1]}`} chapters — it moved with you.`;
    case "comeback": return `Came back after ${gap(v[0])} away (${monthOf(v[1])})${v[2] > 1 ? `, and ${v[2] - 1} other long break${v[2] > 2 ? "s" : ""}` : ""}.`;
    case "repeat": return `On repeat: ${v[0]} plays on ${fmtDate(v[1])}.`;
    case "replay": return `You went back to hear it again ${fmtInt(v[0])} times.`;
    case "chosen": return `You picked it yourself ${pct(v[0])} of the time, not shuffle or autoplay.`;
    case "complete": return "You almost never skip it.";
    case "place": return placeKind(v[0]) === "trip"
      ? `The soundtrack of your ${placeName(v[0])} — ${pct(v[1])} of its plays.`
      : `${pct(v[1])} of its plays were at ${placeName(v[0])}.`;
    case "hour": return `Mostly a ${v[0]} song (${pct(v[1])} of plays).`;
    case "season": return `${/^[AEIOU]/.test(MONTH_NAMES[v[0]]) ? "An" : "A"} ${MONTH_NAMES[v[0]]} song, year after year (${pct(v[1])} of plays, trips aside).`;
    case "offline": return `Downloaded to take with you: ${pct(v[0])} of plays were offline.`;
    case "mobile": return `On the go: ${pct(v[0])} of plays were on your phone.`;
    default: return "";
  }
}

// A few words per piece of evidence, for lists. Strongest first.
const CHIP_ORDER = ["place", "repeat", "replay", "comeback", "chapters", "season", "chosen", "span", "hour", "offline", "mobile", "complete"];
function whyChip([code, ...v]) {
  switch (code) {
    case "place": return placeKind(v[0]) === "trip" ? `${placeName(v[0]).split(" · ")[0]}` : `${pct(v[1])} at ${placeName(v[0]).split(" · ")[0]}`;
    case "repeat": return `${v[0]}× in a day`;
    case "replay": return `replayed ${fmtInt(v[0])}×`;
    case "comeback": return `back after ${gap(v[0])}`;
    case "chapters": return `${v[0]} of ${v[1]} chapters`;
    case "season": return `every ${MONTH_NAMES[v[0]]}`;
    case "chosen": return `picked ${pct(v[0])}`;
    case "span": return `${Math.floor(v[0])}+ years`;
    case "hour": return v[0];
    case "offline": return "downloaded";
    case "mobile": return "on the go";
    case "complete": return "never skipped";
    default: return "";
  }
}
function chips(k, n = 3) {
  const why = life.songs[k]?.why ?? [];
  return why
    .filter(([c]) => c !== "found")
    .sort((a, b) => CHIP_ORDER.indexOf(a[0]) - CHIP_ORDER.indexOf(b[0]))
    .slice(0, n)
    .map((w) => `<span class="why-chip">${escapeHtml(whyChip(w))}</span>`).join("");
}
function gap(days) {
  return days >= 540 ? `${(days / 365).toFixed(days >= 3650 ? 0 : 1).replace(/\.0$/, "")} years` : `${Math.round(days / 30)} months`;
}

// For Now Playing: one line about where this song sits in your story, or null.
export function songStory(k) {
  if (!life) return null;
  const s = life.songs[k];
  if (!s) return null;
  for (const c of life.chapters) {
    if (c.anthems.slice(0, 3).some(([key]) => key === k)) return `An anthem of ${chapterName(c.id)}`;
  }
  const trip = life.places.find((p) => p.kind === "trip" && p.anthems.slice(0, 3).some(([key]) => key === k));
  if (trip) return `The soundtrack of your ${placeName(trip.id)}`;
  const rank = life.sticky.indexOf(k);
  if (rank >= 0 && rank < STUCK_TOP) return s.reach > 1 ? `One that stuck: ${s.reach} of ${life.chapters.length} chapters` : "One that stuck";
  return null;
}

// ---------- for the other views ----------

// The chapters, places and songs that stuck, or null when the data predates Chapters.
export const lifeData = () => life;

// The color of a chapter: the vibe it leaned into most.
export function chapterColor(id) {
  const v = definingVibe(life.chapters[id]);
  return v != null ? vibeColor(v) : "var(--faint)";
}

// A few words for each reason a song stuck, strongest first (Now Playing shows them).
export function songChips(k, n = 3) {
  return (life?.songs[k]?.why ?? [])
    .filter(([c]) => c !== "found")
    .sort((a, b) => CHIP_ORDER.indexOf(a[0]) - CHIP_ORDER.indexOf(b[0]))
    .slice(0, n)
    .map(whyChip);
}

// Network: artist id -> their songs that stuck (the top 50, as Now Playing counts them), best first.
const STUCK_TOP = 50;
let stuckArtists = null;
export function stuckByArtist() {
  if (!life) return new Map();
  if (stuckArtists) return stuckArtists;
  const idOf = new Map(state.history.artists.map((a) => [norm(a.n), a.id]));
  stuckArtists = new Map();
  for (const k of life.sticky.slice(0, STUCK_TOP)) {
    const t = trackByKey.get(k), id = t && idOf.get(norm(t.a));
    if (id == null) continue;
    (stuckArtists.get(id) ?? stuckArtists.set(id, []).get(id)).push(t);
  }
  return stuckArtists;
}

// ---------- data helpers ----------

// songs that stuck; with a date range set, the ones (stuck or anthems) you played most inside it
function stuckSongs() {
  if (!state.range) return life.sticky.map((k) => trackByKey.get(k)).filter(Boolean);
  const [i0, i1] = state.range;
  const inRange = (t) => {
    let n = 0;
    for (let i = 0; i < t.h.length; i += 2) if (t.h[i] >= i0 && t.h[i] <= i1) n += t.h[i + 1];
    return n;
  };
  const rank = new Map(life.sticky.map((k, i) => [k, i]));
  return Object.keys(life.songs)
    .map((k) => trackByKey.get(k))
    .filter(Boolean)
    .map((t) => ({ t, n: inRange(t) }))
    .filter((d) => d.n >= 3)
    .sort((a, b) => b.n * (rank.has(b.t.k) ? 1.5 : 1) - a.n * (rank.has(a.t.k) ? 1.5 : 1))
    .map((d) => d.t);
}

function chapterInRange(c) {
  const [i0, i1] = api.rangeIdx();
  return c.i1 >= i0 && c.i0 <= i1;
}

async function play(keys, message) {
  const uris = keys.map((k) => trackByKey.get(k)?.u?.[0]).filter(Boolean);
  if (!uris.length) return;
  try {
    await postJSON("/api/play", { uris });
    toast(message);
  } catch (e) {
    toast(e.message === "Failed to fetch" ? "Can't reach the local server. Start it with python3 server.py" : e.message, { error: true });
  }
}

// ---------- lifecycle ----------

export function init(a) {
  api = a;
  state = a.state;
  life = state.graph.life ?? null;
  trackByKey = new Map(state.history.tracks.map((t) => [t.k, t]));
  if (!life) return;
  bus.on("range", () => state.view === "chapters" && render());
  bus.on("life-names", () => { if (state.view === "chapters") render(); });
  bus.on("vibe-names", () => { if (state.view === "chapters") render(); });
  let width = 0;
  new ResizeObserver(() => {
    const w = $("#life-svg").clientWidth;
    if (state.view === "chapters" && Math.abs(w - width) > 2) {
      width = w;
      drawTimeline();
    }
  }).observe($("#view-chapters"));
}

export function show() {
  render();
}

function render() {
  if (!life) {
    $("#life-panel").innerHTML = `<h2>Chapters</h2><p class="sub">Rebuild your graph to see chapters: run <code>build_data.py</code> again, or re-import your export from ⚙.</p>`;
    return;
  }
  drawTimeline();
  panel();
}

function select(type, id) {
  selected = type ? { type, id } : null;
  render();
}

// ---------- the timeline: chapters, places, and the lifelines of songs that stuck ----------

function drawTimeline() {
  const el = $("#life-svg");
  const w = el.clientWidth || 900;
  if (w < 200) return;
  const g = state.graph, months = g.meta.months, M = months.length;
  const [r0, r1] = api.rangeIdx();
  const labelW = Math.min(230, Math.max(84, w * 0.26));
  const x = d3.scaleLinear([0, M], [labelW, w - 16]);
  const fixed = life.places.filter((p) => ["home", "work", "place", "country"].includes(p.kind)).sort((a, b) => a.first.localeCompare(b.first));
  const trips = life.places.filter((p) => p.kind === "trip");
  const songs = stuckSongs().slice(0, LIFELINES);

  const top = 24, chapterH = 46, placeRow = 16, songRow = 24;
  const yChapters = top + 8;
  const yPlaces = yChapters + chapterH + 26;
  const yTrips = yPlaces + fixed.length * placeRow + (fixed.length ? 6 : 0);
  const ySongs = yTrips + (trips.length ? 34 : 4) + 26;
  const h = ySongs + Math.max(1, songs.length) * songRow + 18;

  const svg = d3.select(el).attr("viewBox", `0 0 ${w} ${h}`).attr("height", h);
  svg.selectAll("*").remove();
  const sel = selected;

  // years
  const yearStep = Math.ceil(34 / Math.max(1, x(12) - x(0)));   // every year if there's room, else every other one
  const yearTicks = months.map((m, i) => [m, i]).filter(([m]) => m.endsWith("-01") && +m.slice(0, 4) % yearStep === 0);
  svg.append("g").selectAll("line").data(yearTicks).join("line")
    .attr("class", "life-grid").attr("x1", ([, i]) => x(i)).attr("x2", ([, i]) => x(i)).attr("y1", top - 6).attr("y2", h - 10);
  svg.append("g").selectAll("text").data(yearTicks).join("text")
    .attr("class", "axis-label").attr("x", ([, i]) => x(i) + 3).attr("y", top - 10).text(([m]) => m.slice(0, 4));

  // chapter borders run through every lane
  svg.append("g").selectAll("line").data(life.chapters.slice(1)).join("line")
    .attr("class", "life-border").attr("x1", (c) => x(c.i0)).attr("x2", (c) => x(c.i0)).attr("y1", yChapters).attr("y2", h - 10);

  // lane labels
  const lane = (y, text) => svg.append("text").attr("class", "life-lane").attr("x", 0).attr("y", y).text(text);
  lane(yChapters + chapterH / 2 + 4, "Chapters");
  if (fixed.length || trips.length) lane(yPlaces - 10, "Where you were");
  lane(ySongs - 10, state.range ? "Mattered in this period" : "Songs that stuck");

  // chapters
  const defs = svg.append("defs");
  const cg = svg.append("g").selectAll("g").data(life.chapters).join("g")
    .attr("class", (c) => `life-chapter${sel?.type === "chapter" && sel.id === c.id ? " on" : ""}${chapterInRange(c) ? "" : " faded"}`)
    .on("click", (_, c) => select("chapter", c.id))
    .on("mousemove", (e, c) => api.showTip(`<strong>${escapeHtml(chapterName(c.id))}</strong><span class="muted">${fmtMonth(months[c.i0])} – ${fmtMonth(months[c.i1])} · ${fmtHours(c.minutes)}</span>`, e))
    .on("mouseleave", api.hideTip);
  cg.each(function (c) {
    const id = `chap-grad-${c.id}`;
    const grad = defs.append("linearGradient").attr("id", id);
    const vibes = c.vibes.slice(0, 3);
    vibes.forEach(([v], i) => grad.append("stop").attr("offset", vibes.length > 1 ? i / (vibes.length - 1) : 0).attr("stop-color", vibeColor(v)));
    const x0 = x(c.i0) + 2, x1 = x(c.i1 + 1) - 2;
    const node = d3.select(this);
    node.append("rect").attr("x", x0).attr("y", yChapters).attr("width", Math.max(4, x1 - x0)).attr("height", chapterH).attr("rx", 12)
      .attr("fill", `url(#${id})`).attr("class", "life-chapter-fill");
    node.append("rect").attr("x", x0).attr("y", yChapters).attr("width", Math.max(4, x1 - x0)).attr("height", chapterH).attr("rx", 12)
      .attr("class", "life-chapter-edge");
    const clip = `chap-clip-${c.id}`;
    defs.append("clipPath").attr("id", clip).append("rect").attr("x", x0 + 10).attr("y", yChapters).attr("width", Math.max(0, x1 - x0 - 20)).attr("height", chapterH);
    const text = node.append("text").attr("class", "life-chapter-label").attr("clip-path", `url(#${clip})`).attr("x", x0 + 12).attr("y", yChapters + 19);
    text.append("tspan").attr("class", "num").text(`${c.id + 1}  `);
    text.append("tspan").text(chapterName(c.id, { short: true }));
    node.append("text").attr("class", "life-chapter-sub").attr("clip-path", `url(#${clip})`).attr("x", x0 + 12).attr("y", yChapters + 36)
      .text(`${years(months[c.i0], months[c.i1])} · ${fmtHours(c.minutes)}`);
  });

  // places: one row each, brighter in the months more of your listening happened there
  const totals = g.totals.minutes;
  fixed.forEach((p, row) => {
    const y = yPlaces + row * placeRow;
    const series = dense(p.monthly, M);
    const on = sel?.type === "place" && sel.id === p.id;
    const rowG = svg.append("g").attr("class", `life-place${on ? " on" : ""}`).on("click", () => select("place", p.id));
    rowG.append("text").attr("class", "life-row-label").attr("x", labelW - 10).attr("y", y + 10).attr("text-anchor", "end")
      .text(placeName(p.id)).call(fit, labelW - 14);
    rowG.append("g").selectAll("rect").data(series.map((v, i) => ({ v, i })).filter((d) => d.v > 0)).join("rect")
      .attr("x", (d) => x(d.i) + 0.5).attr("y", y + 2).attr("width", Math.max(1, x(1) - x(0) - 1)).attr("height", placeRow - 5).attr("rx", 2)
      .attr("class", "life-place-cell").attr("opacity", (d) => 0.15 + 0.85 * Math.min(1, d.v / (totals[d.i] || 1)))
      .on("mousemove", (e, d) => api.showTip(`<strong>${escapeHtml(placeName(p.id))}</strong><span class="muted">${fmtMonth(months[d.i])} · ${fmtHours(d.v)} (${pct(d.v / (totals[d.i] || 1))} of that month)</span>`, e))
      .on("mouseleave", api.hideTip);
  });
  if (trips.length) {
    const tg = svg.append("g");
    tg.append("text").attr("class", "life-row-label").attr("x", labelW - 10).attr("y", yTrips + 16).attr("text-anchor", "end").text("Trips");
    const pin = tg.selectAll("g").data(trips).join("g")
      .attr("class", (p) => `life-trip${sel?.type === "place" && sel.id === p.id ? " on" : ""}`)
      .attr("transform", (p) => `translate(${x(months.indexOf(p.first.slice(0, 7)) + 0.5)}, ${yTrips + 12})`)
      .on("click", (_, p) => select("place", p.id))
      .on("mousemove", (e, p) => api.showTip(`<strong>${escapeHtml(placeName(p.id))}</strong><span class="muted">${fmtDate(p.first)} – ${fmtDate(p.last)} · ${fmtInt(p.plays)} plays</span>`, e))
      .on("mouseleave", api.hideTip);
    pin.append("circle").attr("r", 9).attr("fill", TRIP_COLOR);
    pin.append("text").attr("class", "life-trip-code").attr("text-anchor", "middle").attr("dy", 3.5).text((p) => p.country);
  }

  // lifelines: one row per song, a dot for every month you played it
  const series = songs.map((t) => ({ t, h: dense(t.h, M) }));
  const maxMonth = d3.max(series, (s) => d3.max(s.h)) || 1;
  const radius = d3.scaleSqrt([0, maxMonth], [0, Math.min(8, songRow / 2 - 2)]);
  series.forEach(({ t, h: hs }, row) => {
    const y = ySongs + row * songRow + songRow / 2;
    const on = sel?.type === "song" && sel.id === t.k;
    const rowG = svg.append("g").attr("class", `life-song${on ? " on" : ""}`).on("click", () => select("song", t.k));
    rowG.append("rect").attr("class", "life-song-hit").attr("x", 0).attr("y", y - songRow / 2).attr("width", w).attr("height", songRow);
    rowG.append("text").attr("class", "life-row-label").attr("x", labelW - 10).attr("y", y + 4).attr("text-anchor", "end")
      .text(t.n).call(fit, labelW - 14);
    const color = vibeColor(t.v);
    const first = hs.findIndex((v) => v > 0), last = hs.length - 1 - [...hs].reverse().findIndex((v) => v > 0);
    rowG.append("line").attr("class", "life-thread").attr("x1", x(first + 0.5)).attr("x2", x(last + 0.5)).attr("y1", y).attr("y2", y).attr("stroke", color);
    rowG.append("g").selectAll("circle").data(hs.map((v, i) => ({ v, i })).filter((d) => d.v > 0)).join("circle")
      .attr("cx", (d) => x(d.i + 0.5)).attr("cy", y).attr("r", (d) => Math.max(1.6, radius(d.v)))
      .attr("fill", color).attr("class", "life-dot")
      .on("mousemove", (e, d) => api.showTip(`<strong>${escapeHtml(t.n)}</strong><span class="muted">${escapeHtml(t.a)} · ${fmtMonth(months[d.i])} · ${plays(d.v)}</span>`, e))
      .on("mouseleave", api.hideTip);
  });
  if (!songs.length) {
    svg.append("text").attr("class", "axis-label").attr("x", labelW).attr("y", ySongs + 14)
      .text(state.range ? "Nothing you played much in this period." : "Not enough history yet to tell which songs stuck.");
  }

  // dim everything outside the selected date range
  if (state.range) {
    const mask = svg.append("g").attr("class", "life-mask").attr("pointer-events", "none");
    if (r0 > 0) mask.append("rect").attr("x", x(0)).attr("y", top - 6).attr("width", x(r0) - x(0)).attr("height", h - top);
    if (r1 < M - 1) mask.append("rect").attr("x", x(r1 + 1)).attr("y", top - 6).attr("width", x(M) - x(r1 + 1)).attr("height", h - top);
  }
}

const plays = (n) => `${fmtInt(n)} play${n === 1 ? "" : "s"}`;
// shorten an SVG label until it fits, ending it with an ellipsis
function fit(sel, max) {
  sel.each(function () {
    const full = this.textContent;
    let n = full.length;
    while (n > 1 && this.getComputedTextLength() > max) this.textContent = `${full.slice(0, --n).trimEnd()}…`;
    if (n < full.length) d3.select(this).append("title").text(full);
  });
}

// ---------- side panel ----------

function panel() {
  if (selected?.type === "chapter") return panelChapter(selected.id);
  if (selected?.type === "place") return panelPlace(selected.id);
  if (selected?.type === "song") return panelSong(selected.id);
  panelOverview();
}

function songList(keys, counts) {
  return `<ol class="life-list">${keys.map((k, i) => {
    const t = trackByKey.get(k);
    if (!t) return "";
    return `<li><button data-song="${escapeHtml(k)}">
      <span class="swatch" style="background:${vibeColor(t.v)}"></span>
      <span class="life-list-main"><strong>${escapeHtml(t.n)}</strong> <span class="muted">· ${escapeHtml(t.a)}</span>
      <span class="why-chips">${chips(k)}</span></span>
      <span class="life-list-n">${counts ? plays(counts[i]) : plays(t.p)}</span>
    </button></li>`;
  }).join("")}</ol>`;
}

function bindPanel(p) {
  p.querySelectorAll("[data-song]").forEach((b) => b.addEventListener("click", () => select("song", b.dataset.song)));
  p.querySelectorAll("[data-chapter]").forEach((b) => b.addEventListener("click", () => select("chapter", +b.dataset.chapter)));
  p.querySelectorAll("[data-place]").forEach((b) => b.addEventListener("click", () => select("place", +b.dataset.place)));
  p.querySelector("#life-back")?.addEventListener("click", () => select(null));
  p.querySelector(".rename-btn")?.addEventListener("click", (e) => startRename(e.currentTarget));
}

function startRename(btn) {
  const { kind, id } = btn.dataset;
  const h2 = btn.closest("h2");
  const current = (kind === "place" ? placeName : chapterName)(+id);
  h2.innerHTML = `<input class="rename-input" type="text" maxlength="48" value="${escapeHtml(current)}" aria-label="New name">`;
  const input = h2.querySelector("input");
  input.focus();
  input.select();
  let done = false;
  const finish = (commit) => {
    if (done) return;
    done = true;
    if (commit) rename(kind, +id, input.value);
    else render();
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") finish(true);
    if (e.key === "Escape") finish(false);
  });
  input.addEventListener("blur", () => finish(true));
}

const renameBtn = (kind, id) => `<button class="rename-btn" data-kind="${kind}" data-id="${id}" title="Rename" aria-label="Rename">✎</button>`;

function panelOverview() {
  const months = state.graph.meta.months;
  const songs = stuckSongs().slice(0, 8);
  const fixed = life.places.filter((p) => ["home", "work", "place", "country"].includes(p.kind));
  const trips = life.places.filter((p) => p.kind === "trip");
  const span = years(months[0], months[months.length - 1]);
  const el = $("#life-panel");
  el.innerHTML = `
    <h2>Your chapters</h2>
    <p class="sub">${life.chapters.length} chapter${life.chapters.length === 1 ? "" : "s"} across ${span}, split where ${life.hasPlaces ? "your place or " : ""}your music changed.
      ${life.hasPlaces ? `${fixed.length} place${fixed.length === 1 ? "" : "s"} you kept coming back to${trips.length ? `, ${trips.length} trip${trips.length === 1 ? "" : "s"}` : ""}.` : "This export has no location data, so chapters follow your taste alone."}</p>
    <h4>${state.range ? "Songs that mattered in this period" : "Songs that stuck"}</h4>
    ${songs.length ? songList(songs.map((t) => t.k)) : `<p class="sub">None yet.</p>`}
    <h4>Chapters</h4>
    <div class="vibe-legend">${life.chapters.map((c) => `
      <button data-chapter="${c.id}" class="${chapterInRange(c) ? "" : "faded"}">
        <span class="swatch" style="background:${vibeColor(definingVibe(c))}"></span>
        <span><strong>${c.id + 1}. ${escapeHtml(chapterName(c.id))}</strong>
        <small>${fmtMonth(months[c.i0])} – ${fmtMonth(months[c.i1])} · ${fmtHours(c.minutes)}${c.anthems[0] ? ` · “${escapeHtml(trackByKey.get(c.anthems[0][0])?.n ?? "")}”` : ""}</small></span>
      </button>`).join("")}</div>
    ${life.places.length ? `<h4>Places</h4>
    <ul class="mini-list">${life.places.map((p) => `<li><button data-place="${p.id}">${p.kind === "trip" ? "✈ " : ""}${escapeHtml(placeName(p.id))}</button><span>${fmtHours(p.minutes)}</span></li>`).join("")}</ul>
    <p class="note">Places come from the networks your plays came from, never looked up anywhere. Rename them to what they were.</p>` : ""}`;
  bindPanel(el);
}

function panelChapter(id) {
  const c = life.chapters[id], months = state.graph.meta.months;
  const el = $("#life-panel");
  el.innerHTML = `
    <h2><span>${escapeHtml(chapterName(id))}</span>${renameBtn("chapter", id)}</h2>
    <p class="sub">Chapter ${id + 1} of ${life.chapters.length} · ${fmtMonth(months[c.i0])} – ${fmtMonth(months[c.i1])}</p>
    <p class="sub">${fmtHours(c.minutes)} · ${fmtInt(c.plays)} plays · ${fmtInt(c.found)} songs heard for the first time</p>
    ${c.places.length ? `<h4>Where</h4><ul class="mini-list">${c.places.map(([pid, share]) => `<li><button data-place="${pid}">${escapeHtml(placeName(pid))}</button><span>${pct(share)}</span></li>`).join("")}</ul>` : ""}
    ${c.trips.length ? `<h4>Trips</h4><ul class="mini-list">${c.trips.map((pid) => `<li><button data-place="${pid}">✈ ${escapeHtml(placeName(pid))}</button><span>${fmtInt(life.places[pid].plays)} plays</span></li>`).join("")}</ul>` : ""}
    <h4>What it sounded like</h4>
    <ul class="mini-list">${c.vibes.map(([v, share, lift]) => `<li><span><span class="swatch" style="background:${vibeColor(v)}"></span>${escapeHtml(api.vibeName(v))}</span><span>${pct(share)}${lift >= 1.15 ? ` · ${lift.toFixed(1)}× usual` : lift <= 0.85 ? ` · ${lift.toFixed(1)}× usual` : ""}</span></li>`).join("")}</ul>
    <h4>Anthems</h4>
    <p class="sub small">Played a lot in this chapter, and mostly in this chapter.</p>
    ${c.anthems.length ? songList(c.anthems.map(([k]) => k), c.anthems.map(([, n]) => n)) : `<p class="sub">No song stood out.</p>`}
    <div class="panel-actions">
      <button class="primary-btn" id="life-play" ${isSample() || !c.anthems.length ? "disabled" : ""}>▶ Play the anthems</button>
      <button class="ghost-btn" id="life-back">All chapters</button>
    </div>`;
  bindPanel(el);
  $("#life-play").addEventListener("click", () => play(c.anthems.map(([k]) => k), `Playing ${chapterName(id)}`));
}

const KIND_NOTE = {
  home: "Guessed to be home: where most of your listening happened at the time.",
  work: "Guessed to be work: mostly weekday daytime listening.",
  place: "A network you kept coming back to.",
  roam: "Everything in this country that wasn't at one of your regular places — mobile data, cafés, other people's wifi.",
  country: "Your plays here, from the country Spotify recorded.",
  trip: "A short stay in another country.",
};

function panelPlace(id) {
  const p = life.places[id];
  const el = $("#life-panel");
  el.innerHTML = `
    <h2><span>${p.kind === "trip" ? "✈ " : ""}${escapeHtml(placeName(id))}</span>${renameBtn("place", id)}</h2>
    <p class="sub">${escapeHtml(region(p.country))} · ${fmtDate(p.first)} – ${fmtDate(p.last)}</p>
    <p class="sub">${fmtHours(p.minutes)} · ${fmtInt(p.plays)} plays on ${fmtInt(p.days)} days</p>
    <p class="note">${KIND_NOTE[p.kind] ?? ""}</p>
    <h4>When you listened here</h4><svg class="panel-chart" id="life-hours"></svg>
    <h4>${p.kind === "trip" ? "Its soundtrack" : "Its anthems"}</h4>
    ${p.anthems.length ? songList(p.anthems.map(([k]) => k), p.anthems.map(([, n]) => n)) : `<p class="sub">No song stood out.</p>`}
    <div class="panel-actions">
      <button class="primary-btn" id="life-play" ${isSample() || !p.anthems.length ? "disabled" : ""}>▶ Play these</button>
      <button class="ghost-btn" id="life-back">All chapters</button>
    </div>`;
  bindPanel(el);
  hourBars($("#life-hours"), p.hours, p.kind === "trip" ? TRIP_COLOR : "var(--accent)");
  $("#life-play").addEventListener("click", () => play(p.anthems.map(([k]) => k), `Playing ${placeName(id)}`));
}

function panelSong(k) {
  const t = trackByKey.get(k), s = life.songs[k];
  const el = $("#life-panel");
  if (!t || !s) return select(null);
  const rank = life.sticky.indexOf(k);
  el.innerHTML = `
    <h2>${escapeHtml(t.n)}</h2>
    <p class="sub"><span class="swatch" style="background:${vibeColor(t.v)}"></span>${escapeHtml(t.a)} · ${escapeHtml(t.v >= 0 ? api.vibeName(t.v) : "Unsorted")}</p>
    <p class="sub">${plays(t.p)} · ${fmtHours(t.m)} · ${fmtDate(t.f)} – ${fmtDate(t.l)}${rank >= 0 ? ` · #${rank + 1} of the songs that stuck` : ""}</p>
    <h4>Every month you played it</h4><svg class="panel-chart" id="life-song-chart"></svg>
    <h4>Why it ${rank >= 0 ? "stuck" : "mattered"}</h4>
    <ul class="why-list">${s.why.map((w) => `<li>${escapeHtml(whySentence(w))}</li>`).join("")}</ul>
    <h4>Across your chapters</h4>
    <ul class="mini-list">${s.ch.map(([c, n]) => `<li><button data-chapter="${c}">${c + 1}. ${escapeHtml(chapterName(c))}</button><span>${plays(n)}</span></li>`).join("")}</ul>
    ${s.pl.length ? `<h4>Where you played it</h4><ul class="mini-list">${s.pl.map(([pid, n]) => `<li><button data-place="${pid}">${escapeHtml(placeName(pid))}</button><span>${plays(n)}</span></li>`).join("")}</ul>` : ""}
    <div class="panel-actions">
      <button class="primary-btn" id="life-play" ${isSample() ? "disabled" : ""}>▶ Play it</button>
      <button class="ghost-btn" id="life-back">All chapters</button>
    </div>
    ${isSample() ? `<p class="note">These are fictional sample songs, so Play is off.</p>` : ""}`;
  bindPanel(el);
  songChart($("#life-song-chart"), dense(t.h, state.history.months.length), vibeColor(t.v));
  $("#life-play").addEventListener("click", () => play([k], `Playing ${t.n}`));
}

// monthly plays as bars (square-root scale, so quiet months still show), chapter borders dashed
function songChart(svgEl, values, color) {
  const svg = d3.select(svgEl), w = svgEl.clientWidth || 280, h = svgEl.clientHeight || 70;
  svg.attr("viewBox", `0 0 ${w} ${h}`).selectAll("*").remove();
  const x = d3.scaleLinear([0, values.length], [0, w]);
  const y = d3.scaleSqrt([0, d3.max(values) || 1], [h - 2, 4]);
  svg.append("g").selectAll("line").data(life.chapters.slice(1)).join("line")
    .attr("class", "life-border").attr("x1", (c) => x(c.i0)).attr("x2", (c) => x(c.i0)).attr("y1", 0).attr("y2", h);
  svg.append("g").selectAll("rect").data(values.map((v, i) => ({ v, i })).filter((d) => d.v > 0)).join("rect")
    .attr("x", (d) => x(d.i)).attr("width", Math.max(1, x(1) - x(0) - 0.5)).attr("y", (d) => y(d.v)).attr("height", (d) => h - 2 - y(d.v))
    .attr("fill", color).attr("rx", 1);
}

function hourBars(svgEl, values, color) {
  const svg = d3.select(svgEl), w = svgEl.clientWidth || 280, h = svgEl.clientHeight || 70;
  svg.attr("viewBox", `0 0 ${w} ${h}`).selectAll("*").remove();
  const x = d3.scaleBand(d3.range(24), [0, w]).padding(0.18);
  const y = d3.scaleLinear([0, d3.max(values) || 1], [h - 14, 2]);
  svg.selectAll("rect").data(values).join("rect")
    .attr("x", (_, i) => x(i)).attr("width", x.bandwidth()).attr("y", y).attr("height", (d) => h - 14 - y(d))
    .attr("rx", 2).style("fill", color);
  svg.selectAll("text").data([0, 6, 12, 18]).join("text")
    .attr("x", (d) => x(d)).attr("y", h - 2).attr("font-size", 10).attr("fill", "currentColor").attr("opacity", 0.55)
    .text((d) => ["12a", "6a", "12p", "6p"][d / 6]);
}
