"""跨页公共分区：页眉（含页指示）与页脚一言。"""

from __future__ import annotations

from datetime import date as date_cls

from PIL import Image, ImageDraw

from server.datefmt import header_date_text
from server.locale import badge_en, is_en, page_label, weekday_en, zodiac_en
from server.render import style
from server.render.pages.warning import LEVEL_EN, LEVEL_ZH, LEVEL_ZH_LABEL
from server.render.regions import PAGES, Rect
from server.units import fmt_temp_delta

PAGE_LABELS = {"today": "今日", "week": "一周", "month": "月历", "detail": "详情", "almanac": "黄历"}


def _font(sx: float, base: int, font_path: str):
    return style.get_font(max(15, round(base * sx)), font_path)


def header_warning_note(payload: dict, english: bool) -> str:
    """最高级预警短备注（取列表首条合法项）；无生效预警返回空串。

    级别词：标题/页眉用色名「蓝色/黄色/橙色/红色」（如「大风橙色预警」），
    与 PRD R4.4 / api §4.5 / interaction §8.3 一致；积木徽标仍用单字（warning.py）。
    """
    for item in payload.get("weather_warning") or []:
        if isinstance(item, dict) and item.get("level") in LEVEL_ZH:
            level = item["level"]
            if english:
                return f"{LEVEL_EN[level]} warning"
            wtype = str(item.get("type") or "").strip()
            return f"{wtype}{LEVEL_ZH_LABEL[level]}预警" if wtype else f"气象{LEVEL_ZH_LABEL[level]}预警"
    return ""


def header_notes_line(weekday_line: str, notes: list[str], warning_note: str, draw, font, room: int | None) -> str:
    """拼备注行：有预警时 [预警备注] + 原备注池首条（总 2 条）；超宽时只截断预警备注加「…」。

    无预警时维持原 notes[:2] 逻辑，输出与旧版逐字节一致。
    """
    if not notes and not warning_note:
        return weekday_line
    if not warning_note:
        return weekday_line + " · " + " · ".join(notes[:2])
    rest = notes[:1]
    if room is None:
        return weekday_line + " · " + " · ".join([warning_note] + rest)
    if style.tracked_width(draw, weekday_line + " · " + " · ".join([warning_note] + rest), font) <= room:
        return weekday_line + " · " + " · ".join([warning_note] + rest)
    truncated = warning_note
    while len(truncated) > 1 and style.tracked_width(
        draw, weekday_line + " · " + " · ".join([truncated + "…"] + rest), font
    ) > room:
        truncated = truncated[:-1]
    return weekday_line + " · " + " · ".join([truncated + "…"] + rest)


def render_header(payload: dict, rect: Rect, font_path: str, page: str, options: dict | None = None) -> Image.Image:
    opts = options or {}
    show_tabs = opts.get("show_tabs", True)
    show_lunar = opts.get("show_lunar", True)
    show_notes = opts.get("show_notes", True)
    img = Image.new("L", (rect.w, rect.h), style.PAPER)
    draw = ImageDraw.Draw(img)
    sx = rect.w / 646

    date = payload["date"]
    holiday = payload.get("holiday")

    style.hairline(draw, 0, 2, rect.w)
    style.hairline(draw, 0, rect.h - 3, rect.w)

    f_big = _font(sx, 30, font_path)
    f_small = _font(sx, 20, font_path)
    f_page = _font(sx, 20, font_path)

    # 左：大字日期（上）+ 星期/节日/班休（下）。78px 页眉要容纳两行，
    # 基线必须留出 descender：小字行底 ≤70（底线在 75），否则压线
    english = is_en(payload)
    day = date_cls.fromisoformat(date["iso"])
    big_date = header_date_text(str(opts.get("date_format") or "cn"), day, english, str(opts.get("date_template") or ""))
    if english:
        weekday_line = weekday_en(day.weekday())
    else:
        weekday_line = f"星期{date['weekday']}"
    notes = list(date.get("festivals") or [])
    if holiday:
        if english:
            notes.append(f"{holiday['name']} {badge_en(holiday['note'])}")
        else:
            notes.append(f"{holiday['name']}{holiday['note']}")
    # 天气突变提醒（较昨日降温 / 降水概率），与节日共用备注行并受 show_notes 开关控制
    warning_note = ""
    if show_notes:
        for alert in payload.get("weather_alerts") or []:
            if not isinstance(alert, dict):
                continue
            if alert.get("kind") == "cool" and alert.get("drop") is not None:
                drop = fmt_temp_delta(alert["drop"], payload)
                notes.append(f"较昨日降 {drop}" if not english else f"Down {drop}")
            elif alert.get("kind") == "rain" and alert.get("prob") is not None:
                notes.append(f"降水 {alert['prob']:.0f}%" if not english else f"Rain {alert['prob']:.0f}%")
        # 天气预警置顶：取最高级（列表已排序，首条合法项）
        warning_note = header_warning_note(payload, english)

    # 右：页指示（最上）+ 农历干支（其下）。顺序与已启用页一致，默认五页时与原先相同。
    order = payload.get("pages")
    if not isinstance(order, list):
        order = list(PAGES)
    else:
        order = [p for p in order if p in PAGE_LABELS]
        if not order:
            order = list(PAGES)
    dot_r = 4
    dot_gap = int(46 * sx)
    labels = {p: page_label(p, payload) for p in order}
    labels_w = sum(style.tracked_width(draw, labels[p], f_page, 2) + dot_gap for p in order) if show_tabs else 0
    x = rect.w - labels_w

    if show_notes and (notes or warning_note):
        # 预警占 1 条，原备注池只留首条（节日优先，其次班休，再次突变提醒）
        room_notes = (x if show_tabs else rect.w) - 12
        weekday_line = header_notes_line(weekday_line, notes, warning_note, draw, f_small, room_notes)

    # 日期过长（自定义模板/完整年月日）时在页签左侧可用宽度内逐级缩字，下限 20px；
    # 下限仍放不下则截断加省略号，保证不压到页签
    room = (x if show_tabs else rect.w) - 12
    size = 30
    while size > 20 and style.text_size(draw, big_date, f_big)[0] > room:
        size -= 2
        f_big = _font(sx, size, font_path)
    if style.text_size(draw, big_date, f_big)[0] > room:
        while len(big_date) > 1 and style.text_size(draw, big_date + "…", f_big)[0] > room:
            big_date = big_date[:-1]
        big_date += "…"
    draw.text((2, 4), big_date, fill=style.INK, font=f_big)
    draw.text((4, 42), weekday_line, fill=style.INK, font=f_small)

    if show_tabs:
        for p in order:
            cx = x + dot_r
            cy = 14 + dot_r
            if p == page:
                draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=style.INK)
            else:
                draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), outline=style.RULE, width=1)
            style.draw_text(draw, (cx + dot_r + 4, 10), labels[p], f_page, style.MID if p != page else style.INK, tracking=2)
            x += style.tracked_width(draw, labels[p], f_page, 2) + dot_gap

    if show_lunar:
        if english:
            lunar_line = f"{date['lunar']} · {date['ganzhi_year']} {zodiac_en(date['zodiac'])}"
        else:
            lunar_line = f"{date['lunar']} · {date['ganzhi_year']}{date['zodiac']}年"
        style.draw_text_right(draw, rect.w, 46, lunar_line, f_small, style.MID)
    return img


def render_blank(payload: dict, rect: Rect, font_path: str) -> Image.Image:
    """纯白底分区：进今日页时先铺在时钟区，盖掉上一页残留（字形只盖数字格，
    缝隙会漏旧内容）。"""
    return Image.new("L", (rect.w, rect.h), style.PAPER)


QUOTE_SIZE_START = {"lg": 32, "md": 27, "sm": 22}


def render_quote(payload: dict, rect: Rect, font_path: str, options: dict | None = None) -> Image.Image:
    img = Image.new("L", (rect.w, rect.h), style.PAPER)
    draw = ImageDraw.Draw(img)
    sx = rect.w / 646

    quote = payload["quote"]
    text = f"「{quote['text']}」"
    if quote.get("from"):
        text += f" ——{quote['from']}"

    # 长句自适应：字号从基准向下收缩直至放得下；下限按档位取 60%，避免长句把各档位收敛成同一字号
    start = QUOTE_SIZE_START.get(str((options or {}).get("size") or "md"), 27)
    size = start
    floor = max(15, round(start * 0.6))
    f_quote = _font(sx, size, font_path)
    while size > floor and style.tracked_width(draw, text, f_quote) > rect.w - 12:
        size -= 2
        f_quote = _font(sx, size, font_path)

    style.draw_text_center(
        draw, rect.w // 2, (rect.h - style.text_size(draw, text, f_quote)[1]) // 2, text, f_quote, style.MID
    )
    return img
