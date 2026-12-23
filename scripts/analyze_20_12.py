"""Probe all clips in '20-12', analyze audio bursts, build overview grids & multi-frame contact sheets."""

from __future__ import annotations

import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOOTAGE_DIR = ROOT / "20-12"
PREV_17_12_DIR = ROOT / "17 12"
OUT_SCOUT_DIR = ROOT / "work/qc/scouting_20_12"
MANIFEST_PATH = ROOT / "work/qc/20_12_manifest.json"
VIDEO_EXTS = {".mov", ".mp4", ".mkv", ".avi", ".m4v", ".mts", ".m2ts"}

WIN_FONT_PATH = Path("C:/Windows/Fonts/arial.ttf")
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

HLG_TONEMAP_CHAIN = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)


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


def build_prev_17_12_index() -> dict[str, int]:
    index: dict[str, int] = {}
    if PREV_17_12_DIR.is_dir():
        for p in PREV_17_12_DIR.iterdir():
            if p.is_file():
                index[p.name.lower()] = p.stat().st_size
    return index


def probe_clip(path: Path, prev_index: dict[str, int]) -> dict:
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
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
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

    stat = path.stat()
    size_bytes = stat.st_size
    mtime_iso = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")

    creation_date = str(
        fmt_tags.get("com.apple.quicktime.creationdate")
        or fmt_tags.get("creation_time")
        or ""
    )
    if len(creation_date) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", creation_date):
        date_group = creation_date[:10]
    else:
        date_group = mtime_iso[:10]

    stem = path.stem
    is_cinematic = "com.apple.quicktime.cinematic-video-intent" in fmt_tags
    is_edited_duplicate = stem.startswith("IMG_E")
    in_17_12_folder = prev_index.get(path.name.lower()) == size_bytes

    return {
        "name": path.name,
        "stem": stem,
        "path": str(path),
        "size_bytes": size_bytes,
        "size_mb": round(size_bytes / (1024 * 1024), 2),
        "mtime_iso": mtime_iso,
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
        "in_17_12_folder": in_17_12_folder,
        "aac_stream_index": aac_stream_index,
    }


def analyze_audio(meta: dict) -> dict:
    idx = meta.get("aac_stream_index")
    if idx is None:
        return {"mean_volume_db": None, "max_volume_db": None, "peak_rms_sec": None, "dynamic_burst_db": None}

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

    if meta["duration_sec"] >= 3.5:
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


def extract_overview_tile(meta: dict, out_file: Path, use_drawtext: bool) -> None:
    dur = meta["duration_sec"]
    audio = meta.get("audio") or {}
    peak_t = audio.get("peak_rms_sec")
    if peak_t is not None and 0.2 <= peak_t <= max(0.2, dur - 0.2):
        ts = float(peak_t)
    else:
        ts = max(0.0, dur * 0.5)

    vf_parts = [
        "scale=320:320:force_original_aspect_ratio=decrease",
        "pad=320:320:(ow-iw)/2:(oh-ih)/2:color=0x111111",
    ]
    if meta["is_hlg_hdr"]:
        vf_parts.append(HLG_TONEMAP_CHAIN)

    mm_dd = meta["date_group"][5:10] if len(meta["date_group"]) >= 10 else meta["date_group"]
    fps_int = int(round(meta["fps"]))
    flags = ""
    if meta.get("in_17_12_folder"):
        flags += " D17"
    if meta.get("is_cinematic"):
        flags += " CIN"
    header = f"{meta['stem']} | {mm_dd} | {dur:.1f}s {fps_int}f{flags}"
    burst = audio.get("dynamic_burst_db")
    line2 = f"peak@{ts:.1f}s"
    if burst is not None:
        line2 += f" +{burst:.1f}dB"

    base_vf = ",".join(vf_parts)
    if use_drawtext:
        h_esc = header.replace(":", "\\:").replace("'", "")
        l2_esc = line2.replace(":", "\\:").replace("'", "")
        vf_dt = (
            f"{base_vf},"
            f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{h_esc}':"
            f"x=6:y=6:fontsize=14:fontcolor=white:box=1:boxcolor=black@0.72:boxborderw=3,"
            f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{l2_esc}':"
            f"x=6:y=294:fontsize=13:fontcolor=yellow:box=1:boxcolor=black@0.72:boxborderw=3"
        )
    else:
        vf_dt = base_vf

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
        vf_dt,
        "-q:v",
        "3",
        str(out_file),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 and use_drawtext:
        cmd_fb = list(cmd)
        cmd_fb[cmd_fb.index("-vf") + 1] = base_vf
        subprocess.run(cmd_fb, check=True)
    elif proc.returncode != 0:
        raise RuntimeError(f"overview tile failed on {meta['name']}: {proc.stderr}")


def build_overview_sheets(clips_sorted: list[dict], out_dir: Path, use_drawtext: bool) -> list[str]:
    overview_paths: list[str] = []
    batch_size = 25  # 5x5
    tmp_dir = Path(tempfile.mkdtemp(prefix="scout2012_ov_"))
    try:
        # Extract all tiles in parallel
        tile_jobs: list[tuple[int, dict, Path]] = []
        for idx, meta in enumerate(clips_sorted):
            tile_jobs.append((idx, meta, tmp_dir / f"t_{idx:03d}.jpg"))

        print(f"Extracting {len(tile_jobs)} overview tiles...")
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(extract_overview_tile, meta, tf, use_drawtext): meta["name"] for _, meta, tf in tile_jobs}
            done = 0
            for fut in as_completed(futs):
                fut.result()
                done += 1
                if done % 40 == 0 or done == len(tile_jobs):
                    print(f"  overview tiles: {done}/{len(tile_jobs)}")

        # Group into 5x5 overview sheets
        total_batches = (len(clips_sorted) + batch_size - 1) // batch_size
        for b_idx in range(total_batches):
            start = b_idx * batch_size
            chunk = tile_jobs[start : start + batch_size]
            out_ov = out_dir / f"overview_{b_idx + 1:02d}.jpg"
            batch_dir = tmp_dir / f"b_{b_idx + 1:02d}"
            batch_dir.mkdir(exist_ok=True)
            for local_i, (_, _, src_tile) in enumerate(chunk):
                shutil.copy2(src_tile, batch_dir / f"f_{local_i:02d}.jpg")

            # Compute grid dimensions (always 5 cols, rows enough for chunk)
            n = len(chunk)
            cols = 5
            rows = (n + cols - 1) // cols
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-framerate",
                "1",
                "-i",
                str(batch_dir / "f_%02d.jpg"),
                "-vf",
                f"tile={cols}x{rows}:padding=4:margin=4:color=0x0a0a0a",
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(out_ov),
            ]
            subprocess.run(cmd, check=True)
            overview_paths.append(str(out_ov))
            print(f"  wrote {out_ov.name} ({n} clips: {chunk[0][1]['name']} .. {chunk[-1][1]['name']})")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return overview_paths


def choose_grid(meta: dict) -> tuple[int, int]:
    dur = meta["duration_sec"]
    if dur > 28.0:
        return (5, 4)
    if dur > 15.0:
        return (4, 4)
    if dur >= 4.0:
        return (4, 3)
    return (2, 2)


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

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"scout2012_{meta['stem']}_"))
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


def main() -> int:
    if not FOOTAGE_DIR.is_dir():
        print(f"ERROR: Footage folder not found: {FOOTAGE_DIR}")
        return 1

    clips = sorted(
        [p for p in FOOTAGE_DIR.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS],
        key=lambda p: p.name.lower(),
    )
    print(f"Found {len(clips)} video clips in {FOOTAGE_DIR}")

    prev_index = build_prev_17_12_index()
    use_drawtext = test_drawtext_support()
    print(f"FFmpeg drawtext timestamp overlay: {'ENABLED' if use_drawtext else 'DISABLED'}")
    print(f"Previous '17 12' index size: {len(prev_index)} file(s)")

    errors: list[dict] = []
    print("Probing all clips...")
    probed: list[dict] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(probe_clip, c, prev_index): c for c in clips}
        for fut in as_completed(futs):
            c = futs[fut]
            try:
                probed.append(fut.result())
            except Exception as exc:
                errors.append({"stage": "probe", "file": str(c), "error": str(exc)})
                print(f"  PROBE ERROR: {c.name}: {exc}")

    # Sort chronologically by (date_group, creation_date or mtime_iso, name)
    probed.sort(key=lambda m: (m["date_group"], m["creation_date"] or m["mtime_iso"], m["name"].lower()))

    audio_targets = [m for m in probed if not m["is_edited_duplicate"] and not m["in_17_12_folder"]]
    print(f"Analyzing audio excitement for {len(audio_targets)} unique non-17_12 clips...")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(analyze_audio, m): m for m in audio_targets}
        done = 0
        for fut in as_completed(futs):
            m = futs[fut]
            try:
                m["audio"] = fut.result()
            except Exception as exc:
                errors.append({"stage": "audio", "file": m["name"], "error": str(exc)})
                m["audio"] = {"mean_volume_db": None, "max_volume_db": None, "peak_rms_sec": None, "dynamic_burst_db": None}
            done += 1
            if done % 40 == 0 or done == len(audio_targets):
                print(f"  audio progress: {done}/{len(audio_targets)}")

    OUT_SCOUT_DIR.mkdir(parents=True, exist_ok=True)
    overview_paths = build_overview_sheets(probed, OUT_SCOUT_DIR, use_drawtext)

    sheet_targets = [
        m
        for m in probed
        if (m["date_group"] == "2026-12-20")
        or (m["duration_sec"] >= 4.0 and not m["in_17_12_folder"] and not m["is_edited_duplicate"])
    ]
    print(f"Building tone-mapped multi-frame contact sheets for {len(sheet_targets)} clips...")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(build_contact_sheet, m, OUT_SCOUT_DIR, use_drawtext): m["name"] for m in sheet_targets}
        done = 0
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                fut.result()
            except Exception as exc:
                errors.append({"stage": "contact_sheet", "file": name, "error": str(exc)})
                print(f"  SHEET ERROR: {name}: {exc}")
            done += 1
            if done % 20 == 0 or done == len(sheet_targets):
                print(f"  sheets progress: {done}/{len(sheet_targets)}")

    # Compute summary by date_group
    date_groups: dict[str, dict] = {}
    for m in probed:
        dg = m["date_group"]
        g = date_groups.setdefault(
            dg,
            {
                "count": 0,
                "unique_count": 0,
                "in_17_12_count": 0,
                "edited_dup_count": 0,
                "total_mb": 0.0,
                "total_duration_sec": 0.0,
                "fps_120_count": 0,
                "fps_60_count": 0,
                "fps_30_count": 0,
                "vertical_count": 0,
                "horizontal_count": 0,
                "hlg_hdr_count": 0,
                "cinematic_count": 0,
            },
        )
        g["count"] += 1
        if m["in_17_12_folder"]:
            g["in_17_12_count"] += 1
        if m["is_edited_duplicate"]:
            g["edited_dup_count"] += 1
        if not m["is_edited_duplicate"] and not m["in_17_12_folder"]:
            g["unique_count"] += 1
        g["total_mb"] = round(g["total_mb"] + m["size_mb"], 2)
        g["total_duration_sec"] = round(g["total_duration_sec"] + m["duration_sec"], 2)
        if m["fps"] >= 110.0:
            g["fps_120_count"] += 1
        elif m["fps"] >= 50.0:
            g["fps_60_count"] += 1
        else:
            g["fps_30_count"] += 1
        if m["is_vertical"]:
            g["vertical_count"] += 1
        else:
            g["horizontal_count"] += 1
        if m["is_hlg_hdr"]:
            g["hlg_hdr_count"] += 1
        if m["is_cinematic"]:
            g["cinematic_count"] += 1

    manifest = {
        "source_dir": str(FOOTAGE_DIR),
        "total_files": len(probed),
        "error_count": len(errors),
        "errors": errors,
        "overview_sheets": overview_paths,
        "multi_frame_sheet_count": len(sheet_targets),
        "in_17_12_overlap_count": sum(1 for m in probed if m["in_17_12_folder"]),
        "edited_duplicate_count": sum(1 for m in probed if m["is_edited_duplicate"]),
        "vertical_count": sum(1 for m in probed if m["is_vertical"]),
        "horizontal_count": sum(1 for m in probed if not m["is_vertical"]),
        "hlg_hdr_count": sum(1 for m in probed if m["is_hlg_hdr"]),
        "fps_120_count": sum(1 for m in probed if m["fps"] >= 110.0),
        "fps_60_count": sum(1 for m in probed if 50.0 <= m["fps"] < 110.0),
        "fps_30_count": sum(1 for m in probed if m["fps"] < 50.0),
        "date_groups": date_groups,
        "drawtext_enabled": use_drawtext,
        "clips": probed,
    }
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\n=== SUMMARY ===")
    print(f"Total files          : {manifest['total_files']} (errors={len(errors)})")
    print(f"Overlap with '17 12' : {manifest['in_17_12_overlap_count']}")
    print(f"Edited IMG_E* dups   : {manifest['edited_duplicate_count']}")
    print(f"Orientation          : vertical={manifest['vertical_count']}, horizontal={manifest['horizontal_count']}")
    print(f"HLG HDR clips        : {manifest['hlg_hdr_count']}")
    print(f"FPS tiers (all)      : 120fps={manifest['fps_120_count']}, 60fps={manifest['fps_60_count']}, 30fps={manifest['fps_30_count']}")
    print(f"Overview sheets      : {len(overview_paths)}")
    print(f"Multi-frame sheets   : {len(sheet_targets)}")
    print(f"Manifest             : {MANIFEST_PATH}")

    print("\n--- By Date Group ---")
    for dg in sorted(date_groups):
        g = date_groups[dg]
        print(
            f"  {dg} | n={g['count']:>3} (uniq={g['unique_count']:>3}, d17={g['in_17_12_count']:>2}) | "
            f"{g['total_mb']:>7.1f} MB | {g['total_duration_sec']:>7.1f}s | "
            f"120f={g['fps_120_count']} 60f={g['fps_60_count']} 30f={g['fps_30_count']} | "
            f"V={g['vertical_count']} H={g['horizontal_count']} HDR={g['hlg_hdr_count']} CIN={g['cinematic_count']}"
        )

    d20 = [m for m in probed if m["date_group"] == "2026-12-20"]
    ranked_d20 = [
        m for m in d20
        if (m.get("audio") or {}).get("dynamic_burst_db") is not None
    ]
    ranked_d20.sort(
        key=lambda m: (m["audio"]["dynamic_burst_db"] or 0.0) + max(0.0, (m["audio"]["mean_volume_db"] or -40.0) + 35.0),
        reverse=True,
    )
    print("\n--- Top 25 Loudest / Highest-Burst 2026-12-20 Clips ---")
    for m in ranked_d20[:25]:
        a = m["audio"]
        orient = "V" if m["is_vertical"] else "H"
        print(
            f"  {m['name']:<13} | {orient} {m['display_width']}x{m['display_height']} | {m['fps']:>5.1f}fps | {m['duration_sec']:>5.2f}s | "
            f"mean={a['mean_volume_db']:>5.1f}dB max={a['max_volume_db']:>5.1f}dB burst={a['dynamic_burst_db']:>4.1f}dB @{a['peak_rms_sec']:>5.1f}s"
        )

    longest_d20 = sorted(d20, key=lambda m: m["duration_sec"], reverse=True)[:10]
    print("\n--- Top 10 Longest 2026-12-20 Clips ---")
    for m in longest_d20:
        orient = "V" if m["is_vertical"] else "H"
        print(f"  {m['name']:<13} | {orient} {m['display_width']}x{m['display_height']} | {m['fps']:>5.1f}fps | {m['duration_sec']:>6.2f}s | {m['creation_date'] or m['mtime_iso']}")

    slow_or_cin = [m for m in probed if m["fps"] >= 110.0 or m["is_cinematic"]]
    print(f"\n--- 120fps+ or Cinematic Clips ({len(slow_or_cin)}) ---")
    for m in slow_or_cin:
        print(f"  {m['name']:<13} | {m['date_group']} | {m['fps']:>5.1f}fps | {m['duration_sec']:>5.2f}s | cin={m['is_cinematic']} | {m['display_width']}x{m['display_height']}")

    late_d20 = [m for m in d20 if (m["creation_date"] or m["mtime_iso"])[11:16] >= "17:15"]
    print(f"\n--- Late-Match / Post-Match Clips (>=17:15 on 2026-12-20): {len(late_d20)} ---")
    for m in late_d20:
        orient = "V" if m["is_vertical"] else "H"
        print(f"  {m['name']:<13} | {(m['creation_date'] or m['mtime_iso'])[11:19]} | {orient} {m['fps']:>5.1f}fps | {m['duration_sec']:>5.2f}s | {m['size_mb']:>6.1f}MB")

    return 0 if not errors else 2


if __name__ == "__main__":
    sys.exit(main())
