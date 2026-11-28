#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 intelligence_dossier_grid single-file offline HTML skin renderer.

CLI:
    python scripts/intelligence_dossier_skin.py --input <json_path> --output <html_path>
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


SKIN_ID = "intelligence_dossier_grid"
EMPTY_LITERAL = "原文未标注"
UNLABELED = "未标注"
SOURCE_MISSING = "信源缺失"
AI_WATERMARK = "AI 视觉概念图 · 仅供参考"
UNNAMED_PUBLICATION = "未命名出版物"
UNNAMED_EVENT = "未命名盛事"
MEDIA_PHOTO = "实拍"
MEDIA_AI = "AI 概念图"
MEDIA_NONE = "无配图"
DATA_ERROR = "数据无法读取"

HEX_COLOR_RE = re.compile(
    r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$"
)
RGB_COLOR_RE = re.compile(
    r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})"
    r"(?:\s*,\s*(0|0?\.\d+|1(?:\.0)?))?\s*\)$",
    re.I,
)

REQUIRED_ROOT_KEYS = ("publication_meta", "sources", "events")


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


def display_value(value: Any) -> str:
    return UNLABELED if is_empty_value(value) else str(value).strip()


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
    status_text = str(status).strip() if status is not None and not isinstance(status, bool) else status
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


def media_bucket(event: Mapping[str, Any]) -> str:
    kind = media_kind(event)
    if kind == "ai_visual":
        return MEDIA_AI
    if kind == "photo":
        return MEDIA_PHOTO
    return MEDIA_NONE


def event_title(event: Mapping[str, Any]) -> str:
    title = raw_text(event.get("title"))
    if title:
        return title
    eid = raw_text(event.get("event_id"))
    return eid if eid else UNNAMED_EVENT


def publication_title(meta: Mapping[str, Any]) -> str:
    title = raw_text(meta.get("title"))
    return title if title else UNNAMED_PUBLICATION


def lookup_source(
    sources_by_id: Mapping[str, Mapping[str, Any]], event: Mapping[str, Any]
) -> Optional[Mapping[str, Any]]:
    ref = event.get("source_ref")
    if is_empty_value(ref):
        return None
    return sources_by_id.get(str(ref).strip())


def source_badge_level(source: Optional[Mapping[str, Any]]) -> str:
    if not source:
        return "evidence-missing"
    return "evidence-url" if safe_href(source.get("url")) else "evidence-local"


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


def unique_values(events: Sequence[Mapping[str, Any]], key: str) -> list:
    seen = []
    for event in events:
        value = media_bucket(event) if key == "media" else display_value(event.get(key))
        if value not in seen:
            seen.append(value)
    return seen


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
                'aria-label="AI 视觉概念图待补"></div>'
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
        '<div class="media-placeholder" role="img" aria-label="暂无配图"></div>'
        "</figure>"
    )


def render_media_chip(kind: str) -> str:
    if kind == "ai_visual":
        label, cls = MEDIA_AI, "ai_visual"
    elif kind == "photo":
        label, cls = MEDIA_PHOTO, "photo"
    else:
        label, cls = MEDIA_NONE, "media-none"
    return '<span class="media-chip %s">%s</span>' % (cls, esc(label))


def render_popover_fields(source: Mapping[str, Any]) -> str:
    parts = []
    quote = raw_text(source.get("quote"))
    if quote:
        parts.append('<p class="quote">%s</p>' % esc(quote))
    locator = raw_text(source.get("locator"))
    if locator:
        parts.append('<p class="locator">%s</p>' % esc(locator))
    kind = raw_text(source.get("kind"))
    if kind:
        parts.append('<p class="kind">%s</p>' % esc(kind))
    href = safe_href(source.get("url"))
    if href:
        parts.append(
            '<p class="url"><a href="%s" rel="noopener noreferrer">%s</a></p>'
            % (esc(href), esc(href))
        )
    return "".join(parts)


def render_source_badge(
    event: Mapping[str, Any],
    sources_by_id: Mapping[str, Mapping[str, Any]],
    suffix: str,
) -> str:
    source = lookup_source(sources_by_id, event)
    level = source_badge_level(source)
    if level == "evidence-missing" or source is None:
        return (
            '<span class="source-badge evidence-missing" role="status">%s</span>'
            % esc(SOURCE_MISSING)
        )
    sid = raw_text(source.get("source_id")) or ""
    name = raw_text(source.get("name")) or sid
    popover_id = "source-pop-%s-%s" % (esc(event.get("event_id")), suffix)
    # popover id should be a safe token, not escaped HTML in an id
    eid = re.sub(r"[^A-Za-z0-9_-]+", "-", str(event.get("event_id")))
    popover_id = "source-pop-%s-%s" % (eid, suffix)
    inner = render_popover_fields(source)
    return (
        '<span class="source-badge-wrap">'
        '<button type="button" class="source-badge %s" data-source-id="%s" '
        'aria-expanded="false" aria-controls="%s">'
        '<span class="source-id">%s</span>'
        '<span class="source-name">%s</span>'
        "</button>"
        '<div class="source-popover" hidden id="%s">%s</div>'
        "</span>"
        % (
            level,
            esc(sid),
            esc(popover_id),
            esc(sid),
            esc(name),
            esc(popover_id),
            inner,
        )
    )


def empty_cell(value: Any) -> str:
    text = display_value(value)
    cls = ' class="is-empty"' if is_empty_value(value) else ""
    return "<td%s>%s</td>" % (cls, esc(text))


def render_title_cell(event: Mapping[str, Any]) -> str:
    title = event_title(event)
    en = raw_text(event.get("title_en"))
    en_html = '<div class="title-en">%s</div>' % esc(en) if en else ""
    empty = is_empty_value(event.get("title")) and is_empty_value(event.get("event_id"))
    cls = ' class="is-empty"' if empty else ""
    return "<td%s><div class=\"event-title\">%s</div>%s</td>" % (cls, esc(title), en_html)


ICON_CLOSE = (
    '<svg class="icon" width="12" height="12" viewBox="0 0 12 12" '
    'aria-hidden="true" focusable="false">'
    '<path d="M2 2l8 8M10 2L2 10" fill="none" stroke="currentColor" '
    'stroke-width="1.2"/></svg>'
)
ICON_PREV = (
    '<svg class="icon" width="12" height="12" viewBox="0 0 12 12" '
    'aria-hidden="true" focusable="false">'
    '<path d="M8 2L4 6l4 4" fill="none" stroke="currentColor" '
    'stroke-width="1.2"/></svg>'
)
ICON_NEXT = (
    '<svg class="icon" width="12" height="12" viewBox="0 0 12 12" '
    'aria-hidden="true" focusable="false">'
    '<path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" '
    'stroke-width="1.2"/></svg>'
)
ICON_DOT = (
    '<svg class="icon evidence-dot" width="8" height="8" viewBox="0 0 8 8" '
    'aria-hidden="true" focusable="false">'
    '<circle cx="4" cy="4" r="3" fill="currentColor"/></svg>'
)


CSS = r"""
:root {
  --bg: #ededef;
  --bg-elev: #f7f7f6;
  --bg-inset: #e4e4e6;
  --ink: #1a1c1e;
  --ink-muted: #5c6166;
  --ink-faint: #8a8f94;
  --line: rgba(26, 28, 30, 0.12);
  --line-strong: rgba(26, 28, 30, 0.28);
  --grid: rgba(26, 28, 30, 0.08);
  --charcoal: #2c2f33;
  --evidence-red: #9b2335;
  --evidence-red-soft: rgba(155, 35, 53, 0.12);
  --approved-green: #1f6b4a;
  --approved-green-soft: rgba(31, 107, 74, 0.12);
  --pending-amber: #8a5a14;
  --pending-amber-soft: rgba(138, 90, 20, 0.12);
  --focus: #1a1c1e;
  --badge-ai-bg: rgba(18, 18, 18, 0.66);
  --badge-ai-fg: #f4f2ef;
  --badge-ai-border: rgba(244, 242, 239, 0.36);
  --accent-fallback: #2c2f33;
  --row-hover: rgba(26, 28, 30, 0.04);
  --overlay: rgba(26, 28, 30, 0.48);
  --font-sans: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei",
    "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
    "WenQuanYi Micro Hei", sans-serif;
  --font-serif: "Songti SC", "STSong", "Noto Serif CJK SC", "Noto Serif SC",
    "SimSun", serif;
  --font-mono: ui-monospace, "SF Mono", "Cascadia Mono", "Sarasa Mono SC",
    "Noto Sans Mono", "Menlo", Consolas, monospace;
  --duration-fast: 150ms;
  --duration-panel: 200ms;
  --ease: cubic-bezier(0.25, 0.1, 0.25, 1);
}

*, *::before, *::after { box-sizing: border-box; }

html, body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
}

body {
  font-family: var(--font-sans);
  font-feature-settings: "tnum" 1;
  font-variant-numeric: tabular-nums;
  line-height: 24px;
  font-size: 14px;
}

.event-id,
.source-id,
.tabular,
.count,
.code,
.publication-id,
.result-count {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.skip-link {
  position: absolute;
  left: 16px;
  top: -48px;
  z-index: 20;
  padding: 8px 16px;
  background: var(--bg-elev);
  color: var(--ink);
  border: 1px solid var(--line-strong);
  text-decoration: none;
}
.skip-link:focus {
  top: 16px;
}

.dossier-shell {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  column-gap: 16px;
  row-gap: 24px;
  max-width: 1200px;
  margin: 0 auto;
  padding: 32px 48px 64px;
}

.dossier-shell > .span-12 { grid-column: 1 / -1; }
.dossier-shell > .span-8 { grid-column: span 8; }
.dossier-shell > .span-4 { grid-column: span 4; }

@media (max-width: 1023px) {
  .dossier-shell {
    grid-template-columns: repeat(8, 1fr);
    padding: 24px;
  }
  .dossier-shell > .span-8,
  .dossier-shell > .span-4 { grid-column: 1 / -1; }
}

@media (max-width: 767px) {
  .dossier-shell {
    grid-template-columns: repeat(4, 1fr);
    column-gap: 8px;
    padding: 16px 16px 72px;
  }
}

.dossier-title {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  line-height: 1.25;
  letter-spacing: 0;
  max-width: 100%;
}

.publication-id {
  margin: 0 0 8px;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.04em;
  color: var(--ink-muted);
}

.brand-code,
.edition,
.subtitle {
  margin: 8px 0 0;
  color: var(--ink-muted);
  font-size: 13px;
  line-height: 24px;
}

.section-title {
  margin: 0 0 16px;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: none;
  color: var(--ink);
  border-bottom: 1px solid var(--line);
  padding-bottom: 8px;
}

.dossier-masthead {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  column-gap: 16px;
  row-gap: 16px;
  border-bottom: 1px solid var(--line);
  padding-bottom: 24px;
}

.masthead-text { grid-column: 1 / -1; }
.dossier-masthead.has-cover .masthead-text { grid-column: 1 / span 8; }
.masthead-cover { grid-column: span 4; max-width: 100%; }

@media (max-width: 1023px) {
  .dossier-masthead.has-cover .masthead-text,
  .masthead-cover { grid-column: 1 / -1; }
}

.masthead-cover.media-frame { max-height: 200px; }
.masthead-cover img { max-height: 200px; object-fit: cover; }

.filter-bar {
  border: 1px solid var(--line);
  background: var(--bg-elev);
  padding: 16px;
}

.filter-groups {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  column-gap: 16px;
  row-gap: 16px;
}

.filter-group { grid-column: span 3; }
@media (max-width: 1023px) { .filter-group { grid-column: span 4; } }
@media (max-width: 767px) { .filter-group { grid-column: 1 / -1; } }

.filter-group-label {
  display: block;
  margin: 0 0 8px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--ink-muted);
}

.filter-chips { display: flex; flex-wrap: wrap; gap: 8px; }

.filter-chip,
.filter-clear,
.source-badge,
.dialog-close,
.dialog-prev,
.dialog-next {
  font-family: var(--font-sans);
  font-size: 12px;
  line-height: 16px;
  min-height: 32px;
  padding: 8px 12px;
  margin: 0;
  border: 1px solid var(--line);
  background: var(--bg-elev);
  color: var(--ink);
  border-radius: 0;
  cursor: pointer;
}

.filter-chip.is-active {
  border-color: var(--ink);
  background: var(--bg-inset);
}

.filter-clear { margin-top: 16px; }

.result-count {
  margin: 0;
  font-size: 12px;
  color: var(--ink-muted);
}

.matrix-wrap {
  overflow-x: auto;
  border: 1px solid var(--line);
  background: var(--bg-elev);
}

.matrix {
  width: 100%;
  border-collapse: collapse;
  background: var(--bg-elev);
}

.matrix th,
.matrix td {
  border: 1px solid var(--grid);
  padding: 8px 12px;
  vertical-align: top;
  text-align: left;
  font-size: 14px;
  line-height: 24px;
}

.matrix thead th {
  background: var(--bg-inset);
  position: sticky;
  top: 0;
  z-index: 2;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--ink-muted);
}

.matrix tbody tr[data-event-id] { cursor: pointer; }
.matrix tbody tr[data-event-id]:hover { background: var(--row-hover); }

.matrix tr[data-accent] td:first-child {
  box-shadow: inset 2px 0 0 var(--row-accent, var(--accent-fallback));
}

.matrix td.is-empty,
.meta.is-empty {
  color: var(--ink-faint);
  font-style: normal;
}

.title-en {
  font-size: 11px;
  line-height: 16px;
  color: var(--ink-muted);
  margin-top: 4px;
}

@media (max-width: 767px) {
  .matrix th:first-child,
  .matrix td:first-child {
    position: sticky;
    left: 0;
    z-index: 1;
    background: var(--bg-elev);
  }
  .matrix thead th:first-child { z-index: 3; background: var(--bg-inset); }
}

.record-list,
.source-ledger,
.colophon {
  border-top: 1px solid var(--line);
  padding-top: 16px;
}

.record-card {
  border: 1px solid var(--line);
  background: var(--bg-elev);
  padding: 16px;
  margin: 0 0 16px;
  border-radius: 0;
  box-shadow: none;
}

.record-card h3 {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 600;
  line-height: 24px;
}

.record-meta, .highlight, .footnote {
  margin: 0 0 8px;
  color: var(--ink-muted);
}

.highlight { color: var(--ink); }

.record-card .media-frame { margin: 16px 0; max-height: 240px; }
.record-card .media-frame img { max-height: 240px; }

.ledger-list { list-style: none; margin: 0; padding: 0; }
.ledger-item {
  border: 1px solid var(--line);
  padding: 16px;
  margin: 0 0 8px;
  background: var(--bg-elev);
}
.ledger-item .source-name { margin: 4px 0 8px; }
.cite-count { margin: 8px 0 0; font-size: 11px; color: var(--ink-muted); }
.cite-count.is-unused { color: var(--ink-faint); }

.source-badge-wrap { position: relative; display: inline-block; max-width: 100%; }

.source-badge {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  text-align: left;
  white-space: normal;
}

.source-badge .source-id { word-break: break-all; font-size: 11px; }

.source-badge.evidence-url {
  color: var(--approved-green);
  border-color: var(--approved-green);
  background: var(--approved-green-soft);
}

.source-badge.evidence-local {
  color: var(--charcoal);
  border-color: var(--charcoal);
}

.source-badge.evidence-missing {
  color: var(--evidence-red);
  border-color: var(--evidence-red);
  background: var(--evidence-red-soft);
  cursor: default;
}

.source-popover {
  position: absolute;
  z-index: 6;
  left: 0;
  top: calc(100% + 4px);
  min-width: 220px;
  max-width: 360px;
  padding: 16px;
  background: var(--bg-elev);
  border: 1px solid var(--line-strong);
  box-shadow: none;
}

.source-popover .quote,
.source-popover .locator,
.source-popover .kind,
.source-popover .url { margin: 0 0 8px; font-size: 12px; line-height: 16px; }

.media-chip {
  display: inline-block;
  font-size: 11px;
  line-height: 16px;
  padding: 4px 8px;
  border: 1px solid var(--line);
  border-radius: 0;
  color: var(--ink-muted);
}

.media-chip.photo {
  color: var(--approved-green);
  border-color: var(--approved-green);
  background: var(--approved-green-soft);
}

.media-chip.ai_visual {
  color: var(--pending-amber);
  border-color: var(--pending-amber);
  background: var(--pending-amber-soft);
}

.media-frame {
  position: relative;
  display: block;
  margin: 0;
  overflow: hidden;
  isolation: isolate;
  background: var(--bg-inset);
  border: 1px solid var(--line);
  border-radius: 0;
}

.media-frame > img {
  position: relative;
  z-index: 0;
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.media-placeholder {
  min-height: 160px;
  width: 100%;
  height: 100%;
  background:
    repeating-linear-gradient(
      -45deg,
      transparent,
      transparent 7px,
      var(--grid) 7px,
      var(--grid) 8px
    ),
    var(--bg-inset);
}

.ai-visual-badge {
  position: absolute;
  right: 8px;
  bottom: 8px;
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
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.28);
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}

@media (max-width: 767px) {
  .ai-visual-badge { font-size: 10px; }
}

.record-detail {
  width: min(720px, 100%);
  max-height: 90vh;
  padding: 0;
  border: 1px solid var(--line-strong);
  background: var(--bg-elev);
  color: var(--ink);
  border-radius: 0;
  box-shadow: none;
}

.record-detail::backdrop { background: var(--overlay); }

@media (max-width: 767px) {
  .record-detail {
    width: 100%;
    height: 100%;
    max-height: 100%;
  }
}

.dialog-chrome {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  padding: 16px;
  border-bottom: 1px solid var(--line);
}

.dialog-body { padding: 16px 16px 32px; overflow: auto; }
.dialog-body h2 { margin: 0 0 16px; font-size: 20px; line-height: 24px; }
.detail-table { width: 100%; border-collapse: collapse; margin: 16px 0; }
.detail-table th, .detail-table td {
  border: 1px solid var(--grid);
  padding: 8px 12px;
  text-align: left;
  vertical-align: top;
  font-size: 14px;
  line-height: 24px;
}
.detail-table th {
  width: 28%;
  background: var(--bg-inset);
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--ink-muted);
  font-weight: 600;
}

#detail-templates { display: none; }
.data-error {
  margin: 0;
  padding: 16px;
  color: var(--evidence-red);
  border: 1px solid var(--evidence-red);
  background: var(--evidence-red-soft);
}

.print-filter-note { display: none; margin: 8px 0 0; font-size: 12px; color: var(--ink-muted); }
.colophon { font-size: 11px; color: var(--ink-faint); }
.colophon p { margin: 0 0 8px; }

.matrix-empty td {
  text-align: center;
  color: var(--ink-faint);
  padding: 24px 12px;
}

:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}

body.dialog-open { overflow: hidden; }

.filter-hint { margin: 8px 0 0; font-size: 11px; color: var(--ink-faint); }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    transition: none !important;
    animation: none !important;
  }
}

.filter-chip,
.source-badge,
.record-card,
.dialog-close,
.dialog-prev,
.dialog-next,
.filter-clear {
  transition: border-color var(--duration-fast) var(--ease),
              background-color var(--duration-fast) var(--ease);
}

@media print {
  html, body { background: #fff; color: #111; }
  .skip-link, .filter-hint, .dialog-chrome, .filter-clear { display: none !important; }
  .print-filter-note { display: block !important; }
  .record-detail { display: none !important; }
  .ai-visual-badge {
    background: #141414 !important;
    color: #f4f2ef !important;
    border-color: #f4f2ef !important;
    opacity: 0.92;
  }
  .matrix th, .matrix td, .detail-table th, .detail-table td {
    border-color: #bbb;
  }
}
"""


JS = r"""
(function () {
  var dataNode = document.getElementById("aasds-data");
  var errorNode = document.getElementById("data-error");
  var data;
  try {
    data = JSON.parse(dataNode && dataNode.textContent ? dataNode.textContent : "");
    if (!data || typeof data !== "object") throw new Error("empty");
  } catch (err) {
    if (errorNode) errorNode.hidden = false;
    return;
  }

  function selectedValues(key) {
    return Array.prototype.map.call(
      document.querySelectorAll('.filter-group[data-filter-key="' + key + '"] .filter-chip.is-active'),
      function (el) { return el.getAttribute("data-value"); }
    );
  }

  function matchEl(el, filters) {
    return ["season", "district", "category", "media"].every(function (key) {
      var selected = filters[key];
      if (!selected.length) return true;
      return selected.indexOf(el.getAttribute("data-" + key)) !== -1;
    });
  }

  function closePopovers(exceptWrap) {
    document.querySelectorAll(".source-badge[aria-expanded='true']").forEach(function (btn) {
      if (exceptWrap && exceptWrap.contains(btn)) return;
      btn.setAttribute("aria-expanded", "false");
      var pop = btn.parentElement && btn.parentElement.querySelector(".source-popover");
      if (pop) pop.hidden = true;
    });
  }

  function applyFilters() {
    var filters = {
      season: selectedValues("season"),
      district: selectedValues("district"),
      category: selectedValues("category"),
      media: selectedValues("media")
    };
    var rows = document.querySelectorAll(".matrix tbody tr[data-event-id]");
    var cards = document.querySelectorAll(".record-card[data-event-id]");
    var visibleIds = [];
    rows.forEach(function (row) {
      var ok = matchEl(row, filters);
      row.hidden = !ok;
      if (ok) visibleIds.push(row.getAttribute("data-event-id"));
    });
    cards.forEach(function (card) {
      card.hidden = !matchEl(card, filters);
    });
    var n = visibleIds.length;
    var m = rows.length;
    var count = document.querySelector(".result-count");
    if (count) count.textContent = "显示 " + n + " / 共 " + m + " 条";
    var emptyRow = document.querySelector(".matrix-empty");
    if (emptyRow) emptyRow.hidden = n !== 0;
    updateLedger(visibleIds);
    updatePrintNote(filters, n, m);
    return visibleIds;
  }

  function updateLedger(visibleIds) {
    var vis = {};
    visibleIds.forEach(function (id) { vis[id] = true; });
    document.querySelectorAll(".ledger-item[data-source-id]").forEach(function (item) {
      var sid = item.getAttribute("data-source-id");
      var count = 0;
      document.querySelectorAll(".matrix tbody tr[data-event-id]").forEach(function (row) {
        if (!vis[row.getAttribute("data-event-id")]) return;
        var badge = row.querySelector(".source-badge[data-source-id]");
        if (badge && badge.getAttribute("data-source-id") === sid) count += 1;
      });
      var node = item.querySelector(".cite-count");
      if (!node) return;
      if (count === 0) {
        node.textContent = "未被引用";
        node.classList.add("is-unused");
      } else {
        node.textContent = "被 " + count + " 条可见事件引用";
        node.classList.remove("is-unused");
      }
    });
  }

  function updatePrintNote(filters, n, m) {
    var note = document.querySelector(".print-filter-note");
    if (!note) return;
    var active = filters.season.length + filters.district.length + filters.category.length + filters.media.length;
    if (!active) {
      note.hidden = true;
      note.textContent = "";
      return;
    }
    note.hidden = false;
    note.textContent = "打印范围：当前筛选结果 显示 " + n + " / 共 " + m + " 条";
  }

  document.querySelectorAll(".filter-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      var pressed = chip.getAttribute("aria-pressed") === "true";
      chip.setAttribute("aria-pressed", pressed ? "false" : "true");
      chip.classList.toggle("is-active", !pressed);
      applyFilters();
    });
  });

  var clearBtn = document.querySelector(".filter-clear");
  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      document.querySelectorAll(".filter-chip").forEach(function (chip) {
        chip.setAttribute("aria-pressed", "false");
        chip.classList.remove("is-active");
      });
      applyFilters();
    });
  }

  document.addEventListener("click", function (ev) {
    var wrap = ev.target.closest ? ev.target.closest(".source-badge-wrap") : null;
    var btn = ev.target.closest ? ev.target.closest(".source-badge[data-source-id]") : null;
    if (btn) {
      ev.preventDefault();
      ev.stopPropagation();
      var willOpen = btn.getAttribute("aria-expanded") !== "true";
      closePopovers(willOpen ? wrap : null);
      btn.setAttribute("aria-expanded", willOpen ? "true" : "false");
      var pop = wrap && wrap.querySelector(".source-popover");
      if (pop) pop.hidden = !willOpen;
      return;
    }
    closePopovers(null);
  });

  var dialog = document.getElementById("record-detail");
  var dialogBody = dialog ? dialog.querySelector(".dialog-body") : null;
  var lastFocus = null;
  var currentId = null;

  function visibleIds() {
    return Array.prototype.map.call(
      document.querySelectorAll(".matrix tbody tr[data-event-id]:not([hidden])"),
      function (row) { return row.getAttribute("data-event-id"); }
    );
  }

  function templateFor(id) {
    return document.querySelector('#detail-templates [data-detail-for="' + CSS.escape(id) + '"]');
  }

  function rowFor(id) {
    return document.querySelector('.matrix tbody tr[data-event-id="' + CSS.escape(id) + '"]');
  }

  function openDetail(id) {
    if (!dialog || !dialogBody) return;
    var tpl = templateFor(id);
    if (!tpl) return;
    lastFocus = document.activeElement;
    currentId = id;
    dialogBody.innerHTML = tpl.innerHTML;
    document.body.classList.add("dialog-open");
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    var closeBtn = dialog.querySelector(".dialog-close");
    if (closeBtn) closeBtn.focus();
  }

  function closeDetail() {
    if (!dialog) return;
    if (typeof dialog.close === "function" && dialog.open) dialog.close();
    else dialog.removeAttribute("open");
    document.body.classList.remove("dialog-open");
    var target = lastFocus && document.contains(lastFocus) ? lastFocus : rowFor(currentId);
    if (target && target.focus) target.focus();
    currentId = null;
  }

  function moveDetail(step) {
    var ids = visibleIds();
    if (!ids.length || !currentId) return;
    var idx = ids.indexOf(currentId);
    if (idx < 0) idx = 0;
    var next = ids[(idx + step + ids.length) % ids.length];
    openDetail(next);
  }

  document.querySelectorAll(".matrix tbody tr[data-event-id], .record-card[data-event-id]").forEach(function (el) {
    el.addEventListener("click", function (ev) {
      if (ev.target.closest && ev.target.closest(".source-badge-wrap, a, button")) return;
      openDetail(el.getAttribute("data-event-id"));
    });
    el.addEventListener("keydown", function (ev) {
      if (ev.target.closest && ev.target.closest(".source-badge, button, a")) return;
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        openDetail(el.getAttribute("data-event-id"));
      }
    });
  });

  if (dialog) {
    dialog.addEventListener("click", function (ev) {
      if (ev.target === dialog) closeDetail();
    });
    dialog.addEventListener("cancel", function (ev) {
      ev.preventDefault();
      closeDetail();
    });
    var prev = dialog.querySelector(".dialog-prev");
    var next = dialog.querySelector(".dialog-next");
    var closeBtn = dialog.querySelector(".dialog-close");
    if (prev) prev.addEventListener("click", function () { moveDetail(-1); });
    if (next) next.addEventListener("click", function () { moveDetail(1); });
    if (closeBtn) closeBtn.addEventListener("click", closeDetail);
    dialog.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        ev.preventDefault();
        closeDetail();
        return;
      }
      if (ev.key !== "Tab") return;
      var focusables = dialog.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])");
      var list = Array.prototype.filter.call(focusables, function (n) { return !n.disabled && n.offsetParent !== null; });
      if (!list.length) return;
      var first = list[0];
      var last = list[list.length - 1];
      if (ev.shiftKey && document.activeElement === first) {
        ev.preventDefault();
        last.focus();
      } else if (!ev.shiftKey && document.activeElement === last) {
        ev.preventDefault();
        first.focus();
      }
    });
  }

  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") closePopovers(null);
  });

  applyFilters();
})();
"""


FILTER_LABELS = {
    "season": "季节 / 篇章",
    "district": "空间",
    "category": "类型",
    "media": "媒体状态",
}

MATRIX_HEADERS = (
    "编号",
    "盛事",
    "季节 / 篇章",
    "时段",
    "空间",
    "类型",
    "入场",
    "媒体",
    "信源",
)


def render_filter_bar(events: Sequence[Mapping[str, Any]]) -> str:
    groups = []
    for key, label in FILTER_LABELS.items():
        chips = []
        for value in unique_values(events, key):
            chips.append(
                '<button type="button" class="filter-chip" data-value="%s" '
                'aria-pressed="false">%s</button>' % (esc(value), esc(value))
            )
        chip_html = "".join(chips) or '<span class="ink-faint">%s</span>' % esc(UNLABELED)
        groups.append(
            '<div class="filter-group" data-filter-key="%s">'
            '<span class="filter-group-label">%s</span>'
            '<div class="filter-chips">%s</div></div>'
            % (esc(key), esc(label), chip_html)
        )
    return (
        '<nav class="filter-bar span-12" id="filters" aria-label="快速筛选">'
        '<h2 class="section-title">快速筛选</h2>'
        '<div class="filter-groups">%s</div>'
        '<button type="button" class="filter-clear">清空筛选</button>'
        '<p class="filter-hint">同一组多选为并集，组与组之间为交集。筛选仅在已装载数据上即时裁剪。</p>'
        "</nav>"
        % "".join(groups)
    )


def row_data_attrs(event: Mapping[str, Any]) -> str:
    attrs = {
        "data-event-id": str(event.get("event_id")).strip(),
        "data-season": display_value(event.get("season")),
        "data-district": display_value(event.get("district")),
        "data-category": display_value(event.get("category")),
        "data-media": media_bucket(event),
    }
    accent = valid_accent(event.get("accent"))
    style = ""
    extra = ""
    if accent:
        style = ' style="--row-accent: %s"' % esc(accent)
        extra = ' data-accent="1"'
    attr_s = " ".join('%s="%s"' % (k, esc(v)) for k, v in attrs.items())
    return attr_s + extra + style


def render_matrix(
    events: Sequence[Mapping[str, Any]], sources_by_id: Mapping[str, Mapping[str, Any]]
) -> str:
    header = "".join("<th>%s</th>" % esc(h) for h in MATRIX_HEADERS)
    rows = []
    for event in events:
        kind = media_kind(event)
        eid = str(event.get("event_id")).strip()
        rows.append(
            "<tr %s tabindex=\"0\">"
            '<td class="event-id">%s</td>'
            "%s%s%s%s%s%s"
            "<td>%s</td>"
            "<td>%s</td>"
            "</tr>"
            % (
                row_data_attrs(event),
                esc(eid),
                render_title_cell(event),
                empty_cell(event.get("season")),
                empty_cell(event.get("date_range")),
                empty_cell(event.get("district")),
                empty_cell(event.get("category")),
                empty_cell(event.get("admission")),
                render_media_chip(kind),
                render_source_badge(event, sources_by_id, "matrix"),
            )
        )
    empty = (
        '<tr class="matrix-empty" hidden>'
        '<td colspan="9">无符合条件的记录</td></tr>'
    )
    return (
        '<section class="matrix-wrap span-12" aria-label="数据对比矩阵">'
        '<h2 class="section-title">数据对比矩阵</h2>'
        '<table class="matrix">'
        "<thead><tr>%s</tr></thead>"
        "<tbody>%s%s</tbody>"
        "</table></section>"
        % (header, "".join(rows), empty)
    )


def render_record_list(
    events: Sequence[Mapping[str, Any]], sources_by_id: Mapping[str, Mapping[str, Any]]
) -> str:
    cards = []
    for event in events:
        title = event_title(event)
        en = raw_text(event.get("title_en"))
        en_html = '<div class="title-en">%s</div>' % esc(en) if en else ""
        date_cls = " is-empty" if is_empty_value(event.get("date_range")) else ""
        dist_cls = " is-empty" if is_empty_value(event.get("district")) else ""
        highlight = raw_text(event.get("highlight"))
        highlight_html = (
            '<p class="highlight">%s</p>' % esc(highlight) if highlight else ""
        )
        cards.append(
            '<article class="record-card" %s tabindex="0">'
            "<h3>%s</h3>%s"
            '<p class="record-meta%s">%s</p>'
            '<p class="record-meta%s">%s</p>'
            "%s%s%s</article>"
            % (
                row_data_attrs(event),
                esc(title),
                en_html,
                date_cls,
                esc(display_value(event.get("date_range"))),
                dist_cls,
                esc(display_value(event.get("district"))),
                highlight_html,
                render_media_frame(event, title),
                render_source_badge(event, sources_by_id, "list"),
            )
        )
    return (
        '<section class="record-list span-8" aria-label="事件档案">'
        '<h2 class="section-title">事件档案</h2>%s</section>'
        % ("".join(cards) if cards else '<p class="footnote">暂无事件</p>')
    )


def cite_count_label(count: int) -> tuple[str, str]:
    if count <= 0:
        return "未被引用", " cite-count is-unused"
    return "被 %s 条可见事件引用" % count, " cite-count"


def render_ledger(
    sources: Sequence[Mapping[str, Any]], events: Sequence[Mapping[str, Any]]
) -> str:
    items = []
    for source in sources:
        sid = raw_text(source.get("source_id"))
        if not sid:
            continue
        name = raw_text(source.get("name")) or sid
        count = sum(
            1
            for ev in events
            if not is_empty_value(ev.get("source_ref"))
            and str(ev.get("source_ref")).strip() == sid
        )
        label, cls = cite_count_label(count)
        extras = []
        kind = raw_text(source.get("kind"))
        if kind:
            extras.append('<p class="kind">%s</p>' % esc(kind))
        locator = raw_text(source.get("locator"))
        if locator:
            extras.append('<p class="locator">%s</p>' % esc(locator))
        href = safe_href(source.get("url"))
        if href:
            extras.append(
                '<p class="url"><a href="%s" rel="noopener noreferrer">%s</a></p>'
                % (esc(href), esc(href))
            )
        items.append(
            '<li class="ledger-item" data-source-id="%s">'
            '<div class="source-id">%s</div>'
            '<div class="source-name">%s</div>'
            "%s"
            '<p class="%s">%s</p>'
            "</li>"
            % (esc(sid), esc(sid), esc(name), "".join(extras), cls.strip(), esc(label))
        )
    body = "".join(items) or '<p class="footnote">暂无信源</p>'
    return (
        '<aside class="source-ledger span-4" aria-label="信源台账">'
        '<h2 class="section-title">信源台账</h2>'
        '<ul class="ledger-list">%s</ul></aside>' % body
    )


def render_detail_fields(event: Mapping[str, Any], sources_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    kind = media_kind(event)
    rows = []
    fields = (
        ("编号", raw_text(event.get("event_id")) or "", False),
        ("盛事", event_title(event), is_empty_value(event.get("title")) and is_empty_value(event.get("event_id"))),
        ("英文标题", raw_text(event.get("title_en")) or "", True),
        ("季节 / 篇章", display_value(event.get("season")), is_empty_value(event.get("season"))),
        ("时段", display_value(event.get("date_range")), is_empty_value(event.get("date_range"))),
        ("空间", display_value(event.get("district")), is_empty_value(event.get("district"))),
        ("类型", display_value(event.get("category")), is_empty_value(event.get("category"))),
        ("入场", display_value(event.get("admission")), is_empty_value(event.get("admission"))),
        ("亮点", display_value(event.get("highlight")), is_empty_value(event.get("highlight"))),
    )
    for label, value, is_empty in fields:
        if label == "英文标题" and not raw_text(event.get("title_en")):
            continue
        cls = ' class="is-empty"' if is_empty else ""
        rows.append("<tr><th>%s</th><td%s>%s</td></tr>" % (esc(label), cls, esc(value)))
    rows.append("<tr><th>媒体</th><td>%s</td></tr>" % render_media_chip(kind))
    source = lookup_source(sources_by_id, event)
    if source:
        source_html = (
            '<div class="source-id">%s</div>'
            '<div class="source-name">%s</div>%s'
            % (
                esc(raw_text(source.get("source_id")) or ""),
                esc(raw_text(source.get("name")) or raw_text(source.get("source_id")) or ""),
                render_popover_fields(source),
            )
        )
    else:
        source_html = (
            '<span class="source-badge evidence-missing" role="status">%s</span>'
            % esc(SOURCE_MISSING)
        )
    rows.append("<tr><th>信源</th><td>%s</td></tr>" % source_html)
    title = event_title(event)
    return (
        "<h2>%s</h2>%s"
        '<table class="detail-table">%s</table>'
        % (esc(title), render_media_frame(event, title), "".join(rows))
    )


def render_detail_templates(
    events: Sequence[Mapping[str, Any]], sources_by_id: Mapping[str, Mapping[str, Any]]
) -> str:
    blocks = []
    for event in events:
        eid = str(event.get("event_id")).strip()
        blocks.append(
            '<div data-detail-for="%s">%s</div>'
            % (esc(eid), render_detail_fields(event, sources_by_id))
        )
    return '<div id="detail-templates" hidden>%s</div>' % "".join(blocks)


def render_masthead(meta: Mapping[str, Any]) -> str:
    pid = raw_text(meta.get("publication_id"))
    brand = raw_text(meta.get("brand_code"))
    title = publication_title(meta)
    subtitle = raw_text(meta.get("subtitle"))
    edition = raw_text(meta.get("edition"))
    cover = safe_image_src(meta.get("cover_image"))
    parts = []
    if pid:
        parts.append('<p class="publication-id">%s</p>' % esc(pid))
    if brand:
        parts.append('<p class="brand-code">%s</p>' % esc(brand))
    parts.append('<h1 class="dossier-title">%s</h1>' % esc(title))
    if subtitle:
        parts.append('<p class="subtitle">%s</p>' % esc(subtitle))
    if edition:
        parts.append('<p class="edition">%s</p>' % esc(edition))
    parts.append('<p class="print-filter-note" hidden></p>')
    text = '<div class="masthead-text">%s</div>' % "".join(parts)
    cover_html = ""
    classes = "dossier-masthead span-12"
    if cover:
        classes += " has-cover"
        cover_html = (
            '<figure class="media-frame photo masthead-cover">'
            '<img src="%s" alt="%s"></figure>' % (esc(cover), esc(title))
        )
    return '<header class="%s">%s%s</header>' % (classes, text, cover_html)


def render_colophon(meta: Mapping[str, Any], skipped: int) -> str:
    pid = raw_text(meta.get("publication_id"))
    notes = []
    if pid:
        notes.append("出版物编号 %s。" % pid)
    notes.append("皮肤 %s · 单文件离线档案。" % SKIN_ID)
    if skipped:
        notes.append("缺项：跳过无 event_id 的事件 %s 条。" % skipped)
    return (
        '<footer class="colophon span-12">'
        '<p class="footnote">%s</p></footer>' % esc("".join(notes))
    )


def render_html(data: Any) -> str:
    data = validate_data(data)
    meta = data["publication_meta"]
    source_idx = index_sources(data["sources"])
    events, skipped = usable_events(data["events"])
    sources_by_id = source_idx["by_id"]
    title = publication_title(meta)
    count = len(events)
    result = "显示 %s / 共 %s 条" % (count, count)
    body = "\n".join(
        [
            '<a class="skip-link" href="#filters">跳到筛选</a>',
            '<p class="data-error span-12" id="data-error" hidden>%s</p>' % esc(DATA_ERROR),
            '<div class="dossier-shell">',
            render_masthead(meta),
            render_filter_bar(events),
            '<p class="result-count span-12" aria-live="polite">%s</p>' % esc(result),
            render_matrix(events, sources_by_id),
            render_record_list(events, sources_by_id),
            render_ledger(source_idx["usable"], events),
            render_colophon(meta, skipped),
            "</div>",
            render_detail_templates(events, sources_by_id),
            "<dialog class=\"record-detail\" id=\"record-detail\" aria-labelledby=\"detail-title\">"
            '<div class="dialog-chrome">'
            '<button type="button" class="dialog-prev">%s上一条</button>'
            '<button type="button" class="dialog-next">下一条%s</button>'
            '<button type="button" class="dialog-close">关闭%s</button>'
            "</div>"
            '<div class="dialog-body"></div>'
            "</dialog>"
            % (ICON_PREV, ICON_NEXT, ICON_CLOSE),
            '<script type="application/json" id="aasds-data">%s</script>'
            % embed_json(data),
            "<script>%s</script>" % JS,
        ]
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-Hans">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "  <title>%s</title>\n"
        "  <style>%s</style>\n"
        "</head>\n"
        '<body class="skin-intelligence-dossier">\n'
        "%s\n"
        "</body>\n"
        "</html>\n" % (esc(title), CSS, body)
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
        description="Render an AASDS-001 intelligence dossier single-file HTML skin."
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
