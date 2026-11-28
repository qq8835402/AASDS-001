#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 unified frontend publication pipeline console and doctor.

CLI:
    python scripts/aasds_pipeline_cli.py publish --input <json_path>
        --assets-dir <media_dir> --release-dir <out_dir>
        [--skin auto|dossier|concierge|all] [--zip]
        [--prev-json <old_json>]
    python scripts/aasds_pipeline_cli.py doctor --root <repo_root>

publish is a Fail Closed factory pipeline. It does not reimplement the
sealed C2-C8 tools; it only sequences them:

    1. aasds_release_packager.pack_release -- media inline, dual-skin
       render, five factory quality gates, MANIFEST.json, optional
       sibling zip (default --skin is all).
    2. aasds_release_verifier.verify_release on the new release
       directory, then (if --zip) on the sibling .zip. Both must pass
       before any later step.
    3. If --prev-json is given, aasds_release_verifier.write_diff_report
       writes <release-dir>/<stem>_diff.md (stem is the --input path
       stem). The previous JSON is --prev-json; the new JSON is the
       original --input file, not the bundled copy.
    4. A short factory summary is printed on stdout (artifact count,
       verify status, and zip / diff paths when they exist).

The input JSON and --prev-json are never mutated. --release-dir
parents are created by the sealed packager (this console does not
pre-create that directory). Packed release files are left in place
if a later verify or diff step fails, so the failure can be
diagnosed; this console does not delete a packed release on verify
failure.

Labeled assumption (post-sign diff sidecar vs C8 ghost-file rule):
    C8 verify_release treats any regular file under the release root
    other than MANIFEST.json and artifacts[] as a ghost and fails.
    C7 does not list <stem>_diff.md in the manifest and does not put
    it in the zip. Therefore directory (and zip) verify MUST run
    after pack and BEFORE writing <release-dir>/<stem>_diff.md.
    Otherwise --prev-json would make this console fail its own
    factory verify on the sidecar it is about to write.

    After a successful publish, the diff report lives in the release
    directory as a post-sign sidecar. It is not in MANIFEST.json and
    not in the zip. A later `verify --target <release-dir>` would
    flag that sidecar as a ghost unless it is moved out; a later
    verify of the zip should still pass. Sealed C7/C8 are not
    modified to special-case the diff file.

doctor is a frontend / pipeline health check of an AASDS-001-style
repo root (scripts/ and tests/). It confirms that the eight core
scripts exist and explicitly declare encoding="utf-8-sig" and
encoding="utf-8" literals, and that the eight corresponding test
files (plus any extra tests/test_*skin*.py or tests/test_aasds_*.py
matches) are 100% ASCII with no UTF-8 BOM. Any failure prints a
locating error on stderr and exits 2.

Exit codes:
    0  success
    2  factory failure (pack, quality gate, verify, diff) or doctor
       failure. argparse usage errors also use the stdlib default of 2.

Text reads use encoding="utf-8-sig". Text writes use encoding="utf-8"
(no BOM) and newline="\\n". Most product IO is delegated to sealed
modules; the helpers below still declare both encodings so doctor
and tests can grep this file.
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
)

TEST_GLOBS = ("test_*skin*.py", "test_aasds_*.py")

PathLike = Union[str, Path]


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _ensure_sibling_imports() -> None:
    folder = str(_script_dir())
    if folder not in sys.path:
        sys.path.insert(0, folder)


_ensure_sibling_imports()

import aasds_release_packager  # noqa: E402
import aasds_release_verifier  # noqa: E402
import aasds_skin_router  # noqa: E402


def _read_text(path: PathLike) -> str:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return handle.read()


def _write_text(path: PathLike, text: str) -> Path:
    """Write UTF-8 text with no BOM. Product files are normally written
    by sealed modules; this helper keeps the required write literal in
    this console and is used if this module itself writes text.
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


# ---------------------------------------------------------------------------
# publish
# ---------------------------------------------------------------------------


def publish_release(
    input_path: PathLike,
    assets_dir: PathLike,
    release_dir: PathLike,
    skin: str = "all",
    make_zip: bool = False,
    prev_json: Optional[PathLike] = None,
) -> dict:
    """Run the Fail Closed pack -> verify -> optional diff pipeline.

    Raises pack / gate / verify / diff errors. Does not mutate
    input_path or prev_json. Writes <stem>_diff.md only after both
    directory and (if requested) zip verify have succeeded.
    """
    if skin not in VALID_SKINS:
        raise ValueError(
            "invalid --skin: %s (expected auto, dossier, concierge, or all)"
            % skin
        )

    in_path = Path(input_path)
    packed = aasds_release_packager.pack_release(
        in_path,
        assets_dir,
        release_dir,
        skin=skin,
        make_zip=make_zip,
    )

    out_dir = Path(packed.get("release_dir") or release_dir)
    stem = packed.get("stem") or in_path.stem

    dir_verify = aasds_release_verifier.verify_release(out_dir)

    zip_path = packed.get("zip_path")
    zip_verify = None
    zip_verified: Optional[bool] = None
    if make_zip:
        if zip_path is None:
            raise aasds_release_verifier.ReleaseVerifyError(
                "publish --zip was set but pack_release did not return a zip path"
            )
        zip_verify = aasds_release_verifier.verify_release(zip_path)
        zip_verified = True

    diff_path = None
    diff_result = None
    if prev_json:
        diff_path = out_dir / ("%s_diff.md" % stem)
        # Written only after verify, as a post-sign sidecar that C8
        # would otherwise treat as a ghost file in the release directory.
        diff_result = aasds_release_verifier.write_diff_report(
            prev_json, in_path, diff_path
        )
        diff_path = Path(diff_result["output_path"])

    artifacts = list(packed.get("artifacts") or [])
    artifact_count = dir_verify.get("artifact_count", len(artifacts))
    return {
        "stem": stem,
        "skin_mode": packed.get("skin_mode", skin),
        "release_dir": out_dir,
        "pack": packed,
        "artifacts": artifacts,
        "artifact_count": artifact_count,
        "manifest_path": packed.get("manifest_path"),
        "dir_verify": dir_verify,
        "dir_verified": True,
        "zip_path": Path(zip_path) if zip_path is not None else None,
        "zip_verify": zip_verify,
        "zip_verified": zip_verified,
        "diff_path": diff_path,
        "diff": diff_result,
    }


def format_publish_summary(result: Mapping[str, Any]) -> str:
    """Build a concise bilingual factory summary for stdout."""
    lines = [
        "Factory summary / 出厂摘要",
        "artifacts / 产物数量: %s" % result.get("artifact_count", 0),
    ]
    dir_ok = result.get("dir_verified")
    parts = ["directory %s" % ("OK" if dir_ok else "FAIL")]
    if result.get("zip_verified") is not None:
        parts.append("zip %s" % ("OK" if result.get("zip_verified") else "FAIL"))
    lines.append("verify / 验签: %s" % "; ".join(parts))
    zip_path = result.get("zip_path")
    if zip_path is not None:
        lines.append("zip: %s" % _display_path(zip_path))
    diff_path = result.get("diff_path")
    if diff_path is not None:
        lines.append("diff / 变更报告: %s" % _display_path(diff_path))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------


def _rel_to_root(root: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve())).replace("\\", "/")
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


def _check_test_ascii(root: Path, path: Path, issues: list, required: bool) -> bool:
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


def run_doctor(root: PathLike) -> dict:
    """Inspect scripts/ and tests/ under an AASDS-001-style repo root.

    Returns a result dict with ok, issues, and counts. Does not raise
    on failed checks; main() prints locating errors and exits 2.
    """
    root_path = Path(root)
    issues: list = []
    scripts_checked = 0
    tests_checked = 0

    if not root_path.exists():
        issues.append("%s: doctor --root does not exist" % root_path)
    elif not root_path.is_dir():
        issues.append("%s: doctor --root is not a directory" % root_path)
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


def format_doctor_ok(result: Mapping[str, Any]) -> str:
    return (
        "doctor ok: %s scripts declared encoding utf-8-sig and utf-8; "
        "%s test files are pure ASCII with no BOM"
        % (result.get("scripts_checked", 0), result.get("tests_checked", 0))
    )


def format_doctor_failure(result: Mapping[str, Any]) -> str:
    issues = list(result.get("issues") or [])
    if not issues:
        return "doctor failed"
    return "doctor failed:\n" + "\n".join("  %s" % item for item in issues)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "AASDS-001 unified publication pipeline: one-shot publish "
            "with factory verify, optional edition diff, and a frontend "
            "encoding doctor."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pub = sub.add_parser(
        "publish",
        help="Pack, factory-verify, and optionally diff a publication",
    )
    p_pub.add_argument("--input", required=True, help="Path to AASDS-001 JSON")
    p_pub.add_argument(
        "--assets-dir",
        required=True,
        help="Directory of local media files",
    )
    p_pub.add_argument(
        "--release-dir",
        required=True,
        help="Directory to write the release (created by the packager)",
    )
    p_pub.add_argument(
        "--skin",
        default="all",
        choices=list(VALID_SKINS),
        help="Skin to render (default: all)",
    )
    p_pub.add_argument(
        "--zip",
        dest="make_zip",
        action="store_true",
        help="Also write and verify a sibling <release-dir>.zip archive",
    )
    p_pub.add_argument(
        "--prev-json",
        default=None,
        help="Previous edition JSON; write <stem>_diff.md after verify",
    )

    p_doc = sub.add_parser(
        "doctor",
        help="Check frontend script encodings and test-file ASCII purity",
    )
    p_doc.add_argument(
        "--root",
        required=True,
        help="AASDS-001-style repo root containing scripts/ and tests/",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "publish":
            result = publish_release(
                args.input,
                args.assets_dir,
                args.release_dir,
                skin=args.skin,
                make_zip=args.make_zip,
                prev_json=args.prev_json,
            )
            print(format_publish_summary(result))
            return EXIT_OK
        if args.command == "doctor":
            result = run_doctor(args.root)
            if result["ok"]:
                print(format_doctor_ok(result))
                return EXIT_OK
            print(format_doctor_failure(result), file=sys.stderr)
            return EXIT_FAIL
        parser.error("unknown command")
    except aasds_skin_router.HtmlQualityGateError as exc:
        print("publish failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except aasds_release_verifier.ReleaseVerifyError as exc:
        print("publish failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except aasds_release_verifier.ReleaseDiffError as exc:
        print("publish failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except FileNotFoundError as exc:
        print("publish failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except json.JSONDecodeError as exc:
        print("publish failed: invalid JSON: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except ValueError as exc:
        print("publish failed: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    except OSError as exc:
        print("publish failed: file error: %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
