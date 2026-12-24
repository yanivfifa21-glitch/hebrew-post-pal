"""45-60 minute workout video: a fast hook, then the clips reshuffled on every pass.

python3 make_loop.py CLIPS_DIR FONT.ttf OUT.mp4 (--music mix.mp3 | --minutes 45) [--bpm 140]
The clips are listed in channels/SETFREQ/pexels_clips.txt. With --music the video is exactly as long as the music.
"""
import argparse
import os
import random
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30
GREEN, WHITE = (57, 255, 20), (255, 255, 255)
SEG = 170          # frames per cut in the body
PER_CLIP = 4       # most cuts taken from one clip

# clip, second inside it, beats, text lines (text, size, colour)
HOOK = [
    ("6388436", 4.0, 2, [("PHONE", 250, WHITE), ("DOWN", 250, GREEN)]),
    ("4806570", 2.0, 2, [("PHONE", 250, WHITE), ("DOWN", 250, GREEN)]),
    ("5319099", 6.0, 2, [("VOLUME", 250, WHITE), ("UP", 250, GREEN)]),
    ("4438088", 2.0, 2, [("VOLUME", 250, WHITE), ("UP", 250, GREEN)]),
    ("5319755", 7.0, 4, [("NO SKIPS", 250, WHITE), ("NO EXCUSES", 250, GREEN)]),
    ("5320001", 6.0, 1, []),
    ("5320004", 4.0, 1, []),
    ("4804853", 3.5, 1, []),
    ("6390166", 3.0, 1, []),
    ("6702515", 1.6, 4, [("LOCK IN.", 250, WHITE)]),
    ("5319759", 5.0, 4, [("LOCK IN.", 250, WHITE), ("TURN UP.", 250, GREEN)]),
    ("4367541", 6.0, 4, [("SETFREQ", 330, GREEN)]),
    ("10441577", 7.0, 4, [("SETFREQ", 330, GREEN)]),
]
FILL = f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1"
ENC = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
       "-r", str(FPS), "-video_track_timescale", "15360", "-threads", "2"]


def run(*cmd):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, cmd)], check=True)


def duration(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]))


def text_png(lines, font, path):
    img = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(img)
    fonts = [ImageFont.truetype(font, size) for _, size, _ in lines]
    boxes = [d.textbbox((0, 0), t, font=f, anchor="lt")[3] for (t, _, _), f in zip(lines, fonts)]
    y = H - 90 - sum(boxes) - 50 * (len(lines) - 1)  # bottom left, clear of the faces
    for (text, _, colour), f, h in zip(lines, fonts, boxes):
        d.text((90, y), text, font=f, fill=colour, anchor="lt", stroke_width=12, stroke_fill="black")
        y += h + 50
    d.text((W - 40, H - 35), "SETFREQ", font=ImageFont.truetype(font, 48), fill=GREEN, anchor="rb")
    img.save(path)


def playlist(pool, count, rng):
    """`count` segments: every one plays once per pass, and one shot never follows itself."""
    out = []
    while len(out) < count:
        left = pool[:]
        rng.shuffle(left)
        while left:
            seg = next((s for s in left if not out or s[0] != out[-1][0]), left[0])
            left.remove(seg)
            out.append(seg)
    return out[:count]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("clips")
    p.add_argument("font")
    p.add_argument("out")
    p.add_argument("--music")
    p.add_argument("--minutes", type=float)
    p.add_argument("--bpm", type=float, default=140)
    a = p.parse_args()
    if not (a.music or a.minutes):
        p.error("give --music or --minutes")
    total = round((a.minutes * 60 if a.minutes else duration(a.music)) * FPS)

    beats, cuts = 0, [0]  # measured from zero, so rounding never drifts off the beat
    for s in HOOK:
        beats += s[2]
        cuts.append(round(beats * 60 / a.bpm * FPS))
    if total < cuts[-1] + SEG:
        p.error("too short: the hook alone is %.0f seconds" % (cuts[-1] / FPS))

    pool = []
    for clip in sorted(Path(a.clips).glob("*.mp4")):
        fits = min(PER_CLIP, int((duration(clip) - 0.2) * FPS / (SEG + 3)))
        pool += [(clip.stem, 0.1 + k * (SEG + 3) / FPS) for k in range(fits)]

    # beside the output: a 60 minute render needs several GB, which /tmp may not have
    with tempfile.TemporaryDirectory(dir=Path(a.out).resolve().parent) as tmp:
        text_png([], a.font, f"{tmp}/logo.png")

        def hook(i):
            clip, ss, _, lines = HOOK[i]
            frames = cuts[i + 1] - cuts[i]
            text_png(lines, a.font, f"{tmp}/t{i}.png")
            zoom = "(1+0.16*exp(-t*9)+0.02*t)"
            new = i == 0 or HOOK[i - 1][3] != lines
            pop = "50*exp(-t*14)" if new and i else "0"
            run("-ss", ss, "-i", f"{a.clips}/{clip}.mp4", "-loop", 1, "-i", f"{tmp}/t{i}.png", "-filter_complex",
                f"[0:v]{FILL},scale=w='2*trunc({W}*{zoom}/2)':h='2*trunc({H}*{zoom}/2)':eval=frame:flags=lanczos,"
                f"crop={W}:{H},unsharp=5:5:0.6,eq=contrast=1.1:gamma=1.15,setsar=1[b];"
                f"[b][1:v]overlay=0:'{pop}',format=yuv420p[v]",
                "-map", "[v]", "-frames:v", frames, *ENC, f"{tmp}/h{i}.mp4")

        def segment(seg, name, frames=SEG, fade=0):
            end = f",fade=t=out:st={(frames - fade) / FPS}:d={fade / FPS}" if fade else ""
            run("-ss", seg[1], "-i", f"{a.clips}/{seg[0]}.mp4", "-i", f"{tmp}/logo.png", "-filter_complex",
                f"[0:v]{FILL},eq=contrast=1.06:saturation=0.85[b];[b][1:v]overlay=0:0{end},format=yuv420p[v]",
                "-map", "[v]", "-frames:v", frames, *ENC, f"{tmp}/{name}.mp4")

        full, rest = divmod(total - cuts[-1], SEG)
        order = playlist(pool, full + 1, random.Random(1))
        with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as ex:
            jobs = [ex.submit(hook, i) for i in range(len(HOOK))]
            jobs += [ex.submit(segment, s, f"s{pool.index(s)}") for s in dict.fromkeys(order[:full])]
            if rest:
                jobs.append(ex.submit(segment, order[full], "end", rest, min(rest, 60)))
            for j in jobs:
                j.result()

        names = [f"h{i}" for i in range(len(HOOK))] + [f"s{pool.index(s)}" for s in order[:full]]
        names += ["end"] if rest else []
        Path(tmp, "list.txt").write_text("".join(f"file '{n}.mp4'\n" for n in names))
        audio = ["-i", a.music, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "320k"] if a.music else []
        run("-f", "concat", "-safe", 0, "-i", f"{tmp}/list.txt", *audio, "-c:v", "copy",
            "-t", total / FPS, "-movflags", "+faststart", a.out)
    print(f"{a.out}: {total / FPS:.2f}s, {len(pool)} different cuts")


if __name__ == "__main__":
    main()
