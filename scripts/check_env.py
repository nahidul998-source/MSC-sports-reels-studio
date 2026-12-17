"""Preflight environment, FFmpeg filter, config, and asset readiness check."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_DIRS = [
    "footage/raw",
    "brand/logos",
    "brand/fonts",
    "brand/intros_outros",
    "assets/music",
    "assets/sfx",
    "work/proxies",
    "work/edl",
    "work/qc",
    "exports",
    "presets",
    "scripts",
]

REQUIRED_TOOLS = ["ffmpeg", "ffprobe", "uv", "node", "git"]

REQUIRED_FFMPEG_FILTERS = [
    "minterpolate",
    "loudnorm",
    "blackdetect",
    "ebur128",
    "eq",
    "unsharp",
    "crop",
    "scale",
    "overlay",
    "sidechaincompress",
    "subtitles",
]

DROP_ZONES = {
    "footage_raw": ("footage/raw", {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts", ".m2ts"}),
    "brand_logos": ("brand/logos", {".png", ".svg", ".webp"}),
    "brand_fonts": ("brand/fonts", {".ttf", ".otf"}),
    "brand_intros_outros": ("brand/intros_outros", {".mp4", ".mov", ".mkv", ".webm"}),
    "assets_music": ("assets/music", {".mp3", ".wav", ".aac", ".flac", ".m4a", ".ogg"}),
    "assets_sfx": ("assets/sfx", {".mp3", ".wav", ".aac", ".flac", ".m4a", ".ogg"}),
}


def check_tools() -> tuple[dict[str, str | None], list[str]]:
    """Verify required CLI tools exist on PATH."""
    found: dict[str, str | None] = {}
    missing: list[str] = []
    for tool in REQUIRED_TOOLS:
        path = shutil.which(tool)
        found[tool] = path
        if not path:
            missing.append(tool)
    return found, missing


def check_ffmpeg_filters(ffmpeg_path: str | None) -> tuple[dict[str, bool], list[str]]:
    """Query ffmpeg -filters and verify required filters are compiled in."""
    if not ffmpeg_path:
        return {f: False for f in REQUIRED_FFMPEG_FILTERS}, list(REQUIRED_FFMPEG_FILTERS)

    proc = subprocess.run(
        [ffmpeg_path, "-hide_banner", "-filters"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    output = f"{proc.stdout}\n{proc.stderr}"
    status: dict[str, bool] = {}
    missing: list[str] = []
    for flt in REQUIRED_FFMPEG_FILTERS:
        ok = bool(re.search(rf"\b{re.escape(flt)}\b", output))
        status[flt] = ok
        if not ok:
            missing.append(flt)
    return status, missing


def check_directories() -> list[str]:
    """Verify all expected workspace directories exist."""
    missing: list[str] = []
    for rel in REQUIRED_DIRS:
        if not (ROOT / rel).is_dir():
            missing.append(rel)
    return missing


def load_json_config(rel_path: str) -> tuple[dict | None, str | None]:
    """Load and parse a JSON configuration file."""
    target = ROOT / rel_path
    if not target.is_file():
        return None, f"Missing file: {rel_path}"
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None, f"Expected JSON object in {rel_path}"
        return data, None
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON in {rel_path}: {exc}"


def inventory_drop_zones() -> dict[str, list[str]]:
    """List user-supplied files inside asset drop-zone folders."""
    inventory: dict[str, list[str]] = {}
    for key, (rel_dir, valid_exts) in DROP_ZONES.items():
        folder = ROOT / rel_dir
        files: list[str] = []
        if folder.is_dir():
            for item in sorted(folder.iterdir()):
                if item.is_file() and item.name != ".gitkeep":
                    tag = "" if item.suffix.lower() in valid_exts else " (unexpected extension)"
                    files.append(f"{item.name}{tag}")
        inventory[key] = files
    return inventory


def inventory_external_sources() -> tuple[list[dict], str | None]:
    """Read optional footage/sources.json and inventory enabled read-only video folders."""
    sources_file = ROOT / "footage/sources.json"
    if not sources_file.is_file():
        return [], None

    data, err = load_json_config("footage/sources.json")
    if err or not data:
        return [], err

    valid_exts = DROP_ZONES["footage_raw"][1]
    results: list[dict] = []
    for entry in data.get("sources", []):
        if not isinstance(entry, dict) or not entry.get("enabled", True):
            continue
        raw_path = entry.get("path", "")
        src_path = Path(raw_path)
        clips: list[Path] = []
        total_bytes = 0
        if src_path.is_dir():
            for item in sorted(src_path.rglob("*")):
                if item.is_file() and item.suffix.lower() in valid_exts:
                    clips.append(item)
                    total_bytes += item.stat().st_size
        results.append(
            {
                "id": entry.get("id", "<unnamed>"),
                "label": entry.get("label", raw_path),
                "path": str(src_path),
                "exists": src_path.is_dir(),
                "clip_count": len(clips),
                "total_bytes": total_bytes,
            }
        )
    return results, None


def main() -> int:
    print(f"Workspace: {ROOT}\n")

    tools, missing_tools = check_tools()
    print("[1/5] CLI Tools")
    for name, path in tools.items():
        print(f"  - {name:<8}: {path or 'MISSING'}")

    filters, missing_filters = check_ffmpeg_filters(tools.get("ffmpeg"))
    print("\n[2/5] FFmpeg Filters")
    for flt, ok in filters.items():
        print(f"  - {flt:<18}: {'OK' if ok else 'MISSING'}")

    missing_dirs = check_directories()
    print("\n[3/5] Workspace Directories")
    if missing_dirs:
        for d in missing_dirs:
            print(f"  - MISSING: {d}")
    else:
        print(f"  - All {len(REQUIRED_DIRS)} workspace directories present.")

    print("\n[4/5] Configuration Files")
    brand_cfg, brand_err = load_json_config("brand/brand_config.json")
    styles_cfg, styles_err = load_json_config("presets/styles.json")
    config_errors: list[str] = []
    if brand_err:
        config_errors.append(brand_err)
        print(f"  - brand/brand_config.json : ERROR ({brand_err})")
    else:
        club = brand_cfg.get("club_name_en", "<unset>")
        print(f"  - brand/brand_config.json : OK (club={club})")

    if styles_err:
        config_errors.append(styles_err)
        print(f"  - presets/styles.json     : ERROR ({styles_err})")
    else:
        presets = list((styles_cfg.get("presets") or {}).keys())
        print(f"  - presets/styles.json     : OK (presets={', '.join(presets)})")

    inventory = inventory_drop_zones()
    ext_sources, ext_err = inventory_external_sources()
    if ext_err:
        config_errors.append(ext_err)

    print("\n[5/5] User Asset Drop-Zones")
    for key, (rel_dir, _) in DROP_ZONES.items():
        items = inventory[key]
        if items:
            print(f"  - {rel_dir:<22}: {len(items)} file(s) -> {', '.join(items[:5])}")
        else:
            print(f"  - {rel_dir:<22}: EMPTY (awaiting user files)")
    for src in ext_sources:
        if not src["exists"]:
            print(f"  - external[{src['id']}]: MISSING PATH ({src['path']})")
        else:
            size_mb = src["total_bytes"] / (1024 * 1024)
            size_str = f"{size_mb / 1024:.2f} GB" if size_mb >= 1024 else f"{size_mb:.1f} MB"
            print(
                f"  - external[{src['id']}]: {src['clip_count']} clip(s), {size_str} -> {src['path']}"
            )

    hard_failures = bool(missing_tools or missing_filters or missing_dirs or config_errors)
    has_ext_footage = any(src["clip_count"] > 0 for src in ext_sources)
    has_footage = bool(inventory["footage_raw"]) or has_ext_footage
    has_music = bool(inventory["assets_music"])
    has_brand_assets = bool(inventory["brand_logos"] or inventory["brand_fonts"])

    print("\n--- Summary ---")
    if hard_failures:
        print("ENV_STATUS   : FAILED")
        if missing_tools:
            print(f"Missing tools: {', '.join(missing_tools)}")
        if missing_filters:
            print(f"Missing filters: {', '.join(missing_filters)}")
        if missing_dirs:
            print(f"Missing dirs : {', '.join(missing_dirs)}")
        if config_errors:
            print(f"Config errors: {'; '.join(config_errors)}")
        return 1

    print("ENV_STATUS   : OK")
    if has_footage and has_music and has_brand_assets:
        print("ASSET_STATUS : READY_TO_EDIT")
    elif has_footage:
        print("ASSET_STATUS : PARTIAL_ASSETS (footage present; check music/logos/fonts)")
    else:
        print("ASSET_STATUS : WAITING_FOR_ASSETS (drop raw clips into footage/raw/ and brand files into brand/)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
