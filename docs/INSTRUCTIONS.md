# Instructions

How to set up Music Graph, run it, and use it, start to finish. The [guide](../GUIDE.md) has the detail behind each step: the DJ controls, the Spotify developer app, and how every number is worked out.

## What you need

- **macOS.** Now Playing and the DJ crate talk to the Spotify desktop app and Spotlight, which only exist on a Mac. The history views work anywhere the server runs.
- **[uv](https://docs.astral.sh/uv/)**, which fetches Python 3.12 for the data pipeline. The server itself only needs the `python3` that comes with macOS.
- **A browser:** Chrome, Edge, Arc or Safari.
- **Optional:** Node 18 or newer, only to run the DJ tests.

## 1. Install

From the project folder:

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
```

This makes a `.venv` folder with networkx and numpy in it. Nothing is installed system-wide.

## 2. Look around with sample data

No export yet? Make a fictional one in Spotify's exact format, then build the graph from it:

```bash
.venv/bin/python make_sample_data.py && .venv/bin/python build_data.py --sample
```

It takes a few seconds and ends with a summary like `4 vibes`, `3 chapters · 11 places (4 trip, 3 home, 2 work, 2 roam) · 150 songs that stuck`. The sample has a made-up life underneath (two homes in the US with a move to the UK between them, a work network, four trips abroad) so every tab has something to show.

## 3. Run it

```bash
python3 server.py --open
```

That serves the app at <http://127.0.0.1:8765> and opens it. Leave the terminal open while you use the page; `Ctrl-C` stops it.

- **Port taken?** `python3 server.py --port 8766 --open`. If you use the Spotify developer app (step 6), its redirect URI has to use the same port.
- **Music for the DJ decks somewhere other than `~/Music`?** Add `--music-dir /path/to/folder`.

## 4. Bring in your own listening history

1. Request your data at [spotify.com/account/privacy](https://www.spotify.com/account/privacy/). Tick **Extended streaming history**, not just Account data. Spotify can take up to 30 days to email it.
2. With the server running, click **⚙** in the page header and drop `my_spotify_data.zip` onto it. The page saves it to `data/raw/`, runs the build and shows the log as it goes.
3. Click **Show my music** when it finishes.

From the terminal instead: put the zip (or the unzipped folder) in `data/raw/` and run `.venv/bin/python build_data.py`. Reload the page afterwards.

When a newer export arrives, do the same again; it replaces the old graph. `data/raw/` and the generated `data/*.json` never leave your machine and are ignored by git.

## 5. Use it

The bar across the top is your monthly listening. Drag across it to pick a period, and every tab follows that range; **Show all time** clears it. Hover anything for details, click to select.

| Tab | What to do there |
| --- | --- |
| **Vibes** | Groups of artists you play in the same sessions, named by when you play them. Click a glow for its artists, hours and history; the arcs between vibes say what links them. |
| **Network** | The same artists as a web. Search an artist, hover to see who you play alongside them, **Bridges only** to keep the links that cross between vibes. |
| **Over time** | Your top artists, or your vibes, month by month. |
| **Chapters** | The periods of your life in music, where you were in each, and the songs that stuck. Click a chapter, a place, a trip pin or a song to see why it mattered. Click **✎** next to a chapter or place name to rename it (for example "Brooklyn flat"); the names stay in this browser. With a period selected, the list shows the songs that mattered most in it. |
| **Habits** | When you listen, hour by weekday, and a calendar of every day. |
| **Poster** | Pick a style and colors, then **Download PNG** (3000 × 4242) or **SVG**. |
| **For you** | Pick a vibe to get a playlist from your own history. The slider runs from rediscovering old favorites to what's on repeat. |
| **DJ** | Two decks for audio files you own, with tempo, key, sync, loops and recording. |

**Now Playing** takes over the screen whenever the Spotify desktop app is playing: a light show in the album's colors, the song's place in your taste map and your history with it, including whether it's one that stuck or the anthem of one of your chapters. Press `Esc` to close it until the next song. Click **Sync to sound** to make it react to the actual audio.

Play and Save stay off while sample data is loaded, because those songs don't exist.

## 6. Optional: play and save through Spotify

Playing songs on this Mac works with no setup. Saving playlists to your account, and Now Playing for music on other devices, need a free Spotify developer app (the owner's account needs Premium):

1. Create an app at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and select **Web API**.
2. Add the redirect URI the ⚙ panel shows, normally `http://127.0.0.1:8765/callback`.
3. Paste the app's **Client ID** into the ⚙ panel and click **Save**, then reload.
4. Under **User Management**, add the Spotify account you'll log in with.

For a clean audio signal in the light show, see [BlackHole setup](../GUIDE.md#3-sync-the-light-show-to-the-sound) in the guide.

## 7. Check everything works

```bash
.venv/bin/python tests/test_chapters.py . && python3 tests/test_queue.py . && python3 tests/test_import.py .
```

Each line reads `ok` and the last says `all good` or `PASS`. These need the sample data from step 2. They build in memory or in a throwaway copy, so your own `data/` is left alone.

The DJ tests need Node and a few generated test tracks:

```bash
.venv/bin/python make_test_audio.py && node tests/test_djworker.mjs . && node tests/test_setlist.mjs .
```

## If something's off

- **The page says "Nothing here yet".** No graph has been built. Do step 2 or step 4.
- **Chapters says to rebuild.** The graph was built before Chapters existed. Run `build_data.py` again (with `--sample` for the sample data), or re-import your export from ⚙.
- **No places, only chapters.** Your export has no location fields (the older Account data package doesn't), so chapters follow your taste alone.
- **`Address already in use`.** Another copy of the server is running. Stop it, or use `--port`.
- **Now Playing never opens.** It needs the Spotify desktop app on this Mac, playing. The first time, macOS asks whether your terminal may control Spotify; allow it.
