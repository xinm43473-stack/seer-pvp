#!/usr/bin/env python3
"""生成《PVP图鉴》手机端使用指南配图（面向真人读者）。

设计原则：
- 全图统一宽 W=780，截图按近 1:1 像素宽度分段裁切、纵向堆叠，全宽显示，无侧边空黑栏；
- 标签直接写中文短功能名配短箭头，或用内联小标签放在截图自身空白区，不靠编号查表；
- 统一颜色语义：蓝=位置/功能指引，琥珀=操作顺序/注意事项，绿=结果/生效状态；
- 所有裁切边界自动吸附行间暗缝，不裁半行字；不用缺字形的符号字体画图标。
"""
from __future__ import annotations

import glob
import json
import math
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "docs", "images", "raw")
OUT = os.path.join(ROOT, "docs", "images", "annotated")
os.makedirs(OUT, exist_ok=True)

W = 780
MARGIN = 14
IW = W - 2 * MARGIN          # 752，相对原图 780 缩放比 0.964
SCALE = IW / 780.0

FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
F_CACHE = {}


def font(size: int, bold: bool = True):
    key = (int(size), bold)
    if key not in F_CACHE:
        F_CACHE[key] = ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(size))
    return F_CACHE[key]


def fit_font(d: ImageDraw.ImageDraw, text: str, max_w: float, size: int, bold: bool = True, min_size: int = 15):
    s = size
    while s > min_size and d.textlength(text, font=font(s, bold)) > max_w:
        s -= 1
    return font(s, bold)


# 调色板
BG = (10, 15, 23, 255)
CARD_BG = (23, 35, 56, 255)
TIP_BG = (20, 30, 46, 255)
BORDER_DIM = (52, 72, 104, 255)
WHITE = (244, 248, 255, 255)
SUB_TXT = (192, 206, 228, 255)

THEMES = {
    "blue": ((104, 166, 255, 255), (38, 62, 102, 255)),
    "amber": ((242, 190, 82, 255), (76, 56, 22, 255)),
    "green": ((84, 214, 152, 255), (28, 68, 52, 255)),
}
GREEN_DIAMOND = (78, 214, 160, 255)


def load_raw(name: str):
    return Image.open(os.path.join(RAW, name + ".png")).convert("RGBA")


def load_meta(name: str):
    p = os.path.join(RAW, name + ".json")
    if not os.path.exists(p):
        return {}
    return json.load(open(p, encoding="utf-8")).get("rects", {})


def row_brightness(im: Image.Image, y: int) -> float:
    # 隔 3px 采样横向像素亮度均值，暗缝处最低
    y = max(0, min(im.height - 1, int(y)))
    px = im.load()
    tot = 0.0
    n = 0
    for x in range(12, im.width - 12, 4):
        r, g, b = px[x, y][:3]
        tot += (r + g + b) / 3.0
        n += 1
    return tot / max(1, n)


def snap_gap(im: Image.Image, y: int, span: int = 22) -> int:
    y = int(round(y))
    best_y, best_v = y, 1e9
    for yy in range(max(0, y - span), min(im.height, y + span + 1)):
        v = row_brightness(im, yy)
        if v < best_v:
            best_v, best_y = v, yy
    return best_y


def rounded_crop(im: Image.Image, y0: int, y1: int, radius: int = 16) -> Image.Image:
    crop = im.crop((0, int(y0), 780, int(y1))).resize((IW, int(round((y1 - y0) * SCALE))), Image.Resampling.LANCZOS)
    mask = Image.new("L", (IW * 2, crop.height * 2), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle((0, 0, IW * 2 - 1, crop.height * 2 - 1), radius=radius * 2, fill=255)
    mask = mask.resize((IW, crop.height), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (IW, crop.height), BG)
    out.paste(crop, (0, 0), mask)
    return out


def circle_thumb(raw_name: str, cx: float, cy: float, r_src: float, out_d: int = 124) -> Image.Image:
    im = load_raw(raw_name)
    box = (int(cx - r_src), int(cy - r_src), int(cx + r_src), int(cy + r_src))
    sq = im.crop(box).resize((out_d * 3, out_d * 3), Image.Resampling.LANCZOS)
    mask = Image.new("L", (out_d * 3, out_d * 3), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((2, 2, out_d * 3 - 3, out_d * 3 - 3), fill=255)
    mask = mask.resize((out_d, out_d), Image.Resampling.LANCZOS)
    sq = sq.resize((out_d, out_d), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (out_d, out_d), (0, 0, 0, 0))
    out.paste(sq, (0, 0), mask)
    return out


def draw_arrow(d: ImageDraw.ImageDraw, x0, y0, x1, y1, color, width=4, dashed=False, head_len=15, head_w=14):
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 6:
        return
    ux, uy = dx / dist, dy / dist
    # 末端略微回缩，别压住目标本体
    ex, ey = x1 - ux * 3, y1 - uy * 3
    bx, by = ex - ux * head_len, ey - uy * head_len
    if dashed:
        seg, gap = 11, 8
        s = 0.0
        while s < max(0, dist - head_len - 4):
            e = min(s + seg, max(0, dist - head_len - 4))
            d.line([(x0 + ux * s, y0 + uy * s), (x0 + ux * e, y0 + uy * e)], fill=color, width=width)
            s = e + gap
    else:
        d.line([(x0, y0), (bx, by)], fill=color, width=width)
    px, py = -uy, ux
    p1 = (ex, ey)
    p2 = (bx + px * head_w / 2, by + py * head_w / 2)
    p3 = (bx - px * head_w / 2, by - py * head_w / 2)
    d.polygon([p1, p2, p3], fill=color)


def draw_ring(d: ImageDraw.ImageDraw, x0, y0, x1, y1, color, width=3, radius=14):
    d.rounded_rectangle((x0, y0, x1, y1), radius=radius, outline=color, width=width)


def draw_diamond(d: ImageDraw.ImageDraw, cx, cy, r, kind: str, color=GREEN_DIAMOND, bg=CARD_BG):
    pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
    d.polygon(pts, fill=color)
    if kind in ("open", "half"):
        ri = r * 0.68
        d.polygon([(cx, cy - ri), (cx + ri, cy), (cx, cy + ri), (cx - ri, cy)], fill=bg)
    if kind == "half":
        rc = r * 0.38
        d.polygon([(cx, cy - rc), (cx + rc, cy), (cx, cy + rc), (cx - rc, cy)], fill=color)


class Fig:
    def __init__(self):
        self.ops = []

    def block(self, raw_name, y0, y1, snap=True, top_cards=None, bottom_cards=None, overlays=None, paths=None, boxes=None):
        im = load_raw(raw_name)
        if snap:
            y0s = snap_gap(im, y0, 20)
            y1s = snap_gap(im, y1, 20)
            if y1s <= y0s + 30:
                y0s, y1s = int(y0), int(y1)
        else:
            y0s, y1s = int(y0), int(y1)
        strip = rounded_crop(im, y0s, y1s)
        sh = strip.height
        entry = dict(strip=strip, sh=sh, y0s=y0s, y1s=y1s,
                     top_cards=top_cards or [], bottom_cards=bottom_cards or [],
                     overlays=overlays or [], paths=paths or [], boxes=boxes or [])

        def merged_op(d, y_top, canvas, entry=entry, strip=strip):
            t_cards, b_cards = entry["top_cards"], entry["bottom_cards"]
            strip_y = y_top + 10 + ch_t
            canvas.paste(strip, (MARGIN, int(strip_y)))
            d.rounded_rectangle((MARGIN, strip_y, MARGIN + IW, strip_y + sh), radius=16, outline=(38, 54, 80, 255), width=1)

            def map_fn(rx, ry):
                return (MARGIN + rx * SCALE, strip_y + (ry - entry["y0s"]) * SCALE)

            inline_jobs = []
            for ov in entry["overlays"]:
                draw_inline_card(d, map_fn, ov)
                inline_jobs.append((map_fn, ov))

            for pth in entry["paths"]:
                bc = THEMES[pth.get("theme", "amber")][0]
                pts = [map_fn(px, py) for px, py in pth["points"]]
                draw_poly_arrow(d, pts, bc, width=pth.get("width", 5), dashed=pth.get("dashed", True), head=pth.get("head", True))

            # 纯高亮外框：不遮内容、不穿文字
            for bx0, by0, bx1, by1, btheme in entry["boxes"]:
                bc = THEMES[btheme][0]
                rx0, ry0 = map_fn(bx0, by0)
                rx1, ry1 = map_fn(bx1, by1)
                d.rounded_rectangle((rx0, ry0, rx1, ry1), radius=10, outline=bc, width=4)

            for cards, is_top, base_y in ((t_cards, True, y_top), (b_cards, False, strip_y + sh)):
                if cards:
                    _draw_label_bar(d, map_fn, cards, is_top, base_y, ch_t if is_top else ch_b)

            for map_fn2, ov in inline_jobs:
                if ov.get("tx") is not None:
                    bc = THEMES[ov.get("theme", "blue")][0]
                    x0, y0a = ov["_arrow_from"]
                    x1, y1a = map_fn2(ov["tx"], ov["ty"])
                    draw_arrow(d, x0, y0a, x1, y1a, bc, width=4)

        ch_t_card = (102 if any(c.get("sub") for c in top_cards or []) else 72) if top_cards else 0
        ch_b_card = (102 if any(c.get("sub") for c in bottom_cards or []) else 72) if bottom_cards else 0
        ch_t = ch_t_card + 34 if top_cards else 0
        ch_b = ch_b_card + 34 if bottom_cards else 0
        total_h = 10 + ch_t + sh + (10 + ch_b if bottom_cards else 10)
        self.ops.append((total_h, merged_op))

    def custom(self, h: int, fn):
        self.ops.append((h, fn))

    def save(self, filename: str):
        total = 16
        for h, _ in self.ops:
            total += h + 6
        canvas = Image.new("RGBA", (W, int(total)), BG)
        d = ImageDraw.Draw(canvas)
        y = 8
        for h, fn in self.ops:
            fn(d, y, canvas)
            y += h + 6
        out_path = os.path.join(OUT, filename)
        canvas.convert("RGB").save(out_path, optimize=True)
        print("saved", filename, canvas.size)


def clip_seg(p0, p1, rect, pad=8):
    """Liang-Barsky：返回线段 p0->p1 落在 rect(外扩 pad) 内的 t0/t1 交点，未相交返回 None。"""
    x0, y0, x1, y1 = rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad
    sx, sy = p0
    dx, dy = p1[0] - sx, p1[1] - sy
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, sx - x0), (dx, x1 - sx), (-dy, sy - y0), (dy, y1 - sy)):
        if p == 0:
            if q < 0:
                return None
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return None
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return None
                if r < t1:
                    t1 = r
    if t0 >= t1:
        return None
    return (sx + dx * t0, sy + dy * t0), (sx + dx * t1, sy + dy * t1)


def mid_arrow(raw_name, p0, p1, theme, width=5, pad=4):
    """原头像 p0 -> 穿过被拖动的头像(ghost) -> 目标 UI p1，两段虚线只末端带箭头。"""
    g = load_meta(raw_name).get("ghost")
    seg = None
    if g:
        rect = (g["x"] * 2, g["y"] * 2, (g["x"] + g["w"]) * 2, (g["y"] + g["h"]) * 2)
        seg = clip_seg(p0, p1, rect, pad)
    if not seg:
        return [{"points": [p0, p1], "theme": theme, "dashed": True, "width": width}]
    entry, exit_ = seg
    return [
        {"points": [p0, entry], "theme": theme, "dashed": True, "width": width, "head": False},
        {"points": [exit_, p1], "theme": theme, "dashed": True, "width": width},
    ]


def draw_poly_arrow(d, pts, color, width=5, dashed=True, head=True):
    if len(pts) < 2:
        return
    segs = []
    total_len = 0.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        L = math.hypot(x1 - x0, y1 - y0)
        segs.append((x0, y0, x1, y1, L, total_len))
        total_len += L
    head_len = 16.0
    (x0, y0, x1, y1, L, s_off) = segs[-1]
    ux, uy = (x1 - x0) / max(1e-6, L), (y1 - y0) / max(1e-6, L)
    tip = (x1, y1)
    base = (x1 - ux * head_len, y1 - uy * head_len)
    solid_end_dist = (total_len - head_len) if head else total_len

    if not dashed:
        for sx0, sy0, sx1, sy1, segL, s0 in segs:
            a, b = s0, min(solid_end_dist, s0 + segL)
            if b <= a:
                continue
            t0, t1 = (a - s0) / max(1e-6, segL), (b - s0) / max(1e-6, segL)
            d.line([(sx0 + (sx1 - sx0) * t0, sy0 + (sy1 - sy0) * t0),
                    (sx0 + (sx1 - sx0) * t1, sy0 + (sy1 - sy0) * t1)], fill=color, width=width)
    else:
        pos = 0.0
        while pos < solid_end_dist:
            end = min(pos + 13.0, solid_end_dist)
            for sx0, sy0, sx1, sy1, segL, s0 in segs:
                s1 = s0 + segL
                a, b = max(pos, s0), min(end, s1)
                if b <= a:
                    continue
                t0, t1 = (a - s0) / max(1e-6, segL), (b - s0) / max(1e-6, segL)
                d.line([(sx0 + (sx1 - sx0) * t0, sy0 + (sy1 - sy0) * t0),
                        (sx0 + (sx1 - sx0) * t1, sy0 + (sy1 - sy0) * t1)], fill=color, width=width)
            pos = end + 9.0
    if not head:
        return
    px, py = -uy, ux
    d.polygon([tip,
               (base[0] + px * 8, base[1] + py * 8),
               (base[0] - px * 8, base[1] - py * 8)], fill=color)


def _draw_label_bar(d, map_fn, cards, is_top: bool, base_y: float, bar_space_h: float):
    has_sub = any(c.get("sub") for c in cards)
    ch = 102 if has_sub else 72
    if is_top:
        card_y0 = base_y + 8
        arrow_sy = card_y0 + ch + 2
    else:
        card_y0 = base_y + 30
        arrow_sy = card_y0 - 3

    fixed_w = sum(c.get("w", 0) for c in cards if c.get("w"))
    flex_n = sum(1 for c in cards if not c.get("w"))
    avail_w = W - 2 * MARGIN - (len(cards) - 1) * 14
    flex_w = (avail_w - fixed_w) / max(1, flex_n)
    positions = []
    cursor = MARGIN
    for c in cards:
        cw = c.get("w") or flex_w
        if c.get("cx") is not None:
            left = c["cx"] - cw / 2
        else:
            left = cursor
            cursor = left + cw + 14
        positions.append((left, cw))

    for (left, cw), c in zip(positions, cards):
        bc = THEMES[c.get("theme", "blue")][0]
        fill = TIP_BG if c.get("kind") == "tip" else CARD_BG
        d.rounded_rectangle((left, card_y0, left + cw, card_y0 + ch), radius=14, fill=fill, outline=bc, width=2)
        f = fit_font(d, c["title"], cw - 20, c.get("tsize", 30), True)
        tw = d.textlength(c["title"], font=f)
        ty_off = 14 if c.get("sub") else (ch - f.size) / 2 - 3
        d.text((left + (cw - tw) / 2, card_y0 + ty_off), c["title"], font=f, fill=WHITE)
        if c.get("sub"):
            fs = fit_font(d, c["sub"], cw - 16, c.get("ssize", 22), False)
            sw = d.textlength(c["sub"], font=fs)
            d.text((left + (cw - sw) / 2, card_y0 + 59), c["sub"], font=fs, fill=SUB_TXT)

    for (left, cw), c in zip(positions, cards):
        if not c.get("arrow", True) or c.get("tx") is None:
            continue
        bc = THEMES[c.get("theme", "blue")][0]
        sx = left + cw / 2 + c.get("sxoff", 0)
        sy = arrow_sy
        tx, ty = map_fn(c["tx"], c["ty"])
        draw_arrow(d, sx, sy, tx, ty, bc, width=4, dashed=bool(c.get("dashed")))


def draw_inline_card(d, map_fn, ov):
    x0, y0 = map_fn(ov["x"], ov["y"])
    x1, y1 = map_fn(ov["x"] + ov["w"], ov["y"] + ov["h"])
    bc = THEMES[ov.get("theme", "blue")][0]
    d.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=(18, 30, 50, 250), outline=bc, width=2)
    cw, ch = x1 - x0, y1 - y0
    if ov.get("sub"):
        ft = fit_font(d, ov["title"], cw - 14, ov.get("tsize", 25), True)
        fs = fit_font(d, ov["sub"], cw - 14, ov.get("ssize", 20), False)
        d.text((x0 + (cw - d.textlength(ov["title"], font=ft)) / 2, y0 + 8), ov["title"], font=ft, fill=WHITE)
        d.text((x0 + (cw - d.textlength(ov["sub"], font=fs)) / 2, y0 + 42), ov["sub"], font=fs, fill=SUB_TXT)
    else:
        ft = fit_font(d, ov["title"], cw - 14, ov.get("tsize", 25), True)
        d.text((x0 + (cw - d.textlength(ov["title"], font=ft)) / 2, y0 + (ch - ft.size) / 2 - 3), ov["title"], font=ft, fill=WHITE)
    if ov.get("tx") is not None:
        tx_c, ty_c = map_fn(ov["tx"], ov["ty"])
        cx_c, cy_c = (x0 + x1) / 2, (y0 + y1) / 2
        dx, dy = tx_c - cx_c, ty_c - cy_c
        t_x = (cw / 2) / abs(dx) if abs(dx) > 1e-3 else 999.0
        t_y = (ch / 2) / abs(dy) if abs(dy) > 1e-3 else 999.0
        t = min(1.0, t_x, t_y)
        ov["_arrow_from"] = (cx_c + dx * t, cy_c + dy * t)


def banner_op(text: str, sub: str | None = None, theme="blue", h=None):
    """生成一条居中大字段说明带 op，供 custom 使用"""
    bc = THEMES[theme][0]
    ch = 56 if not sub else 96
    def fn(d, y_top, canvas):
        d.rounded_rectangle((MARGIN, y_top + 4, W - MARGIN, y_top + 4 + ch), radius=14, fill=TIP_BG, outline=BORDER_DIM, width=1)
        ft = fit_font(d, text, W - 2 * MARGIN - 32, 28, True)
        tw = d.textlength(text, font=ft)
        if sub:
            d.text(((W - tw) / 2, y_top + 12), text, font=ft, fill=WHITE)
            fs = fit_font(d, sub, W - 2 * MARGIN - 32, 23, False)
            sw = d.textlength(sub, font=fs)
            d.text(((W - sw) / 2, y_top + 53), sub, font=fs, fill=SUB_TXT)
        else:
            d.text(((W - tw) / 2, y_top + 13), text, font=ft, fill=bc if theme != "blue" else WHITE)
    return ch + 8, fn


def simple_banner(text, sub=None, theme="blue"):
    hh, fn = banner_op(text, sub, theme)
    return hh, fn


# ---------------------------------------------------------------------------
# 逐张生成
# ---------------------------------------------------------------------------

def build_all():
    for p in glob.glob(os.path.join(OUT, "*.png")):
        os.remove(p)

    # 1. 头像四色角标放大图
    def badges_fn(d, y_top, canvas):
        y0 = y_top + 6
        titles = [
            ("红斜杠", "1ban（禁止）", "nd_s4_done", (582, 348, 638, 404)),
            ("圆圈数字", "2ban / 3ban", "01_home_clean", (176, 172, 224, 220)),
            ("「专家」小牌", "专家禁标记", "01_home_clean", (210, 176, 264, 230)),
            ("绿六边形", "竞技点数值", "01_home_clean", (261, 172, 315, 226)),
        ]
        cw, gap = 180, 20
        for i, (t, s, src, box) in enumerate(titles):
            left = 10 + i * (cw + gap)
            d.rounded_rectangle((left, y0, left + cw, y0 + 236), radius=16, fill=CARD_BG, outline=BORDER_DIM, width=2)
            raw_im = load_raw(src)
            sq = raw_im.crop(box).resize((120, 120), Image.Resampling.LANCZOS)
            mask = Image.new("L", (240, 240), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, 239, 239), radius=24, fill=255)
            mask = mask.resize((120, 120), Image.Resampling.LANCZOS)
            tmp = Image.new("RGBA", (120, 120), (20, 30, 46, 255))
            tmp.paste(sq, (0, 0), mask)
            canvas.paste(tmp, (int(left + (cw - 120) / 2), int(y0 + 16)), tmp)
            d.rounded_rectangle((left + 30, y0 + 16, left + 150, y0 + 136), radius=12, outline=(70, 94, 132, 255), width=1)
            ft = fit_font(d, t, cw - 12, 27, True)
            d.text((left + (cw - d.textlength(t, font=ft)) / 2, y0 + 146), t, font=ft, fill=WHITE)
            fs = fit_font(d, s, cw - 10, 22, False)
            d.text((left + (cw - d.textlength(s, font=fs)) / 2, y0 + 186), s, font=fs, fill=SUB_TXT)
        by = y0 + 248
        d.rounded_rectangle((10, by, W - 10, by + 106), radius=14, fill=TIP_BG, outline=BORDER_DIM, width=1)
        for j, line in enumerate([
            "都在头像上沿：左边放 ban 标记（只显示最高一档），中间放「专家」牌，",
            "右边放绿六边形。注意：绿六边形是竞技点，星级在头像下方那行字里！",
        ]):
            fl = fit_font(d, line, W - 60, 24, False)
            d.text(((W - d.textlength(line, font=fl)) / 2, by + 18 + j * 40), line, font=fl, fill=SUB_TXT)
    f = Fig()
    f.custom(368, badges_fn)
    f.save("01-badges.png")

    # 3. 底部中间圆钮八宫格（含搜索球）
    cells = [
        ("图鉴首页", ("01_home_clean", 390, 1596, 55), "切换两个库", "PVP与全量切换"),
        ("精灵详情", ("04_detail_top", 390, 1596, 55), "进入编辑", "改资料与定位"),
        ("编辑精灵中", ("07_edit_top", 390, 1596, 55), "完成编辑", "自动保存退出"),
        ("阵容列表页", ("nd_s3_overcard", 390, 1596, 55), "新建阵容", "建空阵容进详情"),
        ("某套阵容详情", ("08_lineup_detail", 390, 1596, 55), "往这套加人", "弹选人填空位"),
        ("体系相关页面", ("06_system_detail", 390, 1596, 55), "新建体系", "不是加成员！"),
        ("设置页面", ("10c_switches_compare", 390, 1596, 55), "加入QQ群", "弹群号可复制"),
        ("图鉴右下角", ("01_home_clean", 694, 1490, 52), "文字搜索", "长按球可拖动"),
    ]
    def round_grid(d, y_top, canvas):
        cw, ch, gx, gy = 183, 280, 8, 12
        x_start, y_start = 8, y_top + 8
        for i, (scene, (src, cx, cy, r), t, s) in enumerate(cells):
            row, col = divmod(i, 4)
            left = x_start + col * (cw + gx)
            top = y_start + row * (ch + gy)
            warn = scene in ("某套阵容详情", "体系相关页面")
            d.rounded_rectangle((left, top, left + cw, top + ch), radius=16, fill=CARD_BG,
                                outline=THEMES["amber"][0] if warn else BORDER_DIM, width=2 if warn else 1)
            fs_scene = fit_font(d, scene, cw - 12, 23, True)
            sc_col = THEMES["amber"][0] if warn else (150, 192, 255, 255)
            d.text((left + (cw - d.textlength(scene, font=fs_scene)) / 2, top + 12), scene, font=fs_scene, fill=sc_col)
            th = circle_thumb(src, cx, cy, r, 116)
            canvas.paste(th, (int(left + (cw - 116) / 2), int(top + 46)), th)
            ft = fit_font(d, t, cw - 12, 28, True)
            d.text((left + (cw - d.textlength(t, font=ft)) / 2, top + 172), t, font=ft, fill=WHITE)
            fs = fit_font(d, s, cw - 10, 21, False)
            d.text((left + (cw - d.textlength(s, font=fs)) / 2, top + 212), s, font=fs, fill=SUB_TXT)
    f = Fig()
    hh, fn = banner_op("底部中间那颗大圆钮：位置不变，功能看当前在哪个页面", None, "blue")
    f.custom(hh, fn)
    f.custom(2 * 280 + 12 + 16, round_grid)
    f.save("01-center-btn.png")

    # 4. 魂印筛选面板
    f = Fig()
    f.block("02_soul_filter", 644, 1676,
            top_cards=[
                {"title": "右上 ×：直接关面板", "sub": "本次勾选不生效，不筛列表", "theme": "amber", "w": 330, "cx": 588, "tx": 714, "ty": 692},
            ],
            bottom_cards=[
                {"title": "重置 = 只清本次勾选", "sub": "还要点「查看结果」才生效", "theme": "blue", "w": 354, "cx": 190, "tx": 207, "ty": 1662},
                {"title": "查看结果 = 真正筛选", "sub": "确认后才应用到图鉴列表", "theme": "green", "w": 354, "cx": 588, "tx": 573, "ty": 1662},
            ])
    f.save("02-soul-filter.png")

    # 5. 搜索（蓝球指引 + 面板）
    f = Fig()
    def fab_intro(d, y_top, canvas):
        y0 = y_top + 6
        d.rounded_rectangle((MARGIN, y0, W - MARGIN, y0 + 160), radius=16, fill=CARD_BG, outline=BORDER_DIM, width=1)
        th = circle_thumb("01_home_clean", 694, 1490, 52, 120)
        canvas.paste(th, (42, int(y0 + 20)), th)
        draw_arrow(d, 176, y0 + 80, 226, y0 + 80, THEMES["blue"][0], width=5, head_len=16, head_w=16)
        t1 = "右下蓝色圆球 = 打开搜索"
        t2 = "点一下弹出搜索框；按住球约半秒可拖着换位置"
        d.text((248, y0 + 34), t1, font=fit_font(d, t1, 480, 31, True), fill=WHITE)
        d.text((248, y0 + 90), t2, font=fit_font(d, t2, 490, 23, False), fill=SUB_TXT)
    f.custom(172, fab_intro)
    f.block("03_search_typed", 1128, 1676,
            overlays=[
                {"x": 388, "y": 1182, "w": 266, "h": 58, "title": "点 × 收起面板", "theme": "blue", "tx": 680, "ty": 1212},
            ],
            bottom_cards=[
                {"title": "「清空」= 删掉搜索词重搜", "sub": "输入时列表实时刷新，无需按完成", "theme": "blue", "w": 400, "cx": 214, "tx": 205, "ty": 1662},
            ])
    f.save("03-search.png")

    # 6. 详情首屏与魂印三态
    f = Fig()
    f.block("04_detail_top", 0, 112, snap=False,
            top_cards=[
                {"title": "返回列表", "sub": "左上角 < 图标", "theme": "blue", "tx": 76, "ty": 52},
                {"title": "属性小图标", "sub": "序号右边的徽章", "theme": "blue", "tx": 256, "ty": 74, "sxoff": -45},
                {"title": "竞技点", "sub": "右上绿六边形数字", "theme": "blue", "tx": 717, "ty": 36},
            ])
    f.block("04_detail_top", 472, 812,
            top_cards=[
                {"title": "段前小菱形", "sub": "看 boss 有效性", "theme": "green", "w": 232, "cx": 126, "tx": 67, "ty": 622},
                {"title": "魂印强化开关", "sub": "UP=开启，--=关闭", "theme": "blue", "w": 248, "cx": 398, "tx": 267, "ty": 520},
                {"title": "魂印标签", "sub": "首页筛选用", "theme": "blue", "w": 232, "cx": 654, "tx": 350, "ty": 520},
            ])
    def diamond_legend(d, y_top, canvas):
        y0 = y_top + 4
        items = [("solid", "boss 有效", "对 boss 正常生效"), ("half", "部分有效", "有的生效有的无效"), ("open", "boss 无效", "对 boss 不生效")]
        cw, gap = 244, 10
        for i, (kind, t, s) in enumerate(items):
            left = 12 + i * (cw + gap)
            d.rounded_rectangle((left, y0, left + cw, y0 + 110), radius=14, fill=CARD_BG, outline=(52, 110, 90, 255), width=2)
            draw_diamond(d, left + 34, y0 + 55, 21, kind)
            ft = fit_font(d, t, cw - 70, 27, True)
            d.text((left + 62, y0 + 20), t, font=ft, fill=WHITE)
            fs = fit_font(d, s, cw - 70, 20, False)
            d.text((left + 62, y0 + 62), s, font=fs, fill=SUB_TXT)
    f.custom(118, diamond_legend)
    f.save("04-spirit-detail.png")

    # 7. 名词解释圆盘与解释卡（只保留圆盘行与解释卡，干净）
    f = Fig()
    f.block("05_detail_dial", 708, 944, snap=True,
            top_cards=[
                {"title": "三色圆盘：换名词解释类别", "sub": "专属名词 → 通用效果名词 → 时点名词", "theme": "amber", "w": 420, "cx": 220, "tx": 96, "ty": 724},
            ])
    f.save("04b-soul-dial.png")

    # 8. 第五技能多版本
    f = Fig()
    f.block("11_fifth_2", 234, 722, snap=False,
            top_cards=[
                {"title": "第五技能右上角 ‹ › 切版本", "sub": "这一张是 1/2（第一版）", "theme": "blue", "w": 400, "cx": 558, "tx": 702, "ty": 260},
            ])
    f.block("11_fifth_1", 234, 848, snap=False,
            top_cards=[
                {"title": "切到 2/2：换了一版技能", "sub": "默认先看编号更大的新版", "theme": "green", "w": 410, "cx": 553, "tx": 638, "ty": 262},
            ])
    f.save("05-fifth-skill.png")

    # 9. 普通技能 + #编号反查上下因果图
    f = Fig()
    f.block("05b_detail_skills", 198, 628,
            top_cards=[
                {"title": "「只显示重点」开关", "sub": "蓝底圆点在右 = 只看重点技能", "theme": "blue", "w": 370, "cx": 582, "tx": 688, "ty": 228},
            ],
            overlays=[
                {"x": 366, "y": 414, "w": 256, "h": 40, "title": "点 # 编号反查", "tsize": 23, "theme": "amber", "tx": 644, "ty": 434},
            ])
    f.block("12_effect_sheet", 988, 1648, snap=False,
            top_cards=[
                {"title": "按编号统计相关技能", "sub": "并汇总涉及几只精灵", "theme": "blue", "w": 342, "cx": 185, "tx": 552, "ty": 1036},
                {"title": "蓝色高亮是你点的这条", "sub": "下方点对方头像看详情", "theme": "green", "w": 342, "cx": 582, "tx": 686, "ty": 1258},
            ])
    f.save("05-skills.png")

    # 10. 编辑模式
    f = Fig()
    f.block("07_edit_top", 118, 612,
            top_cards=[
                {"title": "绿框：点种族值格标重点", "sub": "定位点 × 删，下方 + 定位可新增", "theme": "green", "w": 356, "cx": 192, "arrow": False, "kind": "tip"},
                {"title": "退出编辑点「完成」", "sub": "也可点底栏绿勾，自动保存", "theme": "blue", "w": 340, "cx": 584, "tx": 689, "ty": 146},
            ],
            boxes=[(400, 232, 738, 487, "green")])
    f.block("07_edit_top", 678, 896,
            bottom_cards=[
                {"title": "编辑时菱形可以点！", "sub": "手动改这段 boss 有效/部分/无效", "theme": "amber", "w": 460, "cx": 244, "tx": 67, "ty": 812},
            ])
    f.save("05b-edit-mode.png")

    # 11. 精灵详情底部四按钮
    f = Fig()
    f.block("13_spirit_bottomacts", 1438, 1544, snap=False,
            top_cards=[
                {"title": "拥有状态按钮", "sub": "亮蓝=已拥有，暗色=未拥有", "theme": "blue", "w": 346, "cx": 214, "tx": 483, "ty": 1454},
                {"title": "PVP库开关", "sub": "亮蓝=在PVP库，可点切换", "theme": "blue", "w": 346, "cx": 566, "tx": 671, "ty": 1454},
            ])
    f.save("05c-detail-bottom.png")

    # 12. 阵容详情首屏与统计区
    f = Fig()
    f.block("08_lineup_detail", 0, 276, snap=False,
            top_cards=[
                {"title": "小三角切上一套", "sub": "点顶栏左侧箭头", "theme": "blue", "w": 340, "cx": 186, "tx": 64, "ty": 50},
                {"title": "小三角切下一套", "sub": "点顶栏右侧箭头", "theme": "blue", "w": 340, "cx": 594, "tx": 694, "ty": 50},
            ],
            bottom_cards=[
                {"title": "禁止/专家禁 >0 变红", "sub": "只统计主位，替补不算", "theme": "amber", "w": 350, "cx": 194, "tx": 104, "ty": 248},
                {"title": "2ban/3ban/点数超限变红", "sub": "变红只是提醒，照样保存", "theme": "amber", "w": 350, "cx": 586, "tx": 528, "ty": 248},
            ])
    hh, fn = banner_op("主位 12 格、替补席单独一排", "点已有精灵：看详情/换位置/移出　·　点虚线 ＋ 空位：直接挑精灵", "blue")
    f.custom(hh, fn)
    f.block("08_lineup_detail", 290, 1354, snap=False)
    f.save("06-lineup-detail.png")

    # 13. 拖入阵容四步连拍（框选高亮，不用跨卡长箭头）
    f = Fig()
    f.block("nd_s1_lift", 158, 640, snap=False,
            top_cards=[
                {"title": "第 1 步：按住头像别松手，往下拖离原位", "sub": "原位卡片变暗，黄框里的浮起卡跟着手指走", "theme": "blue", "w": 520, "cx": 280, "arrow": False, "kind": "tip"},
            ],
            boxes=[(394, 390, 526, 610, "amber")])
    f.block("nd_s2_neartab", 1306, 1688, snap=False,
            top_cards=[
                {"title": "第 2 步：手指不松，拖到左下「阵容」图标", "sub": "拖到黄框的「阵容」图标上，会自动切到阵容页", "theme": "amber", "w": 540, "cx": 290, "arrow": False, "kind": "tip"},
            ],
            boxes=[(190, 1584, 278, 1676, "amber")])
    f.block("nd_s3_overcard", 4, 294, snap=False,
            top_cards=[
                {"title": "第 3 步：卡片落到目标阵容上，松手", "sub": "整张卡出现蓝框高亮就可以松手了", "theme": "green", "w": 540, "cx": 300, "arrow": False, "kind": "tip"},
            ])
    f.block("nd_s4_done", 1086, 1529, snap=False,
            top_cards=[
                {"title": "成了！自动放进第一个空位", "sub": "这里进了替补第 4 格，并弹出提示", "theme": "green", "w": 480, "cx": 270, "tx": 670, "ty": 1146},
            ])
    f.save("06b-lineup-join.png")

    # 14. 垃圾桶移除两步（框选高亮，不穿脸）
    f = Fig()
    f.block("trash_mid_drag", 1080, 1688, snap=False,
            top_cards=[
                {"title": "第 1 步：按住卡片拖到最底部中间", "sub": "蓝框位置就是垃圾桶，还没亮红先别松手", "theme": "blue", "w": 540, "cx": 286, "arrow": False, "kind": "tip"},
            ],
            boxes=[(314, 1594, 466, 1674, "blue")])
    f.block("trash_over_red", 1576, 1688, snap=False,
            top_cards=[
                {"title": "第 2 步：垃圾桶变亮红再松手", "sub": "下面整块变红才算生效，只移出阵容不删图鉴", "theme": "amber", "w": 540, "cx": 290, "arrow": False, "kind": "tip"},
            ])
    f.save("06c-lineup-trash.png")

    # 15. 阵容底部四按钮 + 改名输入态
    f = Fig()
    hh, fn = banner_op("往下滚过「说明」卡，最底下这四枚按钮在这里", None, "blue")
    f.custom(hh, fn)
    f.block("12_lineup_bottomacts", 1428, 1548, snap=True)
    f.block("12_lineup_rename", 0, 118, snap=False,
            top_cards=[
                {"title": "点「改名」后，顶部名字变输入框", "sub": "输入新名字，按键盘完成或点别处即保存", "theme": "green", "w": 580, "cx": 390, "tx": 380, "ty": 20},
            ])
    f.save("06d-lineup-bottom.png")

    # 16. 体系详情布局图
    f = Fig()
    f.block("06_system_detail", 0, 112, snap=False,
            top_cards=[
                {"title": "右上「编辑」进体系编辑器", "sub": "改布局、加人、连线都在编辑器里", "theme": "blue", "w": 420, "cx": 556, "tx": 680, "ty": 18},
            ])
    f.block("06_system_detail", 140, 1278, snap=False,
            top_cards=[
                {"title": "点精灵头像", "sub": "进这只详情", "theme": "blue", "w": 226, "cx": 196, "tx": 182, "ty": 580},
                {"title": "点黄色名词牌", "sub": "弹名词解释", "theme": "amber", "w": 228, "cx": 446, "tx": 270, "ty": 362},
            ],
            overlays=[
                {"x": 424, "y": 436, "w": 298, "h": 82, "title": "点蓝色技能牌", "sub": "弹技能效果说明", "theme": "green", "tx": 534, "ty": 1022},
            ])
    f.save("07-system-detail.png")

    # 17. 布局图五小钮放大对照
    src = load_raw("06_system_detail")
    bar_crop = src.crop((380, 252, 736, 326)).resize((356 * 2, 74 * 2), Image.Resampling.LANCZOS)
    def tools_zoom(d, y_top, canvas):
        y0 = y_top + 6
        d.rounded_rectangle((MARGIN, y0, W - MARGIN, y0 + 292), radius=16, fill=CARD_BG, outline=BORDER_DIM, width=1)
        t = "工具条左侧写「双指缩放」：两根手指在图上捏合/张开即可缩放"
        ft = fit_font(d, t, W - 60, 24, False)
        d.text(((W - d.textlength(t, font=ft)) / 2, y0 + 14), t, font=ft, fill=SUB_TXT)
        bx0 = (W - 712) / 2
        by0 = y0 + 54
        canvas.paste(bar_crop, (int(bx0), int(by0)))
        d.rounded_rectangle((bx0, by0, bx0 + 712, by0 + 148), radius=14, outline=(58, 78, 112, 255), width=2)
        labels = ["标签字小", "标签字大", "画布缩小", "复位视图", "画布放大"]
        centers_raw = [412, 484, 556, 628, 700]
        for lab, crx in zip(labels, centers_raw):
            cx_c = bx0 + (crx - 380) * 2
            d.line([(cx_c, by0 + 150), (cx_c, by0 + 178)], fill=THEMES["blue"][0], width=3)
            fs1 = fit_font(d, lab, 132, 26, True)
            d.text((cx_c - d.textlength(lab, font=fs1) / 2, by0 + 192), lab, font=fs1, fill=WHITE)
    f = Fig()
    f.custom(312, tools_zoom)
    f.save("07b-canvas-tools.png")

    # 18. 体系编辑器：蓝框框工具排、琥珀框框红桶、必点保存
    f = Fig()
    f.block("09_system_editor", 140, 338, snap=False,
            top_cards=[
                {"title": "蓝框：5 个编辑工具", "sub": "先点工具再点画布；不点工具按住拖卡", "theme": "blue", "w": 386, "cx": 206, "arrow": False, "kind": "tip"},
                {"title": "琥珀框：删除节点", "sub": "把头像/备注/名词卡拖到红桶删除", "theme": "amber", "w": 340, "cx": 574, "arrow": False, "kind": "tip"},
            ],
            boxes=[(60, 242, 604, 336, "blue"), (604, 242, 718, 336, "amber")])
    f.block("09_system_editor", 1570, 1682, snap=False,
            top_cards=[
                {"title": "改完必须点右下保存！", "sub": "体系编辑器不自动保存；取消则放弃修改", "theme": "amber", "w": 540, "cx": 310, "tx": 573, "ty": 1584},
            ])
    f.save("07c-system-editor.png")

    # 19. 设置：显示开关卡
    f = Fig()
    f.block("10c_switches_compare", 0, 472, snap=False,
            overlays=[
                {"x": 374, "y": 98, "w": 246, "h": 54, "title": "圆点在左 = 关", "theme": "blue", "tx": 644, "ty": 123},
                {"x": 374, "y": 186, "w": 246, "h": 54, "title": "圆点在右 = 开", "theme": "green", "tx": 644, "ty": 211},
            ])
    f.save("08-settings-switches.png")

    # 20. 设置：仓库数据卡
    f = Fig()
    f.block("13_ghsync_row", 300, 632, snap=False)
    f.save("08b-settings-warehouse.png")

    # 21. 从仓库更新入口行
    f = Fig()
    f.block("13_ghsync_row", 1306, 1418, snap=False,
            top_cards=[
                {"title": "点右边这枚长按钮", "sub": "按钮字是「体系 / 阵容 / 相似定位 / 对策卡」", "theme": "blue", "w": 520, "cx": 390, "tx": 470, "ty": 1332},
            ])
    f.save("09-sync-row.png")

    # 22. QQ群弹窗与复制小方块
    f = Fig()
    f.block("10b_settings_qq", 1060, 1676, snap=False,
            top_cards=[
                {"title": "点群号右边这个小方块复制", "sub": "群号：709494668", "theme": "green", "w": 430, "cx": 556, "tx": 545, "ty": 1292},
            ])
    f.save("10-qq-group.png")

    # 23~33. 隐藏手势整屏图：每张一张完整全屏截图（0~1688）+ 一句极短标签（不裁切、不拼段）
    f = Fig()
    f.block("gf_fab_hold", 0, 1688, snap=False,
            top_cards=[{"title": "长按半秒 → 球放大 → 拖走", "theme": "blue", "w": 520, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=[{"points": [(694, 1488), (520, 1360), (308, 1238)], "theme": "blue", "dashed": True, "width": 5}],
            boxes=[(172, 1106, 300, 1234, "blue")])
    f.save("g1-fab-drag.png")

    f = Fig()
    f.block("mid_add", 0, 1688, snap=False,
            top_cards=[{"title": "全量库 → 拖到圆钮 = 加入 PVP 库", "theme": "green", "w": 600, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=mid_arrow("mid_add", (91, 386), (390, 1554), "green"),
            boxes=[(20, 164, 162, 386, "green"), (314, 1556, 466, 1686, "green")])
    f.save("g2-center-add.png")

    f = Fig()
    f.block("mid_del", 0, 1688, snap=False,
            top_cards=[{"title": "PVP 库 → 拖到圆钮 = 移出 PVP 库", "theme": "amber", "w": 600, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=mid_arrow("mid_del", (91, 386), (390, 1554), "amber"),
            boxes=[(20, 164, 162, 386, "amber"), (314, 1556, 466, 1686, "amber")])
    f.save("g2-center-del.png")

    f = Fig()
    f.block("mid_tab", 0, 1688, snap=False,
            top_cards=[{"title": "先拖到左下「阵容」图标", "theme": "blue", "w": 480, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=mid_arrow("mid_tab", (91, 386), (234, 1580), "amber"),
            boxes=[(20, 164, 162, 386, "amber"), (186, 1580, 282, 1680, "amber")])
    f.save("g3-lineup-tab.png")

    f = Fig()
    f.block("mid_drop", 0, 1688, snap=False,
            top_cards=[{"title": "再落到阵容卡上：蓝框亮起松手", "theme": "blue", "w": 540, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=mid_arrow("mid_drop", (234, 1592), (390, 274), "blue"),
            boxes=[(24, 16, 732, 271, "blue")])
    f.save("g3-lineup-drop.png")

    f = Fig()
    f.block("gf_lorder_drag2", 0, 1688, snap=False,
            top_cards=[{"title": "长按阵容卡，上下拖动排序", "theme": "blue", "w": 460, "cx": 390, "arrow": False, "kind": "tip"}],
            boxes=[(22, 306, 758, 574, "amber")])
    f.save("g4-lineup-order.png")

    f = Fig()
    f.block("gf_lswipe_mid", 0, 1688, snap=False,
            top_cards=[{"title": "整页左右滑，切上一套 / 下一套", "theme": "blue", "w": 520, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=[{"points": [(720, 286), (60, 286)], "theme": "blue", "dashed": True, "width": 5}])
    f.save("g5-lineup-swipe.png")

    f = Fig()
    f.block("gf_lslot_drag", 0, 1688, snap=False,
            top_cards=[{"title": "长按精灵卡拖到别的格子松手互换", "theme": "blue", "w": 560, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=[{"points": [(100, 590), (206, 590)], "theme": "blue", "dashed": True, "width": 5}],
            boxes=[(22, 338, 190, 578, "amber")])
    f.save("g6-lineup-slot.png")

    f = Fig()
    f.block("trash_over_red", 0, 1688, snap=False,
            top_cards=[{"title": "拖到底部垃圾桶，变红再松手", "theme": "amber", "w": 500, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=[{"points": [(245, 1470), (295, 1560), (318, 1610)], "theme": "amber", "dashed": True, "width": 5}],
            boxes=[(306, 1548, 474, 1684, "amber")])
    f.save("g7-lineup-trash.png")

    f = Fig()
    f.block("gf_sed_drag", 0, 1688, snap=False,
            top_cards=[{"title": "没选工具：按住卡片直接拖", "theme": "blue", "w": 480, "cx": 390, "arrow": False, "kind": "tip"}])
    f.save("g8-sed-drag.png")

    f = Fig()
    f.block("gf_sed_trash", 0, 1688, snap=False,
            top_cards=[{"title": "拖到红桶：亮红框后松手删除", "theme": "amber", "w": 520, "cx": 390, "arrow": False, "kind": "tip"}],
            paths=[{"points": [(540, 380), (620, 352), (664, 340)], "theme": "amber", "dashed": True, "width": 5}],
            boxes=[(608, 236, 734, 336, "amber")])
    f.save("g9-sed-trash.png")

    print("ALL DONE. total files:", len(glob.glob(os.path.join(OUT, '*.png'))))


if __name__ == "__main__":
    build_all()
