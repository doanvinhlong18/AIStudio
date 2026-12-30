import copy
import json

import pytest

from studio.environment_prompt import encode, fit_environment_prompt


def brief():
    return {
        "environment": {
            "name": "Bờ ao",
            "region": "Bắc Bộ",
            "period": "Cổ tích cách điệu",
            "brief": "Làng quê Việt Nam có sân đất và mái ngói.",
        },
        "art_direction": {
            "style": "Tranh vẽ có chiều sâu.",
            "palette": ["#aabbcc"],
            "materials": ["Gỗ và đất."],
            "avoid": ["Không vật dụng hiện đại."],
        },
        "layout": {
            "dimensions_m": [8, 10, 6],
            "actor_area": [0.15, 0.55, 0.7, 0.35],
            "object_columns": ["id", "position_m", "footprint_m", "height_m", "material"],
            "objects": [["house", [1.6, 8.2], [5.6, 1.7], 3.2, "Gỗ tự nhiên"]],
        },
        "camera": {"id": "main", "height_m": 1.4},
        "lighting": {"id": "day", "key_direction": "left"},
        "correction": "Giữ đúng mái ngói, khoảng sân và vị trí cửa; sửa riêng ánh sáng.",
        "prop_specifications": [{"id": "shoes", "dimensions_m": [0.24, 0.1, 0.11], "shape": "Đôi hài thêu"}],
        "invariants": "Giữ nguyên bố trí và ngoại hình đã chốt.",
    }


@pytest.mark.parametrize("length", [5899, 5900, 5928, 6200, 12000])
def test_real_character_budget_handles_boundary_and_large_prose_without_losing_geometry(length):
    value = brief()
    initial = len(encode(value))
    value["environment"]["brief"] += (" mô tả" * (length - initial + 1))[: length - initial]
    assert len(encode(value)) == length
    original = copy.deepcopy(value)
    result = fit_environment_prompt(value)
    assert len(result) <= 5900
    decoded = json.loads(result)
    for field in ("layout", "camera", "lighting", "correction", "invariants", "prop_specifications"):
        assert decoded[field] == original[field]
    for field in ("name", "region", "period"):
        assert decoded["environment"][field] == original["environment"][field]
    assert value == original


def test_repair_instructions_and_subject_details_are_preserved_in_full():
    value = brief()
    value["correction"] = "Sửa mái ngói theo ảnh nguồn và giữ nguyên cột, cửa, sân. " * 17
    value["environment"]["brief"] = "Mô tả thiết kế gốc có nhiều chi tiết lặp lại. " * 120
    value["art_direction"]["composition"] = "Giữ khoảng sân cho nhân vật. " * 40
    result = json.loads(fit_environment_prompt(value))
    assert result["correction"] == value["correction"]
    assert result["prop_specifications"] == value["prop_specifications"]
    assert result["layout"] == value["layout"]


def test_short_prompt_is_identical_and_impossible_protected_data_is_not_silently_truncated():
    value = brief()
    assert fit_environment_prompt(value) == encode(value)
    value["correction"] = "x" * 6000
    with pytest.raises(ValueError, match="dữ liệu bắt buộc"):
        fit_environment_prompt(value)
