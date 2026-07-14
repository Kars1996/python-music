# Sonder - Local Music Player

Hi all, this is a simple python only local-first music player.
It's purely a test repo to get some practice in the things my next
open source repo will be tackling which sould be coming out the next day after this
repo is created!

The setup is really easy so I got an AI to write it out. I would strongly advise
**against** using this code unedited in production. I've cleaned up development stuff
but it's still not really suited for being scaled in any way shape or form.

**Note**: with many tracks it starts to get laggy so plz keep that in mind again.

## Setup

```bash
pip install -r requirements.txt
python app.py
```

Requires Python 3.9+. Tested on Windows.

## Using it

- **Scan Folder** (bottom of sidebar) — pick a folder and it recursively finds
  every `.mp3` / `.flac` file inside, reads title/artist/album/track number/
  cover art from the file's tags, and adds it to your library. Files without
  tags fall back to using the filename as the title. Re-scanning the same
  folder updates existing entries instead of duplicating them.
- **Library** — your whole collection. Double-click a track to play it (this
  loads the whole visible list into the queue starting from that track).
  Right-click a track for more options (play now, add to queue, add to a
  playlist, remove from library).
- **Playlists** — click `+` next to "PLAYLISTS" in the sidebar to create one.
  Add tracks via the right-click menu on any track. Drag rows up/down inside
  a playlist to reorder them — order is saved automatically.
- **Queue** — shows what's playing next. Drag to reorder, click the `✕` to
  remove a track, double-click to jump to it.
- **Player bar** — play/pause, previous/next, shuffle, repeat (off → repeat
  all → repeat one), a seek bar you can drag, and volume.

## Files

| File | Purpose |
|---|---|
| `app.py` | Main window, layout, and all UI logic |
| `database.py` | SQLite schema + queries (tracks, playlists, queue) |
| `scanner.py` | Walks folders, reads tags via `mutagen` |
| `player.py` | Playback engine wrapping `pygame.mixer.music` |
| `track_list.py` | Reusable scrollable/draggable track list widget |
| `theme.py` | Colors, fonts, spacing (purple accent dark theme) |

`library.db` is created next to `app.py` on first run — that's your whole
library and playlist data. Back it up if you want to keep it.

## Notes

- Only `.mp3` and `.flac` are scanned, by design.
- If a file gets moved or deleted after being added, the player marks it as
  missing (shown grayed out with a "(file missing)" tag) rather than crashing,
  and skips it automatically during playback.
