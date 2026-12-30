"""Original art directions and output dimensions, independent of a reference channel."""

from typing import Literal

VisualStyle = Literal["series", "flat_2d", "sticker"]
VideoFormat = Literal["portrait", "landscape"]
AnimationMode = Literal["still", "limited_2d"]

FLAT_2D = (
    "Original hand-drawn 2D story cartoon. Clear dark ink outlines, flat muted colors, simple expressive faces, "
    "readable rounded silhouettes, minimal shading, restrained paper texture. Character proportions follow the "
    "brief and reference. Backgrounds use simplified ink architecture and broad color areas, coherent perspective "
    "and historically appropriate Vietnamese details. No cream sticker border, photorealism, 3D rendering, "
    "logos, text or copies of any existing channel's characters."
)
STICKER = (
    "Original warm illustrated 2D sticker characters, cream outline, approximately three-head proportions, "
    "earth pink, wood brown and sage colors, gentle warm shading; painted environments with coherent perspective."
)


def direction(preset, series_style):
    return {"flat_2d": FLAT_2D, "sticker": STICKER}.get(preset, series_style)


def dimensions(format):
    return (1920, 1080) if format == "landscape" else (1080, 1920)
