"""45-60 minute workout video: a fast hook, then the loop footage reshuffled on every pass.

python3 make_loop.py LOOP.mp4 FONT.ttf OUT.mp4 (--music mix.mp3 | --minutes 45) [--bpm 140]
With --music the video is exactly as long as the music.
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
SHOT = 12          # the loop footage changes shot every 12 seconds
SEG = 170          # frames per cut in the body, two cuts from each shot
# phone in hand, bright studio with 1 kg dumbbells, resting, stretching, garden, empty treadmills
SKIP = {3, 6, 7, 8, 15, 23, 26, 27}

# shot number in the loop, second inside the shot, beats, text lines (text, size, colour)
HOOK = [
    (14, 3.0, 2, [("PHONE", 250, WHITE), ("DOWN", 250, GREEN)]),
    (17, 2.3, 2, [("PHONE", 250, WHITE), ("DOWN", 250, GREEN)]),
    (25, 3.5, 2, [("VOLUME", 250, WHITE), ("UP", 250, GREEN)]),
    (11, 9.0, 2, [("VOLUME", 250, WHITE), ("UP", 250, GREEN)]),
    (18, 2.0, 4, [("NO SKIPS", 250, WHITE), ("NO EXCUSES", 250, GREEN)]),
    (31, 3.5, 1, []),
    (19, 2.0, 1, []),
    (12, 3.0, 1, []),
    (32, 7.0, 1, []),
    (20, 1.0, 4, [("LOCK IN.", 250, WHITE)]),
    (21, 5.0, 4, [("LOCK IN.", 250, WHITE), ("TURN UP.", 250, GREEN)]),
    (5, 3.0, 4, [("SETFREQ", 330, GREEN)]),
    (25, 7.0, 4, [("SETFREQ", 330, GREEN)]),
]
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
    p.add_argument("loop")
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

    pool = [(n, n * SHOT + off) for n in range(int(duration(a.loop) // SHOT))
            if n not in SKIP for off in (0.3, 6.1)]

    # beside the output: a 60 minute render needs several GB, which /tmp may not have
    with tempfile.TemporaryDirectory(dir=Path(a.out).resolve().parent) as tmp:
        def hook(i):
            shot, ss, _, lines = HOOK[i]
            frames = cuts[i + 1] - cuts[i]
            text_png(lines, a.font, f"{tmp}/t{i}.png")
            zoom = "(1+0.16*exp(-t*9)+0.02*t)"
            new = i == 0 or HOOK[i - 1][3] != lines
            pop = "50*exp(-t*14)" if new and i else "0"
            run("-ss", shot * SHOT + ss, "-i", a.loop, "-loop", 1, "-i", f"{tmp}/t{i}.png", "-filter_complex",
                f"[0:v]fps={FPS},scale=w='2*trunc({W}*{zoom}/2)':h='2*trunc({H}*{zoom}/2)':eval=frame:flags=lanczos,"
                f"crop={W}:{H},unsharp=5:5:0.6,eq=contrast=1.1:gamma=1.15,setsar=1[b];"
                f"[b][1:v]overlay=0:'{pop}',format=yuv420p[v]",
                "-map", "[v]", "-frames:v", frames, *ENC, f"{tmp}/h{i}.mp4")

        def segment(seg, name, frames=SEG, fade=0):
            end = f",fade=t=out:st={(frames - fade) / FPS}:d={fade / FPS}" if fade else ""
            run("-ss", seg[1], "-i", a.loop, "-vf",
                f"fps={FPS},scale={W}:{H}:flags=lanczos,unsharp=5:5:0.5,setsar=1{end},format=yuv420p",
                "-frames:v", frames, *ENC, f"{tmp}/{name}.mp4")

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
