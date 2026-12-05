# File structure

What's where in this repo. There is no build step: the page is plain HTML, CSS and ES modules served by `server.py`, and the Python pipeline writes the JSON the page reads.

## Top level

| Path | What it is |
| --- | --- |
| `README.md` | Overview and tour of every tab, with screenshots |
| `GUIDE.md` | Reference: getting your data, Spotify setup, DJ controls, how each number is computed |
| `spotify_graph.md` | Project brief: every decision, the architecture, and what has been verified |
| `LICENSE` | MIT |
| `requirements.txt` | Python packages for the pipeline (networkx, numpy) |
| `config.example.json` | Template for `config.json` (Spotify Client ID, DJ music folder) |
| `.gitignore` | Keeps your export, the generated data, `config.json` and `.venv/` out of git |

## Data pipeline (Python)

| Path | What it is |
| --- | --- |
| `build_data.py` | Reads the export, cleans plays, finds sessions, vibes, bridges, habits, On repeat data, and the chapters, places and songs that stuck; writes `data/graph_data.json` and `data/history_index.json` |
| `make_sample_data.py` | Writes fictional listening history in Spotify's exact export format, including songs that become obsessions for a few weeks and a made-up life (moves, trips, home and work networks) for Chapters |
| `make_test_audio.py` | Synthetic audio tracks with known tempo and key, for testing the DJ decks |

## Server

| Path | What it is |
| --- | --- |
| `server.py` | Local web server on 127.0.0.1: serves the page, reads Now Playing from the Spotify app, proxies album art, plays songs, imports an export, serves the DJ crate (standard library only) |

## Web app

| Path | What it is |
| --- | --- |
| `index.html` | Page layout: header, date range, tabs and each view's markup |
| `styles.css` | All styles, light and dark theme |
| `app.js` | Entry point: loads the data, header stats, date brush, tab switching, and the Vibes, Network and Over time views |
| `chapters.js` | Chapters tab: life chapters, places and trips, the songs that stuck and the evidence for why; the helpers behind the chapter strip in Over time, the Network filter and the Now Playing details |
| `habits.js` | Habits tab: hour × weekday grid, summary numbers, calendar |
| `repeat.js` | On repeat tab: overall hooked score, songs you got hooked on, replay frequency (scoring functions are pure and tested) |
| `poster.js` | Poster tab: Aurora, Year rings and Constellation styles, PNG / SVG export |
| `recs.js` | For you tab: vibe cards and playlists from your own history |
| `nowplaying.js` | Full-screen Now Playing light show, audio analysis, live graphs |
| `spotify.js` | Spotify Web API login (PKCE), saving playlists, now-playing fallback |
| `dj.js` | DJ tab: decks, mixer, crate, recording, DJ light show |
| `djworker.js` | Web Worker for tempo, key and waveform analysis and key-lock time-stretching |
| `setup.js` | ⚙ setup panel: import an export, show what the graph was built from, save a Client ID |
| `util.js` | Shared helpers: event bus, formatting, vibe colors, name matching, local storage |

## Tests

| Path | What it is |
| --- | --- |
| `tests/test_queue.py` | Play queue against a faked Spotify desktop app |
| `tests/test_import.py` | Importing an export over HTTP into a throwaway copy of the project |
| `tests/test_djworker.mjs` | Tempo, beat grid, key and time-stretch on the generated test tracks |
| `tests/test_setlist.mjs` | DJ playlist logic: harmonic mixing, matching owned files, set lists |
| `tests/test_repeat.mjs` | On repeat: what the pipeline counts and how songs and listening are scored |
| `tests/test_chapters.py` | Chapters against the sample's made-up life: chapter breaks, homes, work, trips, trip songs, no IP addresses in the output, exports without locations |

## Docs and images

| Path | What it is |
| --- | --- |
| `docs/INSTRUCTIONS.md` | Step-by-step setup, running and using the app |
| `docs/FILE-STRUCTURE.md` | This file |
| `screenshots/` | Images used in the README, captured from sample data |

## Created when you run it (gitignored)

| Path | What it is |
| --- | --- |
| `.venv/` | Python environment for the pipeline |
| `config.json` | Your Spotify Client ID and music folder |
| `data/raw/` | Your Spotify export, private input that never leaves the machine |
| `data/sample/`, `data/sample_big/` | Fictional exports from `make_sample_data.py` |
| `data/graph_data.json` | Aggregates for every view, including chapters and places, loaded first |
| `data/history_index.json` | Per-song and per-artist play histories for Now Playing, For you, On repeat and Chapters |
| `data/test_audio/` | Tracks from `make_test_audio.py` |
