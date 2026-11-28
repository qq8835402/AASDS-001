#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 release-library shelf manager and full-tree encoding audit.

CLI:
    python scripts/aasds_shelf_manager.py release --input <json_path>
        --assets-dir <media_dir> --releases-root <root_dir>
        [--release-name <folder_name>]
        [--skin auto|dossier|concierge|all] [--zip]
        [--prev-json <old_json>]
    python scripts/aasds_shelf_manager.py audit-tree --root <repo_root>

release is a one-shot Fail Closed factory: it does not reimplement the
sealed C2-C10 tools; it only sequences them:

    1. aasds_pipeline_cli.publish_release -- media inline, dual-skin
       render, five factory quality gates, MANIFEST.json, loop-back
       verify, and optional sibling zip / post-sign diff sidecar
       (default --skin is all). The release directory is
       <releases-root>/<release-name>. When --release-name is omitted,
       the folder name is <json_path>.stem + "_release".
    2. Only after publish_release returns successfully,
       aasds_catalog_builder.write_catalog refreshes
       <releases-root>/catalog.html so the new edition is immediately
       searchable offline.

The input JSON and --prev-json are never mutated. Other pre-existing
release subdirectories are not modified; only publish_release may
write the named folder, and write_catalog only writes catalog.html.

Labeled assumption (create missing releases-root):
    If --releases-root does not exist, this manager creates it
    (including parents) so a first release can land. If the path
    exists and is not a directory, the run fails closed with exit 2
    and does not publish or write a catalog.

Labeled assumption (unsafe --release-name):
    --release-name must be a single path segment under
    --releases-root. Absolute paths, drive letters, backslashes,
    forward slashes, and the components "." / ".." are rejected
    (exit 2). This keeps the packed folder a direct child of the
    root so the sealed C10 scanner can see it, and prevents escaping
    the releases root.

Labeled assumption (catalog refresh after publish):
    If write_catalog fails after a successful publish, the process
    exits 2 with no success summary. Packed release artifacts
    (and an optional zip / diff sidecar already written by C9) may
    remain for diagnosis. This manager does not delete them. C10
    writes catalog.html via a sibling temp file, so a failed catalog
    write should not leave a half-written portal; a pre-existing
    catalog.html is left untouched when C10 fails closed.

Labeled assumption (audit-tree vs C9 doctor):
    audit-tree is a new 10-module C2-C11 check implemented in this
    file. It does not call or modify aasds_pipeline_cli.run_doctor,
    which still covers only eight modules.

Fail Closed:
    If publish_release fails, write_catalog is not called and an
    existing catalog.html is not overwritten. Exit 2, no success
    summary.

audit-tree checks an AASDS-001-style repo root (scripts/ and tests/).
It confirms that the ten core C2-C11 scripts exist and explicitly
declare encoding="utf-8-sig" and encoding="utf-8" literals, using
the same regex approach as C9 doctor (UTF8_SIG_LITERAL_RE /
UTF8_WRITE_LITERAL_RE) so a utf-8-sig literal is not mistaken for
utf-8. It also confirms that the ten corresponding test files, plus
any extra tests/test_*skin*.py or tests/test_aasds_*.py matches,
are 100% ASCII with no UTF-8 BOM. The ten named files must exist;
extra glob matches are additional checks only. Any failure prints a
locating error on stderr and exits 2.

Exit codes:
    0  success
    2  factory failure (publish / quality gate / verify / diff),
       catalog refresh failure, path validation failure, or
       audit-tree failure. argparse usage errors also use the
       stdlib default of 2.

Text reads use encoding="utf-8-sig". Text writes use encoding="utf-8"
(no BOM) and newline="\\n". Most product IO is delegated to sealed
C9/C10 modules; the helpers below still declare both encodings so
audit-tree and tests can grep this file.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union


EXIT_OK = 0
EXIT_FAIL = 2
VALID_SKINS = ("auto", "dossier", "concierge", "all")
UTF8_BOM = b"\xef\xbb\xbf"
CATALOG_NAME = "catalog.html"

# Same approach as C9 doctor: utf-8-sig is not accepted as utf-8
# because the closing quote must follow "utf-8" immediately.
UTF8_SIG_LITERAL_RE = re.compile(r"""encoding\s*=\s*(['"])utf-8-sig\1""")
UTF8_WRITE_LITERAL_RE = re.compile(r"""encoding\s*=\s*(['"])utf-8\1""")

REQUIRED_SCRIPTS = (
    "intelligence_dossier_skin.py",
    "resort_concierge_skin.py",
    "aasds_skin_router.py",
    "aasds_media_bundler.py",
    "aasds_preflight_checklist.py",
    "aasds_release_packager.py",
    "aasds_release_verifier.py",
    "aasds_pipeline_cli.py",
    "aasds_catalog_builder.py",
    "aasds_shelf_manager.py",
)

REQUIRED_TESTS = (
    "test_intelligence_dossier_skin.py",
    "test_resort_concierge_skin.py",
    "test_aasds_skin_router.py",
    "test_aasds_media_bundler.py",
    "test_aasds_preflight_checklist.py",
    "test_aasds_release_packager.py",
    "test_aasds_release_verifier.py",
    "test_aasds_pipeline_cli.py",
    "test_aasds_catalog_builder.py",
    "test_aasds_shelf_manager.py",
)

TEST_GLOBS = ("test_*skin*.py", "test_aasds_*.py")

DRIVE_LETTER_RE = re.compile(r"^[A-Za-z]:")

PathLike = Union[str, Path]


class ShelfManagerError(Exception):
    """Hard failure in the shelf manager (Fail Closed)."""


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _ensure_sibling_imports() -> None:
    folder = str(_script_dir())
    if folder not in sys.path:
        sys.path.insert(0, folder)


_ensure_sibling_imports()

import aasds_catalog_builder  # noqa: E402
import aasds_pipeline_cli  # noqa: E402
import aasds_release_verifier  # noqa: E402
import aasds_skin_router  # noqa: E402


def _read_text(path: PathLike) -> str:
    """Read text with encoding utf-8-sig (BOM-tolerant)."""
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return handle.read()


def _write_text(path: PathLike, text: str) -> Path:
    """Write UTF-8 text with no BOM and newline='\\n'.

    Product catalog HTML is written by sealed C10 write_catalog.
    This helper keeps the required write literal in this manager
    and is used if this module itself writes text.
    """
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        if text and not text.endswith("\n"):
            handle.write("\n")
    return out_path


def _display_path(path: PathLike) -> str:
    return str(Path(path))


def default_release_name(input_path: PathLike) -> str:
    """Return the default subdirectory name: <json stem>_release."""
    return Path(input_path).stem + "_release"


def catalog_path_for(releases_root: PathLike) -> Path:
    """Return <releases-root>/catalog.html."""
    return Path(releases_root) / CATALOG_NAME


def ensure_releases_root(releases_root: PathLike) -> Path:
    """Return releases-root as a directory, creating it when missing.

    Labeled assumption: a missing root is created (parents included)
    so a first release can land. An existing non-directory is a
    hard failure.
    """
    root = Path(releases_root)
    if root.exists() and not root.is_dir():
        raise ShelfManagerError(
            "releases-root exists and is not a directory: %s" % root
        )
    if not root.exists():
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ShelfManagerError(
                "cannot create releases-root %s: %s" % (root, exc)
            ) from exc
    if not root.is_dir():
        raise ShelfManagerError(
            "releases-root is not a directory: %s" % root
        )
    return root


def validate_release_name(release_name: str) -> str:
    """Reject names that would escape --releases-root or nest.

    Labeled assumption: only a single path segment is accepted.
    """
    name = str(release_name)
    if name.strip() == "":
        raise ShelfManagerError(
            "invalid --release-name (empty): %r" % release_name
        )
    if "\\" in name or "/" in name:
        raise ShelfManagerError(
            "invalid --release-name (path separator): %s" % release_name
        )
    if DRIVE_LETTER_RE.match(name):
        raise ShelfManagerError(
            "invalid --release-name (drive letter): %s" % release_name
        )
    candidate = Path(name)
    if candidate.is_absolute() or candidate.anchor:
        raise ShelfManagerError(
            "invalid --release-name (absolute path): %s" % release_name
        )
    parts = candidate.parts
    if len(parts) != 1 or parts[0] in (".", ".."):
        raise ShelfManagerError(
            "invalid --release-name (escapes releases-root): %s"
            % release_name
        )
    return name


def resolve_release_dir(releases_root: Path, release_name: str) -> Path:
    """Resolve <releases-root>/<release-name> as a direct child."""
    name = validate_release_name(release_name)
    root = Path(releases_root)
    release_dir = root / name
    try:
        root_resolved = root.resolve()
        resolved = release_dir.resolve()
    except OSError as exc:
        raise ShelfManagerError(
            "cannot resolve release directory %s: %s" % (release_dir, exc)
        ) from exc
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ShelfManagerError(
            "invalid --release-name (escapes releases-root): %s"
            % release_name
        ) from exc
    if resolved.parent != root_resolved:
        raise ShelfManagerError(
            "invalid --release-name (not a direct child of releases-root): %s"
            % release_name
        )
    return release_dir


# ---------------------------------------------------------------------------
# release
# ---------------------------------------------------------------------------


def release_to_shelf(
    input_path: PathLike,
    assets_dir: PathLike,
    releases_root: PathLike,
    release_name: Optional[str] = None,
    skin: str = "all",
    make_zip: bool = False,
    prev_json: Optional[PathLike] = None,
) -> dict:
    """Publish one edition, then refresh <releases-root>/catalog.html.

    Calls aasds_pipeline_cli.publish_release first. Calls
    aasds_catalog_builder.write_catalog only after publish succeeds.
    Raises on validation, publish, or catalog failures. Does not
    mutate input_path or prev_json.
    """
    if skin not in VALID_SKINS:
        raise ValueError(
            "invalid --skin: %s (expected auto, dossier, concierge, or all)"
            % skin
        )

    root = ensure_releases_root(releases_root)
    name = (
        default_release_name(input_path)
        if release_name is None
        else release_name
    )
    release_dir = resolve_release_dir(root, name)
    catalog_path = catalog_path_for(root)

    published = aasds_pipeline_cli.publish_release(
        input_path,
        assets_dir,
        release_dir,
        skin=skin,
        make_zip=make_zip,
        prev_json=prev_json,
    )

    out_dir = Path(published.get("release_dir") or release_dir)
    zip_path = published.get("zip_path")
    if zip_path is not None:
        zip_path = Path(zip_path)

    try:
        entries = aasds_catalog_builder.write_catalog(root, catalog_path)
    except aasds_catalog_builder.CatalogError as exc:
        # Labeled assumption: packed artifacts may remain.
        raise ShelfManagerError(
            "catalog refresh failed after a successful publish "
            "(release artifacts may remain): %s" % exc
        ) from exc

    return {
        "release_dir": out_dir,
        "release_name": name,
        "releases_root": root,
        "catalog_path": catalog_path,
        "zip_path": zip_path,
        "diff_path": published.get("diff_path"),
        "skin_mode": published.get("skin_mode", skin),
        "stem": published.get("stem"),
        "artifact_count": published.get("artifact_count"),
        "entries": entries,
        "entry_count": len(entries),
        "publish": published,
    }


def format_shelf_summary(result: Mapping[str, Any]) -> str:
    """Build a clear bilingual shelf-in summary for stdout."""
    lines = [
        "Shelf summary / 入架摘要",
        "release / 发布子目录: %s"
        % _display_path(result.get("release_dir", "")),
    ]
    zip_path = result.get("zip_path")
    if zip_path is not None:
        lines.append("zip: %s" % _display_path(zip_path))
    diff_path = result.get("diff_path")
    if diff_path is not None:
        lines.append("diff / 变更报告: %s" % _display_path(diff_path))
    lines.append(
        "catalog / 总书架: %s" % _display_path(result.get("catalog_path", ""))
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# audit-tree
# ---------------------------------------------------------------------------


def _rel_to_root(root: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve())).replace(
            "\\", "/"
        )
    except ValueError:
        return str(path)


def _check_script_encodings(root: Path, path: Path, issues: list) -> bool:
    label = _rel_to_root(root, path)
    if not path.is_file():
        issues.append("%s: required script is missing" % label)
        return False
    try:
        text = _read_text(path)
    except OSError as exc:
        issues.append("%s: cannot read script (%s)" % (label, exc))
        return False
    except UnicodeDecodeError as exc:
        issues.append("%s: script is not valid UTF-8 (%s)" % (label, exc))
        return False
    ok = True
    if UTF8_SIG_LITERAL_RE.search(text) is None:
        issues.append(
            '%s: missing encoding="utf-8-sig" read literal' % label
        )
        ok = False
    if UTF8_WRITE_LITERAL_RE.search(text) is None:
        issues.append(
            '%s: missing encoding="utf-8" write literal' % label
        )
        ok = False
    return ok


def _first_non_ascii_offset(raw: bytes) -> Optional[int]:
    for index, byte in enumerate(raw):
        if byte >= 128:
            return index
    return None


def _check_test_ascii(
    root: Path, path: Path, issues: list, required: bool
) -> bool:
    label = _rel_to_root(root, path)
    if not path.is_file():
        if required:
            issues.append("%s: required test file is missing" % label)
        return False
    try:
        raw = path.read_bytes()
    except OSError as exc:
        issues.append("%s: cannot read test file (%s)" % (label, exc))
        return False
    ok = True
    if raw.startswith(UTF8_BOM):
        issues.append("%s: UTF-8 BOM is present" % label)
        ok = False
    offset = _first_non_ascii_offset(raw)
    if offset is not None:
        issues.append(
            "%s: contains a non-ASCII byte at offset %s" % (label, offset)
        )
        ok = False
    return ok


def _discover_extra_tests(tests_dir: Path) -> list:
    required = set(REQUIRED_TESTS)
    extras = []
    seen = set()
    if not tests_dir.is_dir():
        return extras
    for pattern in TEST_GLOBS:
        for path in sorted(tests_dir.glob(pattern)):
            if path.name in seen or path.name in required:
                continue
            if not path.is_file():
                continue
            seen.add(path.name)
            extras.append(path)
    return extras


def run_audit_tree(root: PathLike) -> dict:
    """Inspect scripts/ and tests/ under an AASDS-001-style repo root.

    Returns a result dict with ok, issues, and counts. Does not raise
    on failed checks; main() prints locating errors and exits 2.
    """
    root_path = Path(root)
    issues: list = []
    scripts_checked = 0
    tests_checked = 0

    if not root_path.exists():
        issues.append("%s: audit-tree --root does not exist" % root_path)
    elif not root_path.is_dir():
        issues.append("%s: audit-tree --root is not a directory" % root_path)
    else:
        scripts_dir = root_path / "scripts"
        tests_dir = root_path / "tests"
        for name in REQUIRED_SCRIPTS:
            path = scripts_dir / name
            if _check_script_encodings(root_path, path, issues):
                scripts_checked += 1
        for name in REQUIRED_TESTS:
            path = tests_dir / name
            if _check_test_ascii(root_path, path, issues, required=True):
                tests_checked += 1
        for path in _discover_extra_tests(tests_dir):
            if _check_test_ascii(root_path, path, issues, required=False):
                tests_checked += 1

    return {
        "ok": not issues,
        "root": root_path,
        "scripts_checked": scripts_checked,
        "tests_checked": tests_checked,
        "issues": issues,
    }


def format_audit_ok(result: Mapping[str, Any]) -> str:
    return (
        "audit-tree ok: %s scripts declared encoding utf-8-sig and utf-8; "
        "%s test files are pure ASCII with no BOM"
        % (result.get("scripts_checked", 0), result.get("tests_checked", 0))
    )


def format_audit_failure(result: Mapping[str, Any]) -> str:
    issues = list(result.get("issues") or [])
    if not issues:
        return "audit-tree failed"
    return "audit-tree failed:\n" + "\n".join(
        "  %s" % item for item in issues
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "AASDS-001 shelf manager: one-shot release-to-shelf publish "
            "with automatic catalog refresh, and a 10-module frontend "
            "encoding audit-tree."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_rel = sub.add_parser(
        "release",
        help="Publish one edition and refresh releases-root/catalog.html",
    )
    p_rel.add_argument("--input", required=True, help="Path to AASDS-001 JSON")
    p_rel.add_argument(
        "--assets-dir",
        required=True,
        help="Directory of local media files",
    )
    p_rel.add_argument(
        "--releases-root",
        required=True,
        help="Directory of packaged releases; catalog.html is written here",
    )
    p_rel.add_argument(
        "--release-name",
        default=None,
        help=(
            "Subdirectory name under --releases-root "
            "(default: <input stem>_release)"
        ),
    )
    p_rel.add_argument(
        "--skin",
        default="all",
        choices=list(VALID_SKINS),
        help="Skin to render (default: all)",
    )
    p_rel.add_argument(
        "--zip",
        dest="make_zip",
        action="store_true",
        help="Also write and verify a sibling <release-dir>.zip archive",
    )
    p_rel.add_argument(
        "--prev-json",
        default=None,
        help="Previous edition JSON; C9 writes <stem>_diff.md after verify",
    )

    p_aud = sub.add_parser(
        "audit-tree",
        help="Check C2-C11 script encodings and test-file ASCII purity",
    )
    p_aud.add_argument(
        "--root",
        required=True,
        help="AASDS-001-style repo root containing scripts/ and tests/",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "release":
            result = release_to_shelf(
                args.input,
                args.assets_dir,
                args.releases_root,
                release_name=args.release_name,
                skin=args.skin,
                make_zip=args.make_zip,
                prev_json=args.prev_json,
            )
            print(format_shelf_summary(result))
            return EXIT_OK
        if args.command == "audit-tree":
            result = run_audit_tree(args.root)
            if result["ok"]:
                print(format_audit_ok(result))
                return EXIT_OK
            print(format_audit_failure(result), file=sys.stderr)
            return EXIT_FAIL
        parser.error("unknown command")
    except ShelfManagerError as exc:
        print("release failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except aasds_skin_router.HtmlQualityGateError as exc:
        print("release failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except aasds_release_verifier.ReleaseVerifyError as exc:
        print("release failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except aasds_release_verifier.ReleaseDiffError as exc:
        print("release failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except FileNotFoundError as exc:
        print("release failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except json.JSONDecodeError as exc:
        print("release failed: invalid JSON: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except ValueError as exc:
        print("release failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except OSError as exc:
        print("release failed: file error: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
