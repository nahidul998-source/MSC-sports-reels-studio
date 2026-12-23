"""Generate 3 calibrated 33x33x33 skin-protected 3D LUTs and a visual trio comparison proof."""

from __future__ import annotations

import colorsys
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LUT_DIR = ROOT / "presets/luts"
TRIO_PREVIEW_PATH = ROOT / "work/qc/lut_trio_preview.png"
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

HLG_SDR = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 0.0
    t = clamp((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def hue_dist_deg(h1: float, h2: float) -> float:
    d = abs(h1 - h2) % 360.0
    return 360.0 - d if d > 180.0 else d


def gaussian_hue(h_deg: float, center_deg: float, sigma_deg: float) -> float:
    d = hue_dist_deg(h_deg, center_deg)
    return math.exp(-(d * d) / (2.0 * sigma_deg * sigma_deg))


def scurve(x: float, pivot: float, shadow_pow: float, mid_pow: float, hi_start: float, hi_roll: float) -> float:
    x = clamp(x)
    if x < pivot:
        t = clamp(x / pivot)
        curved = pivot * (t ** shadow_pow)
    elif x <= hi_start:
        span = hi_start - pivot
        t = clamp((x - pivot) / span)
        curved = pivot + span * (t ** mid_pow)
    else:
        span = 1.0 - hi_start
        t = clamp((x - hi_start) / span)
        curved = hi_start + span * (1.0 - (1.0 - t) ** hi_roll)
    return clamp(curved)


def transform_indoor_broadcast(r: float, g: float, b: float) -> tuple[float, float, float]:
    """Clean FIVB / Volleyball World bright broadcast indoor look with skin protection."""
    curve = lambda x: scurve(x, 0.45, 1.13, 0.96, 0.80, 1.20)
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if luma > 1e-5:
        ls = curve(luma) / luma
        rc, gc, bc = clamp(0.75 * r * ls + 0.25 * curve(r)), clamp(0.75 * g * ls + 0.25 * curve(g)), clamp(0.75 * b * ls + 0.25 * curve(b))
    else:
        rc, gc, bc = r, g, b

    h, s, v = colorsys.rgb_to_hsv(rc, gc, bc)
    hd = h * 360.0

    skin = gaussian_hue(hd, 22.0, 11.0) * smoothstep(0.10, 0.20, s) * (1.0 - smoothstep(0.48, 0.64, s)) * smoothstep(0.12, 0.22, v) * (1.0 - smoothstep(0.74, 0.90, v))
    floor = gaussian_hue(hd, 28.0, 11.0) * smoothstep(0.54, 0.72, s) * smoothstep(0.25, 0.45, v)
    green = gaussian_hue(hd, 142.0, 26.0) * smoothstep(0.16, 0.34, s) * smoothstep(0.10, 0.26, v)
    red = gaussian_hue(hd, 354.0, 15.0) * smoothstep(0.42, 0.62, s) * smoothstep(0.12, 0.28, v)

    if skin > 1e-4:
        diff = ((22.0 - hd + 180.0) % 360.0) - 180.0
        hd = (hd + 0.20 * skin * diff) % 360.0
        s *= (1.0 - 0.06 * skin)
        if v < 0.48:
            v = clamp(v + 0.012 * skin * (1.0 - v / 0.48))
    if floor > 1e-4:
        s *= (1.0 - 0.13 * floor)
        v = clamp(v * (1.0 - 0.03 * floor))
    if green > 1e-4:
        s = clamp(s * (1.0 + 0.12 * green))
        v = clamp(v * (1.0 - 0.04 * green))
    if red > 1e-4:
        s = clamp(s * (1.0 + 0.10 * red))
        v = clamp(v * (1.0 - 0.03 * red))

    non_skin = (1.0 - skin) * (1.0 - floor * 0.7)
    vib = non_skin * smoothstep(0.06, 0.20, s) * (1.0 - smoothstep(0.65, 0.90, s))
    s = clamp(s * (1.0 + 0.06 * vib))

    ro, go, bo = colorsys.hsv_to_rgb(hd / 360.0, clamp(s), clamp(v))
    shad = 1.0 - smoothstep(0.04, 0.25, luma)
    if shad > 1e-4:
        ro, go, bo = clamp(ro - 0.010 * shad), clamp(go + 0.002 * shad), clamp(bo + 0.016 * shad)
    return ro, go, bo


def transform_moody_arena_cinema(r: float, g: float, b: float) -> tuple[float, float, float]:
    """High-drama dark arena hype look: deep shadow crush, cool slate gym shadows, tamed floor, warm skin pop."""
    curve = lambda x: scurve(x, 0.42, 1.24, 0.97, 0.78, 1.26)
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if luma > 1e-5:
        ls = curve(luma) / luma
        rc, gc, bc = clamp(0.76 * r * ls + 0.24 * curve(r)), clamp(0.76 * g * ls + 0.24 * curve(g)), clamp(0.76 * b * ls + 0.24 * curve(b))
    else:
        rc, gc, bc = r, g, b

    h, s, v = colorsys.rgb_to_hsv(rc, gc, bc)
    hd = h * 360.0

    skin = gaussian_hue(hd, 23.0, 11.5) * smoothstep(0.10, 0.20, s) * (1.0 - smoothstep(0.48, 0.64, s)) * smoothstep(0.12, 0.22, v) * (1.0 - smoothstep(0.76, 0.92, v))
    floor = gaussian_hue(hd, 28.0, 12.0) * smoothstep(0.52, 0.70, s) * smoothstep(0.24, 0.44, v)
    green = gaussian_hue(hd, 142.0, 26.0) * smoothstep(0.14, 0.32, s) * smoothstep(0.08, 0.24, v)
    red = gaussian_hue(hd, 354.0, 15.0) * smoothstep(0.40, 0.60, s) * smoothstep(0.10, 0.26, v)

    # Protect warm athletic skin while taming excessive orange/magenta gym spill
    if skin > 1e-4:
        diff = ((23.0 - hd + 180.0) % 360.0) - 180.0
        hd = (hd + 0.22 * skin * diff) % 360.0
        s *= (1.0 - 0.05 * skin)
        v = clamp(v + 0.022 * skin * (1.0 - smoothstep(0.55, 0.85, v)))

    # Stronger floor taming so athletes leap off the dark moody court
    if floor > 1e-4:
        s *= (1.0 - 0.22 * floor)
        v = clamp(v * (1.0 - 0.07 * floor))

    # Rich club emerald & crimson jersey pop
    if green > 1e-4:
        s = clamp(s * (1.0 + 0.16 * green))
        v = clamp(v * (1.0 - 0.02 * green))
    if red > 1e-4:
        s = clamp(s * (1.0 + 0.14 * red))

    # Subtle cool moody desaturation on neutral background concrete/metal
    bg_neut = (1.0 - skin) * (1.0 - green) * (1.0 - red) * (1.0 - smoothstep(0.28, 0.48, s))
    s *= (1.0 - 0.12 * bg_neut)

    ro, go, bo = colorsys.hsv_to_rgb(hd / 360.0, clamp(s), clamp(v))
    # Cooler moody slate-blue shadows tapered strictly below luma 0.30
    shad = 1.0 - smoothstep(0.05, 0.30, luma)
    if shad > 1e-4:
        ro, go, bo = clamp(ro - 0.016 * shad), clamp(go + 0.002 * shad), clamp(bo + 0.026 * shad)
    return ro, go, bo


def transform_sunlit_outdoor(r: float, g: float, b: float) -> tuple[float, float, float]:
    """Daylight / beach volleyball look: soft highlight roll-off, crisp sky blues, warm golden skin."""
    curve = lambda x: scurve(x, 0.46, 1.08, 0.98, 0.74, 1.32)
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if luma > 1e-5:
        ls = curve(luma) / luma
        rc, gc, bc = clamp(0.75 * r * ls + 0.25 * curve(r)), clamp(0.75 * g * ls + 0.25 * curve(g)), clamp(0.75 * b * ls + 0.25 * curve(b))
    else:
        rc, gc, bc = r, g, b

    h, s, v = colorsys.rgb_to_hsv(rc, gc, bc)
    hd = h * 360.0

    skin = gaussian_hue(hd, 25.0, 12.0) * smoothstep(0.10, 0.20, s) * (1.0 - smoothstep(0.48, 0.64, s)) * smoothstep(0.12, 0.22, v) * (1.0 - smoothstep(0.75, 0.92, v))
    sky_blue = gaussian_hue(hd, 210.0, 26.0) * smoothstep(0.16, 0.38, s)
    green = gaussian_hue(hd, 140.0, 26.0) * smoothstep(0.16, 0.34, s)

    if skin > 1e-4:
        diff = ((25.0 - hd + 180.0) % 360.0) - 180.0
        hd = (hd + 0.18 * skin * diff) % 360.0
        s *= (1.0 - 0.05 * skin)
    if sky_blue > 1e-4:
        s = clamp(s * (1.0 + 0.14 * sky_blue))
    if green > 1e-4:
        s = clamp(s * (1.0 + 0.10 * green))

    ro, go, bo = colorsys.hsv_to_rgb(hd / 360.0, clamp(s), clamp(v))
    # Gentle sunlit warmth in upper midtones while keeping bright whites clean
    hi_warm = smoothstep(0.42, 0.68, luma) * (1.0 - smoothstep(0.80, 0.95, luma))
    if hi_warm > 1e-4:
        ro, bo = clamp(ro + 0.010 * hi_warm), clamp(bo - 0.008 * hi_warm)
    return ro, go, bo


LUTS = [
    ("msclub_pro_skin_indoor.cube", "Multifabs Pro Indoor Skin Sports LUT", transform_indoor_broadcast),
    ("msclub_moody_arena_cinema.cube", "Multifabs Moody Arena Cinema LUT", transform_moody_arena_cinema),
    ("msclub_sunlit_outdoor.cube", "Multifabs Sunlit Outdoor Sports LUT", transform_sunlit_outdoor),
]


def write_cube_lut(filename: str, title: str, fn, size: int = 33) -> Path:
    LUT_DIR.mkdir(parents=True, exist_ok=True)
    out = LUT_DIR / filename
    lines = [
        f'TITLE "{title}"',
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    denom = float(size - 1)
    for b_i in range(size):
        b = b_i / denom
        for g_i in range(size):
            g = g_i / denom
            for r_i in range(size):
                r = r_i / denom
                ro, go, bo = fn(r, g, b)
                lines.append(f"{ro:.6f} {go:.6f} {bo:.6f}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Generated 3D LUT ({size}^3): {out}")
    return out


def build_trio_preview() -> None:
    samples = [
        ("IMG_2943.MOV", 18.95, "#11 Portrait"),
        ("IMG_2938.MOV", 1.38, "Double Block"),
        ("IMG_2998.MOV", 16.50, "#8 Flying Spike"),
    ]
    cols_spec = [
        ("presets/luts/msclub_pro_skin_indoor.cube", "BROADCAST INDOOR"),
        ("presets/luts/msclub_moody_arena_cinema.cube", "MOODY ARENA CINEMA"),
        ("presets/luts/msclub_sunlit_outdoor.cube", "SUNLIT OUTDOOR"),
    ]
    tmp_dir = Path(tempfile.mkdtemp(prefix="lut_trio_"))
    try:
        rows = []
        for r_i, (clip_name, ts, slabel) in enumerate(samples):
            src = f"17 12/{clip_name}"
            col_files = []
            for c_i, (lut_rel, clabel) in enumerate(cols_spec):
                fout = tmp_dir / f"r{r_i}_c{c_i}.jpg"
                vf = (
                    f"scale=360:640:force_original_aspect_ratio=increase:flags=lanczos,crop=360:640,"
                    f"{HLG_SDR},lut3d={lut_rel},cas=strength=0.32,"
                    f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{clabel} | {slabel}':"
                    "x=10:y=10:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.75"
                )
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", src, "-map", "0:v:0", "-frames:v", "1", "-vf", vf, "-q:v", "2", str(fout)],
                    cwd=ROOT, check=True,
                )
                col_files.append(fout)
            row_out = tmp_dir / f"row_{r_i}.jpg"
            cmd_h = ["ffmpeg", "-y", "-v", "error"]
            for cf in col_files:
                cmd_h.extend(["-i", str(cf)])
            cmd_h.extend(["-filter_complex", "hstack=inputs=3", "-q:v", "2", str(row_out)])
            subprocess.run(cmd_h, cwd=ROOT, check=True)
            rows.append(row_out)

        cmd_v = ["ffmpeg", "-y", "-v", "error"]
        for rf in rows:
            cmd_v.extend(["-i", str(rf)])
        cmd_v.extend(["-filter_complex", "vstack=inputs=3", str(TRIO_PREVIEW_PATH)])
        subprocess.run(cmd_v, cwd=ROOT, check=True)
        print(f"Generated LUT trio preview: {TRIO_PREVIEW_PATH}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> int:
    for fname, title, fn in LUTS:
        write_cube_lut(fname, title, fn, 33)
    build_trio_preview()
    return 0


if __name__ == "__main__":
    sys.exit(main())
