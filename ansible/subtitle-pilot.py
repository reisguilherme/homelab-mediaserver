"""Probe Jellyfin's text cache, never returning titles, paths, IDs or subtitles."""

from datetime import datetime
from http.client import HTTPConnection
import json
import re
import sys
import time
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo


def fetch(path, timeout=30):
    connection = HTTPConnection(origin.hostname, origin.port, timeout=timeout)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        return response.read()
    finally:
        connection.close()


def candidate(kind):
    for offset in range(0, 1000, 50):
        params = urlencode(dict(IncludeItemTypes=kind, Recursive="true", StartIndex=offset,
                                Fields="MediaSources,Path", Limit=50, SortBy="SortName"))
        items = json.loads(fetch("/Items?" + params))["Items"]
        for item in items:
            for source in item.get("MediaSources", []):
                path = source.get("Path", "")
                if not path.startswith("/data/media/"):
                    continue
                streams = source.get("MediaStreams", [])
                if kind == "Movie":
                    if "remux" not in path.lower() or not any(
                        s.get("Type") == "Video" and (s.get("Width") or 0) >= 3800 for s in streams
                    ):
                        continue
                eligible = [s for s in streams if s.get("Type") == "Subtitle"
                            and not s.get("IsExternal") and not s.get("IsForced")
                            and s.get("Codec", "").lower() in ("subrip", "srt", "ass", "ssa")]
                if eligible:
                    stream = min(eligible, key=lambda s: s.get("Language") not in ("por", "pt", "pt-BR"))
                    return item["Id"], source["Id"], stream
        if len(items) < 50:
            break
    raise LookupError("No supported sample")


def probe(kind):
    item, source, stream = candidate(kind)
    if not all(re.fullmatch("[0-9a-fA-F-]{32,36}", value) for value in (item, source)):
        raise ValueError("Unexpected sample ID")
    route = f"/Videos/{item}/{source}/Subtitles/{int(stream['Index'])}/Stream.vtt"
    elapsed = []
    for _ in range(2):
        hour = datetime.now(ZoneInfo("America/Sao_Paulo")).hour
        if hour in (2, 3, 4) or any(s.get("NowPlayingItem") for s in json.loads(fetch("/Sessions"))):
            raise RuntimeError("Playback or backup window")
        start = time.monotonic()
        payload = fetch(route, timeout=1800)
        elapsed.append(time.monotonic() - start)
        if b"WEBVTT" not in payload[:12] or b"-->" not in payload:
            raise ValueError("Invalid WebVTT stream")
    print(json.dumps(dict(kind=kind, codec=stream["Codec"], bytes=len(payload),
                          first_seconds=round(elapsed[0], 3), repeat_seconds=round(elapsed[1], 3))),
          flush=True)
    if elapsed[1] >= 2:
        raise TimeoutError("Cached stream exceeded two seconds")


if __name__ == "__main__":
    config = json.load(sys.stdin)
    origin, headers = urlsplit(config["origin"]), config["headers"]
    for item_type in ("Movie", "Episode"):
        try:
            probe(item_type)
        except Exception as error:
            print(json.dumps(dict(kind=item_type, error=type(error).__name__)), flush=True)
            raise
