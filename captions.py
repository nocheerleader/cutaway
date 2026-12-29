"""Keep the source words in order. Image selection never edits these cues."""

import html
import json
import re


def cue(start, end, text):
    return {"start": round(start, 3), "end": round(max(start, end), 3),
            "text": " ".join(text.split())}


def json3(data):
    # A JSON3 event contains *new* words. A bare newline advances the caption
    # window. Repeated words, including entire repeated sentences, are real.
    result = []
    for event in json.loads(data).get("events", []):
        parts = event.get("segs", [])
        text = "".join(part.get("utf8", "") for part in parts)
        if text.strip():
            start = event.get("tStartMs", 0) / 1000
            result.append(cue(start, start + event.get("dDurationMs", 0) / 1000, text))
    return result


TIME = r"(?:\d+:)?\d{1,2}:\d{2}[.,]\d{3}"
TIMING = re.compile(rf"^({TIME})\s+-->\s+({TIME})")
TAG = re.compile(rf"<(?:{TIME}|/?(?:c|v|b|i|u|ruby|rt|lang|font)(?:[ .][^>]*)?)>", re.I)


def seconds(label):
    value = 0
    for item in label.replace(",", ".").split(":"):
        value = value * 60 + float(item)
    return value


def subtitles(data, rolling=False):
    """Read WebVTT and SRT. Only strip carried lines on rolling auto captions."""
    result = []
    previous = []
    for block in re.split(r"\n[ \t]*\n", data.lstrip("\ufeff").replace("\r", "")):
        lines = block.strip().splitlines()
        for i, line in enumerate(lines[:2]):
            match = TIMING.match(line.strip())
            if not match:
                continue
            start, end = map(seconds, match.groups())
            current = [html.unescape(TAG.sub("", row)).strip() for row in lines[i+1:]]
            new = current
            if rolling and result and start <= result[-1]["end"] + 0.1:
                for overlap in range(min(len(previous), len(current)), 0, -1):
                    if previous[-overlap:] == current[:overlap]:
                        new = current[overlap:]
                        break
            previous = current
            entry = cue(start, end, " ".join(new))
            if entry["text"]:
                result.append(entry)
            break
    return result


def parse(data, fmt, rolling=False):
    items = json3(data) if fmt == "json3" else subtitles(data, rolling)
    if not items:
        raise ValueError("No timed text found. Try another caption track or a VTT or SRT file.")
    return sorted(items, key=lambda item: item["start"])
