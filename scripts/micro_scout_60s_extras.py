"""Micro-scout the 4 additional action clips for the 60s Grand Final Highlights Reel."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "work/qc/20_12_manifest.json"
OUT_DIR = ROOT / "work/qc/micro_20_12"
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

HLG_TONEMAP = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)

WINDOWS = [
    ("IMG_3136.MOV", 5.8, 8.8, 4, 3, "3136_spike_above_block"),
    ("IMG_3092.MOV", 13.8, 17.0, 4, 3, "3092_block_army_flat"),
    ("IMG_3078.MOV", 4.8, 8.0, 4, 3, "3078_p5_120fps_serve"),
    ("IMG_3058.MOV", 15.2, 19.4, 4, 3, "3058_p17_roar_hug"),
]


def build_strip(spec: tuple[str, float, float, int, int, str], by_name: dict[str, dict]) -> str:
    fname, t0, t1, cols, rows, label = spec
    meta = by_name[fname]
    src = Path(meta["path"])
    is_hlg = bool(meta["is_hlg_hdr"])
    tw, th = 270, 480
    n = cols * rows
    step = (t1 - t0) / max(1, n - 1)
    out_jpg = OUT_DIR / f"{label}.jpg"
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"micro60_{label}_"))
    try:
        base_vf = (
            f"scale={tw}:{th}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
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
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-ss", f"{ts:.3f}", "-i", str(src),
                    "-map", "0:v:0", "-frames:v", "1",
                    "-vf", vf, "-q:v", "3",
                    str(tmp_dir / f"f_{i:02d}.jpg"),
                ],
                check=True,
            )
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
    print("Extra micro-scout complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
