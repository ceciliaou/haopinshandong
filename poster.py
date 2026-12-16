"""广告图生成：把已定稿文案确定性排版成图。

设计原则
1. 图上文字全部来自调用方传入的文本，模型不参与落字，避免错字与编造。
2. 只做「文字 + 版式 + 可选背景图」，不生成证书、奖牌、检测报告等易造假元素。
3. 全流程内存输出，不写磁盘，适配 Streamlit Cloud 只读文件系统。
"""

from __future__ import annotations

import hashlib
import io
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FONT_DIR = ROOT / "assets" / "fonts"

# 可商用字体优先，系统字体仅作本机兜底
FONT_CANDIDATES = [
    FONT_DIR / "NotoSansSC-Bold.otf",
    FONT_DIR / "SourceHanSansSC-Bold.otf",
    Path(r"C:\Windows\Fonts\msyhbd.ttc"),
    Path(r"C:\Windows\Fonts\simhei.ttf"),
]

# 主题色，与工作台页面一致
NAVY = (10, 42, 67)
NAVY_DEEP = (8, 32, 51)
TEAL = (15, 118, 110)
GOLD = (214, 158, 46)
GOLD_LIGHT = (246, 213, 139)
INK = (16, 42, 67)
PAPER = (246, 243, 236)
WHITE = (255, 255, 255)
MUTED = (124, 143, 157)

SIZES: dict[str, tuple[int, int]] = {
    "xiaohongshu": (1080, 1440),
    "douyin": (1080, 1920),
    "gongzhonghao": (900, 383),
    "pengyouquan": (1080, 1080),
}

RATIOS: dict[str, str] = {
    "xiaohongshu": "3:4",
    "douyin": "9:16",
    "gongzhonghao": "2.35:1",
    "pengyouquan": "1:1",
}

TEMPLATES: dict[str, dict] = {
    "origin": {
        "label": "产地纪实",
        "desc": "米白纸感底，适合苹果、绿茶等农产品，突出产地与工艺。",
    },
    "spec": {
        "label": "参数清单",
        "desc": "白底参数网格，适合果径、产季、包装等可举证字段。",
    },
    "price": {
        "label": "价格促购",
        "desc": "深蓝底金色价格位，适合有明确到手价的促销图；未填价格自动退回产地纪实。",
    },
}

DISCLAIMER = "示意图，以实物为准"
BRAND = "好品山东"

_CN_PUNCT_HEAD = "，。、；：！？）】」』%"


class FontMissing(RuntimeError):
    """本机与仓库内都找不到可用中文字体。"""


@lru_cache(maxsize=32)
def _font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    raise FontMissing(
        "缺少中文字体：请把 NotoSansSC-Bold.otf 放入 "
        f"{FONT_DIR}（思源黑体，SIL OFL 可商用）"
    )


def _wrap(font: ImageFont.FreeTypeFont, text: str, max_w: int) -> list[str]:
    """按字宽折行，避免标点出现在行首。"""
    lines: list[str] = []
    cur = ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if font.getlength(cur + ch) <= max_w:
            cur += ch
            continue
        if ch in _CN_PUNCT_HEAD and cur:
            lines.append(cur + ch)
            cur = ""
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    lines = [line for line in lines if line]
    # 末行只剩一两个字时并入上一行，避免「～」这类孤字行
    if len(lines) >= 2 and len(lines[-1]) <= 2 and font.getlength(lines[-2] + lines[-1]) <= max_w * 1.06:
        lines[-2] += lines[-1]
        lines.pop()
    return lines


def _fit_text(
    text: str,
    max_w: int,
    max_h: int,
    *,
    start: int = 46,
    floor: int = 22,
    line_ratio: float = 1.62,
    fill: float = 0.72,
) -> tuple[ImageFont.FreeTypeFont, list[str], int, bool]:
    """在给定区域内自动选字号：优先填满 fill 比例高度，放不下则截断。"""
    target = max(1, int(max_h * fill))
    size = start
    chosen: tuple[int, list[str]] | None = None
    while size >= floor:
        font = _font(size)
        lines = _wrap(font, text, max_w)
        height = len(lines) * size * line_ratio
        if height <= target:
            chosen = (size, lines)
            break
        if height <= max_h:
            # 已超出理想比例但仍可容纳，记录后继续缩小
            chosen = chosen or (size, lines)
        size -= 2
    if chosen is None:
        font = _font(floor)
        lines = _wrap(font, text, max_w)
        keep = max(1, int(max_h // (floor * line_ratio)))
        if len(lines) > keep:
            lines = lines[:keep]
            lines[-1] = lines[-1][: max(1, len(lines[-1]) - 1)] + "…"
            return font, lines, floor, True
        return font, lines, floor, False
    size, lines = chosen
    return _font(size), lines, size, False


def _vgrad(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    w, h = size
    base = Image.new("RGB", (w, h), top)
    draw = ImageDraw.Draw(base)
    for y in range(h):
        t = y / max(1, h - 1)
        color = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        draw.line([(0, y), (w, y)], fill=color)
    return base


def _cover(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """等比裁剪填充，避免 AI 背景变形。"""
    w, h = size
    scale = max(w / image.width, h / image.height)
    resized = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
    left = (resized.width - w) // 2
    top = (resized.height - h) // 2
    return resized.crop((left, top, left + w, top + h))


def _background(size: tuple[int, int], template: str, background: bytes | None) -> tuple[Image.Image, bool]:
    """返回底色与是否为实拍/AI 背景。"""
    if background:
        try:
            photo = Image.open(io.BytesIO(background)).convert("RGB")
            photo = _cover(photo, size).filter(ImageFilter.GaussianBlur(2))
            veil = Image.new("RGB", size, NAVY_DEEP if template == "price" else WHITE)
            alpha = 0.42 if template == "price" else 0.72
            return Image.blend(photo, veil, alpha), True
        except (OSError, ValueError):
            pass
    if template == "price":
        return _vgrad(size, NAVY, (11, 74, 84)), False
    if template == "spec":
        return Image.new("RGB", size, WHITE), False
    return Image.new("RGB", size, PAPER), False


def _clean_facts(facts: list[str] | None, limit: int = 3) -> list[str]:
    if not facts:
        return []
    out: list[str] = []
    for raw in facts:
        text = re.sub(r"\s+", "", str(raw)).strip("，,。;；")
        if not text:
            continue
        if len(text) > 16:
            text = text[:15] + "…"
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _footer(draw: ImageDraw.ImageDraw, size: tuple[int, int], brand: str, footnote: str) -> None:
    w, h = size
    band_h = max(52, int(h * 0.062))
    draw.rectangle([0, h - band_h, w, h], fill=NAVY_DEEP)
    draw.rectangle([0, h - band_h, w, h - band_h + 4], fill=GOLD)
    pad = int(w * 0.075)
    f_brand = _font(max(18, int(band_h * 0.36)))
    f_note = _font(max(14, int(band_h * 0.28)))
    text_y = h - band_h / 2
    draw.text((pad, text_y), brand, font=f_brand, fill=GOLD_LIGHT, anchor="lm")
    if footnote:
        note = footnote if len(footnote) <= 26 else footnote[:25] + "…"
        draw.text((w - pad, text_y), note, font=f_note, fill=(226, 236, 243), anchor="rm")


def _decor(canvas: Image.Image, template: str) -> Image.Image:
    """程序化装饰层：纯色底时避免大片空白，不引入任何可误读的信息图形。"""
    w, h = canvas.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    cx, cy, r = int(w * 0.96), int(h * 0.62), int(w * 0.54)
    fill_tint = (246, 213, 139, 24) if template == "price" else (15, 118, 110, 16)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill_tint)
    ring = int(r * 0.74)
    draw.ellipse(
        [cx - ring, cy - ring, cx + ring, cy + ring],
        outline=(214, 158, 46, 54),
        width=max(3, int(w * 0.0035)),
    )
    draw.polygon(
        [(0, int(h * 0.26)), (int(w * 0.30), 0), (int(w * 0.42), 0), (0, int(h * 0.38))],
        fill=(214, 158, 46, 14),
    )
    return Image.alpha_composite(canvas.convert("RGBA"), layer).convert("RGB")


def _draw_portrait(
    canvas: Image.Image,
    *,
    product: str,
    copy: str,
    facts: list[str],
    template: str,
    price: str,
    brand: str,
    footnote: str,
) -> dict:
    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    pad = int(w * 0.082)
    inner_w = w - pad * 2
    ink = WHITE if template == "price" else INK
    sub = (214, 228, 238) if template == "price" else (108, 126, 140)

    draw.rectangle([0, 0, w, max(6, int(h * 0.008))], fill=GOLD)

    y = int(h * 0.072)
    f_kicker = _font(max(16, int(w * 0.022)))
    draw.text((pad, y), "GOOD PRODUCTS · SHANDONG", font=f_kicker, fill=GOLD if template != "price" else GOLD_LIGHT)
    y += int(w * 0.055)

    # 产品名：按宽度自适应，最多两行
    size = int(w * 0.088)
    while size > int(w * 0.05):
        font = _font(size)
        if font.getlength(product) <= inner_w:
            break
        size -= 3
    name_font = _font(size)
    name_lines = _wrap(name_font, product, inner_w)[:2]
    for line in name_lines:
        draw.text((pad, y), line, font=name_font, fill=ink)
        y += int(size * 1.28)
    y += int(h * 0.012)

    draw.rectangle([pad, y, pad + int(w * 0.11), y + max(4, int(h * 0.004))], fill=GOLD)
    y += int(h * 0.032)

    # 价格位
    if template == "price" and price:
        f_cur = _font(max(24, int(w * 0.034)))
        f_num = _font(max(56, int(w * 0.104)))
        draw.text((pad, y), "到手价", font=f_cur, fill=GOLD_LIGHT)
        y += int(w * 0.052)
        draw.text((pad, y), f"{price}", font=f_num, fill=GOLD_LIGHT)
        y += int(w * 0.135) + max(24, int(h * 0.028))

    footer_h = max(52, int(h * 0.062))
    f_fact = _font(max(19, int(w * 0.025)))
    fact_step = int(f_fact.size * 1.62)
    grid = bool(facts) and h / w >= 1.4
    cell_w = (inner_w - int(w * 0.016)) // 2
    cell_h = int(w * 0.16)
    if grid:
        rows = (len(facts) + 1) // 2
        facts_h = rows * cell_h + (rows - 1) * int(h * 0.012)
    else:
        facts_h = len(facts) * fact_step
    body_top = y
    bottom_limit = h - footer_h - int(h * 0.032)
    fact_gap = int(h * 0.026) if facts else 0
    avail = max(80, bottom_limit - body_top - (facts_h + fact_gap if facts else 0))
    aspect = h / w
    size_cap = int(w * (0.058 if aspect <= 1.15 else 0.066 if aspect <= 1.45 else 0.074))
    body_font, body_lines, body_size, truncated = _fit_text(
        copy,
        inner_w,
        avail,
        start=max(30, size_cap),
        floor=max(18, int(w * 0.026)),
        fill=0.9,
    )
    line_h = int(body_size * 1.62)
    text_h = len(body_lines) * line_h
    # 正文与事实条作为一个整体居中，避免上重下轻
    if facts:
        slack = avail - text_h
        y = body_top + max(0, int(slack * 0.5))
    else:
        y = body_top + max(0, int((avail - text_h) * 0.4))
    for line in body_lines:
        draw.text((pad, y), line, font=body_font, fill=ink)
        y += line_h

    if facts:
        fy = y + fact_gap
        if grid:
            last_odd = len(facts) % 2 == 1
            for index, item in enumerate(facts):
                row, col = divmod(index, 2)
                span = inner_w if (last_odd and index == len(facts) - 1) else cell_w
                x = pad + col * (cell_w + int(w * 0.016))
                yy = fy + row * (cell_h + int(h * 0.012))
                draw.rounded_rectangle(
                    [x, yy, x + span, yy + cell_h],
                    radius=max(10, int(w * 0.014)),
                    outline=(196, 210, 222) if template != "price" else (58, 96, 120),
                    width=max(2, int(w * 0.0025)),
                )
                draw.text(
                    (x + int(w * 0.032), yy + cell_h // 2),
                    item,
                    font=f_fact,
                    fill=(238, 244, 248) if template == "price" else NAVY,
                    anchor="lm",
                )
        else:
            for item in facts:
                if fy + fact_step > h - footer_h - int(h * 0.008):
                    break
                draw.ellipse(
                    [pad, fy + f_fact.size * 0.46, pad + f_fact.size * 0.3, fy + f_fact.size * 0.76],
                    fill=GOLD,
                )
                draw.text(
                    (pad + f_fact.size * 0.66, fy),
                    item,
                    font=f_fact,
                    fill=(238, 244, 248) if template == "price" else NAVY,
                )
                fy += fact_step

    _footer(draw, (w, h), brand, footnote)
    return {"lines": len(body_lines), "truncated": truncated, "body_size": body_size}


def _draw_landscape(
    canvas: Image.Image,
    *,
    product: str,
    copy: str,
    facts: list[str],
    template: str,
    price: str,
    brand: str,
    footnote: str,
) -> dict:
    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    pad = int(w * 0.052)
    inner_w = int(w * 0.56)
    ink = WHITE if template == "price" else INK

    draw.rectangle([0, 0, w, 5], fill=GOLD)
    y = int(h * 0.10)
    draw.text((pad, y), "GOOD PRODUCTS · SHANDONG", font=_font(max(11, int(w * 0.013))), fill=GOLD)
    y += int(h * 0.15)

    size = max(26, int(w * 0.045))
    while size > 18 and _font(size).getlength(product) > inner_w:
        size -= 2
    name_font = _font(size)
    draw.text((pad, y), product, font=name_font, fill=ink)
    y += int(size * 1.4)

    draw.rectangle([pad, y, pad + int(w * 0.06), y + 3], fill=GOLD)
    y += int(h * 0.09)

    footer_h = 0
    body_font, body_lines, body_size, truncated = _fit_text(
        copy,
        inner_w,
        h - y - int(h * 0.07),
        start=max(15, int(w * 0.017)),
        floor=12,
        line_ratio=1.5,
    )
    for line in body_lines:
        draw.text((pad, y), line, font=body_font, fill=ink)
        y += int(body_size * 1.5)

    # 右侧竖版信息块
    box_x = int(w * 0.66)
    box_w = w - box_x - pad
    box_y = int(h * 0.16)
    draw.rectangle([box_x, box_y, box_x + box_w, h - int(h * 0.12)], fill=NAVY)
    draw.rectangle([box_x, box_y, box_x + box_w, box_y + 4], fill=GOLD)
    ty = box_y + int(h * 0.06)
    for item in (facts or [])[:3]:
        draw.text((box_x + int(box_w * 0.12), ty), item, font=_font(max(12, int(w * 0.015))), fill=(236, 244, 250))
        ty += int(h * 0.16)
    if price:
        draw.text((box_x + int(box_w * 0.12), ty), f"{price}", font=_font(max(18, int(w * 0.028))), fill=GOLD_LIGHT)

    draw.text((pad, h - int(h * 0.09)), f"{brand} · {footnote}", font=_font(max(10, int(w * 0.012))), fill=(120, 136, 150))
    return {"lines": len(body_lines), "truncated": truncated, "body_size": body_size}


def build_poster(
    product: str,
    copy: str,
    platform: str,
    *,
    facts: list[str] | None = None,
    template: str = "origin",
    price: str = "",
    brand: str = BRAND,
    footnote: str = DISCLAIMER,
    background: bytes | None = None,
) -> dict:
    """生成单张广告图，返回 PNG 字节与排版元信息。"""
    product = (product or "").strip() or "好品山东"
    copy = (copy or "").strip() or "暂无文案"
    platform = platform if platform in SIZES else "xiaohongshu"
    template = template if template in TEMPLATES else "origin"
    price = (price or "").strip()
    warning = ""

    if template == "price" and not price:
        template = "origin"
        warning = "未填写到手价，已退回「产地纪实」版式，避免出现无依据的价格暗示。"

    size = SIZES[platform]
    canvas, used_photo = _background(size, template, background)
    draw_kwargs = {
        "product": product,
        "copy": copy,
        "facts": _clean_facts(facts),
        "template": template,
        "price": price,
        "brand": brand,
        "footnote": footnote,
    }
    ratio = size[0] / size[1]
    if ratio > 1.6:
        meta = _draw_landscape(canvas, **draw_kwargs)
    else:
        if not used_photo:
            canvas = _decor(canvas, template)
        meta = _draw_portrait(canvas, **draw_kwargs)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    png = buf.getvalue()
    key = hashlib.md5(
        f"{product}|{copy}|{platform}|{template}|{price}|{used_photo}|{brand}".encode("utf-8")
    ).hexdigest()[:12]
    return {
        "png": png,
        "size": size,
        "platform": platform,
        "template": template,
        "key": key,
        "chars": len(copy),
        "truncated": meta["truncated"],
        "body_size": meta["body_size"],
        "used_photo_bg": used_photo,
        "warning": warning,
    }


def build_zip(posters: list[dict], prefix: str = "haopin") -> bytes:
    """把多张图打包成 zip，供批量下载。"""
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in posters:
            name = f"{prefix}_{item['platform']}_{item['template']}_{item['key']}.png"
            zf.writestr(name, item["png"])
    return buf.getvalue()
