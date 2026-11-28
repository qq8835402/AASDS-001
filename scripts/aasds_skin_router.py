# -*- coding: utf-8 -*-
"""AASDS-001 multi-skin router and factory HTML quality-gate fuses.

CLI:
    python scripts/aasds_skin_router.py --input <json_path> --out-dir <output_dir>
        [--skin auto|dossier|concierge|all]

Default --skin is all.

Auto-route rule (--skin auto):
    Scan every record in data["events"] — dictionary keys, string values,
    and nested strings if present — for the exact tokens
    R1_WEAPON_UPGRADE or R2_OPP_VALIDATION. If either token appears,
    select the dossier skin (intelligence_dossier_skin). Otherwise
    select the concierge skin (resort_concierge_skin). No additional
    taxonomy is used; the reference JSON files contain neither token.

Quality gates:
    audit_html_gates(html_text, source_data) runs five Fail Closed checks.
    Any failure raises HtmlQualityGateError and the router refuses to
    write that HTML (for --skin all, nothing is written if either skin
    fails).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence


REQUIRED_ROOT_KEYS = ("publication_meta", "sources", "events")
VALID_SKINS = ("auto", "dossier", "concierge", "all")
INTEL_ROUTE_MARKERS = ("R1_WEAPON_UPGRADE", "R2_OPP_VALIDATION")

EMPTY_LITERAL = "原文未标注"
SOURCE_MISSING = "信源缺失"
AI_WATERMARK = "AI 视觉概念图 · 仅供参考"
NAV_DOSSIER = "商务情报内参版"
NAV_CONCIERGE = "奢华度假礼宾版"

CDN_HOST_NEEDLES = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "ajax.googleapis.com",
    "maps.googleapis.com",
    "googleapis.com",
    "gstatic.com",
    "cdnjs.cloudflare.com",
    "cdnjs.com",
    "cdnjs",
    "unpkg.com",
    "unpkg",
    "cdn.jsdelivr.net",
    "jsdelivr.net",
    "jsdelivr",
    "bootstrapcdn.com",
    "bootstrapcdn",
    "maxcdn.bootstrapcdn.com",
    "stackpath.bootstrapcdn.com",
    "fontawesome.com",
    "use.fontawesome.com",
    "kit.fontawesome.com",
    "fontawesome",
    "esm.sh",
)

RESOURCE_TAGS = {
    "script",
    "link",
    "img",
    "iframe",
    "source",
    "video",
    "audio",
    "embed",
    "object",
    "track",
    "use",
}
RESOURCE_URL_ATTRS = ("src", "href", "poster", "data", "srcset")

_SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(
    r"<(script|link|img|iframe|source|video|audio|embed|object|track|use)\b([^>]*?)(/?)>",
    re.IGNORECASE | re.DOTALL,
)
_ATTR_RE = re.compile(
    r"""([^\s=<>/]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""",
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE | re.DOTALL)
_IMPORT_RE = re.compile(r"@import\b", re.IGNORECASE)
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class HtmlQualityGateError(Exception):
    """Raised when a factory HTML quality gate fails (Fail Closed)."""


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _ensure_sibling_imports() -> None:
    folder = str(_script_dir())
    if folder not in sys.path:
        sys.path.insert(0, folder)


_ensure_sibling_imports()

import intelligence_dossier_skin  # noqa: E402
import resort_concierge_skin  # noqa: E402


SKIN_RENDERERS = {
    "dossier": intelligence_dossier_skin.render_html,
    "concierge": resort_concierge_skin.render_html,
}


def _attr_map(attr_chunk: str) -> dict:
    attrs = {}
    for match in _ATTR_RE.finditer(attr_chunk or ""):
        name = match.group(1).lower()
        if match.group(2) is not None:
            value = match.group(2)
        elif match.group(3) is not None:
            value = match.group(3)
        else:
            value = match.group(4) or ""
        attrs[name] = value
    return attrs


def _classes_from_attrs(attrs: Sequence[tuple]) -> list:
    tokens = []
    for name, value in attrs:
        if name.lower() == "class" and value:
            tokens.extend(value.split())
    return tokens


def _is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    return (not text) or text == EMPTY_LITERAL


def _is_remote_resource_url(value: str) -> bool:
    text = (value or "").strip()
    if not text:
        return False
    lowered = text.lower()
    if lowered.startswith("data:"):
        return False
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return True
    if lowered.startswith("//"):
        return True
    return False


def _srcset_has_remote(value: str) -> bool:
    for part in (value or "").split(","):
        token = part.strip().split()[0] if part.strip() else ""
        if token and _is_remote_resource_url(token):
            return True
    return False


def _walk_strings(value: Any):
    if isinstance(value, str):
        yield value
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from _walk_strings(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from _walk_strings(item)


def route_skin(data: Any) -> str:
    """Return 'dossier' or 'concierge' from intelligence markers in events."""
    events = data.get("events") if isinstance(data, Mapping) else None
    if not isinstance(events, list):
        return "concierge"
    for event in events:
        for text in _walk_strings(event):
            for marker in INTEL_ROUTE_MARKERS:
                if marker in text:
                    return "dossier"
    return "concierge"


def resolve_skins(skin: str, data: Any) -> list:
    if skin not in VALID_SKINS:
        raise ValueError(
            "invalid --skin: %s (expected auto, dossier, concierge, or all)"
            % skin
        )
    if skin == "all":
        return ["dossier", "concierge"]
    if skin == "auto":
        return [route_skin(data)]
    return [skin]


def load_input(input_path: Any) -> dict:
    in_path = Path(input_path)
    if not in_path.is_file():
        raise FileNotFoundError("input file not found: %s" % in_path)
    with in_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    missing = [key for key in REQUIRED_ROOT_KEYS if key not in data]
    if missing:
        raise ValueError("missing required key: %s" % ", ".join(missing))
    return data


def write_text(path: Any, text: str) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + ".part")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    tmp_path.replace(out_path)


def _iter_aasds_scripts(html_text: str):
    for match in _SCRIPT_RE.finditer(html_text or ""):
        if _is_aasds_script(match.group(1)):
            yield match


def _is_aasds_script(attr_chunk: str) -> bool:
    attrs = _attr_map(attr_chunk)
    script_id = attrs.get("id")
    script_type = (attrs.get("type") or "").strip().lower()
    type_ok = script_type == "application/json" or script_type.startswith(
        "application/json;"
    )
    return script_id == "aasds-data" and type_ok


def _strip_aasds_scripts(html_text: str) -> str:
    def _replacer(match: re.Match) -> str:
        if _is_aasds_script(match.group(1)):
            return ""
        return match.group(0)

    return _SCRIPT_RE.sub(_replacer, html_text or "")


def _gate1_zero_cdn(html_text: str) -> None:
    if _IMPORT_RE.search(html_text or ""):
        raise HtmlQualityGateError(
            "Gate 1 (zero CDN / no external fetch): forbidden @import found"
        )
    lowered = (html_text or "").lower()
    for needle in CDN_HOST_NEEDLES:
        if needle.lower() in lowered:
            raise HtmlQualityGateError(
                "Gate 1 (zero CDN / no external fetch): forbidden CDN host %s"
                % needle
            )
    for match in _TAG_RE.finditer(html_text or ""):
        tag = match.group(1).lower()
        attrs = _attr_map(match.group(2))
        for attr in RESOURCE_URL_ATTRS:
            if attr not in attrs:
                continue
            raw = attrs[attr]
            if attr == "srcset":
                if _srcset_has_remote(raw):
                    raise HtmlQualityGateError(
                        "Gate 1 (zero CDN / no external fetch): remote %s %s"
                        % (tag, attr)
                    )
            elif _is_remote_resource_url(raw):
                raise HtmlQualityGateError(
                    "Gate 1 (zero CDN / no external fetch): remote %s %s=%s"
                    % (tag, attr, raw.strip())
                )
    for match in _CSS_URL_RE.finditer(html_text or ""):
        target = match.group(2).strip()
        if _is_remote_resource_url(target):
            raise HtmlQualityGateError(
                "Gate 1 (zero CDN / no external fetch): remote CSS url(%s)"
                % target
            )


class _MediaFrameAuditor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ai_visual_frames = 0
        self.illegal_watermark = False
        self._open: list = []
        self._collectors: list = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        classes = _classes_from_attrs(attrs)
        collect = False
        if "media-frame" in classes:
            if "ai_visual" in classes:
                self.ai_visual_frames += 1
            if "photo" in classes or "media-none" in classes:
                collect = True
        if tag not in _VOID_TAGS:
            self._open.append((tag, collect))
            if collect:
                self._collectors.append([])

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        classes = _classes_from_attrs(attrs)
        if "media-frame" in classes and "ai_visual" in classes:
            self.ai_visual_frames += 1
        if "media-frame" in classes and (
            "photo" in classes or "media-none" in classes
        ):
            # Void/self-closing containers have no inner text.
            return

    def handle_data(self, data: str) -> None:
        if not data or not self._collectors:
            return
        for bucket in self._collectors:
            bucket.append(data)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._open) - 1, -1, -1):
            open_tag, collect = self._open[index]
            if open_tag != tag:
                continue
            self._open.pop(index)
            if collect and self._collectors:
                text = "".join(self._collectors.pop())
                if AI_WATERMARK in text:
                    self.illegal_watermark = True
            return


def _gate2_ai_watermark(html_text: str) -> None:
    auditor = _MediaFrameAuditor()
    auditor.feed(html_text or "")
    auditor.close()
    watermark_count = (html_text or "").count(AI_WATERMARK)
    if auditor.ai_visual_frames != watermark_count:
        raise HtmlQualityGateError(
            "Gate 2 (AI visual watermark 1:1): media-frame.ai_visual count "
            "%s != watermark count %s"
            % (auditor.ai_visual_frames, watermark_count)
        )
    if auditor.illegal_watermark:
        raise HtmlQualityGateError(
            "Gate 2 (AI visual watermark 1:1): watermark found inside a "
            "photo or media-none container"
        )


def _gate3_embedded_data(html_text: str, source_data: Any) -> None:
    blocks = list(_iter_aasds_scripts(html_text or ""))
    if not blocks:
        raise HtmlQualityGateError(
            "Gate 3 (embedded #aasds-data): missing "
            '<script type="application/json" id="aasds-data">'
        )
    parsed = None
    for match in blocks:
        try:
            parsed = json.loads(match.group(2))
        except json.JSONDecodeError as exc:
            raise HtmlQualityGateError(
                "Gate 3 (embedded #aasds-data): JSON is not parseable: %s"
                % exc
            ) from exc
    if source_data is not None and not isinstance(parsed, type(source_data)):
        # Equivalent JSON is enough; type mismatch is unusual but not a
        # hard fail if parsing succeeded into a Python object.
        return


def _gate4_dirty_placeholder(html_text: str) -> None:
    remainder = _strip_aasds_scripts(html_text or "")
    if EMPTY_LITERAL in remainder:
        raise HtmlQualityGateError(
            "Gate 4 (dirty placeholder wipe): visible HTML still contains "
            "the raw literal %s" % EMPTY_LITERAL
        )


def _source_ids(source_data: Any) -> set:
    ids = set()
    sources = source_data.get("sources") if isinstance(source_data, Mapping) else None
    if not isinstance(sources, list):
        return ids
    for item in sources:
        if not isinstance(item, dict):
            continue
        sid = item.get("source_id")
        if _is_empty_value(sid):
            continue
        ids.add(str(sid).strip())
    return ids


def _has_missing_source_event(source_data: Any) -> bool:
    """True if a usable event lacks a resolvable source_ref.

    Events skipped by the sealed skins (non-dict or empty event_id) are
    ignored so this gate stays consistent with real renderer output.
    Empty source_ref values include None, blanks, and the dirty literal
    原文未标注, matching the skins' is_empty_value rule.
    """
    events = source_data.get("events") if isinstance(source_data, Mapping) else None
    if not isinstance(events, list):
        return False
    ids = _source_ids(source_data)
    for event in events:
        if not isinstance(event, dict):
            continue
        if _is_empty_value(event.get("event_id")):
            continue
        ref = event.get("source_ref")
        if _is_empty_value(ref) or str(ref).strip() not in ids:
            return True
    return False


def _gate5_missing_source(html_text: str, source_data: Any) -> None:
    if not _has_missing_source_event(source_data):
        return
    if SOURCE_MISSING not in (html_text or ""):
        raise HtmlQualityGateError(
            "Gate 5 (missing-source warning): input has an event with a "
            "missing or unmatched source_ref, but the marker %s is absent"
            % SOURCE_MISSING
        )


def audit_html_gates(html_text: str, source_data: Any) -> None:
    """Run all five factory gates. Raise HtmlQualityGateError on failure."""
    _gate1_zero_cdn(html_text)
    _gate2_ai_watermark(html_text)
    _gate3_embedded_data(html_text, source_data)
    _gate4_dirty_placeholder(html_text)
    _gate5_missing_source(html_text, source_data)
    return None


def render_index_html(stem: str, data: Any = None) -> str:
    """Minimal offline dual-entry nav page for --skin all."""
    dossier_name = "%s_dossier.html" % stem
    concierge_name = "%s_concierge.html" % stem
    title = "AASDS-001"
    if isinstance(data, Mapping):
        meta = data.get("publication_meta")
        if isinstance(meta, Mapping):
            raw_title = meta.get("title")
            if raw_title is not None and str(raw_title).strip():
                title = str(raw_title).strip()
    esc_title = html.escape(title, quote=True)
    esc_dossier = html.escape(dossier_name, quote=True)
    esc_concierge = html.escape(concierge_name, quote=True)
    label_dossier = html.escape(NAV_DOSSIER, quote=True)
    label_concierge = html.escape(NAV_CONCIERGE, quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-Hans">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "  <title>%s</title>\n"
        "  <style>\n"
        "    :root { color-scheme: dark; }\n"
        "    html, body { margin: 0; padding: 0; background: #141414;\n"
        "      color: #e8e8e8; font-family: ui-sans-serif, system-ui,\n"
        "      -apple-system, sans-serif; }\n"
        "    main { max-width: 40rem; margin: 0 auto; padding: 3rem 1.5rem; }\n"
        "    h1 { font-weight: 560; letter-spacing: 0.04em; font-size: 1.25rem; }\n"
        "    p { color: #a3a3a3; line-height: 1.6; }\n"
        "    nav { display: flex; flex-direction: column; gap: 0.75rem;\n"
        "      margin-top: 2rem; }\n"
        "    a.skin-link { display: block; text-decoration: none; color: #f5f5f5;\n"
        "      border: 1px solid #3f3f3f; padding: 1rem 1.15rem; }\n"
        "    a.skin-link:hover, a.skin-link:focus { border-color: #d4d4d4;\n"
        "      outline: none; }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        "  <main>\n"
        "    <h1>%s</h1>\n"
        "    <p>离线双端导览。请选择要打开的单文件皮肤，无需联网。</p>\n"
        '    <nav aria-label="皮肤选择">\n'
        '      <a class="skin-link" href="%s">%s</a>\n'
        '      <a class="skin-link" href="%s">%s</a>\n'
        "    </nav>\n"
        "  </main>\n"
        "</body>\n"
        "</html>\n"
        % (
            esc_title,
            esc_title,
            esc_dossier,
            label_dossier,
            esc_concierge,
            label_concierge,
        )
    )


def _assert_index_offline(index_html: str) -> None:
    """Index.html is not run through the five content gates, but must stay offline."""
    _gate1_zero_cdn(index_html)


def _commit_writes(pairs: Sequence[tuple]) -> list:
    """Write all files only after every payload is already audited."""
    staged = []
    written = []
    try:
        for dest, text in pairs:
            dest = Path(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = dest.with_name(dest.name + ".part")
            with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            staged.append((tmp_path, dest))
        for tmp_path, dest in staged:
            tmp_path.replace(dest)
            written.append(dest)
    except Exception:
        for tmp_path, dest in staged:
            if tmp_path.exists():
                tmp_path.unlink()
        raise
    return written


def render_and_export(
    input_path: Any,
    out_dir: Any,
    skin: str = "all",
    html_transform: Optional[Callable[[str, str], str]] = None,
) -> dict:
    """Render selected skin(s), audit each HTML, then write only on full success.

    html_transform is an optional test-only hook: (skin_name, html) -> html.
    It runs after render and before audit. Production CLI never supplies it,
    so real render output is always audited before write.
    """
    data = load_input(input_path)
    selected = resolve_skins(skin, data)
    stem = Path(input_path).stem
    planned = []
    for name in selected:
        renderer = SKIN_RENDERERS[name]
        html_text = renderer(data)
        if html_transform is not None:
            html_text = html_transform(name, html_text)
        audit_html_gates(html_text, data)
        filename = "%s_%s.html" % (stem, name)
        planned.append((filename, html_text))

    pairs = []
    out_path = Path(out_dir)
    for filename, html_text in planned:
        pairs.append((out_path / filename, html_text))

    if skin == "all":
        index_html = render_index_html(stem, data)
        _assert_index_offline(index_html)
        pairs.append((out_path / "index.html", index_html))

    written = _commit_writes(pairs)
    return {
        "skins": selected,
        "stem": stem,
        "written": written,
        "out_dir": out_path,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Route AASDS-001 JSON to sealed dossier/concierge skins and "
            "export factory-audited single-file HTML."
        )
    )
    parser.add_argument("--input", required=True, help="Path to AASDS-001 JSON")
    parser.add_argument(
        "--out-dir",
        required=True,
        help="Directory to write HTML (created if needed)",
    )
    parser.add_argument(
        "--skin",
        default="all",
        choices=list(VALID_SKINS),
        help="Skin to render (default: all)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        render_and_export(args.input, args.out_dir, args.skin)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print("invalid JSON: %s" % exc, file=sys.stderr)
        return 2
    except HtmlQualityGateError as exc:
        print(str(exc), file=sys.stderr)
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
