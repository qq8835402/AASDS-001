#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 one-shot offline release packager.

CLI:
    python scripts/aasds_release_packager.py --input <json_path>
        --assets-dir <media_dir> --release-dir <out_dir>
        [--skin auto|dossier|concierge|all] [--zip]

Chains the sealed C5 media bundler, C4 dual-skin router (five factory
quality gates), and C6 preflight checklist into a portable delivery
folder, then writes MANIFEST.json (byte size + SHA-256 for each
artifact). Optional --zip writes a sibling <release-dir>.zip with a
top-level folder named after the release directory.

Pipeline (Fail Closed):
    1. aasds_media_bundler.bundle_file -> <stem>_bundled.json
    2. aasds_skin_router.render_and_export on the bundled publication
       (gates fail => no checklist, no MANIFEST.json, no zip)
    3. aasds_preflight_checklist.write_checklist -> <stem>_checklist.md
       (failure => no MANIFEST.json, no zip)
    4. Write <release-dir>/MANIFEST.json (does not list itself)
    5. If --zip, write sibling <release-dir>.zip

The input JSON file is never modified. --release-dir parents are
created if missing. Default --skin is all.

Labeled assumption (HTML stem): the sealed render_and_export API
loads a file path and names HTML from Path(input_path).stem, with no
output-stem parameter and no dict input. Calling it directly on
<stem>_bundled.json would produce <stem>_bundled_dossier.html (and
index.html links would follow that stem). To keep delivery names on
the original input stem, this packager copies the bundled JSON to a
temporary file named <stem>.json and renders from that copy. C4 is
not modified. Manifest artifacts list the files actually written.

Text reads use encoding="utf-8-sig". Text writes use encoding="utf-8"
(no BOM) and newline="\\n".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


MANIFEST_NAME = "MANIFEST.json"
VALID_SKINS = ("auto", "dossier", "concierge", "all")


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _ensure_sibling_imports() -> None:
    folder = str(_script_dir())
    if folder not in sys.path:
        sys.path.insert(0, folder)


_ensure_sibling_imports()

import aasds_media_bundler  # noqa: E402
import aasds_preflight_checklist  # noqa: E402
import aasds_skin_router  # noqa: E402


def _load_json(path: Any) -> Any:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def _write_json(path: Any, data: Mapping[str, Any]) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _file_digest(path: Any) -> tuple:
    raw = Path(path).read_bytes()
    return len(raw), _sha256_bytes(raw)


def _zip_path_for(release_dir: Path) -> Path:
    return release_dir.parent / (release_dir.name + ".zip")


def _drop_release_docs(
    manifest_path: Path,
    checklist_path: Path,
    zip_path: Path,
    drop_checklist: bool = True,
) -> None:
    """Remove publish documents so a failed run cannot leave a stale release."""
    targets = [manifest_path, zip_path]
    if drop_checklist:
        targets.append(checklist_path)
    for path in targets:
        if path.exists():
            path.unlink()


def _export_html_with_logical_stem(
    bundled_json_path: Path,
    release_dir: Path,
    skin: str,
    html_stem: str,
) -> dict:
    """Render via the sealed router using a logical-name copy.

    A temp file named <html_stem>.json makes C4 write
    <html_stem>_dossier.html / <html_stem>_concierge.html (and
    index.html links) instead of <stem>_bundled_*.html.
    """
    with tempfile.TemporaryDirectory() as tmp:
        render_input = Path(tmp) / ("%s.json" % html_stem)
        shutil.copyfile(str(bundled_json_path), str(render_input))
        return aasds_skin_router.render_and_export(
            render_input, release_dir, skin
        )


def _relative_artifact_path(path: Path, release_dir: Path) -> str:
    try:
        return path.resolve().relative_to(release_dir.resolve()).as_posix()
    except ValueError:
        return path.name


def _artifact_entry(path: Path, release_dir: Path) -> dict:
    size, digest = _file_digest(path)
    return {
        "path": _relative_artifact_path(path, release_dir),
        "bytes": size,
        "sha256": digest,
    }


def collect_artifacts(
    release_dir: Path,
    bundled_json_path: Path,
    checklist_path: Path,
    written_html: Sequence[Any],
) -> list:
    """Build a deterministic artifacts list (MANIFEST.json is excluded)."""
    release_dir = Path(release_dir)
    planned = []
    seen = set()

    def _add(candidate: Any) -> None:
        path = Path(candidate)
        if not path.is_file():
            return
        key = str(path.resolve())
        if key in seen:
            return
        seen.add(key)
        planned.append(path)

    _add(bundled_json_path)
    for item in written_html or ():
        _add(item)
    for html_path in sorted(release_dir.glob("*.html")):
        _add(html_path)
    _add(checklist_path)

    entries = [_artifact_entry(path, release_dir) for path in planned]
    entries.sort(key=lambda item: item["path"])
    return entries


def write_release_zip(release_dir: Path, zip_path: Path) -> Path:
    """Write a self-contained zip with a top-level folder, relative paths."""
    release_dir = Path(release_dir)
    zip_path = Path(zip_path)
    folder = release_dir.name
    tmp_path = zip_path.with_name(zip_path.name + ".part")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for path in sorted(release_dir.iterdir(), key=lambda item: item.name):
                if not path.is_file():
                    continue
                arcname = "%s/%s" % (folder, path.name)
                archive.write(str(path), arcname=arcname)
        if zip_path.exists():
            zip_path.unlink()
        tmp_path.replace(zip_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return zip_path


def pack_release(
    input_path: Any,
    assets_dir: Any,
    release_dir: Any,
    skin: str = "all",
    make_zip: bool = False,
) -> dict:
    """Run the Fail Closed C5 -> C4 -> C6 delivery pipeline.

    Returns a result dict with paths, bundled_stats, and the manifest.
    Raises on hard errors (including HtmlQualityGateError). Does not
    mutate input_path.
    """
    if skin not in VALID_SKINS:
        raise ValueError(
            "invalid --skin: %s (expected auto, dossier, concierge, or all)"
            % skin
        )

    in_path = Path(input_path)
    assets = Path(assets_dir)
    out_dir = Path(release_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    stem = in_path.stem
    bundled_path = out_dir / ("%s_bundled.json" % stem)
    checklist_path = out_dir / ("%s_checklist.md" % stem)
    manifest_path = out_dir / MANIFEST_NAME
    zip_path = _zip_path_for(out_dir)

    stats = aasds_media_bundler.bundle_file(in_path, assets, bundled_path)
    # Confirm the bundled file is readable with the mandated encoding.
    bundled_data = _load_json(bundled_path)
    if not isinstance(bundled_data, dict):
        _drop_release_docs(manifest_path, checklist_path, zip_path)
        raise ValueError("bundled JSON root must be an object")

    try:
        render_result = _export_html_with_logical_stem(
            bundled_path, out_dir, skin, stem
        )
    except Exception:
        _drop_release_docs(manifest_path, checklist_path, zip_path)
        raise

    try:
        aasds_preflight_checklist.write_checklist(bundled_path, checklist_path)
    except Exception:
        _drop_release_docs(manifest_path, checklist_path, zip_path)
        raise

    written_html = list(render_result.get("written") or [])
    artifacts = collect_artifacts(
        out_dir, bundled_path, checklist_path, written_html
    )
    manifest = {
        "skin_mode": skin,
        "bundled_stats": dict(stats),
        "artifacts": artifacts,
    }
    _write_json(manifest_path, manifest)

    zip_written = None
    if make_zip:
        try:
            zip_written = write_release_zip(out_dir, zip_path)
        except Exception:
            _drop_release_docs(
                manifest_path, checklist_path, zip_path, drop_checklist=False
            )
            raise

    return {
        "stem": stem,
        "skin_mode": skin,
        "release_dir": out_dir,
        "bundled_json": bundled_path,
        "checklist": checklist_path,
        "manifest_path": manifest_path,
        "manifest": manifest,
        "bundled_stats": dict(stats),
        "artifacts": artifacts,
        "written_html": written_html,
        "zip_path": zip_written,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Package an AASDS-001 publication into an offline release "
            "folder with bundled media, factory-audited HTML, a preflight "
            "checklist, a SHA-256 manifest, and an optional zip."
        )
    )
    parser.add_argument("--input", required=True, help="Path to AASDS-001 JSON")
    parser.add_argument(
        "--assets-dir",
        required=True,
        help="Directory of local media files (paths may not escape this folder)",
    )
    parser.add_argument(
        "--release-dir",
        required=True,
        help="Directory to write the release (created if needed)",
    )
    parser.add_argument(
        "--skin",
        default="all",
        choices=list(VALID_SKINS),
        help="Skin to render (default: all)",
    )
    parser.add_argument(
        "--zip",
        dest="make_zip",
        action="store_true",
        help="Also write a sibling <release-dir>.zip archive",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = pack_release(
            args.input,
            args.assets_dir,
            args.release_dir,
            skin=args.skin,
            make_zip=args.make_zip,
        )
        print(
            "packed: skin=%s artifacts=%s"
            % (result["skin_mode"], len(result["artifacts"])),
            file=sys.stderr,
        )
        print("wrote: %s" % result["manifest_path"], file=sys.stderr)
        if result.get("zip_path") is not None:
            print("zip: %s" % result["zip_path"], file=sys.stderr)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print("invalid JSON: %s" % exc, file=sys.stderr)
        return 2
    except aasds_skin_router.HtmlQualityGateError as exc:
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
