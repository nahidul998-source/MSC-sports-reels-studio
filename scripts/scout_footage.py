"""Probe all local & linked raw footage and generate tone-mapped scouting contact sheets."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO_EXTS = {".mov", ".mp4", ".mkv", ".avi", ".m4v", ".mts", ".m2ts"}

HLG_TONEMAP_CHAIN = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)


def discover_video_files() -> list[Path]:
    """Collect video files from footage/raw and enabled footage/sources.json paths."""
    dirs: list[Path] = []
    raw_dir = ROOT / "footage/raw"
    if raw_dir.is_dir():
        dirs.append(raw_dir)

    sources_file = ROOT / "footage/sources.json"
    if sources_file.is_file():
        data = json.loads(sources_file.read_text(encoding="utf-8"))
        for entry in data.get("sources", []):
            if isinstance(entry, dict) and entry.get("enabled", True):
                p = Path(entry.get("path", ""))
                if p.is_dir():
                    dirs.append(p)

    seen: set[Path] = set()
    files: list[Path] = []
    for d in dirs:
        for item in sorted(d.rglob("*")):
            if item.is_file() and item.suffix.lower() in VIDEO_EXTS:
                resolved = item.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    files.append(item)
    return sorted(files, key=lambda p: p.name.lower())


def parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    try:
        return round(float(Fraction(rate_str)), 3)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_clip(path: Path) -> dict:
    """Run ffprobe on a clip and extract technical & HDR metadata."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=True)
    info = json.loads(proc.stdout)

    vstream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if not vstream:
        raise RuntimeError(f"No video stream found in {path}")

    coded_w = int(vstream.get("width", 0))
    coded_h = int(vstream.get("height", 0))

    rotation = 0
    for sd in vstream.get("side_data_list", []):
        if "rotation" in sd:
            try:
                rotation = int(round(float(sd["rotation"])))
            except (TypeError, ValueError):
                pass

    if abs(rotation) in (90, 270):
        disp_w, disp_h = coded_h, coded_w
    else:
        disp_w, disp_h = coded_w, coded_h

    r_fps_raw = vstream.get("r_frame_rate", "0/0")
    avg_fps_raw = vstream.get("avg_frame_rate", "0/0")
    fps = parse_fps(r_fps_raw) or parse_fps(avg_fps_raw)

    duration = float(info.get("format", {}).get("duration") or vstream.get("duration") or 0.0)
    color_transfer = str(vstream.get("color_transfer") or "")
    color_primaries = str(vstream.get("color_primaries") or "")
    pix_fmt = str(vstream.get("pix_fmt") or "")

    is_hlg_hdr = (
        color_transfer == "arib-std-b67"
        or (color_primaries == "bt2020" and "10le" in pix_fmt)
    )

    if fps >= 110.0:
        slow_mo_tier = "4x_8x_ultra"
    elif fps >= 50.0:
        slow_mo_tier = "2x_native"
    else:
        slow_mo_tier = "1x_standard"

    return {
        "name": path.name,
        "stem": path.stem,
        "path": str(path),
        "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        "codec": vstream.get("codec_name", ""),
        "coded_width": coded_w,
        "coded_height": coded_h,
        "rotation": rotation,
        "display_width": disp_w,
        "display_height": disp_h,
        "is_vertical": disp_h > disp_w,
        "r_frame_rate": r_fps_raw,
        "avg_frame_rate": avg_fps_raw,
        "fps": fps,
        "duration_sec": round(duration, 3),
        "pix_fmt": pix_fmt,
        "color_transfer": color_transfer,
        "color_primaries": color_primaries,
        "is_hlg_hdr": is_hlg_hdr,
        "slow_mo_tier": slow_mo_tier,
    }


def compute_sample_timestamps(duration_sec: float, count: int) -> list[float]:
    """Compute evenly spaced timestamps avoiding the very first/last millisecond."""
    if duration_sec <= 0.1 or count <= 0:
        return [0.0]
    start = min(0.15, duration_sec * 0.05)
    end = max(start, duration_sec - min(0.15, duration_sec * 0.05))
    if count == 1:
        return [round(duration_sec / 2.0, 3)]
    step = (end - start) / (count - 1)
    return [round(start + i * step, 3) for i in range(count)]


def build_contact_sheet(meta: dict, out_dir: Path) -> dict:
    """Extract evenly spaced frames via fast input-seek and tile into a contact sheet."""
    fps = meta["fps"]
    is_high_fps = fps >= 50.0
    cols, rows = (4, 3) if is_high_fps else (4, 2)
    frame_count = cols * rows
    timestamps = compute_sample_timestamps(meta["duration_sec"], frame_count)

    sheet_path = out_dir / f"{meta['stem']}_sheet.jpg"
    if sheet_path.is_file() and sheet_path.stat().st_size > 1024:
        meta["sample_timestamps_sec"] = timestamps
        meta["sheet_grid"] = f"{cols}x{rows}"
        meta["sheet_path"] = str(sheet_path)
        meta["sheet_size_kb"] = round(sheet_path.stat().st_size / 1024, 1)
        return meta

    # Downscale before float32 HLG tone-mapping for ~60x faster 4K scouting.
    vf_parts: list[str] = [
        "scale=270:480:force_original_aspect_ratio=decrease,pad=270:480:(ow-iw)/2:(oh-ih)/2"
    ]
    if meta["is_hlg_hdr"]:
        vf_parts.append(HLG_TONEMAP_CHAIN)
    vf_single = ",".join(vf_parts)

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"scout_{meta['stem']}_"))
    try:
        for idx, ts in enumerate(timestamps):
            frame_out = tmp_dir / f"f_{idx:02d}.jpg"
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                f"{ts:.3f}",
                "-i",
                meta["path"],
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-vf",
                vf_single,
                "-q:v",
                "3",
                str(frame_out),
            ]
            subprocess.run(cmd, check=True)

        tile_cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-framerate",
            "1",
            "-i",
            str(tmp_dir / "f_%02d.jpg"),
            "-vf",
            f"tile={cols}x{rows}:padding=4:margin=4:color=0x111111",
            "-frames:v",
            "1",
            "-q:v",
            "4",
            str(sheet_path),
        ]
        subprocess.run(tile_cmd, check=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    meta["sample_timestamps_sec"] = timestamps
    meta["sheet_grid"] = f"{cols}x{rows}"
    meta["sheet_path"] = str(sheet_path)
    meta["sheet_size_kb"] = round(sheet_path.stat().st_size / 1024, 1)
    return meta


def main() -> int:
    clips = discover_video_files()
    if not clips:
        print("No video clips found in footage/raw/ or enabled footage/sources.json paths.")
        return 1

    qc_dir = ROOT / "work/qc"
    scouting_dir = qc_dir / "scouting"
    qc_dir.mkdir(parents=True, exist_ok=True)
    scouting_dir.mkdir(parents=True, exist_ok=True)

    print(f"Probing {len(clips)} clip(s)...")
    probed: list[dict] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(probe_clip, c): c for c in clips}
        for fut in as_completed(futures):
            probed.append(fut.result())

    probed.sort(key=lambda m: m["name"].lower())

    print(f"Generating tone-mapped scouting contact sheets in {scouting_dir}...")
    completed: list[dict] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(build_contact_sheet, m, scouting_dir): m["name"] for m in probed}
        for fut in as_completed(futures):
            res = fut.result()
            completed.append(res)
            print(
                f"  - {res['name']:<14} | {res['display_width']}x{res['display_height']} "
                f"| {res['fps']:>6.1f}fps | {res['duration_sec']:>6.2f}s "
                f"| {'HLG->SDR' if res['is_hlg_hdr'] else 'SDR     '} "
                f"| {res['sheet_grid']} ({res['sheet_size_kb']} KB)"
            )

    completed.sort(key=lambda m: m["name"].lower())
    manifest_path = qc_dir / "footage_manifest.json"
    manifest = {
        "clip_count": len(completed),
        "high_fps_count": sum(1 for m in completed if m["fps"] >= 50.0),
        "hlg_hdr_count": sum(1 for m in completed if m["is_hlg_hdr"]),
        "clips": completed,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    total_sheet_mb = sum(m["sheet_size_kb"] for m in completed) / 1024
    print(f"\nManifest saved : {manifest_path}")
    print(f"Sheets total   : {len(completed)} files ({total_sheet_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
