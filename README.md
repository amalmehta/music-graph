# Music Graph

Your Spotify listening history, turned into something you can explore, print and play with. Runs entirely on your own machine.

![The light show running off a live DJ mix: both decks' colors in the aurora, the frequency ring reacting to the audio](screenshots/14-dj-lightshow.png)

## Run it

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
```

```bash
python3 server.py --open
```

That opens <http://127.0.0.1:8765>. Drop the zip Spotify sent you onto the page and it builds your graph there — there is no second terminal step.

**To get the zip:** request your **Extended streaming history** at [spotify.com/account/privacy](https://www.spotify.com/account/privacy/). Ask for the extended one, not the basic one; Spotify can take up to 30 days to send it.

**No export yet?** `.venv/bin/python make_sample_data.py && .venv/bin/python build_data.py --sample` fills it with made-up listening so you can look around.

Step-by-step setup, running and use are in **[docs/INSTRUCTIONS.md](docs/INSTRUCTIONS.md)**, and what's where in the repo is in **[docs/FILE-STRUCTURE.md](docs/FILE-STRUCTURE.md)**. Setup details, the DJ reference and how everything is computed are in the **[guide](GUIDE.md)**. The **[project brief](spotify_graph.md)** records every decision and what's been verified.

---

## Your data

The ⚙ in the header takes the zip Spotify sent you, runs the build and shows the log as it goes. It also says what the graph was built from and how long ago, so you know whether you are looking at something stale. Pasting a Spotify Client ID here turns on Play and Save.

![The setup panel, having just built a graph from an export](screenshots/17-import.png)

## Vibes

Artists you play in the same sessions are grouped into "vibes", named by when you play them. Arcs show what bridges one vibe to another, and the panel says why: how often you switch mid-session, which direction you drift, and the song you usually cross over on.

![Vibes](screenshots/1-vibes.png)

## Network

The same artists as a web of co-listening. Links that cross between vibes are drawn in both vibes' colors, and "Bridges only" fades everything that stays inside one vibe. "Songs that stuck" rings the artists behind the songs that stayed with you.

![Network](screenshots/2-network.png)

## Over time

A streamgraph of your top artists, or of your vibes, month by month, with the chapters of your life along the top. Drag across the bar at the top of any view to zoom into a period, or click a chapter; every view follows that range.

![Over time](screenshots/3-over-time.png)

## Chapters

Which songs stuck with you, and why. Your history is split into chapters where your place or your music changed: a move abroad, a new home, a shift in what you played. Places come from the networks your plays came from, so home, work and trips show up without anything being looked up; rename them to what they were. Below the chapters, every song that stayed with you gets a lifeline, a dot for each month you played it.

Click a song for the evidence: when and where you found it, how many chapters it lasted through, the long breaks it came back from, the day you had it on repeat, how often you went back to replay it, the trip it was the soundtrack of. Click a chapter or a place for its anthems, the songs played a lot there and mostly there.

![Chapters, with one song's reasons for sticking](screenshots/19-chapters.png)

## Habits

When you listen, hour by hour across the week, with your peak outlined. Below it: biggest day, longest streak, share of days with music, weekend share, and a calendar where every square is a day.

![Habits](screenshots/6-habits.png)

## On repeat

How often you replay songs, and whether you're hooked. Your listening as a whole gets a level, from *Casual* through *Into it* and *Hooked* to *On a loop*, built from your daily dose, days without music, streaks, binge days, late nights, replays and whether it's rising lately. Below that: the songs that had the strongest grip, with their busiest week, longest run back to back, how long the spell lasted and whether you then dropped them, and how many songs you play once versus a hundred times. It reads patterns, not feelings, so it's a mirror rather than a diagnosis.

![On repeat](screenshots/18-on-repeat.png)

## Poster

Give it a title, pick a style, colors, paper and whether to label it, then export at PNG (3000 × 4242) or SVG — big enough to print at A3.

![Poster](screenshots/16-poster-tab.png)

| Aurora | Year rings | Constellation |
| --- | --- | --- |
| ![](screenshots/11-poster-aurora.png) | ![](screenshots/7-poster.png) | ![](screenshots/10-poster-constellation.png) |

Aurora is the light show as a print. Year rings give one ring per year and one bar per day, with beads on the days your vibes crossed over. Constellation places your artists as stars, linked by co-listening.

## For you

Pick a vibe and get a playlist built from your own history: songs you love that fit the mood. The slider moves between rediscovery and current favorites, and every song says why it was picked. Play it through Spotify on this Mac, or save it as a private playlist.

![For you](screenshots/4-for-you.png)

## Now Playing

When a song plays, the page becomes a full-screen light show in the album's colors. It reacts to the actual sound through your mic (or BlackHole), and shows where the song sits in your taste map and your history with it: which of your chapters you played it in, and why it stuck.

![Now Playing](screenshots/now-playing.png)

## DJ

Two decks for audio files you own — Spotify's audio is protected, so it can't be mixed here. BPM and key detection, beat sync with key lock, loops, hot cues, EQ, filters, crossfader, and WAV recording of your mix.

The crate also opens your Spotify playlists: each track says whether you own the audio, shows its BPM and key, and flags whether it mixes harmonically with the one above it. Tracks you don't own play through the Spotify desktop app so you can still audition them. When you're done, the set you played saves back to Spotify as a private playlist.

![DJ decks](screenshots/13-dj-synced.png)

The light show at the top of this page is a live mix: both decks' colors in the aurora, both waveforms and the crossfader on screen.

## Light and dark

The whole app follows your system theme, and the toggle in the header overrides it. `?theme=dark` or `?theme=light` opens it either way.

![The vibes map in dark mode](screenshots/15-vibes-dark.png)

## Privacy

Everything runs locally. Your export never leaves the machine: `data/raw/` and the generated `data/*.json` are gitignored, the IP addresses in it are only used to tell your places apart and are never written out or looked up, the server only listens on `127.0.0.1` and refuses requests from other sites, and Spotify login tokens stay in your browser.

## Requirements

macOS (the Now Playing and crate features use AppleScript and Spotlight), Python 3.12 for the pipeline, Python 3 for the server, and a Chromium-based browser or Safari. No build step, no framework.

## License

MIT — see [LICENSE](LICENSE).
