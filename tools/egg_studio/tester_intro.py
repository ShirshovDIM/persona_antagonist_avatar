"""Cut the mobile tester intro from the approved portrait and the dispatched group take."""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess

import cv2
from PIL import Image, ImageDraw, ImageFont, ImageOps


ROOT = Path(__file__).resolve().parents[2]
CAPTION = ROOT / "docs/testers/message.ru.txt"
W, H, FPS = 720, 1280, 24
ASK, NOTE = 46, 99                 # frames; actor's first word is at 4.25 s
NOTE_FRAMES, END = 141, 396        # complete take, then 6.5 s of contact card
CARD = NOTE + NOTE_FRAMES
PAPER, INK, MUTED, ACCENT = "#eee8dd", "#192421", "#55635c", "#8c351e"
DARK, LIGHT, MINT = "#172422", "#fff9ed", "#b1d8c6"


def links():
    addresses = re.findall(r"^\S+: (https://\S+)$", CAPTION.read_text(encoding="utf-8"), re.M)
    if len(addresses) != 2 or not addresses[0].startswith("https://t.me/") or not addresses[1].startswith("https://github.com/"):
        raise ValueError("Expected the public bot and project links in the caption")
    return addresses


def qr(address):
    pixels = cv2.QRCodeEncoder_create().encode(address)
    # Do not resample the modules. Retain at least four white modules on each side.
    pixels = cv2.copyMakeBorder(pixels, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
    n = 212 // pixels.shape[0]
    pixels = cv2.resize(pixels, None, fx=n, fy=n, interpolation=cv2.INTER_NEAREST)
    if cv2.QRCodeDetector().detectAndDecode(pixels)[0] != address:
        raise ValueError("Unreadable contact code")
    return Image.fromarray(pixels).convert("RGB")


class Clip:
    def __init__(self, path):
        self.video = cv2.VideoCapture(str(path))
        self.rate = self.video.get(cv2.CAP_PROP_FPS)
        if not self.video.isOpened() or self.rate <= 0:
            raise ValueError("Cannot open " + path.name)
        self.count = int(self.video.get(cv2.CAP_PROP_FRAME_COUNT))
        self.index, self.pic = -1, None

    def at(self, seconds):
        target = min(self.count - 1, int(seconds * self.rate + 1e-5))
        if target < self.index:
            self.video.set(cv2.CAP_PROP_POS_FRAMES, target)
            self.index = target - 1
        while self.index < target:
            ok, frame = self.video.read()
            if not ok:
                raise ValueError("Incomplete source take")
            self.index += 1
            if self.index == target:
                self.pic = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        return self.pic


def typefaces(folder):
    pair = ("segoeui.ttf", "segoeuib.ttf") if (folder / "segoeui.ttf").is_file() else ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
    return {key: ImageFont.truetype(str(folder / pair[bold]), size, layout_engine=ImageFont.Layout.BASIC)
            for key, bold, size in (("title", 1, 77), ("question", 1, 53), ("reply", 1, 51),
            ("cta", 1, 58), ("body", 0, 37), ("label", 1, 26), ("mini", 1, 21), ("foot", 0, 23))}


def cut(hero, note, receipt, output, font_dir):
    exchange = json.loads(receipt.read_text(encoding="utf-8"))["group_senior"]
    if exchange[1] != {"who":"Антагонист", "kind":"video", "value":note.name}:
        raise ValueError("Not the note selected by the group handler")
    sources = (Clip(hero), Clip(note))
    if round(sources[1].count / sources[1].rate * FPS) != NOTE_FRAMES:
        raise ValueError("Expected the full 5.875-second take")
    urls = links()
    codes = list(map(qr, urls))
    f = typefaces(font_dir)
    header = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(header)
    d.text((44, 46), "FALSE BOTTOM", font=f["mini"], fill=INK)
    d.text((W-44, 46), "ПЕРСОНАЖ В TELEGRAM", font=f["mini"], fill=MUTED, anchor="ra")
    d.line((44, 90, W-44, 90), fill="#99a298", width=2)
    d.text((41, 103), "Антагонист", font=f["title"], fill=INK)
    # Framing is identical before and after the call; leave the whole badge in view.
    aperture = (0, 228, W, 948)
    d.text((42, 1200), "ГРУППОВАЯ СЦЕНА", font=f["mini"], fill=MUTED)
    d.line((44, 1181, W-44, 1181), fill="#a6aaa1", width=2)
    d.text((W-44, 1200), "01   /   01", font=f["mini"], fill=MUTED, anchor="ra")

    card = Image.new("RGB", (W, H), DARK)
    d = ImageDraw.Draw(card)
    d.text((44, 45), "FALSE BOTTOM", font=f["mini"], fill=LIGHT)
    d.text((676, 45), "ТЕСТ В TELEGRAM", font=f["mini"], fill=MINT, anchor="ra")
    d.line((44, 90, 676, 90), fill="#597067", width=2)
    d.text((40, 448), "Что ему ответите?", font=f["cta"], fill=LIGHT)
    d.text((44, 564), "В группе нажмите «Ответить»", font=f["body"], fill=LIGHT)
    d.text((44, 617), "под его сообщением.", font=f["body"], fill=LIGHT)
    for cx, label, code, idx in zip((195, 525), ("Бот в Telegram", "Код на GitHub"), codes, ("01", "02")):
        d.text((cx-109, 727), idx, font=f["mini"], fill=MINT)
        d.line((cx-56, 742, cx+107, 742), fill="#597067", width=2)
        d.rounded_rectangle((cx-112, 776, cx+112, 1000), radius=8, fill="white")
        card.paste(code, (cx-code.width//2, 888-code.height//2))
        d.text((cx, 1022), label, font=f["label"], fill=LIGHT, anchor="ma")
    d.text((360, 1110), "@" + urls[0].rsplit("/", 1)[1], font=f["label"], fill=MINT, anchor="ma")
    d.line((44, 1181, 676, 1181), fill="#597067", width=2)
    d.text((44, 1200), "Обе ссылки есть в подписи к видео.", font=f["foot"], fill=LIGHT)

    output.parent.mkdir(exist_ok=True, parents=True)
    # A single quiet original message chime; no added music or room-noise bed.
    audio = (f"[1:a]aresample=48000,adelay={round(1000*NOTE/FPS)},apad[voice];"
             f"[2:a]volume=0.30,afade=t=out:st=0:d=0.11,adelay={round(1000*ASK/FPS)}[tap];"
             "[voice][tap]amix=inputs=2:normalize=0[a]")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-n", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(note), "-f", "lavfi", "-i",
           "sine=frequency=707:duration=0.11:sample_rate=48000", "-filter_complex", audio,
           "-map", "0:v", "-map", "[a]", "-t", str(END/FPS), "-map_metadata", "-1",
           "-vf", "scale=out_color_matrix=bt709,format=yuv420p", "-c:v", "libx264", "-preset", "fast",
           "-crf", "19", "-colorspace", "bt709", "-color_trc", "bt709", "-color_primaries", "bt709",
           "-c:a", "aac", "-b:a", "112k", "-ac", "1", "-movflags", "+faststart", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as process:
        for i in range(END):
            if i >= CARD:
                im = card.copy()
                t = (i-CARD)/FPS
                eye = sources[0].at((1.1 + t*0.70) % 6)
                im.paste(ImageOps.fit(eye.crop((0, int(eye.height*.14), eye.width, int(eye.height*.60))),
                                      (720, 290), method=Image.Resampling.LANCZOS), (0, 122))
            else:
                im = header.copy()
                d = ImageDraw.Draw(im)
                if i < NOTE:
                    pic = sources[0].at(i/FPS)
                    if i < ASK:
                        d.text((44, 979), "ЗНАКОМЬТЕСЬ", font=f["mini"], fill=ACCENT)
                        d.text((41, 1036), "Из игры — к вам в чат.", font=f["reply"], fill=INK)
                    else:
                        d.text((44, 979), "ВЫ  /  В ОТВЕТ НА ЕГО СООБЩЕНИЕ", font=f["mini"], fill=ACCENT)
                        d.rounded_rectangle((42, 1035, 649, 1129), radius=23, fill="#d9dfd2")
                        d.text((66, 1039), exchange[0]["line"], font=f["question"], fill=INK)
                else:
                    t = (i-NOTE)/FPS
                    pic = sources[1].at(t)
                    d.text((44, 979), "АНТАГОНИСТ  /  ВИДЕОСООБЩЕНИЕ", font=f["mini"], fill=ACCENT)
                    subtitle = "Минуту." if .125 <= t < 1.30 else "Что я опять сделал?" if 3.54 <= t < 5.84 else ""
                    if subtitle:
                        d.text((41, 1036), subtitle, font=f["reply"], fill=INK)
                    else:
                        for dot in range(3):
                            y = 1083 - round(3*math.sin(t*3+dot))
                            d.ellipse((47+dot*20, y, 53+dot*20, y+6), fill=MUTED)
                im.paste(ImageOps.fit(pic, (720,720), method=Image.Resampling.LANCZOS), aperture[:2])
            process.stdin.write(im.tobytes())
        process.stdin.close()
        if process.wait():
            raise RuntimeError("FFmpeg did not finish the cut")
    for clip in sources:
        clip.video.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("hero", "note", "receipt", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--font-dir", type=Path, default=Path("C:/Windows/Fonts"))
    args = parser.parse_args()
    cut(args.hero, args.note, args.receipt, args.output, args.font_dir)
