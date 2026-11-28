# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 offline bookshelf catalog (ASCII only)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_catalog_builder as catalog  # noqa: E402

SCRIPT = SCRIPTS_DIR / "aasds_catalog_builder.py"
UTF8_BOM = b"\xef\xbb\xbf"

UNLABELED = "\u672a\u6807\u6ce8"
EMPTY_STATE = "\u6682\u65e0\u53d1\u5e03\u5305"
LABEL_NAV = "\u53cc\u7aef\u5bfc\u822a"
LABEL_DOSSIER = "\u5546\u52a1\u60c5\u62a5\u5185\u53c2\u7248"
LABEL_CONCIERGE = "\u5962\u534e\u5ea6\u5047\u793c\u5bbe\u7248"
LABEL_CHECKLIST = "\u6821\u5bf9\u6e05\u5355"

CDN_NEEDLES = (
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

ATTR_FETCH_RE = re.compile(
    r"""\b(?:src|href)\s*=\s*(['"]?)\s*https?:""",
    re.IGNORECASE,
)
IMPORT_RE = re.compile(r"@import\b", re.IGNORECASE)
SCRIPT_OPEN_RE = re.compile(r"<script\b([^>]*)>", re.IGNORECASE)
HREF_RE = re.compile(r'href="([^"]*)"')
CARD_DIR_RE = re.compile(r'data-release-dir="([^"]*)"')


def _publication(
    publication_id,
    title,
    edition,
    events=None,
    sources=None,
    extra_event_junk=None,
):
    payload = {
        "publication_meta": {
            "publication_id": publication_id,
            "title": title,
            "edition": edition,
            "brand_code": "AASDS-001",
        },
        "sources": list(sources or []),
        "events": list(events or []),
    }
    if extra_event_junk is not None:
        payload["events"].extend(extra_event_junk)
    return payload


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _write_manifest(release_dir, skin_mode="all", artifacts=None):
    payload = {
        "skin_mode": skin_mode,
        "bundled_stats": {"inlined": 0},
        "artifacts": list(artifacts or []),
    }
    _write_json(release_dir / "MANIFEST.json", payload)


def _touch(path, text="placeholder\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _make_release(
    root,
    dir_name,
    publication,
    skin_mode="all",
    bundled_name=None,
    files=None,
    json_name=None,
):
    release_dir = root / dir_name
    release_dir.mkdir(parents=True, exist_ok=True)
    _write_manifest(release_dir, skin_mode=skin_mode)
    if bundled_name is None and json_name is None:
        bundled_name = "%s_bundled.json" % dir_name
    if bundled_name is not None:
        _write_json(release_dir / bundled_name, publication)
    if json_name is not None:
        _write_json(release_dir / json_name, publication)
    wanted = files
    if wanted is None:
        wanted = (
            "index.html",
            "%s_dossier.html" % dir_name,
            "%s_concierge.html" % dir_name,
            "%s_checklist.md" % dir_name,
        )
    for name in wanted:
        _touch(release_dir / name, "<html><body>%s</body></html>\n" % name)
    return release_dir


def _run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def _hrefs(html_text):
    return HREF_RE.findall(html_text)


def _card_dirs(html_text):
    return CARD_DIR_RE.findall(html_text)


def _resolve_href(catalog_path, href):
    assert href, "empty href"
    assert "\\" not in href
    assert not href.startswith("file:")
    assert not href.startswith("http:")
    assert not href.startswith("https:")
    assert not href.startswith("/")
    assert not re.match(r"^[A-Za-z]:", href)
    target = (catalog_path.parent / href).resolve()
    assert target.is_file(), "href %r does not resolve to a file from %s" % (
        href,
        catalog_path.parent,
    )
    return target


def _assert_no_cdn(html_text):
    lowered = html_text.lower()
    for needle in CDN_NEEDLES:
        assert needle.lower() not in lowered, "CDN needle present: %s" % needle
    assert ATTR_FETCH_RE.search(html_text) is None
    assert IMPORT_RE.search(html_text) is None


def _assert_inlined_filter(html_text):
    opens = SCRIPT_OPEN_RE.findall(html_text)
    assert opens, "filter JS must be inlined in a script tag"
    for attrs in opens:
        assert "src=" not in attrs.lower()
    assert "catalog-filter" in html_text
    assert "data-publication-id" in html_text
    assert "indexOf" in html_text or "includes" in html_text


def test_multi_release_aggregation_lexicographic_order(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()

    alpha_title = "Alpha <Title> & Co"
    beta_title = "\u6fb3\u95e8\u5e74\u5ea6\u753b\u518c"
    _make_release(
        root,
        "zeta_pack",
        _publication(
            "PUB-ZETA",
            alpha_title,
            "Edition Z",
            events=[{"event_id": "E1"}, {"event_id": "E2"}, {"event_id": "E3"}],
            sources=[{"source_id": "S1"}],
            extra_event_junk=["skip-me", 12, None],
        ),
        skin_mode="dossier",
    )
    _make_release(
        root,
        "alpha_pack",
        _publication(
            "PUB-ALPHA",
            beta_title,
            "2026 \u5178\u85cf\u7248",
            events=[{"event_id": "E1"}, {"event_id": "E2"}],
            sources=[{"source_id": "S1"}, {"source_id": "S2"}, {"source_id": "S3"}],
        ),
        skin_mode="all",
    )
    skipped = root / "notes_only"
    skipped.mkdir()
    _write_json(
        skipped / "notes.json",
        _publication("PUB-SKIP", "Should Be Skipped", "N/A"),
    )
    _touch(skipped / "index.html")
    _touch(root / "loose.json", "{}\n")
    _touch(root / "bundle.zip", "PK\x03\x04not-a-real-zip")

    output = tmp_path / "catalog.html"
    result = _run("--releases-root", str(root), "--output", str(output))
    assert result.returncode == 0, result.stderr
    raw = output.read_bytes()
    assert not raw.startswith(UTF8_BOM)
    html_text = raw.decode("utf-8")

    dirs = _card_dirs(html_text)
    assert dirs == ["alpha_pack", "zeta_pack"]
    assert "Should Be Skipped" not in html_text
    assert "notes_only" not in html_text
    assert "PUB-SKIP" not in html_text

    alpha_idx = html_text.index('data-release-dir="alpha_pack"')
    zeta_idx = html_text.index('data-release-dir="zeta_pack"')
    assert alpha_idx < zeta_idx

    assert "PUB-ALPHA" in html_text
    assert "PUB-ZETA" in html_text
    assert beta_title in html_text
    assert "Edition Z" in html_text
    assert "2026 \u5178\u85cf\u7248" in html_text
    assert "Alpha &lt;Title&gt; &amp; Co" in html_text
    assert "Alpha <Title>" not in html_text

    alpha_card = html_text[alpha_idx:zeta_idx]
    zeta_card = html_text[zeta_idx:]
    assert ">all<" in alpha_card
    assert ">dossier<" in zeta_card
    assert ">2<" in alpha_card  # events
    assert ">3<" in alpha_card  # sources
    assert ">3<" in zeta_card  # events; junk items skipped
    assert ">1<" in zeta_card  # sources


def test_relative_hrefs_catalog_outside_releases_root(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()
    _make_release(
        root,
        "edition_one",
        _publication("PUB-1", "First Book", "Vol 1", events=[{}], sources=[{}]),
        skin_mode="all",
    )
    output = tmp_path / "catalog.html"
    entries = catalog.write_catalog(root, output)
    assert len(entries) == 1
    html_text = output.read_text(encoding="utf-8")
    hrefs = _hrefs(html_text)
    assert hrefs, "expected entry hrefs"
    for href in hrefs:
        target = _resolve_href(output, href)
        assert root.resolve() in target.parents
        assert "edition_one" in href.split("/")
    names = {Path(href).name for href in hrefs}
    assert "index.html" in names
    assert "edition_one_dossier.html" in names
    assert "edition_one_concierge.html" in names
    assert "edition_one_checklist.md" in names
    assert LABEL_NAV in html_text
    assert LABEL_DOSSIER in html_text
    assert LABEL_CONCIERGE in html_text
    assert LABEL_CHECKLIST in html_text


def test_relative_hrefs_catalog_inside_releases_root(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()
    _make_release(
        root,
        "edition_two",
        _publication("PUB-2", "Second Book", "Vol 2", events=[{}], sources=[{}]),
    )
    output = root / "catalog.html"
    catalog.write_catalog(root, output)
    html_text = output.read_text(encoding="utf-8")
    hrefs = _hrefs(html_text)
    assert hrefs
    for href in hrefs:
        target = _resolve_href(output, href)
        assert target.is_file()
        assert href.startswith("edition_two/")
        assert not href.startswith("..")


def test_missing_entry_files_omit_buttons(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()
    _make_release(
        root,
        "partial",
        _publication("PUB-P", "Partial Book", "Vol P"),
        files=("index.html", "partial_dossier.html"),
    )
    output = tmp_path / "out" / "catalog.html"
    catalog.write_catalog(root, output)
    html_text = output.read_text(encoding="utf-8")
    assert LABEL_NAV in html_text
    assert LABEL_DOSSIER in html_text
    assert LABEL_CONCIERGE not in html_text
    assert LABEL_CHECKLIST not in html_text
    hrefs = _hrefs(html_text)
    names = {Path(href).name for href in hrefs}
    assert names == {"index.html", "partial_dossier.html"}


def test_zero_cdn_and_inlined_filter_js(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()
    _make_release(
        root,
        "pack_a",
        _publication("PUB-A", "Book A", "Ed A", events=[{}], sources=[{}]),
    )
    output = tmp_path / "catalog.html"
    catalog.write_catalog(root, output)
    html_text = output.read_text(encoding="utf-8")
    _assert_no_cdn(html_text)
    _assert_inlined_filter(html_text)
    assert "http://" not in html_text
    assert "https://" not in html_text


def test_empty_releases_root_writes_empty_state_exit_0_no_bom(tmp_path):
    root = tmp_path / "empty_root"
    root.mkdir()
    output = tmp_path / "catalog.html"
    result = _run("--releases-root", str(root), "--output", str(output))
    assert result.returncode == 0, result.stderr
    raw = output.read_bytes()
    assert not raw.startswith(UTF8_BOM)
    html_text = raw.decode("utf-8")
    assert html_text.startswith("<!DOCTYPE html>")
    assert EMPTY_STATE in html_text
    assert 'id="empty-state"' in html_text
    _assert_no_cdn(html_text)
    _assert_inlined_filter(html_text)
    assert "catalog-filter" in html_text


def test_non_release_children_only_is_empty_state(tmp_path):
    root = tmp_path / "almost"
    root.mkdir()
    (root / "readme.txt").write_text("hello\n", encoding="utf-8")
    orphan = root / "orphan"
    orphan.mkdir()
    _write_json(orphan / "book.json", _publication("X", "Orphan", "1"))
    _touch(orphan / "index.html")
    output = tmp_path / "catalog.html"
    result = _run("--releases-root", str(root), "--output", str(output))
    assert result.returncode == 0, result.stderr
    html_text = output.read_text(encoding="utf-8")
    assert EMPTY_STATE in html_text
    assert "Orphan" not in html_text
    assert _card_dirs(html_text) == []


def test_missing_releases_root_exits_2_and_does_not_write_output(tmp_path):
    missing = tmp_path / "no_such_root"
    output = tmp_path / "nested" / "catalog.html"
    result = _run("--releases-root", str(missing), "--output", str(output))
    assert result.returncode == 2
    assert "does not exist" in result.stderr
    assert not output.exists()
    assert not (tmp_path / "nested").exists()


def test_releases_root_is_file_exits_2(tmp_path):
    bogus = tmp_path / "not_a_dir"
    bogus.write_text("nope\n", encoding="utf-8")
    output = tmp_path / "catalog.html"
    result = _run("--releases-root", str(bogus), "--output", str(output))
    assert result.returncode == 2
    assert "not a directory" in result.stderr
    assert not output.exists()


def test_invalid_manifest_json_fail_closed_does_not_overwrite(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()
    good = _make_release(
        root,
        "good_pack",
        _publication("PUB-G", "Good", "1", events=[{}], sources=[{}]),
    )
    bad = root / "bad_pack"
    bad.mkdir()
    (bad / "MANIFEST.json").write_text("{not-json", encoding="utf-8")
    _write_json(bad / "bad_bundled.json", _publication("PUB-B", "Bad", "9"))

    output = tmp_path / "catalog.html"
    _touch(output, "<html>keep-me</html>\n")
    before = output.read_bytes()

    result = _run("--releases-root", str(root), "--output", str(output))
    assert result.returncode == 2
    assert "MANIFEST.json" in result.stderr
    assert output.read_bytes() == before
    assert not (output.with_name(output.name + ".tmp")).exists()
    # The sibling valid release must not have been mutated either.
    assert (good / "MANIFEST.json").is_file()


def test_fallback_publication_json_when_no_bundled(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()
    release_dir = root / "fallback_pack"
    release_dir.mkdir()
    _write_manifest(release_dir, skin_mode="concierge")
    _write_json(release_dir / "aaa_notes.json", {"hello": "nope"})
    _write_json(
        release_dir / "mmm_publication.json",
        _publication(
            "PUB-FB",
            "Fallback Book",
            "FB-1",
            events=[{"event_id": "E1"}],
            sources=[],
        ),
    )
    _touch(release_dir / "index.html")
    output = tmp_path / "catalog.html"
    entries = catalog.write_catalog(root, output)
    assert len(entries) == 1
    assert entries[0].publication_json_name == "mmm_publication.json"
    assert entries[0].publication_id == "PUB-FB"
    assert entries[0].title == "Fallback Book"
    assert entries[0].skin_mode == "concierge"
    assert entries[0].event_count == 1
    assert entries[0].source_count == 0
    html_text = output.read_text(encoding="utf-8")
    assert "PUB-FB" in html_text
    assert "Fallback Book" in html_text


def test_missing_meta_fields_display_unlabeled(tmp_path):
    root = tmp_path / "releases"
    root.mkdir()
    release_dir = root / "blank_meta"
    release_dir.mkdir()
    _write_manifest(release_dir, skin_mode="")
    _write_json(
        release_dir / "blank_bundled.json",
        {
            "publication_meta": {"title": "   ", "publication_id": None},
            "events": {},
            "sources": [{"source_id": "S1"}, "nope"],
        },
    )
    output = tmp_path / "catalog.html"
    entries = catalog.write_catalog(root, output)
    assert entries[0].title == UNLABELED
    assert entries[0].publication_id == UNLABELED
    assert entries[0].edition == UNLABELED
    assert entries[0].skin_mode == UNLABELED
    assert entries[0].event_count == 0
    assert entries[0].source_count == 1
    html_text = output.read_text(encoding="utf-8")
    assert UNLABELED in html_text


def test_encodings_declared_in_builder_source():
    source = SCRIPT.read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source
    assert 'newline="\\n"' in source or "newline='\\n'" in source


def test_importable_api_and_parent_dir_created(tmp_path):
    parser = catalog.build_parser()
    args = parser.parse_args(
        ["--releases-root", str(tmp_path / "r"), "--output", str(tmp_path / "c.html")]
    )
    assert args.releases_root.endswith("r")
    assert args.output.endswith("c.html")

    root = tmp_path / "r"
    root.mkdir()
    output = tmp_path / "deep" / "nested" / "catalog.html"
    code = catalog.main(["--releases-root", str(root), "--output", str(output)])
    assert code == catalog.EXIT_OK
    assert output.is_file()


def _optional_preview_dirs():
    here = Path(__file__).resolve()
    task_root = here.parents[1]
    workspace = task_root.parent if task_root.name.startswith("giie-task-") else task_root
    candidates = [
        workspace / "giie-task-20261126-c7" / "out" / "publication_data_release",
        workspace / "giie-task-20261126-c7" / "out" / "macao_2026_events_release",
        workspace / "giie-task-20261126-c9" / "out" / "preview_release",
    ]
    return [path for path in candidates if (path / "MANIFEST.json").is_file()]


@pytest.mark.skipif(
    not _optional_preview_dirs(),
    reason="optional C7/C9 preview release folders are not present",
)
def test_optional_preview_releases_smoke(tmp_path):
    previews = _optional_preview_dirs()
    root = tmp_path / "preview_root"
    root.mkdir()
    for src in previews:
        shutil.copytree(src, root / src.name)
    output = tmp_path / "catalog.html"
    result = _run("--releases-root", str(root), "--output", str(output))
    assert result.returncode == 0, result.stderr
    raw = output.read_bytes()
    assert not raw.startswith(UTF8_BOM)
    html_text = raw.decode("utf-8")
    _assert_no_cdn(html_text)
    _assert_inlined_filter(html_text)
    dirs = _card_dirs(html_text)
    assert dirs == sorted(path.name for path in previews)
    assert len(dirs) == len(previews)
    hrefs = _hrefs(html_text)
    assert hrefs
    for href in hrefs:
        _resolve_href(output, href)


def test_test_file_is_pure_ascii():
    raw = Path(__file__).read_bytes()
    assert not raw.startswith(UTF8_BOM)
    text = raw.decode("ascii")
    for index, char in enumerate(text):
        assert ord(char) < 128, "non-ASCII at offset %d: %r" % (index, char)
