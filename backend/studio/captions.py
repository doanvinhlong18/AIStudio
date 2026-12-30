"""Balance caption pages over measured audio without resynthesizing or shortening speech."""

import math

from .models import Cue


def wrap(words, width=30):
    lines, line = [], ""
    for word in words:
        if len(word) > width:
            return None
        if len(line) + bool(line) + len(word) > width:
            lines.append(line)
            line = ""
        line += (" " if line else "") + word
    if line:
        lines.append(line)
    return "\n".join(lines) if len(lines) <= 2 else None


def caption_timing(audio, fps=30):
    groups, cursor = [], 0
    for segment in audio:
        frames = max(1, math.ceil(segment.duration * fps))
        words = segment.text.split()
        if words:
            if not groups or groups[-1][0] != segment.speaker_id:
                groups.append((segment.speaker_id, []))
            total, used = sum(max(1, len(w)) for w in words), 0
            for word in words:
                start = (cursor + frames * used / total) / fps
                used += max(1, len(word))
                groups[-1][1].append((word, start, (cursor + frames * used / total) / fps))
        cursor += frames
    cues = []
    for speaker, words in groups:
        n = len(words)
        cost, following = [float("inf")] * (n + 1), [None] * n
        cost[n] = 0
        for i in range(n - 1, -1, -1):
            for j in range(i + 1, min(n, i + 60) + 1):
                text = wrap([v[0] for v in words[i:j]])
                if text is None:
                    break
                seconds = words[j - 1][2] - words[i][1]
                score = 1 + 80 * max(0, 1 - seconds) ** 2 + 2 * max(0, 3 - (j - i)) ** 2
                score += 0 if words[j - 1][0].endswith((".", "!", "?", ";", ":", ",")) else 0.4
                score += cost[j]
                if score < cost[i]:
                    cost[i], following[i] = score, (j, text)
        i = 0
        while i < n:
            if following[i] is None:
                raise ValueError("Một từ quá dài để hiển thị phụ đề")
            j, text = following[i]
            cues.append(Cue(text=text, start=words[i][1], end=words[j - 1][2], speaker_id=speaker))
            i = j
    return cues, cursor
