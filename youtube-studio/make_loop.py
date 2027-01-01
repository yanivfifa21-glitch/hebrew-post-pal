"""45-60 minute workout video: a fast hook, then the clips reshuffled on every pass.

python3 make_loop.py CLIPS_DIR FONT.ttf OUT.mp4 (--music mix.mp3 | --minutes 45) [--bpm 140]
The clips are listed in channels/SETFREQ/pexels_clips.txt. With --music the video is exactly as long as the music.
--hook FILE.json   another hook, as a list like HOOK below; a 5th value true = no zoom punch. --beat0 S = second of the first beat in the music.
--shots FILE.json  [[clip, start, end], ...]: play these whole shots instead of slicing every clip,
                   mirrored on every second pass. For one finished video that is cut into its own shots.
--remind S         with --shots: play CLIPS_DIR/subscribe.mp4 again at the first cut after second S.
"""
import argparse
import json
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
    ("subscribe", 0, 8, []),  # from make_subscribe.py, same --bpm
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


def shot_order(shots, frames):
    """Whole shots filling exactly `frames`: a list of (shot index, mirrored, frames)."""
    for seed in range(1000):
        rng, out, left, turn = random.Random(seed), [], frames, 0
        while left:
            idx = list(range(len(shots)))
            rng.shuffle(idx)
            if out and shots[idx[0]][:2] == shots[out[-1][0]][:2]:
                idx.reverse()
            for i in idx:
                n = min(left, shots[i][2])
                if n:
                    out.append((i, turn % 2, n))
                    left -= n
            turn += 1
        if out[-1][2] >= 4 * FPS:  # room for the closing fade
            return out
    raise SystemExit("no order ends on a long enough shot")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("clips")
    p.add_argument("font")
    p.add_argument("out")
    p.add_argument("--music")
    p.add_argument("--minutes", type=float)
    p.add_argument("--bpm", type=float, default=140)
    p.add_argument("--beat0", type=float, default=0)
    p.add_argument("--hook")
    p.add_argument("--shots")
    p.add_argument("--remind", type=float)
    p.add_argument("--crf", default="20")
    p.add_argument("--preset", default="veryfast")
    a = p.parse_args()
    hook_list = json.loads(Path(a.hook).read_text()) if a.hook else HOOK
    enc = [a.crf if v == "20" else a.preset if v == "veryfast" else v for v in ENC]
    # a finished video keeps its own colours
    hook_look, body_look = (("eq=contrast=1.05:gamma=1.05", "unsharp=5:5:0.5") if a.shots else
                            ("eq=contrast=1.1:gamma=1.15", "eq=contrast=1.06:saturation=0.85"))
    if not (a.music or a.minutes):
        p.error("give --music or --minutes")
    total = round((a.minutes * 60 if a.minutes else duration(a.music)) * FPS)

    beats, cuts = 0, [0]  # measured from zero, so rounding never drifts off the beat
    for s in hook_list:
        beats += s[2]
        cuts.append(round((a.beat0 + beats * 60 / a.bpm) * FPS))
    if total < cuts[-1] + SEG:
        p.error("too short: the hook alone is %.0f seconds" % (cuts[-1] / FPS))

    body = total - cuts[-1]
    if a.shots:  # one frame of margin at both ends, so no neighbouring shot flashes in
        pool = [(c, s + 1 / FPS, int((e - s) * FPS) - 2) for c, s, e in json.loads(Path(a.shots).read_text())]
        again = round(duration(f"{a.clips}/subscribe.mp4") * FPS) - 1 if a.remind else 0
        order = [(*pool[i][:2], flip, n) for i, flip, n in shot_order(pool, body - again)]
        if a.remind:
            at, k = cuts[-1], 0
            while at < a.remind * FPS and k < len(order) - 1:
                at, k = at + order[k][3], k + 1
            order.insert(k, ("subscribe", 0, 0, again))
    else:
        pool = []
        for clip in sorted(Path(a.clips).glob("*.mp4")):
            fits = min(PER_CLIP, int((duration(clip) - 0.2) * FPS / (SEG + 3)))
            pool += [(clip.stem, 0.1 + k * (SEG + 3) / FPS) for k in range(fits)]
        full, rest = divmod(body, SEG)
        order = [(*s, 0, SEG) for s in playlist(pool, full + 1, random.Random(1))]
        order[-1] = (*order[-1][:3], rest)
        order = order if rest else order[:-1]

    # beside the output: a 60 minute render needs several GB, which /tmp may not have
    with tempfile.TemporaryDirectory(dir=Path(a.out).resolve().parent) as tmp:
        text_png([], a.font, f"{tmp}/logo.png")

        def hook(i):
            clip, ss, _, lines, *still = hook_list[i]
            frames = cuts[i + 1] - cuts[i]
            text_png(lines, a.font, f"{tmp}/t{i}.png")
            zoom = "1" if still else "(1+0.16*exp(-t*9)+0.02*t)"
            new = i == 0 or hook_list[i - 1][3] != lines
            pop = "50*exp(-t*14)" if new and i else "0"
            run("-ss", ss, "-i", f"{a.clips}/{clip}.mp4", "-loop", 1, "-i", f"{tmp}/t{i}.png", "-filter_complex",
                f"[0:v]{FILL},scale=w='2*trunc({W}*{zoom}/2)':h='2*trunc({H}*{zoom}/2)':eval=frame:flags=lanczos,"
                f"crop={W}:{H},unsharp=5:5:0.6,{hook_look},setsar=1[b];"
                f"[b][1:v]overlay=0:'{pop}',format=yuv420p[v]",
                "-map", "[v]", "-frames:v", frames, *enc, f"{tmp}/h{i}.mp4")

        def segment(seg, name, fade=0):
            clip, ss, flip, frames = seg
            end = f",fade=t=out:st={(frames - fade) / FPS}:d={fade / FPS}" if fade else ""
            run("-ss", ss, "-i", f"{a.clips}/{clip}.mp4", "-i", f"{tmp}/logo.png", "-filter_complex",
                f"[0:v]{FILL}{',hflip' if flip else ''},{body_look}[b];[b][1:v]overlay=0:0{end},format=yuv420p[v]",
                "-map", "[v]", "-frames:v", frames, *enc, f"{tmp}/{name}.mp4")

        last = order.pop()
        unique = list(dict.fromkeys(order))
        with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as ex:
            jobs = [ex.submit(hook, i) for i in range(len(hook_list))]
            jobs += [ex.submit(segment, s, f"s{i}") for i, s in enumerate(unique)]
            jobs.append(ex.submit(segment, last, "end", min(last[3], 60)))
            for j in jobs:
                j.result()

        names = [f"h{i}" for i in range(len(hook_list))] + [f"s{unique.index(s)}" for s in order] + ["end"]
        Path(tmp, "list.txt").write_text("".join(f"file '{n}.mp4'\n" for n in names))
        audio = ["-i", a.music, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "320k"] if a.music else []
        run("-f", "concat", "-safe", 0, "-i", f"{tmp}/list.txt", *audio, "-c:v", "copy",
            "-t", total / FPS, "-movflags", "+faststart", a.out)
    print(f"{a.out}: {total / FPS:.2f}s, {len(unique) + 1} different cuts")


if __name__ == "__main__":
    main()
