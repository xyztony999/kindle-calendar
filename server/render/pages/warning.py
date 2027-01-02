"""天气预警系统积木：级别徽标 + 类型/标题 + 时效（空态/溢出）。"""

from __future__ import annotations

from datetime import datetime

from PIL import Image, ImageDraw

from server.locale import is_en
from server.render import style as style
from server.render.regions import Rect

LEVEL_ZH = {"blue": "蓝", "yellow": "黄", "orange": "橙", "red": "红"}  # 积木徽标单字
LEVEL_ZH_LABEL = {"blue": "蓝色", "yellow": "黄色", "orange": "橙色", "red": "红色"}  # 标题/页眉色名
LEVEL_EN = {"blue": "Blue", "yellow": "Yellow", "orange": "Orange", "red": "Red"}
_FILLED_LEVELS = {"orange", "red"}


def _font(sx: float, base: int, font_path: str):
    return style.get_font(max(11, round(base * sx)), font_path)


def _bbox(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int, int, int]:
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    return left, top, right - left, bottom - top


def _draw_line(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, font, fill: int) -> None:
    """按字形包围盒对齐绘制（x/y 为字形盒左上角）。"""
    left, top, _w, _h = _bbox(draw, text, font)
    draw.text((x - left, y - top), text, font=font, fill=fill)


def _draw_centered(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], text: str, font, fill: int) -> None:
    x0, y0, x1, y1 = box
    left, top, w, h = _bbox(draw, text, font)
    draw.text(((x0 + x1 - w) // 2 - left, (y0 + y1 - h) // 2 - top), text, font=font, fill=fill)


def _fit_line(draw, text: str, font_path: str, sx: float, base: int, floor: int, width: int):
    """单行自适应：先缩字至下限，仍超宽时尾部截断加「…」。返回 (font, text)。"""
    size = max(1, round(base * sx))
    minimum = max(1, round(floor * sx))
    font = style.get_font(size, font_path)
    while size > minimum and style.tracked_width(draw, text, font) > width:
        size = max(minimum, size - 2)
        font = style.get_font(size, font_path)
    if style.tracked_width(draw, text, font) > width and text:
        out = text
        while out and style.tracked_width(draw, out + "…", font) > width:
            out = out[:-1]
        text = (out + "…") if out else ""
    return font, text


def _payload_year(payload: dict) -> int | None:
    date = payload.get("date") if isinstance(payload, dict) else None
    iso = str(date.get("iso") or "") if isinstance(date, dict) else ""
    if len(iso) >= 4 and iso[:4].isdigit():
        return int(iso[:4])
    clock = payload.get("clock") if isinstance(payload, dict) else None
    clock_iso = str(clock.get("iso") or "") if isinstance(clock, dict) else ""
    if len(clock_iso) >= 4 and clock_iso[:4].isdigit():
        return int(clock_iso[:4])
    return None


def _fmt_time(iso: str, current_year: int | None) -> str | None:
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    if current_year is not None and dt.year != current_year:
        return dt.strftime("%Y-%m-%d %H:%M")
    return dt.strftime("%m-%d %H:%M")


def _title_line(item: dict) -> str:
    """首行文案：类型 + 标题；标题已以类型开头或其一为空时不重复。"""
    wtype = str(item.get("type") or "").strip()
    title = str(item.get("title") or "").strip()
    if wtype and title and not title.startswith(wtype):
        return f"{wtype} · {title}"
    return title or wtype


def _time_line(item: dict, english: bool, current_year: int | None) -> str:
    end_at = item.get("end_at")
    if isinstance(end_at, str) and end_at:
        formatted = _fmt_time(end_at, current_year)
        if formatted:
            return ("Until " if english else "至 ") + formatted
    start_at = item.get("start_at")
    if isinstance(start_at, str) and start_at:
        formatted = _fmt_time(start_at, current_year)
        if formatted:
            return ("From " if english else "") + formatted + ("" if english else " 起")
    return ""


def render_warning(payload: dict, rect: Rect, font_path: str) -> Image.Image:
    img = Image.new("L", (rect.w, rect.h), style.PAPER)
    draw = ImageDraw.Draw(img)
    sx = rect.w / 646
    english = is_en(payload)
    raw_items = payload.get("weather_warning") if isinstance(payload, dict) else None
    items = [x for x in (raw_items or []) if isinstance(x, dict) and x.get("level") in LEVEL_ZH]
    if not items:
        font = _font(sx, 24, font_path)
        _draw_centered(draw, (0, 0, rect.w, rect.h), "No active alerts" if english else "暂无生效预警", font, style.MID)
        return img

    rows = min(2, len(items))
    row_h = rect.h // rows
    current_year = _payload_year(payload)
    badge_size = max(8, int(52 * sx))
    badge_x = int(6 * sx)
    x0 = int(64 * sx) + 8
    avail = max(1, rect.w - x0 - 8)
    extra = len(items) - 2

    for index in range(rows):
        item = items[index]
        y0 = index * row_h
        ymid = y0 + row_h // 2
        level = item["level"]
        # 级别徽标：橙/红实心底反白字，蓝/黄描边字（灰阶可辨）
        box = (badge_x, ymid - badge_size // 2, badge_x + badge_size, ymid - badge_size // 2 + badge_size)
        filled = level in _FILLED_LEVELS
        if filled:
            draw.rectangle(box, fill=style.INK)
            badge_fill = style.PAPER
        else:
            draw.rectangle(box, outline=style.INK, width=max(1, int(2 * sx)))
            badge_fill = style.INK
        pad = max(2, int(6 * sx))
        if english:
            bfont, btext = _fit_line(draw, LEVEL_EN[level], font_path, sx, 15, 11, badge_size - pad)
        else:
            bfont, btext = _fit_line(draw, LEVEL_ZH[level], font_path, sx, 26, 15, badge_size - pad)
        _draw_centered(draw, box, btext, bfont, badge_fill)

        # 首行：类型 + 标题（type 未出现在 title 开头时才拼）
        first_text = _title_line(item)
        f_title, first_text = _fit_line(draw, first_text, font_path, sx, 26, 17, avail)
        time_text = _time_line(item, english, current_year)
        if time_text:
            f_time, time_text = _fit_line(draw, time_text, font_path, sx, 20, 15, avail)
            _l1, _t1, _w1, h1 = _bbox(draw, first_text, f_title)
            _l2, _t2, _w2, h2 = _bbox(draw, time_text, f_time)
            gap = max(2, int(4 * sx))
            top = ymid - (h1 + gap + h2) // 2
            _draw_line(draw, x0, top, first_text, f_title, style.INK)
            _draw_line(draw, x0, top + h1 + gap, time_text, f_time, style.MID)
        else:
            _l1, _t1, _w1, h1 = _bbox(draw, first_text, f_title)
            _draw_line(draw, x0, ymid - h1 // 2, first_text, f_title, style.INK)
        if index < rows - 1:
            style.hairline(draw, 10, (index + 1) * row_h, rect.w - 10, style.RULE)

    if extra > 0:
        overflow = f"+{extra} more" if english else f"另 {extra} 条"
        f_extra, overflow = _fit_line(draw, overflow, font_path, sx, 16, 11, avail)
        _l, _t, ew, eh = _bbox(draw, overflow, f_extra)
        bottom_pad = max(2, int(4 * sx))
        _draw_line(draw, rect.w - 8 - ew, rows * row_h - eh - bottom_pad, overflow, f_extra, style.MID)
    return img
