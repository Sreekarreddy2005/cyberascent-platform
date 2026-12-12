"""Branded images drawn by code (Pillow): no stock photos, no paid or generative imagery, all assets owned.

* featured image: 1200x630 (also the Open Graph image), brand navy and red, logo, pillar label, headline
* diagrams, three templates: `process` (steps left to right), `layers` (an architecture stack), `comparison`
  (aspects compared across two options). The model proposes only a small spec; every label must appear in the
  article text (checked by the pipeline), and code draws it.
Outputs are PNG, under 200 KB, with width, height and alt text recorded.
"""
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

NAVY, RED, LAVENDER, WHITE, INK, MUTED = "#060268", "#F0122B", "#ADACCD", "#FFFFFF", "#1B1B3A", "#55557A"
LOGO = Path("knowledge/brand/logo.png")
MAX_BYTES = 200 * 1024


@dataclass
class Picture:
    name: str
    data: bytes
    width: int
    height: int
    alt: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def meta(self) -> dict:
        return {"name": self.name, "width": self.width, "height": self.height, "bytes": len(self.data),
                "sha256": self.sha256, "alt": self.alt}

    def save(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / f"{self.name}.png"
        p.write_bytes(self.data)
        return p


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size)


def wrap(draw: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=f) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    data = buf.getvalue()
    if len(data) > MAX_BYTES:  # flat brand colours quantise without visible loss
        buf = io.BytesIO()
        img.convert("RGB").quantize(colors=64).save(buf, "PNG", optimize=True)
        data = buf.getvalue()
    return data


def _logo_badge(img: Image.Image, x: int, y: int, height: int = 70) -> None:
    if not LOGO.exists():
        return
    logo = Image.open(LOGO).convert("RGBA")
    w = int(logo.width * height / logo.height)
    logo = logo.resize((w, height), Image.LANCZOS)
    pad = 12
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x, y, x + w + 2 * pad, y + height + 2 * pad), radius=10, fill=WHITE)
    img.paste(logo, (x + pad, y + pad), logo)


def featured(title: str, label: str) -> Picture:
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img, "RGBA")
    # Ascending chevrons on the right: the brand's "ascent", drawn, not photographed.
    for i in range(7):
        off = i * 46
        d.line([(820 + off, 560), (980 + off, 300 - i * 18), (1140 + off, 560)], fill=(173, 172, 205, 38 + i * 6),
               width=10)
    d.line([(930, 470), (1010, 360), (1090, 470)], fill=RED, width=14)
    for i in range(0, H, 42):  # faint grid
        d.line([(0, i), (W, i)], fill=(255, 255, 255, 10), width=1)
    _logo_badge(img, 64, 52)
    d.text((66, 196), label.upper()[:48], font=font(24), fill=RED)
    d.rectangle((66, 232, 136, 237), fill=RED)
    for size in (58, 52, 46, 40):
        f = font(size)
        lines = wrap(d, title, f, 720)
        if len(lines) <= 4:
            break
    y = 262
    for line in lines[:4]:
        d.text((64, y), line, font=f, fill=WHITE, stroke_width=1, stroke_fill=WHITE)
        y += int(size * 1.22)
    d.rectangle((0, H - 10, W, H), fill=RED)
    d.text((66, H - 52), "cyberascent.com", font=font(22), fill=LAVENDER)
    return Picture("featured", _png(img), W, H, f"{title} (CyberAscent article header)")


def _box(d, xy, fill, outline=None, radius=14):
    d.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=2)


def _centered(d, box, lines, f, fill, gap=1.2):
    x0, y0, x1, y1 = box
    hgt = len(lines) * f.size * gap
    y = y0 + (y1 - y0 - hgt) / 2
    for ln in lines:
        w = d.textlength(ln, font=f)
        d.text((x0 + (x1 - x0 - w) / 2, y), ln, font=f, fill=fill)
        y += f.size * gap


def diagram(spec: dict) -> Picture:
    kind, title = spec["type"], spec["title"]
    items = spec["items"]
    W = 1200
    if kind == "process":
        n = len(items)
        gap, margin = 34, 50
        bw = (W - 2 * margin - gap * (n - 1)) / n
        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        most = max(len(wrap(probe, it.get("detail", ""), font(18), bw - 8)[:6]) for it in items)
        H = 280 + most * 24 + 70
        img = Image.new("RGB", (W, H), WHITE)
        d = ImageDraw.Draw(img)
        for i, it in enumerate(items):
            x0 = margin + i * (bw + gap)
            _box(d, (x0, 150, x0 + bw, 260), NAVY)
            _centered(d, (x0 + 8, 150, x0 + bw - 8, 260), wrap(d, it["label"], font(24), bw - 20)[:3], font(24), WHITE)
            dl = wrap(d, it.get("detail", ""), font(18), bw - 8)[:6]
            for j, ln in enumerate(dl):
                d.text((x0 + 4, 280 + j * 24), ln, font=font(18), fill=MUTED)
            if i < n - 1:
                ax = x0 + bw + 4
                d.line([(ax, 205), (ax + gap - 10, 205)], fill=RED, width=5)
                d.polygon([(ax + gap - 4, 205), (ax + gap - 16, 197), (ax + gap - 16, 213)], fill=RED)
        alt = f"Diagram: {title}. Steps: " + ", ".join(it["label"] for it in items)  # no "→": latin1 site
    elif kind == "layers":
        n = len(items)
        H = 150 + n * 92
        img = Image.new("RGB", (W, H), WHITE)
        d = ImageDraw.Draw(img)
        for i, it in enumerate(items):
            y0 = 120 + i * 92
            shade = NAVY if i % 2 == 0 else "#2A2690"
            _box(d, (120, y0, 1080, y0 + 76), shade)
            d.text((150, y0 + 14), it["label"][:60], font=font(26), fill=WHITE)
            d.text((150, y0 + 46), " ".join(wrap(d, it.get("detail", ""), font(18), 900)[:1]), font=font(18),
                   fill=LAVENDER)
        d.rectangle((96, 120, 104, 120 + n * 92 - 16), fill=RED)
        alt = f"Diagram: {title}. Layers from top: " + ", ".join(it["label"] for it in items)
    elif kind == "comparison":
        cols = spec["columns"][:2]
        n = len(items)
        H = 200 + n * 84 + 50
        img = Image.new("RGB", (W, H), WHITE)
        d = ImageDraw.Draw(img)
        xs = [(50, 330), (350, 750), (770, 1150)]
        _box(d, (xs[1][0], 110, xs[1][1], 170), NAVY)
        _box(d, (xs[2][0], 110, xs[2][1], 170), RED)
        _centered(d, (xs[1][0], 110, xs[1][1], 170), [cols[0][:34]], font(26), WHITE)
        _centered(d, (xs[2][0], 110, xs[2][1], 170), [cols[1][:34]], font(26), WHITE)
        for i, it in enumerate(items):
            y0 = 186 + i * 84
            d.rectangle((50, y0 + 76, 1150, y0 + 77), fill=LAVENDER)
            d.text((56, y0 + 10), "\n".join(wrap(d, it["label"], font(22), 270)[:2]), font=font(22), fill=NAVY)
            for k, key in ((1, "a"), (2, "b")):
                d.text((xs[k][0] + 8, y0 + 10), "\n".join(wrap(d, it.get(key, ""), font(19), xs[k][1] - xs[k][0] - 16)[:3]),
                       font=font(19), fill=INK)
        alt = f"Diagram: {title}. Compares {cols[0]} and {cols[1]} on " + ", ".join(it["label"] for it in items)
    else:
        raise ValueError(f"Unknown diagram type {kind}")
    d.text((50, 40), title[:80], font=font(34), fill=NAVY, stroke_width=1, stroke_fill=NAVY)
    d.rectangle((50, 88, 120, 92), fill=RED)
    d.text((W - 230, H - 34), "cyberascent.com", font=font(18), fill=MUTED)
    return Picture("diagram", _png(img), W, img.height, alt[:300])
