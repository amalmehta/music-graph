#!/usr/bin/env python3
"""Generate fake listening history in the exact Extended Streaming History format.

    .venv/bin/python make_sample_data.py                          # ~60 artists
    .venv/bin/python make_sample_data.py --artists 300 --density 2 --out data/sample_big

Writes <out>/Spotify Extended Streaming History/Streaming_History_Audio_*.json.
Artists, songs and track URIs are fictional; each group of artists has its own
time-of-day habits and era so the vibes, history and recommendations have
something real-looking to find. A made-up life runs underneath: two homes in the
US with a move to the UK between them, a work network, trips abroad, and a few
songs that stay for years or belong to one trip. IP addresses come from
reserved ranges, so none of them is anybody's real network.
"""
import argparse
import json
import math
import random
import string
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from build_data import local_tz

ROOT = Path(__file__).resolve().parent
START, END = date(2019, 1, 1), date(2026, 9, 12)
rng = random.Random(7)
obs_rng = random.Random(11)  # obsessions draw from their own stream, so the rest of the sample barely changes

# peak hours (hour, spread), weekend multiplier, era center year, era width, neighbor groups
GROUPS = {
    "midnight": dict(peaks=[(0.5, 2.0)], weekend=1.0, era=(2021.5, 3.0), neighbors=["party"]),
    "coffee":   dict(peaks=[(8.0, 1.4)], weekend=1.5, era=(2023.5, 3.5), neighbors=["sunday", "focus"]),
    "focus":    dict(peaks=[(11.0, 2.0), (15.0, 2.0)], weekend=0.2, era=(2022.5, 4.0), neighbors=["coffee"]),
    "gym":      dict(peaks=[(18.0, 1.2)], weekend=0.8, era=(2025.0, 2.0), neighbors=["party"]),
    "sunday":   dict(peaks=[(13.0, 3.0)], weekend=3.0, era=(2020.5, 3.0), neighbors=["coffee"]),
    "party":    dict(peaks=[(22.5, 1.5)], weekend=2.5, era=(2019.8, 2.0), neighbors=["midnight", "gym"]),
}

ADJ = ("Velvet Neon Paper Hollow Golden Static Lunar Amber Silver Quiet Electric Crimson Wild Glass Saffron Cobalt "
       "Faded Tidal Ivory Midnight Honey Violet Rusty Distant Solar Coral Marble Indigo Copper Echo").split()
NOUN = ("Harbor Monsoon Satellites Orchard Parade Motel Rivers Lanterns Cassette Foxes Tides Arcade Garden Signals "
        "Horizon Postcards Comets Palms Machines Winters Bloom Ghosts Avenue Choir Weather Kites Mirage Cinema").split()
WORDS = ("slow dance fever gold summer rain letters highway blue hours soft light runaway cold coffee "
         "static heart burn over city lights fire escape paper planes wild honey moon tides echo night "
         "drive home neon dreams falling satellite loop sunday morning velvet sky ghost town").split()


def uri():
    return "spotify:track:" + "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(22))


def title():
    return " ".join(rng.sample(WORDS, rng.choice([1, 2, 2, 3]))).title()


def make_catalog(per_group):
    names = rng.sample([f"{a} {n}" for a in ADJ for n in NOUN], min(len(ADJ) * len(NOUN), per_group * len(GROUPS) + 10))
    catalog = {}
    for g, cfg in GROUPS.items():
        artists = []
        for rank in range(rng.randint(per_group - 2, per_group + 2)):
            name = names.pop()
            tracks = []
            for _ in range(rng.randint(2, 3)):
                album = title()
                for _ in range(rng.randint(5, 8)):
                    center, width = cfg["era"]
                    start = center + rng.uniform(-width, width)
                    tracks.append(dict(
                        name=title(), album=album, uri=uri(), dur=rng.randint(140_000, 320_000),
                        window=(start, start + rng.uniform(0.8, 4.0)), weight=rng.paretovariate(1.6),
                    ))
            artists.append(dict(name=name, weight=1 / (rank + 1) ** 0.9, tracks=tracks))
        catalog[g] = artists
    return catalog


def make_obsessions(catalog):
    """Songs that take over for a few weeks: played far more than usual, sometimes on a loop."""
    days = (END - START).days
    obsessions = []
    for _ in range(max(6, days // 110)):
        artists = catalog[obs_rng.choice(list(catalog))]
        track = obs_rng.choice(obs_rng.choice(artists[:4])["tracks"])
        start = START + timedelta(days=obs_rng.randrange(days))
        obsessions.append(dict(
            artist=next(a["name"] for a in artists if track in a["tracks"]), track=track, start=start,
            end=start + timedelta(days=obs_rng.randint(6, 40)), pull=obs_rng.uniform(0.03, 0.12), loop=obs_rng.uniform(0.1, 0.45),
        ))
    return obsessions


def hour_weight(cfg, hour):
    return sum(math.exp(-min(abs(hour - p), 24 - abs(hour - p)) ** 2 / (2 * s * s)) for p, s in cfg["peaks"])


def era_weight(cfg, t):
    center, width = cfg["era"]
    return 0.15 + math.exp(-((t - center) / width) ** 2)


def pick(items, weights):
    return rng.choices(items, weights=weights, k=1)[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--artists", type=int, default=60, help="roughly how many artists in total")
    ap.add_argument("--density", type=float, default=1.0, help="multiplier on sessions per day")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "sample", help="folder to write the export into")
    args = ap.parse_args()
    out_dir = args.out / "Spotify Extended Streaming History"

    tz = local_tz()
    catalog = make_catalog(max(3, round(args.artists / len(GROUPS))))
    obsessions = make_obsessions(catalog)
    groups = list(GROUPS)
    rows, day = [], START
    while day <= END:
        t = day.year + (day.timetuple().tm_yday - 1) / 365
        weekend = day.weekday() >= 5
        n_sessions = sum(1 for _ in range(5) if rng.random() < min(0.95, args.density * (0.38 if weekend else 0.3)))
        for _ in range(n_sessions):
            hour = rng.randrange(24)
            weights = [hour_weight(GROUPS[g], hour) * era_weight(GROUPS[g], t) * (GROUPS[g]["weekend"] if weekend else 1) for g in groups]
            group = pick(groups, weights)
            clock = datetime(day.year, day.month, day.day, hour, rng.randrange(60), rng.randrange(60), tzinfo=tz)
            shuffle, reason_start = rng.random() < 0.4, "clickrow"
            if rng.random() < 0.02:  # a podcast episode, which the pipeline should ignore
                ms = rng.randint(600_000, 2_400_000)
                clock += timedelta(milliseconds=ms)
                rows.append(podcast_row(clock, ms))
                continue
            for i in range(max(2, min(45, int(rng.expovariate(1 / 10))))):
                roll = rng.random()
                if roll < 0.04:
                    group = rng.choice(GROUPS[group]["neighbors"])
                elif roll < 0.05:
                    group = rng.choice(groups)
                artists = catalog[group]
                artist = pick(artists, [a["weight"] for a in artists])
                track = pick(artist["tracks"], [tr["weight"] * (1 if tr["window"][0] <= t <= tr["window"][1] else 0.06) for tr in artist["tracks"]])
                if rng.random() < 0.1:
                    ms = rng.randint(1_500, 29_000) if rng.random() < 0.8 else rng.randint(30_000, int(track["dur"] * 0.6))
                    reason_end, skipped = "fwdbtn", True
                else:
                    ms, reason_end, skipped = track["dur"] - rng.randint(0, 800), "trackdone", False
                clock += timedelta(milliseconds=ms)
                rows.append(track_row(clock, ms, artist["name"], track, reason_start, reason_end, shuffle, skipped))
                reason_start = reason_end
                clock += timedelta(seconds=rng.randint(0, 3))
                for ob in obsessions:  # the song you can't stop playing right now
                    if ob["start"] <= day <= ob["end"] and obs_rng.random() < ob["pull"]:
                        while True:
                            ms = ob["track"]["dur"] - obs_rng.randint(0, 800)
                            clock += timedelta(milliseconds=ms)
                            rows.append(track_row(clock, ms, ob["artist"], ob["track"], reason_start, "trackdone", shuffle, False))
                            reason_start = "trackdone"
                            clock += timedelta(seconds=obs_rng.randint(0, 3))
                            if obs_rng.random() > ob["loop"]:
                                break
        day += timedelta(days=1)

    live_a_life(rows, catalog, tz)

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("Streaming_History_Audio_*.json"):
        old.unlink()
    chunk = 12_000
    for n, i in enumerate(range(0, len(rows), chunk)):
        part = rows[i:i + chunk]
        y0, y1 = part[0]["ts"][:4], part[-1]["ts"][:4]
        name = f"Streaming_History_Audio_{y0}_{n}.json" if y0 == y1 else f"Streaming_History_Audio_{y0}-{y1}_{n}.json"
        (out_dir / name).write_text(json.dumps(part, indent=2), "utf-8")
    print(f"wrote {len(rows):,} rows to {out_dir}")


# A made-up life: where the listening happened. Addresses come from reserved ranges (documentation, benchmarking, carrier NAT).
HOMES = [  # (from, to, country, home network, work network or None)
    (date(2019, 1, 1), date(2020, 8, 31), "US", "198.51.100", "203.0.113"),
    (date(2020, 9, 1), date(2022, 6, 30), "GB", "192.0.2", None),
    (date(2022, 7, 1), date(2026, 12, 31), "US", "2001:db8:4a1c:7700", "2001:db8:91f0:20"),
]
TRIPS = [  # (from, to, country)
    (date(2019, 7, 10), date(2019, 7, 20), "FR"),
    (date(2021, 8, 5), date(2021, 8, 15), "PT"),
    (date(2023, 4, 2), date(2023, 4, 16), "JP"),
    (date(2024, 12, 20), date(2025, 1, 3), "MX"),
]


def live_a_life(rows, catalog, tz):
    """Give every play a country, a network and a reason it started, plus songs that stick.

    Uses its own random stream, so the listening itself (and the vibes) stays as it was.
    """
    r2 = random.Random(11)
    tracks_of = {g: [(a["name"], t) for a in artists for t in a["tracks"]] for g, artists in catalog.items()}
    local = lambda row: datetime.fromisoformat(row["ts"].replace("Z", "+00:00")).astimezone(tz)

    def put(row, artist, track):
        row.update(master_metadata_track_name=track["name"], master_metadata_album_artist_name=artist,
                   master_metadata_album_album_name=track["album"], spotify_track_uri=track["uri"],
                   ms_played=track["dur"] - r2.randint(0, 800), reason_end="trackdone", skipped=False)

    # Songs that stick: a few that keep coming back for years, picked from groups that last.
    forever = [r2.choice(tracks_of[g]) for g in ("coffee", "midnight", "focus")]
    # Each trip gets its own soundtrack, which comes back now and then after you're home.
    trip_songs = {t: r2.choice(tracks_of[r2.choice(list(tracks_of))]) for t in TRIPS}
    # The London months had one song on heavy rotation.
    london = r2.choice(tracks_of["midnight"])
    music = [row for row in rows if row["master_metadata_track_name"]]

    for row in rows:
        when = local(row)
        day = when.date()
        home = next(h for h in HOMES if h[0] <= day <= h[1])
        trip = next((t for t in TRIPS if t[0] <= day <= t[1]), None)
        mobile = row["platform"] in ("ios", "android")
        if trip:
            row["conn_country"] = trip[2]
            row["ip_addr"] = f"198.18.{r2.randrange(256)}.{r2.randrange(1, 255)}"   # hotel and café networks
            row["offline"] = r2.random() < 0.5
        else:
            row["conn_country"] = home[2]
            at_work = home[4] and when.weekday() < 5 and 9 <= when.hour < 18 and r2.random() < 0.85
            if mobile and r2.random() < 0.3:    # on mobile data: a different carrier address most days
                net = f"100.{64 + r2.randrange(64)}.{r2.randrange(256)}"
                row["ip_addr"] = f"{net}.{r2.randrange(1, 255)}"
            else:
                net = home[4] if at_work else home[3]
                row["ip_addr"] = f"{net}::{r2.randrange(1, 0xffff):x}" if ":" in net else f"{net}.{r2.randrange(2, 250)}"

        if not row["master_metadata_track_name"]:
            continue
        roll = r2.random()
        if trip and roll < 0.22:
            put(row, *trip_songs[trip])
            row["reason_start"] = "clickrow"
        elif home[2] == "GB" and date(2021, 1, 1) <= day <= date(2021, 5, 31) and roll < 0.03:
            put(row, *london)
        elif r2.random() < 0.0025:
            put(row, *r2.choice(forever))
            row["reason_start"] = r2.choice(["clickrow", "clickrow", "playbtn"])
        elif not trip and r2.random() < 0.0006:
            past = [t for t in TRIPS if t[1] < day]
            if past:
                put(row, *trip_songs[r2.choice(past)])
                row["reason_start"] = "clickrow"
        if row["reason_start"] == "trackdone" and r2.random() < 0.15:
            row["reason_start"] = "autoplay" if row["shuffle"] else "trackdone"

    # Now and then you go back and play a favourite again.
    for prev, row in zip(music, music[1:]):
        if (prev["spotify_track_uri"] in {t["uri"] for _, t in forever} or prev["spotify_track_uri"] == london[1]["uri"]) and r2.random() < 0.3:
            row.update({k: prev[k] for k in ("master_metadata_track_name", "master_metadata_album_artist_name",
                                             "master_metadata_album_album_name", "spotify_track_uri")})
            row.update(ms_played=prev["ms_played"], reason_start="backbtn", reason_end="trackdone", skipped=False)


def base_row(end, ms):
    return {
        "ts": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "platform": rng.choice(["osx", "ios", "ios", "android"]),
        "ms_played": ms, "conn_country": "US", "ip_addr": "0.0.0.0",
        "master_metadata_track_name": None, "master_metadata_album_artist_name": None, "master_metadata_album_album_name": None,
        "spotify_track_uri": None, "episode_name": None, "episode_show_name": None, "spotify_episode_uri": None,
        "audiobook_title": None, "audiobook_uri": None, "audiobook_chapter_uri": None, "audiobook_chapter_title": None,
        "reason_start": "clickrow", "reason_end": "trackdone", "shuffle": False, "skipped": False,
        "offline": False, "offline_timestamp": None, "incognito_mode": False,
    }


def track_row(end, ms, artist, track, reason_start, reason_end, shuffle, skipped):
    row = base_row(end, ms)
    row.update(
        master_metadata_track_name=track["name"], master_metadata_album_artist_name=artist,
        master_metadata_album_album_name=track["album"], spotify_track_uri=track["uri"],
        reason_start=reason_start, reason_end=reason_end, shuffle=shuffle, skipped=skipped,
    )
    return row


def podcast_row(end, ms):
    row = base_row(end, ms)
    row.update(episode_name="Episode " + str(rng.randint(1, 300)), episode_show_name="The Sample Show",
               spotify_episode_uri="spotify:episode:" + uri()[14:])
    return row


if __name__ == "__main__":
    main()
