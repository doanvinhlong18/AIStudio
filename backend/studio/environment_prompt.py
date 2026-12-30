"""Budget descriptive prose without dropping scene geometry or repair instructions."""

from copy import deepcopy
import json

MAX_PROMPT_CHARS = 5900


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def shorten(text, limit):
    prefix = text[: limit - 1]
    if " " in prefix:
        prefix = prefix.rsplit(" ", 1)[0]
    return prefix.rstrip(" ,;:") + "…"


def fit_environment_prompt(brief, limit=MAX_PROMPT_CHARS):
    value = deepcopy(brief)
    # Exact object IDs, placement/size, camera, lighting, prop specifications and the
    # requested correction are protected. Only the supplementary prose is budgeted.
    prose = [(value.get("environment", {}), "brief", 120)]
    direction = value.get("art_direction", {})
    for name in ("style", "linework", "composition", "lighting", "character_harmony", "detail_budget"):
        prose.append((direction, name, 35 if name == "detail_budget" else 50))
    for name in ("materials", "avoid"):
        items = direction.get(name, [])
        for index in range(len(items)):
            prose.append((items, index, 25))
    prompt = encode(value)
    while len(prompt) > limit:
        choices = [
            (container, key, minimum)
            for container, key, minimum in prose
            if (key in container if isinstance(container, dict) else key < len(container))
            and isinstance(container[key], str)
            and len(container[key]) > minimum
        ]
        if not choices:
            raise ValueError(
                "Bố trí và yêu cầu sửa có quá nhiều dữ liệu bắt buộc để đưa vào một ảnh; cần tự tinh gọn thiết kế trước khi tạo hình."
            )
        container, key, minimum = max(choices, key=lambda item: len(item[0][item[1]]) - item[2])
        container[key] = shorten(container[key], max(minimum, len(container[key]) - (len(prompt) - limit)))
        prompt = encode(value)
    return prompt
