"""Print an answer label that remains much lighter than a filled bubble."""

import cv2


def draw_option_watermark(image, label: str, x: int, y: int, diameter_px: float) -> None:
    if diameter_px < 8 or len(label) != 1:
        return
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = diameter_px * 0.36 / cv2.getTextSize(label, font, 1, 1)[0][1]
    (width, height), _ = cv2.getTextSize(label, font, scale, 1)
    # Keep both the glyph and any antialiasing well above the reader's dark-pixel cutoff.
    cv2.putText(image, label, (x - width // 2, y + height // 2), font, scale, (184, 184, 184), 1, cv2.LINE_AA)
