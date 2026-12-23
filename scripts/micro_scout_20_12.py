"""Generate fine-grained (0.25-0.35s) tone-mapped SDR micro-scout contact strips for Final Match hero windows."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOOTAGE_DIR = ROOT / "20-12"
MANIFEST_PATH = ROOT / "work/qc/20_12_manifest.json"
OUT_DIR = ROOT / "work/qc/micro_20_12"
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

HLG_TONEMAP = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)

# (filename, start_sec, end_sec, cols, rows, label)
WINDOWS = [
    ("IMG_3049.MOV", 4.0, 18.8, 5, 4, "3049_rally"),
    ("IMG_3045.MOV", 19.0, 35.8, 5, 4, "3045_final_rally"),
    ("IMG_3064.MOV", 0.0, 5.4, 4, 3, "3064_p22_serve"),
    ("IMG_3101.MOV", 1.6, 6.2, 4, 4, "3101_p22_120fps"),
    ("IMG_3108.MOV", 9.0, 14.5, 4, 4, "3108_p22_block"),
    ("IMG_3111.MOV", 6.6, 16.4, 5, 4, "3111_p22_walkout"),
    ("IMG_3143.MOV", 9.0, 17.4, 4, 4, "3143_final_set"),
    ("IMG_3144.MOV", 19.0, 30.0, 4, 3, "3144_handshakes"),
    ("IMG_3145.MOV", 2.4, 7.6, 4, 3, "3145_bench"),
    ("IMG_3151.MOV", 0.5, 6.0, 4, 3, "3151_stage"),
    ("IMG_3152.MOV", 0.0, 2.8, 4, 2, "3152_trophy"),
]


def build_strip(spec: tuple[str, float, float, int, int, str], by_name: dict[str, dict]) -> str:
    fname, t0, t1, cols, rows, label = spec
    meta = by_name[fname]
    src = Path(meta["path"])
    is_hlg = bool(meta["is_hlg_hdr"])
    is_vert = bool(meta["is_vertical"])
    tw, th = (240, 426) if is_vert else (426, 240)
    n = cols * rows
    step = (t1 - t0) / max(1, n - 1)
    out_jpg = OUT_DIR / f"{label}.jpg"
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"micro_{label}_"))
    try:
        base_vf = (
            f"scale={tw}:{th}:force_original_aspect_ratio=decrease,"
            f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2:color=0x111111"
        )
        if is_hlg:
            base_vf += "," + HLG_TONEMAP
        for i in range(n):
            ts = round(t0 + i * step, 2)
            vf = (
                f"{base_vf},"
                f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{ts:.2f}s':"
                f"x=6:y=6:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.70"
            )
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{ts:.3f}", "-i", str(src),
                "-map", "0:v:0", "-frames:v", "1",
                "-vf", vf, "-q:v", "3",
                str(tmp_dir / f"f_{i:02d}.jpg"),
            ]
            subprocess.run(cmd, check=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-framerate", "1", "-i", str(tmp_dir / "f_%02d.jpg"),
                "-vf", f"tile={cols}x{rows}:padding=3:margin=3:color=0x111111",
                "-frames:v", "1", "-q:v", "3",
                str(out_jpg),
            ],
            check=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return str(out_jpg)


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    by_name = {c["name"]: c for c in manifest["clips"]}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(build_strip, w, by_name): w[5] for w in WINDOWS}
        for fut in as_completed(futs):
            print("  wrote", fut.result())
    print("Micro-scout complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
