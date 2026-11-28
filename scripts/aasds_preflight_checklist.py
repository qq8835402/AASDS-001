#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 出版前校对与素材缺口清单生成器。

CLI:
    python scripts/aasds_preflight_checklist.py --input <json_path> --output <checklist_md_path>

本工具只读取出版物 JSON、写出给编辑/助理核对的 Markdown 清单，不导入
已封存的皮肤、路由器或媒体打包器。分类规则与封存皮肤保持一致：

- 空值：None、缺字段、空白，或字面量「原文未标注」。
- 可用事件：字典且 event_id 非空；可用信源：字典且 source_id 非空。
- 媒体分类（ai_visual_label 不是分类依据）：
  * ai_visual：ai_visual 为真（接受布尔或字符串 "true"/"false"），
    或 media_status == "ai_visual_pending"；
  * 否则 photo：存在可绑定的安全图片（data:image/... 或本地相对路径），
    且符合皮肤 media_kind 的判定（ai_visual 显式为假、或
    media_status == "real_photo"、或二者均为空）；
  * 否则 media-none。
- photo 计数：以 data:image/ 且含 ";base64," 计为已内联；其余安全
  相对路径计为相对路径。http(s)、协议相对 // 等外链不计入已内联，
  列入「拦截/外链」提醒。皮肤会拒绝此类 src，因此该类事件通常会落入
  media-none 或 ai_visual 待补图——与将渲染结果一致。
- 假设（与皮肤一致）：仅有图片但 ai_visual 未设为假、且 media_status
  既不是 real_photo 也不是空（例如 "none"）时，归为 media-none。
- 概览中空的 publication_id / title / edition 显示为「未标注」，不编造。
- 列表标题回退与皮肤相同：有 title 用 title，否则用 event_id。
- 仅当输入文件不可读、不是合法 JSON、或根节点不是对象时，CLI 以
  非零状态退出。缺少 publication_meta / sources / events 键时分别按
  {} / [] 降级处理，仍写出可读清单并以 0 退出。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


TOOL_ID = "aasds_preflight_checklist"
TOOL_VERSION = "1.0"
EMPTY_LITERAL = "原文未标注"
UNLABELED = "未标注"
NO_GAP = "无缺口"
NO_EMPTY = "无空值"
NO_PENDING = "无待补图"
NO_NONE = "无"
NO_INTERCEPT = "无外链或非法路径"
INTERCEPT_NOTE = "请人工改回本地相对路径或 Base64 内联，离线皮肤不会加载外链。"
GAP_REMINDER = "请人工补齐一手信源。"
EMPTY_FIELDS = ("season", "district", "category", "admission", "date_range")


def is_empty_value(value: Any) -> bool:
    """Match the sealed skins: None, blank, or the literal 原文未标注."""
    if value is None:
        return True
    text = str(value).strip()
    return (not text) or text == EMPTY_LITERAL


def raw_text(value: Any) -> Optional[str]:
    if is_empty_value(value):
        return None
    return str(value).strip()


def display_value(value: Any) -> str:
    """Overview / label display: empty optional fields become 未标注."""
    return UNLABELED if is_empty_value(value) else str(value).strip()


def as_bool(value: Any) -> Optional[bool]:
    """Accept bool or the strings 'true' / 'false' (case-insensitive)."""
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
    """Return a src the sealed skins would accept, else None."""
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


def is_inlined_base64(value: Any) -> bool:
    if is_empty_value(value):
        return False
    text = str(value).strip()
    lowered = text.lower()
    return lowered.startswith("data:image/") and ";base64," in lowered


def is_local_relative_image(value: Any) -> bool:
    """Non-empty local relative path (not a data URI, not a remote URL)."""
    src = safe_image_src(value)
    if not src:
        return False
    return not src.strip().lower().startswith("data:")


def is_illegal_or_remote_image(value: Any) -> bool:
    """http(s), protocol-relative, non-image data:, javascript:, or absolute /."""
    if is_empty_value(value):
        return False
    if is_inlined_base64(value) or is_local_relative_image(value):
        return False
    src = str(value).strip()
    lowered = src.lower()
    if lowered.startswith("data:image/"):
        # data:image without ;base64, is unusual; still not a remote URL.
        return False
    if "://" in src or lowered.startswith("//") or lowered.startswith("javascript:"):
        return True
    if lowered.startswith("data:"):
        return True
    if src.startswith("/"):
        return True
    return False


def media_kind(event: Mapping[str, Any]) -> str:
    """Return ai_visual, photo, or media-none (same as sealed media_kind)."""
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
    """Same fallback as the sealed skins: title, else event_id."""
    title = raw_text(event.get("title"))
    if title:
        return title
    eid = raw_text(event.get("event_id"))
    return eid if eid else UNLABELED


def event_id_text(event: Mapping[str, Any]) -> str:
    eid = raw_text(event.get("event_id"))
    return eid if eid else UNLABELED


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


def lookup_source(
    sources_by_id: Mapping[str, Mapping[str, Any]], event: Mapping[str, Any]
) -> Optional[Mapping[str, Any]]:
    ref = event.get("source_ref")
    if is_empty_value(ref):
        return None
    return sources_by_id.get(str(ref).strip())


def _as_meta(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def normalize_document(data: Any) -> dict:
    """Coerce a parseable object into a safe publication document.

    Missing or mistyped publication_meta / sources / events become
    {} / [] rather than aborting. The root must still be a dict.
    """
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    return {
        "publication_meta": _as_meta(data.get("publication_meta")),
        "sources": _as_list(data.get("sources")),
        "events": _as_list(data.get("events")),
    }


def collect_report(data: Any) -> dict:
    """Build a deterministic report dict from publication JSON."""
    doc = normalize_document(data)
    meta = doc["publication_meta"]
    events, skipped = usable_events(doc["events"])
    source_idx = index_sources(doc["sources"])
    sources_by_id = source_idx["by_id"]

    photos: list = []
    photo_inlined: list = []
    photo_relative: list = []
    photo_other: list = []
    ai_with_image: list = []
    ai_pending: list = []
    media_none: list = []
    intercepts: list = []
    evidence_gaps: list = []
    empty_fields = {key: [] for key in EMPTY_FIELDS}

    for event in events:
        kind = media_kind(event)
        image = event.get("image")
        if is_illegal_or_remote_image(image):
            intercepts.append(event)

        if kind == "ai_visual":
            if safe_image_src(image):
                ai_with_image.append(event)
            else:
                ai_pending.append(event)
        elif kind == "photo":
            photos.append(event)
            if is_inlined_base64(image):
                photo_inlined.append(event)
            elif is_local_relative_image(image):
                photo_relative.append(event)
            else:
                photo_other.append(event)
        else:
            media_none.append(event)

        source = lookup_source(sources_by_id, event)
        if source is None:
            evidence_gaps.append(event)

        for key in EMPTY_FIELDS:
            if is_empty_value(event.get(key)):
                empty_fields[key].append(event)

    return {
        "publication_id": display_value(meta.get("publication_id")),
        "title": display_value(meta.get("title")),
        "edition": display_value(meta.get("edition")),
        "event_count": len(events),
        "source_count": len(source_idx["usable"]),
        "skipped_events": skipped,
        "photos": photos,
        "photo_inlined": photo_inlined,
        "photo_relative": photo_relative,
        "photo_other": photo_other,
        "ai_with_image": ai_with_image,
        "ai_pending": ai_pending,
        "media_none": media_none,
        "intercepts": intercepts,
        "evidence_gaps": evidence_gaps,
        "empty_fields": empty_fields,
    }


def _item_line(event: Mapping[str, Any]) -> str:
    return "- `%s` %s" % (event_id_text(event), event_title(event))


def _item_block(events: Sequence[Mapping[str, Any]], empty_label: str) -> str:
    if not events:
        return empty_label
    return "\n".join(_item_line(event) for event in events)


def _gap_line(event: Mapping[str, Any]) -> str:
    ref = event.get("source_ref")
    eid = event_id_text(event)
    title = event_title(event)
    if is_empty_value(ref):
        reason = "source_ref 缺失"
    else:
        reason = "source_ref 无法反查：`%s`" % str(ref).strip()
    return "- `%s` %s（%s）" % (eid, title, reason)


def _field_block(events: Sequence[Mapping[str, Any]]) -> str:
    if not events:
        return NO_EMPTY
    return "\n".join("- `%s`" % event_id_text(event) for event in events)


def build_checklist(data: Any) -> str:
    """Return deterministic Markdown text for a publication document."""
    report = collect_report(data)
    lines = [
        "# AASDS-001 出版前校对与缺口清单",
        "",
        "由 `%s` v%s 生成。清单正文不含动态时间戳。"
        % (TOOL_ID, TOOL_VERSION),
        "",
        "空值规则：字段为空白或「%s」时按空值处理，概览显示为「%s」。"
        % (EMPTY_LITERAL, UNLABELED),
        "仅无法读取或非法 JSON 会中断；缺字段的可解析文档仍会输出可读清单。",
        "",
        "## 出版概览",
        "",
        "| 字段 | 值 |",
        "| --- | --- |",
        "| publication_id | %s |" % report["publication_id"],
        "| title | %s |" % report["title"],
        "| edition | %s |" % report["edition"],
        "| 总事件数 | %s |" % report["event_count"],
        "| 总信源数 | %s |" % report["source_count"],
        "",
        "## 视觉素材对账表",
        "",
        "### photo",
        "",
        "- 计数：%s" % len(report["photos"]),
        "- 已内联 Base64：%s" % len(report["photo_inlined"]),
        "- 相对路径：%s" % len(report["photo_relative"]),
        "",
        "### ai_visual",
        "",
        "- 计数：%s" % (len(report["ai_with_image"]) + len(report["ai_pending"])),
        "- 有图：%s" % len(report["ai_with_image"]),
        "- is-pending 待补图：%s" % len(report["ai_pending"]),
        "",
        "#### is-pending 待补图清单",
        "",
        _item_block(report["ai_pending"], NO_PENDING),
        "",
        "### media-none",
        "",
        "- 计数：%s" % len(report["media_none"]),
        "",
        "#### 无配图清单",
        "",
        _item_block(report["media_none"], NO_NONE),
        "",
        "### 拦截/外链",
        "",
        _item_block(report["intercepts"], NO_INTERCEPT),
    ]
    if report["intercepts"]:
        lines.extend(["", INTERCEPT_NOTE])
    if report["photo_other"]:
        lines.extend(
            [
                "",
                "#### photo 非标准图片（未计入已内联或相对路径）",
                "",
                _item_block(report["photo_other"], NO_NONE),
            ]
        )
    lines.extend(
        [
            "",
            "## 证据溯源缺口清单",
            "",
            "以下事件缺少 source_ref，或 source_ref 无法在 sources[] 中反查。",
            "",
            (
                "\n".join(_gap_line(event) for event in report["evidence_gaps"])
                if report["evidence_gaps"]
                else NO_GAP
            ),
            "",
            GAP_REMINDER if report["evidence_gaps"] else "",
            "",
            "## 字段空值提醒",
            "",
            "下列字段仍为空或「%s」，便于出刊前最后核验。" % EMPTY_LITERAL,
            "",
        ]
    )
    for key in EMPTY_FIELDS:
        lines.extend(
            [
                "### %s" % key,
                "",
                _field_block(report["empty_fields"][key]),
                "",
            ]
        )
    text = "\n".join(lines).rstrip() + "\n"
    # Collapse accidental triple blank lines from optional reminder.
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text


def load_input(input_path: Any) -> dict:
    """Read JSON with utf-8-sig. Hard-fail only when unreadable or not an object."""
    in_path = Path(input_path)
    if not in_path.is_file():
        raise FileNotFoundError("input file not found: %s" % in_path)
    with in_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    return data


def write_checklist(input_path: Any, output_path: Any) -> dict:
    """Load JSON, build the Markdown checklist, write utf-8 without BOM."""
    data = load_input(input_path)
    markdown = build_checklist(data)
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(markdown)
    return {"output": str(out_path), "markdown": markdown}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a Markdown pre-publication checklist from AASDS-001 JSON "
            "for editors and assistants."
        )
    )
    parser.add_argument("--input", required=True, help="Path to AASDS-001 JSON")
    parser.add_argument(
        "--output",
        required=True,
        help="Path to write the Markdown checklist (parents created if needed)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = write_checklist(args.input, args.output)
        print("wrote: %s" % result["output"], file=sys.stderr)
        return 0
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


if __name__ == "__main__":
    sys.exit(main())
