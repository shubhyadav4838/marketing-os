"""Central Instagram delivery, safe-zone, and pacing constants."""

from __future__ import annotations

from typing import Final

# Reels (9:16) delivery specification
REEL_WIDTH: Final[int] = 1080
REEL_HEIGHT: Final[int] = 1920
REEL_ASPECT_RATIO: Final[str] = "9:16"
REEL_FPS: Final[int] = 30
REEL_VIDEO_CODEC: Final[str] = "h264"
REEL_PIXEL_FORMAT: Final[str] = "yuv420p"
REEL_AUDIO_CODEC: Final[str] = "aac"
REEL_AUDIO_SAMPLE_RATE_HZ: Final[int] = 48_000
REEL_TARGET_LUFS: Final[float] = -14.0
REEL_LUFS_TOLERANCE: Final[float] = 2.5
REEL_TRUE_PEAK_MAX_DBTP: Final[float] = -1.0
REEL_DURATION_TOLERANCE_SEC: Final[float] = 1.5
REEL_MAX_EDGE_SILENCE_SEC: Final[float] = 1.5
REEL_DURATION_RANGE_SEC: Final[tuple[float, float]] = (25.0, 45.0)

# Carousels & single posts (4:5)
CAROUSEL_WIDTH: Final[int] = 1080
CAROUSEL_HEIGHT: Final[int] = 1350
CAROUSEL_ASPECT_RATIO: Final[str] = "4:5"
CAROUSEL_SLIDE_RANGE: Final[tuple[int, int]] = (6, 9)

# Instagram Reels UI overlay safe margins (fractions of canvas)
SAFE_MARGIN_TOP_PCT: Final[float] = 0.14
SAFE_MARGIN_BOTTOM_PCT: Final[float] = 0.20
SAFE_MARGIN_RIGHT_PCT: Final[float] = 0.15

# Script pacing, caption, and asset thresholds
MAX_WORDS_PER_SEC: Final[float] = 2.8
TARGET_WORDS_PER_SEC_RANGE: Final[tuple[float, float]] = (2.2, 2.7)
MAX_CAPTION_WORDS_PER_BURST: Final[int] = 6
MIN_IMAGE_BYTES: Final[int] = 10_240


def reel_safe_box(width: int = REEL_WIDTH, height: int = REEL_HEIGHT) -> dict[str, int]:
    """Return usable pixel bounds clear of Instagram Reels UI overlays."""
    top = round(height * SAFE_MARGIN_TOP_PCT)
    bottom = round(height * (1.0 - SAFE_MARGIN_BOTTOM_PCT))
    right = round(width * (1.0 - SAFE_MARGIN_RIGHT_PCT))
    return {
        "x_min": 0,
        "x_max": right,
        "y_min": top,
        "y_max": bottom,
        "safe_width": right,
        "safe_height": bottom - top,
    }
