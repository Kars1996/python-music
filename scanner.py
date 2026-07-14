import os
from mutagen.id3 import ID3
from mutagen.flac import FLAC
from mutagen.mp3 import EasyMP3

SUPPORTED_EXTENSIONS = {".mp3", ".flac"}


def find_audio_files(root_folder):
    for dirpath, _dirnames, filenames in os.walk(root_folder):
        for name in filenames:
            ext = os.path.splitext(name)[1].lower()
            if ext in SUPPORTED_EXTENSIONS:
                yield os.path.join(dirpath, name)


def _first(value, default=""):
    if not value:
        return default
    if isinstance(value, (list, tuple)):
        return str(value[0]) if value else default
    return str(value)


def _extract_track_no(raw):
    """Handles formats like '3', '3/12'."""
    if not raw:
        return 0
    raw = str(raw)
    raw = raw.split("/")[0].strip()
    try:
        return int(raw)
    except ValueError:
        return 0


def _extract_cover_mp3(path):
    try:
        tags = ID3(path)
        for key in tags.keys():
            if key.startswith("APIC"):
                return tags[key].data
    except Exception:
        pass
    return None


def _extract_cover_flac(path):
    try:
        audio = FLAC(path)
        if audio.pictures:
            return audio.pictures[0].data
    except Exception:
        pass
    return None


def extract_metadata(path):
    ext = os.path.splitext(path)[1].lower()
    filename_title = os.path.splitext(os.path.basename(path))[0]

    title = filename_title
    artist = "Unknown Artist"
    album = "Unknown Album"
    genre = ""
    track_no = 0
    duration = 0.0
    cover_art = None

    try:
        if ext == ".mp3":
            audio = EasyMP3(path)
            title = _first(audio.get("title"), filename_title)
            artist = _first(audio.get("artist"), "Unknown Artist")
            album = _first(audio.get("album"), "Unknown Album")
            genre = _first(audio.get("genre"), "")
            track_no = _extract_track_no(_first(audio.get("tracknumber"), "0"))
            duration = float(audio.info.length) if audio.info else 0.0
            cover_art = _extract_cover_mp3(path)
        elif ext == ".flac":
            audio = FLAC(path)
            title = _first(audio.get("title"), filename_title)
            artist = _first(audio.get("artist"), "Unknown Artist")
            album = _first(audio.get("album"), "Unknown Album")
            genre = _first(audio.get("genre"), "")
            track_no = _extract_track_no(_first(audio.get("tracknumber"), "0"))
            duration = float(audio.info.length) if audio.info else 0.0
            cover_art = _extract_cover_flac(path)
    except Exception:
        # Corrupt/unreadable tags
        pass

    if not title:
        title = filename_title

    return {
        "path": path,
        "title": title,
        "artist": artist or "Unknown Artist",
        "album": album or "Unknown Album",
        "genre": genre or "",
        "track_no": track_no,
        "duration": duration,
        "cover_art": cover_art,
    }


def scan_folder(root_folder, progress_callback=None):
    files = list(find_audio_files(root_folder))
    total = len(files)
    results = []
    for i, path in enumerate(files, start=1):
        meta = extract_metadata(path)
        results.append(meta)
        if progress_callback:
            progress_callback(i, total, os.path.basename(path))
    return results
