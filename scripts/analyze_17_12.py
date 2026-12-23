"""Probe all 102 clips in '17 12', build tone-mapped SDR contact sheets, and score audio excitement."""

from __future__ import annotations

import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOOTAGE_DIR = ROOT / "17 12"
OUT_SCOUT_DIR = ROOT / "work/qc/scouting_17_12"
MANIFEST_PATH = ROOT / "work/qc/17_12_manifest.json"
VIDEO_EXTS = {".mov", ".mp4", ".mkv", ".avi", ".m4v", ".mts", ".m2ts"}

WIN_FONT_PATH = Path("C:/Windows/Fonts/arial.ttf")
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

HLG_TONEMAP_CHAIN = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)

CLIMAX_STEMS = {"IMG_3020", "IMG_3021", "IMG_3022", "IMG_3023"}
SAMPLE_EDITED_STEMS = {"IMG_E3005", "IMG_E3015"}


def parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    try:
        return round(float(Fraction(rate_str)), 2)
    except (ValueError, ZeroDivisionError):
        return 0.0


def test_drawtext_support() -> bool:
    if not WIN_FONT_PATH.is_file():
        return False
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=270x480:d=0.1",
        "-vf",
        f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='12.3s':x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.65",
        "-frames:v",
        "1",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0


def probe_clip(path: Path) -> dict:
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
    streams = info.get("streams", [])
    fmt_tags = info.get("format", {}).get("tags", {}) or {}

    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not vstream:
        raise RuntimeError(f"No video stream in {path}")

    aac_stream = next(
        (s for s in streams if s.get("codec_type") == "audio" and s.get("codec_name") == "aac"),
        None,
    )
    if aac_stream is None:
        aac_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    aac_stream_index = int(aac_stream["index"]) if aac_stream is not None else None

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

    avg_fps_raw = vstream.get("avg_frame_rate", "0/0")
    r_fps_raw = vstream.get("r_frame_rate", "0/0")
    fps = parse_fps(avg_fps_raw) or parse_fps(r_fps_raw)
    duration = float(info.get("format", {}).get("duration") or vstream.get("duration") or 0.0)

    color_transfer = str(vstream.get("color_transfer") or "")
    color_primaries = str(vstream.get("color_primaries") or "")
    pix_fmt = str(vstream.get("pix_fmt") or "")
    is_hlg_hdr = color_transfer == "arib-std-b67" or (color_primaries == "bt2020" and "10le" in pix_fmt)

    if fps >= 110.0:
        slow_mo_tier = "4x_ultra"
    elif fps >= 50.0:
        slow_mo_tier = "2x_native"
    else:
        slow_mo_tier = "1x_standard"

    creation_date = str(
        fmt_tags.get("com.apple.quicktime.creationdate")
        or fmt_tags.get("creation_time")
        or ""
    )
    if creation_date.startswith("2026-12-15"):
        date_group = "2026-12-15"
    elif creation_date.startswith("2026-12-17"):
        date_group = "2026-12-17"
    else:
        date_group = creation_date[:10] if len(creation_date) >= 10 else "unknown"

    stem = path.stem
    is_cinematic = "com.apple.quicktime.cinematic-video-intent" in fmt_tags
    is_edited_duplicate = stem.startswith("IMG_E")

    return {
        "name": path.name,
        "stem": stem,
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
        "creation_date": creation_date,
        "date_group": date_group,
        "is_cinematic": is_cinematic,
        "is_edited_duplicate": is_edited_duplicate,
        "aac_stream_index": aac_stream_index,
    }


def choose_grid(meta: dict) -> tuple[int, int]:
    stem = meta["stem"]
    dur = meta["duration_sec"]
    if stem in CLIMAX_STEMS:
        return (5, 4)
    if dur > 16.0:
        return (4, 4)
    if dur >= 5.0:
        return (4, 3)
    return (4, 2)


def compute_sample_timestamps(duration_sec: float, count: int) -> list[float]:
    if duration_sec <= 0.1 or count <= 0:
        return [0.0]
    margin = min(0.15, duration_sec * 0.04)
    start = margin
    end = max(start, duration_sec - margin)
    if count == 1:
        return [round(duration_sec / 2.0, 2)]
    step = (end - start) / (count - 1)
    return [round(start + i * step, 2) for i in range(count)]


def build_contact_sheet(meta: dict, out_dir: Path, use_drawtext: bool) -> dict:
    cols, rows = choose_grid(meta)
    frame_count = cols * rows
    timestamps = compute_sample_timestamps(meta["duration_sec"], frame_count)
    sheet_path = out_dir / f"{meta['stem']}_sheet.jpg"

    meta["sample_timestamps_sec"] = timestamps
    meta["sheet_grid"] = f"{cols}x{rows}"
    meta["sheet_path"] = str(sheet_path)

    if sheet_path.is_file() and sheet_path.stat().st_size > 1024:
        meta["sheet_size_kb"] = round(sheet_path.stat().st_size / 1024, 1)
        return meta

    tile_w, tile_h = (270, 480) if meta["is_vertical"] else (480, 270)
    base_vf_parts = [
        f"scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,"
        f"pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2"
    ]
    if meta["is_hlg_hdr"]:
        base_vf_parts.append(HLG_TONEMAP_CHAIN)

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"scout1712_{meta['stem']}_"))
    try:
        for idx, ts in enumerate(timestamps):
            frame_out = tmp_dir / f"f_{idx:02d}.jpg"
            vf_parts = list(base_vf_parts)
            if use_drawtext:
                label = f"{ts:.1f}s".replace(":", "\\:")
                vf_parts.append(
                    f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{label}':"
                    f"x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.65"
                )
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
                ",".join(vf_parts),
                "-q:v",
                "3",
                str(frame_out),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode != 0 and use_drawtext:
                # Fallback without drawtext if a specific case fails
                cmd_fb = list(cmd)
                cmd_fb[cmd_fb.index("-vf") + 1] = ",".join(base_vf_parts)
                subprocess.run(cmd_fb, check=True)
            elif proc.returncode != 0:
                raise RuntimeError(f"ffmpeg failed on {meta['name']} @ {ts}s: {proc.stderr}")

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

    meta["sheet_size_kb"] = round(sheet_path.stat().st_size / 1024, 1)
    return meta


def analyze_audio(meta: dict) -> dict:
    idx = meta.get("aac_stream_index")
    if idx is None:
        return {"mean_volume_db": None, "max_volume_db": None, "peak_rms_sec": None, "dynamic_burst_db": None}

    # 1. Fast volumedetect
    cmd_vd = [
        "ffmpeg",
        "-v",
        "info",
        "-i",
        meta["path"],
        "-map",
        f"0:{idx}",
        "-vn",
        "-af",
        "volumedetect",
        "-f",
        "null",
        "-",
    ]
    proc_vd = subprocess.run(cmd_vd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    mean_m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", proc_vd.stderr)
    max_m = re.search(r"max_volume:\s*([-\d.]+)\s*dB", proc_vd.stderr)
    mean_db = float(mean_m.group(1)) if mean_m else None
    max_db = float(max_m.group(1)) if max_m else None

    peak_rms_sec = None
    dynamic_burst_db = None

    # 2. Per-second RMS burst for clips >= 4.0s
    if meta["duration_sec"] >= 4.0:
        cmd_rms = [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            meta["path"],
            "-map",
            f"0:{idx}",
            "-vn",
            "-af",
            "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
            "-f",
            "null",
            "-",
        ]
        proc_rms = subprocess.run(cmd_rms, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        buckets: dict[int, list[float]] = {}
        cur_pts = None
        for line in proc_rms.stdout.splitlines():
            m_pts = re.search(r"pts_time:([0-9.]+)", line)
            if m_pts:
                cur_pts = float(m_pts.group(1))
                continue
            m_val = re.search(r"lavfi\.astats\.Overall\.RMS_level=([-\d.inf]+)", line)
            if m_val and cur_pts is not None:
                raw_val = m_val.group(1)
                if "inf" in raw_val.lower():
                    continue
                val = float(raw_val)
                sec_bin = int(cur_pts)
                buckets.setdefault(sec_bin, []).append(val)

        if buckets:
            sec_rms = {sec: sum(vals) / len(vals) for sec, vals in buckets.items()}
            best_sec = max(sec_rms, key=lambda s: sec_rms[s])
            med_rms = statistics.median(sec_rms.values())
            peak_rms_sec = round(best_sec + 0.5, 2)
            dynamic_burst_db = round(sec_rms[best_sec] - med_rms, 2)

    return {
        "mean_volume_db": mean_db,
        "max_volume_db": max_db,
        "peak_rms_sec": peak_rms_sec,
        "dynamic_burst_db": dynamic_burst_db,
    }


def main() -> int:
    if not FOOTAGE_DIR.is_dir():
        print(f"ERROR: Footage folder not found: {FOOTAGE_DIR}")
        return 1

    clips = sorted(
        [p for p in FOOTAGE_DIR.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS],
        key=lambda p: p.name.lower(),
    )
    print(f"Found {len(clips)} clips in {FOOTAGE_DIR}")

    use_drawtext = test_drawtext_support()
    print(f"FFmpeg drawtext timestamp overlay: {'ENABLED' if use_drawtext else 'DISABLED'}")

    print("Probing all clips...")
    probed: list[dict] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(probe_clip, c): c for c in clips}
        for fut in as_completed(futs):
            probed.append(fut.result())
    probed.sort(key=lambda m: m["name"].lower())

    OUT_SCOUT_DIR.mkdir(parents=True, exist_ok=True)
    sheet_targets = [
        m for m in probed if (not m["is_edited_duplicate"]) or (m["stem"] in SAMPLE_EDITED_STEMS)
    ]
    print(f"Building tone-mapped contact sheets for {len(sheet_targets)} clips...")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(build_contact_sheet, m, OUT_SCOUT_DIR, use_drawtext): m["name"] for m in sheet_targets}
        done = 0
        for fut in as_completed(futs):
            res = fut.result()
            done += 1
            if done % 15 == 0 or done == len(sheet_targets):
                print(f"  sheets progress: {done}/{len(sheet_targets)}")

    audio_targets = [m for m in probed if not m["is_edited_duplicate"]]
    print(f"Analyzing audio excitement for {len(audio_targets)} unique base clips...")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(analyze_audio, m): m for m in audio_targets}
        for fut in as_completed(futs):
            m = futs[fut]
            m["audio"] = fut.result()

    # Save manifest
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    dec15 = [m for m in probed if m["date_group"] == "2026-12-15"]
    dec17_unique = [m for m in probed if m["date_group"] == "2026-12-17" and not m["is_edited_duplicate"]]
    edited_dups = [m for m in probed if m["is_edited_duplicate"]]

    manifest = {
        "source_dir": str(FOOTAGE_DIR),
        "total_files": len(probed),
        "unique_base_clips": len(audio_targets),
        "edited_duplicates": len(edited_dups),
        "date_2026_12_15_count": len(dec15),
        "date_2026_12_17_unique_count": len(dec17_unique),
        "fps_120_count": sum(1 for m in audio_targets if m["fps"] >= 110.0),
        "fps_60_count": sum(1 for m in audio_targets if 50.0 <= m["fps"] < 110.0),
        "fps_30_cinematic_count": sum(1 for m in audio_targets if m["fps"] < 50.0),
        "hlg_hdr_count": sum(1 for m in probed if m["is_hlg_hdr"]),
        "drawtext_enabled": use_drawtext,
        "clips": probed,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\n=== SUMMARY ===")
    print(f"Total files            : {manifest['total_files']}")
    print(f"Unique base clips      : {manifest['unique_base_clips']} (Edited IMG_E* duplicates: {manifest['edited_duplicates']})")
    print(f"Dec 15 clips           : {manifest['date_2026_12_15_count']} ({', '.join(m['name'] for m in dec15)})")
    print(f"Dec 17 unique clips    : {manifest['date_2026_12_17_unique_count']}")
    print(f"FPS tiers (unique)     : 120fps={manifest['fps_120_count']}, 60fps={manifest['fps_60_count']}, 30fps_cinematic={manifest['fps_30_cinematic_count']}")
    print(f"Manifest saved         : {MANIFEST_PATH}")

    ranked_audio = [
        m for m in audio_targets
        if m.get("audio", {}).get("dynamic_burst_db") is not None
    ]
    ranked_audio.sort(
        key=lambda m: (m["audio"]["dynamic_burst_db"] or 0.0) + max(0.0, (m["audio"]["mean_volume_db"] or -40.0) + 35.0),
        reverse=True,
    )
    print("\nTop 15 Loudest / Highest-Burst Unique Clips:")
    for m in ranked_audio[:15]:
        a = m["audio"]
        print(
            f"  {m['name']:<13} | {m['fps']:>5.1f}fps | {m['duration_sec']:>5.2f}s | "
            f"mean={a['mean_volume_db']:>5.1f}dB | max={a['max_volume_db']:>5.1f}dB | "
            f"burst={a['dynamic_burst_db']:>4.1f}dB @ {a['peak_rms_sec']:>5.1f}s"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
