"""AASDS-001 内容生产前置车间（inbox_preprocessor）。

流水线定位
----------
杂乱 Word / 纯文本稿件 + 本地照片扫描
    -> 段落级信源锁定（每个事件绑定可回溯的文件名 + 行号区间）
    -> 缺失字段诚实标注（UNSPECIFIED，绝不臆造）
    -> 缺图事件生成 AI 视觉提示词清单并打 ``ai_visual`` 诚实标签
    -> 自动调用 ``scripts/editorial_lookbook_skin.py`` 输出四端画册

红线（与总控指令包 #01 对齐）
--------------------------
1. 只读方式复用既有校验链与 ``editorial_lookbook_skin.py``，不修改任何现有脚本；
2. 编码显式：读取 ``utf-8-sig``，写入 ``utf-8``；
3. 子进程调用一律使用仓库内相对路径，规避 Windows PowerShell 5.1 中文路径管道乱码；
4. 零事实虚构：原文没有的字段一律 ``UNSPECIFIED``，缺图不得伪造实拍。

用法
----
    python scripts/inbox_preprocessor.py --input sandbox/inbox --photos sandbox/photos --out sandbox/out
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BRIDGE_DIR = ROOT / ".preprocess_bridge"

READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

TEXT_SUFFIXES = {".txt", ".md", ".markdown"}
DOCX_SUFFIXES = {".docx"}
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

UNSPECIFIED = "原文未标注"
AI_VISUAL_LABEL = "AI_VISUAL_PENDING"
REAL_PHOTO_LABEL = "REAL_PHOTO_LOCKED"

REQUIRED_FIELDS = ("date_range", "district", "highlight")

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("标题", "题目", "名称", "活动名称", "主题", "title"),
    "title_en": ("英文名", "英文标题", "英文", "title_en", "english"),
    "date_range": ("时间", "档期", "日期", "活动时间", "展期", "date", "date_range"),
    "district": ("地点", "片区", "区域", "场地", "位置", "location", "district"),
    "category": ("分类", "类型", "类别", "属性", "category"),
    "admission": ("政策", "参与政策", "门票", "报名", "参与方式", "admission"),
    "highlight": ("亮点", "简介", "内容", "看点", "说明", "介绍", "highlight"),
    "season": ("篇章", "季节", "栏目", "season"),
}

KEY_VALUE_RE = re.compile(r"^[\[【(（]?([^：:\s]{1,14})[\]】)）]?\s*(?:[：:]+|\s+)\s*(.+)$")
SEPARATOR_RE = re.compile(r"^[\s\-_=#*~·—─]{3,}$")
HEADING_RE = re.compile(r"^#{1,6}\s*")
BULLET_RE = re.compile(r"^(?:[*\-·•]+\s*|[一二三四五六七八九十]+[、.]\s*|\d+[.、)]\s*)")
SENTENCE_END_RE = re.compile(r"(?:[。！？!?]+|…+|\.{3,})[”’\"'」』）)]*|\.[”’\"'」』）)]*(?=\s|$|[^\x00-\x7f])")


# --------------------------------------------------------------------------- #
# 数据载体
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class SourceLine:
    """一行原始输入，保留文件名与行号用于信源回溯。"""

    source_file: str
    line_no: int
    text: str
    raw_text: str | None = None
    line_ending: str = "\n"
    source_key: str = ""


# --------------------------------------------------------------------------- #
# 一、输入采集与解析
# --------------------------------------------------------------------------- #
def read_docx_lines(path: Path) -> list[str]:
    """抽取 docx 段落与表格文本；表格双列行折叠为 ``键：值``。"""
    try:
        from docx import Document
    except ModuleNotFoundError as exc:  # pragma: no cover - 依赖缺失时的明确指引
        raise RuntimeError("缺少 python-docx，请先执行：python -m pip install python-docx Pillow") from exc

    document = Document(str(path))
    lines = [para.text for para in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if not any(cells):
                continue
            if len(cells) >= 2 and cells[0]:
                lines.append(f"{cells[0]}：{cells[1]}")
            else:
                lines.append(" | ".join(c for c in cells if c))
    return lines


def iter_input_files(input_path: Path) -> list[Path]:
    """接收单文件或目录，返回待处理的 Word / 文本清单。"""
    if input_path.is_file():
        suffix = input_path.suffix.lower()
        if suffix not in TEXT_SUFFIXES | DOCX_SUFFIXES:
            raise ValueError(f"不支持的输入类型：{input_path.name}（仅支持 docx/txt/md）")
        return [input_path]
    if not input_path.is_dir():
        raise FileNotFoundError(f"输入路径不存在：{input_path}")
    files = [
        p for p in sorted(input_path.rglob("*"))
        if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES | DOCX_SUFFIXES
    ]
    if not files:
        raise FileNotFoundError(f"目录内未找到 docx/txt/md 稿件：{input_path}")
    return files


def collect_source_lines(files: list[Path]) -> list[SourceLine]:
    """按文件顺序收集全部行，行号从 1 计，供信源锁定使用。"""
    bucket: list[SourceLine] = []
    name_counts = Counter(path.name for path in files)
    common_parent = Path(os.path.commonpath([str(path.resolve().parent) for path in files])) if files else None
    for path in files:
        source_name = path.resolve().relative_to(common_parent).as_posix() if name_counts[path.name] > 1 else path.name
        if path.suffix.lower() in DOCX_SUFFIXES:
            raw = [(text, "\n") for text in read_docx_lines(path)]
        else:
            with path.open(encoding=READ_ENCODING, newline="") as source:
                raw = []
                for line in source.read().splitlines(keepends=True):
                    text = line.splitlines()[0] if line.splitlines() else ""
                    raw.append((text, line[len(text):]))
        for idx, (text, ending) in enumerate(raw, 1):
            bucket.append(SourceLine(source_name, idx, text, text, ending, str(path.resolve())))
    return bucket


def clean_text(value: str) -> str:
    """清洗 Markdown 标题 / 序号 / 全角空格等杂乱排版痕迹。"""
    text = value.replace("\u3000", " ").strip()
    text = HEADING_RE.sub("", text)
    text = BULLET_RE.sub("", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" |\t")


def split_blocks(lines: list[SourceLine]) -> list[list[SourceLine]]:
    """以空行 / 分隔线 / 文件切换切块：一块 = 一个候选事件。"""
    blocks: list[list[SourceLine]] = []
    current: list[SourceLine] = []
    for line in lines:
        stripped = line.text.strip()
        switching_file = bool(current) and (
            (current[-1].source_key or current[-1].source_file) != (line.source_key or line.source_file)
        )
        if not stripped or SEPARATOR_RE.match(stripped) or switching_file:
            if current:
                blocks.append(current)
                current = []
            if not stripped or SEPARATOR_RE.match(stripped):
                continue
        cleaned = clean_text(line.text)
        current.append(SourceLine(
            line.source_file, line.line_no, cleaned,
            line.raw_text if line.raw_text is not None else line.text,
            line.line_ending, line.source_key,
        ))
    if current:
        blocks.append(current)
    return blocks


def normalise_key(raw: str) -> str:
    return re.sub(r"\s+", "", raw.strip().strip("[]【】()（）")).lower()


def field_of_key(raw: str) -> str | None:
    key = normalise_key(raw)
    for field, aliases in FIELD_ALIASES.items():
        if key in aliases:
            return field
    return None


def parse_block(block: list[SourceLine]) -> tuple[dict[str, str], list[SourceLine]]:
    """解析单块：命中别名的键值行进字段，其余进自由文本池。"""
    fields: dict[str, str] = {}
    free: list[SourceLine] = []
    for line in block:
        if not line.text:
            continue
        match = KEY_VALUE_RE.match(line.text)
        if match:
            target = field_of_key(match.group(1))
            if target:
                value = clean_text(match.group(2))
                if value and target not in fields:
                    fields[target] = value
                continue
        free.append(line)
    return fields, free


def prose_title(text: str) -> str:
    """Use the first complete sentence, or the first 18 characters if unfinished."""
    text = text.strip()
    match = SENTENCE_END_RE.search(text)
    title = text[:match.end()] if match else text[:18]
    return re.sub(r"\s+", " ", title).strip()


# --------------------------------------------------------------------------- #
# 二、事件构建 + 信源锁定
# --------------------------------------------------------------------------- #
def build_source(block: list[SourceLine], ordinal: int) -> dict[str, Any]:
    """为一块内容生成可回溯信源（文件名 + 行号区间 + 原文摘录）。"""
    first, last = block[0], block[-1]
    slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]", "", Path(first.source_file).stem)[:12] or "DOC"
    quote = " / ".join(line.text for line in block)[:160]
    return {
        "source_id": f"SRC-{slug}-{first.line_no:04d}-{ordinal:02d}",
        "name": f"{first.source_file} · 第{first.line_no}-{last.line_no}行",
        "kind": "local_file",
        "locator": f"{first.source_file}#L{first.line_no}-L{last.line_no}",
        "quote": quote,
    }


def build_events(
    blocks: list[list[SourceLine]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """把文本块转换成事件、信源、逐事件缺口清单，以及被跳过的标题块记录。"""
    events: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for ordinal, block in enumerate(blocks, 1):
        fields, free = parse_block(block)
        prose = not fields
        raw_paragraph = "".join(
            (line.raw_text if line.raw_text is not None else line.text)
            + (line.line_ending if index < len(block) - 1 else "")
            for index, line in enumerate(block)
        ) if prose else ""
        heading = (block[0].text or raw_paragraph.strip()) if len(block) == 1 else ""
        if prose and heading and len(heading) <= 15 and not any(
            unicodedata.category(char).startswith("P") for char in heading
        ):
            skipped.append({
                "source_file": block[0].source_file,
                "line_no": block[0].line_no,
                "text": block[0].text[:60],
                "reason": "章节标题或孤立标注行",
            })
            continue
        if prose:
            title = prose_title(raw_paragraph)
            highlight = raw_paragraph
        else:
            # 保持结构化块原有的清洗、标题和亮点规则。
            block = [line for line in block if line.text]
            title = clean_text(fields.get("title", ""))
            if not title and free:
                title = clean_text(free.pop(0).text)
            if not title:
                title = prose_title(next(iter(fields.values())))
            title = title[:60]

            highlight = fields.get("highlight")
            if not highlight:
                # 不把排版痕迹当成结构化事件的事实亮点。
                for item in free:
                    text = clean_text(item.text).strip()
                    if len(text) >= 8 and not text.startswith(("（", "(", "备注", "注")):
                        highlight = text[:160]
                        break
            if not highlight:
                highlight = UNSPECIFIED

        source = build_source(block, ordinal)
        sources.append(source)

        missing = [field for field in REQUIRED_FIELDS if not fields.get(field) and not (prose and field == "highlight")]
        if highlight == UNSPECIFIED and "highlight" not in missing:
            missing.append("highlight")
        event = {
            "event_id": f"EVT-{len(events) + 1:02d}",
            "title": title,
            "title_en": fields.get("title_en", ""),
            "date_range": fields.get("date_range") or UNSPECIFIED,
            "district": fields.get("district") or UNSPECIFIED,
            "highlight": highlight,
            "category": fields.get("category") or UNSPECIFIED,
            "admission": fields.get("admission") or UNSPECIFIED,
            "season": fields.get("season") or f"篇章 {len(events) + 1:02d}",
            "source_ref": source["source_id"],
            "media_status": "none",
            "ai_visual": False,
            "ai_visual_label": "",
        }
        events.append(event)
        gaps.append({
            "event_id": event["event_id"],
            "title": title,
            "missing_fields": [{"field": f, "status": UNSPECIFIED} for f in missing],
            "source_ref": source["source_id"],
        })

    return events, sources, gaps, skipped


# --------------------------------------------------------------------------- #
# 三、本地照片绑定 + AI 视觉提示词
# --------------------------------------------------------------------------- #
def scan_photos(photos_dir: Path | None) -> list[Path]:
    if photos_dir is None or not photos_dir.is_dir():
        return []
    return sorted(
        (p for p in photos_dir.rglob("*") if p.is_file() and p.suffix.lower() in PHOTO_SUFFIXES),
        key=lambda p: p.name,
    )


def _index_hit(stem: str, ordinal: int) -> bool:
    """仅对纯序号命名的照片生效（如 01.jpg / 03-cover），含中文名的照片按标题语义匹配。"""
    if re.search(r"[\u4e00-\u9fa5]", stem):
        return False
    return bool(re.match(rf"^0*{ordinal}(?:[_\-\s.。]|$)", stem)) or bool(re.search(rf"[_\-]{ordinal}$", stem))


def _title_hit(stem: str, title: str) -> bool:
    tokens = [t for t in re.findall(r"[\u4e00-\u9fa5]{2,}", title)]
    return any(token in stem for token in tokens)


def bind_media(
    events: list[dict[str, Any]], photos: list[Path],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """照片绑定三轮：标题关键词 -> 纯序号文件名 -> 无匹配转 AI 视觉占位。

    不做「剩余照片顺序硬补」：语义不明的照片宁可不绑定，避免制造虚假对应关系。
    """
    remaining = list(photos)
    assigned: dict[str, Path] = {}

    def take(predicate) -> Path | None:
        hit = next((p for p in remaining if predicate(p)), None)
        if hit is not None:
            remaining.remove(hit)
        return hit

    for event in events:
        hit = take(lambda p, e=event: _title_hit(p.stem, e["title"]))
        if hit is not None:
            assigned[event["event_id"]] = hit

    for ordinal, event in enumerate(events, 1):
        if event["event_id"] in assigned:
            continue
        hit = take(lambda p, o=ordinal: _index_hit(p.stem, o))
        if hit is not None:
            assigned[event["event_id"]] = hit

    prompts: list[dict[str, Any]] = []
    for ordinal, event in enumerate(events, 1):
        hit = assigned.get(event["event_id"])
        if hit is not None:
            event["image"] = hit.name
            event["media_status"] = "real_photo"
            event["ai_visual"] = False
            event["ai_visual_label"] = REAL_PHOTO_LABEL
            continue
        event["media_status"] = "ai_visual_pending"
        event["ai_visual"] = True
        event["ai_visual_label"] = AI_VISUAL_LABEL
        prompts.append(build_visual_prompt(event, ordinal))

    return events, prompts, [p.name for p in remaining]


def build_visual_prompt(event: dict[str, Any], ordinal: int) -> dict[str, Any]:
    """缺图事件只产出「待生成」提示词，绝不伪造实拍。"""
    district = event["district"] if event["district"] != UNSPECIFIED else "地点信息缺失，以素材实拍为准"
    category = event["category"] if event["category"] != UNSPECIFIED else "活动纪实"
    return {
        "event_id": event["event_id"],
        "title": event["title"],
        "status": "PENDING_NOT_GENERATED",
        "honesty_label": AI_VISUAL_LABEL,
        "review_required": True,
        "prompt_zh": (
            f"为《{event['title']}》生成 {ordinal:02d} 号图版：{district}，主题为{category}。"
            "纪实摄影风格，16:10 横幅构图，自然光，真实场景质感，保留空间纵深与人物远景。"
        ),
        "negative_prompt": "禁止文字水印、禁止虚构官方徽标、禁止可识别人物正脸特写、禁止过度合成感",
        "notes": "该事件原始素材无实景照片，画册暂以矢量图版占位，发布前需补拍或经人工复核后替换。",
    }


# --------------------------------------------------------------------------- #
# 四、画册渲染调用（相对路径 + 中文路径桥接）
# --------------------------------------------------------------------------- #
def _repo_relative(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def _under_root(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT)
        return True
    except ValueError:
        return False


def _invoke_skin(data_rel: str, out_rel: str, media_rel: str | None, push_feishu: bool) -> dict[str, Any]:
    command = [sys.executable, "scripts/editorial_lookbook_skin.py", "--data", data_rel, "--out", out_rel]
    if media_rel:
        command += ["--media-dir", media_rel]
    if push_feishu:
        command.append("--feishu")
    proc = subprocess.run(
        command, cwd=str(ROOT), capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"editorial_lookbook_skin 执行失败（exit={proc.returncode}）：{proc.stderr.strip() or proc.stdout.strip()}")
    return json.loads(proc.stdout)


def run_lookbook_skin(
    data_json: Path,
    lookbook_out: Path,
    media_dir: Path | None,
    push_feishu: bool = False,
) -> dict[str, Any]:
    """调用画册皮肤；路径落在仓库外时经仓库内桥接目录执行后回填。"""
    in_repo = _under_root(data_json) and _under_root(lookbook_out) and (media_dir is None or _under_root(media_dir))
    if in_repo:
        return _invoke_skin(
            _repo_relative(data_json), _repo_relative(lookbook_out),
            _repo_relative(media_dir) if media_dir else None, push_feishu,
        )

    shutil.rmtree(BRIDGE_DIR, ignore_errors=True)
    BRIDGE_DIR.mkdir(parents=True, exist_ok=True)
    staged_data = BRIDGE_DIR / "publication_data.json"
    shutil.copyfile(data_json, staged_data)
    staged_media = None
    if media_dir is not None and media_dir.is_dir():
        staged_media = BRIDGE_DIR / "photos"
        shutil.copytree(media_dir, staged_media)
    staged_out = BRIDGE_DIR / "lookbook"
    result = _invoke_skin(
        _repo_relative(staged_data), _repo_relative(staged_out),
        _repo_relative(staged_media) if staged_media else None, push_feishu,
    )

    lookbook_out.mkdir(parents=True, exist_ok=True)
    for produced in staged_out.iterdir():
        shutil.copy2(produced, lookbook_out / produced.name)
    result["artifacts"] = {
        key: str((lookbook_out / Path(value).name).resolve())
        for key, value in result.get("artifacts", {}).items()
    }
    shutil.rmtree(BRIDGE_DIR, ignore_errors=True)
    return result


# --------------------------------------------------------------------------- #
# 五、主流程
# --------------------------------------------------------------------------- #
def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding=WRITE_ENCODING)
    return path


def _render_source_report(sources: list[dict[str, Any]], gaps: list[dict[str, Any]]) -> str:
    lines = ["# 信源锁定报告", "", f"- 信源条目：{len(sources)}", f"- 事件条目：{len(gaps)}", ""]
    for source in sources:
        lines.append(f"## {source['source_id']}")
        lines.append(f"- 定位：`{source['locator']}`")
        lines.append(f"- 别名：{source['name']}")
        lines.append(f"- 原文摘录：{source['quote']}")
        lines.append("")
    return "\n".join(lines)


def _render_prompt_report(prompts: list[dict[str, Any]]) -> str:
    if not prompts:
        return "# AI 视觉提示词清单\n\n本次输入所有事件均已匹配本地实拍照片，无需生成 AI 提示词。\n"
    lines = ["# AI 视觉提示词清单（全部待生成，未经人工复核不得发布）", ""]
    for idx, prompt in enumerate(prompts, 1):
        lines.extend([
            f"## {idx:02d} · {prompt['event_id']} {prompt['title']}",
            f"- 状态：`{prompt['status']}`",
            f"- 诚实标签：`{prompt['honesty_label']}`",
            f"- 提示词：{prompt['prompt_zh']}",
            f"- 反向提示：{prompt['negative_prompt']}",
            f"- 备注：{prompt['notes']}",
            "",
        ])
    return "\n".join(lines)


def preprocess(
    input_path: Path,
    photos_dir: Path | None,
    out_dir: Path,
    *,
    title: str | None = None,
    publication_id: str | None = None,
    push_feishu: bool = False,
    skip_render: bool = False,
) -> dict[str, Any]:
    """执行完整前置车间流程并返回结构化报告。"""
    files = iter_input_files(input_path)
    lines = collect_source_lines(files)
    blocks = split_blocks(lines)
    events, sources, gaps, skipped = build_events(blocks)
    if not events:
        raise RuntimeError("未从输入稿件中解析出任何可用事件，请检查稿件结构（需含标题行）")

    photos = scan_photos(photos_dir)
    events, prompts, unbound_photos = bind_media(events, photos)

    digest = hashlib.sha1(str(input_path).encode("utf-8")).hexdigest()[:8].upper()
    publication_meta = {
        "publication_id": publication_id or f"PREFAB-{digest}",
        "title": title or f"{input_path.stem if input_path.is_file() else input_path.name} · 前置车间画册",
        "brand_code": "AASDS-001",
        # 把 AI 视觉待补数量写进版次，使「缺图」在四端画册封面即可见，不允许无声占位
        "edition": "INBOX PREPROCESSOR EDITION"
        + (f" · AI视觉待补 {len(prompts)} 件" if prompts else " · 配图齐备"),
    }
    if photos:
        publication_meta["cover_image"] = next((e["image"] for e in events if e.get("image")), "")

    payload = {"publication_meta": publication_meta, "sources": sources, "events": events}

    pre_dir = out_dir / "preprocessed"
    data_json = _write_json(pre_dir / "publication_data.json", payload)
    source_json = _write_json(pre_dir / "source_lock_report.json", {"sources": sources, "gaps": gaps})
    prompt_json = _write_json(pre_dir / "ai_visual_prompts.json", {"prompts": prompts})
    (pre_dir / "source_lock_report.md").write_text(_render_source_report(sources, gaps), encoding=WRITE_ENCODING)
    (pre_dir / "ai_visual_prompts.md").write_text(_render_prompt_report(prompts), encoding=WRITE_ENCODING)

    lookbook: dict[str, Any] = {}
    if not skip_render:
        lookbook = run_lookbook_skin(data_json, out_dir / "lookbook", photos_dir if photos else None, push_feishu)

    report = {
        "stage": "inbox_preprocessor",
        "publication": publication_meta,
        "inputs": {
            "source_files": [p.name for p in files],
            "photos_scanned": len(photos),
            "raw_lines": len(lines),
            "blocks": len(blocks),
            "skipped_blocks": len(skipped),
            "unbound_photos": unbound_photos,
        },
        "counts": {
            "events": len(events),
            "sources": len(sources),
            "real_photo_bound": sum(1 for e in events if e["media_status"] == "real_photo"),
            "ai_visual_pending": len(prompts),
            "fields_missing_total": sum(len(g["missing_fields"]) for g in gaps),
        },
        "events": [
            {
                "event_id": e["event_id"],
                "title": e["title"],
                "source_ref": e["source_ref"],
                "media_status": e["media_status"],
                "ai_visual": e["ai_visual"],
                "ai_visual_label": e["ai_visual_label"],
            }
            for e in events
        ],
        "gaps": gaps,
        "lookbook": {
            "decision": lookbook.get("decision"),
            "events_count": lookbook.get("events_count"),
            "artifacts": lookbook.get("artifacts", {}),
        },
        "artifacts": {
            "publication_data": str(data_json.resolve()),
            "source_lock_report": str(source_json.resolve()),
            "source_lock_report_md": str((pre_dir / "source_lock_report.md").resolve()),
            "ai_visual_prompts": str(prompt_json.resolve()),
            "ai_visual_prompts_md": str((pre_dir / "ai_visual_prompts.md").resolve()),
        },
        "guardrails": [
            "未修改任何既有校验器与 editorial_lookbook_skin.py",
            "缺失字段统一标注「原文未标注」，不做补全推断",
            "缺图事件仅产出待生成提示词，画册以矢量图版占位",
            "子进程调用使用仓库内相对路径，规避中文路径管道乱码",
        ],
    }
    report_path = _write_json(out_dir / "preprocess_report.json", report)
    report["artifacts"]["preprocess_report"] = str(report_path.resolve())
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AASDS-001 内容生产前置车间：杂乱稿件 → 信源锁定 → AI 视觉提示词 → 四端画册")
    parser.add_argument("--input", required=True, help="杂乱稿件文件或目录（docx/txt/md）")
    parser.add_argument("--photos", default=None, help="本地照片目录（可选）")
    parser.add_argument("--out", default=str(ROOT / "sandbox" / "out"), help="输出目录")
    parser.add_argument("--title", default=None, help="画册标题（缺省按输入名生成）")
    parser.add_argument("--publication-id", default=None, help="指定 publication_id")
    parser.add_argument("--feishu", action="store_true", help="推送移动端摘要到飞书")
    parser.add_argument("--skip-render", action="store_true", help="只做前置清洗，不渲染画册")
    args = parser.parse_args(argv)

    report = preprocess(
        Path(args.input), Path(args.photos) if args.photos else None, Path(args.out),
        title=args.title, publication_id=args.publication_id,
        push_feishu=args.feishu, skip_render=args.skip_render,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
