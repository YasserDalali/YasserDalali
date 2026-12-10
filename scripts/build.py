#!/usr/bin/env python3
"""Build a plain, typographic GitHub profile README from profile.json.

Writes assets/light/*.svg, assets/dark/*.svg and README.md, then runs gif.py
to turn assets/<theme>/map.svg into the animated map.gif.
Run from the repo root:  python3 scripts/build.py   (add --no-gif to skip the GIF)

Fonts: with fontTools installed (pip install fonttools) and the files named in
FONTS in fonts/, each SVG embeds a subset of them as base64 WOFF, cut down to the
characters that SVG uses, and text widths come from the real glyphs.
Without fontTools the SVGs fall back to system fonts and width estimates.
"""
import base64
import collections
import html
import io
import json
import logging
import math
import subprocess
import sys
from pathlib import Path

logging.getLogger("fontTools").setLevel(logging.ERROR)
try:
    from fontTools import subset as ft_subset
    from fontTools.ttLib import TTFont
except ImportError:  # system fonts only
    TTFont = None

ROOT = Path(__file__).resolve().parent.parent
W = 1000   # every sheet is 1000 units wide
PAD = 32   # side margin

# Page colours match GitHub's own page, so a sheet reads as part of the page.
THEMES = {
    "light": dict(bg="#ffffff", ink="#111827", soft="#4b5563", faint="#6b7280", rule="#d1d5db"),
    "dark": dict(bg="#0d1117", ink="#e6edf3", soft="#9ca3af", faint="#8b949e", rule="#30363d"),
}
# (class, weight) -> (family, file in fonts/). m = mono labels, s = body text, d = display.
FONTS = {
    ("m", "400"): ("YD Mono", "GeistMono-Regular.ttf"),
    ("m", "700"): ("YD Mono", "GeistMono-Bold.ttf"),
    ("s", "400"): ("YD Sans", "InstrumentSans-Regular.ttf"),
    ("d", "700"): ("YD Display", "BricolageGrotesque-Bold.ttf"),
}
LOADED = {}
USED = collections.defaultdict(set)  # characters used in the SVG being built
MONO = 'ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace'
SANS = '-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif'
WARN = []


# ---------------------------------------------------------------- fonts and text
def esc(s):
    return html.escape(str(s), quote=True)


def load_fonts():
    if TTFont is None:
        return
    for key, (_, fname) in FONTS.items():
        path = ROOT / "fonts" / fname
        if path.exists():
            f = TTFont(str(path))
            LOADED[key] = (path, f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm)


def font_key(mono, bold):
    return ("m", "700" if bold else "400") if mono else (("d", "700") if bold else ("s", "400"))


def tw(s, size, mono=True, bold=False, ls=0):
    """Text width in px, letter spacing included. Real glyph advances when loaded."""
    key = font_key(mono, bold)
    if key in LOADED:
        _, cmap, hmtx, upm = LOADED[key]
        w = sum((hmtx[cmap[ord(c)]][0] / upm if ord(c) in cmap else 0.6) for c in s) * size
    else:
        w = len(s) * size * (0.6 if mono or bold else 0.52)
    return w + ls * len(s)


def fit(s, size, maxw, mono=True, bold=False, ls=0, where=""):
    w = tw(s, size, mono, bold, ls)
    if w > maxw:
        WARN.append(f"{where}: '{s}' is {w:.0f}px, room is {maxw:.0f}px")
    return s


def wrap(s, size, maxw, mono=False, bold=False):
    lines, cur = [], ""
    for word in s.split():
        test = (cur + " " + word).strip()
        if tw(test, size, mono, bold) <= maxw or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def wrap_items(items, size, maxw, sep=" · "):
    """Wrap a list of names into lines. A name never splits, and no line starts or ends with sep."""
    lines, cur = [], []
    for it in items:
        if cur and tw(sep.join(cur + [it]), size) > maxw:
            lines.append(sep.join(cur))
            cur = []
        cur.append(it)
    return lines + ([sep.join(cur)] if cur else [])


def font_faces():
    """@font-face rules for the fonts the current SVG used, subset to its characters."""
    rules = []
    for key, chars in USED.items():
        if key not in LOADED or not chars:
            continue
        opts = ft_subset.Options()
        opts.flavor = "woff"
        opts.layout_features = ["kern", "liga"]
        opts.name_IDs = []
        opts.notdef_outline = False
        opts.drop_tables = opts.drop_tables + ["meta"]
        sub = ft_subset.Subsetter(options=opts)
        sub.populate(text="".join(sorted(chars)))
        f = TTFont(str(LOADED[key][0]))
        sub.subset(f)
        buf = io.BytesIO()
        f.flavor = "woff"
        f.save(buf)
        rules.append(f'@font-face{{font-family:"{FONTS[key][0]}";font-weight:{key[1]};'
                     f'src:url(data:font/woff;base64,{base64.b64encode(buf.getvalue()).decode()}) format("woff")}}')
    return "".join(rules)


def T(x, y, s, size=14, cls="ink", font="m", weight=None, anchor=None, ls=None, delay=None):
    bold = weight in ("600", "700")
    if font == "s" and bold:
        font = "d"
    USED[(font, "700" if bold else "400")].update(str(s))
    a = f'x="{x:.1f}" y="{y:.1f}" font-size="{size}" class="{font} {cls}{" up" if delay is not None else ""}"'
    if weight:
        a += f' font-weight="{weight}"'
    if anchor:
        a += f' text-anchor="{anchor}"'
    if ls:
        a += f' letter-spacing="{ls}"'
    if delay is not None:
        a += f' style="animation-delay:{delay:.2f}s"'
    return f"<text {a}>{esc(s)}</text>"


def css(t, A, extra=""):
    return f"""<style>/*FONTS*/
.m{{font-family:"YD Mono",{MONO}}} .s{{font-family:"YD Sans",{SANS}}} .d{{font-family:"YD Display",{SANS}}}
.ink{{fill:{t['ink']}}} .inv{{fill:#ffffff}} .bgc{{fill:{t['bg']}}} .soft{{fill:{t['soft']}}} .faint{{fill:{t['faint']}}} .acc{{fill:{A}}}
.up{{animation:up .6s cubic-bezier(.2,.7,.2,1) both}}
@keyframes up{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1;transform:translateY(0)}}}}
.pulse{{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-out infinite}}
@keyframes pulse{{0%{{opacity:.5;transform:scale(1)}}100%{{opacity:0;transform:scale(3)}}}}
{extra}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}} .pulse{{opacity:0}}}}
</style>"""


def svg_open(t, A, h, label, extra_css="", w=W):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'fill="none" role="img" aria-label="{esc(label)}">',
            css(t, A, extra_css),
            f'<rect width="{w}" height="{h}" fill="{t["bg"]}"/>']


def rule(t, x1, y, x2):
    return f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" stroke="{t["rule"]}"/>'


def star(cx, cy, r):
    """A five-point star, point up, as a filled polygon."""
    pts = []
    for i in range(10):
        a = math.radians(-90 + i * 36)
        rr = r if i % 2 == 0 else r * 0.45
        pts.append(f"{cx + rr * math.cos(a):.2f},{cy + rr * math.sin(a):.2f}")
    return " ".join(pts)


# ---------------------------------------------------------------- sheets
def section(t, A, P, num, title, path):
    """Section title: big number, spaced caps, a rule, and a path on the right."""
    h = 84
    o = svg_open(t, A, h, f"{num:02d} {title}")
    n = f"{num:02d}"
    o.append(T(PAD, 60, n, 44, "ink", font="s", weight="700"))
    x = PAD + tw(n, 44, mono=False, bold=True) + 20
    o.append(T(x, 52, title.upper(), 13, "ink", ls=4))
    x2 = x + tw(title.upper(), 13, ls=4) + 24
    p = f"~/{num:02d}-{path}"
    xr = W - PAD - tw(p, 11, ls=1.5) - 24
    o.append(rule(t, x2, 47, xr))
    o.append(T(W - PAD, 52, p, 11, "faint", anchor="end", ls=1.5))
    o.append("</svg>")
    return "\n".join(o)


def header(t, A, P):
    H = P["header"]
    h = 272
    words = H["greetings"]
    n, per = len(words), 2.6
    win = 100 / n
    kf = (f"@keyframes cyc{{0%{{opacity:0}}{win*0.12:.2f}%{{opacity:1}}{win*0.86:.2f}%{{opacity:1}}"
          f"{win:.2f}%{{opacity:0}}100%{{opacity:0}}}}"
          f".cy{{opacity:0;animation:cyc {n*per:.1f}s ease-in-out infinite}} .cy0{{opacity:1}}")
    o = svg_open(t, A, h, f"{P['name']}. {H['role']}", kf)
    o.append(T(PAD, 32, H["kicker"].upper(), 11, "faint", ls=2.5))
    o.append(T(W - PAD, 32, H["coords"].upper(), 11, "faint", anchor="end", ls=2))
    o.append(rule(t, PAD, 46, W - PAD))
    o.append(T(PAD - 2, 118, fit(P["name"], 56, 640, mono=False, bold=True, where="name"),
               56, "ink", font="s", weight="700", delay=0.05))
    for i, (word, code) in enumerate(words):
        o.append(f'<g class="cy{" cy0" if i == 0 else ""}" style="animation-delay:{i*per:.1f}s">'
                 + T(W - PAD, 104, fit(word, 24, 300, mono=False, bold=True, where="greeting"),
                     24, "acc", font="s", weight="700", anchor="end")
                 + T(W - PAD, 124, f"lang={code}", 10, "faint", anchor="end", ls=1.5) + "</g>")
    o.append(T(PAD, 154, fit(H["role"], 18, W - 2 * PAD, mono=False, where="role"), 18, "soft", font="s", delay=0.15))
    y = 192
    for k, v in H["rows"]:
        o.append(T(PAD, y, k.upper(), 10.5, "faint", ls=2, delay=0.25))
        o.append(T(PAD + 96, y, fit(v, 12.5, W - 2 * PAD - 96, where="header row"), 12.5, "ink", delay=0.25))
        y += 22
    o.append(rule(t, PAD, 232, W - PAD))
    tags = H["tags"]
    step = (W - 2 * PAD) / len(tags)
    for i, tag in enumerate(tags):
        o.append(T(PAD + i * step, 256, fit(tag.upper(), 10.5, step - 16, ls=2, where="tag"),
                   10.5, "faint", ls=2, delay=0.35))
    o.append("</svg>")
    return "\n".join(o)


def pill(t, A, label):
    text = label.upper()
    w = int(tw(text, 10, ls=1.5) + 44)
    h = 24
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{esc(label)}">',
        css(t, A),
        f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="{h/2-.5}" fill="{t["bg"]}" stroke="{t["rule"]}"/>',
        f'<circle cx="13" cy="12" r="2.5" fill="{A}"/>',
        T(22, 15.5, text, 10, "ink", ls=1.5),
        T(w - 10, 15.5, "↗", 10, "faint", anchor="end"),
        "</svg>"])


def whoami(t, A, P):
    D = P["whoami"]
    size, lead = 15.5, 25
    lines = []
    for para in D["paragraphs"]:
        lines += wrap(para, size, W - 2 * PAD) + [""]
    h = 16 + len(lines) * lead + 8 + len(D["rows"]) * 30 + 16
    o = svg_open(t, A, h, "About: " + " ".join(D["paragraphs"]))
    y = 30
    for i, ln in enumerate(lines[:-1]):
        if ln:
            o.append(T(PAD, y, ln, size, "ink", font="s", delay=0.05 + i * 0.03))
        y += lead
    y += 2
    o.append(rule(t, PAD, y, W - PAD))
    y += 30
    for k, v in D["rows"]:
        o.append(T(PAD, y, k.upper(), 10.5, "faint", ls=2))
        o.append(T(PAD + 120, y, fit(v, 13, W - 2 * PAD - 120, where="whoami row"), 13,
                   "acc" if k.lower() == "status" else "ink"))
        y += 30
    o.append("</svg>")
    return "\n".join(o)


def stack_map(t, A, P):
    """The stack as a network graph, monochrome: category hubs, their tools, and the edges.

    Colour came out of the first graph version and read as noise, so weight is carried by
    node size, fill and type instead: hubs are filled discs with a caps label inside,
    heavier tools are filled, lighter ones are rings, and every edge is a hairline.
    The drawing is measured after layout and shifted so nothing is clipped.
    """
    import math
    G = P["graph"]
    heads = [n for n in G["nodes"] if n["weight"] == 3]
    tools = [n for n in G["nodes"] if n["weight"] < 3]
    edges = [tuple(e) for e in G["edges"]]
    cx, cy, RX, RY, OUT = W / 2, 0.0, 168, 122, 112
    pos, ang = {}, {}
    for i, h in enumerate(heads):
        a = math.radians(-90 + i * 360 / len(heads))
        pos[h["id"]] = (cx + RX * math.cos(a), cy + RY * math.sin(a))
        ang[h["id"]] = a
    for h in heads:
        mine = [n for n in tools if n["group"] == h["group"]]
        base = ang[h["id"]]
        k = len(mine)
        spread = math.radians(0 if k == 1 else min(76, 25 * (k - 1)))
        for j, n in enumerate(mine):
            a = base + (0 if k == 1 else -spread / 2 + spread * j / (k - 1))
            pos[n["id"]] = (pos[h["id"]][0] + OUT * math.cos(a), pos[h["id"]][1] + OUT * math.sin(a))
    ids = [n["id"] for n in tools]
    for _ in range(300):  # separate tool nodes, keep them off the hubs
        moved = False
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = ids[i], ids[j]
                (x1, y1), (x2, y2) = pos[a], pos[b]
                dx, dy = x2 - x1, y2 - y1
                d = math.hypot(dx, dy) or 0.01
                if d < 64:
                    push = (64 - d) / 2
                    pos[a] = (x1 - dx / d * push, y1 - dy / d * push)
                    pos[b] = (x2 + dx / d * push, y2 + dy / d * push)
                    moved = True
            a = ids[i]
            for h in heads:
                x1, y1 = pos[a]; x2, y2 = pos[h["id"]]
                dx, dy = x1 - x2, y1 - y2
                d = math.hypot(dx, dy) or 0.01
                if d < 68:
                    pos[a] = (x2 + dx / d * 68, y2 + dy / d * 68)
                    moved = True
        if not moved:
            break
    # label placement per tool, as an offset from its node
    lab = {}
    for n in tools:
        x, y = pos[n["id"]]
        hx, hy = pos[n["group"]]
        dx, dy = x - hx, y - hy
        d = math.hypot(dx, dy) or 1
        ux, uy = dx / d, dy / d
        w = tw(n["label"], 12.5, mono=False)
        if abs(ux) < 0.4:  # straight out from the hub: label above or below the node
            if uy < 0:
                lab[n["id"]] = (0, -17, "middle", w)
            else:
                lab[n["id"]] = (0, 19, "middle", w)
        elif ux > 0:
            lab[n["id"]] = (16, 4, None, w)
        else:
            lab[n["id"]] = (-16, 4, "end", w)
    # bounding box over nodes and labels, then one shift so the drawing sits on the sheet
    xs, ys = [], []
    for n in heads:
        x, y = pos[n["id"]]
        xs += [x - 33, x + 33]; ys += [y - 33, y + 33]
    for n in tools:
        x, y = pos[n["id"]]
        r = 10 if n["weight"] == 2 else 7.5
        dx, dy, anchor, w = lab[n["id"]]
        lx = x + dx
        x0 = lx - w if anchor == "end" else (lx - w / 2 if anchor == "middle" else lx)
        xs += [x - r, x + r, x0, x0 + w]
        ys += [y - r, y + r, y + dy - 9, y + dy + 4]
    sx = PAD + 4 - min(xs)
    sy = 14 - min(ys)
    H = int(max(ys) + sy + 18)
    for k in pos:
        pos[k] = (pos[k][0] + sx, pos[k][1] + sy)
    o = svg_open(t, A, H, "Stack network: " + "; ".join(
        f"{h['label']}: " + ", ".join(n["label"] for n in tools if n["group"] == h["group"]) for h in heads))
    for u, v in edges:
        (x1, y1), (x2, y2) = pos[u], pos[v]
        o.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                 f'stroke="{t["faint"]}" stroke-width="0.9" opacity="0.5"/>')
    for h in heads:
        x, y = pos[h["id"]]
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="33" fill="{t["ink"]}"/>')
        o.append(T(x, y + 2.7, h["label"].replace(" · ", " ").upper(), 7.2, "bgc",
                   anchor="middle", ls=0.3))
    for n in tools:
        x, y = pos[n["id"]]
        heavy = n["weight"] == 2
        r = 10 if heavy else 7.5
        if heavy:
            o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{t["ink"]}"/>')
        else:
            o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{t["bg"]}" '
                     f'stroke="{t["ink"]}" stroke-width="1.2"/>')
        dx, dy, anchor, _ = lab[n["id"]]
        o.append(T(x + dx, y + dy, n["label"], 12.5, "soft", font="s", anchor=anchor))
    o.append("</svg>")
    return "\n".join(o)


def projects(t, A, P):
    items = P["work"]
    rows = []
    for w in items:
        lines = wrap(w["desc"], 14.5, W - 2 * PAD)
        rows.append((w, lines, 34 + len(lines) * 22 + 30 + 22))
    h = 8 + sum(r[2] for r in rows)
    o = svg_open(t, A, h, "Projects: " + "; ".join(f"{w['title']}: {w['desc']}" for w in items))
    y = 8
    for i, (w, lines, rh) in enumerate(rows, 1):
        num = f"{i:02d} /"
        o.append(T(PAD, y + 30, num, 15, "acc", weight="700"))
        tx = PAD + tw(num, 15, bold=True) + 10
        o.append(T(tx, y + 30, w["title"], 20, "ink", font="s", weight="700"))
        room = W - PAD - (tx + tw(w["title"], 20, mono=False, bold=True)) - 24
        o.append(T(W - PAD, y + 29, fit(w["kind"].upper(), 10.5, room, ls=1.5, where="project kind"),
                   10.5, "faint", anchor="end", ls=1.5))
        for j, ln in enumerate(lines):
            o.append(T(PAD, y + 56 + j * 22, ln, 14.5, "soft", font="s"))
        ty = y + 56 + len(lines) * 22 + 6
        o.append(T(PAD, ty, fit(" · ".join(w["tags"]).upper(), 10.5, W - 2 * PAD, ls=1, where="project tags"),
                   10.5, "faint", ls=1))
        if i < len(rows):
            o.append(rule(t, PAD, y + rh - 4, W - PAD))
        y += rh
    o.append("</svg>")
    return "\n".join(o)


def reviews(t, A, P):
    """Client reviews as an animated carousel: cards slide on a CSS loop, one at a time."""
    R = P["reviews"]["items"]
    n = len(R)
    CW, GAP, CH = 848, 24, 248
    step = CW + GAP
    h = 34 + CH + 18
    period = 4.0 * n
    holds = []
    for i in range(n):
        a, b = 100.0 * i / n, 100.0 * (i + 1) / n
        holds.append((a, b))
    kf = []
    for i, (a, b) in enumerate(holds):
        kf.append(f"{a:.2f}%,{b-4:.2f}%{{transform:translate({-i*step}px,0)}}")
    kf.append("100%{transform:translate(0,0)}")
    css_anim = (".track{animation:slide %.2fs cubic-bezier(.4,0,.2,1) infinite}"
                "@keyframes slide{%s}"
                ".prog{transform-box:fill-box;transform-origin:0 50%%;animation:prog %.2fs linear infinite}"
                "@keyframes prog{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
                % (period, "".join(kf), period / n))
    for i, (a, b) in enumerate(holds):
        on = f"{a:.2f}%,{b-0.5:.2f}%{{opacity:1}}"
        off = (f"{b-0.4:.2f}%,{(a-0.5) % 100:.2f}%{{opacity:0}}" if i else
               f"{b-0.4:.2f}%,99.99%{{opacity:0}}")
        css_anim += (".c%d{animation:cf%d %.2fs steps(1,end) infinite}"
                     "@keyframes cf%d{0%%,100%%{opacity:%d}%s%s}"
                     % (i, i, period, i, 1 if i == 0 else 0, on, off))
    o = svg_open(t, A, h, "Client reviews: " + "; ".join(r["title"] for r in R), css_anim)
    # counter: ticks + label per card, cross-faded
    lab = f"01 / {n:02d}"
    bw = 16
    xb = W - PAD - tw(lab, 10.5, ls=1.5) - 16
    for i in range(n):
        x = xb - (n - i) * (bw + 5)
        o.append(f'<rect x="{x:.1f}" y="10" width="{bw}" height="2" rx="1" fill="{t["rule"]}"/>')
        o.append(f'<rect class="c{i}" x="{x:.1f}" y="10" width="{bw}" height="2" rx="1" fill="{A}"/>')
        o.append(f'<g class="c{i}">' + T(W - PAD, 16, f"{i+1:02d} / {n:02d}", 10.5, "faint", anchor="end", ls=1.5) + "</g>")
    # cards, all of them, inside the sliding track
    o.append('<g class="track">')
    for i, r in enumerate(R):
        x, y = PAD + i * step, 30
        o.append(f'<rect x="{x}" y="{y}" width="{CW}" height="{CH}" rx="12" fill="{t["bg"]}" stroke="{t["rule"]}"/>')
        for k in range(5):
            o.append(f'<polygon points="{star(x + 36 + k * 21, y + 30, 7.5)}" fill="{A}"/>')
        o.append(T(x + CW - 28, y + 35, f"{r['rating']:.1f}", 13, "faint", anchor="end"))
        ty = y + 78
        if r.get("pull"):
            plines = wrap(r["pull"], 26, CW - 56, mono=False, bold=True)[:2]
            for j, ln in enumerate(plines):
                o.append(T(x + 28, ty + j * 33, ln, 26, "ink", font="s", weight="700"))
        ty = y + 152
        lines = wrap('"' + r["quote"] + '"', 15, CW - 56, mono=False)
        if len(lines) > 3:
            lines = lines[:3]
            lines[-1] = lines[-1].rstrip('"') + '…"'
        for j, ln in enumerate(lines):
            o.append(T(x + 28, ty + j * 20, ln, 15, "soft", font="s"))
        o.append(rule(t, x + 28, y + CH - 42, x + CW - 28))
        o.append(T(x + 28, y + CH - 20, fit(r["title"], 12.5, CW - 260, mono=False, where="review title"), 12.5, "ink"))
        o.append(T(x + CW - 28, y + CH - 20, f"{r['source']} · {r['when']}", 12, "faint", anchor="end", ls=1))
    o.append("</g>")
    o.append(f'<rect x="{PAD}" y="{h-13}" width="{W-2*PAD}" height="7" rx="3.5" fill="{t["rule"]}"/>')
    o.append(f'<rect class="prog" x="{PAD}" y="{h-13}" width="{W-2*PAD}" height="7" rx="3.5" fill="{A}"/>')
    o.append("</svg>")
    return "\n".join(o)


def papers(t, A, P):
    items = P["papers"]["items"]
    tx = 196
    rows = []
    for r in items:
        lines = wrap(r["title"], 15.5, W - PAD - tx)
        rows.append((r, lines, max(2, len(lines)) * 24 + 26))
    h = 8 + sum(x[2] for x in rows)
    o = svg_open(t, A, h, "Papers: " + "; ".join(f"{r['venue']}: {r['title']}" for r in items))
    y = 8
    for i, (r, lines, rh) in enumerate(rows):
        o.append(T(PAD, y + 28, fit(r["venue"], 12, tx - PAD - 16, bold=True, ls=1.5, where="venue"),
                   12, "acc", weight="700", ls=1.5))
        o.append(T(PAD, y + 46, fit(r.get("note", ""), 10, tx - PAD - 16, ls=1, where="paper note"), 10, "faint", ls=1))
        for j, ln in enumerate(lines):
            o.append(T(tx, y + 28 + j * 24, ln, 15.5, "ink", font="s"))
        if i < len(rows) - 1:
            o.append(rule(t, PAD, y + rh - 2, W - PAD))
        y += rh
    o.append("</svg>")
    return "\n".join(o)


def telemetry(t, A, P):
    D = P["telemetry"]
    h = 300
    o = svg_open(t, A, h, "Telemetry: languages, contributions per year, totals",
                 ".grow{transform-box:fill-box;transform-origin:0 50%;animation:gx 1s cubic-bezier(.2,.7,.2,1) both}"
                 "@keyframes gx{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
                 ".rise{transform-box:fill-box;transform-origin:50% 100%;animation:gy 1s cubic-bezier(.2,.7,.2,1) both}"
                 "@keyframes gy{from{transform:scaleY(0)}to{transform:scaleY(1)}}")
    x0 = PAD
    o.append(T(x0, 34, D["languages_title"].upper(), 10.5, "faint", ls=2))
    langs = D["languages"]
    pcts = [r[1] for r in langs if len(r) > 1]
    mx = max(pcts) if pcts else 0
    for i, row in enumerate(langs):
        name, pct = row[0], (row[1] if len(row) > 1 else None)
        y = 66 + i * 32
        o.append(T(x0, y, fit(name, 12.5, 280, where="language"), 12.5, "ink"))
        if pct is None or not mx:
            continue
        bw = 240 * pct / mx
        o.append(f'<rect class="grow" x="{x0}" y="{y+7}" width="{bw:.1f}" height="4" rx="2" fill="{t["ink"]}" style="animation-delay:{0.1+i*0.06:.2f}s"/>')
        o.append(T(x0 + bw + 8, y + 12, f"{pct:g}%", 10.5, "faint"))
    o.append(T(x0, h - 18, D["languages_note"], 10, "faint"))
    x1 = 372
    o.append(T(x1, 34, D["years_title"].upper(), 10.5, "faint", ls=2))
    years = D["years"]
    base, pw = 246, 270
    vmax = max(v for _, v in years) or 1
    stp = pw / len(years)
    for i, (yr, v) in enumerate(years):
        bh = 150 * v / vmax
        bx, bwid = x1 + i * stp + stp * 0.28, stp * 0.44
        o.append(f'<rect class="rise" x="{bx:.1f}" y="{base-bh:.1f}" width="{bwid:.1f}" height="{bh:.1f}" rx="2" '
                 f'fill="{A if i == len(years)-1 else t["ink"]}" style="animation-delay:{0.2+i*0.08:.2f}s"/>')
        o.append(T(bx + bwid / 2, base - bh - 8, f"{v:,}", 11, "ink", anchor="middle"))
        o.append(T(bx + bwid / 2, base + 18, str(yr), 10.5, "faint", anchor="middle"))
    o.append(rule(t, x1, base, x1 + pw))
    o.append(T(x1, h - 18, D["years_note"], 10, "faint"))
    x2 = 694
    o.append(T(x2, 34, D["totals_title"].upper(), 10.5, "faint", ls=2))
    for i, (num, label) in enumerate(D["totals"]):
        tx, ty = x2 + (i % 2) * 140, 92 + (i // 2) * 96
        o.append(T(tx, ty, fit(num, 36, 128, mono=False, bold=True, where="total"), 36, "ink", font="s", weight="700"))
        for j, part in enumerate(wrap(label.upper(), 9.5 + 1 / 0.6, 128, mono=True)):
            o.append(T(tx, ty + 20 + j * 14, part, 9.5, "faint", ls=1))
    o.append("</svg>")
    return "\n".join(o)


def route(t, A, P):
    ev = P["route"]["events"]
    row = 48
    h = 16 + len(ev) * row + 8
    o = svg_open(t, A, h, "Timeline: " + "; ".join(f"{e['when']} {e['title']}" for e in ev))
    lx = 152
    o.append(f'<line x1="{lx}" y1="{16+row/2-6}" x2="{lx}" y2="{16+(len(ev)-1)*row+row/2-6}" stroke="{t["rule"]}"/>')
    for i, e in enumerate(ev):
        y = 16 + i * row + row / 2
        last = i == len(ev) - 1
        o.append(T(PAD, y, e["when"], 11, "acc" if last else "faint", weight="700" if last else None, ls=1.5, delay=0.05 * i))
        if last:
            o.append(f'<circle class="pulse" cx="{lx}" cy="{y-4}" r="4" fill="{A}"/>')
        o.append(f'<circle cx="{lx}" cy="{y-4}" r="4" fill="{A if last else t["bg"]}" stroke="{A if last else t["ink"]}" stroke-width="1.5"/>')
        o.append(T(lx + 24, y, fit(e["title"], 15.5, 400, mono=False, bold=True, where="route title"), 15.5, "ink", font="s", weight="700", delay=0.05 * i))
        o.append(T(W - PAD, y, fit(e["sub"], 12, 380, where="route sub"), 12, "soft", anchor="end", delay=0.05 * i))
    o.append("</svg>")
    return "\n".join(o)


def footer(t, A, P):
    F = P["footer"]
    h = 64
    o = svg_open(t, A, h, "Status: " + F["status"])
    o.append(rule(t, PAD, 12, W - PAD))
    o.append(f'<circle class="pulse" cx="{PAD+4}" cy="38" r="4" fill="{A}"/>')
    o.append(f'<circle cx="{PAD+4}" cy="38" r="4" fill="{A}"/>')
    o.append(T(PAD + 18, 42, "STATUS — " + F["status"].upper(), 11, "ink", ls=2.5))
    o.append(T(W - PAD, 42, fit(F["note"], 11, 560, where="footer note"), 11, "faint", anchor="end"))
    o.append("</svg>")
    return "\n".join(o)


# ---------------------------------------------------------------- README
def pic(name, alt, ext="svg", width="100%"):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/dark/{name}.{ext}"/>'
            f'<img src="assets/light/{name}.{ext}" width="{width}" alt="{esc(alt)}"/></picture>')


def readme(P, sections):
    L = ['<div align="center">', "", pic("header", f"{P['name']}. {P['header']['role']}"), "", "</div>", "",
         '<p align="center">']
    for l in P["links"]:
        L.append(f'<a href="{esc(l["url"])}"><picture><source media="(prefers-color-scheme: dark)" '
                 f'srcset="assets/dark/pill-{l["id"]}.svg"/><img src="assets/light/pill-{l["id"]}.svg" '
                 f'height="24" alt="{esc(l["label"])}"/></picture></a>')
    L += ["</p>", ""]
    for num, (key, title, path, alt, ext) in enumerate(sections, 1):
        L += [pic(f"s{num:02d}", f"{num:02d} {title}"), pic(key, alt, ext), ""]
    L += [pic("footer", "Status: " + P["footer"]["status"]), "",
          "<!-- generated by scripts/build.py from profile.json. Edit the JSON, then run: python3 scripts/build.py -->", ""]
    return "\n".join(L)


# ---------------------------------------------------------------- main
def main():
    P = json.loads((ROOT / "profile.json").read_text())
    for name, over in P.get("theme", {}).items():
        THEMES[name] = {**THEMES[name], **over}
    load_fonts()
    S = [("whoami", "whoami", "whoami", "About: " + " ".join(P["whoami"]["paragraphs"])[:400], "svg"),
         ("map3", "stack", "stack", "Stack: " + "; ".join(
             f"{n['label']}: " + ", ".join(m["label"] for m in P["graph"]["nodes"]
                                           if m["group"] == n["group"] and m["weight"] < 3)
             for n in P["graph"]["nodes"] if n["weight"] == 3), "png"),
         ("projects", "projects", "projects", "Projects: " + "; ".join(w["title"] for w in P["work"]), "svg")]
    if P.get("reviews"):
        S.append(("reviews2", "reviews", "reviews",
                  "Client reviews: " + "; ".join(r["title"] for r in P["reviews"]["items"]), "svg"))
    if P.get("papers"):
        S.append(("papers", "papers", "papers", "Papers: " + "; ".join(r["title"] for r in P["papers"]["items"]), "svg"))
    S += [("route", "the route", "route", "Timeline: " + "; ".join(f"{e['when']} {e['title']}" for e in P["route"]["events"]), "svg")]
    build = {"whoami": whoami, "map3": stack_map, "projects": projects, "reviews2": reviews, "papers": papers,
             "route": route}
    for theme, t in THEMES.items():
        A = P["accent"][theme]
        out = ROOT / "assets" / theme
        out.mkdir(parents=True, exist_ok=True)
        jobs = {"header": lambda: header(t, A, P), "footer": lambda: footer(t, A, P)}
        for num, (key, title, path, _, _) in enumerate(S, 1):
            jobs[f"s{num:02d}"] = lambda num=num, title=title, path=path: section(t, A, P, num, title, path)
            jobs[key] = lambda key=key: build[key](t, A, P)
        for l in P["links"]:
            jobs[f"pill-{l['id']}"] = lambda l=l: pill(t, A, l["label"])
        files = {}
        for name, job in jobs.items():
            USED.clear()  # each SVG embeds only the glyphs it uses
            files[name] = job().replace("/*FONTS*/", font_faces(), 1)
        for name, body in files.items():
            (out / f"{name}.svg").write_text(body + "\n")
        for old in out.glob("*.svg"):  # drop sheets that left profile.json
            if old.stem not in files:
                old.unlink()
    (ROOT / "README.md").write_text(readme(P, S))
    for w in dict.fromkeys(WARN):
        print("WARN", w, file=sys.stderr)
    print(f"built {len(files)} SVGs per theme and README.md")
    if "--no-gif" not in sys.argv:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "gif.py")], check=True)


if __name__ == "__main__":
    main()
