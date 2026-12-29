"""Cutaway, a single-user reader on loopback. Start with python app.py."""

from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import threading
import traceback
from urllib.parse import unquote, urlsplit
import uuid
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".packages"))
import captions
import frames
import youtube

LIBRARY = ROOT / "library"
STATIC = ROOT / "web"
lock = threading.Lock()
status = {"state": "idle"}


def report(message, percent):
    global status
    status = {"state": "working", "message": message, "percent": percent}


def catalogue():
    pages = []
    for path in LIBRARY.glob("*/page.json"):
        if not re.fullmatch("[a-f0-9]{32}", path.parent.name):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["id"] != path.parent.name:
                continue
            pages.append({key: data[key] for key in ("id", "title", "duration", "channel", "track")}
                         | {"cover": data["frames"][0]["file"], "saved": path.stat().st_mtime})
        except (OSError, ValueError, KeyError, IndexError):
            continue
    return sorted(pages, key=lambda p: p["saved"], reverse=True)


def delete_page(page_id):
    """Delete only generated files in the selected library folder."""
    if not re.fullmatch("[a-f0-9]{32}", page_id):
        raise ValueError("Invalid page ID")
    folder = LIBRARY / page_id
    if folder.resolve() != LIBRARY.resolve() / page_id:
        raise ValueError("Unexpected library folder")
    manifest = folder / "page.json"
    if manifest.is_symlink():
        raise ValueError("Unexpected page file")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data["id"] != page_id:
        raise ValueError("Mismatched page ID")
    names = {frame["file"] for frame in data["frames"]}
    pictures = [path for path in folder.iterdir() if path != manifest]
    if any(p.name not in names or not re.fullmatch(r"\d{5,}\.jpg", p.name)
           or p.is_symlink() or not p.is_file() for p in pictures):
        raise ValueError("Unexpected library contents")
    for picture in pictures:
        picture.unlink()
    manifest.unlink()
    folder.rmdir()


def convert(workspace, key, local):
    global status
    try:
        with workspace as name:
            folder = Path(name)
            source, meta = local or youtube.fetch(key, folder, report)
            dest = folder / "page"
            dest.mkdir()
            frames.extract(source, dest, meta, report)
            page_id = uuid.uuid4().hex
            meta["id"] = page_id
            (dest / "page.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            # Only the complete page enters the library. The temporary copy of
            # the stream goes away with the working directory.
            dest.rename(LIBRARY / page_id)
        status = {"state": "ready", "id": page_id}
    except ValueError as exc:
        status = {"state": "error", "message": str(exc)}
    except Exception:
        traceback.print_exc()
        status = {"state": "error", "message": "Couldn't finish that page. Check the video and available disk space, then try again."}
    finally:
        lock.release()


def local_input(handler, size, folder):
    # The request body is a short UTF-8 caption file followed by a video.
    amount = int(handler.headers.get("X-Caption-Length", "0"))
    if not 0 < amount < size or amount > 16 * 1024 * 1024:
        raise ValueError("Select a video and a non-empty VTT or SRT caption file under 16 MB.")
    text = handler.rfile.read(amount).decode("utf-8-sig")
    items = captions.parse(text, "vtt", rolling="<c>" in text and "Kind: captions" in text)
    title = unquote(handler.headers.get("X-Video-Title", "Local video")).strip()
    source = folder / "source.video"
    remaining = size - amount
    with source.open("wb") as fp:
        while remaining:
            data = handler.rfile.read(min(1024 * 1024, remaining))
            if not data:
                raise ValueError("The video was interrupted. Try again.")
            fp.write(data)
            remaining -= len(data)
    return source, {"title": title or "Local video", "channel": "Local video", "url": "",
                    "track": "Imported captions", "duration": 0, "cues": items}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def headers_for(self, code, mime, size):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store" if mime.startswith("application/json") else "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()

    def reply(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.headers_for(code, "application/json", len(data))
        self.wfile.write(data)

    def trusted(self):
        host = f"127.0.0.1:{self.server.server_port}"
        origin = self.headers.get("Origin", "http://" + host)
        return self.headers.get("Host") == host and origin == "http://" + host

    def do_GET(self):
        if not self.trusted():
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path == "/api/library":
            return self.reply(catalogue())
        if path == "/api/status":
            return self.reply(status)
        if path in ("/", "/style.css", "/app.js", "/stills.svg", "/mark.svg"):
            file = STATIC / (path[1:] or "index.html")
        elif re.fullmatch(r"/library/[a-f0-9]{32}/(page\.json|\d{5,}\.jpg)", path):
            file = LIBRARY / path.removeprefix("/library/")
        else:
            return self.send_error(404)
        if not file.is_file():
            return self.send_error(404)
        with file.open("rb") as fp:
            mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            self.headers_for(200, mime, file.stat().st_size)
            shutil.copyfileobj(fp, self.wfile)

    def do_DELETE(self):
        if not self.trusted() or self.headers.get("X-Cutaway") != "1":
            return self.send_error(403)
        match = re.fullmatch(r"/api/library/([a-f0-9]{32})", self.path)
        if not match:
            return self.send_error(404)
        try:
            delete_page(match[1])
        except FileNotFoundError:
            if (LIBRARY / match[1]).exists():
                return self.reply({"message": "The saved page is incomplete. Refresh the library and try again."}, 409)
        except (ValueError, TypeError, KeyError):
            return self.reply({"message": "Cutaway found unexpected files in this page’s folder and left it alone."}, 409)
        except OSError:
            return self.reply({"message": "Couldn't delete this page. Close any open files from its folder and try again."}, 500)
        self.reply({"deleted": match[1]})

    def do_POST(self):
        global status
        if not self.trusted() or self.headers.get("X-Cutaway") != "1":
            return self.send_error(403)
        if self.path not in ("/api/youtube", "/api/local"):
            return self.send_error(404)
        if not lock.acquire(blocking=False):
            return self.reply({"message": "A page is already being made. Please wait for it to finish."}, 409)
        workspace = None
        try:
            report("Preparing your video", 2)
            workspace = TemporaryDirectory(dir=LIBRARY, prefix=".work-")
            size = int(self.headers.get("Content-Length", "0"))
            key = local = None
            if self.path == "/api/youtube":
                if not 0 < size <= 8192:
                    raise ValueError("Paste a link to one YouTube video.")
                key = youtube.video_id(self.rfile.read(size).decode())
            else:
                local = local_input(self, size, Path(workspace.name))
            threading.Thread(target=convert, args=(workspace, key, local)).start()
        except Exception as exc:
            if workspace:
                workspace.cleanup()
            message = str(exc) if isinstance(exc, ValueError) else "Could not open the video."
            status = {"state": "error", "message": message}
            lock.release()
            return self.reply(status, 400)
        self.reply({"started": True}, 202)


class LocalServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR permits multiple active listeners on one port.
    allow_reuse_address = os.name != "nt"


def running(port):
    client = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        client.request("GET", "/")
        return b"<title>Cutaway</title>" in client.getresponse().read(4096)
    except (OSError, HTTPException):
        return False
    finally:
        client.close()


def main():
    LIBRARY.mkdir(exist_ok=True)
    port = int(os.environ.get("CUTAWAY_PORT", "8765"))
    try:
        listener = LocalServer(("127.0.0.1", port), Handler)
    except OSError:
        address = f"http://127.0.0.1:{port}/"
        if not running(port):
            raise RuntimeError(f"Port {port} is already in use. Choose a different CUTAWAY_PORT.")
        print(f"Cutaway is already running at {address}")
        if "--no-browser" not in sys.argv:
            webbrowser.open(address)
        return
    with listener as server:
        address = f"http://127.0.0.1:{server.server_port}/"
        print(f"Cutaway is running at {address}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
