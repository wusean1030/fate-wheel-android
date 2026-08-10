# -*- coding: utf-8 -*-
"""
命运轮盘 · 转盘渲染（与 GUI 框架无关，纯 PIL 确定性渲染）
抽取自桌面版 wheel_gui.py，去掉 tkinter / ImageTk 依赖，供 Kivy 安卓版复用。

角度约定（自创、完全可控）：
  数学角 θ 从「正东(3点)」起，逆时针为正（θ=0 东，90 北/12点，180 西，270 南）。
  屏幕坐标 y 轴向下，所以点 = (cx + r·cosθ, cy − r·sinθ)。
  第 i 个扇区跨度 [base + rotation + cum·360, base + rotation + (cum+frac)·360]，
  base = 90（从 12 点起逆时针排开）。

复用说明：render_wheel_image(options, rotation, size) 输出 RGBA PNG(bytes)，
Kivy 端用 CoreImage 直接显示，旋转动画交给 Kivy Image.rotate（不重绘 PIL）。
"""
import io
import os
import math
from PIL import Image, ImageDraw, ImageFont

import data

# 轮盘尺寸
WHEEL_SIZE = 380
CENTER = WHEEL_SIZE // 2
RADIUS = WHEEL_SIZE // 2 - 12  # 178

# 性别三步的固定配色（强对比、彼此分明）
GENDER_COLORS = {
    "男": "#e74c3c",      # 红
    "女": "#3498db",      # 蓝
    "无性别": "#f1c40f",  # 黄
}

# 50 色调色板（彩虹 + 深色点缀，足够覆盖最大 35 个扇区的「年龄」步骤）
PALETTE_50 = [
    "#e74c3c", "#e67e22", "#f1c40f", "#2ecc71", "#1abc9c",
    "#16a085", "#2980b9", "#2f6fed", "#5b6cdb", "#8e44ad",
    "#9b59b6", "#d35400", "#c0392b", "#a93226", "#7d3c98",
    "#6c3483", "#2874a6", "#1f618d", "#117a65", "#0e6251",
    "#1e8449", "#196f3d", "#7d6608", "#9a7d0a", "#b7950b",
    "#7e5109", "#212f3c", "#34495e", "#5d6d7e", "#839192",
    "#aab7b8", "#d4ac0d", "#bb8fce", "#7fb3d5", "#76d7c4",
    "#82e0aa", "#f7dc6f", "#f5b041", "#ec7063", "#af7ac5",
    "#5dade2", "#48c9b0", "#f1948a", "#dc7633", "#e59866",
    "#d98880", "#cd6155", "#c39bd3", "#aed6f1", "#a3e4d7",
]


def _font_search_paths():
    """字体查找优先级（兼容桌面测试与安卓打包）：
    1) 同目录 msyh.ttc（用户可把 Windows 字体放进 android 目录随包打包）
    2) 同目录 NotoSansCJK / NotoSansSC（开源中文，推荐安卓打包）
    3) Windows 系统字体（本机测试用）
    """
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [
        os.path.join(here, "msyh.ttc"),
        os.path.join(here, "NotoSansCJK-Regular.ttc"),
        os.path.join(here, "NotoSansSC-Regular.ttf"),
        os.path.join(here, "NotoSansCJKsc-Regular.otf"),
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyh.ttf",
        "C:/Windows/Fonts/simhei.ttf",
    ]
    return [p for p in cands if os.path.exists(p)]


def _load_font(size):
    """尽量用中文 truetype 字体；没有则回退到默认点阵（中文会成方块，
    故打包时务必随包带上 msyh.ttc / NotoSansCJK）。"""
    for path in _font_search_paths():
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def ease_out(t):
    return 1 - (1 - t) ** 3


def _luminance(hexcolor):
    h = hexcolor.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _text_color_for(bg):
    """亮底用深字，暗底用白字。"""
    return "#ffffff" if _luminance(bg) < 140 else "#222222"


def _color_for(index, label):
    if label in GENDER_COLORS:
        return GENDER_COLORS[label]
    return PALETTE_50[index % len(PALETTE_50)]


def _draw_wedge(draw, cx, cy, R, a0, a1, color):
    """画一个扇形（多边形逼近），白色描边让边界清晰。"""
    pts = [(cx, cy)]
    span = a1 - a0
    steps = max(2, int(abs(span)) + 1)
    for i in range(steps + 1):
        a = math.radians(a0 + span * i / steps)
        x = cx + math.cos(a) * R
        y = cy - math.sin(a) * R
        pts.append((x, y))
    draw.polygon(pts, fill=color, outline="#ffffff", width=2)


def _base_font_for(seg_deg):
    """扇区角度决定「基础字号」（越大越清晰）。极小扇区也给一个可用的基础值，
    真正下限由 _fit_text 的 7px 地板保证。"""
    if seg_deg >= 80:  return 20
    if seg_deg >= 28:  return 16
    if seg_deg >= 18:  return 13
    return 11


def _fit_text(seg_deg, rm, text):
    """把文字塞进扇区的「切向弧」内：字号随角度缩小，最小 7px；放不下就截断。
    返回 (font_size, display_text)。保证每个扇区都有字。
    """
    text = str(text)
    if not text:
        return 7, ""
    arc = rm * math.radians(seg_deg)         # 该扇区在 rm 半径处的切向弧长(px)
    base = _base_font_for(seg_deg)
    max_by_arc = arc / max(1, len(text))     # 弧内能容纳的字号上限
    fs = int(max(7, min(base, max_by_arc)))
    max_chars = max(1, int(arc / fs))        # 当前字号下弧内能放几个字
    disp = text[:max_chars] if len(text) > max_chars else text
    return fs, disp


def _draw_radial_label(canvas_img, cx, cy, R_mid, mid_angle_deg,
                       lines, line_gap=3, pad=2):
    """在扇区中央沿径向画一列文字（像辐条立起来）。"""
    tmp = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    rendered = []
    for text, font, color in lines:
        bbox = td.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        rendered.append((text, font, w, h, color))

    max_w = max(r[2] for r in rendered)
    total_h = sum(r[3] for r in rendered) + max(0, len(rendered) - 1) * line_gap
    W = max_w + pad * 2
    H = total_h + pad * 2
    if W <= 4 or H <= 4:
        return

    big = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(big)
    y = pad
    for text, font, w, h, color in rendered:
        x = (W - w) // 2
        bd.text((x, y), text, font=font, fill=color)
        y += h + line_gap

    rotated = big.rotate(mid_angle_deg, resample=Image.BICUBIC, expand=True)

    px = int(cx + R_mid * math.cos(math.radians(mid_angle_deg)) - rotated.width // 2)
    py = int(cy - R_mid * math.sin(math.radians(mid_angle_deg)) - rotated.height // 2)
    canvas_img.alpha_composite(rotated, (px, py))


def render_wheel_image(options, rotation, size=WHEEL_SIZE):
    """纯 PIL 确定性渲染一张轮盘图（RGBA，圆外透明）。
    options: [(label, weight), ...]；rotation: 整体旋转角（度，逆时针为正）。

    文字统一沿径向摆放（像辐条立起来）；扇区角度越小，文字字号越小；
    极小扇区（<12°）省略文字标签，避免"挤"超界。
    """
    cx = cy = size // 2
    R = size // 2 - 12
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if not options:
        return img
    total = sum(w for _, w in options) or 1
    base = 90.0  # 从 12 点（北）起，逆时针排开

    cum = 0.0
    for i, (label, w) in enumerate(options):
        frac = w / total
        a0 = base + rotation + cum * 360
        a1 = base + rotation + (cum + frac) * 360
        color = _color_for(i, label)
        _draw_wedge(draw, cx, cy, R, a0, a1, color)

        mid = (a0 + a1) / 2
        seg_deg = frac * 360
        is_gender = label in GENDER_COLORS

        if is_gender:
            text_col = _text_color_for(color)
            pct_text = f"{int(round(w / total * 100))}%"
            if seg_deg >= 14:
                fs_name, disp_name = _fit_text(seg_deg, R * 0.58, label)
                fs_pct, disp_pct = _fit_text(seg_deg, R * 0.58, pct_text)
                _draw_radial_label(
                    img, cx, cy, R * 0.58, mid,
                    lines=[(disp_name, _load_font(fs_name), text_col),
                           (disp_pct, _load_font(fs_pct), text_col)],
                    line_gap=1,
                )
            else:
                fs, disp = _fit_text(seg_deg, R * 0.58, pct_text)
                _draw_radial_label(
                    img, cx, cy, R * 0.58, mid,
                    lines=[(disp, _load_font(min(fs + 2, 13)), text_col)],
                    line_gap=0,
                )
        else:
            rm = R * 0.70
            text_col = _text_color_for(color)
            score = data.CHARM_SCORES.get(label)
            if score is not None:
                score_text = f"{score}分"
                fs_name, disp_name = _fit_text(seg_deg, rm, label)
                fs_score, disp_score = _fit_text(seg_deg, rm, score_text)
                fs_score_use = max(min(fs_score, fs_name), 7)
                _draw_radial_label(
                    img, cx, cy, rm, mid,
                    lines=[(disp_name, _load_font(fs_name), text_col),
                           (disp_score, _load_font(fs_score_use), text_col)],
                    line_gap=2,
                )
            else:
                fs, disp = _fit_text(seg_deg, rm, label)
                _draw_radial_label(
                    img, cx, cy, rm, mid,
                    lines=[(disp, _load_font(fs), text_col)],
                    line_gap=0,
                )
        cum += frac

    # 外圈细描边，强化「圆形轮盘」观感
    draw.ellipse([cx - R, cy - R, cx + R, cy + R], outline="#ffffff", width=2)
    return img


def render_wheel_png_bytes(options, rotation, size=WHEEL_SIZE):
    """渲染轮盘图并返回 PNG bytes（供 Kivy CoreImage 直接加载，避免写临时文件）。"""
    img = render_wheel_image(options, rotation, size=size)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def target_rotation_for(idx, options):
    """返回「让第 idx 个扇区中心落到 12 点指针下」所需的绝对旋转角（mod 360）。
    扇区 i 中心数学角 = base + rotation + (cum + frac/2)·360。
    要使其 = 90（北）：rotation ≡ -center_local (mod 360)。"""
    if not options:
        return 0
    total = sum(w for _, w in options) or 1
    cum = 0
    for i, (_, w) in enumerate(options):
        if i == idx:
            center_local = (cum + w / 2) / total * 360
            return (-center_local) % 360
        cum += w
    return 0
