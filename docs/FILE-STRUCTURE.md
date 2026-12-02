# File structure

What's where. There is no build step: the page is plain HTML, CSS and JavaScript modules, served as-is by `server.py`, and the Python pipeline writes the two JSON files the page reads.

## Docs

| Path | What it is |
| --- | --- |
| `README.md` | The tour: what each view shows, with screenshots, and the quick start |
| `GUIDE.md` | Setup details, DJ reference, links that open a view, and how every number is computed |
| `spotify_graph.md` | The project brief: every decision, the architecture, and what has been verified |
| `docs/INSTRUCTIONS.md` | Set up, run and use it, step by step |
| `docs/FILE-STRUCTURE.md` | This file |
| `LICENSE` | MIT |

## Data pipeline (Python 3.12, in `.venv`)

| Path | What it is |
| --- | --- |
| `build_data.py` | Export → `data/graph_data.json` + `data/history_index.json`: cleaning, sessions, vibes, layouts, bridges, habits, and the chapters, places and songs that stuck |
| `make_sample_data.py` | Writes a fictional export in Spotify's exact format to `data/sample/`, with a made-up life (moves, trips, home and work networks) underneath |
| `make_test_audio.py` | Writes synthetic tracks with known tempo and key to `data/test_audio/`, for the DJ tests |
| `requirements.txt` | The pipeline's two dependencies: networkx and numpy |

## Server (Python standard library only)

| Path | What it is |
| --- | --- |
| `server.py` | Serves the page on 127.0.0.1, reads what the Spotify desktop app is playing, proxies album art, runs the play queue, imports an uploaded export, and serves the DJ crate |
| `config.example.json` | Template for `config.json`: Spotify Client ID and the DJ music folder |

## Web app

| Path | What it is |
| --- | --- |
| `index.html` | Page layout: header, date brush, tabs, every view's markup, Now Playing overlay, setup dialog |
| `styles.css` | All styles, light and dark theme |
| `app.js` | Loads the data, header stats, date brush, tabs; the Vibes, Network and Over time views; the shared side panel |
| `chapters.js` | Chapters tab: life chapters, places and trips, the songs that stuck and the evidence for why; one-line story for Now Playing |
| `habits.js` | Habits tab: hour × weekday grid, summary numbers, calendar |
| `poster.js` | Poster tab: Aurora, Year rings and Constellation, PNG and SVG export |
| `recs.js` | For you tab: vibe cards and playlists from your history |
| `nowplaying.js` | Now Playing: the light show, audio analysis, and the live taste-map and history graphs |
| `dj.js` | DJ tab: decks, mixer, crate, recording, DJ light-show mode |
| `djworker.js` | Web Worker for the DJ: tempo, beat grid, key, waveforms, key-lock time-stretch |
| `spotify.js` | Spotify Web API: PKCE login, saving playlists, now-playing fallback |
| `setup.js` | The ⚙ dialog: import an export, show what the graph was built from, save a Client ID |
| `util.js` | Shared helpers: event bus, formatting, vibe colors, name matching, local storage |

## Tests

| Path | What it is |
| --- | --- |
| `tests/test_chapters.py` | Chapters data against the sample's made-up life: chapter breaks, homes, work, trips, trip songs, no IP addresses in the output, exports without locations |
| `tests/test_queue.py` | The play queue against a faked Spotify |
| `tests/test_import.py` | Importing an export over HTTP into a throwaway copy of the project |
| `tests/test_djworker.mjs` | DJ tempo, beat grid and key detection against the generated test tracks |
| `tests/test_setlist.mjs` | Harmonic mixing, matching playlists to your files, and saved set lists |

## Folders

| Path | What it is |
| --- | --- |
| `data/raw/` | Your Spotify export (zip or folder). Private, never published, ignored by git |
| `data/sample/` | Generated sample export. Ignored by git |
| `data/graph_data.json` | Generated: aggregates for every view, vibes, bridges, habits, chapters and places. Ignored by git |
| `data/history_index.json` | Generated: per-song and per-artist play histories for Now Playing, For you and Chapters. Ignored by git |
| `data/sample_big/` | Optional heavy-listener-sized sample for speed checks (see the guide). Ignored by git |
| `data/test_audio/` | Generated DJ test tracks. Ignored by git |
| `screenshots/` | Images used in the README |
| `.venv/` | The pipeline's Python environment, made in step 1 of the instructions. Ignored by git |
| `config.json` | Your settings, written by the ⚙ dialog or copied from `config.example.json`. Ignored by git |
