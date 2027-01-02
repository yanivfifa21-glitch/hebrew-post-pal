"""Steel titles that stand BEHIND the athlete, for the hook.

pip install rembg onnxruntime
python3 make_titles.py VIDEO.mp4 FONT.ttf CLIPS_DIR SHOTS.json [--bpm 128] [--still]
SHOTS.json: [{"name": "t1", "at": 12.0, "beats": 6, "left": "45", "right": "MIN",
              "box": [70, 130, 1850, 720], "gap": [780, 1130]}, ...]
box = where the words sit, gap = the space between them where the athlete stands.
Optional "extra": [[x0, y0, x1, y1], ...] = areas cut out a second time up close, for plates the full frame misses.
Writes CLIPS_DIR/<name>.mp4 for make_loop.py. --still writes one <name>.jpg each, to check the layout quickly.
"""
import argparse
import json
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1920, 1080, 30
GREEN = np.array([0.08, 0.85, 0.12], np.float32)
rng = np.random.default_rng(3)
XX = np.arange(W, dtype=np.float32)[None, :]
YY = np.arange(H, dtype=np.float32)[:, None]


def fit(text, font, box):
    """Mask of `text` stretched to fill box (x0, y0, x1, y1)."""
    f = ImageFont.truetype(font, 500)
    big = Image.new("L", (int(f.getlength(text)) + 200, 900), 0)
    ImageDraw.Draw(big).text((100, 700), text, font=f, fill=255, anchor="ls")
    out = Image.new("L", (W, H), 0)
    out.paste(big.crop(big.getbbox()).resize((box[2] - box[0], box[3] - box[1]), Image.LANCZOS), box[:2])
    return out


def soft(mask, r):
    return np.asarray(mask.filter(ImageFilter.GaussianBlur(r)), np.float32) / 255


def steel(mask):
    """Brushed steel letters with a bevel and a dark extruded side. Returns premultiplied RGB, alpha, face mask."""
    face = np.asarray(mask, np.float32) / 255
    x0, y0, x1, y1 = mask.getbbox()
    t = np.clip((YY - y0) / (y1 - y0), 0, 1)
    tone = np.interp(t, [0, 0.3, 0.47, 0.5, 0.58, 0.85, 1], [0.95, 0.72, 0.42, 0.16, 0.4, 0.8, 0.55])
    lines = np.asarray(Image.fromarray(rng.random((H // 2 + 1, W // 160 + 2), dtype=np.float32)).resize((W, H), Image.BICUBIC))
    height = soft(mask, 5)
    gy, gx = np.gradient(height)
    lum = tone * (0.82 + 0.36 * lines) - 9 * (gx + gy)
    rgb = np.clip(lum, 0.02, 1.15)[..., None] * np.array([0.93, 1.0, 0.97], np.float32)
    side = np.zeros_like(face)
    for k in range(1, 17):
        side = np.maximum(side, np.roll(face, (k, k // 2), (0, 1)))
    a = np.maximum(face, side)
    rgb = rgb * face[..., None] + np.array([0.02, 0.10, 0.03], np.float32) * (a - face)[..., None]
    return rgb.astype(np.float32), a, face


def shift(arr, dx):
    dx = int(round(dx))
    if not dx:
        return arr
    out = np.zeros_like(arr)
    if dx > 0:
        out[:, dx:] = arr[:, :-dx]
    else:
        out[:, :dx] = arr[:, -dx:]
    return out


def frames(video, at, count):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-i", video, "-frames:v", str(count), "-vf",
                          f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)


def main():
    from rembg import new_session, remove
    p = argparse.ArgumentParser()
    for name in ("video", "font", "clips", "shots"):
        p.add_argument(name)
    p.add_argument("--bpm", type=float, default=128)
    p.add_argument("--still", action="store_true")
    a = p.parse_args()
    session = new_session("isnet-general-use")
    beat = 60 / a.bpm * FPS
    for shot in json.load(open(a.shots)):
        x0, y0, x1, y1 = shot["box"]
        halves = [fit(shot["left"], a.font, (x0, y0, shot["gap"][0], y1)),
                  fit(shot["right"], a.font, (shot["gap"][1], y0, x1, y1))]
        words = [(*steel(m), soft(m, 34) * 0.75 + soft(m, 9) * 0.5) for m in halves]
        n = round(shot["beats"] * beat) + 2
        pics = frames(a.video, shot["at"], n)
        ff = None if a.still else subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
             "-i", "-", "-c:v", "libx264", "-crf", "14", "-preset", "veryfast", "-pix_fmt", "yuv420p",
             f"{a.clips}/{shot['name']}.mp4"], stdin=subprocess.PIPE)
        last, who = None, None
        for i in ([n // 2] if a.still else range(len(pics))):
            pic = pics[i]
            if last is None or not np.array_equal(pic, last):  # 24 fps footage repeats frames at 30
                who = np.zeros((H, W, 1), np.float32)
                for l, t, r, b in [(0, 0, W, H), *shot.get("extra", [])]:
                    part = remove(Image.fromarray(pic[t:b, l:r]), session=session, only_mask=True)
                    part = np.asarray(part, np.float32)[..., None] / 255
                    who[t:b, l:r] = np.maximum(who[t:b, l:r], part)
                who = np.clip((who - 0.25) * 2, 0, 1)
                last = pic
            back = pic.astype(np.float32) / 255
            front = back
            slam = (1 - min(1, (i + 1) / 6)) ** 2 * 1000  # words fly in from the sides
            pulse = 0.65 + 0.6 * np.exp(-(i % beat) / 4)
            back = back * 0.72
            sweep = np.exp(-((XX + YY * 0.35 - (i / n * 1.7 - 0.2) * W) / 70) ** 2)[..., None] * 0.7
            for sign, (rgb, al, face, glow) in zip((-1, 1), words):
                dx = sign * slam
                al, face, glow, rgb = (shift(v, dx) for v in (al, face, glow, rgb))
                back = back + glow[..., None] * GREEN * pulse
                back = back * (1 - al[..., None]) + rgb + sweep * face[..., None]
            out = back * (1 - who) + front * who
            out = (np.clip(out, 0, 1) * 255).astype(np.uint8)
            if a.still:
                Image.fromarray(out).save(f"{a.clips}/{shot['name']}.jpg", quality=92)
            else:
                ff.stdin.write(out.tobytes())
        if ff:
            ff.stdin.close()
            if ff.wait():
                raise SystemExit("ffmpeg failed")


if __name__ == "__main__":
    main()
