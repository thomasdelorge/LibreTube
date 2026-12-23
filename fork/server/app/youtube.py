"""Transcripts from YouTube, in the language of the video."""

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
