#!/usr/bin/env python3
"""Turn a Spotify streaming history export into the JSON files the web app reads.

    .venv/bin/python build_data.py            # reads data/raw/ (your export)
    .venv/bin/python build_data.py --sample   # reads data/sample/ (fake data)

Writes data/graph_data.json (views + vibes) and data/history_index.json
(per-track / per-artist history for Now Playing and recommendations).
"""
import argparse
import ipaddress
import json
import math
import os
import re
import sys
import unicodedata
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import networkx as nx
import numpy as np

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

MIN_MS = 30_000                      # Spotify counts a stream after 30s
SESSION_GAP = timedelta(minutes=30)  # a longer pause starts a new session
TOP_ARTISTS = 300                    # artists placed on the vibes map / network
MAX_SESSION_ARTISTS = 50             # ignore pairs from huge all-day shuffle sessions
MAX_VIBES = 10
EDGES_PER_NODE = 6
REPEAT_WINDOW = timedelta(days=7)    # On repeat: a play is a replay if the song was played in the week before
LATE_HOURS = range(0, 4)             # On repeat: "late night" is midnight to 4am
REPEAT_SONGS = 300                   # On repeat: songs kept, ranked by their busiest week

TIME_BUCKETS = [  # (label, hours)
    ("late night", range(0, 5)),
    ("early morning", range(5, 9)),
    ("morning", range(9, 12)),
    ("afternoon", range(12, 17)),
    ("evening", range(17, 21)),
    ("night", range(21, 24)),
]


def local_tz():
    """This Mac's IANA time zone (DST-aware), falling back to the current offset."""
    if os.environ.get("TZ"):
        try:
            return ZoneInfo(os.environ["TZ"])
        except Exception:
            pass
    try:
        return ZoneInfo(os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1])
    except Exception:
        return datetime.now().astimezone().tzinfo


@lru_cache(maxsize=None)
def norm(s):
    """Loose matching key. Mirrored exactly by normKey() in util.js."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    s = re.sub(r"\s*[(\[].*?[)\]]", "", s)   # (feat. X), [Remastered]
    s = re.sub(r"\s+-\s+.*$", "", s)         # " - Remastered 2011"
    s = "".join(c if unicodedata.category(c)[0] in "LN" or unicodedata.category(c) == "Mc" else " " for c in s)
    return " ".join(s.split())


def track_key(track, artist):
    return norm(track) + "|" + norm(artist)


@dataclass(slots=True)
class Play:
    end: datetime
    ms: int
    track: str
    artist: str
    album: str
    uri: str | None
    reason_end: str | None
    skipped: bool
    country: str | None = None    # conn_country, e.g. "GB"
    ip: str | None = None         # only ever reduced to a network, never written out
    platform: str = ""
    reason_start: str | None = None
    offline: bool = False


def is_history_file(name):
    return name.startswith("Streaming_History_Audio") or re.match(r"StreamingHistory(_music_)?\d+\.json$", name)


def iter_rows(src: Path):
    paths = [src] if src.is_file() else sorted(src.rglob("*"))
    for p in paths:
        if p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                for name in sorted(z.namelist()):
                    if name.endswith(".json") and is_history_file(Path(name).name):
                        yield from json.loads(z.read(name))
        elif p.suffix.lower() == ".json" and is_history_file(p.name):
            yield from json.loads(p.read_text("utf-8"))


def display_path(p):
    """Shorten a path for messages, which end up on screen and in the import log."""
    try:
        return "~/" + str(Path(p).relative_to(Path.home()))
    except ValueError:
        return str(p)


def parse_row(r):
    if "ts" in r:  # Extended streaming history
        if r.get("episode_name") or r.get("spotify_episode_uri") or r.get("audiobook_title") or r.get("audiobook_uri"):
            return None
        track, artist = r.get("master_metadata_track_name"), r.get("master_metadata_album_artist_name")
        if not track or not artist:
            return None
        country = r.get("conn_country")
        return Play(
            datetime.fromisoformat(r["ts"].replace("Z", "+00:00")), int(r.get("ms_played") or 0),
            track, artist, r.get("master_metadata_album_album_name") or "", r.get("spotify_track_uri"),
            r.get("reason_end"), bool(r.get("skipped")),
            country if country and country != "ZZ" else None, r.get("ip_addr") or r.get("ip_addr_decrypted"),
            r.get("platform") or "", r.get("reason_start"), bool(r.get("offline")),
        )
    if "endTime" in r:  # Account data (last year only, no URIs)
        track, artist = r.get("trackName"), r.get("artistName")
        if not track or not artist or artist == "Unknown Artist":
            return None
        end = datetime.strptime(r["endTime"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        return Play(end, int(r.get("msPlayed") or 0), track, artist, "", None, None, False)
    return None


def load_plays(src):
    seen, plays = set(), []
    for r in iter_rows(src):
        p = parse_row(r)
        if p is None:
            continue
        ident = (p.end, p.ms, p.uri or p.track)  # the zip and its unzipped folder may both be present
        if ident not in seen:
            seen.add(ident)
            plays.append(p)
    plays.sort(key=lambda p: p.end)
    return plays


class Months:
    def __init__(self, first, last):
        self.y0, self.m0 = first.year, first.month
        self.count = self.index(last) + 1

    def index(self, dt):
        return (dt.year - self.y0) * 12 + dt.month - self.m0

    def labels(self):
        return [f"{self.y0 + (self.m0 - 1 + i) // 12}-{(self.m0 - 1 + i) % 12 + 1:02d}" for i in range(self.count)]


def dominant_name(counter):
    return counter.most_common(1)[0][0]


def layout(G, members, n):
    """2D positions in [0, 1]: vibes spread apart by how linked they are, artists spread within their vibe."""
    V = len(members)
    if n == 0:
        return np.zeros((0, 2))
    vibe_of = {i: v for v, mem in enumerate(members) for i in mem}
    VG = nx.Graph()
    VG.add_nodes_from(range(V))
    for i, j, d in G.edges(data=True):
        a, b = vibe_of[i], vibe_of[j]
        if a != b:
            VG.add_edge(a, b, weight=VG.get_edge_data(a, b, {"weight": 0})["weight"] + d["weight"])
    base = max((d["weight"] for _, _, d in VG.edges(data=True)), default=1.0) * 0.05
    for a in range(V):
        for b in range(a + 1, V):  # keeps unconnected vibes on the same canvas instead of flung to the edges
            VG.add_edge(a, b, weight=VG.get_edge_data(a, b, {"weight": 0})["weight"] + base)
    if V == 1:
        centers = np.zeros((1, 2))
    else:
        cpos = nx.spring_layout(VG, weight="weight", seed=42, k=2.6 / math.sqrt(V), iterations=200)
        centers = np.array([cpos[v] for v in range(V)])
    gaps = [np.linalg.norm(centers[a] - centers[b]) for a in range(V) for b in range(a + 1, V)]
    spacing = min(gaps) if gaps else 1.0
    biggest = max(len(m) for m in members)

    xy = np.zeros((n, 2))
    for v, mem in enumerate(members):
        radius = 0.38 * spacing * math.sqrt(len(mem) / biggest) if V > 1 else 1.0   # smaller islands = wider water between them
        sub = G.subgraph(mem)
        local = nx.spring_layout(sub, weight="weight", seed=42, iterations=200) if len(mem) > 1 else {mem[0]: np.zeros(2)}
        pts = np.array([local[i] for i in mem], dtype=float)
        pts -= pts.mean(axis=0)
        scale = np.percentile(np.linalg.norm(pts, axis=1), 90) if len(mem) > 2 else 1.0
        pts = np.clip(pts / max(scale, 1e-9), -1.3, 1.3)
        for i, pt in zip(mem, pts):
            xy[i] = centers[v] + pt * radius
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    span = max(hi - lo)
    return (xy - lo) / max(span, 1e-9) + (1 - (hi - lo) / max(span, 1e-9)) / 2


def network_layout(G, n):
    """Force layout of the co-listening graph, precomputed so the page doesn't have to run physics."""
    if n == 0:
        return np.zeros((0, 2))
    pos = nx.spring_layout(G, weight="weight", seed=42, iterations=250, k=6.5 / math.sqrt(max(n, 2)))
    xy = np.array([pos[i] for i in range(n)])
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    span = max(hi - lo)
    return (xy - lo) / max(span, 1e-9) + (1 - (hi - lo) / max(span, 1e-9)) / 2


# ---- Chapters, places and the songs that stuck ----

TRIP_DAYS = 45            # a shorter stay in another country is a trip
PLACE_MIN_DAYS = 8        # an IP network you came back to on this many days is a place
PLACE_MIN_PLAYS = 30
MAX_PLACES = 12
MIN_CHAPTER_MONTHS = 4
MAX_CHAPTERS = 9
CHAPTER_PENALTY = 8       # an extra chapter has to explain this many months' worth of ordinary month-to-month wobble
COMEBACK_DAYS = 180       # a song played again after this long away has come back
STICKY_KEEP = 150
DELIBERATE = {"clickrow", "playbtn", "backbtn"}   # you started it, rather than shuffle, autoplay or the next track
MOBILE = re.compile(r"ios|iphone|ipad|android", re.I)


@lru_cache(maxsize=None)
def network_of(ip):
    """The network an address belongs to (/24 for IPv4, /64 for IPv6), plus the wider block it sits in."""
    parts = ip.split(".") if ip and ":" not in ip else None
    if parts is not None:   # IPv4 by hand: an export can hold tens of thousands of addresses
        if len(parts) != 4 or not all(x.isdigit() and int(x) < 256 for x in parts) or parts[0] in ("0", "127") or parts[:2] == ["169", "254"]:
            return None
        return ".".join(parts[:3]), ".".join(parts[:2])
    try:
        addr = ipaddress.IPv6Address(ip)
    except (TypeError, ValueError):
        return None
    if addr.is_unspecified or addr.is_loopback or addr.is_link_local:
        return None
    n = int(addr)
    return f"{n >> 64:x}", f"{n >> 96:x}"


def week_profile(rows):
    """Minutes by weekday × hour, normalised; rows are (start, minutes)."""
    v = np.zeros(168)
    for start, minutes in rows:
        v[start.weekday() * 24 + start.hour] += minutes
    return v / max(v.sum(), 1e-9)


def segment(x, w, min_len, max_k, penalty):
    """Split months into chapters: the fewest segments that explain the change in x (optimal partitioning)."""
    M = len(x)
    if M < 2 * min_len:
        return [(0, M - 1)]
    P0 = np.concatenate([[0], np.cumsum(w)])
    P1 = np.vstack([np.zeros(x.shape[1]), np.cumsum(w[:, None] * x, axis=0)])
    P2 = np.concatenate([[0], np.cumsum(w * (x * x).sum(axis=1))])

    def cost(a, b):
        W = P0[b] - P0[a]
        if W <= 0:
            return 0.0
        S = P1[b] - P1[a]
        return float(P2[b] - P2[a] - S @ S / W)

    K = max(1, min(max_k, M // min_len))
    INF = float("inf")
    best = [[INF] * (M + 1) for _ in range(K + 1)]
    back = [[0] * (M + 1) for _ in range(K + 1)]
    best[0][0] = 0.0
    for k in range(1, K + 1):
        for b in range(k * min_len, M + 1):
            for a in range((k - 1) * min_len, b - min_len + 1):
                if best[k - 1][a] < INF:
                    c = best[k - 1][a] + cost(a, b)
                    if c < best[k][b]:
                        best[k][b], back[k][b] = c, a
    active = np.where(w > 0)[0]
    wobble = 0.5 * float(np.median([((x[b] - x[a]) ** 2).sum() for a, b in zip(active, active[1:])] or [0]))
    k = min(range(1, K + 1), key=lambda k: best[k][M] + penalty * max(wobble, 1e-3) * (k - 1))
    cuts, b = [], M
    for kk in range(k, 0, -1):
        a = back[kk][b]
        cuts.append((a, b - 1))
        b = a
    return cuts[::-1]


def life_story(kept, months, artist_vibe, n_vibes, track_artist, attempts, skips):
    """Where you were, the chapters of your listening, and which songs stuck and why."""
    M = months.count
    starts = [p.end - timedelta(milliseconds=p.ms) for p in kept]
    month_of = [months.index(s) for s in starts]
    minutes_of = [p.ms / 60000 for p in kept]
    day_of = [s.date() for s in starts]
    key_of = [track_key(p.track, p.artist) for p in kept]
    vibe_of_play = [artist_vibe.get(norm(p.artist), -1) for p in kept]
    hour_label = [next(label for label, r in TIME_BUCKETS if h in r) for h in range(24)]
    mobile_platform = {}

    # -- trips: short runs of days spent in another country --
    day_country = defaultdict(Counter)
    for p, d in zip(kept, day_of):
        if p.country:
            day_country[d][p.country] += p.ms
    runs = []   # [country, first day, last day]
    for d in sorted(day_country):
        c = day_country[d].most_common(1)[0][0]
        if runs and runs[-1][0] == c:
            runs[-1][2] = d
        else:
            runs.append([c, d, d])
    long_runs = [i for i, r in enumerate(runs) if (r[2] - r[1]).days + 1 > TRIP_DAYS]
    trip_runs = []
    for i, (c, d0, d1) in enumerate(runs):
        if (d1 - d0).days + 1 > TRIP_DAYS or not long_runs:
            continue
        before = [j for j in long_runs if j < i]
        home = runs[before[-1] if before else long_runs[0]][0]
        if c != home:
            trip_runs.append((c, d0, d1))

    place_of = [-1] * len(kept)
    places = []   # dicts; ids assigned at the end

    trip_day = {}
    for t, (c, d0, d1) in enumerate(trip_runs):
        for n in range((d1 - d0).days + 1):
            trip_day[(d0 + timedelta(days=n), c)] = t
    trip_members = defaultdict(list)
    for i, (p, d) in enumerate(zip(kept, day_of)):
        t = trip_day.get((d, p.country))
        if t is not None:
            trip_members[t].append(i)
    for t, idx in trip_members.items():
        days = {day_of[i] for i in idx}
        if len(days) >= 2 and len(idx) >= 10:
            places.append({"kind": "trip", "country": trip_runs[t][0], "members": idx})

    # -- places: IP networks you kept coming back to (home, work, a flat abroad) --
    in_trip = {i for pl in places for i in pl["members"]}
    nets = defaultdict(list)
    for i, p in enumerate(kept):
        if i in in_trip or not p.country:
            continue
        net = network_of(p.ip) if p.ip else None
        nets[(p.country, net)].append(i)
    candidates, leftovers = [], defaultdict(list)
    for (country, net), idx in nets.items():
        days = {day_of[i] for i in idx}
        if net and len(days) >= PLACE_MIN_DAYS and len(idx) >= PLACE_MIN_PLAYS:
            candidates.append({"country": country, "wide": net[1], "members": idx,
                               "first": min(days), "last": max(days)})
        else:
            leftovers[country] += idx
    # A home whose address the provider changed shows up as a new network right as the old one stops.
    candidates.sort(key=lambda c: c["first"])
    merged = []
    for c in candidates:
        prof = week_profile((starts[i], minutes_of[i]) for i in c["members"])
        for m in merged:
            gap = (c["first"] - m["last"]).days
            if m["country"] == c["country"] and m["wide"] == c["wide"] and -7 <= gap <= 45 and float(prof @ m["prof"]) / (
                    np.linalg.norm(prof) * np.linalg.norm(m["prof"]) + 1e-9) > 0.85:
                m["members"] += c["members"]
                m["last"] = max(m["last"], c["last"])
                break
        else:
            merged.append({**c, "prof": prof})
    for m in merged:
        m["minutes"] = sum(minutes_of[i] for i in m["members"])
    merged.sort(key=lambda m: -m["minutes"])
    for m in merged[MAX_PLACES:]:
        leftovers[m["country"]] += m["members"]
    homes = merged[:MAX_PLACES]
    for m in homes:
        prof = m["prof"].reshape(7, 24)
        workday = float(prof[:5, 9:18].sum())
        m["kind"] = "work" if workday >= 0.6 else "place"
        places.append(m)
    countries_with_places = {m["country"] for m in homes}
    for country, idx in leftovers.items():
        if len(idx) >= 20:
            places.append({"kind": "roam" if country in countries_with_places else "country", "country": country, "members": idx})

    # The biggest non-work place at any one time is home.
    for m in homes:
        if m["kind"] != "place":
            continue
        rivals = [o for o in homes if o is not m and o["kind"] != "work" and o["first"] <= m["last"] and o["last"] >= m["first"]
                  and o["minutes"] > m["minutes"]
                  and (min(o["last"], m["last"]) - max(o["first"], m["first"])).days > 0.3 * (m["last"] - m["first"]).days]
        if not rivals:
            m["kind"] = "home"

    places.sort(key=lambda pl: min(starts[i] for i in pl["members"]))
    for pid, pl in enumerate(places):
        for i in pl["members"]:
            place_of[i] = pid
    on_trip = [pid >= 0 and places[pid]["kind"] == "trip" for pid in place_of]

    # -- chapters: months grouped where your place or your vibe mix changes --
    countries = sorted({p.country for p, trip in zip(kept, on_trip) if p.country and not trip})
    cidx = {c: n for n, c in enumerate(countries)}
    fixed = [pid for pid, pl in enumerate(places) if pl["kind"] in ("home", "work", "place")]
    fidx = {pid: n for n, pid in enumerate(fixed)}
    C, F = len(countries), len(fixed)
    x = np.zeros((M, C + F + n_vibes))
    w = np.zeros(M)
    for i, p in enumerate(kept):
        if on_trip[i]:
            continue   # a two-week trip shouldn't redraw the chapters
        pid, m, mins = place_of[i], month_of[i], minutes_of[i]
        w[m] += mins
        if p.country:
            x[m, cidx[p.country]] += 2.0 * mins
        if pid in fidx:
            x[m, C + fidx[pid]] += mins
        v = vibe_of_play[i]
        if v >= 0:
            x[m, C + F + v] += mins
    x = x / np.maximum(w, 1e-9)[:, None]
    active = w > 0
    weights = np.where(active, w / max(w[active].mean() if active.any() else 1, 1e-9), 0)
    spans = segment(x, weights, MIN_CHAPTER_MONTHS if M >= 2 * MIN_CHAPTER_MONTHS else max(1, M // 2), MAX_CHAPTERS, CHAPTER_PENALTY)
    chapter_of_month = np.zeros(M, dtype=int)
    for c, (a, b) in enumerate(spans):
        chapter_of_month[a:b + 1] = c
    n_chapters = len(spans)

    # -- per-song evidence --
    songs = defaultdict(lambda: {"n": 0, "days": Counter(), "ch": Counter(), "pl": Counter(), "hours": Counter(),
                                 "moy": Counter(), "moy_years": defaultdict(set), "chosen": 0, "back": 0,
                                 "offline": 0, "mobile": 0, "dates": []})
    mobile_total = 0
    chapter_list = chapter_of_month.tolist()
    for i, p in enumerate(kept):
        s = songs[key_of[i]]
        d = day_of[i]
        if not s["n"]:
            s["where"] = place_of[i]   # where you first heard it
        s["n"] += 1
        s["days"][d] += 1
        s["ch"][chapter_list[month_of[i]]] += 1
        if place_of[i] >= 0:
            s["pl"][place_of[i]] += 1
        s["hours"][hour_label[starts[i].hour]] += 1
        if not on_trip[i]:   # a trip is its own reason, not a season
            s["moy"][d.month - 1] += 1
            s["moy_years"][d.month - 1].add(d.year)
        s["chosen"] += p.reason_start in DELIBERATE
        s["back"] += p.reason_start == "backbtn"
        s["offline"] += p.offline
        mob = mobile_platform.get(p.platform)
        if mob is None:
            mob = mobile_platform[p.platform] = bool(MOBILE.search(p.platform))
        s["mobile"] += mob
        mobile_total += mob
        s["dates"].append(d)
    mostly_mobile = mobile_total > 0.6 * len(kept)   # then "on your phone" says nothing about a song
    has_reasons = any(p.reason_start for p in kept[:2000])

    def completion(k):
        return (attempts[k] - skips[k] + 1) / (attempts[k] + 1)

    def gaps(dates):
        out = []
        for a, b in zip(dates, dates[1:]):
            if (b - a).days >= COMEBACK_DAYS:
                out.append(((b - a).days, b))
        return out

    # How much a song stayed: its plays, spread over seasons and chapters, coming back after time away.
    sticky = {}
    for k, s in songs.items():
        span = (s["dates"][-1] - s["dates"][0]).days
        if s["n"] < 6 or span < 120:
            continue
        quarters = len({(d.year, (d.month - 1) // 3) for d in s["dates"]})
        reach = sum(1 for n in s["ch"].values() if n >= 2)
        chosen = s["chosen"] / s["n"] if has_reasons else 0.5
        sticky[k] = (math.log1p(s["n"]) * math.sqrt(quarters) * (0.5 + 0.5 * completion(k))
                     * (1 + 0.25 * min(len(gaps(s["dates"])), 4)) * (0.7 + 0.6 * chosen) * (1 + 0.15 * (reach - 1)))
    sticky_keys = [k for k, _ in sorted(sticky.items(), key=lambda kv: -kv[1])[:STICKY_KEEP]]

    def anthems(counter_name, group, min_n, top):
        """Songs that defined one chapter or place: played a lot there, and mostly there."""
        scored = []
        for k, s in songs.items():
            n = s[counter_name].get(group, 0)
            if n >= min_n:
                scored.append((n * (n / s["n"]) ** 0.7 * (0.5 + 0.5 * completion(k)), k, n))
        scored.sort(reverse=True)
        out, per_artist = [], Counter()
        for _, k, n in scored:
            if per_artist[track_artist[k]] >= 2:
                continue
            per_artist[track_artist[k]] += 1
            out.append([k, n])
            if len(out) == top:
                break
        return out

    # one pass for every chapter's totals: minutes, plays, where, and the vibe mix
    V = max(n_vibes, 1)
    ch_minutes, ch_plays = [0.0] * n_chapters, [0] * n_chapters
    ch_where = [Counter() for _ in range(n_chapters)]
    ch_vibes = np.zeros((n_chapters, V))
    for i in range(len(kept)):
        c, mins = chapter_list[month_of[i]], minutes_of[i]
        ch_minutes[c] += mins
        ch_plays[c] += 1
        if place_of[i] >= 0 and not on_trip[i]:
            ch_where[c][place_of[i]] += mins
        if vibe_of_play[i] >= 0:
            ch_vibes[c, vibe_of_play[i]] += mins
    vibe_total = ch_vibes.sum(axis=0) / max(ch_vibes.sum(), 1e-9)
    ch_found = Counter(chapter_list[months.index(s["dates"][0])] for s in songs.values())

    chapters = []
    for c, (a, b) in enumerate(spans):
        mins, where = ch_minutes[c], ch_where[c]
        vibe_m = ch_vibes[c] / max(ch_vibes[c].sum(), 1e-9)
        chapters.append({
            "id": c, "i0": a, "i1": b, "minutes": round(mins), "plays": ch_plays[c], "found": ch_found[c],
            "places": [[pid, round(m / max(mins, 1e-9), 2)] for pid, m in where.most_common(3)],
            "vibes": sorted([[v, round(float(vibe_m[v]), 2), round(float(vibe_m[v] / max(vibe_total[v], 1e-9)), 2)]
                             for v in range(n_vibes) if vibe_m[v] >= 0.05], key=lambda r: -r[1])[:4],
            "trips": [pid for pid, pl in enumerate(places) if pl["kind"] == "trip"
                      and a <= month_of[pl["members"][0]] <= b],
            "anthems": anthems("ch", c, 4, 6),
        })

    place_out = []
    for pid, pl in enumerate(places):
        idx = pl["members"]
        days = sorted({day_of[i] for i in idx})
        monthly = Counter()
        hours = [0.0] * 24
        for i in idx:
            monthly[month_of[i]] += minutes_of[i]
            hours[starts[i].hour] += minutes_of[i]
        place_out.append({
            "id": pid, "kind": pl["kind"], "country": pl["country"],
            "first": days[0].isoformat(), "last": days[-1].isoformat(), "days": len(days), "plays": len(idx),
            "minutes": round(sum(minutes_of[i] for i in idx)),
            "monthly": [v for mi in sorted(monthly) for v in (mi, round(monthly[mi]))],
            "hours": [round(h) for h in hours],
            "anthems": anthems("pl", pid, 3 if pl["kind"] == "trip" else 4, 5),
        })

    # -- why: the evidence behind each song we show --
    shown = set(sticky_keys)
    for group in chapters + place_out:
        shown.update(k for k, _ in group["anthems"])
    song_out = {}
    for k in shown:
        s = songs[k]
        n, dates = s["n"], s["dates"]
        why = []
        why.append(["found", int(chapter_of_month[months.index(dates[0])]), dates[0].isoformat(), s["where"]])
        span_years = (dates[-1] - dates[0]).days / 365.25
        if span_years >= 1:
            why.append(["span", round(span_years, 1)])
        reach = sum(1 for v in s["ch"].values() if v >= 2)
        if reach >= 2:
            why.append(["chapters", reach, n_chapters])
        back = gaps(dates)
        if back:
            longest = max(back)
            why.append(["comeback", longest[0], longest[1].isoformat(), len(back)])
        day, most = s["days"].most_common(1)[0]
        if most >= 3:
            why.append(["repeat", most, day.isoformat()])
        if s["back"] >= 2:
            why.append(["replay", s["back"]])
        if has_reasons and n >= 6 and s["chosen"] / n >= 0.6:
            why.append(["chosen", round(s["chosen"] / n, 2)])
        if n >= 6 and completion(k) >= 0.95:
            why.append(["complete", round(completion(k), 2)])
        if s["pl"]:
            pid, pn = s["pl"].most_common(1)[0]
            if (pn / n >= 0.5 and places[pid]["kind"] != "home") or (places[pid]["kind"] == "trip" and pn >= 3):
                why.append(["place", pid, round(pn / n, 2)])
        label, hn = s["hours"].most_common(1)[0]
        if n >= 6 and hn / n >= 0.5:
            why.append(["hour", label, round(hn / n, 2)])
        home_n = sum(s["moy"].values())
        moy, mn = s["moy"].most_common(1)[0] if home_n else (0, 0)
        if home_n >= 8 and mn / home_n >= 0.35 and len(s["moy_years"][moy]) >= 3:
            why.append(["season", moy, round(mn / home_n, 2)])
        if n >= 5 and s["offline"] / n >= 0.3:
            why.append(["offline", round(s["offline"] / n, 2)])
        if n >= 5 and not mostly_mobile and s["mobile"] / n >= 0.75:
            why.append(["mobile", round(s["mobile"] / n, 2)])
        song_out[k] = {
            "s": round(sticky.get(k, 0), 2), "reach": reach,
            "ch": [[c, s["ch"][c]] for c in sorted(s["ch"])],
            "pl": [[pid, v] for pid, v in s["pl"].most_common(4)],
            "why": why,
        }

    return {
        "hasPlaces": any(pl["kind"] in ("home", "work", "place") for pl in places),
        "hasReasons": has_reasons,
        "places": place_out,
        "chapters": chapters,
        "sticky": sticky_keys,
        "songs": song_out,
    }


def repeat_data(kept, first_day, day_count):
    """Per-day plays, replays and late-night minutes, plus the play days and back-to-back loops of each song."""
    day_plays, day_repeats, day_late = [0] * day_count, [0] * day_count, [0.0] * day_count
    last_play, song_days, song_loops = {}, defaultdict(Counter), defaultdict(list)
    run_key, run_len, run_day, prev_end = None, 0, 0, None

    def close_run():
        if run_key and run_len >= 3:          # three in a row is a loop, not a coincidence
            song_loops[run_key] += [run_day, run_len]

    for p in kept:
        start = p.end - timedelta(milliseconds=p.ms)
        day = (start.date() - first_day).days
        if not 0 <= day < day_count:
            continue
        k = track_key(p.track, p.artist)
        day_plays[day] += 1
        if k in last_play and start - last_play[k] <= REPEAT_WINDOW:
            day_repeats[day] += 1
        last_play[k] = p.end
        if start.hour in LATE_HOURS:
            day_late[day] += p.ms / 60000
        song_days[k][day] += 1
        if prev_end is not None and start - prev_end <= SESSION_GAP and k == run_key:
            run_len += 1
        else:
            close_run()
            run_key, run_len, run_day = k, 1, day
        prev_end = p.end
    close_run()

    def busiest_week(days):
        ds, best, lo, total = sorted(days), 0, 0, 0
        for d in ds:
            total += days[d]
            while ds[lo] <= d - 7:
                total -= days[ds[lo]]
                lo += 1
            best = max(best, total)
        return best

    ranked = sorted(
        ((busiest_week(days), sum(days.values()), k) for k, days in song_days.items() if sum(days.values()) >= 5),
        reverse=True,
    )[:REPEAT_SONGS]
    songs = [(k, [x for d in sorted(song_days[k]) for x in (d, song_days[k][d])], song_loops[k]) for _, _, k in ranked]
    return day_plays, day_repeats, [round(m, 1) for m in day_late], songs


def build(src, sample):
    tz = local_tz()
    plays = load_plays(src)
    if not plays:
        sys.exit(f"No streaming history found in {display_path(src)}")

    # Skips come from all attempts; everything else only counts plays of 30s+.
    attempts, skips = Counter(), Counter()
    kept = []
    for p in plays:
        k = track_key(p.track, p.artist)
        attempts[k] += 1
        if p.skipped or p.reason_end in ("fwdbtn", "backbtn"):
            skips[k] += 1
        if p.ms >= MIN_MS:
            kept.append(p)
    if not kept:
        sys.exit("No plays of 30s or longer found")

    for p in kept:
        p.end = p.end.astimezone(tz)
    kept.sort(key=lambda p: p.end)
    months = Months(kept[0].end - timedelta(milliseconds=kept[0].ms), kept[-1].end)
    M = months.count

    artist_names = defaultdict(Counter)
    artists = defaultdict(lambda: {
        "minutes": 0.0, "plays": 0, "monthly": [0.0] * M, "hours": [0.0] * 24, "dow": [0.0] * 7,
        "first": None, "last": None, "tracks": Counter(),
    })
    track_names, track_artist, track_album = defaultdict(Counter), {}, defaultdict(Counter)
    tracks = defaultdict(lambda: {"plays": 0, "ms": 0, "first": None, "last": None, "monthly": Counter(), "uris": Counter()})
    total_minutes, total_plays = [0.0] * M, [0] * M
    overall_hours, overall_dow = [0.0] * 24, [0.0] * 7
    first_day = (kept[0].end - timedelta(milliseconds=kept[0].ms)).date()
    day_count = (kept[-1].end.date() - first_day).days + 1
    day_minutes = [0.0] * day_count
    month_hour_dow = [[0.0] * 168 for _ in range(M)]  # per month: weekday * 24 + hour
    sessions, current, session_end = [], set(), None

    for p in kept:
        start = p.end - timedelta(milliseconds=p.ms)
        mi, minutes = months.index(start), p.ms / 60000
        ak, tk = norm(p.artist), track_key(p.track, p.artist)

        if session_end is None or start - session_end > SESSION_GAP:
            if current:
                sessions.append(current)
            current = set()
        current.add(ak)
        session_end = max(session_end, p.end) if session_end and start - session_end <= SESSION_GAP else p.end

        artist_names[ak][p.artist] += 1
        a = artists[ak]
        a["minutes"] += minutes
        a["plays"] += 1
        a["monthly"][mi] += minutes
        a["hours"][start.hour] += minutes
        a["dow"][start.weekday()] += minutes
        a["first"] = a["first"] or start
        a["last"] = p.end
        a["tracks"][tk] += 1

        track_names[tk][p.track] += 1
        track_album[tk][p.album] += 1
        track_artist[tk] = ak
        t = tracks[tk]
        t["plays"] += 1
        t["ms"] += p.ms
        t["first"] = t["first"] or start
        t["last"] = p.end
        t["monthly"][mi] += 1
        if p.uri:
            t["uris"][p.uri] += 1

        total_minutes[mi] += minutes
        total_plays[mi] += 1
        overall_hours[start.hour] += minutes
        overall_dow[start.weekday()] += minutes
        day = (start.date() - first_day).days
        if 0 <= day < day_count:
            day_minutes[day] += minutes
        month_hour_dow[mi][start.weekday() * 24 + start.hour] += minutes
    if current:
        sessions.append(current)

    # ---- Vibes: co-listening graph of top artists -> Louvain communities ----
    top = [k for k, a in sorted(artists.items(), key=lambda kv: -kv[1]["minutes"]) if a["plays"] >= 3][:TOP_ARTISTS]
    top_index = {k: i for i, k in enumerate(top)}
    n_sessions, n_artist, n_pair = 0, Counter(), Counter()
    for s in sessions:
        present = sorted(top_index[a] for a in s if a in top_index)
        if not present:
            continue
        n_sessions += 1
        n_artist.update(present)
        if len(present) <= MAX_SESSION_ARTISTS:
            for x in range(len(present)):
                for y in range(x + 1, len(present)):
                    n_pair[(present[x], present[y])] += 1

    min_pair = 3 if n_sessions > 2000 else 2
    G = nx.Graph()
    G.add_nodes_from(range(len(top)))
    for (i, j), n in n_pair.items():
        if n < min_pair:
            continue
        pmi = math.log(n * n_sessions / (n_artist[i] * n_artist[j]))
        if pmi > 0:
            G.add_edge(i, j, weight=pmi * math.log1p(n), count=n)

    min_size = max(3, len(top) // 100)
    for resolution in (1.0, 1.3, 1.7, 2.2):  # dense taste graphs can collapse into 2 blobs; split further if so
        communities = [set(c) for c in nx.community.louvain_communities(G, weight="weight", resolution=resolution, seed=42)]
        communities.sort(key=lambda c: -sum(artists[top[i]]["minutes"] for i in c))
        big = [c for c in communities if len(c) >= min_size][:MAX_VIBES] or [set(range(len(top)))]
        if len(big) >= 4:
            break
    vibe_of = {i: v for v, c in enumerate(big) for i in c}

    def hour_profile(idx):
        h = np.array([artists[top[i]]["hours"] for i in idx]).sum(axis=0) + 1e-9
        return h / h.sum()

    profiles = [hour_profile(c) for c in big]
    for i in range(len(top)):  # small communities and isolates join their best-connected (or most time-similar) vibe
        if i in vibe_of:
            continue
        links = Counter()
        for j, d in G[i].items():
            if j in vibe_of:
                links[vibe_of[j]] += d["weight"]
        if links:
            vibe_of[i] = links.most_common(1)[0][0]
        else:
            h = hour_profile([i])
            vibe_of[i] = int(np.argmax([h @ prof for prof in profiles]))
    members = [[i for i in range(len(top)) if vibe_of[i] == v] for v in range(len(big))]

    # Non-top artists inherit the vibe they're most often played alongside.
    other_votes = defaultdict(Counter)
    for s in sessions:
        vibes_here = Counter(vibe_of[top_index[a]] for a in s if a in top_index)
        if not vibes_here:
            continue
        for a in s:
            if a not in top_index:
                other_votes[a].update(vibes_here)
    artist_vibe = {k: vibe_of[i] for k, i in top_index.items()}
    for a, votes in other_votes.items():
        if sum(votes.values()) >= 2:
            artist_vibe[a] = votes.most_common(1)[0][0]

    # ---- Layout: place vibes relative to each other, then lay out artists inside each vibe ----
    weights = [d["weight"] for _, _, d in G.edges(data=True)]
    xy = layout(G, members, len(top))
    net_xy = network_layout(G, len(top))

    # ---- Vibe names: when they get played, relative to overall listening ----
    oh = np.array(overall_hours) / max(sum(overall_hours), 1e-9)
    od = np.array(overall_dow) / max(sum(overall_dow), 1e-9)
    vibes, used = [], Counter()
    for v, mem in enumerate(members):
        hours = np.array([artists[top[i]]["hours"] for i in mem]).sum(axis=0)
        dow = np.array([artists[top[i]]["dow"] for i in mem]).sum(axis=0)
        monthly = np.array([artists[top[i]]["monthly"] for i in mem]).sum(axis=0)
        hs, ds = hours / max(hours.sum(), 1e-9), dow / max(dow.sum(), 1e-9)
        lifts = [(hs[list(r)].sum() / max(oh[list(r)].sum(), 1e-9), label) for label, r in TIME_BUCKETS if hs[list(r)].sum() >= 0.12]
        when = max(lifts)[1] if lifts else "all day"
        weekend_lift = ds[5:].sum() / max(od[5:].sum(), 1e-9)
        days = "weekends" if weekend_lift > 1.25 else "weekdays" if weekend_lift < 0.8 else "any day"
        ranked = sorted(mem, key=lambda i: -artists[top[i]]["minutes"])
        name = f"{when.capitalize()} · {days}"
        used[name] += 1
        if used[name] > 1:
            name = f"{name} ({dominant_name(artist_names[top[ranked[0]]])})"
        years = Counter()
        for mi, m in enumerate(monthly):
            years[months.y0 + (months.m0 - 1 + mi) // 12] += m
        vibe_tracks = Counter()
        for i in mem:
            vibe_tracks.update(artists[top[i]]["tracks"])
        vibes.append({
            "id": v, "name": name, "when": when, "days": days,
            "peakYear": years.most_common(1)[0][0] if years else None,
            "minutes": round(float(monthly.sum())),
            "artists": ranked,
            "hours": [round(float(x)) for x in hours], "dow": [round(float(x)) for x in dow],
            "monthly": [round(float(x)) for x in monthly],
            "topTracks": [[dominant_name(track_names[k]), dominant_name(artist_names[track_artist[k]]), n] for k, n in vibe_tracks.most_common(8)],
        })

    # ---- Edges for the network (each node keeps its strongest links) ----
    keep = set()
    for i in G.nodes:
        for j, _ in sorted(G[i].items(), key=lambda kv: -kv[1]["weight"])[:EDGES_PER_NODE]:
            keep.add((min(i, j), max(i, j)))
    w_max = max(weights) if weights else 1.0
    edges = [[i, j, round(G[i][j]["weight"] / w_max, 3), G[i][j]["count"]] for i, j in sorted(keep)]

    # ---- Bridges: the co-listening links that tie two vibes together ----
    pair_weight, pair_sessions, pair_links = defaultdict(float), defaultdict(int), defaultdict(list)
    cross_weight, all_weight = [0.0] * len(top), [0.0] * len(top)
    for i, j, d in G.edges(data=True):
        all_weight[i] += d["weight"]
        all_weight[j] += d["weight"]
        if vibe_of[i] == vibe_of[j]:
            continue
        cross_weight[i] += d["weight"]
        cross_weight[j] += d["weight"]
        key = (min(vibe_of[i], vibe_of[j]), max(vibe_of[i], vibe_of[j]))
        pair_weight[key] += d["weight"]
        pair_sessions[key] += d["count"]
        pair_links[key].append((round(d["weight"], 3), d["count"], i, j))
    # Why a pair meets: walk the plays again and watch the moments the vibe changes mid-session.
    pair_hours = defaultdict(lambda: [0] * 24)
    pair_monthly = defaultdict(lambda: [0] * M)
    pair_direction = defaultdict(lambda: [0, 0])   # [a->b, b->a]
    pair_gateways = defaultdict(Counter)
    switch_days = [0] * day_count
    prev_vibe, prev_end = None, None
    for p in kept:
        start = p.end - timedelta(milliseconds=p.ms)
        vibe = artist_vibe.get(norm(p.artist), -1)
        same_session = prev_end is not None and start - prev_end <= SESSION_GAP
        if same_session and vibe >= 0 and prev_vibe is not None and prev_vibe >= 0 and vibe != prev_vibe:
            key = (min(prev_vibe, vibe), max(prev_vibe, vibe))
            pair_hours[key][start.hour] += 1
            pair_monthly[key][months.index(start)] += 1
            pair_direction[key][0 if prev_vibe == key[0] else 1] += 1
            pair_gateways[key][track_key(p.track, p.artist)] += 1   # the song you cross over on
            day = (start.date() - first_day).days
            if 0 <= day < day_count:
                switch_days[day] += 1
        prev_vibe, prev_end = vibe, p.end if not same_session else max(prev_end, p.end)

    w_bridge = max(pair_weight.values(), default=1.0)
    bridges = [
        {
            "a": a, "b": b, "w": round(w / w_bridge, 3), "sessions": pair_sessions[(a, b)],
            "links": [[i, j, wt, c] for wt, c, i, j in sorted(pair_links[(a, b)], reverse=True)[:5]],
            "switches": sum(pair_direction[(a, b)]),
            "hours": pair_hours[(a, b)],
            "monthly": pair_monthly[(a, b)],
            "direction": pair_direction[(a, b)],
            "gateways": [
                [dominant_name(track_names[k]), dominant_name(artist_names[track_artist[k]]), n]
                for k, n in pair_gateways[(a, b)].most_common(3)
            ],
        }
        for (a, b), w in sorted(pair_weight.items(), key=lambda kv: -kv[1])
    ]

    # the per-node top-k pruning drops cross-vibe links, so put the bridges back
    have = {(min(i, j), max(i, j)) for i, j, *_ in edges}
    for bridge in bridges:
        if bridge["w"] < 0.05:      # trivial overlaps stay out of the picture
            continue
        for i, j, wt, c in bridge["links"]:
            if (min(i, j), max(i, j)) not in have:
                edges.append([i, j, round(wt / w_max, 3), c])
                have.add((min(i, j), max(i, j)))

    life = life_story(kept, months, artist_vibe, len(vibes), track_artist, attempts, skips)
    day_plays, day_repeats, day_late, repeat_songs = repeat_data(kept, first_day, day_count)

    date = lambda d: d.strftime("%Y-%m-%d")
    graph = {
        "meta": {
            "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sample": sample,
            "source": src.name,
            "timezone": str(tz), "first": date(kept[0].end), "last": date(kept[-1].end), "months": months.labels(),
        },
        "stats": {
            "minutes": round(sum(total_minutes)), "plays": len(kept), "artists": len(artists), "tracks": len(tracks),
            "sessions": len(sessions),
        },
        "totals": {"minutes": [round(m) for m in total_minutes], "plays": total_plays},
        "overall": {"hours": [round(h) for h in overall_hours], "dow": [round(d) for d in overall_dow]},
        "habits": {
            "firstDay": first_day.isoformat(),
            "dayMinutes": [round(m) for m in day_minutes],
            "switchDays": switch_days,
            "monthHourDow": [[round(v) for v in month] for month in month_hour_dow],
        },
        "repeat": {
            "dayPlays": day_plays,
            "dayRepeats": day_repeats,
            "dayLate": day_late,
            "songs": [
                {
                    "n": dominant_name(track_names[k]), "a": dominant_name(artist_names[track_artist[k]]),
                    "v": artist_vibe.get(track_artist[k], -1), "d": days, "loops": loops,
                }
                for k, days, loops in repeat_songs
            ],
        },
        "vibes": vibes,
        "artists": [
            {
                "id": i, "name": dominant_name(artist_names[k]), "vibe": vibe_of[i],
                "x": round(float(xy[i][0]), 4), "y": round(float(xy[i][1]), 4),
                "nx": round(float(net_xy[i][0]), 4), "ny": round(float(net_xy[i][1]), 4),
                "cross": round(cross_weight[i] / all_weight[i], 2) if all_weight[i] else 0,
                "minutes": round(artists[k]["minutes"]), "plays": artists[k]["plays"],
                "monthly": [round(m) for m in artists[k]["monthly"]],
                "first": date(artists[k]["first"]), "last": date(artists[k]["last"]),
                "topTracks": [[dominant_name(track_names[t]), n] for t, n in artists[k]["tracks"].most_common(5)],
            }
            for i, k in enumerate(top)
        ],
        "edges": edges,
        "bridges": bridges,
        "life": life,
    }

    def sparse(counter_or_list):
        items = enumerate(counter_or_list) if isinstance(counter_or_list, list) else sorted(counter_or_list.items())
        flat = []
        for mi, v in items:
            if v:
                flat += [mi, round(v, 1) if isinstance(v, float) else v]
        return flat

    history = {
        "months": months.labels(),
        "ref": date(kept[-1].end),
        "tracks": [
            {
                "k": k, "u": [u for u, _ in t["uris"].most_common()], "n": dominant_name(track_names[k]),
                "a": dominant_name(artist_names[track_artist[k]]), "al": dominant_name(track_album[k]),
                "p": t["plays"], "m": round(t["ms"] / 60000, 1),
                "c": round((attempts[k] - skips[k] + 1) / (attempts[k] + 1), 2),
                "f": date(t["first"]), "l": date(t["last"]), "h": sparse(t["monthly"]),
                "v": artist_vibe.get(track_artist[k], -1),
            }
            for k, t in sorted(tracks.items(), key=lambda kv: -kv[1]["plays"])
        ],
        "artists": [
            {
                "k": k, "n": dominant_name(artist_names[k]), "id": top_index.get(k, -1), "p": a["plays"],
                "m": round(a["minutes"], 1), "f": date(a["first"]), "l": date(a["last"]),
                "h": sparse(a["monthly"]), "v": artist_vibe.get(k, -1),
            }
            for k, a in sorted(artists.items(), key=lambda kv: -kv[1]["minutes"])
        ],
    }
    return graph, history


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", action="store_true", help="use data/sample instead of data/raw")
    ap.add_argument("--src", type=Path, help="export folder or zip (overrides --sample)")
    args = ap.parse_args()
    src = args.src or DATA / ("sample" if args.sample else "raw")
    if not src.exists():
        sys.exit(f"{display_path(src)} not found")

    graph, history = build(src, sample=args.sample and not args.src)
    for name, obj in (("graph_data.json", graph), ("history_index.json", history)):
        path = DATA / name
        path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.1f} MB)")
    s = graph["stats"]
    print(f"{s['plays']:,} plays · {s['minutes'] / 60:,.0f} h · {s['artists']:,} artists · {s['tracks']:,} tracks · {s['sessions']:,} sessions")
    print(f"{len(graph['vibes'])} vibes:")
    for v in graph["vibes"]:
        names = ", ".join(graph["artists"][i]["name"] for i in v["artists"][:3])
        print(f"  {v['name']:<40} {len(v['artists']):>3} artists  {v['minutes'] / 60:>7,.0f} h  ({names})")
    life = graph["life"]
    kinds = Counter(p["kind"] for p in life["places"])
    print(f"{len(life['chapters'])} chapters · {len(life['places'])} places ({', '.join(f'{n} {k}' for k, n in kinds.most_common())})"
          f" · {len(life['sticky'])} songs that stuck")


if __name__ == "__main__":
    main()
