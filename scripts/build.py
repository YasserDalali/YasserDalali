#!/usr/bin/env python3
"""Build a blueprint-style GitHub profile README from profile.json.

Writes assets/light/*.svg, assets/dark/*.svg and README.md.
Run from the repo root:  python3 scripts/build.py

Fonts: if fontTools is installed (pip install fonttools) and the files named in
FONTS are in fonts/, each SVG embeds a subset of them as base64 WOFF, cut down to the
characters that SVG uses, and text widths are measured from the real glyphs.
Without fontTools the SVGs fall back to system fonts and width estimates.
"""
import base64
import collections
import html
import io
import json
import sys
from pathlib import Path

import logging

logging.getLogger("fontTools").setLevel(logging.ERROR)
try:
    from fontTools import subset as ft_subset
    from fontTools.ttLib import TTFont
except ImportError:  # system fonts only
    TTFont = None

ROOT = Path(__file__).resolve().parent.parent
W = 1000  # every sheet is 1000 units wide

THEMES = {
    "light": dict(bg="#ffffff", ink="#1f2328", soft="#59636e", faint="#8c959f",
                  rule="#d0d7de", grid="#e7ebef", fill="#f6f8fa"),
    "dark": dict(bg="#0d1117", ink="#e6edf3", soft="#9198a1", faint="#6e7681",
                 rule="#30363d", grid="#1b222c", fill="#151b23"),
}
# (class, weight) -> font file in fonts/. Class m = mono labels, s = body text, d = display.
FONTS = {
    ("m", "400"): ("YD Mono", "GeistMono-Regular.ttf"),
    ("m", "700"): ("YD Mono", "GeistMono-Bold.ttf"),
    ("s", "400"): ("YD Sans", "InstrumentSans-Regular.ttf"),
    ("d", "700"): ("YD Display", "BricolageGrotesque-Bold.ttf"),
}
LOADED = {}      # key -> (TTFont, cmap, hmtx, upm)
USED = collections.defaultdict(set)  # key -> characters used in the SVG being built
MONO = 'ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace'
SANS = '-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif'
WARN = []
LAST = 6  # number of the last sheet, set in main()


# ---------------------------------------------------------------- helpers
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


def tw(s, size, mono=True, bold=False):
    """Text width. Real glyph advances when the font is loaded, else an average."""
    key = font_key(mono, bold)
    if key in LOADED:
        _, cmap, hmtx, upm = LOADED[key]
        return sum((hmtx[cmap[ord(c)]][0] / upm if ord(c) in cmap else 0.6) for c in s) * size
    k = 0.6 if mono else (0.6 if bold else 0.52)
    return len(s) * size * k


def font_faces():
    """@font-face rules for the fonts the current SVG used, subset to its characters."""
    rules = []
    for key, chars in USED.items():
        if key not in LOADED or not chars:
            continue
        family, _ = FONTS[key]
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
        b64 = base64.b64encode(buf.getvalue()).decode()
        rules.append(f'@font-face{{font-family:"{family}";font-weight:{key[1]};'
                     f'src:url(data:font/woff;base64,{b64}) format("woff")}}')
    return "".join(rules)


def fit(s, size, maxw, mono=True, bold=False, where=""):
    if tw(s, size, mono, bold) > maxw:
        WARN.append(f"{where}: '{s}' is about {tw(s, size, mono, bold):.0f}px, room is {maxw:.0f}px")
    return s


def wrap(s, size, maxw, mono=False):
    lines, cur = [], ""
    for word in s.split():
        test = (cur + " " + word).strip()
        if tw(test, size, mono) <= maxw or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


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


def css(t, accent, extra=""):
    return f"""<style>
.m{{font-family:"YD Mono",{MONO}}} .s{{font-family:"YD Sans",{SANS}}} .d{{font-family:"YD Display",{SANS}}}
/*FONTS*/
.ink{{fill:{t['ink']}}} .soft{{fill:{t['soft']}}} .faint{{fill:{t['faint']}}} .acc{{fill:{accent}}}
.up{{animation:up .7s cubic-bezier(.2,.7,.2,1) both}}
@keyframes up{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:translateY(0)}}}}
.draw{{stroke-dasharray:1400;stroke-dashoffset:1400;animation:draw 1.4s cubic-bezier(.6,0,.2,1) both}}
@keyframes draw{{to{{stroke-dashoffset:0}}}}
.march{{stroke-dasharray:3 9;animation:march 1.2s linear infinite}}
@keyframes march{{to{{stroke-dashoffset:-12}}}}
.grow{{transform-box:fill-box;transform-origin:0 50%;animation:growx 1s cubic-bezier(.2,.7,.2,1) both}}
@keyframes growx{{from{{transform:scaleX(0)}}to{{transform:scaleX(1)}}}}
.rise{{transform-box:fill-box;transform-origin:50% 100%;animation:growy 1s cubic-bezier(.2,.7,.2,1) both}}
@keyframes growy{{from{{transform:scaleY(0)}}to{{transform:scaleY(1)}}}}
.pulse{{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-out infinite}}
@keyframes pulse{{0%{{opacity:.6;transform:scale(1)}}100%{{opacity:0;transform:scale(3)}}}}
{extra}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}} .draw{{stroke-dashoffset:0}} .pulse{{opacity:0}}}}
</style>"""


def svg_open(t, accent, h, label, extra_css="", w=W, radius=14):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'fill="none" role="img" aria-label="{esc(label)}">',
        css(t, accent, extra_css),
        "<defs>"
        f'<pattern id="g" width="20" height="20" patternUnits="userSpaceOnUse">'
        f'<circle cx="1" cy="1" r="1" fill="{t["grid"]}"/></pattern>'
        f'<clipPath id="c"><rect x="1" y="1" width="{w-2}" height="{h-2}" rx="{radius}"/></clipPath>'
        "</defs>",
        f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="{radius}" fill="{t["bg"]}" stroke="{t["rule"]}"/>',
        f'<rect x="1" y="1" width="{w-2}" height="{h-2}" fill="url(#g)" clip-path="url(#c)"/>',
    ]


def strip(t, P, sheet, title, w=W):
    """Top strip: sheet number and title on the left, signature on the right."""
    right = f"{P['signature']} · REV {P['revision']}"
    return [
        T(32, 34, f"{sheet}  —  {title.upper()}", 11, "soft", ls=2.5),
        T(w - 32, 34, right.upper(), 11, "faint", anchor="end", ls=2),
        f'<line x1="32" y1="48" x2="{w-32}" y2="48" stroke="{t["rule"]}"/>',
    ]


# ---------------------------------------------------------------- sheets
def header(t, A, P):
    h = 300
    H = P["header"]
    words = H["greetings"]
    n = len(words)
    per = 2.6
    win = 100 / n
    kf = (f"@keyframes cyc{{0%{{opacity:0;transform:translateY(6px)}}{win*0.12:.2f}%{{opacity:1;transform:translateY(0)}}"
          f"{win*0.86:.2f}%{{opacity:1;transform:translateY(0)}}{win:.2f}%{{opacity:0;transform:translateY(-6px)}}100%{{opacity:0}}}}"
          f".cy{{opacity:0;animation:cyc {n*per:.1f}s ease-in-out infinite}} .cy0{{opacity:1}}")
    o = svg_open(t, A, h, f"{P['name']} — {H['role']}", kf)
    o += [T(32, 34, f"{H['kicker']} · sheet 00 / {LAST:02d}".upper(), 11, "soft", ls=2.5),
          T(W - 32, 34, H["coords"].upper(), 11, "faint", anchor="end", ls=2),
          f'<line x1="32" y1="48" x2="{W-32}" y2="48" stroke="{t["rule"]}"/>']
    o.append(T(30, 132, fit(P["name"], 64, 600, mono=False, bold=True, where="header name"),
               64, "ink", font="s", weight="700", delay=0.1))
    # cycling greeting, right aligned
    for i, (word, code) in enumerate(words):
        o.append(f'<g class="cy{" cy0" if i == 0 else ""}" style="animation-delay:{i*per:.1f}s">'
                 + T(W - 32, 104, fit(word, 30, 300, mono=False, bold=True, where="greeting"), 30, "acc", font="s", weight="600", anchor="end")
                 + T(W - 32, 128, f"lang={code}", 11, "faint", anchor="end", ls=1.5) + "</g>")
    o.append(T(32, 170, fit(H["role"], 19, W - 64, mono=False, where="header role"), 19, "soft", font="s", delay=0.25))
    y = 206
    for k, v in H["rows"]:
        o.append(T(32, y, k, 12, "acc", delay=0.4))
        o.append(T(120, y, fit(v, 13, W - 152, where="header row"), 13, "ink", delay=0.4))
        y += 22
    o.append(f'<line x1="32" y1="258" x2="{W-32}" y2="258" stroke="{t["rule"]}"/>')
    tags = H["tags"]
    step = (W - 64) / len(tags)
    for i, tag in enumerate(tags):
        fit(tag.upper(), 10.5 + 2 / 0.6, step - 16, where="header tag")  # letter-spacing 2 adds 2 px a char
        o.append(T(32 + i * step, 282, tag.upper(), 10.5, "soft", ls=2, delay=0.55 + i * 0.08))
    o.append("</svg>")
    return "\n".join(o)


def whoami(t, A, P, sheet):
    D = P["whoami"]
    lines = []
    for para in D["paragraphs"]:
        lines += wrap(para, 15.5, W - 64, mono=False) + [""]
    lines = lines[:-1]
    rows = D["rows"]
    h = 80 + len(lines) * 25 + 30 + len(rows) * 32 + 12
    o = svg_open(t, A, h, "About " + P["name"])
    o += strip(t, P, sheet, "whoami")
    y = 84
    for i, ln in enumerate(lines):
        if ln:
            o.append(T(32, y, ln, 15.5, "ink", font="s", delay=0.1 + i * 0.06))
        y += 25
    y += 4
    o.append(f'<line x1="32" y1="{y}" x2="{W-32}" y2="{y}" stroke="{t["rule"]}"/>')
    y += 30
    for i, (k, v) in enumerate(rows):
        o.append(T(32, y, k.upper(), 10.5, "soft", ls=2.5, delay=0.5 + i * 0.1))
        o.append(T(150, y, fit(v, 14, W - 182, where="whoami row"), 14,
                   "acc" if k.lower() == "status" else "ink", delay=0.5 + i * 0.1))
        y += 32
    o.append("</svg>")
    return "\n".join(o)


def system_map(t, A, P, sheet):
    M = P["map"]
    groups = M["groups"]
    cols = len(groups)
    pad, gap = 32, 24
    cw = (W - 2 * pad - (cols - 1) * gap) / cols
    bh, bg_ = 54, 14
    top = 104
    maxn = max(len(g["items"]) for g in groups)
    bus = top + maxn * (bh + bg_) + 12
    h = bus + 70
    o = svg_open(t, A, h, M["title"])
    o += strip(t, P, sheet, M["title"])
    for c, g in enumerate(groups):
        x = pad + c * (cw + gap)
        o.append(T(x, 82, g["name"].upper(), 10.5, "acc", ls=2, delay=0.1 + c * 0.1))
        sx = x + 5
        o.append(f'<line class="draw" x1="{sx}" y1="{top-8}" x2="{sx}" y2="{bus}" stroke="{t["rule"]}" '
                 f'style="animation-delay:{0.2 + c*0.1:.2f}s"/>')
        for i, it in enumerate(g["items"]):
            y = top + i * (bh + bg_)
            bx, bw = x + 18, cw - 18
            d = 0.5 + c * 0.12 + i * 0.08
            o.append(f'<line class="draw" x1="{sx}" y1="{y+bh/2}" x2="{bx}" y2="{y+bh/2}" stroke="{t["rule"]}" '
                     f'style="animation-delay:{d:.2f}s"/>')
            o.append(f'<circle cx="{sx}" cy="{y+bh/2}" r="2.5" fill="{t["soft"]}"/>')
            o.append(f'<g class="up" style="animation-delay:{d:.2f}s">'
                     f'<rect x="{bx}" y="{y}" width="{bw}" height="{bh}" rx="7" fill="{t["fill"]}" stroke="{t["rule"]}"/>')
            o.append(T(bx + 12, y + 22, fit(it["name"], 13.5, bw - 24, where="map name"), 13.5, "ink", weight="700"))
            o.append(T(bx + 12, y + 40, fit(it["sub"], 10.5, bw - 24, where="map sub"), 10.5, "soft"))
            if it.get("mark"):
                o.append(f'<circle cx="{bx+bw-12}" cy="{y+14}" r="3" fill="{A}"/>')
            o.append("</g>")
    o.append(f'<line class="draw" x1="{pad}" y1="{bus}" x2="{W-pad}" y2="{bus}" stroke="{t["soft"]}" style="animation-delay:.9s"/>')
    o.append(f'<line class="march" x1="{pad}" y1="{bus}" x2="{W-pad}" y2="{bus}" stroke="{A}" stroke-width="1.5" opacity=".7"/>')
    o.append(T(W / 2, bus + 30, fit(M["bus"], 12, W - 64, where="map bus"), 12, "soft", anchor="middle", delay=1.1))
    if M.get("legend"):
        o.append(f'<circle cx="{W-pad-tw(M["legend"], 10)-14}" cy="{h-18}" r="3" fill="{A}"/>')
        o.append(T(W - pad, h - 14, M["legend"], 10, "faint", anchor="end"))
    o.append("</svg>")
    return "\n".join(o)


def section_bar(t, A, P, sheet, title, note=""):
    h = 60
    o = svg_open(t, A, h, title)
    o.append(T(32, 36, f"{sheet}  —  {title.upper()}", 11, "soft", ls=2.5))
    if note:
        o.append(T(W - 32, 36, note.upper(), 11, "faint", anchor="end", ls=2))
    o.append("</svg>")
    return "\n".join(o)


CARD_W = 490


def card(t, A, P, i, w, lines_max):
    cw = CARD_W
    desc = wrap(w["desc"], 13.5, cw - 56, mono=False)
    if len(desc) > lines_max:
        WARN.append(f"card {w['title']}: description has {len(desc)} lines, max {lines_max}")
    end = 98 + (lines_max - 1) * 20
    rule = end + 22
    h = rule + 42
    o = svg_open(t, A, h, f"{w['title']} — {w['kind']}", w=cw)
    o.append(T(28, 36, f"{i:02d}", 11, "acc", weight="700", ls=1.5))
    badge = ("↗ " + w["badge"]).upper()
    spaced = 10.5 + 1.5 / 0.6  # letter-spacing 1.5 adds 1.5 px a char
    room = cw - 28 - tw(badge, spaced) - 20 - 58
    o.append(T(58, 36, fit(w["kind"].upper(), spaced, room, where="card kind"), 10.5, "soft", ls=1.5))
    o.append(T(cw - 28, 36, badge, 10.5, "faint", anchor="end", ls=1.5))
    o.append(T(28, 70, fit(w["title"], 22, cw - 56, mono=False, bold=True, where="card title"),
               22, "ink", font="s", weight="700", delay=0.1))
    for j, ln in enumerate(desc):
        o.append(T(28, 98 + j * 20, ln, 13.5, "soft", font="s", delay=0.2 + j * 0.06))
    o.append(f'<line x1="28" y1="{rule}" x2="{cw-28}" y2="{rule}" stroke="{t["rule"]}"/>')
    o.append(T(28, rule + 24, fit(" · ".join(w["tags"]), 11, cw - 56, where="card tags"), 11, "faint", delay=0.4))
    o.append("</svg>")
    return "\n".join(o)


def papers(t, A, P, sheet):
    rows = P["papers"]["items"]
    tx, tw_ = 200, W - 232
    laid = []
    for r in rows:
        lines = wrap(r["title"], 15, tw_, mono=False)
        laid.append((r, lines, max(2, len(lines)) * 22 + 22))
    h = 76 + sum(x[2] for x in laid) + 8
    o = svg_open(t, A, h, "Papers: " + "; ".join(r["title"] for r in rows))
    o += strip(t, P, sheet, P["papers"]["title"])
    y = 70
    for i, (r, lines, rh) in enumerate(laid):
        d = 0.1 + i * 0.1
        if i:
            o.append(f'<line x1="32" y1="{y}" x2="{W-32}" y2="{y}" stroke="{t["rule"]}" stroke-dasharray="2 4"/>')
        o.append(T(32, y + 28, fit(r["venue"], 12, tx - 48, where="paper venue"), 12, "acc", weight="700", ls=1.5, delay=d))
        o.append(T(32, y + 47, fit(r.get("note", ""), 10, tx - 48, where="paper note"), 10, "faint", ls=1, delay=d))
        for j, ln in enumerate(lines):
            o.append(T(tx, y + 28 + j * 22, ln, 15, "ink", font="s", delay=d + 0.05))
        y += rh
    o.append("</svg>")
    return "\n".join(o)


def telemetry(t, A, P, sheet):
    D = P["telemetry"]
    h = 340
    o = svg_open(t, A, h, "Telemetry: languages, contributions per year, totals")
    o += strip(t, P, sheet, "telemetry")
    # panel 1: languages
    x0 = 32
    o.append(T(x0, 82, D["languages_title"].upper(), 10.5, "soft", ls=2))
    langs = D["languages"]
    pcts = [r[1] for r in langs if len(r) > 1]
    mx = max(pcts) if pcts else 0
    for i, row in enumerate(langs):
        name, pct = row[0], (row[1] if len(row) > 1 else None)
        y = 112 + i * 33
        o.append(T(x0, y, fit(name, 12.5, 300, where="language"), 12.5, "ink"))
        if pct is None or not mx:
            continue  # a name with no share: no bar
        bw = 250 * pct / mx
        o.append(f'<rect class="grow" x="{x0}" y="{y+7}" width="{bw:.1f}" height="6" rx="1" fill="{t["ink"]}" '
                 f'style="animation-delay:{0.2+i*0.08:.2f}s"/>')
        o.append(T(x0 + bw + 8, y + 13, f"{pct:g}%", 10.5, "soft"))
    o.append(T(x0, h - 18, D["languages_note"], 10, "faint"))
    # panel 2: contributions per year
    x1 = 380
    o.append(f'<line x1="{x1-18}" y1="70" x2="{x1-18}" y2="{h-30}" stroke="{t["rule"]}"/>')
    o.append(T(x1, 82, D["years_title"].upper(), 10.5, "soft", ls=2))
    years = D["years"]
    base = 286
    vmax = max(v for _, v in years)
    pw = 260
    step = pw / len(years)
    for i, (yr, v) in enumerate(years):
        bh = 160 * v / vmax
        bx = x1 + i * step + step * 0.22
        bwid = step * 0.56
        o.append(f'<rect class="rise" x="{bx:.1f}" y="{base-bh:.1f}" width="{bwid:.1f}" height="{bh:.1f}" '
                 f'fill="{A if i == len(years)-1 else t["ink"]}" style="animation-delay:{0.3+i*0.1:.2f}s"/>')
        o.append(T(bx + bwid / 2, base - bh - 8, f"{v:,}", 11, "ink", anchor="middle", delay=0.6 + i * 0.1))
        o.append(T(bx + bwid / 2, base + 18, str(yr), 10.5, "soft", anchor="middle"))
    o.append(f'<line x1="{x1}" y1="{base}" x2="{x1+pw}" y2="{base}" stroke="{t["soft"]}"/>')
    o.append(T(x1, h - 18, D["years_note"], 10, "faint"))
    # panel 3: totals, 2 x 2
    x2 = 688
    o.append(f'<line x1="{x2-18}" y1="70" x2="{x2-18}" y2="{h-30}" stroke="{t["rule"]}"/>')
    o.append(T(x2, 82, D["totals_title"].upper(), 10.5, "soft", ls=2))
    for i, (num, label) in enumerate(D["totals"]):
        cx = x2 + (i % 2) * 145
        cy = 138 + (i // 2) * 92
        o.append(T(cx, cy, fit(num, 38, 135, mono=False, bold=True, where="total"), 38, "ink", font="s", weight="700", delay=0.4 + i * 0.1))
        for j, part in enumerate(wrap(label.upper(), 9.5 + 1 / 0.6, 132, mono=True)):  # + letter-spacing
            o.append(T(cx, cy + 20 + j * 14, part, 9.5, "soft", ls=1, delay=0.5 + i * 0.1))
    o.append("</svg>")
    return "\n".join(o)


def route(t, A, P, sheet):
    ev = P["route"]["events"]
    h = 300
    o = svg_open(t, A, h, "Timeline: " + ", ".join(e["title"] for e in ev))
    o += strip(t, P, sheet, P["route"]["title"])
    ly = 166
    x0, x1 = 48, W - 48
    o.append(f'<line class="draw" x1="{x0}" y1="{ly}" x2="{x1}" y2="{ly}" stroke="{t["soft"]}"/>')
    n = len(ev)
    step = (x1 - x0) / (n - 1)
    room = step * 2 - 24
    for i, e in enumerate(ev):
        x = x0 + i * step
        anchor = "start" if i == 0 else "end" if i == n - 1 else "middle"
        tx = x - 4 if i == 0 else x + 4 if i == n - 1 else x
        up = i % 2 == 0
        d = 0.3 + i * 0.15
        last = i == n - 1
        if last:
            o.append(f'<circle class="pulse" cx="{x}" cy="{ly}" r="5" fill="{A}"/>')
        o.append(f'<circle cx="{x}" cy="{ly}" r="{5 if last else 4}" fill="{A if last else t["ink"]}"/>')
        if up:
            o.append(f'<line x1="{x}" y1="{ly-6}" x2="{x}" y2="{ly-22}" stroke="{t["rule"]}"/>')
            ys = (ly - 72, ly - 54, ly - 38)
        else:
            o.append(f'<line x1="{x}" y1="{ly+6}" x2="{x}" y2="{ly+22}" stroke="{t["rule"]}"/>')
            ys = (ly + 42, ly + 60, ly + 76)
        o.append(T(tx, ys[0], e["when"], 11, "acc", weight="700", anchor=anchor, ls=1.5, delay=d))
        o.append(T(tx, ys[1], fit(e["title"], 12.5, room, where="route title"), 12.5, "ink", weight="700", anchor=anchor, delay=d))
        o.append(T(tx, ys[2], fit(e["sub"], 10.5, room, where="route sub"), 10.5, "soft", anchor=anchor, delay=d))
    o.append("</svg>")
    return "\n".join(o)


def stack(t, A, P, sheet):
    rows = P["stack"]
    h = 76 + len(rows) * 32 + 16
    o = svg_open(t, A, h, "Technical stack")
    o += strip(t, P, sheet, "stack")
    o.append(f'<line x1="150" y1="68" x2="150" y2="{h-22}" stroke="{t["rule"]}"/>')
    for i, (k, v) in enumerate(rows):
        y = 92 + i * 32
        o.append(T(32, y, k.upper(), 10.5, "soft", ls=2, delay=0.1 + i * 0.06))
        o.append(T(166, y, fit("  ·  ".join(v), 13, W - 198, where="stack row"), 13, "ink", delay=0.1 + i * 0.06))
    o.append("</svg>")
    return "\n".join(o)


def footer(t, A, P):
    F = P["footer"]
    h = 110
    o = svg_open(t, A, h, "Status: " + F["status"])
    o.append(f'<circle class="pulse" cx="40" cy="46" r="4" fill="{A}"/>')
    o.append(f'<circle cx="40" cy="46" r="4" fill="{A}"/>')
    o.append(T(56, 50, "STATUS — " + F["status"].upper(), 11, "ink", ls=2.5))
    o.append(T(56, 72, F["note"], 11, "faint"))
    cells = [[k, f"{LAST:02d} / {LAST:02d}" if k.lower() == "sheet" else v] for k, v in F["title_block"]]
    bw = 112
    bx = W - 32 - bw * len(cells)
    fit(F["note"], 11, bx - 56 - 20, where="footer note")
    o.append(f'<rect x="{bx}" y="28" width="{bw*len(cells)}" height="56" fill="none" stroke="{t["soft"]}"/>')
    for i, (k, v) in enumerate(cells):
        cx = bx + i * bw
        if i:
            o.append(f'<line x1="{cx}" y1="28" x2="{cx}" y2="84" stroke="{t["soft"]}"/>')
        o.append(T(cx + 10, 46, k.upper(), 8.5, "faint", ls=1.5))
        o.append(T(cx + 10, 70, fit(v, 12, bw - 20, where="title block"), 12, "ink", weight="700"))
    o.append("</svg>")
    return "\n".join(o)


def pill(t, A, label):
    w = int(tw(label.upper(), 10.5) + len(label) * 1.5 + 56)
    h = 30
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{esc(label)}">',
         css(t, A),
         f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="{h/2-.5}" fill="{t["bg"]}" stroke="{t["rule"]}"/>',
         f'<circle cx="16" cy="15" r="3" fill="{A}"/>',
         T(28, 19, label.upper(), 10.5, "ink", ls=1.5),
         T(w - 14, 19, "↗", 11, "faint", anchor="end"),
         "</svg>"]
    return "\n".join(o)


# ---------------------------------------------------------------- README
def pic(name, alt, width="100%"):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/dark/{name}.svg"/>'
            f'<img src="assets/light/{name}.svg" width="{width}" alt="{esc(alt)}"/></picture>')


def readme(P, cards):
    L = ['<div align="center">', "", pic("header", f"{P['name']} — {P['header']['role']}"), "", "</div>", ""]
    L.append('<p align="center">')
    for l in P["links"]:
        L.append(f'<a href="{esc(l["url"])}"><picture><source media="(prefers-color-scheme: dark)" '
                 f'srcset="assets/dark/pill-{l["id"]}.svg"/><img src="assets/light/pill-{l["id"]}.svg" '
                 f'height="30" alt="{esc(l["label"])}"/></picture></a>')
    L += ["</p>", "", pic("whoami", "About: " + " ".join(P["whoami"]["paragraphs"])[:300]), "",
          pic("map", P["map"]["title"] + ": " + ", ".join(i["name"] for g in P["map"]["groups"] for i in g["items"])), "",
          pic("work", "Selected work"), ""]
    L.append('<p align="center">')
    for i, w in enumerate(P["work"]):
        img = pic(cards[i], w["title"] + ": " + w["desc"], "49%")
        L.append(f'<a href="{esc(w["url"])}">{img}</a>' if w.get("url") else img)  # no public URL: no link
    if P.get("papers"):
        L += ["</p>", "", pic("papers", "Papers: " + "; ".join(f"{r['venue']}: {r['title']}" for r in P["papers"]["items"]))]
    else:
        L += ["</p>"]
    L += ["", pic("telemetry", "Telemetry: languages by bytes, contributions per year, totals"), "",
          pic("route", "Timeline: " + "; ".join(f"{e['when']} {e['title']}" for e in P["route"]["events"])), "",
          pic("stack", "Stack: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in P["stack"])), "",
          pic("footer", "Status: " + P["footer"]["status"]), "",
          "<!-- generated by scripts/build.py from profile.json. Edit the JSON, then run: python3 scripts/build.py -->", ""]
    return "\n".join(L)


# ---------------------------------------------------------------- main
def main():
    P = json.loads((ROOT / "profile.json").read_text())
    for name, over in P.get("theme", {}).items():
        THEMES[name] = {**THEMES[name], **over}
    load_fonts()
    global LAST
    has_papers = bool(P.get("papers"))
    LAST = 7 if has_papers else 6  # sheets 00 header .. stack
    k = 4 if has_papers else 3     # first sheet number after the papers slot
    n = lambda i: f"SHEET {i:02d} / {LAST:02d}"
    lines_max = max(len(wrap(w["desc"], 13.5, CARD_W - 56)) for w in P["work"])
    cards = []
    for theme, t in THEMES.items():
        A = P["accent"][theme]
        out = ROOT / "assets" / theme
        out.mkdir(parents=True, exist_ok=True)
        jobs = {
            "header": lambda: header(t, A, P),
            "whoami": lambda: whoami(t, A, P, n(1)),
            "map": lambda: system_map(t, A, P, n(2)),
            "work": lambda: section_bar(t, A, P, n(3), "selected work", P.get("work_note", "")),
            "telemetry": lambda: telemetry(t, A, P, n(k + 1)),
            "route": lambda: route(t, A, P, n(k + 2)),
            "stack": lambda: stack(t, A, P, n(k + 3)),
            "footer": lambda: footer(t, A, P),
        }
        if has_papers:
            jobs["papers"] = lambda: papers(t, A, P, n(4))
        cards = []
        for i, w in enumerate(P["work"], 1):
            cards.append(f"card-{w['id']}")
            jobs[cards[-1]] = lambda i=i, w=w: card(t, A, P, i, w, lines_max)
        for l in P["links"]:
            jobs[f"pill-{l['id']}"] = lambda l=l: pill(t, A, l["label"])
        files = {}
        for name, job in jobs.items():
            USED.clear()  # each SVG embeds only the glyphs it uses
            files[name] = job().replace("/*FONTS*/", font_faces(), 1)
        for name, body in files.items():
            (out / f"{name}.svg").write_text(body + "\n")
        for old in out.glob("*.svg"):  # drop cards and pills that left profile.json
            if old.stem not in files:
                old.unlink()
    (ROOT / "README.md").write_text(readme(P, cards))
    for w in dict.fromkeys(WARN):
        print("WARN", w, file=sys.stderr)
    print(f"built {len(files)} files per theme, README.md")


if __name__ == "__main__":
    main()
