"""Speech activity comes from the saved PCM waveform, never invented word/phoneme timing."""

import array
import math
import sys
import wave

from .models import SpeechWindow


def speech_windows(audio, root, fps=30):
    windows, offset = [], 0
    allowed = (root / "artifacts").resolve()
    for segment in audio:
        source = (root / segment.path).resolve()
        if not source.is_relative_to(allowed):
            raise ValueError("Âm thanh diễn xuất phải nằm trong thư mục artifacts")
        with wave.open(str(source), "rb") as reader:
            if reader.getsampwidth() != 2:
                raise ValueError("Đo hoạt động lời nói cần WAV PCM 16 bit")
            rate, channels = reader.getframerate(), reader.getnchannels()
            block = max(1, round(rate * 0.06))
            levels, cursor = [], 0
            while raw := reader.readframes(block):
                values = array.array("h", raw)
                if sys.byteorder != "little":
                    values.byteswap()
                count = len(values) // channels
                rms = math.sqrt(sum(v * v for v in values) / max(1, len(values)))
                levels.append((cursor / rate, (cursor + count) / rate, rms))
                cursor += count
        threshold = max(120, max((v[2] for v in levels), default=0) * 0.08)
        for start, end, rms in levels:
            if rms <= threshold:
                continue
            start, end = offset / fps + start, min(offset / fps + segment.duration, offset / fps + end)
            if end <= start:
                continue
            if windows and windows[-1].speaker_id == segment.speaker_id and start - windows[-1].end < 0.035:
                windows[-1].end = end
            else:
                windows.append(SpeechWindow(start=start, end=end, speaker_id=segment.speaker_id))
        offset += max(1, math.ceil(segment.duration * fps))
    return windows
