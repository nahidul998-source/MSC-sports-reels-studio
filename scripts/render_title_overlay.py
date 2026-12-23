"""Render 1080x1920 transparent RGBA broadcast title + badge + scrim + crest overlay PNG via headless Edge."""

from __future__ import annotations

import base64
import html
import json
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND_CFG_PATH = ROOT / "brand/brand_config.json"
EDGE_EXE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
TECH_SPEC_RE = re.compile(r"\b(?:30|60|120)\s*fps\b|\b(?:4k|1080p|hdr)\b", re.IGNORECASE)
BANNED_PHRASE_RE = re.compile(r"match\s*day\s*highlights", re.IGNORECASE)


def assert_no_tech_specs(*texts: str) -> None:
    for t in texts:
        m = TECH_SPEC_RE.search(t or "")
        if m:
            raise ValueError(f"Technical spec '{m.group(0)}' is banned in overlay text: {t!r}")
        m2 = BANNED_PHRASE_RE.search(t or "")
        if m2:
            raise ValueError(f"Banned overlay phrase '{m2.group(0)}' found in overlay text: {t!r}")


def build_overlay_html(edl: dict, brand_cfg: dict) -> str:
    colors = brand_cfg.get("colors", {})
    text_light = colors.get("text_light", "#FFFFFF")
    accent = colors.get("accent_highlight", "#F8A41F")
    stroke_color = colors.get("text_stroke", "#000000")
    brand_green = colors.get("brand_green", "#03844B")
    brand_red = colors.get("brand_red", "#EA1B22")

    title_cfg = edl.get("title_overlay", {})
    brand_title_cfg = brand_cfg.get("overlays", {}).get("title", {})
    title_enabled = title_cfg.get("enabled", True)
    badge_allowed = bool(brand_title_cfg.get("badge_enabled", False))
    badge_raw = str(title_cfg.get("badge_text", "")) if badge_allowed else ""
    line1_raw = str(title_cfg.get("line1", ""))
    line2_raw = str(title_cfg.get("line2", ""))
    assert_no_tech_specs(badge_raw, line1_raw, line2_raw)
    badge_text = html.escape(badge_raw)
    top_scrim = bool(title_cfg.get("top_scrim", True))
    line1 = html.escape(line1_raw)
    accent_words = [str(w) for w in title_cfg.get("accent_words", []) if w]

    line2_html = html.escape(line2_raw)
    for w in accent_words:
        w_esc = html.escape(w)
        if w_esc in line2_html:
            line2_html = line2_html.replace(w_esc, f'<span class="accent">{w_esc}</span>')

    brand_overlay = edl.get("brand_overlay", {})
    use_crest = brand_overlay.get("use_crest_logo", True)
    crest_rel = brand_cfg.get("assets", {}).get("crest_logo", "brand/logos/crest.png")
    crest_path = ROOT / crest_rel
    crest_html = ""
    if use_crest and crest_path.is_file():
        b64 = base64.b64encode(crest_path.read_bytes()).decode("ascii")
        wm_cfg = brand_cfg.get("overlays", {}).get("watermark", {})
        if "crest_opacity" in brand_overlay:
            opacity = float(brand_overlay["crest_opacity"])
        else:
            opacity = max(float(wm_cfg.get("opacity", 0.78)), 0.78)
        crest_w = int(brand_overlay.get("crest_width_px", 124))
        crest_html = (
            f'<img class="crest" src="data:image/png;base64,{b64}" '
            f'style="opacity:{opacity:.3f};width:{crest_w}px;" alt="MS Club" />'
        )

    scrim_html = '<div class="top-scrim"></div>' if (title_enabled and top_scrim) else ""
    badge_html = f'<div class="badge">{badge_text}</div>' if (badge_allowed and badge_text) else ""
    title_top = "146px" if badge_html else "172px"

    title_html = ""
    if title_enabled and (line1 or line2_html or badge_html):
        title_html = f"""
        <div class="title-wrap" style="top:{title_top};">
          {badge_html}
          {f'<div class="line1">{line1}</div>' if line1 else ''}
          {f'<div class="line2">{line2_html}</div>' if line2_html else ''}
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    width: 1080px;
    height: 1920px;
    background: transparent !important;
    overflow: hidden;
  }}
  .top-scrim {{
    position: absolute;
    top: 0;
    left: 0;
    width: 1080px;
    height: 520px;
    background: linear-gradient(
      to bottom,
      rgba(6, 10, 14, 0.62) 0%,
      rgba(6, 10, 14, 0.34) 48%,
      rgba(6, 10, 14, 0.00) 100%
    );
  }}
  .title-wrap {{
    position: absolute;
    left: 0;
    width: 1080px;
    padding: 0 44px;
    text-align: center;
    font-family: "Segoe UI Black", "Arial Black", "Impact", "Nirmala UI", sans-serif;
    font-weight: 900;
    letter-spacing: 0.8px;
    line-height: 1.22;
  }}
  .badge {{
    display: inline-block;
    margin-bottom: 12px;
    padding: 7px 22px;
    border-radius: 999px;
    background: linear-gradient(90deg, {brand_green} 0%, #055C34 75%, {brand_red} 100%);
    border: 2px solid rgba(248, 164, 31, 0.90);
    color: #FFFFFF;
    font-family: "Segoe UI", "Nirmala UI", sans-serif;
    font-weight: 800;
    font-size: 22px;
    letter-spacing: 1.8px;
    text-transform: uppercase;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.55);
  }}
  .line1 {{
    font-size: 42px;
    letter-spacing: 1.4px;
    text-transform: uppercase;
    color: {text_light};
    -webkit-text-stroke: 9px {stroke_color};
    paint-order: stroke fill;
    text-shadow: 0 6px 18px rgba(0, 0, 0, 0.75);
    margin-bottom: 8px;
    white-space: nowrap;
  }}
  .line2 {{
    font-size: 56px;
    letter-spacing: 1.2px;
    text-transform: uppercase;
    color: {text_light};
    -webkit-text-stroke: 11px {stroke_color};
    paint-order: stroke fill;
    text-shadow: 0 6px 18px rgba(0, 0, 0, 0.75);
    white-space: nowrap;
  }}
  .accent {{
    color: {accent};
  }}
  .crest {{
    position: absolute;
    left: 54px;
    bottom: 365px;
    width: 124px;
    height: auto;
    filter: drop-shadow(0 4px 12px rgba(0, 0, 0, 0.65));
  }}
</style>
</head>
<body>
  {scrim_html}
  {title_html}
  {crest_html}
</body>
</html>
"""


def render_overlay(edl_path: Path, out_png: Path | None = None) -> Path:
    if not EDGE_EXE.is_file():
        raise FileNotFoundError(f"Microsoft Edge not found at {EDGE_EXE}")
    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    brand_cfg = json.loads(BRAND_CFG_PATH.read_text(encoding="utf-8"))
    reel_id = edl["reel_id"]
    if out_png is None:
        out_png = ROOT / f"work/qc/{reel_id}_overlay.png"
    out_png.parent.mkdir(parents=True, exist_ok=True)

    html_doc = build_overlay_html(edl, brand_cfg)
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"ovl_{reel_id}_"))
    try:
        html_path = tmp_dir / "overlay.html"
        html_path.write_text(html_doc, encoding="utf-8")
        file_url = "file:///" + str(html_path).replace("\\", "/")
        cmd = [
            str(EDGE_EXE),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--default-background-color=00000000",
            "--window-size=1080,1920",
            "--force-device-scale-factor=1",
            f"--screenshot={out_png}",
            file_url,
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True)
    finally:
        for f in tmp_dir.glob("*"):
            f.unlink(missing_ok=True)
        tmp_dir.rmdir()

    if not out_png.is_file() or out_png.stat().st_size < 1024:
        raise RuntimeError(f"Overlay PNG missing or empty: {out_png}")

    header = out_png.read_bytes()[:32]
    w, h, bd, ct = struct.unpack(">IIBB", header[16:26])
    if (w, h, ct) != (1080, 1920, 6):
        raise RuntimeError(f"Unexpected PNG geometry/type: {w}x{h} color_type={ct}")

    # Check bottom-right corner (1079,1919) is fully transparent (top-left may carry top_scrim)
    corner = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(out_png), "-vf", "crop=1:1:1079:1919", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
        capture_output=True,
        check=True,
    ).stdout
    if len(corner) != 4 or corner[3] != 0:
        raise RuntimeError(f"Overlay bottom-right pixel is not transparent! RGBA={list(corner)}")

    print(f"Overlay rendered & verified: {out_png} ({w}x{h} RGBA, alpha@br=0)")
    return out_png


def render_chapter_flash_png(text: str, out_png: Path) -> Path:
    """Render a crisp centered kinetic chapter flash PNG for climax overlays."""
    assert_no_tech_specs(text)
    if not EDGE_EXE.is_file():
        raise FileNotFoundError(f"Microsoft Edge not found at {EDGE_EXE}")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    esc_text = html.escape(text)
    html_doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><style>
  html, body {{ margin:0; padding:0; width:1080px; height:1920px; background:transparent !important; overflow:hidden; }}
  .flash-box {{
    position: absolute;
    top: 470px;
    left: 50%;
    transform: translateX(-50%);
    padding: 16px 46px;
    border-radius: 18px;
    background: linear-gradient(90deg, rgba(234,27,34,0.92), rgba(180,12,18,0.94));
    border: 4px solid #F8A41F;
    color: #FFFFFF;
    font-family: "Segoe UI Black", "Arial Black", "Impact", "Nirmala UI", sans-serif;
    font-weight: 900;
    letter-spacing: 0.8px;
    font-size: 62px;
    white-space: nowrap;
    -webkit-text-stroke: 3px #000000;
    paint-order: stroke fill;
    box-shadow: 0 10px 30px rgba(0,0,0,0.72);
  }}
</style></head><body><div class="flash-box">{esc_text}</div></body></html>"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="flash_"))
    try:
        hp = tmp_dir / "flash.html"
        hp.write_text(html_doc, encoding="utf-8")
        subprocess.run(
            [
                str(EDGE_EXE), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                "--default-background-color=00000000", "--window-size=1080,1920",
                "--force-device-scale-factor=1", f"--screenshot={out_png}",
                "file:///" + str(hp).replace("\\", "/"),
            ],
            capture_output=True, text=True, check=True,
        )
    finally:
        for f in tmp_dir.glob("*"):
            f.unlink(missing_ok=True)
        tmp_dir.rmdir()
    return out_png


def render_player_card_png(number: str, name: str, role: str, out_png: Path) -> Path:
    """Render a sleek transparent 1080x1920 RGBA English athlete lower-third card above the crest/UI zone."""
    assert_no_tech_specs(str(number), str(name), str(role))
    if not EDGE_EXE.is_file():
        raise FileNotFoundError(f"Microsoft Edge not found at {EDGE_EXE}")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    num_esc = html.escape(str(number).lstrip("#"))
    name_esc = html.escape(str(name).upper())
    role_esc = html.escape(str(role).upper())
    html_doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><style>
  html, body {{ margin:0; padding:0; width:1080px; height:1920px; background:transparent !important; overflow:hidden; }}
  .card {{
    position: absolute;
    left: 54px;
    bottom: 515px;
    display: flex;
    align-items: stretch;
    border-radius: 12px;
    overflow: hidden;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.65);
    border: 2px solid rgba(248, 164, 31, 0.85);
    font-family: "Segoe UI Black", "Arial Black", "Impact", sans-serif;
  }}
  .num {{
    background: linear-gradient(135deg, #03844B, #025C34);
    color: #F8A41F;
    font-size: 56px;
    font-weight: 900;
    padding: 12px 24px;
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 96px;
  }}
  .info {{
    background: rgba(12, 16, 20, 0.88);
    padding: 12px 28px 12px 20px;
    border-left: 5px solid #EA1B22;
    display: flex;
    flex-direction: column;
    justify-content: center;
  }}
  .name {{
    color: #FFFFFF;
    font-size: 32px;
    letter-spacing: 1.2px;
    line-height: 1.1;
    white-space: nowrap;
  }}
  .role {{
    color: #F8A41F;
    font-family: "Segoe UI", sans-serif;
    font-weight: 800;
    font-size: 20px;
    letter-spacing: 1.8px;
    margin-top: 4px;
    white-space: nowrap;
  }}
</style></head><body>
  <div class="card">
    <div class="num">#{num_esc}</div>
    <div class="info">
      <div class="name">{name_esc}</div>
      <div class="role">{role_esc}</div>
    </div>
  </div>
</body></html>"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="card_"))
    try:
        hp = tmp_dir / "card.html"
        hp.write_text(html_doc, encoding="utf-8")
        subprocess.run(
            [
                str(EDGE_EXE), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                "--default-background-color=00000000", "--window-size=1080,1920",
                "--force-device-scale-factor=1", f"--screenshot={out_png}",
                "file:///" + str(hp).replace("\\", "/"),
            ],
            capture_output=True, text=True, check=True,
        )
    finally:
        for f in tmp_dir.glob("*"):
            f.unlink(missing_ok=True)
        tmp_dir.rmdir()
    return out_png


def render_timed_title_png(
    line1: str,
    line2: str,
    accent_words: list[str],
    out_png: Path,
    brand_cfg: dict | None = None,
) -> Path:
    """Render a transparent 1080x1920 RGBA 2-line timed action title PNG (no duplicate scrim or crest)."""
    assert_no_tech_specs(line1, line2)
    if not EDGE_EXE.is_file():
        raise FileNotFoundError(f"Microsoft Edge not found at {EDGE_EXE}")
    if brand_cfg is None:
        brand_cfg = json.loads(BRAND_CFG_PATH.read_text(encoding="utf-8"))
    colors = brand_cfg.get("colors", {})
    text_light = colors.get("text_light", "#FFFFFF")
    accent = colors.get("accent_highlight", "#F8A41F")
    stroke_color = colors.get("text_stroke", "#000000")

    l1_raw = str(line1 or "")
    l1_multiline = ("\n" in l1_raw) or (len(l1_raw) > 32)
    l1_html = "<br/>".join(html.escape(part) for part in l1_raw.split("\n"))
    l2_html = html.escape(str(line2 or ""))
    for w in (accent_words or []):
        if w:
            w_esc = html.escape(str(w))
            if w_esc in l2_html:
                l2_html = l2_html.replace(w_esc, f'<span class="accent">{w_esc}</span>')

    wrap_top = "154px" if l1_multiline else "168px"
    l1_font = "34px" if l1_multiline else "38px"
    l1_stroke = "7px" if l1_multiline else "8px"
    l1_lh = "1.18" if l1_multiline else "1.22"
    l2_font = "50px" if l1_multiline else "52px"

    out_png.parent.mkdir(parents=True, exist_ok=True)
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    width: 1080px;
    height: 1920px;
    background: transparent !important;
    overflow: hidden;
  }}
  .title-wrap {{
    position: absolute;
    top: {wrap_top};
    left: 0;
    width: 1080px;
    padding: 0 56px;
    text-align: center;
    font-family: "Segoe UI Black", "Arial Black", "Impact", "Nirmala UI", sans-serif;
    font-weight: 900;
    letter-spacing: 0.8px;
    line-height: 1.22;
  }}
  .line1 {{
    font-size: {l1_font};
    line-height: {l1_lh};
    letter-spacing: 1.1px;
    text-transform: uppercase;
    color: {text_light};
    -webkit-text-stroke: {l1_stroke} {stroke_color};
    paint-order: stroke fill;
    text-shadow: 0 6px 18px rgba(0, 0, 0, 0.78);
    margin-bottom: 8px;
    white-space: nowrap;
  }}
  .line2 {{
    font-size: {l2_font};
    letter-spacing: 1.1px;
    text-transform: uppercase;
    color: {text_light};
    -webkit-text-stroke: 10px {stroke_color};
    paint-order: stroke fill;
    text-shadow: 0 6px 18px rgba(0, 0, 0, 0.78);
    white-space: nowrap;
  }}
  .accent {{
    color: {accent};
  }}
</style>
</head>
<body>
  <div class="title-wrap">
    {f'<div class="line1">{l1_html}</div>' if l1_html else ''}
    {f'<div class="line2">{l2_html}</div>' if l2_html else ''}
  </div>
</body>
</html>
"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="ttitle_"))
    try:
        hp = tmp_dir / "title.html"
        hp.write_text(html_doc, encoding="utf-8")
        subprocess.run(
            [
                str(EDGE_EXE), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                "--default-background-color=00000000", "--window-size=1080,1920",
                "--force-device-scale-factor=1", f"--screenshot={out_png}",
                "file:///" + str(hp).replace("\\", "/"),
            ],
            capture_output=True, text=True, check=True,
        )
    finally:
        for f in tmp_dir.glob("*"):
            f.unlink(missing_ok=True)
        tmp_dir.rmdir()

    if not out_png.is_file() or out_png.stat().st_size < 1024:
        raise RuntimeError(f"Timed title PNG missing or empty: {out_png}")
    header = out_png.read_bytes()[:32]
    w, h, bd, ct = struct.unpack(">IIBB", header[16:26])
    if (w, h, ct) != (1080, 1920, 6):
        raise RuntimeError(f"Unexpected timed title PNG geometry/type: {w}x{h} color_type={ct}")
    corner = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(out_png), "-vf", "crop=1:1:1079:1919", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
        capture_output=True, check=True,
    ).stdout
    if len(corner) != 4 or corner[3] != 0:
        raise RuntimeError(f"Timed title bottom-right pixel not transparent! RGBA={list(corner)}")
    return out_png


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/render_title_overlay.py <edl.json> [out.png]")
        return 1
    edl_path = Path(sys.argv[1])
    out_png = Path(sys.argv[2]) if len(sys.argv) >= 3 else None
    render_overlay(edl_path, out_png)
    return 0


if __name__ == "__main__":
    sys.exit(main())
