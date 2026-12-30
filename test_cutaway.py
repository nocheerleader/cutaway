"""Repeatable checks with no network access. Run python -m unittest -v."""

from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import app
import captions
import frames
import youtube


class CaptionTests(unittest.TestCase):
    def test_json3_keeps_repetition(self):
        raw = {"events": [
            {"tStartMs": 50, "dDurationMs": 500, "segs": [{"utf8": "No,"}, {"utf8": " no!"}]},
            {"tStartMs": 550, "segs": [{"utf8": "\n"}]},
            {"tStartMs": 600, "dDurationMs": 500, "segs": [{"utf8": "No, no!"}]},
            {"tStartMs": 1100, "dDurationMs": 900, "segs": [{"utf8": "[laughter]"}]},
        ]}
        result = captions.parse(json.dumps(raw), "json3", rolling=True)
        self.assertEqual([x["text"] for x in result], ["No, no!", "No, no!", "[laughter]"])
        self.assertEqual(result[-1]["end"], 2)

    def test_multiline_manual_srt(self):
        data = "1\r\n00:00:01,100 --> 00:00:02,300\r\n<i>Look</i> &amp;\r\nlisten.\r\n\r\n2\r\n00:00:02,300 --> 00:00:04,000\r\nlisten."
        result = captions.parse(data, "srt")
        self.assertEqual([s["text"] for s in result], ["Look & listen.", "listen."])
        self.assertAlmostEqual(result[0]["end"], 2.3)

    def test_rolling(self):
        data = ("WEBVTT\n\n00:01.000 --> 00:03.000\nhello\n\n"
                "00:03.000 --> 00:04.000\nhello\nthere<00:03.100><c> friend</c>\n\n"
                "00:04.000 --> 00:04.010\nthere friend\n\n"
                "00:04.010 --> 00:05.000\nthere friend\ngoodbye")
        self.assertEqual([c["text"] for c in captions.parse(data, "vtt", True)], ["hello", "there friend", "goodbye"])

    def test_empty(self):
        with self.assertRaisesRegex(ValueError, "No timed text"):
            captions.parse("WEBVTT\n\n", "vtt")

    def test_links(self):
        key = "jNQXAC9IVRw"
        for link in ("youtu.be/" + key + "?t=2", "https://m.youtube.com/watch?v=" + key + "&list=abc",
                     "https://youtube.com/shorts/" + key):
            self.assertEqual(youtube.video_id(link), key)
        for link in ("file:///etc", "https://youtube.com.invalid/watch?v=" + key, "youtube.com/playlist?list=abc"):
            with self.assertRaises(ValueError):
                youtube.video_id(link)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(app, "LIBRARY", self.root))
        self.first = self.create_page("a" * 32)
        self.second = self.create_page("b" * 32)
        self.server = self.enterContext(app.LocalServer(("127.0.0.1", 0), app.Handler))
        Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def create_page(self, key):
        folder = self.root / key
        folder.mkdir()
        (folder / "00001.jpg").write_bytes(b"example")
        data = {"id": key, "title": "Same title", "duration": 7, "channel": "Example",
                "track": "EN", "frames": [{"file": "00001.jpg"}]}
        (folder / "page.json").write_text(json.dumps(data))
        return folder

    def request_delete(self, key, **headers):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        try:
            client.request("DELETE", "/api/library/" + key, headers={"X-Cutaway": "1", **headers})
            response = client.getresponse()
            response.read()
            return response.status
        finally:
            client.close()

    def test_delete_only_selected_page(self):
        exported = self.root / "saved.html"
        exported.write_text("export")
        self.assertEqual(self.request_delete(self.first.name), 200)
        self.assertFalse(self.first.exists())
        self.assertEqual([item["id"] for item in app.catalogue()], [self.second.name])
        self.assertTrue((self.second / "00001.jpg").exists())
        self.assertEqual(exported.read_text(), "export")
        self.assertEqual(self.request_delete(self.first.name), 200)

    def test_reject_bad_requests_and_unrelated_files(self):
        key = self.first.name
        self.assertEqual(self.request_delete(key, Origin="https://example.org"), 403)
        self.assertEqual(self.request_delete(key, **{"X-Cutaway": ""}), 403)
        self.assertEqual(self.request_delete("../" + key), 404)
        extra = self.first / "notes.txt"
        extra.write_text("keep")
        self.assertEqual(self.request_delete(key), 409)
        self.assertTrue(extra.exists())
        self.assertTrue((self.first / "00001.jpg").exists())
        self.assertEqual(len(app.catalogue()), 2)


class SceneTests(unittest.TestCase):
    def test_static(self):
        frame = frames.np.zeros((36, 64, 3), dtype="uint8")
        frame[:, :32] = 120
        self.assertEqual(frames.select([frame] * 360, []), [(0, 1)])

    def test_silent_cut(self):
        from imageio_ffmpeg import get_ffmpeg_exe
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source = directory / "silent.mp4"
            # A 3-second blue cutaway entirely inside a caption gap.
            args = [get_ffmpeg_exe(), "-loglevel", "error"]
            for color in ["yellow", "blue", "yellow"]:
                args.extend(["-f", "lavfi", "-i", f"color={color}:s=256x144:d=3:r=12,drawbox=x=40:y=10:w=80:h=100:color=white:t=fill"])
            subprocess.run(args + ["-filter_complex", "concat=n=3:v=1:a=0", "-c:v", "libx264", str(source)], check=True)
            cues = [captions.cue(0, 2, "Watch this."), captions.cue(6.5, 9, "Oops.")]
            meta = {"cues": cues.copy(), "duration": 0}
            frames.extract(source, directory, meta, lambda *args: None)
            shown = [f for f in meta["frames"] if f["level"] <= 2]
            self.assertEqual([int(f["at"] // 3) for f in shown], [0, 1, 2])
            self.assertTrue(all((directory / f["file"]).stat().st_size for f in shown))
            self.assertEqual(meta["cues"], cues)

    def test_many_frames_expression(self):
        from imageio_ffmpeg import get_ffmpeg_exe
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source = directory / "many.mp4"
            subprocess.run([get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi",
                            "-i", "color=blue:s=64x36:d=50:r=3", "-c:v", "libx264",
                            "-preset", "ultrafast", str(source)], check=True)
            picks = [(i, 3) for i in range(150)]
            meta = {"cues": [], "duration": 50}
            with patch.object(frames, "select", return_value=picks):
                frames.extract(source, directory, meta, lambda *args: None)
            self.assertEqual(len(meta["frames"]), 150)
            self.assertTrue((directory / "00150.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
