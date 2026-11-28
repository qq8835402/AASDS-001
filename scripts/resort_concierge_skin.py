#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 resort_concierge_editorial single-file offline HTML skin renderer.

CLI:
    python scripts/resort_concierge_skin.py --input <json_path> --output <html_path>
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


SKIN_ID = "resort_concierge_editorial"
EMPTY_LITERAL = "原文未标注"
UNLABELED = "未标注"
SOURCE_MISSING = "信源缺失"
AI_WATERMARK = "AI 视觉概念图 · 仅供参考"
UNNAMED_PUBLICATION = "未命名出版物"
UNNAMED_EVENT = "未命名盛事"
DISTRICT_UNLABELED = "空间未标注"
SEASON_UNLABELED = "季节未标注"
DATA_ERROR = "数据无法读取"
OFFLINE_NOTE = "本页为离线导览，无需联网即可阅读。"
GOTO_TIMELINE = "查看日程"
LOCATE_TODAY = "定位到今天"
THEME_DAY = "日间"
THEME_NIGHT = "夜间"
ARIA_THEME = "切换昼夜主题"
ARIA_TIMELINE = "礼宾日程时间轴"
ARIA_DISTRICTS = "空间分区"
ARIA_EVENTS = "全部盛事"
ARIA_AI_PENDING = "AI 视觉概念图待补"
ARIA_NO_MEDIA = "暂无配图"
SKIP_LINK = "跳到日程"
PREV_LABEL = "上一条"
NEXT_LABEL = "下一条"
CLOSE_LABEL = "关闭"
OPEN_LABEL = "展开"
MISSING_ITEMS = "缺项：跳过无 event_id 的事件 %s 条。"

HEX_COLOR_RE = re.compile(
    r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$"
)
RGB_COLOR_RE = re.compile(
    r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})"
    r"(?:\s*,\s*(0|0?\.\d+|1(?:\.0)?))?\s*\)$",
    re.I,
)

REQUIRED_ROOT_KEYS = ("publication_meta", "sources", "events")

CN_INT = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


def esc(value: Any) -> str:
    """HTML-escape interpolated text and attribute values."""
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    return (not text) or text == EMPTY_LITERAL


def raw_text(value: Any) -> Optional[str]:
    if is_empty_value(value):
        return None
    return str(value).strip()


def as_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return None


def safe_image_src(value: Any) -> Optional[str]:
    if is_empty_value(value):
        return None
    src = str(value).strip()
    lowered = src.lower()
    if lowered.startswith("data:image/"):
        return src
    if "://" in src or lowered.startswith("//") or lowered.startswith("javascript:"):
        return None
    if lowered.startswith("data:"):
        return None
    if src.startswith("/"):
        return None
    return src


def safe_href(value: Any) -> Optional[str]:
    if is_empty_value(value):
        return None
    url = str(value).strip()
    lowered = url.lower()
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return url
    return None


def valid_accent(value: Any) -> Optional[str]:
    if is_empty_value(value):
        return None
    color = str(value).strip()
    if HEX_COLOR_RE.match(color):
        return color
    match = RGB_COLOR_RE.match(color)
    if match:
        nums = [int(match.group(i)) for i in (1, 2, 3)]
        if all(0 <= n <= 255 for n in nums):
            return color
    return None


def media_kind(event: Mapping[str, Any]) -> str:
    """Return ai_visual, photo, or media-none per contract section 6.4."""
    ai_flag = as_bool(event.get("ai_visual"))
    status = event.get("media_status")
    if status is not None and not isinstance(status, bool):
        status_text = str(status).strip()
    else:
        status_text = status
    if ai_flag is True or status_text == "ai_visual_pending":
        return "ai_visual"
    src = safe_image_src(event.get("image"))
    if src and (
        ai_flag is False
        or status_text == "real_photo"
        or (ai_flag is None and status is None)
    ):
        return "photo"
    return "media-none"


def event_title(event: Mapping[str, Any]) -> str:
    title = raw_text(event.get("title"))
    if title:
        return title
    eid = raw_text(event.get("event_id"))
    return eid if eid else UNNAMED_EVENT


def publication_title(meta: Mapping[str, Any]) -> str:
    title = raw_text(meta.get("title"))
    return title if title else UNNAMED_PUBLICATION


def district_name(event: Mapping[str, Any]) -> str:
    name = raw_text(event.get("district"))
    return name if name else DISTRICT_UNLABELED


def season_name(event: Mapping[str, Any]) -> str:
    name = raw_text(event.get("season"))
    return name if name else SEASON_UNLABELED


def lookup_source(
    sources_by_id: Mapping[str, Mapping[str, Any]], event: Mapping[str, Any]
) -> Optional[Mapping[str, Any]]:
    ref = event.get("source_ref")
    if is_empty_value(ref):
        return None
    return sources_by_id.get(str(ref).strip())


def embed_json(data: Any) -> str:
    """Serialize JSON for a script tag; neutralize </script> breakout."""
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    payload = payload.replace("<", "\\u003c")
    payload = payload.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return payload


def validate_data(data: Any) -> dict:
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    for key in REQUIRED_ROOT_KEYS:
        if key not in data:
            raise ValueError("missing required key: %s" % key)
    meta = data["publication_meta"]
    if not isinstance(meta, dict):
        raise ValueError("publication_meta must be an object")
    if not isinstance(data["sources"], list):
        raise ValueError("sources must be an array")
    if not isinstance(data["events"], list):
        raise ValueError("events must be an array")
    return data


def index_sources(sources: Sequence[Any]) -> dict:
    by_id = {}
    usable = []
    for item in sources:
        if not isinstance(item, dict):
            continue
        sid = raw_text(item.get("source_id"))
        if not sid:
            continue
        if sid not in by_id:
            by_id[sid] = item
            usable.append(item)
    return {"by_id": by_id, "usable": usable}


def usable_events(events: Sequence[Any]) -> tuple[list, int]:
    kept = []
    skipped = 0
    for item in events:
        if not isinstance(item, dict):
            skipped += 1
            continue
        if is_empty_value(item.get("event_id")):
            skipped += 1
            continue
        kept.append(item)
    return kept, skipped


def _parse_int_token(token: str) -> Optional[int]:
    text = token.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if text in CN_INT:
        return CN_INT[text]
    if text.startswith("十"):
        rest = text[1:]
        return 10 + (CN_INT.get(rest, 0) if rest else 0)
    if "十" in text:
        left, right = text.split("十", 1)
        tens = CN_INT.get(left, 0)
        if not tens:
            return None
        return tens * 10 + (CN_INT.get(right, 0) if right else 0)
    return None


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def parse_date_range(value: Any) -> Optional[tuple[str, str]]:
    """Parse a date_range into inclusive ISO start/end, or None if unreadable."""
    text = raw_text(value)
    if not text:
        return None
    cleaned = re.sub(
        r"[（(][^）)]*\d{1,2}\s*[:：]\s*\d{2}[^）)]*[）)]",
        " ",
        text,
    )
    found: list[date] = []

    def add(year: Any, month: Any, day: Any) -> None:
        parsed = _safe_date(int(year), int(month), int(day))
        if parsed and parsed not in found:
            found.append(parsed)

    working = cleaned
    for match in re.finditer(
        r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", working
    ):
        add(match.group(1), match.group(2), match.group(3))
    working = re.sub(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", " ", working)
    for match in re.finditer(r"(\d{4})-(\d{1,2})-(\d{1,2})", working):
        add(match.group(1), match.group(2), match.group(3))
    working = re.sub(r"(\d{4})-(\d{1,2})-(\d{1,2})", " ", working)

    if found:
        year = found[0].year
        month = found[0].month
        for match in re.finditer(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", working):
            add(year, match.group(1), match.group(2))
        working = re.sub(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", " ", working)
        for match in re.finditer(r"(?:、|及|/)\s*(\d{1,2})\s*日?", working):
            day = int(match.group(1))
            if 1 <= day <= 31:
                add(year, month, day)

    if not found:
        return None
    start = min(found)
    end = max(found)
    dur_match = re.search(r"为期\s*([0-9]+|[一二三四五六七八九十两]+)\s*[日天]", cleaned)
    if dur_match and start == end:
        days = _parse_int_token(dur_match.group(1))
        if days and days > 0:
            end = start + timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


def accent_style(event: Mapping[str, Any]) -> str:
    color = valid_accent(event.get("accent"))
    if not color:
        return ""
    return ' style="--event-accent: %s"' % esc(color)


def svg_icon(path: str) -> str:
    return (
        '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
        "%s</svg>" % path
    )


ICON_SUN = svg_icon(
    '<circle cx="12" cy="12" r="3.5"/>'
    '<path d="M12 2.5v2.2M12 19.3V21.5M3.8 3.8l1.6 1.6M18.6 18.6l1.6 1.6'
    "M2.5 12h2.2M19.3 12h2.2M3.8 20.2l1.6-1.6M18.6 5.4l1.6-1.6\"/>"
)
ICON_MOON = svg_icon(
    '<path d="M16.4 13.8A6.4 6.4 0 0 1 10.2 4.8 7 7 0 1 0 19.2 13.8a6.2 6.2 0 0 1-2.8 0z"/>'
)
ICON_PREV = svg_icon('<path d="M15 5 8 12l7 7"/>')
ICON_NEXT = svg_icon('<path d="M9 5l7 7-7 7"/>')
ICON_CLOSE = svg_icon('<path d="M6 6l12 12M18 6 6 18"/>')
ICON_MARK = svg_icon('<circle cx="12" cy="12" r="7"/><path d="M12 8v5M12 16.2v.4"/>')
ICON_ARROW = svg_icon('<path d="M5 12h14M13 6l6 6-6 6"/>')

THEME_BOOT = r"""
(function(){
  var KEY = "aasds.resort_concierge_editorial.theme";
  var stored = null;
  try { stored = localStorage.getItem(KEY); } catch (e) {}
  var theme;
  if (stored === "day" || stored === "night") theme = stored;
  else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) theme = "night";
  else theme = "day";
  document.documentElement.setAttribute("data-theme", theme);
})();
"""

CSS = r"""
/* resort_concierge_editorial — inlined skin styles */
:root {
  --font-sans: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei",
    "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
    "WenQuanYi Micro Hei", sans-serif;
  --font-serif: "Songti SC", "STSong", "Noto Serif CJK SC", "Noto Serif SC",
    "Source Han Serif SC", "SimSun", "Times New Roman", serif;
  --font-mono: ui-monospace, "SF Mono", "Cascadia Mono", "Sarasa Mono SC",
    "Noto Sans Mono", "Microsoft YaHei", Consolas, monospace;
  --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
  --duration-theme: 320ms;
  --duration-panel: 360ms;
  --duration-move: 280ms;
  --page-max: 1280px;
}

:root,
[data-theme="day"] {
  --bg: #f3eee6;
  --bg-elev: #fbf7f1;
  --bg-mute: #e7dfd2;
  --ink: #2b261f;
  --ink-muted: #6a6157;
  --ink-faint: #8a8176;
  --line: rgba(91, 70, 42, 0.18);
  --line-strong: rgba(91, 70, 42, 0.36);
  --gold: #a6844a;
  --gold-soft: #c4a574;
  --sand: #d9cbb6;
  --sea: #3e5a63;
  --sea-mist: #8aa0a6;
  --accent-fallback: #a6844a;
  --overlay: rgba(22, 18, 14, 0.46);
  --focus: #8a6a32;
  --badge-ai-bg: rgba(22, 18, 14, 0.62);
  --badge-ai-fg: #f6f0e6;
  --badge-ai-border: rgba(246, 240, 230, 0.35);
  --img-filter: none;
  --shadow-overlay: 0 24px 64px rgba(43, 38, 31, 0.18);
}

[data-theme="night"] {
  --bg: #0e1518;
  --bg-elev: #172024;
  --bg-mute: #121a1e;
  --ink: #e8e0d4;
  --ink-muted: #a89f93;
  --ink-faint: #7d766c;
  --line: rgba(201, 166, 107, 0.22);
  --line-strong: rgba(201, 166, 107, 0.42);
  --gold: #c9a66b;
  --gold-soft: #e0c58a;
  --sand: #3a342c;
  --sea: #1a3a44;
  --sea-mist: #4e7a86;
  --accent-fallback: #c9a66b;
  --overlay: rgba(6, 10, 12, 0.72);
  --focus: #e0c58a;
  --badge-ai-bg: rgba(10, 12, 14, 0.72);
  --badge-ai-fg: #f3ece0;
  --badge-ai-border: rgba(243, 236, 224, 0.38);
  --img-filter: brightness(0.86) saturate(0.92);
  --shadow-overlay: 0 28px 72px rgba(0, 0, 0, 0.48);
}

*,
*::before,
*::after { box-sizing: border-box; }

html, body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
}

html {
  scroll-behavior: smooth;
}

body {
  font-family: var(--font-sans);
  font-size: 16px;
  font-weight: 400;
  line-height: 1.65;
  min-height: 100%;
  padding-bottom: calc(64px + env(safe-area-inset-bottom, 0px));
  transition: background var(--duration-theme) var(--ease-out),
    color var(--duration-theme) var(--ease-out);
}

button, input {
  font: inherit;
  color: inherit;
}

.display, .event-title, .cover-title {
  font-family: var(--font-serif);
  font-weight: 500;
}

.event-id, .source-id, time, .tabular {
  font-family: var(--font-mono);
}

.sr-only,
.sr-only-heading h2 {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.skip-link {
  position: absolute;
  left: 12px;
  top: -48px;
  z-index: 80;
  padding: 8px 12px;
  background: var(--bg-elev);
  color: var(--ink);
  text-decoration: none;
  border: 1px solid var(--line-strong);
  border-radius: 2px;
}

.skip-link:focus {
  top: 12px;
}

:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}

.page-shell {
  max-width: var(--page-max);
  margin: 0 auto;
  padding-left: max(20px, env(safe-area-inset-left, 0px));
  padding-right: max(20px, env(safe-area-inset-right, 0px));
}

@media (min-width: 1024px) {
  .page-shell {
    padding-left: 48px;
    padding-right: 48px;
  }
}

@media (min-width: 1440px) {
  body {
    /* keep the measure; widen the side margins only */
  }
}

/* Masthead */
.masthead {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
  padding-top: 24px;
  padding-bottom: 24px;
  border-bottom: 1px solid var(--line);
}

.masthead-text { min-width: 0; flex: 1; }

.brand-code {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.12em;
  color: var(--gold);
}

.publication-id {
  margin: 0 0 8px;
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: 0.04em;
  color: var(--ink-faint);
}

.masthead .cover-title,
.masthead-title {
  margin: 0;
  font-family: var(--font-serif);
  font-size: 28px;
  font-weight: 500;
  line-height: 1.25;
  letter-spacing: 0.02em;
}

.masthead .subtitle {
  margin: 8px 0 0;
  font-size: 14px;
  color: var(--ink-muted);
}

.masthead .edition {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--ink-faint);
}

.theme-toggle {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-width: 44px;
  min-height: 44px;
  padding: 8px 12px;
  background: var(--bg-elev);
  color: var(--ink);
  border: 1px solid var(--line-strong);
  border-radius: 2px;
  cursor: pointer;
  transition: background var(--duration-theme) var(--ease-out),
    color var(--duration-theme) var(--ease-out),
    border-color var(--duration-theme) var(--ease-out);
}

.theme-toggle svg {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.4;
}

.theme-labels { display: inline; }
.theme-label-sep { color: var(--ink-faint); }
[data-theme="day"] .theme-label-night { color: var(--ink-faint); }
[data-theme="night"] .theme-label-day { color: var(--ink-faint); }

.data-error {
  margin: 16px 0 0;
  padding: 12px 16px;
  background: var(--bg-mute);
  border-left: 2px solid #8a3a32;
  color: var(--ink);
}

/* Cover */
.cover-spread {
  margin-top: 32px;
  margin-bottom: 48px;
}

.cover-spread.has-media {
  display: grid;
  gap: 24px;
  align-items: stretch;
}

.cover-spread .media-frame {
  min-height: 240px;
}

.cover-copy { max-width: 36em; }

.cover-kicker {
  margin: 0 0 16px;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.12em;
  color: var(--gold);
}

.gold-rule {
  display: block;
  width: 48px;
  height: 1px;
  margin: 16px 0;
  background: var(--gold);
  border: 0;
}

.cover-title {
  margin: 0;
  font-size: 32px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: 0.02em;
}

.cover-spread .subtitle {
  margin: 16px 0 0;
  font-size: 16px;
  color: var(--ink-muted);
  line-height: 1.65;
}

.goto-timeline {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  margin-top: 24px;
  padding: 0 4px 0 0;
  color: var(--ink);
  text-decoration: none;
  border-bottom: 1px solid var(--gold);
  letter-spacing: 0.04em;
  font-size: 14px;
}

@media (min-width: 1024px) {
  .cover-spread.has-media {
    grid-template-columns: 56fr 44fr;
    gap: 0;
    min-height: 70vh;
    border-top: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
  }
  .cover-spread.has-media .media-frame {
    min-height: 70vh;
  }
  .cover-spread.has-media .cover-copy {
    display: flex;
    flex-direction: column;
    justify-content: center;
    padding: 48px;
    border-left: 1px solid var(--line);
    max-width: none;
  }
  .cover-title { font-size: 48px; }
}

/* Timeline */
.timeline {
  margin: 32px auto 0;
  padding-top: 8px;
}

.timeline-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.timeline-toolbar .section-kicker {
  margin: 0 auto 0 0;
}

.icon-btn,
.locate-today {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-width: 44px;
  min-height: 44px;
  padding: 0 12px;
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 2px;
  cursor: pointer;
}

.icon-btn { padding: 0; width: 44px; }

.icon-btn svg,
.locate-today svg {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.4;
  stroke-linecap: square;
}

.timeline-scroller {
  overflow-x: auto;
  overflow-y: hidden;
  scroll-snap-type: x mandatory;
  -webkit-overflow-scrolling: touch;
  display: flex;
  gap: 32px;
  height: 96px;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  padding: 8px 0;
}

@media (max-width: 767px) {
  .timeline-scroller { height: 88px; }
}

.timeline-group {
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.timeline-group > .section-kicker {
  margin: 0 0 8px 4px;
  white-space: nowrap;
}

.section-kicker {
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.12em;
  color: var(--sea);
  margin: 0;
}

[data-theme="night"] .section-kicker { color: var(--gold-soft); }

.timeline-track {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  gap: 12px;
  height: 100%;
}

.timeline-item {
  flex: 0 0 auto;
  scroll-snap-align: start;
  --event-accent: var(--accent-fallback);
  max-width: 240px;
}

.timeline-item > button {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  width: 100%;
  min-height: 44px;
  padding: 4px 12px 8px;
  background: transparent;
  border: 0;
  border-left: 2px solid var(--event-accent, var(--gold));
  text-align: left;
  cursor: pointer;
}

.timeline-item.is-current > button {
  background: var(--bg-elev);
}

.timeline-item .event-id {
  font-size: 11px;
  color: var(--ink-faint);
  letter-spacing: 0.04em;
}

.timeline-item .meta,
.timeline-item time {
  font-size: 12px;
  color: var(--ink-muted);
  line-height: 1.3;
}

.timeline-item .event-title {
  font-size: 14px;
  line-height: 1.3;
  max-width: 220px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 500;
}

/* Districts */
.district-board {
  margin-top: 48px;
}

.board-intro {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 24px;
}

.district-group {
  margin-bottom: 48px;
}

.district-group-head {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 16px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--line);
}

.district-group-head .section-kicker {
  font-family: var(--font-serif);
  font-size: 18px;
  letter-spacing: 0.06em;
  color: var(--ink);
}

.district-count {
  font-size: 13px;
  color: var(--ink-faint);
}

.district-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 24px;
}

@media (min-width: 768px) {
  .district-grid { grid-template-columns: 1fr 1fr; }
}

@media (min-width: 1440px) {
  .district-grid { grid-template-columns: 1fr 1fr 1fr; }
}

.district-card {
  --event-accent: var(--accent-fallback);
  background: transparent;
  border: 0;
  border-top: 2px solid var(--event-accent, var(--gold));
  padding: 0 0 16px;
  min-width: 0;
}

.district-card .media-frame {
  margin-bottom: 16px;
  aspect-ratio: 16 / 10;
}

.district-card .section-kicker {
  margin: 0 0 8px;
}

.district-card .event-title {
  margin: 0 0 8px;
  font-size: 22px;
  line-height: 1.3;
}

@media (min-width: 1024px) {
  .district-card .event-title { font-size: 28px; }
}

.title-en {
  margin: 0 0 8px;
  font-size: 14px;
  font-weight: 400;
  color: var(--ink-muted);
}

.meta {
  margin: 0 0 8px;
  font-size: 13px;
  line-height: 1.45;
  color: var(--ink-muted);
}

.highlight, .body {
  margin: 0 0 12px;
  font-size: 15px;
  line-height: 1.65;
}

.card-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.open-spread {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 0 12px;
  background: transparent;
  border: 1px solid var(--line);
  border-radius: 2px;
  cursor: pointer;
}

/* Media frames */
.media-frame {
  position: relative;
  display: block;
  margin: 0;
  overflow: hidden;
  isolation: isolate;
  background: var(--bg-mute);
  border-radius: 0;
}

.media-frame > img {
  position: relative;
  z-index: 0;
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  filter: var(--img-filter);
}

.media-placeholder {
  min-height: 220px;
  width: 100%;
  height: 100%;
  background:
    linear-gradient(180deg, transparent 0%, rgba(0, 0, 0, 0.04) 100%),
    var(--bg-mute);
}

.ai-visual-badge {
  position: absolute;
  right: 10px;
  bottom: 10px;
  z-index: 5;
  pointer-events: none;
  user-select: none;
  white-space: nowrap;
  padding: 4px 8px;
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: 0.04em;
  color: var(--badge-ai-fg);
  background: var(--badge-ai-bg);
  border: 1px solid var(--badge-ai-border);
  border-radius: 0;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.25);
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}

@media print {
  .ai-visual-badge {
    background: #1a1612 !important;
    color: #f6f0e6 !important;
    border-color: #f6f0e6 !important;
    opacity: 0.92;
  }
}

/* Source badge */
.source-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  padding: 0 10px;
  font-size: 11px;
  letter-spacing: 0.04em;
  line-height: 1.2;
  color: var(--ink-muted);
  background: transparent;
  border: 1px solid var(--line);
  border-radius: 2px;
  cursor: pointer;
  vertical-align: middle;
}

.source-badge svg {
  width: 12px;
  height: 12px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.4;
  flex: none;
}

.source-badge.is-missing,
span.source-badge {
  cursor: default;
  color: #8a3a32;
  border-color: rgba(138, 58, 50, 0.4);
}

[data-theme="night"] span.source-badge,
[data-theme="night"] .source-badge.is-missing {
  color: #e0a8a0;
}

.source-id {
  font-size: 11px;
  color: var(--ink-faint);
}

.source-popover {
  display: none;
  margin: 8px 0 0;
  padding: 12px;
  background: var(--bg-elev);
  border: 1px solid var(--line);
  font-size: 13px;
  color: var(--ink-muted);
}

.source-wrap.is-open .source-popover { display: block; }

.source-popover .quote {
  margin: 0 0 8px;
  font-style: normal;
  color: var(--ink);
}

.source-popover a {
  color: var(--sea);
  overflow-wrap: anywhere;
}

[data-theme="night"] .source-popover a { color: var(--gold-soft); }

/* Event spread / dialog */
.event-spread {
  width: 100%;
  height: 100%;
  max-width: 100%;
  max-height: 100%;
  margin: 0;
  padding: 0;
  border: 0;
  background: var(--bg-elev);
  color: var(--ink);
  box-shadow: var(--shadow-overlay);
}

.event-spread::backdrop {
  background: var(--overlay);
}

.spread-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 100%;
}

.spread-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: auto;
}

.spread-media .media-frame,
.spread-media .media-placeholder {
  min-height: 32vh;
}

.spread-text {
  padding: 24px 20px 32px;
  max-width: 36em;
}

.spread-text .event-id {
  display: inline-block;
  margin-bottom: 8px;
  font-size: 11px;
  color: var(--ink-faint);
}

.spread-text .event-title {
  margin: 0 0 8px;
  font-size: 26px;
  line-height: 1.3;
}

.spread-chrome {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
  min-height: 64px;
  padding: 8px 16px calc(12px + env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--line);
  background: var(--bg-elev);
}

.spread-chrome button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-width: 44px;
  min-height: 44px;
  padding: 0 12px;
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 2px;
  cursor: pointer;
}

.spread-chrome svg {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.4;
}

@media (min-width: 1024px) {
  .event-spread {
    width: 100vw;
    height: 100vh;
  }
  .spread-shell { height: 100%; }
  .spread-body {
    display: grid;
    grid-template-columns: 56fr 44fr;
    overflow: hidden;
    flex: 1;
  }
  .spread-media {
    min-height: 0;
    height: 100%;
    border-right: 1px solid var(--line);
  }
  .spread-media .media-frame,
  .spread-media .media-placeholder {
    height: 100%;
    min-height: 100%;
  }
  .spread-text {
    padding: 48px;
    overflow: auto;
    max-width: 36em;
  }
  .spread-text .event-title { font-size: 32px; }
  .spread-chrome {
    position: absolute;
    top: 0;
    right: 0;
    border-top: 0;
    background: transparent;
    padding: 16px 24px;
    z-index: 6;
  }
}

/* Colophon */
.colophon {
  margin-top: 96px;
  padding: 32px 0 48px;
  border-top: 1px solid var(--line);
  font-size: 13px;
  color: var(--ink-muted);
}

.colophon .gold-rule { margin-bottom: 16px; }

.source-list {
  list-style: none;
  margin: 0 0 16px;
  padding: 0;
}

.source-list li {
  margin: 0 0 8px;
}

.source-list a {
  color: var(--sea);
  overflow-wrap: anywhere;
}

.offline-note {
  margin: 0;
}

.footnote { font-size: 11px; letter-spacing: 0.04em; color: var(--ink-faint); }

/* Motion */
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}

body.is-locked {
  overflow: hidden;
}

/* Print */
@media print {
  :root, [data-theme="day"], [data-theme="night"] {
    --bg: #f3eee6;
    --bg-elev: #ffffff;
    --ink: #2b261f;
    --ink-muted: #6a6157;
    --img-filter: none;
  }
  .theme-toggle,
  .timeline-toolbar .icon-btn,
  .skip-link,
  .open-spread,
  .spread-chrome { display: none !important; }
  .event-spread { position: static; width: auto; height: auto; box-shadow: none; }
  body { padding-bottom: 0; background: #f3eee6; color: #2b261f; }
}

"""

JS = r"""
(function () {
  "use strict";

  const THEME_KEY = "aasds.resort_concierge_editorial.theme";
  const MQ_SPREAD = "(min-width: 1024px)";

  function cssEscape(value) {
    if (window.CSS && typeof window.CSS.escape === "function") return window.CSS.escape(value);
    return String(value).replace(/[^a-zA-Z0-9_-]/g, "\\$&");
  }

  function systemTheme() {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "night" : "day";
  }

  function applyTheme(theme, persist) {
    const next = theme === "night" ? "night" : "day";
    document.documentElement.setAttribute("data-theme", next);
    const btn = document.querySelector(".theme-toggle");
    if (btn) btn.setAttribute("aria-pressed", String(next === "night"));
    if (persist) {
      try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
    }
  }

  function initTheme() {
    let stored = null;
    try { stored = localStorage.getItem(THEME_KEY); } catch (e) {}
    const initial = stored === "day" || stored === "night" ? stored : systemTheme();
    applyTheme(initial, false);
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onSys = () => {
      let now = null;
      try { now = localStorage.getItem(THEME_KEY); } catch (e) {}
      if (now !== "day" && now !== "night") applyTheme(systemTheme(), false);
    };
    if (mq.addEventListener) mq.addEventListener("change", onSys);
    else if (mq.addListener) mq.addListener(onSys);
  }

  function prefersReducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function scrollInto(el, inline) {
    if (!el) return;
    const opts = { block: "nearest", inline: inline || "nearest" };
    if (!prefersReducedMotion()) opts.behavior = "smooth";
    try { el.scrollIntoView(opts); } catch (e) { el.scrollIntoView(); }
  }

  function readData() {
    const node = document.getElementById("aasds-data");
    const err = document.getElementById("data-error");
    if (!node) {
      if (err) err.hidden = false;
      return null;
    }
    try {
      return JSON.parse(node.textContent || "null");
    } catch (e) {
      if (err) err.hidden = false;
      return null;
    }
  }

  const state = {
    events: [],
    currentId: null,
    lastTrigger: null
  };

  function eventIds() {
    return state.events.slice();
  }

  function setCurrent(id) {
    state.currentId = id;
    document.querySelectorAll(".timeline-item").forEach((item) => {
      item.classList.toggle("is-current", item.getAttribute("data-event-id") === id);
    });
  }

  function cardFor(id) {
    return document.querySelector('.district-card[data-event-id="' + cssEscape(id) + '"]');
  }

  function itemFor(id) {
    return document.querySelector('.timeline-item[data-event-id="' + cssEscape(id) + '"]');
  }

  function focusCard(id) {
    const card = cardFor(id);
    if (!card) return;
    if (!card.hasAttribute("tabindex")) card.setAttribute("tabindex", "-1");
    card.focus();
  }

  function gotoCard(id, { open } = {}) {
    setCurrent(id);
    const card = cardFor(id);
    scrollInto(card, "nearest");
    focusCard(id);
    if (open) openSpread(id);
  }

  const dialog = document.getElementById("event-spread");
  const spreadMount = document.getElementById("spread-mount");

  function fillSpread(id) {
    const tpl = document.querySelector('#spread-templates [data-detail-for="' + cssEscape(id) + '"]');
    if (!spreadMount || !tpl) return false;
    spreadMount.innerHTML = tpl.innerHTML;
    return true;
  }

  function updateNavButtons() {
    const ids = eventIds();
    const idx = ids.indexOf(state.currentId);
    const prev = dialog && dialog.querySelector(".spread-prev");
    const next = dialog && dialog.querySelector(".spread-next");
    if (prev) prev.disabled = idx <= 0;
    if (next) next.disabled = idx < 0 || idx >= ids.length - 1;
  }

  function openSpread(id, trigger) {
    if (!dialog) return;
    if (trigger) state.lastTrigger = trigger;
    if (!fillSpread(id)) return;
    setCurrent(id);
    document.body.classList.add("is-locked");
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
    updateNavButtons();
    const closeBtn = dialog.querySelector(".spread-close");
    if (closeBtn) closeBtn.focus();
  }

  function closeSpread() {
    if (!dialog) return;
    if (typeof dialog.close === "function") {
      if (dialog.open) dialog.close();
    } else {
      dialog.removeAttribute("open");
      onDialogClosed();
    }
  }

  function onDialogClosed() {
    document.body.classList.remove("is-locked");
    const trigger = state.lastTrigger;
    state.lastTrigger = null;
    if (trigger && typeof trigger.focus === "function") {
      trigger.focus();
    } else if (state.currentId) {
      focusCard(state.currentId);
    }
  }

  function stepSpread(delta) {
    const ids = eventIds();
    const idx = ids.indexOf(state.currentId);
    if (idx < 0) return;
    const next = ids[idx + delta];
    if (!next) return;
    fillSpread(next);
    setCurrent(next);
    updateNavButtons();
    const closeBtn = dialog && dialog.querySelector(".spread-close");
    if (closeBtn) closeBtn.focus();
  }

  function trapFocus(event) {
    if (!dialog || !dialog.open || event.key !== "Tab") return;
    const focusable = dialog.querySelectorAll(
      'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
    );
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function bindTimeline() {
    const scroller = document.querySelector(".timeline-scroller");
    const prev = document.querySelector(".timeline-prev");
    const next = document.querySelector(".timeline-next");
    if (prev && scroller) {
      prev.addEventListener("click", function () {
        scroller.scrollBy({ left: -240, behavior: prefersReducedMotion() ? "auto" : "smooth" });
      });
    }
    if (next && scroller) {
      next.addEventListener("click", function () {
        scroller.scrollBy({ left: 240, behavior: prefersReducedMotion() ? "auto" : "smooth" });
      });
    }
    if (scroller) {
      scroller.addEventListener("wheel", function (event) {
        if (!event.shiftKey) return;
        if (Math.abs(event.deltaY) > Math.abs(event.deltaX)) {
          event.preventDefault();
          scroller.scrollLeft += event.deltaY;
        }
      }, { passive: false });
    }

    document.querySelectorAll(".timeline-item > button").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const item = btn.closest(".timeline-item");
        const id = item && item.getAttribute("data-event-id");
        if (!id) return;
        const already = state.currentId === id;
        gotoCard(id, { open: already });
        state.lastTrigger = btn;
      });
    });

    const locate = document.querySelector(".locate-today");
    if (locate) {
      locate.addEventListener("click", function () {
        const today = new Date();
        const iso =
          today.getFullYear() +
          "-" +
          String(today.getMonth() + 1).padStart(2, "0") +
          "-" +
          String(today.getDate()).padStart(2, "0");
        const items = Array.prototype.slice.call(
          document.querySelectorAll(".timeline-item[data-date-start]")
        );
        const found = items.find(function (el) {
          const a = el.getAttribute("data-date-start");
          const b = el.getAttribute("data-date-end") || a;
          return a && a <= iso && iso <= b;
        });
        if (found) {
          scrollInto(found, "center");
          const id = found.getAttribute("data-event-id");
          if (id) gotoCard(id, { open: false });
        }
      });
    }
  }

  function bindCards() {
    document.querySelectorAll(".district-card").forEach(function (card) {
      if (!card.hasAttribute("tabindex")) card.setAttribute("tabindex", "0");
      card.addEventListener("click", function (event) {
        if (event.target.closest(".source-badge, .source-popover, .source-wrap")) return;
        const id = card.getAttribute("data-event-id");
        if (id) {
          state.lastTrigger = event.target.closest(".open-spread") || card;
          openSpread(id, state.lastTrigger);
        }
      });
      card.addEventListener("keydown", function (event) {
        if (event.key !== "Enter" && event.key !== " ") return;
        if (event.target !== card && !event.target.classList.contains("open-spread")) return;
        event.preventDefault();
        const id = card.getAttribute("data-event-id");
        if (id) {
          state.lastTrigger = card;
          openSpread(id, card);
        }
      });
    });
  }

  function bindSources() {
    document.querySelectorAll(".source-wrap").forEach(function (wrap) {
      const btn = wrap.querySelector(".source-badge[data-source-id]");
      if (!btn) return;
      btn.addEventListener("click", function (event) {
        event.stopPropagation();
        const open = wrap.classList.toggle("is-open");
        btn.setAttribute("aria-expanded", String(open));
      });
    });
    document.addEventListener("click", function (event) {
      document.querySelectorAll(".source-wrap.is-open").forEach(function (wrap) {
        if (!wrap.contains(event.target)) {
          wrap.classList.remove("is-open");
          const btn = wrap.querySelector(".source-badge");
          if (btn) btn.setAttribute("aria-expanded", "false");
        }
      });
    });
  }

  function bindDialog() {
    if (!dialog) return;
    const closeBtn = dialog.querySelector(".spread-close");
    const prev = dialog.querySelector(".spread-prev");
    const next = dialog.querySelector(".spread-next");
    if (closeBtn) closeBtn.addEventListener("click", closeSpread);
    if (prev) prev.addEventListener("click", function () { stepSpread(-1); });
    if (next) next.addEventListener("click", function () { stepSpread(1); });
    dialog.addEventListener("close", onDialogClosed);
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog && window.matchMedia(MQ_SPREAD).matches) {
        closeSpread();
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && dialog.open) {
        event.preventDefault();
        closeSpread();
      }
      trapFocus(event);
    });
  }

  function bindTheme() {
    const btn = document.querySelector(".theme-toggle");
    if (!btn) return;
    btn.addEventListener("click", function () {
      const now = document.documentElement.getAttribute("data-theme") === "night" ? "day" : "night";
      applyTheme(now, true);
    });
  }

  function collectEventIds() {
    state.events = Array.prototype.slice
      .call(document.querySelectorAll(".district-card[data-event-id]"))
      .map(function (el) { return el.getAttribute("data-event-id"); })
      .filter(Boolean);
  }

  function locateInitialAxis() {
    const items = document.querySelectorAll(".timeline-item");
    if (!items.length) return;
    const today = new Date();
    const iso =
      today.getFullYear() +
      "-" +
      String(today.getMonth() + 1).padStart(2, "0") +
      "-" +
      String(today.getDate()).padStart(2, "0");
    let target = null;
    Array.prototype.forEach.call(items, function (el) {
      if (target) return;
      const a = el.getAttribute("data-date-start");
      const b = el.getAttribute("data-date-end") || a;
      if (a && a <= iso && iso <= b) target = el;
    });
    if (!target) {
      Array.prototype.forEach.call(items, function (el) {
        if (target) return;
        if (el.getAttribute("data-date-start") || el.closest("[data-season]")) target = el;
      });
    }
    if (!target) target = items[0];
    if (target) {
      scrollInto(target, "center");
      const id = target.getAttribute("data-event-id");
      if (id) setCurrent(id);
    }
  }

  function fallbackLocalJson() {
    /* Dev-only same-directory fallback. Delivery always embeds #aasds-data. */
    if (document.getElementById("aasds-data")) return;
    try {
      /* Intentionally unused in the delivered file; kept as a documented hook. */
    } catch (e) {}
  }

  initTheme();
  readData();
  fallbackLocalJson();
  collectEventIds();
  bindTheme();
  bindTimeline();
  bindCards();
  bindSources();
  bindDialog();
  locateInitialAxis();
})();

"""



def render_media_frame(event: Mapping[str, Any], alt_text: str) -> str:
    kind = media_kind(event)
    src = safe_image_src(event.get("image"))
    if kind == "ai_visual":
        classes = "media-frame ai_visual"
        if src:
            inner = '<img src="%s" alt="%s">' % (esc(src), esc(alt_text))
        else:
            classes += " is-pending"
            inner = (
                '<div class="media-placeholder" role="img" '
                'aria-label="%s"></div>' % esc(ARIA_AI_PENDING)
            )
        badge = '<span class="ai-visual-badge">%s</span>' % esc(AI_WATERMARK)
        return '<figure class="%s">%s%s</figure>' % (classes, inner, badge)
    if kind == "photo" and src:
        return (
            '<figure class="media-frame photo">'
            '<img src="%s" alt="%s"></figure>' % (esc(src), esc(alt_text))
        )
    return (
        '<figure class="media-frame media-none">'
        '<div class="media-placeholder" role="img" '
        'aria-label="%s"></div></figure>' % esc(ARIA_NO_MEDIA)
    )


def render_cover_media(meta: Mapping[str, Any], title: str) -> str:
    src = safe_image_src(meta.get("cover_image"))
    if not src:
        return ""
    return (
        '<figure class="media-frame photo">'
        '<img src="%s" alt="%s"></figure>' % (esc(src), esc(title))
    )


def render_source_badge(
    event: Mapping[str, Any], sources_by_id: Mapping[str, Mapping[str, Any]]
) -> str:
    source = lookup_source(sources_by_id, event)
    if not source:
        return (
            '<span class="source-badge is-missing">%s%s</span>'
            % (ICON_MARK, esc(SOURCE_MISSING))
        )
    sid = raw_text(source.get("source_id")) or ""
    name = raw_text(source.get("name")) or sid
    details = []
    quote = raw_text(source.get("quote"))
    if quote:
        details.append('<p class="quote">%s</p>' % esc(quote))
    kind = raw_text(source.get("kind"))
    if kind:
        details.append('<p class="meta">%s</p>' % esc(kind))
    locator = raw_text(source.get("locator"))
    if locator:
        details.append('<p class="meta tabular">%s</p>' % esc(locator))
    href = safe_href(source.get("url"))
    if href:
        details.append(
            '<p class="meta"><a href="%s" rel="noopener noreferrer">%s</a></p>'
            % (esc(href), esc(href))
        )
    pop = ""
    if details:
        pop = '<div class="source-popover">%s</div>' % "".join(details)
    return (
        '<div class="source-wrap">'
        '<button type="button" class="source-badge" data-source-id="%s" '
        'aria-expanded="false">%s<span class="source-name">%s</span> '
        '<span class="source-id">%s</span></button>%s</div>'
        % (esc(sid), ICON_MARK, esc(name), esc(sid), pop)
    )


def render_meta_line(event: Mapping[str, Any], extra: Optional[Sequence[str]] = None) -> str:
    parts = []
    date_range = raw_text(event.get("date_range"))
    if date_range:
        parts.append("<time>%s</time>" % esc(date_range))
    admission = raw_text(event.get("admission"))
    if admission:
        parts.append(esc(admission))
    if extra:
        parts.extend(extra)
    if not parts:
        return ""
    return '<p class="meta">%s</p>' % " · ".join(parts)


def render_title_en(event: Mapping[str, Any]) -> str:
    title_en = raw_text(event.get("title_en"))
    if not title_en:
        return ""
    return '<p class="title-en">%s</p>' % esc(title_en)


def render_highlight(event: Mapping[str, Any], class_name: str = "highlight") -> str:
    text = raw_text(event.get("highlight"))
    if not text:
        return ""
    return '<p class="%s">%s</p>' % (class_name, esc(text))


def render_district_card(
    event: Mapping[str, Any], sources_by_id: Mapping[str, Mapping[str, Any]]
) -> str:
    eid = str(event.get("event_id")).strip()
    title = event_title(event)
    place = district_name(event)
    return (
        '<article class="district-card" data-event-id="%s" data-district="%s" '
        'data-season="%s" data-media="%s" tabindex="0"%s>'
        "%s"
        '<p class="section-kicker">%s</p>'
        '<h3 class="event-title">%s</h3>'
        "%s%s%s"
        '<div class="card-actions">'
        '<button type="button" class="open-spread">%s</button>'
        "%s</div>"
        "</article>"
        % (
            esc(eid),
            esc(place),
            esc(season_name(event)),
            esc(media_kind(event)),
            accent_style(event),
            render_media_frame(event, title),
            esc(place),
            esc(title),
            render_title_en(event),
            render_meta_line(event),
            render_highlight(event),
            esc(OPEN_LABEL),
            render_source_badge(event, sources_by_id),
        )
    )


def group_in_order(events: Sequence[Mapping[str, Any]], key_fn) -> list:
    groups = []
    index = {}
    for event in events:
        key = key_fn(event)
        if key not in index:
            index[key] = []
            groups.append((key, index[key]))
        index[key].append(event)
    return groups


def render_timeline(events: Sequence[Mapping[str, Any]]) -> str:
    groups = group_in_order(events, season_name)
    any_dates = False
    group_html = []
    for season, items in groups:
        nodes = []
        for event in items:
            eid = str(event.get("event_id")).strip()
            title = event_title(event)
            date_range = raw_text(event.get("date_range"))
            parsed = parse_date_range(date_range) if date_range else None
            date_attrs = ""
            if parsed:
                any_dates = True
                date_attrs = ' data-date-start="%s" data-date-end="%s"' % (
                    esc(parsed[0]),
                    esc(parsed[1]),
                )
            time_html = ""
            if date_range:
                time_html = '<span class="meta"><time>%s</time></span>' % esc(date_range)
            nodes.append(
                '<li class="timeline-item" data-event-id="%s"%s%s>'
                "<button type=\"button\">"
                '<span class="event-id">%s</span>'
                "%s"
                '<span class="event-title">%s</span>'
                "</button></li>"
                % (
                    esc(eid),
                    date_attrs,
                    accent_style(event),
                    esc(eid),
                    time_html,
                    esc(title),
                )
            )
        group_html.append(
            '<div class="timeline-group" data-season="%s">'
            '<p class="section-kicker">%s</p>'
            '<ol class="timeline-track">%s</ol></div>'
            % (esc(season), esc(season), "".join(nodes))
        )
    locate = ""
    if any_dates:
        locate = (
            '<button type="button" class="locate-today">%s</button>'
            % esc(LOCATE_TODAY)
        )
    return (
        '<nav class="timeline page-shell" id="timeline" aria-label="%s">'
        '<div class="timeline-toolbar">'
        '<p class="section-kicker">%s</p>'
        '<button type="button" class="icon-btn timeline-prev" aria-label="%s">%s</button>'
        "%s"
        '<button type="button" class="icon-btn timeline-next" aria-label="%s">%s</button>'
        "</div>"
        '<div class="timeline-scroller">%s</div>'
        "</nav>"
        % (
            esc(ARIA_TIMELINE),
            esc(ARIA_TIMELINE),
            esc(PREV_LABEL),
            ICON_PREV,
            locate,
            esc(NEXT_LABEL),
            ICON_NEXT,
            "".join(group_html),
        )
    )


def render_district_board(
    events: Sequence[Mapping[str, Any]], sources_by_id: Mapping[str, Mapping[str, Any]]
) -> str:
    groups = group_in_order(events, district_name)
    blocks = []
    for place, items in groups:
        cards = "".join(render_district_card(event, sources_by_id) for event in items)
        blocks.append(
            '<section class="district-group" data-district="%s">'
            '<header class="district-group-head">'
            '<h2 class="section-kicker">%s</h2>'
            '<span class="district-count tabular">%s</span>'
            "</header>"
            '<div class="district-grid">%s</div>'
            "</section>"
            % (esc(place), esc(place), esc(str(len(items))), cards)
        )
    return (
        '<section class="district-board page-shell" id="districts" aria-label="%s">'
        '<div class="board-intro"><p class="section-kicker">%s</p></div>'
        "%s</section>"
        % (esc(ARIA_DISTRICTS), esc(ARIA_DISTRICTS), "".join(blocks))
    )


def render_event_index(events: Sequence[Mapping[str, Any]]) -> str:
    items = []
    for event in events:
        eid = str(event.get("event_id")).strip()
        items.append(
            '<li data-event-id="%s">%s</li>' % (esc(eid), esc(event_title(event)))
        )
    return (
        '<section class="event-index sr-only-heading" aria-label="%s">'
        '<h2 class="sr-only">%s</h2>'
        "<ol class=\"sr-only\">%s</ol></section>"
        % (esc(ARIA_EVENTS), esc(ARIA_EVENTS), "".join(items))
    )


def render_spread_templates(
    events: Sequence[Mapping[str, Any]], sources_by_id: Mapping[str, Mapping[str, Any]]
) -> str:
    blocks = []
    for event in events:
        eid = str(event.get("event_id")).strip()
        title = event_title(event)
        place = district_name(event)
        extras = []
        category = raw_text(event.get("category"))
        if category:
            extras.append(esc(category))
        season = raw_text(event.get("season"))
        meta = render_meta_line(event, extras)
        season_line = (
            '<p class="section-kicker">%s</p>' % esc(season) if season else ""
        )
        blocks.append(
            '<div data-detail-for="%s">'
            '<div class="spread-media">%s</div>'
            '<div class="spread-text">'
            '<span class="event-id">%s</span>'
            '<p class="section-kicker">%s</p>'
            "%s"
            '<h2 class="event-title" id="spread-title">%s</h2>'
            "%s%s%s"
            "%s"
            "</div></div>"
            % (
                esc(eid),
                render_media_frame(event, title),
                esc(eid),
                esc(place),
                season_line,
                esc(title),
                render_title_en(event),
                meta,
                render_highlight(event, "highlight body"),
                render_source_badge(event, sources_by_id),
            )
        )
    return '<div id="spread-templates" hidden>%s</div>' % "".join(blocks)


def render_masthead(meta: Mapping[str, Any], title: str) -> str:
    parts = []
    brand = raw_text(meta.get("brand_code"))
    if brand:
        parts.append('<p class="brand-code">%s</p>' % esc(brand))
    pid = raw_text(meta.get("publication_id"))
    if pid:
        parts.append('<p class="publication-id">%s</p>' % esc(pid))
    parts.append('<h1 class="masthead-title cover-title">%s</h1>' % esc(title))
    subtitle = raw_text(meta.get("subtitle"))
    if subtitle:
        parts.append('<p class="subtitle">%s</p>' % esc(subtitle))
    edition = raw_text(meta.get("edition"))
    if edition:
        parts.append('<p class="edition">%s</p>' % esc(edition))
    toggle = (
        '<button type="button" class="theme-toggle" aria-pressed="false" '
        'aria-label="%s">%s%s<span class="theme-labels">'
        '<span class="theme-label-day">%s</span>'
        '<span class="theme-label-sep"> / </span>'
        '<span class="theme-label-night">%s</span></span></button>'
        % (esc(ARIA_THEME), ICON_SUN, ICON_MOON, esc(THEME_DAY), esc(THEME_NIGHT))
    )
    return (
        '<header class="masthead page-shell">'
        '<div class="masthead-text">%s</div>%s</header>'
        % ("".join(parts), toggle)
    )


def render_cover(meta: Mapping[str, Any], title: str) -> str:
    media = render_cover_media(meta, title)
    subtitle = raw_text(meta.get("subtitle"))
    subtitle_html = (
        '<p class="subtitle">%s</p>' % esc(subtitle) if subtitle else ""
    )
    copy = (
        '<div class="cover-copy">'
        '<p class="cover-kicker">%s</p>'
        '<h2 class="cover-title display">%s</h2>'
        '<hr class="gold-rule">'
        "%s"
        '<a class="goto-timeline" href="#timeline">%s %s</a>'
        "</div>"
        % (
            esc(raw_text(meta.get("brand_code")) or ""),
            esc(title),
            subtitle_html,
            esc(GOTO_TIMELINE),
            ICON_ARROW,
        )
    )
    # Empty brand kicker should not leave a blank row.
    if not raw_text(meta.get("brand_code")):
        copy = copy.replace('<p class="cover-kicker"></p>', "")
    classes = "cover-spread page-shell"
    if media:
        classes += " has-media"
    return '<section class="%s" id="cover">%s%s</section>' % (classes, media, copy)


def render_colophon(
    meta: Mapping[str, Any],
    sources: Sequence[Mapping[str, Any]],
    skipped: int,
) -> str:
    items = []
    for source in sources:
        sid = raw_text(source.get("source_id")) or ""
        name = raw_text(source.get("name")) or sid
        href = safe_href(source.get("url"))
        link = ""
        if href:
            link = (
                ' <a href="%s" rel="noopener noreferrer">%s</a>'
                % (esc(href), esc(href))
            )
        items.append(
            "<li><span class=\"source-name\">%s</span> "
            '<span class="source-id">%s</span>%s</li>'
            % (esc(name), esc(sid), link)
        )
    source_block = ""
    if items:
        source_block = '<ul class="source-list">%s</ul>' % "".join(items)
    notes = [OFFLINE_NOTE]
    edition = raw_text(meta.get("edition"))
    if edition:
        notes.append(edition)
    if skipped:
        notes.append(MISSING_ITEMS % skipped)
    notes.append("皮肤 %s。" % SKIN_ID)
    return (
        '<footer class="colophon page-shell">'
        '<hr class="gold-rule">'
        "%s"
        '<p class="offline-note">%s</p>'
        '<p class="footnote">%s</p>'
        "</footer>"
        % (source_block, esc(notes[0]), esc(" ".join(notes[1:])))
    )


def render_dialog() -> str:
    return (
        '<dialog class="event-spread" id="event-spread" aria-labelledby="spread-title">'
        '<div class="spread-shell">'
        '<div class="spread-chrome">'
        '<button type="button" class="spread-prev">%s%s</button>'
        '<button type="button" class="spread-next">%s%s</button>'
        '<button type="button" class="spread-close">%s%s</button>'
        "</div>"
        '<div class="spread-body" id="spread-mount"></div>'
        "</div></dialog>"
        % (ICON_PREV, esc(PREV_LABEL), esc(NEXT_LABEL), ICON_NEXT, esc(CLOSE_LABEL), ICON_CLOSE)
    )


def render_html(data: Any) -> str:
    data = validate_data(data)
    meta = data["publication_meta"]
    source_idx = index_sources(data["sources"])
    events, skipped = usable_events(data["events"])
    sources_by_id = source_idx["by_id"]
    title = publication_title(meta)
    body = "\n".join(
        [
            '<a class="skip-link" href="#timeline">%s</a>' % esc(SKIP_LINK),
            render_masthead(meta, title),
            '<p class="data-error page-shell" id="data-error" hidden>%s</p>'
            % esc(DATA_ERROR),
            render_cover(meta, title),
            render_timeline(events),
            "<main>",
            render_district_board(events, sources_by_id),
            render_event_index(events),
            "</main>",
            render_dialog(),
            render_colophon(meta, source_idx["usable"], skipped),
            render_spread_templates(events, sources_by_id),
            '<script type="application/json" id="aasds-data">%s</script>'
            % embed_json(data),
            "<script>%s</script>" % JS,
        ]
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-Hans" data-theme="day">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        "  <title>%s</title>\n"
        "  <script>%s</script>\n"
        "  <style>%s</style>\n"
        "</head>\n"
        '<body class="skin-resort-concierge">\n'
        "%s\n"
        "</body>\n"
        "</html>\n" % (esc(title), THEME_BOOT, CSS, body)
    )


def render_file(input_path: Any, output_path: Any) -> str:
    in_path = Path(input_path)
    out_path = Path(output_path)
    if not in_path.is_file():
        raise FileNotFoundError("input file not found: %s" % in_path)
    with in_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    html_text = render_html(data)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(html_text)
    return html_text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render an AASDS-001 resort concierge single-file HTML skin."
    )
    parser.add_argument("--input", required=True, help="Path to AASDS-001 JSON")
    parser.add_argument("--output", required=True, help="Path to write HTML")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        render_file(args.input, args.output)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print("invalid JSON: %s" % exc, file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print("file error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
