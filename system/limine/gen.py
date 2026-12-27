#!/usr/bin/env python3
"""Fond + police du menu Limine, Catppuccin Mocha Lavender. Sorties : fond.jpg, police.bin"""
import math, os, sys
import cairo, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

OUT = os.path.dirname(os.path.abspath(__file__))
W, H, M = 3200, 2000, 440
C = dict(crust="11111b", mantle="181825", base="1e1e2e", s0="313244", s1="45475a", s2="585b70",
         ov="6c7086", ov2="9399b2", sub="a6adc8", text="cdd6f4", lav="b4befe", mauve="cba6f7", red="f38ba8",
         peach="fab387", yellow="f9e2af", teal="94e2d5", blue="89b4fa")
def rgb(n): h = C[n]; return tuple(int(h[i:i+2], 16)/255 for i in (0, 2, 4))
MONO = "JetBrainsMono Nerd Font"

def layer():
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); return s, cairo.Context(s)
def to_pil(s):
    a = np.ndarray((H, W, 4), np.uint8, s.get_data()).astype(np.float32)
    al = np.maximum(a[..., 3:4], 1)/255
    r = np.concatenate([np.clip(a[..., 2::-1]/al, 0, 255), a[..., 3:4]], -1)
    return Image.fromarray(r.astype(np.uint8), "RGBA")
def glow(img, s, blur, k=1.0):
    p = to_pil(s)
    small = p.resize((W//4, H//4), Image.BOX).filter(ImageFilter.GaussianBlur(blur/4))
    if k != 1.0: small.putalpha(small.getchannel("A").point(lambda v: min(255, int(v*k))))
    return Image.alpha_composite(img, small.resize((W, H), Image.BICUBIC))
def put(img, s): return Image.alpha_composite(img, to_pil(s))
def src(c, n, a=1): c.set_source_rgba(*rgb(n), a)
def text(c, x, y, t, size, col, a=1, bold=False, align=.5, spacing=0):
    c.select_font_face(MONO, 0, 1 if bold else 0); c.set_font_size(size); src(c, col, a)
    adv = [c.text_extents(ch).x_advance + spacing for ch in t]
    w = sum(adv) - spacing; x -= w*align
    for ch, d in zip(t, adv): c.move_to(x, y); c.show_text(ch); x += d
    return w
def rr(c, x, y, w, h, r):
    c.new_sub_path(); c.arc(x+w-r, y+r, r, -math.pi/2, 0); c.arc(x+w-r, y+h-r, r, 0, math.pi/2)
    c.arc(x+r, y+h-r, r, math.pi/2, math.pi); c.arc(x+r, y+r, r, math.pi, 1.5*math.pi); c.close_path()

def background():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a, b = np.array(rgb("crust")), np.array(rgb("base"))
    base = np.ones((H, W, 3), np.float32)*a*0.92
    def halo(cx, cy, rx, ry, col, k):
        d = ((xx-cx)/rx)**2 + ((yy-cy)/ry)**2
        base[:] += (np.exp(-d*2.2)*k)[..., None]*np.array(rgb(col), np.float32)
    halo(W/2, H/2, 1900, 1300, "lav", .11)
    base += np.random.default_rng(7).normal(0, .0022, (H, W, 1)).astype(np.float32)
    im = Image.fromarray((np.clip(base, 0, 1)*255+.5).astype(np.uint8)).convert("RGBA")
    return im

PAD = 34
def card(img):
    x, y, w, h = M-PAD, M-PAD, W-2*(M-PAD), H-2*(M-PAD)
    s, c = layer(); rr(c, x, y+18, w, h, 34); c.set_source_rgba(0, 0, 0, .8); c.fill(); img = glow(img, s, 60)
    s, c = layer(); rr(c, x, y, w, h, 34); src(c, "lav", .55); c.set_line_width(8); c.stroke(); img = glow(img, s, 28)
    s, c = layer(); rr(c, x, y, w, h, 34); src(c, "base"); c.fill_preserve()
    g = cairo.LinearGradient(x, y, x+w, y+h); g.add_color_stop_rgb(0, *rgb("lav")); g.add_color_stop_rgb(1, *rgb("mauve"))
    c.set_source(g); c.set_line_width(5); c.stroke()
    return put(img, s)

def hints(img):
    s, c = layer(); y = H-M+PAD+98
    items = [("↑ ↓", "Choisir"), ("Entrée", "Démarrer / Ouvrir"), ("E", "Modifier"), ("S", "Réglages UEFI")]
    c.select_font_face(MONO, 0, 0); c.set_font_size(36)
    cw = c.text_extents("M").x_advance
    ws = [(len(k)*cw+44, len(l)*cw) for k, l in items]; tot = sum(a+b+22 for a, b in ws)+76*(len(items)-1)
    x = W/2-tot/2
    for (k, l), (a, b) in zip(items, ws):
        rr(c, x, y-44, a, 62, 14); src(c, "s0"); c.fill_preserve(); src(c, "s2"); c.set_line_width(3); c.stroke()
        text(c, x+a/2, y, k, 36, "lav", 1, True); text(c, x+a+22, y, l, 36, "sub", 1, False, 0); x += a+b+22+76
    return put(img, s)

def font():
    """256 glyphes CP437, 8x36, tirés de JetBrains Mono ; traits de cadre redessinés pour se rejoindre."""
    low = "\0☺☻♥♦♣♠•◘○◙♂♀♪♫☼►◄↕‼¶§▬↨↑↓→←∟↔▲▼"
    chars = [low[i] if i < 32 else bytes([i]).decode("cp437") for i in range(256)]; chars[127] = "⌂"; chars[0] = " "
    f = "/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-SemiBold.ttf"
    SX, SY = 8, 4; ft = ImageFont.truetype(f, 28*SY); out = bytearray()
    adv = ft.getlength("M")
    for i, ch in enumerate(chars):
        im = Image.new("L", (round(adv), 36*SY), 0); ImageDraw.Draw(im).text((0, 28*SY), ch, 255, font=ft, anchor="ls")
        a = np.asarray(im.resize((8, 36), Image.BOX)) >= 112
        a = a.copy()
        if 0xB3 <= i <= 0xDA:  # traits simples : centre x=3,4 / y=17,18
            bits = {0xB3: "ud", 0xB4: "udl", 0xBF: "dl", 0xC0: "ur", 0xC1: "ulr", 0xC2: "dlr", 0xC3: "udr", 0xC4: "lr", 0xC5: "udlr", 0xD9: "ul", 0xDA: "dr"}.get(i)
            if bits:
                a[:] = False; a[17:19, 3:4] = True
                if "u" in bits: a[:19, 3:4] = True
                if "d" in bits: a[17:, 3:4] = True
                if "l" in bits: a[17:19, :4] = True
                if "r" in bits: a[17:19, 3:] = True
        if i == 0x10:
            a[:] = False
            for y in range(36):
                n = 8-abs(y-17.5)*.85
                if n > 0: a[y, :int(n)] = True
        out += np.packbits(a, axis=1).tobytes()
    assert len(out) == 9216
    open(f"{OUT}/police.bin", "wb").write(out)

font()
if "police" not in sys.argv:
    im = hints(card(background()))
    im.convert("RGB").save(f"{OUT}/fond.jpg", quality=93, subsampling=0)
