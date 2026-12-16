"""Rebuild the synthetic checkout recording, with no store material or network."""

from pathlib import Path
import json, subprocess, os
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).parent
frames = json.loads((root / "golden.json").read_text(encoding="utf-8"))["frames"]


def font(n):
    return ImageFont.truetype(os.getenv("CJK_FONT", "msyh.ttc"), n)


for i, frame in enumerate(frames):
    img = Image.new("RGB", (540, 960), "#f0f4f5")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 540, 90), fill="#164a48")
    d.text((28, 28), "青屿家电     /     合成演示", font=font(25), fill="white")
    d.rounded_rectangle((24, 118, 516, 500), 28, fill="#d7e9ea")
    d.rounded_rectangle((55, 228, 485, 370), 24, fill="white")
    d.rounded_rectangle((82, 330, 458, 350), 8, fill="#547678")
    d.text((90, 248), "QINGYU", font=font(16), fill="#547678")
    d.text((380, 252), "26°", font=font(26), fill="#429c92")
    for x in (135, 237, 339):
        d.arc((x, 355, x + 60, 440), -60, 60, fill="#72b0b1", width=4)
    d.text((32, 532), "变频空调   1.5 匹   ·   AC-15", font=font(30), fill="#213e46")
    d.text((32, 606), frame["price"], font=font(52), fill="#ad431d")
    text = frame["text"]
    d.multiline_text(
        (32, 718),
        text.replace("审核通过后", "审核通过后\n"),
        font=font(26),
        fill="#243e4c",
        spacing=8,
    )
    d.rounded_rectangle((32, 850, 508, 928), 24, fill="#116f66")
    d.text((208, 870), "查看详情", font=font(28), fill="white")
    img.save(root / f"screen{i}.png")
subprocess.run(
    [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-framerate",
        "1",
        "-i",
        "screen%d.png",
        "-vf",
        "setpts='if(eq(N,0),0,if(eq(N,1),11,if(eq(N,2),23,25)))/TB',fps=1",
        "-t",
        "25",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "12",
        "recording.mp4",
    ],
    cwd=root,
    check=True,
)
