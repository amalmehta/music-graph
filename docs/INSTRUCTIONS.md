# Instructions

How to set up Music Graph, run it, and use each tab. Every command here was run from a fresh clone on macOS to check it works. The [guide](../GUIDE.md) has the deeper reference: the DJ controls, Spotify setup and how each number is worked out.

## 1. Set up (once)

You need macOS, Python 3.12, [uv](https://docs.astral.sh/uv/) and a Chromium-based browser or Safari. Node.js is only needed to run the JavaScript tests.

From the project folder, create the Python environment the pipeline uses:

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
```

That installs networkx and numpy into `.venv/`. The server itself needs only the standard library.

## 2. Get your listening history

1. Go to [spotify.com/account/privacy](https://www.spotify.com/account/privacy/) and request **Extended streaming history** (not the basic package).
2. Confirm the email Spotify sends. The download can take up to 30 days to arrive.
3. Keep `my_spotify_data.zip` somewhere handy; you import it in step 4.

**No export yet?** Make fictional listening in the same format, and build from it:

```bash
.venv/bin/python make_sample_data.py && .venv/bin/python build_data.py --sample
```

The build prints the number of plays, hours, artists and the vibes it found, and writes `data/graph_data.json` and `data/history_index.json`.

## 3. Run it

```bash
python3 server.py --open
```

The page opens at <http://127.0.0.1:8765>. Stop the server with Ctrl-C. Use `--port 8800` if 8765 is taken (Spotify login then needs that port's redirect URI too).

## 4. Import your own export

Click **⚙** in the header and drop `my_spotify_data.zip` on it. The server saves it to `data/raw/`, runs the build and shows the log; click **Show my music** when it finishes.

From the terminal instead: put the zip (or the unzipped folder) in `data/raw/`, then run

```bash
.venv/bin/python build_data.py
```

Re-run the same command whenever you get a newer export. Your export and the generated JSON stay on this machine; they are gitignored.

## 5. Use it

The bar under the header is a timeline of all your listening. Drag across it to pick a period; every tab follows that range. Click **Show all time** to reset it.

| Tab | What to do there |
| --- | --- |
| **Vibes** | Groups of artists you play together, named by when you play them. Click a vibe or an artist for details; arcs between vibes show what links them. |
| **Network** | The same artists as a web. Search an artist, hover to see its neighbours, tick **Bridges only** to see links between vibes. |
| **Over time** | Your top artists or vibes month by month. Toggle **Top artists** / **Vibes**. |
| **Habits** | When you listen, hour by weekday, with a calendar of every day. |
| **On repeat** | How often you replay songs and whether you are hooked; see below. |
| **Poster** | Pick a style, colors and paper, then **Download PNG** (3000 × 4242) or **SVG**. |
| **For you** | Pick a vibe for a playlist from your own history. Play it on this Mac or save it to Spotify (needs a Client ID, see [guide §4](../GUIDE.md#4-save-playlists-to-spotify)). |
| **DJ** | Two decks for audio files you own. See [guide §5](../GUIDE.md#5-dj-tab). |

When the Spotify desktop app is playing, **Now Playing** takes over the screen with a light show in the album's colors. Press Esc to close it.

### On repeat: are you hooked?

The tab answers two questions, for the date range you've picked.

**Your listening overall** gets a level, *Casual*, *Into it*, *Hooked* or *On a loop*, and a score out of 100. The score averages seven signals, each shown with a bar from relaxed to intense:

- **Daily dose:** average listening per day, counting silent days.
- **Days with music:** how rarely a day goes by without it.
- **Longest streak:** the most days in a row with music.
- **Binge days:** days of four hours or more.
- **Late nights:** the share of listening between midnight and 4am.
- **Replays:** the share of plays that were a song you'd played in the week before.
- **Lately:** the last 90 days against the year before, when the range is at least six months long.

It reads patterns in your plays, not how you feel, so treat it as a mirror and not a diagnosis.

**Songs you got hooked on** ranks the ten songs that had the strongest grip. Each one shows its busiest week, its longest run back to back, how long the spell lasted, and whether you then stopped, cut back or kept it in rotation. The line is weekly plays, with the spell shaded; hover it for the dates.

**How often you replay** shows how many songs you played once, a few times or a hundred times, how much of your listening each group adds up to, and the monthly share of replays.

## 6. Check it works

```bash
.venv/bin/python make_test_audio.py
```

```bash
python3 tests/test_queue.py . && python3 tests/test_import.py . && node tests/test_djworker.mjs . && node tests/test_setlist.mjs . && node tests/test_repeat.mjs .
```

Each test prints `ok` per check and ends with `PASS`. `test_import.py` needs the sample data from step 2.

## Troubleshooting

- **"Nothing here yet" on the page:** no data has been built. Import an export (step 4) or build the sample (step 2).
- **On repeat says to rebuild:** the data was built before this tab existed. Run `build_data.py` again.
- **Address already in use:** another copy of the server is running. Stop it, or start this one with `--port`.
- **Now Playing never opens:** the Spotify desktop app must be playing, and macOS may ask once to let Terminal control Spotify.
