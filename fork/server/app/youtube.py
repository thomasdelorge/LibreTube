"""Transcripts, in the language of the video, and chapters from YouTube."""

import json
import re
from collections.abc import Iterator

import httpx
from youtube_transcript_api import (
    AgeRestricted,
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    VideoUnplayable,
    YouTubeTranscriptApi,
)


class NoTranscript(Exception):
    """This video has no transcript. Trying again is useless."""


class TranscriptError(Exception):
    """YouTube refused or failed. Trying again later may work."""


class ChaptersError(Exception):
    """YouTube refused, failed or changed its pages."""


def _markers(node: object) -> Iterator[dict]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "macroMarkersListItemRenderer":
                yield value
            else:
                yield from _markers(value)
    elif isinstance(node, list):
        for value in node:
            yield from _markers(value)


def parse_chapters(page: str) -> list[dict]:
    data = re.search(r"var ytInitialData = (\{.*?\});</script>", page, re.DOTALL)
    if not data:
        raise ChaptersError
    chapters = {}  # the page holds the list several times
    try:
        for marker in _markers(json.loads(data[1])):
            start = int(marker["onTap"]["watchEndpoint"].get("startTimeSeconds", 0))
            chapters.setdefault(start, str(marker["title"]["simpleText"]))
    except (ValueError, KeyError, TypeError) as error:
        raise ChaptersError from error
    return [{"start": start, "title": title} for start, title in sorted(chapters.items())]


def fetch_chapters(video_id: str) -> list[dict]:
    try:
        response = httpx.get(
            "https://www.youtube.com/watch",
            params={"v": video_id, "hl": "fr"},
            cookies={"SOCS": "CAI"},  # skips the consent page
            timeout=5,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise ChaptersError from error
    return parse_chapters(response.text)


def fetch_transcript(video_id: str) -> tuple[str, list[dict]]:
    try:
        available = list(YouTubeTranscriptApi().list(video_id))
        if not available:
            raise NoTranscript
        # YouTube generates captions in the spoken language; the same language written by hand is better
        spoken = next((t.language_code.split("-")[0] for t in available if t.is_generated), None)
        manual = [t for t in available if not t.is_generated]
        best = next((t for t in manual if t.language_code.split("-")[0] == spoken), None)
        best = best or next((t for t in available if t.is_generated), manual[0] if manual else available[0])
        segments = [
            {"start": int(s.start), "text": " ".join(s.text.split())} for s in best.fetch() if s.text.strip()
        ]
    except (
        NoTranscriptFound,
        TranscriptsDisabled,
        VideoUnavailable,
        VideoUnplayable,
        AgeRestricted,
    ) as error:
        raise NoTranscript from error
    except (CouldNotRetrieveTranscript, OSError) as error:
        raise TranscriptError(type(error).__name__) from error
    if not segments:
        raise NoTranscript
    return best.language_code, segments


def merge(segments: list[dict], seconds: int = 30) -> list[dict]:
    """Join short captions into readable paragraphs of about `seconds`."""
    merged: list[dict] = []
    for segment in segments:
        if merged and segment["start"] - merged[-1]["start"] < seconds:
            merged[-1]["text"] += " " + segment["text"]
        else:
            merged.append(dict(segment))
    return merged
