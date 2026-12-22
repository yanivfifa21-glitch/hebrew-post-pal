"""Vertical 9:16 Short from landscape gym clips, cut on the beat.

python3 make_short.py CLIPS_DIR FONT.ttf OUT.mp4 [--cover thumb.jpg] [--music song.mp3 --start 62.5 --bpm 140]
Without --music the clips' own gym sounds are used.
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
GREEN, WHITE = (57, 255, 20), (255, 255, 255)

# clip name fragment, source second, horizontal centre (0-1), beats, text lines (text, size, colour)
HOOK = [("PLAY THIS", 210, WHITE), ("BEFORE YOUR", 170, WHITE), ("HEAVIEST SET", 185, GREEN)]
SHOTS = [
    ("deadlift", 2.2, .47, 4, HOOK),
    ("Boxer", 3.3, .57, 4, HOOK),
    ("pull-ups", 1.0, .50, 4, [("1 HOUR", 300, GREEN)]),
    ("ropes", 1.0, .52, 4, [("ZERO", 300, WHITE), ("BREAKS", 280, GREEN)]),
    ("incline", 1.0, .58, 4, [("NO", 320, WHITE), ("EXCUSES", 250, GREEN)]),
    ("Boxer", 0.3, .22, 2, [("17,000+", 270, GREEN), ("PLAYS", 270, WHITE)]),
    ("ropes", 4.6, .52, 2, [("17,000+", 270, GREEN), ("PLAYS", 270, WHITE)]),
    ("deadlift", 4.4, .47, 8, [("SUBSCRIBE", 230, GREEN), ("@SETFREQ", 190, WHITE),
                              ("ROAD TO 1,000", 125, WHITE)]),
]


def text_png(lines, font, path, cover=None):
    img = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(img)
    if cover:  # the full mix's thumbnail, so viewers recognise it on the channel
        img.paste(Image.open(cover).convert("RGB").resize((820, 461)), (90, 290))
        d.rectangle((90, 290, 910, 751), outline="white", width=6)
    y = 800  # below the faces, above the Shorts caption; 820px wide clears the right-hand buttons
    for text, size, colour in lines:
        f = ImageFont.truetype(font, size)
        f = f.font_variant(size=int(size * min(1, 820 / f.getlength(text))))
        d.text((500, y), text, font=f, fill=colour, anchor="mt", stroke_width=10, stroke_fill="black")
        y += d.textbbox((0, 0), text, font=f, anchor="lt")[3] + 45
    img.save(path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("clips")
    p.add_argument("font")
    p.add_argument("out")
    p.add_argument("--cover")
    p.add_argument("--music")
    p.add_argument("--start", type=float, default=0)
    p.add_argument("--bpm", type=float, default=140)
    a = p.parse_args()

    # cut on whole frames, measured from zero, so rounding never drifts off the beat
    beats, cuts = 0, [0]
    for s in SHOTS:
        beats += s[3]
        cuts.append(round(beats * 60 / a.bpm * FPS))
    total = cuts[-1] / FPS

    with tempfile.TemporaryDirectory() as tmp:
        cmd, graph = ["ffmpeg", "-v", "error", "-y"], []
        for i, (name, ss, cx, _, lines) in enumerate(SHOTS):
            clip = next(Path(a.clips).glob(f"*{name}*.mp4"))
            dur = (cuts[i + 1] - cuts[i]) / FPS
            png = f"{tmp}/{i}.png"
            text_png(lines, a.font, png, a.cover if lines[-1][0] == "PLAYS" else None)
            cmd += ["-ss", str(ss), "-t", str(dur), "-i", str(clip), "-loop", "1", "-t", str(dur), "-i", png]
            v, t = 2 * i, 2 * i + 1
            zoom = "(1+0.14*exp(-t*9)+0.02*t)"
            pop = "0" if i and SHOTS[i - 1][4] is lines or i == 0 else "60*exp(-t*14)"
            graph.append(
                f"[{v}:v]fps={FPS},crop=ih*9/16:ih:(iw-ow)*{cx}:0,"
                f"scale=w='2*trunc({W}*{zoom}/2)':h='2*trunc({H}*{zoom}/2)':eval=frame:flags=lanczos,"
                f"crop={W}:{H},unsharp=5:5:0.6,setsar=1,trim=end_frame={cuts[i+1]-cuts[i]}[b{i}];"
                f"[b{i}][{t}:v]overlay=0:'{pop}':shortest=1,format=yuv420p[v{i}];"
                f"[{v}:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"apad,atrim=0:{dur},afade=t=in:d=0.01,afade=t=out:st={dur-0.02}:d=0.02[a{i}]")
        n = len(SHOTS)
        graph.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][sfx]")
        if a.music:
            cmd += ["-ss", str(a.start), "-t", str(total), "-i", a.music]
            graph.append(f"[sfx]anullsink;[{2*n}:a]loudnorm=I=-14:TP=-1:LRA=11,aresample=48000[a]")
        else:
            graph.append("[sfx]loudnorm=I=-14:TP=-1:LRA=11,aresample=48000[a]")
        cmd += ["-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", "-t", str(total),
                "-c:v", "libx264", "-crf", "17", "-preset", "slow", "-c:a", "aac", "-b:a", "256k",
                "-movflags", "+faststart", a.out]
        subprocess.run(cmd, check=True)
    print(f"{a.out}: {total:.2f}s")


if __name__ == "__main__":
    main()
