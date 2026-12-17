"""Extract transparent RGBA crest PNG from the uploaded club crest and sample its hex palette."""

from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC_PATH = ROOT / "brand/logos/crest_original.jpg"
OUT_PATH = ROOT / "brand/logos/crest.png"
PREVIEW_PATH = ROOT / "work/qc/crest_preview.png"


def extract_crest(src: Path, out: Path) -> Image.Image:
    """Remove exterior gray background via border-seeded flood-fill with clean edge anti-aliasing."""
    rgba = Image.open(src).convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    h, w, _ = arr.shape

    rgb = arr[:, :, :3].astype(np.int16)
    sat = rgb.max(axis=2) - rgb.min(axis=2)
    lum = rgb.mean(axis=2)

    # Exterior neutral gray + outer light-gray contour halo (stops at vivid green shield edge).
    is_bg_candidate = (sat <= 24) & (lum >= 135) & (lum <= 228)

    bg_mask = np.zeros((h, w), dtype=bool)
    queue: deque[tuple[int, int]] = deque()

    for x in range(w):
        for y in (0, h - 1):
            if is_bg_candidate[y, x] and not bg_mask[y, x]:
                bg_mask[y, x] = True
                queue.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if is_bg_candidate[y, x] and not bg_mask[y, x]:
                bg_mask[y, x] = True
                queue.append((y, x))

    while queue:
        cy, cx = queue.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not bg_mask[ny, nx] and is_bg_candidate[ny, nx]:
                bg_mask[ny, nx] = True
                queue.append((ny, nx))

    alpha = np.where(bg_mask, 0, 255).astype(np.uint8)

    # Soften 1-2 px boundary ring adjacent to exterior background and despill neutral gray fringe.
    up = np.pad(bg_mask[:-1, :], ((1, 0), (0, 0)), constant_values=True)
    dn = np.pad(bg_mask[1:, :], ((0, 1), (0, 0)), constant_values=True)
    lt = np.pad(bg_mask[:, :-1], ((0, 0), (1, 0)), constant_values=True)
    rt = np.pad(bg_mask[:, 1:], ((0, 0), (0, 1)), constant_values=True)
    adj_bg = (~bg_mask) & (up | dn | lt | rt)

    # Also detect second-ring edge pixels that are low-sat gray-green mixes on the outer edge.
    edge_sat = sat[adj_bg]
    edge_alpha = np.clip((edge_sat.astype(np.float32) - 18.0) / 42.0, 0.25, 1.0) * 255.0
    alpha[adj_bg] = edge_alpha.astype(np.uint8)

    # Slight green despill on semi-transparent boundary pixels so dark backgrounds show zero gray halo.
    out_rgb = arr[:, :, :3].copy()
    ys, xs = np.where(adj_bg & (alpha < 245))
    for y, x in zip(ys, xs):
        r, g, b = out_rgb[y, x]
        if g >= r and g >= b:
            # Push neutral gray component toward saturated shield green.
            out_rgb[y, x, 0] = min(int(r), int(g * 0.45))
            out_rgb[y, x, 2] = min(int(b), int(g * 0.65))

    result = np.dstack([out_rgb, alpha])
    fg_ys, fg_xs = np.where(alpha > 0)
    y0, y1 = int(fg_ys.min()), int(fg_ys.max()) + 1
    x0, x1 = int(fg_xs.min()), int(fg_xs.max()) + 1

    cropped = Image.fromarray(result[y0:y1, x0:x1], mode="RGBA")
    pad = 16
    padded = Image.new("RGBA", (cropped.width + pad * 2, cropped.height + pad * 2), (0, 0, 0, 0))
    padded.paste(cropped, (pad, pad), cropped)
    out.parent.mkdir(parents=True, exist_ok=True)
    padded.save(out)
    return padded


def to_hex(rgb_triplet: np.ndarray) -> str:
    r, g, b = [int(round(v)) for v in rgb_triplet]
    return f"#{r:02X}{g:02X}{b:02X}"


def sample_brand_palette(crest: Image.Image) -> dict[str, str]:
    """Sample median hex colors for green, red, blue, and gold elements of the crest."""
    arr = np.array(crest, dtype=np.uint8)
    fg = arr[arr[:, :, 3] > 230][:, :3].astype(np.int16)
    r, g, b = fg[:, 0], fg[:, 1], fg[:, 2]

    green_mask = (g > 100) & (g > r + 45) & (g > b + 20)
    red_mask = (r > 150) & (g < 80) & (b < 80)
    blue_mask = (b > 130) & (r < 80) & (g > 60)
    gold_mask = (r > 180) & (g > 120) & (g < 210) & (b < 70)

    return {
        "brand_green": to_hex(np.median(fg[green_mask], axis=0)),
        "brand_red": to_hex(np.median(fg[red_mask], axis=0)),
        "brand_blue": to_hex(np.median(fg[blue_mask], axis=0)),
        "brand_gold": to_hex(np.median(fg[gold_mask], axis=0)),
    }


def make_preview(crest: Image.Image, preview_out: Path) -> None:
    """Save a side-by-side preview over dark jersey/court and bright warm court backgrounds."""
    thumb_h = 540
    thumb_w = int(round(crest.width * (thumb_h / crest.height)))
    resized = crest.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)

    pad = 40
    panel_w = thumb_w + pad * 2
    panel_h = thumb_h + pad * 2

    canvas = Image.new("RGBA", (panel_w * 2, panel_h), (0, 0, 0, 255))
    dark_panel = Image.new("RGBA", (panel_w, panel_h), (24, 24, 24, 255))
    warm_panel = Image.new("RGBA", (panel_w, panel_h), (217, 140, 74, 255))

    dark_panel.paste(resized, (pad, pad), resized)
    warm_panel.paste(resized, (pad, pad), resized)

    canvas.paste(dark_panel, (0, 0))
    canvas.paste(warm_panel, (panel_w, 0))
    preview_out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(preview_out, quality=92)


def main() -> None:
    crest = extract_crest(SRC_PATH, OUT_PATH)
    palette = sample_brand_palette(crest)
    make_preview(crest, PREVIEW_PATH)
    print(f"Saved transparent crest: {OUT_PATH} ({crest.width}x{crest.height})")
    print(f"Saved verification preview: {PREVIEW_PATH}")
    for k, v in palette.items():
        print(f"  {k:<12}: {v}")


if __name__ == "__main__":
    main()
