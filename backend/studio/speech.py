"""Ordered narration/dialogue without assigning the offscreen narrator to an actor."""

from .models import SpeechTurn
import math

NARRATOR_ID = "narrator"
NARRATOR_KEY = "__studio_narrator__"


def spoken_turns(scene):
    if scene.speech:
        return scene.speech
    if scene.narration.strip():
        return [SpeechTurn(speaker_id=None, text=scene.narration)]
    return scene.dialogue


def dialogue_turns(scene):
    return [t for t in spoken_turns(scene) if t.speaker_id is not None]


def has_narration(scene):
    return any(t.speaker_id is None for t in spoken_turns(scene))


def audio_beats(segments, fps=30):
    cursor, beats = 0, []
    for audio in segments:
        end = cursor + max(1, math.ceil(audio.duration * fps))
        beats.append(
            {"speaker_id": audio.speaker_id, "text": audio.text, "start": cursor / fps, "end": end / fps}
        )
        cursor = end
    return beats
