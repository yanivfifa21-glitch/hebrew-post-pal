"""Join songs into one mix.

python3 join_songs.py OUT.wav 01.mp3 02.mp3 ...
Trims silence at the ends of each song, overlaps neighbours by 2 s and prints the YouTube chapters.
"""
import subprocess
import sys

import numpy as np

SR, OVERLAP = 48000, 2.0


def load(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    x = np.frombuffer(raw, np.float32).reshape(-1, 2)
    loud = np.flatnonzero(np.abs(x).max(1) > 0.004)
    return x[loud[0]:loud[-1] + 1]


def join(parts, overlaps):
    """Overlap-add with equal-power fades. Returns the mix and the sample where each part starts."""
    starts = [0]
    for p, o in zip(parts, overlaps):
        starts.append(starts[-1] + len(p) - o)
    mix = np.zeros((starts[-1] + len(parts[-1]), 2), np.float32)
    for i, (p, s) in enumerate(zip(parts, starts)):
        p = p.copy()
        if i:
            o = overlaps[i - 1]
            p[:o] *= np.sin(np.linspace(0, np.pi / 2, o))[:, None]
        if i < len(overlaps):
            o = overlaps[i]
            p[-o:] *= np.cos(np.linspace(0, np.pi / 2, o))[:, None]
        mix[s:s + len(p)] += p
    return mix, starts


if __name__ == "__main__":
    ones = np.ones((100, 2), np.float32)
    m, st = join([ones, ones], [20])
    assert len(m) == 180 and st == [0, 80] and abs((m[80:100, 0] ** 2).max() - 2) < 0.01

    out, *songs = sys.argv[1:]
    mix, starts = join([load(s) for s in songs], [int(OVERLAP * SR)] * (len(songs) - 1))
    peak = np.abs(mix).max()
    if peak > 0.89:  # -1 dB, so the AAC encode cannot clip
        mix *= 0.89 / peak
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s24le", out], input=mix.tobytes(), check=True)
    for s, path in zip(starts, songs):
        print(f"{s // SR // 60}:{s // SR % 60:02d} {path}")
    print(f"length {len(mix) / SR:.2f}s, peak before scaling {20 * np.log10(peak):.1f} dB")
