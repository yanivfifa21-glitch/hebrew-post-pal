"""SUBSCRIBE slam for the hook: a red plate and stone letters hit a concrete wall on the beat.

python3 make_subscribe.py FONT.ttf CLIPS_DIR/subscribe.mp4 [--bpm 128]
8 beats long: plate lands on beat 1, letters on beat 2, tagline on beat 3, all fly out at the end.
"""
import argparse
import subprocess

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1920, 1080, 30
CX, CY = W // 2, 500
rng = np.random.default_rng(7)


def noise(w, h, cell):
    """Smooth noise, 0..1: octaves from `cell` pixels down."""
    out, amp, total = np.zeros((h, w), np.float32), 1.0, 0.0
    while cell >= 2:
        small = rng.random((h // cell + 3, w // cell + 3), dtype=np.float32)
        out += amp * np.asarray(Image.fromarray(small).resize((w, h), Image.BICUBIC))
        total += amp
        amp, cell = amp * 0.55, cell // 2
    return np.clip(out / total, 0, 1)


def relief(height, k):
    gy, gx = np.gradient(height)
    return np.clip(1 - k * (gx + gy), 0.3, 1.9)


def blur(a, r):
    """Gaussian blur in floats: Pillow only blurs 8-bit, which shows as steps in the bevels."""
    fy, fx = np.fft.fftfreq(H)[:, None], np.fft.rfftfreq(W)[None, :]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2 * (np.pi * r) ** 2 * (fx ** 2 + fy ** 2)), (H, W)).astype(np.float32)


def crack_map():
    """How far from the impact each cracked pixel is (0 = no crack), so cracks can grow outwards."""
    img = Image.new("F", (W, H), 0)
    d = ImageDraw.Draw(img)

    def walk(x, y, ang, width, dist, left):
        while left > 0 and width > 0.8:
            step = rng.uniform(14, 40)
            ang += rng.normal(0, 0.42)
            nx, ny = x + np.cos(ang) * step, y + np.sin(ang) * step * 0.8
            dist += step
            d.line([x, y, nx, ny], fill=float(dist), width=max(1, round(width)))
            if rng.random() < 0.22:
                walk(nx, ny, ang + rng.choice([-1, 1]) * rng.uniform(0.5, 1.1), width * 0.65, dist, left * 0.6)
            x, y, left, width = nx, ny, left - step, width * 0.965

    for a in np.linspace(0, 2 * np.pi, 13)[:-1]:
        walk(CX + np.cos(a) * 330, CY + np.sin(a) * 90, a + rng.normal(0, 0.2), 7, 1, rng.uniform(420, 820))
    return np.asarray(img)


def plate():
    w, h = 1180, 300
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([CX - w // 2, CY - h // 2, CX + w // 2, CY + h // 2], 44, fill=255)
    m = np.asarray(mask, np.float32) / 255
    shade = relief(blur(m, 7) * 60, 0.14) * (0.8 + 0.4 * noise(W, H, 90))
    shine = np.exp(-((np.arange(W) - CX + 120) / 330.0) ** 2)[None, :] * 0.35
    rgb = np.array([205, 12, 28], np.float32) * (shade + shine)[..., None]
    return layer(rgb, m)


def letters(font):
    f = ImageFont.truetype(font, 214)
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    tw = d.textlength("SUBSCRIBE", font=f)
    x0 = CX - (tw + 200) / 2
    d.text((x0 + 200, CY), "SUBSCRIBE", font=f, fill=255, anchor="lm")
    d.polygon([(x0 + 8, CY - 82), (x0 + 8, CY + 82), (x0 + 150, CY)], fill=255)
    face = np.asarray(mask, np.float32) / 255
    side = mask
    for k in range(1, 15):  # depth
        side = ImageChops.lighter(side, ImageChops.offset(mask, k, k))
    side = np.asarray(side, np.float32) / 255
    stone = noise(W, H, 24)
    lit = relief(blur(face, 4) * 60 + stone * 26, 0.13) * (0.75 + 0.5 * stone)
    rgb = np.array([226, 222, 212], np.float32) * lit[..., None]
    rgb = rgb * face[..., None] + np.array([46, 42, 40], np.float32) * (1 - face[..., None])
    return layer(rgb, side)


def layer(rgb, alpha):
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha * 255]).astype(np.uint8), "RGBA")


def moved(img, scale=1.0, dx=0, soft=0):
    if scale != 1 or dx:
        k = 1 / scale
        img = img.transform((W, H), Image.AFFINE, (k, 0, CX - k * (CX + dx), 0, k, CY - k * CY), Image.BILINEAR)
    return img.filter(ImageFilter.BoxBlur((soft, 0) if dx else soft)) if soft else img


def main():
    p = argparse.ArgumentParser()
    p.add_argument("font")
    p.add_argument("out")
    p.add_argument("--bpm", type=float, default=128)
    a = p.parse_args()
    beat = 60 / a.bpm * FPS
    frames = round(8 * beat) + 2  # the hook trims to its own cut
    hits = [round(beat), round(2 * beat)]
    lights_on, leave = round(3 * beat), round(8 * beat) - 8

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    tex = noise(W, H, 260)
    wall = (0.35 + 0.65 * tex) * relief(tex * 40 + noise(W, H, 12) * 5, 0.22)
    vignette = np.clip(1.15 - ((xx - CX) / 1250) ** 2 - ((yy - CY) / 820) ** 2, 0.12, 1)
    base = (wall * vignette)[..., None] * np.array([74, 74, 80], np.float32)
    cracks = crack_map()
    cones = np.zeros((H, W), np.float32)
    for x in (300, CX, W - 300):
        spread = 60 + yy * 0.42
        cones += np.exp(-(((xx - x) - (CX - x) * yy / H * 0.35) / spread) ** 2) * np.exp(-yy / 620)
        cones += 1.6 * np.exp(-(((xx - x) / 90) ** 2 + ((yy + 10) / 60) ** 2))
    smoke = noise(W * 2, H, 340)
    low = np.clip((yy - 430) / 650, 0, 1) ** 1.3

    parts = [plate(), letters(a.font)]
    shadows = []
    for img in parts:
        s = np.asarray(img.getchannel("A"), np.float32) / 255
        shadows.append(np.roll(blur(s, 26), (34, 16), (0, 1)))
    tag = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(tag).text((CX, 770), "FOR YOUR NEXT WORKOUT", font=ImageFont.truetype(a.font, 92),
                             fill=(57, 255, 20, 255), anchor="mm", stroke_width=5, stroke_fill=(0, 0, 0, 255))

    n = 420  # debris thrown out by the second hit
    ang = rng.uniform(0, 2 * np.pi, n)
    px, py = CX + np.cos(ang) * rng.uniform(300, 620, n), CY + np.sin(ang) * rng.uniform(80, 170, n)
    vx, vy = np.cos(ang) * rng.uniform(4, 30, n), np.sin(ang) * rng.uniform(4, 24, n) - 7
    size = rng.uniform(1.5, 7, n)

    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "14", "-preset", "veryfast",
                           "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
    for i in range(frames):
        t2 = i - hits[1]
        light = 0.0 if i < lights_on else 1.0 if i > lights_on + 5 else (0.9, 0.2, 1.0, 0.4, 0.8, 1.0)[i - lights_on]
        flash = sum(np.exp(-(i - h) / 2.5) for h in hits if i >= h)
        frame = base * (0.75 + 0.45 * light + 0.9 * flash)
        if t2 >= 0:
            grown = (cracks > 0) & (cracks < 90 + 900 * (1 - np.exp(-t2 / 4)))
            edge = np.roll(grown, (2, 2), (0, 1)) & ~grown
            frame[grown] *= 0.08
            frame[edge] *= 1.6
        frame += (cones * light)[..., None] * wall[..., None] * np.array([34, 125, 30], np.float32)
        for k, (img, h) in enumerate(zip(parts, hits)):
            if i < h - 5:
                continue
            u = min(1, (i - h + 5) / 5)
            settle = 0.035 * np.exp(-(i - h) / 2.0) * np.cos((i - h) * 1.6) if i >= h else 0
            scale = 1 + 2.6 * (1 - u) ** 1.5 - settle
            out = max(0, i - leave)
            dx = int((-1 if k == 0 else 1) * 9 * out ** 2.9) if out else 0
            shot = moved(img, scale, dx, min(120, 12 * out) if out else round(14 * (1 - u)))
            if not out:
                frame *= (1 - 0.75 * u ** 3 * shadows[k])[..., None]
            rgba = np.asarray(shot, np.float32)
            al = rgba[..., 3:] / 255 * min(1, 0.25 + u)
            frame = frame * (1 - al) + rgba[..., :3] * al * (0.85 + 0.2 * light + 0.25 * flash)
        if lights_on <= i < leave + 3:
            rgba = np.asarray(moved(tag, 1 + 0.35 * max(0, 1 - (i - lights_on) / 4)), np.float32)
            al = rgba[..., 3:] / 255
            frame = frame * (1 - al) + rgba[..., :3] * al
        puff = 0.22 + (0.55 * np.exp(-t2 / 16) if t2 >= 0 else 0)
        s = smoke[:, i * 5:i * 5 + W]
        dust = np.clip(s - 0.42, 0, 1) * 3.2 * puff * (0.25 + low)
        frame = frame * (1 - dust[..., None] * 0.8) + dust[..., None] * np.array([52, 62, 52], np.float32) * (1 + light)
        img = Image.fromarray(np.clip(frame, 0, 255).astype(np.uint8))
        if t2 >= 0:
            d = ImageDraw.Draw(img)
            X, Y = px + vx * t2 * 0.9, py + vy * t2 + 0.55 * t2 ** 2
            for x, y, r, g in zip(X, Y, size, rng.integers(60, 150, n)):
                d.polygon([(x - r, y), (x, y - r * 0.8), (x + r, y + r * 0.3), (x, y + r)], fill=(g, g, g - 5))
        shake = sum(np.exp(-(i - h) / 4) * amp for h, amp in zip(hits, (12, 26)) if i >= h)
        ox, oy = shake * np.sin(i * 2.3), shake * np.cos(i * 3.1)
        z = 1 / (1.04 + 0.0004 * i)  # slow push in, and room for the shake
        img = img.transform((W, H), Image.AFFINE, (z, 0, CX * (1 - z) + ox * z, 0, z, H / 2 * (1 - z) + oy * z), Image.BICUBIC)
        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise SystemExit("ffmpeg failed")


if __name__ == "__main__":
    main()
