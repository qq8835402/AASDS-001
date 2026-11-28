# -*- coding: utf-8 -*-
"""AASDS-001 offline media bundler: inline local images as Base64 data URIs.

CLI:
    python scripts/aasds_media_bundler.py --input <json_path>
        --assets-dir <media_dir> --out-json <bundled_json_path>
        [--out-dir <html_out_dir>] [--skin auto|dossier|concierge|all]

Scans publication_meta.cover_image and events[].image. Relative local
images with extensions .jpg / .jpeg / .png / .webp / .svg are inlined
as data:image/<mime>;base64,... so the exported HTML is a single-file
portable bundle. Illegal paths (traversal outside --assets-dir, remote
or protocol-relative URLs, javascript:, file:, and non-image data URIs)
are cleared and counted as intercepts; the process does not crash.
Missing local images are cleared, and non-ai_visual events have
media_status normalized to "none" so renderers fall back to a neutral
placeholder instead of a broken-image icon.

Assumption (unsupported extensions): a relative path that is not a
remote URL and does not escape --assets-dir, but has an extension
outside the allow-list, is treated like a missing local image. The
field is cleared to "" and non-ai events get media_status "none".
This prevents leftover relative paths from breaking offline viewers
(iPad / WeChat) after the HTML leaves the original assets directory.

Optional --out-dir calls the sealed aasds_skin_router.render_and_export
on the bundled JSON so the five factory quality gates run Fail Closed.
--skin is only used with --out-dir (default: all). If --skin is passed
without --out-dir, JSON bundling still succeeds and a warning is written
to stderr.
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Tuple


REQUIRED_ROOT_KEYS = ("publication_meta", "sources", "events")
VALID_SKINS = ("auto", "dossier", "concierge", "all")
EMPTY_LITERAL = "原文未标注"
ALLOWED_EXTENSIONS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
WINDOWS_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")
DATA_IMAGE_BASE64_RE = re.compile(
    r"^data:image/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*(?:;[^,;]+)*;base64,",
    re.IGNORECASE,
)

ACTION_EMPTY = "empty"
ACTION_ALREADY = "already"
ACTION_INLINED = "inlined"
ACTION_MISSING = "missing"
ACTION_INTERCEPTED = "intercepted"


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _ensure_sibling_imports() -> None:
    folder = str(_script_dir())
    if folder not in sys.path:
        sys.path.insert(0, folder)


def _is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    return (not text) or text == EMPTY_LITERAL


def _as_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return None


def is_ai_visual_event(event: Mapping[str, Any]) -> bool:
    """Match the sealed skins' class driver (ai_visual_label is not one)."""
    ai_flag = _as_bool(event.get("ai_visual"))
    status = event.get("media_status")
    if status is not None and not isinstance(status, bool):
        status_text = str(status).strip()
    else:
        status_text = status
    return ai_flag is True or status_text == "ai_visual_pending"


def _is_valid_image_data_uri(value: str) -> bool:
    text = (value or "").strip()
    if not text:
        return False
    if not DATA_IMAGE_BASE64_RE.match(text):
        return False
    return True


def _looks_absolute(text: str) -> bool:
    norm = text.replace("\\", "/")
    if norm.startswith("/"):
        return True
    if WINDOWS_ABS_RE.match(text) or WINDOWS_ABS_RE.match(norm):
        return True
    return False


def _is_illegal_scheme(text: str) -> bool:
    """Return True for remote, protocol-relative, and non-image schemes."""
    stripped = (text or "").strip()
    lowered = stripped.lower()
    normalized = stripped.replace("\\", "/")
    norm_lower = normalized.lower()
    if lowered.startswith("data:") or norm_lower.startswith("data:"):
        return not _is_valid_image_data_uri(stripped)
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return True
    if norm_lower.startswith("https://") or norm_lower.startswith("http://"):
        return True
    if lowered.startswith("//") or norm_lower.startswith("//"):
        return True
    for prefix in ("javascript:", "file:", "ftp://", "ws://", "wss://", "blob:"):
        if lowered.startswith(prefix) or norm_lower.startswith(prefix):
            return True
    if "://" in stripped or "://" in normalized:
        return True
    return False


def _is_within_assets(candidate: Path, assets_dir: Path) -> bool:
    """Resolved-path containment: candidate must be a path strictly inside assets-dir."""
    try:
        assets = assets_dir.resolve()
        resolved = candidate.resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    try:
        relative = resolved.relative_to(assets)
    except ValueError:
        return False
    return relative != Path(".")


def resolve_local_image_path(raw: str, assets_dir: Path) -> Optional[Path]:
    """Return the resolved path if it is strictly inside assets-dir, else None.

    None means the value is an illegal path (traversal or absolute escape)
    and must be intercepted without reading any file outside assets-dir.
    A returned path may or may not exist on disk.
    """
    text = (raw or "").strip()
    if not text:
        return None
    if "\x00" in text:
        return None
    try:
        assets = assets_dir.resolve()
    except (OSError, RuntimeError, ValueError):
        return None

    if _looks_absolute(text):
        # Windows drive-absolute paths cannot be safely resolved on POSIX
        # into the assets tree; treat them as escapes (intercept).
        norm = text.replace("\\", "/")
        if WINDOWS_ABS_RE.match(text) or WINDOWS_ABS_RE.match(norm):
            if sys.platform != "win32":
                return None
        try:
            candidate = Path(text)
            if not candidate.is_absolute():
                # e.g. POSIX interpreting "C:/foo" as a relative path
                return None
            resolved = candidate.resolve()
        except (OSError, RuntimeError, ValueError):
            return None
        if not _is_within_assets(resolved, assets):
            return None
        return resolved

    rel = text.replace("\\", "/")
    # A leading slash already counted as absolute. Remaining paths are
    # joined to assets-dir and must still resolve strictly inside it.
    try:
        candidate = (assets / rel).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    if not _is_within_assets(candidate, assets):
        return None
    return candidate


def _extension_mime(path_text: str) -> Optional[str]:
    name = path_text.replace("\\", "/").rsplit("/", 1)[-1]
    if "." not in name:
        return None
    ext = "." + name.rsplit(".", 1)[-1].lower()
    return ALLOWED_EXTENSIONS.get(ext)


def _to_data_uri(raw_bytes: bytes, mime: str) -> str:
    payload = base64.b64encode(raw_bytes).decode("ascii")
    return "data:%s;base64,%s" % (mime, payload)


def process_image_value(value: Any, assets_dir: Path) -> Tuple[str, str]:
    """Return (new_field_value, action) for a single image field.

    action is one of: empty, already, inlined, missing, intercepted.
    Never raises for illegal or missing image paths; never reads a file
    that is not strictly inside assets_dir.
    """
    if _is_empty_value(value):
        return "", ACTION_EMPTY
    if not isinstance(value, str):
        return "", ACTION_INTERCEPTED

    text = value.strip()
    lowered = text.lower()

    if lowered.startswith("data:") or text.replace("\\", "/").lower().startswith("data:"):
        if _is_valid_image_data_uri(text):
            return text, ACTION_ALREADY
        return "", ACTION_INTERCEPTED

    if _is_illegal_scheme(text):
        return "", ACTION_INTERCEPTED

    mime = _extension_mime(text)
    resolved = resolve_local_image_path(text, assets_dir)
    if resolved is None:
        return "", ACTION_INTERCEPTED
    if mime is None:
        return "", ACTION_MISSING
    if not resolved.is_file():
        return "", ACTION_MISSING
    try:
        with resolved.open("rb") as handle:
            raw = handle.read()
    except OSError:
        return "", ACTION_MISSING
    return _to_data_uri(raw, mime), ACTION_INLINED


def _apply_event_degrade(event: dict, action: str) -> None:
    """When an event image is cleared, normalize media_status for non-AI events."""
    if action not in (ACTION_MISSING, ACTION_INTERCEPTED):
        return
    if is_ai_visual_event(event):
        return
    event["media_status"] = "none"


def bundle_publication(data: Any, assets_dir: Any) -> Tuple[dict, dict]:
    """Deep-copy AASDS-001 data, inline or degrade image fields, return (data, stats)."""
    assets = Path(assets_dir)
    if not assets.is_dir():
        raise FileNotFoundError("assets directory not found: %s" % assets)
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    missing = [key for key in REQUIRED_ROOT_KEYS if key not in data]
    if missing:
        raise ValueError("missing required key: %s" % ", ".join(missing))

    bundled = copy.deepcopy(data)
    stats = {
        "inlined": 0,
        "missing_degraded": 0,
        "intercepted": 0,
        "already_data_uri": 0,
    }

    def _count(action: str) -> None:
        if action == ACTION_INLINED:
            stats["inlined"] += 1
        elif action == ACTION_MISSING:
            stats["missing_degraded"] += 1
        elif action == ACTION_INTERCEPTED:
            stats["intercepted"] += 1
        elif action == ACTION_ALREADY:
            stats["already_data_uri"] += 1

    meta = bundled.get("publication_meta")
    if isinstance(meta, dict) and "cover_image" in meta:
        new_value, action = process_image_value(meta.get("cover_image"), assets)
        meta["cover_image"] = new_value
        _count(action)

    events = bundled.get("events")
    if isinstance(events, list):
        for event in events:
            if not isinstance(event, dict) or "image" not in event:
                continue
            new_value, action = process_image_value(event.get("image"), assets)
            event["image"] = new_value
            _apply_event_degrade(event, action)
            _count(action)

    return bundled, stats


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


def write_json(path: Any, data: Mapping[str, Any]) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + ".part")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    tmp_path.replace(out_path)


def bundle_file(input_path: Any, assets_dir: Any, out_json_path: Any) -> dict:
    """Load JSON, bundle media, write a new JSON file, return stats."""
    data = load_input(input_path)
    bundled, stats = bundle_publication(data, assets_dir)
    write_json(out_json_path, bundled)
    stats = dict(stats)
    stats["out_json"] = str(Path(out_json_path))
    return stats


def format_stats(stats: Mapping[str, Any]) -> str:
    return (
        "bundled: inlined=%s missing_degraded=%s intercepted=%s already_data_uri=%s"
        % (
            stats.get("inlined", 0),
            stats.get("missing_degraded", 0),
            stats.get("intercepted", 0),
            stats.get("already_data_uri", 0),
        )
    )


def export_bundled_html(bundled_json_path: Any, out_dir: Any, skin: str = "all") -> dict:
    """Call the sealed router after the bundled JSON has been written."""
    _ensure_sibling_imports()
    try:
        import aasds_skin_router
    except ImportError as exc:
        raise ImportError(
            "cannot import aasds_skin_router (required for --out-dir): %s" % exc
        ) from exc
    return aasds_skin_router.render_and_export(bundled_json_path, out_dir, skin)


def _skin_explicitly_passed(argv: Optional[Sequence[str]]) -> bool:
    tokens = list(sys.argv[1:] if argv is None else argv)
    return "--skin" in tokens


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Inline local AASDS-001 images as Base64 data URIs and optionally "
            "export factory-audited single-file HTML via the sealed skin router."
        )
    )
    parser.add_argument("--input", required=True, help="Path to AASDS-001 JSON")
    parser.add_argument(
        "--assets-dir",
        required=True,
        help="Directory of local media files (paths may not escape this folder)",
    )
    parser.add_argument(
        "--out-json",
        required=True,
        help="Path to write the bundled JSON (created if needed)",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="If set, export HTML through aasds_skin_router.render_and_export",
    )
    parser.add_argument(
        "--skin",
        default="all",
        choices=list(VALID_SKINS),
        help="Skin used only when --out-dir is provided (default: all)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        assets_dir = Path(args.assets_dir)
        if not assets_dir.is_dir():
            print("assets directory not found: %s" % assets_dir, file=sys.stderr)
            return 2
        if args.out_dir is None and _skin_explicitly_passed(argv):
            print(
                "warning: --skin was ignored because --out-dir was not provided",
                file=sys.stderr,
            )
        stats = bundle_file(args.input, assets_dir, args.out_json)
        print(format_stats(stats), file=sys.stderr)
        print("wrote: %s" % args.out_json, file=sys.stderr)
        if args.out_dir is not None:
            result = export_bundled_html(args.out_json, args.out_dir, args.skin)
            written = result.get("written") or []
            print(
                "exported %s HTML file(s) to %s" % (len(written), args.out_dir),
                file=sys.stderr,
            )
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print("invalid JSON: %s" % exc, file=sys.stderr)
        return 2
    except ImportError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print("file error: %s" % exc, file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        # Includes HtmlQualityGateError from the sealed router without
        # importing that module at CLI startup (JSON-only runs stay light).
        name = type(exc).__name__
        if name == "HtmlQualityGateError":
            print(str(exc), file=sys.stderr)
            return 2
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
