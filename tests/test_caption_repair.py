import pytest
from pydantic import ValidationError

from studio.media import scene_timing
from studio.models import Actor, AudioSegment, PartRef, PropTrack


def segment(text, seconds, speaker=None):
    return AudioSegment(text=text, path="fixture.wav", duration=seconds, cache_key=text, speaker_id=speaker)


def test_short_trailing_word_is_rebalanced_without_changing_audio_duration_or_words():
    audio = [
        segment("Ngày xưa có một cô gái hiền lành sống cùng mẹ con Cám tên là", 4.1),
        segment("Tấm.", 0.23),
    ]
    cues, frames = scene_timing(audio)
    assert all(c.text.strip() != "Tấm." for c in cues)
    assert " ".join(" ".join(c.text.split()) for c in cues) == " ".join(a.text for a in audio)
    assert cues[0].start == 0 and cues[-1].end == frames / 30
    assert all(c.end - c.start >= 0.8 for c in cues)
    assert all(
        len(c.text.splitlines()) <= 2 and all(len(line) <= 30 for line in c.text.splitlines()) for c in cues
    )
    assert all(a.end == pytest.approx(b.start) for a, b in zip(cues, cues[1:]))


def test_caption_balancing_never_crosses_speaker_boundaries():
    cues, frames = scene_timing(
        [segment("Chị Tấm đang làm gì vậy?", 2, "cam"), segment("Chị đang chăm con cá bống.", 2, "tam")]
    )
    assert {c.speaker_id for c in cues} == {"cam", "tam"}
    assert all(c.end <= 2 for c in cues if c.speaker_id == "cam")
    assert all(c.start >= 2 for c in cues if c.speaker_id == "tam")
    assert frames == 120


def test_actor_and_prop_windows_reject_out_of_scene_or_overlapping_fades():
    Actor(character=PartRef(id="but"), visible_from=0.2, visible_until=0.8, fade_in=0.2, fade_out=0.2)
    PropTrack(asset=PartRef(id="bird"), visible_from=0, visible_until=0.2, fade_in=0.1)
    for fields in (
        {"visible_from": 0.9, "visible_until": 0.8},
        {"visible_from": 0.5, "visible_until": 1, "fade_in": 0.4, "fade_out": 0.4},
    ):
        with pytest.raises(ValidationError):
            Actor(character=PartRef(id="but"), **fields)
