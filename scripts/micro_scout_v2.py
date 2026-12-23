"""Sub-second micro-scout sheets for newly promoted A+ clips using the V2 Pro Skin LUT."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "work/qc/micro_scout_v2"
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

HLG_V2 = (
    "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)

TARGETS = [
    ("IMG_2938_v2", "IMG_2938.MOV", 0.5, 2.55, 4, 2),
    ("IMG_2939_v2", "IMG_2939.MOV", 3.5, 7.5, 4, 3),
    ("IMG_2942_v2", "IMG_2942.MOV", 10.2, 16.5, 4, 3),
    ("IMG_2957_v2", "IMG_2957.MOV", 9.5, 16.6, 4, 3),
    ("IMG_2985_v2", "IMG_2985.MOV", 0.0, 10.8, 4, 3),
    ("IMG_2991_v2", "IMG_2991.MOV", 12.2, 17.8, 4, 3),
    ("IMG_2997_v2", "IMG_2997.MOV", 8.5, 16.8, 4, 3),
]


def build_sheet(spec: tuple[str, str, float, float, int, int]) -> str:
    out_name, clip_name, t0, t1, cols, rows = spec
    out_path = OUT_DIR / f"{out_name}.jpg"
    src = f"17 12/{clip_name}"
    n = cols * rows
    step = (t1 - t0) / (n - 1)
    timestamps = [round(t0 + i * step, 2) for i in range(n)]

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"v2m_{out_name}_"))
    try:
        for idx, ts in enumerate(timestamps):
            frame_out = tmp_dir / f"f_{idx:02d}.jpg"
            vf = (
                "scale=270:480:force_original_aspect_ratio=decrease,"
                "pad=270:480:(ow-iw)/2:(oh-ih)/2,"
                f"{HLG_V2},lut3d=presets/luts/msclub_pro_skin_indoor.cube,cas=strength=0.30,"
                f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{ts:.2f}s':"
                "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.70"
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-threads", "2",
                    "-ss", f"{ts:.3f}", "-i", src,
                    "-map", "0:v:0", "-frames:v", "1",
                    "-vf", vf, "-q:v", "3", str(frame_out),
                ],
                cwd=ROOT,
                check=True,
            )

        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-framerate", "1", "-i", str(tmp_dir / "f_%02d.jpg"),
                "-vf", f"tile={cols}x{rows}:padding=4:margin=4:color=0x111111",
                "-frames:v", "1", "-q:v", "4", str(out_path),
            ],
            cwd=ROOT,
            check=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return f"built: {out_name} ({round(out_path.stat().st_size/1024,1)} KB)"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=5) as pool:
        for fut in as_completed([pool.submit(build_sheet, s) for s in TARGETS]):
            print(fut.result())
    return 0


if __name__ == "__main__":
    sys.exit(main())
