"""Test the Chapters data: life chapters, places, trips, and the songs that stuck.

    .venv/bin/python tests/test_chapters.py .

Builds from data/sample (run make_sample_data.py first) in memory, so data/*.json is untouched.
The sample has a made-up life: US home and work until Aug 2020, a home in the UK until
Jun 2022, a new US home and work after that, and trips to France, Portugal, Japan and Mexico.
"""
import json
import sys
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
sys.path.insert(0, str(SRC))
import build_data as B

ok = True


def check(label, got, want=True):
    global ok
    good = got == want
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {label}" + ("" if good else f"  (got {got!r}, wanted {want!r})"))


sample = SRC / "data" / "sample"
if not sample.is_dir():
    sys.exit("run make_sample_data.py first: tests/test_chapters.py needs data/sample")

graph, history = B.build(sample, sample=True)
life = graph["life"]
months = graph["meta"]["months"]
tracks = {t["k"]: t for t in history["tracks"]}

# Chapters follow the moves between countries.
starts = [months[c["i0"]] for c in life["chapters"]]
check("a chapter starts with the move to the UK (2020-09)", "2020-09" in starts)
check("a chapter starts with the move back (2022-07)", "2022-07" in starts)
check("chapters cover every month, in order, without gaps",
      [(c["i0"], c["i1"]) for c in life["chapters"]] == sorted((c["i0"], c["i1"]) for c in life["chapters"])
      and life["chapters"][0]["i0"] == 0 and life["chapters"][-1]["i1"] == len(months) - 1
      and all(a["i1"] + 1 == b["i0"] for a, b in zip(life["chapters"], life["chapters"][1:])))

# Places: homes, work, and the four trips.
kinds = [(p["kind"], p["country"]) for p in life["places"]]
check("trips found: FR, PT, JP, MX", sorted(c for k, c in kinds if k == "trip"), ["FR", "JP", "MX", "PT"])
check("a home in the UK", ("home", "GB") in kinds)
check("two homes in the US", sum(1 for k in kinds if k == ("home", "US")), 2)
check("work found in the US", ("work", "US") in kinds)
jp = next(p for p in life["places"] if p["kind"] == "trip" and p["country"] == "JP")
# The sample is in Japan 2023-04-02 to 04-16; the trip runs from the first to the last day with plays there.
check("the Japan trip is dated right", "2023-04-02" <= jp["first"] <= "2023-04-04" and "2023-04-14" <= jp["last"] <= "2023-04-16")
check("trips don't start chapters", not any(months[c["i0"]] in ("2019-07", "2021-08", "2023-04", "2024-12") for c in life["chapters"]))

# The trip's soundtrack is the song the sample put on repeat there, and it says so.
top_jp = jp["anthems"][0][0]
why = {w[0]: w for w in life["songs"][top_jp]["why"]}
check("the Japan trip's top song was played 30+ times there", jp["anthems"][0][1] >= 30)
check("its why points at the trip", why.get("place", [None, None])[1], jp["id"])
check("and at the day it was on repeat", "repeat" in why and why["repeat"][2].startswith("2023-04"))
check("a trip is not mistaken for a season", "season" not in why)

# Songs that stuck: long-lived, and the ones you kept going back to rank high.
top = life["sticky"][:10]
check("the top songs that stuck span 3+ years", all(int(tracks[k]["l"][:4]) - int(tracks[k]["f"][:4]) >= 3 for k in top))
check("a song you kept replaying is in the top 10", any(w[0] == "replay" for k in top for w in life["songs"][k]["why"]))
check("every shown song has its evidence", all(s["why"] and s["why"][0][0] == "found" for s in life["songs"].values()))
check("every anthem is described", all(k in life["songs"] for c in life["chapters"] for k, _ in c["anthems"]))

# Privacy: addresses are reduced to place numbers and never written out.
text = json.dumps(graph) + json.dumps(history)
check("no IP addresses in the output", not any(s in text for s in ("198.51.100", "203.0.113", "192.0.2.", "198.18.", "2001:db8", "ip_addr")))

# An export with no location (the old Account data format has none) still gets chapters.
original = B.parse_row
def no_location(r):
    p = original(r)
    if p:
        p.country = p.ip = p.reason_start = None
    return p
B.parse_row = no_location
bare = B.build(sample, sample=True)[0]["life"]
B.parse_row = original
check("without locations: no places", (bare["hasPlaces"], len(bare["places"])), (False, 0))
check("without locations: chapters from taste alone", len(bare["chapters"]) >= 1)
check("without start reasons: no 'picked it yourself' claims", not any(w[0] == "chosen" for s in bare["songs"].values() for w in s["why"]))

print("PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
