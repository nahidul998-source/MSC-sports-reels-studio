"""Generate sub-second tone-mapped SDR micro-contact sheets for hero cut windows."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOOTAGE_DIR = ROOT / "17 12"
OUT_DIR = ROOT / "work/qc/micro_scout"
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

HLG_TONEMAP_CHAIN = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)

# (out_name, clip_name, start_sec, end_sec, cols, rows)
TARGETS = [
    ("IMG_3021_a", "IMG_3021.MOV", 0.0, 11.5, 6, 4),
    ("IMG_3021_b", "IMG_3021.MOV", 11.5, 23.0, 6, 4),
    ("IMG_3022_micro", "IMG_3022.MOV", 2.0, 11.5, 4, 3),
    ("IMG_3023_micro", "IMG_3023.MOV", 0.0, 5.5, 4, 3),
    ("IMG_2943_micro", "IMG_2943.MOV", 2.5, 19.7, 6, 4),
    ("IMG_2998_micro", "IMG_2998.MOV", 14.5, 22.0, 4, 4),
    ("IMG_2960_micro", "IMG_2960.MOV", 7.0, 12.1, 4, 3),
    ("IMG_2976_micro", "IMG_2976.MOV", 1.5, 9.4, 4, 4),
    ("IMG_2949_micro", "IMG_2949.MOV", 3.0, 8.9, 4, 3),
    ("IMG_2987_micro", "IMG_2987.MOV", 11.5, 19.4, 4, 4),
    ("IMG_2963_micro", "IMG_2963.MOV", 4.5, 8.5, 4, 3),
    ("IMG_2947_micro", "IMG_2947.MOV", 5.5, 8.9, 4, 3),
    ("IMG_2994_micro", "IMG_2994.MOV", 14.5, 20.5, 4, 3),
]


def build_sheet(spec: tuple[str, str, float, float, int, int]) -> str:
    out_name, clip_name, t0, t1, cols, rows = spec
    out_path = OUT_DIR / f"{out_name}.jpg"
    if out_path.is_file() and out_path.stat().st_size > 1024:
        return f"cached: {out_name}"

    src = FOOTAGE_DIR / clip_name
    n = cols * rows
    step = (t1 - t0) / (n - 1)
    timestamps = [round(t0 + i * step, 2) for i in range(n)]

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"micro_{out_name}_"))
    try:
        for idx, ts in enumerate(timestamps):
            frame_out = tmp_dir / f"f_{idx:02d}.jpg"
            vf = (
                "scale=270:480:force_original_aspect_ratio=decrease,"
                "pad=270:480:(ow-iw)/2:(oh-ih)/2,"
                f"{HLG_TONEMAP_CHAIN},"
                f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{ts:.2f}s':"
                "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.70"
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-threads", "2",
                    "-ss", f"{ts:.3f}", "-i", str(src),
                    "-map", "0:v:0", "-frames:v", "1",
                    "-vf", vf, "-q:v", "3", str(frame_out),
                ],
                check=True,
            )

        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-framerate", "1", "-i", str(tmp_dir / "f_%02d.jpg"),
                "-vf", f"tile={cols}x{rows}:padding=4:margin=4:color=0x111111",
                "-frames:v", "1", "-q:v", "4", str(out_path),
            ],
            check=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return f"built: {out_name} ({round(out_path.stat().st_size/1024,1)} KB)"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(build_sheet, s) for s in TARGETS]
        for fut in as_completed(futs):
            print(fut.result())
    return 0


if __name__ == "__main__":
    sys.exit(main())
