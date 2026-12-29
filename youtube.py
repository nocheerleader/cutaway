"""Fetch a single public video stream and its timed text. No profile or cookies."""

from pathlib import Path
import re
import shutil
import sys
from urllib.parse import parse_qs, urlsplit

from captions import parse


def video_id(link):
    parts = urlsplit(link.strip() if "://" in link else "https://" + link.strip())
    host = parts.hostname or ""
    path = parts.path.strip("/").split("/")
    key = ""
    if parts.scheme in ("https", "http"):
        if host in {"youtu.be", "www.youtu.be"}:
            key = path[0]
        if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
            if path == ["watch"]:
                key = parse_qs(parts.query).get("v", [""])[0]
            elif len(path) == 2 and path[0] in ("embed", "shorts", "live"):
                key = path[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
        raise ValueError("Paste a link to one YouTube video or Short.")
    return key


def tracks(info):
    manual = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}
    # Prefer English subtitles, then the original audio language. Avoid the
    # hundreds of translated auto-caption variants returned by YouTube.
    for table, auto in [(manual, False), (automatic, True)]:
        keys = sorted(table, key=lambda k: (k != "en-orig", k != "en"))
        for key in keys:
            if key in ("en", "en-orig", "en-US", "en-GB"):
                yield key, auto, table[key]
    for table, auto in [(manual, False), (automatic, True)]:
        for key in sorted(table, key=lambda k: not k.endswith("-orig")):
            if key in ("live_chat", "en", "en-orig", "en-US", "en-GB"):
                continue
            if not auto or key.endswith("-orig") or key == info.get("language"):
                yield key, auto, table[key]


def read_track(client, info):
    attempts = 0
    for lang, auto, files in tracks(info):
        for fmt in ("json3", "vtt", "srt"):
            track = next((f for f in files if f.get("ext") == fmt), None)
            if not track:
                continue
            try:
                data = track.get("data")
                if data is None:
                    with client.urlopen(track["url"]) as response:
                        data = response.read().decode("utf-8-sig")
                items = parse(data, fmt, rolling=auto and fmt == "vtt")
                return items, lang.removesuffix("-orig").upper() + (" · Auto captions" if auto else " · Captions")
            except Exception as exc:
                # A second format may work when YouTube returns empty data.
                print(f"Caption track {lang} ({fmt}): {type(exc).__name__}")
                attempts += 1
                if attempts >= 3:
                    raise ValueError("YouTube didn't return readable captions. Try again later or use local files.") from exc
    raise ValueError("No usable captions on this video. Try another link or pair a local video with subtitles.")


def fetch(key, folder, report):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    def progress(event):
        total = event.get("total_bytes") or event.get("total_bytes_estimate")
        if total:
            report("Reading the video", 15 + min(35, int(35 * event.get("downloaded_bytes", 0) / total)))

    node = Path(sys.executable).parent.parent / "node/bin/node.exe"
    runtime = str(node) if node.is_file() else shutil.which("node")
    opts = {
        "format": "bv[height<=720][protocol=https]/bv[height<=720]/wv",
        "noplaylist": True, "cachedir": False, "quiet": True, "noprogress": True,
        "outtmpl": str(folder / "source.%(ext)s"),
        "socket_timeout": 20, "retries": 2, "fragment_retries": 2,
        "progress_hooks": [progress], "overwrites": True,
        "extractor_args": {"youtube": {"skip": ["translated_subs"]}},
    }
    if runtime:
        opts["js_runtimes"] = {"node": {"path": runtime}}
    url = "https://www.youtube.com/watch?v=" + key
    try:
        with YoutubeDL(opts) as client:
            report("Finding captions", 5)
            info = client.extract_info(url, download=False)
            if info.get("is_live") or info.get("is_upcoming"):
                raise ValueError("Choose a finished video instead of a live stream.")
            items, label = read_track(client, info)
            report("Reading the video", 15)
            client.process_info(info)
            video = Path(client.prepare_filename(info))
            if not video.is_file():
                raise ValueError("The video stream wasn't available. Try a local video with subtitles.")
            return video, {
                "title": info.get("title") or key, "channel": info.get("channel") or info.get("uploader") or "YouTube",
                "url": url, "duration": info.get("duration") or 0, "track": label, "cues": items,
            }
    except DownloadError as exc:
        raise ValueError("YouTube couldn't provide that video. Check the link and try a public, captioned video or use local files.") from exc
