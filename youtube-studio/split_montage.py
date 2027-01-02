"""Cut the 6:36 SETFREQ gym montage (33 shots, 12 s each) into clips for make_loop.py.

python3 split_montage.py setfreq-workout-mix-v4-1080p.mp4 CLIPS_DIR
Crops out black bars and the burned-in logo: make_loop.py adds its own.
"""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKIP = {6, 7, 15, 26,   # nobody is training
        12, 20, 31}     # also in pexels_clips.txt
BARS = {11: 34, 24: 62, 25: 36, 27: 46, 32: 36}  # black bar above the picture, pixels
LOGO_TOP = 980


def split(n):
    out = Path(sys.argv[2], f"m{n:02d}.mp4")
    if out.exists():
        return n, "already there"
    start = n * 12 + (1 if n == 0 else 0.1)  # the montage opens with a fade from black
    src = ["ffmpeg", "-hide_banner", "-y", "-ss", str(start), "-t", str(n * 12 + 11.9 - start), "-i", sys.argv[1]]
    top = BARS.get(n, 0)
    h = LOGO_TOP - top
    w = h * 16 // 9
    vf = f"crop={w}:{h}:{(1920 - w) // 2}:{top},scale=1920:1080:flags=lanczos,setsar=1"
    subprocess.run([*src, "-vf", vf, "-an", "-c:v", "libx264", "-crf", "15", "-preset", "veryfast",
                    str(out)], check=True, capture_output=True)
    return n, vf


with ThreadPoolExecutor(3) as ex:
    for r in ex.map(split, [n for n in range(33) if n not in SKIP]):
        print(*r)
