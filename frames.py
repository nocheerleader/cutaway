"""Sample the picture independently of the transcript, then render only the chosen frames."""

from bisect import bisect_left, insort
from pathlib import Path
import subprocess

import numpy as np

RATE = 3
WIDTH, HEIGHT = 64, 36
SAMPLE = f"fps={RATE}:start_time=0:round=up"


def command(source):
    from imageio_ffmpeg import get_ffmpeg_exe
    return [
        get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin",
        "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm,avi",
        "-threads", "4", "-i", str(source), "-an", "-sn", "-dn",
    ]


def samples(video, duration, report):
    args = command(video) + ["-vf", SAMPLE + f",scale={WIDTH}:{HEIGHT}:flags=area",
                             "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    size = WIDTH * HEIGHT * 3
    frames = []
    with subprocess.Popen(args, stdout=subprocess.PIPE) as proc:
        while data := proc.stdout.read(size):
            if len(data) != size:
                break
            frames.append(np.frombuffer(data, np.uint8).reshape(HEIGHT, WIDTH, 3))
            if len(frames) % 30 == 0 and duration:
                report("Looking for scene changes", 51 + min(29, int(29 * len(frames) / (RATE * duration))))
    if proc.returncode or not frames:
        raise ValueError("Couldn't read the picture. Try a standard MP4 or WebM video.")
    return frames


def difference(a, b):
    # Average colour change plus the fraction of the picture that changed.
    diff = np.abs(a.astype(np.int16) - b).mean(axis=2)
    return diff.mean() + 30 * (diff > 28).mean()


def select(frames, cues):
    """Return nested sets. Looser settings add frames without replacing earlier choices."""
    count = len(frames)
    spoken = np.zeros(count, dtype=bool)
    for cue in cues:
        spoken[int(cue["start"] * RATE):int(cue["end"] * RATE) + 1] = True

    change = [0.] + [difference(a, b) for a, b in zip(frames, frames[1:])]
    quality = []
    for f in frames:
        gray = f.mean(axis=2)
        detail = np.abs(np.diff(gray, axis=1)).mean() + np.abs(np.diff(gray, axis=0)).mean()
        # Very dark, washed out or plain transition frames rarely read well.
        quality.append(min(1., detail / 18) * min(1., gray.std() / 20))

    usable = [i for i, q in enumerate(quality) if q > .055] or list(range(count))
    first = max((i for i in usable if i < usable[0] + RATE),
                key=lambda i: quality[i] - .003 * i)
    chosen = [first]
    levels = {first: 1}

    def cut_strength(i):
        return max(change[max(0, i-2):i+1])

    def priority(i):
        # Favour settled frames up to 2/3 second after a cut, and give
        # scenes without captions a chance even when dialogue is dense.
        cut = cut_strength(i)
        motion = change[min(i+1, count-1)]
        return (min(cut, 100) + 12) * (.55 + quality[i]) * (1 if spoken[i] else 1.5) / (1 + motion / 55)

    ranked = sorted((i for i in usable if i > first), key=priority, reverse=True)
    # Minimum spacing and minimum change from neighbouring retained pictures.
    # A static shot can run indefinitely. There is no periodic screenshot quota.
    # Pool neighbouring pixels so small camera shakes don't look like cuts.
    pooled = [f.reshape(6, 6, 8, 8, 3).mean(axis=(1, 3)).astype(np.uint8) for f in frames]
    for level, gap, threshold in [(1, 18, 48), (2, 7, 29), (3, 3, 14)]:
        for i in ranked:
            pos = bisect_left(chosen, i)
            adjacent = chosen[pos-1:pos+1]
            spacing = gap
            if cut_strength(i) > 65:
                spacing = {1: 9, 2: 2, 3: 1}[level]
            if min(abs(i-j) for j in adjacent) < spacing * RATE:
                continue
            if any(difference(pooled[i], pooled[j]) < threshold for j in adjacent):
                continue
            insort(chosen, i)
            levels[i] = level
    return [(i, levels[i]) for i in chosen]


def select_expression(indices):
    # Balance the sum tree so long videos stay well under FFmpeg's parser depth limit.
    if len(indices) == 1:
        return f"eq(n,{indices[0]})"
    mid = len(indices) // 2
    return f"({select_expression(indices[:mid])}+{select_expression(indices[mid:])})"


def extract(source, dest, meta, report):
    report("Looking for scene changes", 51)
    frames = samples(source, meta["duration"], report)
    report("Choosing stills", 81)
    picks = select(frames, meta["cues"])
    meta["duration"] = meta["duration"] or round(len(frames) / RATE, 2)
    del frames
    report("Saving the pictures", 89)
    # Use a filter file so a long video won't hit Windows' command-line limit.
    script = Path(source).parent / "frames.txt"
    expression = select_expression([i for i, _ in picks])
    script.write_text(SAMPLE + ",select='" + expression +
                      "',scale=w='min(1152,iw)':h='min(960,ih)':force_original_aspect_ratio=decrease,setsar=1",
                      encoding="ascii")
    args = command(source) + ["-/filter:v", str(script), "-fps_mode", "vfr",
                              "-q:v", "3", "-threads", "3", str(dest / "%05d.jpg")]
    subprocess.run(args, check=True)
    pictures = []
    for idx, (frame, level) in enumerate(picks, 1):
        name = f"{idx:05d}.jpg"
        if not (dest / name).is_file():
            raise ValueError("An image could not be extracted from this video.")
        pictures.append({"at": round(frame / RATE, 3), "level": level, "file": name})
    meta["frames"] = pictures
