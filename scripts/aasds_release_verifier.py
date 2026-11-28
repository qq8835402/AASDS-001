#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 offline release verifier and two-edition publication diff.

CLI:
    python scripts/aasds_release_verifier.py verify --target <release_dir_or_zip>
    python scripts/aasds_release_verifier.py diff --old <old_json> --new <new_json>
        --output <diff_md_path>

Mode 1 (verify) is Fail Closed. It auto-detects a release directory or a
.zip archive, checks MANIFEST.json, confirms every artifacts[] entry's
byte size and SHA-256, rejects unregistered ghost files, and, when a
*_bundled.json and skin HTML are both present, re-runs the sealed
aasds_skin_router.audit_html_gates on those HTML products. Any failure
prints a locating error on stderr and exits 2. Success prints a short
OK summary on stdout and exits 0.

Mode 2 (diff) compares two AASDS-001 publication JSON documents and
writes a deterministic Markdown change report.

The verifier is read-only toward --target (it never modifies a release
directory or zip). --output parent directories are created if missing.
Input publication JSON files are never mutated.

Text reads use encoding="utf-8-sig". Text writes use encoding="utf-8"
(no BOM) and newline="\\n".

Labeled assumptions:
    - MANIFEST.json itself is allowed in the release even though C7 does
      not list it in artifacts[]. No other unlisted regular file is
      ignored (notes.txt, __pycache__ leftovers, and similar are ghosts).
    - index.html is a small dual-skin launcher. It typically has no
      #aasds-data block and would fail the five factory gates. This tool
      therefore does not run audit_html_gates on index.html; only
      *_dossier.html and *_concierge.html skin products are re-audited.
      This matches sealed C4, which audits the index only with an
      offline/CDN check at write time, not the five content gates.
    - Zip members are validated entirely in memory (ZipFile.read). The
      archive is never extracted onto disk. Both C7's prefixed layout
      (<folder>/MANIFEST.json) and a flat zip with MANIFEST.json at the
      archive root are supported. If there is a single top-level folder
      that contains MANIFEST.json, that folder is the release root.
      Directory entries are not artifacts and are not treated as ghosts.
    - Path traversal and other unsafe zip names are rejected before any
      manifest data is trusted: '..' segments, absolute paths, drive
      letters, backslash path separators, and null bytes.
    - If several *_bundled.json files are present, the lexicographically
      first relative path is used as source_data for the gate re-audit.
    - Routing in the diff report uses the sealed auto-route markers
      R1_WEAPON_UPGRADE and R2_OPP_VALIDATION (same walk as
      aasds_skin_router.route_skin). Publication-level route_skin is
      shown in the overview. Per-event marker appearance or disappearance
      is listed under routing changes. No extra taxonomy is invented.
    - Score/rating changes are reported only when fields named score,
      rating, scores, ratings, or names ending in _score / _rating are
      present on an event. No scoring model is invented; the subsection
      is 无变更 or omitted when those fields are absent.
    - Empty / missing / the literal 原文未标注 are treated as the same
      empty value (matching sealed skins and C6). Display uses 未标注
      rather than inventing a substitute.
    - Events or sources without a usable id are skipped (same rule as
      prior tools). Duplicate ids: the first occurrence is kept.
    - All verify-time failures use exit code 2 (tamper, ghost, missing
      or invalid manifest, unsafe or unreadable zip, gate failure,
      missing target, unreadable file, invalid publication JSON). Diff
      failures also use exit code 2 and do not write a report. argparse
      usage errors use the stdlib default of 2.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


MANIFEST_NAME = "MANIFEST.json"
EMPTY_LITERAL = "原文未标注"
UNLABELED = "未标注"
NO_CHANGE = "无变更"
EXIT_FAIL = 2

_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_SCORE_EXACT = {"score", "rating", "scores", "ratings"}


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _ensure_sibling_imports() -> None:
    folder = str(_script_dir())
    if folder not in sys.path:
        sys.path.insert(0, folder)


_ensure_sibling_imports()

import aasds_skin_router  # noqa: E402


class ReleaseVerifyError(Exception):
    """Fail Closed verify error. The CLI maps this to exit code 2."""


class ReleaseDiffError(Exception):
    """Diff input/IO error. The CLI maps this to exit code 2."""


# ---------------------------------------------------------------------------
# Shared IO helpers
# ---------------------------------------------------------------------------


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _load_json_path(path: Any) -> Any:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def _load_json_bytes(raw: bytes) -> Any:
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig") as handle:
        return json.load(handle)


def _decode_text(raw: bytes) -> str:
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig") as handle:
        return handle.read()


def _write_text(path: Any, text: str) -> Path:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        if text and not text.endswith("\n"):
            handle.write("\n")
    return out_path


def _posix_relpath(value: str) -> str:
    text = (value or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    if text.startswith("/"):
        text = text.lstrip("/")
    return text


# ---------------------------------------------------------------------------
# Zip path safety and release-root discovery
# ---------------------------------------------------------------------------


def inspect_zip_member_name(name: str) -> str:
    """Return the raw zip member name after rejecting unsafe paths.

    Unsafe members fail closed before any manifest data is trusted.
    """
    if not isinstance(name, str) or name == "":
        raise ReleaseVerifyError("unsafe zip member (empty name)")
    if "\x00" in name:
        raise ReleaseVerifyError("unsafe zip member (null byte): %r" % name)
    if "\\" in name:
        raise ReleaseVerifyError(
            "unsafe zip member (backslash path): %s" % name
        )
    if name.startswith("/") or name.startswith("//"):
        raise ReleaseVerifyError(
            "unsafe zip member (absolute path): %s" % name
        )
    if _DRIVE_RE.match(name):
        raise ReleaseVerifyError(
            "unsafe zip member (drive letter): %s" % name
        )
    if ".." in name.split("/"):
        raise ReleaseVerifyError(
            "unsafe zip member (path traversal): %s" % name
        )
    return name


def _zip_member_is_dir(info: zipfile.ZipInfo) -> bool:
    name = info.filename or ""
    if name.endswith("/"):
        return True
    try:
        return bool(info.is_dir())
    except Exception:
        return False


def discover_zip_release_root(
    file_names: Sequence[str], dir_names: Sequence[str]
) -> str:
    """Return the release-root prefix ('' for a flat zip, or a folder name)."""
    files = list(file_names)
    if MANIFEST_NAME in files:
        return ""
    tops = set()
    for name in list(file_names) + list(dir_names):
        top = name.split("/")[0]
        if top:
            tops.add(top)
    if len(tops) == 1:
        root = next(iter(tops))
        candidate = "%s/%s" % (root, MANIFEST_NAME)
        if candidate in files:
            return root
    raise ReleaseVerifyError(
        "MANIFEST.json is missing from the archive (neither at the zip "
        "root nor inside a single top-level release folder)"
    )


def _rel_under_root(name: str, root: str) -> Optional[str]:
    if not root:
        return name
    if name == root:
        return None
    prefix = root + "/"
    if name.startswith(prefix):
        rel = name[len(prefix):]
        return rel if rel else None
    return None


# ---------------------------------------------------------------------------
# In-memory release stores (directory is read in place; zip is memory-only)
# ---------------------------------------------------------------------------


class _ReleaseStore:
    kind = "release"

    def list_files(self) -> list:
        raise NotImplementedError

    def read_bytes(self, rel: str) -> bytes:
        raise NotImplementedError

    def exists(self, rel: str) -> bool:
        return rel in set(self.list_files())


class DirectoryReleaseStore(_ReleaseStore):
    kind = "directory"

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def list_files(self) -> list:
        found = []
        for dirpath, _dirnames, filenames in os.walk(
            self.root, followlinks=False
        ):
            base = Path(dirpath)
            for name in filenames:
                path = base / name
                if not path.is_file():
                    continue
                try:
                    rel = path.relative_to(self.root).as_posix()
                except ValueError as exc:
                    raise ReleaseVerifyError(
                        "release file resolves outside the release root: %s"
                        % path
                    ) from exc
                if ".." in rel.split("/"):
                    raise ReleaseVerifyError(
                        "unsafe release path (path traversal): %s" % rel
                    )
                found.append(rel)
        found.sort()
        return found

    def read_bytes(self, rel: str) -> bytes:
        path = self.root.joinpath(*rel.split("/"))
        try:
            path.relative_to(self.root)
        except ValueError as exc:
            raise ReleaseVerifyError(
                "artifact path escapes the release root: %s" % rel
            ) from exc
        if not path.is_file():
            raise ReleaseVerifyError("listed artifact missing: %s" % rel)
        return path.read_bytes()


class ZipReleaseStore(_ReleaseStore):
    """Validate a zip in memory. Members are never extracted to disk."""

    kind = "zip"

    def __init__(self, archive: zipfile.ZipFile, root: str) -> None:
        self.archive = archive
        self.root = root
        self._files: dict = {}
        self._outside: list = []
        for info in archive.infolist():
            raw_name = inspect_zip_member_name(info.filename)
            if _zip_member_is_dir(info):
                rel_dir = _rel_under_root(raw_name.rstrip("/"), root)
                if rel_dir is None and raw_name.rstrip("/") != root:
                    self._outside.append(raw_name)
                continue
            rel = _rel_under_root(raw_name, root)
            if rel is None:
                self._outside.append(raw_name)
                continue
            if rel in self._files:
                raise ReleaseVerifyError(
                    "duplicate zip member under the release root: %s" % rel
                )
            self._files[rel] = info.filename

        if self._outside:
            raise ReleaseVerifyError(
                "zip member is outside the release root: %s"
                % self._outside[0]
            )

    def list_files(self) -> list:
        return sorted(self._files)

    def read_bytes(self, rel: str) -> bytes:
        member = self._files.get(rel)
        if member is None:
            raise ReleaseVerifyError("listed artifact missing: %s" % rel)
        return self.archive.read(member)


# ---------------------------------------------------------------------------
# Manifest + artifact + ghost + gate checks
# ---------------------------------------------------------------------------


def _is_skin_html(rel: str) -> bool:
    name = rel.split("/")[-1].lower()
    return name.endswith("_dossier.html") or name.endswith("_concierge.html")


def _is_bundled_json(rel: str) -> bool:
    return rel.split("/")[-1].endswith("_bundled.json")


def _is_index_html(rel: str) -> bool:
    return rel.split("/")[-1] == "index.html"


def _safe_artifact_path(path_value: Any) -> str:
    if not isinstance(path_value, str) or not path_value.strip():
        raise ReleaseVerifyError(
            "MANIFEST artifacts entry is missing a usable path"
        )
    rel = path_value.replace("\\", "/")
    if rel.startswith("/") or _DRIVE_RE.match(rel) or "\\" in path_value:
        raise ReleaseVerifyError(
            "MANIFEST artifact path is not a safe relative path: %s"
            % path_value
        )
    if ".." in rel.split("/"):
        raise ReleaseVerifyError(
            "MANIFEST artifact path is not a safe relative path: %s"
            % path_value
        )
    rel = _posix_relpath(rel)
    if not rel:
        raise ReleaseVerifyError(
            "MANIFEST artifact path is not a safe relative path: %s"
            % path_value
        )
    return rel


def _parse_manifest(raw: bytes) -> dict:
    try:
        data = _load_json_bytes(raw)
    except json.JSONDecodeError as exc:
        raise ReleaseVerifyError(
            "MANIFEST.json is not valid JSON: %s" % exc
        ) from exc
    if not isinstance(data, dict):
        raise ReleaseVerifyError("MANIFEST.json root must be a JSON object")
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list):
        raise ReleaseVerifyError(
            "MANIFEST.json is missing a usable artifacts[] list"
        )
    return data


def _artifact_records(manifest: Mapping[str, Any]) -> list:
    records = []
    for index, item in enumerate(manifest.get("artifacts") or []):
        if not isinstance(item, dict):
            raise ReleaseVerifyError(
                "MANIFEST artifacts[%s] is not an object" % index
            )
        rel = _safe_artifact_path(item.get("path"))
        size = item.get("bytes")
        digest = item.get("sha256")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise ReleaseVerifyError(
                "MANIFEST artifact '%s' has an invalid bytes value: %r"
                % (rel, size)
            )
        if not isinstance(digest, str) or not digest.strip():
            raise ReleaseVerifyError(
                "MANIFEST artifact '%s' is missing a sha256 value" % rel
            )
        records.append(
            {
                "path": rel,
                "bytes": size,
                "sha256": digest.strip().lower(),
            }
        )
    return records


def _check_artifacts_and_ghosts(store: _ReleaseStore, records: Sequence[Mapping[str, Any]]) -> list:
    present = store.list_files()
    present_set = set(present)
    listed = []
    listed_set = set()
    for rec in records:
        rel = rec["path"]
        listed.append(rel)
        listed_set.add(rel)
        if rel not in present_set:
            raise ReleaseVerifyError("listed artifact missing: %s" % rel)
        raw = store.read_bytes(rel)
        actual_size = len(raw)
        actual_hash = _sha256_bytes(raw)
        if actual_size != rec["bytes"]:
            raise ReleaseVerifyError(
                "artifact '%s' byte size mismatch: manifest=%s actual=%s"
                % (rel, rec["bytes"], actual_size)
            )
        if actual_hash != rec["sha256"]:
            raise ReleaseVerifyError(
                "artifact '%s' SHA-256 mismatch: manifest=%s actual=%s"
                % (rel, rec["sha256"], actual_hash)
            )

    ghosts = []
    for rel in present:
        if rel == MANIFEST_NAME:
            continue
        if rel not in listed_set:
            ghosts.append(rel)
    if ghosts:
        raise ReleaseVerifyError(
            "ghost file not listed in MANIFEST artifacts: %s" % ghosts[0]
        )
    return listed


def _choose_bundled_json(paths: Sequence[str]) -> Optional[str]:
    matches = sorted(path for path in paths if _is_bundled_json(path))
    if not matches:
        return None
    return matches[0]


def _reaudit_html_gates(store: _ReleaseStore, listed: Sequence[str]) -> list:
    bundled_rel = _choose_bundled_json(listed)
    html_rels = [path for path in listed if _is_skin_html(path)]
    if not bundled_rel or not html_rels:
        return []

    try:
        source_data = _load_json_bytes(store.read_bytes(bundled_rel))
    except json.JSONDecodeError as exc:
        raise ReleaseVerifyError(
            "bundled publication JSON '%s' is not valid JSON: %s"
            % (bundled_rel, exc)
        ) from exc
    if not isinstance(source_data, dict):
        raise ReleaseVerifyError(
            "bundled publication JSON '%s' root must be an object"
            % bundled_rel
        )

    audited = []
    for rel in html_rels:
        try:
            html_text = _decode_text(store.read_bytes(rel))
        except UnicodeDecodeError as exc:
            raise ReleaseVerifyError(
                "HTML artifact '%s' is not valid UTF-8: %s" % (rel, exc)
            ) from exc
        try:
            aasds_skin_router.audit_html_gates(html_text, source_data)
        except aasds_skin_router.HtmlQualityGateError as exc:
            raise ReleaseVerifyError(
                "quality gates failed for %s: %s" % (rel, exc)
            ) from exc
        audited.append(rel)
    return audited


def _verify_store(store: _ReleaseStore) -> dict:
    files = store.list_files()
    if MANIFEST_NAME not in files:
        raise ReleaseVerifyError("MANIFEST.json is missing from the release")
    manifest = _parse_manifest(store.read_bytes(MANIFEST_NAME))
    records = _artifact_records(manifest)
    listed = _check_artifacts_and_ghosts(store, records)
    audited = _reaudit_html_gates(store, listed)
    return {
        "kind": store.kind,
        "skin_mode": manifest.get("skin_mode"),
        "bundled_stats": manifest.get("bundled_stats"),
        "artifact_count": len(listed),
        "artifacts": listed,
        "gates_audited": audited,
        "manifest": manifest,
    }


def verify_release_dir(release_dir: Any) -> dict:
    root = Path(release_dir)
    if not root.exists():
        raise ReleaseVerifyError("target not found: %s" % root)
    if not root.is_dir():
        raise ReleaseVerifyError("target is not a release directory: %s" % root)
    return _verify_store(DirectoryReleaseStore(root))


def verify_release_zip(zip_path: Any) -> dict:
    path = Path(zip_path)
    if not path.exists():
        raise ReleaseVerifyError("target not found: %s" % path)
    if not path.is_file():
        raise ReleaseVerifyError("target is not a zip file: %s" % path)
    try:
        archive = zipfile.ZipFile(path, "r")
    except zipfile.BadZipFile as exc:
        raise ReleaseVerifyError("invalid zip file: %s" % path) from exc
    with archive:
        file_names = []
        dir_names = []
        for info in archive.infolist():
            name = inspect_zip_member_name(info.filename)
            if _zip_member_is_dir(info):
                dir_names.append(name)
            else:
                file_names.append(name)
        root = discover_zip_release_root(file_names, dir_names)
        store = ZipReleaseStore(archive, root)
        result = _verify_store(store)
        result["zip_root"] = root
        result["zip_path"] = path
        return result


def verify_release(target: Any) -> dict:
    """Verify a release directory or a .zip archive. Raises ReleaseVerifyError."""
    path = Path(target)
    if not path.exists():
        raise ReleaseVerifyError("target not found: %s" % path)
    if path.is_dir():
        result = verify_release_dir(path)
        result["target"] = path
        return result
    if path.is_file() and path.suffix.lower() == ".zip":
        result = verify_release_zip(path)
        result["target"] = path
        return result
    raise ReleaseVerifyError(
        "target is neither a release directory nor a .zip file: %s" % path
    )


def format_verify_ok(result: Mapping[str, Any]) -> str:
    count = result.get("artifact_count", 0)
    audited = result.get("gates_audited") or []
    line = "verify ok: %s artifacts, all hashes matched" % count
    if audited:
        line += ", %s HTML quality-gate re-audits passed" % len(audited)
    return line


# ---------------------------------------------------------------------------
# Diff: empty-value rules, routing, score fields, Markdown report
# ---------------------------------------------------------------------------


def is_empty_value(value: Any) -> bool:
    """Match the sealed skins: None, blank, or the literal 原文未标注."""
    if value is None:
        return True
    if isinstance(value, (dict, list, bool, int, float)):
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float)):
            return False
        if isinstance(value, (dict, list)):
            return False
    text = str(value).strip()
    return (not text) or text == EMPTY_LITERAL


def raw_text(value: Any) -> Optional[str]:
    if is_empty_value(value):
        return None
    return str(value).strip()


def display_value(value: Any, missing: bool = False) -> str:
    if missing or is_empty_value(value):
        return UNLABELED
    if isinstance(value, (dict, list, bool, int, float)) and not isinstance(
        value, str
    ):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value).strip()


def event_title(event: Mapping[str, Any]) -> str:
    """Same fallback as the sealed skins: title, else event_id."""
    title = raw_text(event.get("title"))
    if title:
        return title
    eid = raw_text(event.get("event_id"))
    return eid or UNLABELED


def source_label(source: Mapping[str, Any]) -> str:
    name = raw_text(source.get("name"))
    if name:
        return name
    sid = raw_text(source.get("source_id"))
    return sid or UNLABELED


def _index_by_id(items: Any, key: str) -> dict:
    indexed = {}
    if not isinstance(items, list):
        return indexed
    for item in items:
        if not isinstance(item, dict):
            continue
        ident = raw_text(item.get(key))
        if not ident or ident in indexed:
            continue
        indexed[ident] = item
    return indexed


def _is_score_field(name: str) -> bool:
    key = (name or "").strip().lower()
    if key in _SCORE_EXACT:
        return True
    return key.endswith("_score") or key.endswith("_rating")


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


def event_route_markers(event: Any) -> list:
    found = set()
    for text in _walk_strings(event):
        for marker in aasds_skin_router.INTEL_ROUTE_MARKERS:
            if marker in text:
                found.add(marker)
    return [marker for marker in aasds_skin_router.INTEL_ROUTE_MARKERS if marker in found]


def _norm_for_compare(value: Any) -> Any:
    if is_empty_value(value):
        return None
    if isinstance(value, Mapping):
        return {str(key): _norm_for_compare(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_norm_for_compare(item) for item in value]
    if isinstance(value, tuple):
        return [_norm_for_compare(item) for item in value]
    return value


def _field_changes(old_obj: Mapping[str, Any], new_obj: Mapping[str, Any]) -> list:
    keys = sorted(set(old_obj.keys()) | set(new_obj.keys()), key=lambda item: str(item))
    changes = []
    for key in keys:
        in_old = key in old_obj
        in_new = key in new_obj
        old_val = old_obj.get(key) if in_old else None
        new_val = new_obj.get(key) if in_new else None
        if _norm_for_compare(old_val) == _norm_for_compare(new_val):
            continue
        changes.append(
            {
                "field": str(key),
                "old": old_val,
                "new": new_val,
                "old_missing": not in_old,
                "new_missing": not in_new,
                "score_field": _is_score_field(str(key)),
            }
        )
    return changes


def _load_publication(path: Any, label: str) -> dict:
    in_path = Path(path)
    if not in_path.is_file():
        raise ReleaseDiffError("%s publication JSON not found: %s" % (label, in_path))
    try:
        data = _load_json_path(in_path)
    except json.JSONDecodeError as exc:
        raise ReleaseDiffError(
            "%s publication JSON is not valid JSON: %s" % (label, exc)
        ) from exc
    except OSError as exc:
        raise ReleaseDiffError(
            "%s publication JSON is unreadable: %s" % (label, exc)
        ) from exc
    if not isinstance(data, dict):
        raise ReleaseDiffError(
            "%s publication JSON root must be an object" % label
        )
    return data


def _meta_map(data: Mapping[str, Any]) -> dict:
    meta = data.get("publication_meta")
    return meta if isinstance(meta, dict) else {}


def _route_skin_label(data: Mapping[str, Any]) -> str:
    try:
        return aasds_skin_router.route_skin(data)
    except Exception:
        return UNLABELED


def _format_arrow(old_text: str, new_text: str) -> str:
    return "%s \u2192 %s" % (old_text, new_text)


def _quote_display(text: str) -> str:
    if text == UNLABELED:
        return UNLABELED
    return "\u300c%s\u300d" % text


def _line_field_change(item: Mapping[str, Any]) -> str:
    old_text = _quote_display(
        display_value(item["old"], missing=item.get("old_missing", False))
    )
    new_text = _quote_display(
        display_value(item["new"], missing=item.get("new_missing", False))
    )
    return "- `%s`: %s" % (item["field"], _format_arrow(old_text, new_text))


def _line_item(ident: str, title: str) -> str:
    return "- `%s` %s" % (ident, title)


def _section(title: str, body_lines: Sequence[str]) -> str:
    if body_lines:
        return "## %s\n\n%s\n" % (title, "\n".join(body_lines))
    return "## %s\n\n%s\n" % (title, NO_CHANGE)


def build_diff_report(old_data: Mapping[str, Any], new_data: Mapping[str, Any]) -> str:
    """Build a deterministic Markdown change report (no IO)."""
    old_meta = _meta_map(old_data)
    new_meta = _meta_map(new_data)
    old_events = _index_by_id(old_data.get("events"), "event_id")
    new_events = _index_by_id(new_data.get("events"), "event_id")
    old_sources = _index_by_id(old_data.get("sources"), "source_id")
    new_sources = _index_by_id(new_data.get("sources"), "source_id")

    added_ids = sorted(set(new_events) - set(old_events))
    removed_ids = sorted(set(old_events) - set(new_events))
    common_ids = sorted(set(old_events) & set(new_events))

    changed_events = []
    for eid in common_ids:
        field_changes = _field_changes(old_events[eid], new_events[eid])
        old_marks = event_route_markers(old_events[eid])
        new_marks = event_route_markers(new_events[eid])
        routing_changed = old_marks != new_marks
        score_changes = [item for item in field_changes if item["score_field"]]
        if field_changes or routing_changed:
            changed_events.append(
                {
                    "event_id": eid,
                    "title": event_title(new_events[eid]) or event_title(old_events[eid]),
                    "field_changes": field_changes,
                    "score_changes": score_changes,
                    "old_markers": old_marks,
                    "new_markers": new_marks,
                    "routing_changed": routing_changed,
                }
            )

    added_sources = sorted(set(new_sources) - set(old_sources))
    removed_sources = sorted(set(old_sources) - set(new_sources))
    changed_sources = []
    for sid in sorted(set(old_sources) & set(new_sources)):
        field_changes = _field_changes(old_sources[sid], new_sources[sid])
        if field_changes:
            changed_sources.append(
                {
                    "source_id": sid,
                    "label": source_label(new_sources[sid])
                    or source_label(old_sources[sid]),
                    "field_changes": field_changes,
                }
            )

    overview_fields = ("publication_id", "title", "edition")
    overview_rows = [
        "| 字段 | 旧版 | 新版 |",
        "| --- | --- | --- |",
    ]
    for key in overview_fields:
        overview_rows.append(
            "| %s | %s | %s |"
            % (
                key,
                display_value(old_meta.get(key), missing=key not in old_meta),
                display_value(new_meta.get(key), missing=key not in new_meta),
            )
        )
    overview_rows.append(
        "| 事件数 | %s | %s |" % (len(old_events), len(new_events))
    )
    overview_rows.append(
        "| 信源数 | %s | %s |" % (len(old_sources), len(new_sources))
    )
    overview_rows.append(
        "| 自动路由皮肤（route_skin） | %s | %s |"
        % (_route_skin_label(old_data), _route_skin_label(new_data))
    )

    added_lines = [
        _line_item(eid, event_title(new_events[eid])) for eid in added_ids
    ]
    removed_lines = [
        _line_item(eid, event_title(old_events[eid])) for eid in removed_ids
    ]

    changed_blocks = []
    for item in changed_events:
        changed_blocks.append("### `%s` %s" % (item["event_id"], item["title"]))
        changed_blocks.append("")
        changed_blocks.append("#### 字段变更")
        if item["field_changes"]:
            changed_blocks.extend(
                _line_field_change(change) for change in item["field_changes"]
            )
        else:
            changed_blocks.append(NO_CHANGE)
        changed_blocks.append("")
        changed_blocks.append("#### 路由变更")
        if item["routing_changed"]:
            old_m = ", ".join(item["old_markers"]) if item["old_markers"] else UNLABELED
            new_m = ", ".join(item["new_markers"]) if item["new_markers"] else UNLABELED
            changed_blocks.append(
                "- 情报路由标记: %s" % _format_arrow(old_m, new_m)
            )
        else:
            changed_blocks.append(NO_CHANGE)
        changed_blocks.append("")
        changed_blocks.append("#### 评分变更")
        if item["score_changes"]:
            changed_blocks.extend(
                _line_field_change(change) for change in item["score_changes"]
            )
        else:
            changed_blocks.append(NO_CHANGE)
        changed_blocks.append("")

    source_blocks = []
    source_blocks.append("### 新增信源（%s）" % len(added_sources))
    source_blocks.append("")
    if added_sources:
        source_blocks.extend(
            _line_item(sid, source_label(new_sources[sid]))
            for sid in added_sources
        )
    else:
        source_blocks.append(NO_CHANGE)
    source_blocks.append("")
    source_blocks.append("### 移除信源（%s）" % len(removed_sources))
    source_blocks.append("")
    if removed_sources:
        source_blocks.extend(
            _line_item(sid, source_label(old_sources[sid]))
            for sid in removed_sources
        )
    else:
        source_blocks.append(NO_CHANGE)
    source_blocks.append("")
    source_blocks.append("### 变更信源（%s）" % len(changed_sources))
    source_blocks.append("")
    if changed_sources:
        for item in changed_sources:
            source_blocks.append("#### `%s` %s" % (item["source_id"], item["label"]))
            source_blocks.append("")
            source_blocks.extend(
                _line_field_change(change) for change in item["field_changes"]
            )
            source_blocks.append("")
    else:
        source_blocks.append(NO_CHANGE)
        source_blocks.append("")

    parts = [
        "# AASDS-001 双版变更对比报告",
        "",
        "## 出版概览",
        "",
        "\n".join(overview_rows),
        "",
        _section("新增事件（%s）" % len(added_ids), added_lines),
        _section("移除事件（%s）" % len(removed_ids), removed_lines),
        _section("变更事件（%s）" % len(changed_events), changed_blocks).rstrip()
        + "\n",
        "## 信源账本",
        "",
        "\n".join(source_blocks).rstrip(),
        "",
    ]
    return "\n".join(parts)


def write_diff_report(old_path: Any, new_path: Any, output_path: Any) -> dict:
    """Compare two publications and write a Markdown report.

    The report is built fully in memory first so a failure never leaves
    a partial or misleading --output file (a pre-existing file is left
    untouched).
    """
    old_data = _load_publication(old_path, "old")
    new_data = _load_publication(new_path, "new")
    markdown = build_diff_report(old_data, new_data)
    written = _write_text(output_path, markdown)
    return {
        "old_path": Path(old_path),
        "new_path": Path(new_path),
        "output_path": written,
        "markdown": markdown,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Verify an AASDS-001 offline release (directory or zip) or "
            "write a two-edition publication JSON change report."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser(
        "verify",
        help="Verify a release directory or a .zip archive",
    )
    p_verify.add_argument(
        "--target",
        required=True,
        help="Release directory or .zip archive to verify",
    )

    p_diff = sub.add_parser(
        "diff",
        help="Write a Markdown change report for two publication JSON files",
    )
    p_diff.add_argument("--old", required=True, help="Previous edition JSON")
    p_diff.add_argument("--new", required=True, help="New edition JSON")
    p_diff.add_argument(
        "--output",
        required=True,
        help="Markdown report path (parents created if missing)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            result = verify_release(args.target)
            print(format_verify_ok(result))
            return 0
        if args.command == "diff":
            result = write_diff_report(args.old, args.new, args.output)
            print("wrote: %s" % result["output_path"])
            return 0
        parser.error("unknown command")
    except ReleaseVerifyError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_FAIL
    except ReleaseDiffError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_FAIL
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_FAIL
    except json.JSONDecodeError as exc:
        print("invalid JSON: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_FAIL
    except OSError as exc:
        print("file error: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    return 0


if __name__ == "__main__":
    sys.exit(main())
