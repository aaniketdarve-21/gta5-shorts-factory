#!/usr/bin/env python3
"""Render a vertical dev-Short background: a terminal that types itself out.

No footage needed. Everything here is drawn, so there is no third-party
material in the frame and nothing to attribute.
"""
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 15
BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
WHITE = (230, 237, 243)
MUTED = (125, 133, 144)
GREEN = (63, 185, 80)
AMBER = (210, 153, 34)
BLUE = (88, 166, 255)

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONOB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANSB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def clamp(draw, text, fnt, maxw):
    """Trim text with an ellipsis so it can never leave the panel."""
    if draw.textlength(text, font=fnt) <= maxw:
        return text
    while text and draw.textlength(text + "...", font=fnt) > maxw:
        text = text[:-1]
    return text + "..."


def wrap(draw, text, fnt, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render(headline, rows, outdir, seconds=12, stars=None):
    global desc_stars
    desc_stars = stars or {}
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    f_head = font(SANSB, 74)
    f_cmd = font(MONOB, 36)
    f_row = font(MONO, 33)
    f_rowb = font(MONOB, 33)
    f_small = font(MONO, 26)

    total = seconds * FPS
    prompt = "$ gh trending --since=today"
    seq = [prompt] + [r[0] + r[1] for r in rows]
    chars = sum(len(s) for s in seq)
    type_frames = int(total * 0.62)

    PAD = 40
    x0 = 60 + PAD
    x1 = W - 60 - PAD
    inner = x1 - x0

    base = Image.new("RGB", (W, H), BG)
    bd = ImageDraw.Draw(base)
    for y in range(0, H, 4):
        a = int(6 * (1 - y / H))
        bd.line([(0, y), (W, y)], fill=(BG[0] + a, BG[1] + a, BG[2] + a))

    hl = wrap(bd, headline, f_head, W - 140)[:3]
    y = 150
    for ln in hl:
        bd.text((70, y), ln, font=f_head, fill=WHITE)
        y += 88

    panel_top = y + 60
    panel_h = 150 + len(rows) * 128
    bd.rounded_rectangle([60, panel_top, W - 60, panel_top + panel_h],
                         radius=22, fill=PANEL, outline=BORDER, width=2)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        bd.ellipse([98 + i * 34, panel_top + 30, 118 + i * 34, panel_top + 50], fill=c)
    bd.line([60, panel_top + 76, W - 60, panel_top + 76], fill=BORDER, width=2)

    for n in range(total):
        img = base.copy()
        d = ImageDraw.Draw(img)
        shown = int(chars * min(1.0, n / type_frames)) if type_frames else chars
        used, yy = 0, panel_top + 108

        take = max(0, min(len(prompt), shown - used))
        used += len(prompt)
        d.text((100, yy), prompt[:take], font=f_cmd, fill=GREEN)
        if take < len(prompt) and (n // 4) % 2 == 0:
            cx = 100 + d.textlength(prompt[:take], font=f_cmd)
            d.rectangle([cx, yy + 4, cx + 16, yy + 38], fill=GREEN)
        yy += 78

        for name, desc in rows:
            line = name + desc
            take = max(0, min(len(line), shown - used))
            used += len(line)
            if take <= 0:
                yy += 128
                continue
            vis = line[:take]

            # line 1: repo name, clamped, with the star count right-aligned
            nm = vis[:len(name)]
            nm = clamp(d, nm, f_rowb, inner - 170)
            d.text((x0, yy), nm, font=f_rowb, fill=BLUE)
            if take >= len(name):
                stars = desc_stars.get(name, "")
                if stars:
                    sw = d.textlength(stars, font=f_row)
                    d.text((x1 - sw - 10, yy), stars, font=f_row, fill=AMBER)

            # line 2: description, clamped to the panel
            if take > len(name):
                body = clamp(d, vis[len(name):].strip(), f_small, inner)
                d.text((x0 + 18, yy + 46), body, font=f_small, fill=MUTED)
            yy += 128

        d.text((70, H - 150), "github.com/trending", font=f_small, fill=MUTED)
        img.save(outdir / "f{:05d}.png".format(n))
    return total


if __name__ == "__main__":
    rows = [
        ("wrong-nebula/sculta", "a 1.2 MB pure-Rust 3D modeling engine built for AI agents"),
        ("erkamyaman/rust-anything", "rewrite your app in Rust piece by piece, checked as you go"),
        ("microsoft/FreeHand", "an agent harness with one bash tool and no scaffolding"),
        ("EL4CTEO/fast-anything", "don't rewrite it in Rust, rewrite the 5% that is slow"),
    ]
    stars = {
        "wrong-nebula/sculta": "16,082",
        "erkamyaman/rust-anything": "15,719",
        "microsoft/FreeHand": "9,356",
        "EL4CTEO/fast-anything": "7,167",
    }
    n = render("Rust just took over GitHub this month", rows,
               "/home/claude/devgen/frames", 12, stars=stars)
    print("rendered", n, "frames")


# --- teaching layout -------------------------------------------------------
# Shows the repo's own command typing out, so the viewer sees exactly what to
# run rather than being told a tool exists.

KEYWORDS = ("npm", "npx", "pip", "cargo", "go", "brew", "curl", "uv", "git",
            "docker", "install", "add", "run", "build", "create")


def _colour_for(token, first):
    t = token.strip("`$")
    if first and t in KEYWORDS:
        return GREEN
    if t.startswith("-"):
        return AMBER
    if t in KEYWORDS:
        return BLUE
    return WHITE


def render_code(headline, subtitle, lines, outdir, seconds=20, footer=""):
    """Headline, then the real command typed out line by line."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    f_head = font(SANSB, 72)
    f_sub = font(SANSB, 34)
    f_code = font(MONOB, 34)
    f_small = font(MONO, 25)

    total = seconds * FPS
    PAD = 40
    x0, x1 = 60 + PAD, W - 60 - PAD
    inner = x1 - x0

    shown_lines = [clamp_mono(l, 46) for l in lines[:7]]
    chars = sum(len(l) for l in shown_lines) or 1
    type_frames = int(total * 0.55)

    base = Image.new("RGB", (W, H), BG)
    bd = ImageDraw.Draw(base)
    for y in range(0, H, 4):
        a = int(6 * (1 - y / H))
        bd.line([(0, y), (W, y)], fill=(BG[0] + a, BG[1] + a, BG[2] + a))

    y = 150
    for ln in wrap(bd, headline, f_head, W - 140)[:3]:
        bd.text((70, y), ln, font=f_head, fill=WHITE)
        y += 86
    if subtitle:
        for ln in wrap(bd, subtitle, f_sub, W - 150)[:2]:
            bd.text((70, y + 14), ln, font=f_sub, fill=MUTED)
            y += 46

    panel_top = y + 60
    panel_h = 120 + len(shown_lines) * 62
    bd.rounded_rectangle([60, panel_top, W - 60, panel_top + panel_h],
                         radius=22, fill=PANEL, outline=BORDER, width=2)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        bd.ellipse([98 + i * 34, panel_top + 30, 118 + i * 34, panel_top + 50], fill=c)
    bd.line([60, panel_top + 76, W - 60, panel_top + 76], fill=BORDER, width=2)

    for n in range(total):
        img = base.copy()
        d = ImageDraw.Draw(img)
        shown = int(chars * min(1.0, n / type_frames)) if type_frames else chars
        used, yy = 0, panel_top + 104

        for raw in shown_lines:
            take = max(0, min(len(raw), shown - used))
            used += len(raw)
            if take <= 0:
                yy += 62
                continue
            vis = raw[:take]
            cx = x0
            for i, tok in enumerate(vis.split(" ")):
                if tok:
                    d.text((cx, yy), tok, font=f_code, fill=_colour_for(tok, i == 0))
                cx += d.textlength(tok + " ", font=f_code)
            if take < len(raw) and (n // 4) % 2 == 0:
                d.rectangle([cx, yy + 4, cx + 15, yy + 36], fill=GREEN)
            yy += 62

        if footer:
            d.text((70, H - 150), footer, font=f_small, fill=MUTED)
        img.save(outdir / "f{:05d}.png".format(n))
    return total


def clamp_mono(text, cols):
    text = text.replace("\t", "  ").rstrip()
    return text if len(text) <= cols else text[:cols - 1] + "…"
