#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AASDS-001 offline bookshelf catalog portal generator.

CLI:
    python scripts/aasds_catalog_builder.py --releases-root <dir>
        --output <catalog_html_path>

This tool is standalone. It does not import sealed C2-C9 modules and
does not mutate anything under --releases-root. Parent directories of
--output are created when missing.

Scan rules (labeled):
    * Only direct children of --releases-root are considered. Non-
      directories, loose files, and sibling .zip archives are skipped.
      There is no recursion and no zip unpacking.
    * A subdirectory is included only when it contains a regular file
      named MANIFEST.json. Directories without that file are skipped
      even if they already contain HTML or publication JSON.
    * A directory named MANIFEST.json (not a file) is not a manifest
      and the subdirectory is skipped.
    * Included subdirectories are ordered lexicographically by their
      directory name (Unicode / code-point order of the name string).
    * MANIFEST.json is read with encoding="utf-8-sig". It must be a
      JSON object. Unreadable or invalid JSON, or a non-object root,
      is a hard failure (exit 2) for that claimed release; the catalog
      is not written and an existing --output file is left untouched.
      skin_mode is taken from the manifest when it is a non-empty
      string or number; otherwise it is displayed as 未标注. Missing
      artifacts[] is not a hard failure; entry links are discovered
      from files that actually exist on disk.
    * Publication JSON: if one or more *_bundled.json files exist in
      the release directory, the lexicographically first name is used.
      If that preferred bundled file is unreadable, invalid JSON, or
      not a valid AASDS-001 publication (a JSON object with a mapping
      publication_meta), the run fails closed and does not fall back
      to a later bundled file or another JSON.
    * If no *_bundled.json is present, every other direct *.json file
      except MANIFEST.json is considered in lexicographic name order.
      The first file that is a valid publication is used; earlier
      unreadable or non-publication JSON files are skipped. If none
      are valid, the claimed release fails closed (exit 2).
    * publication_id, title, and edition come from publication_meta.
      Missing, null, or blank values are displayed as 未标注 and are
      never invented.
    * Event and source counts are the number of dict items in the
      events and sources arrays. A missing or non-list value counts
      as 0. Non-dict items in those arrays are skipped consistently
      and are not counted.
    * Entry files are discovered only as direct files that exist:
      index.html (exact name), *_dossier.html, *_concierge.html, and
      *_checklist.md. If several match a pattern, the
      lexicographically first name is used. No button or href is
      emitted for a file that does not exist.

Relative hrefs (labeled):
    Each href is a POSIX-style path (forward slashes only) from the
    parent directory of --output to the target file, computed with
    os.path.relpath and then normalised to "/". Hrefs are never
    absolute, never drive-letter paths, and never file:// or http(s)
    URLs, so the same catalog works when --output is written inside
    or outside --releases-root and opened via the file protocol.

Cover images (labeled simplification):
    Cover images are omitted entirely. The brief does not require
    them, and omitting them avoids copying http(s) covers or large
    data: URIs into the portal.

Empty bookshelf:
    If --releases-root exists as a directory but contains no valid
    release subdirectories, a readable empty-state HTML page (暂无
    发布包) is still written and the process exits 0.

Exit codes:
    0  catalog written (including the empty-bookshelf page)
    2  hard failure: missing or non-directory --releases-root,
       unreadable / invalid / non-object MANIFEST.json, missing or
       invalid publication JSON for a claimed release, or an output
       write error. argparse usage errors also use the stdlib
       default of 2. Hard failures do not create or overwrite
       --output; a partial sibling temp file is deleted.

Text reads use encoding="utf-8-sig". Text writes use encoding="utf-8"
(no BOM) and newline="\\n".
"""

from __future__ import annotations

import argparse
import fnmatch
import html
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


GENERATOR_NAME = "aasds_catalog_builder"
GENERATOR_VERSION = "1.0"

EXIT_OK = 0
EXIT_FAIL = 2

UNLABELED = "未标注"
EMPTY_BOOKSHELF = "暂无发布包"

LABEL_NAV = "双端导航"
LABEL_DOSSIER = "商务情报内参版"
LABEL_CONCIERGE = "奢华度假礼宾版"
LABEL_CHECKLIST = "校对清单"

MANIFEST_NAME = "MANIFEST.json"


class CatalogError(Exception):
    """Hard failure while scanning or writing the catalog (Fail Closed)."""


@dataclass(frozen=True)
class ReleaseEntry:
    """One scanned release subdirectory, ready for the catalog page."""

    dir_name: str
    dir_path: Path
    publication_id: str
    title: str
    edition: str
    skin_mode: str
    event_count: int
    source_count: int
    publication_json_name: str
    index_html: Optional[Path]
    dossier_html: Optional[Path]
    concierge_html: Optional[Path]
    checklist_md: Optional[Path]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Build a single-file offline AASDS-001 bookshelf catalog "
            "portal from packaged release directories."
        )
    )
    parser.add_argument(
        "--releases-root",
        required=True,
        help="Directory whose direct children are packaged releases.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Path of the catalog HTML file to write.",
    )
    return parser


def _read_json(path: Path) -> Any:
    """Read JSON with encoding utf-8-sig."""
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def _write_text(path: Path, text: str) -> None:
    """Write text as utf-8 with no BOM and newline='\\n', via a temp sibling."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        tmp_path.replace(path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _direct_files_matching(directory: Path, pattern: str) -> list[Path]:
    matches = []
    try:
        children = list(directory.iterdir())
    except OSError as exc:
        raise CatalogError(
            "catalog error: cannot list directory %s: %s" % (directory, exc)
        ) from exc
    for path in children:
        if path.is_file() and fnmatch.fnmatch(path.name, pattern):
            matches.append(path)
    matches.sort(key=lambda item: item.name)
    return matches


def _first_matching(directory: Path, pattern: str) -> Optional[Path]:
    matches = _direct_files_matching(directory, pattern)
    return matches[0] if matches else None


def _is_publication(data: Any) -> bool:
    return isinstance(data, dict) and isinstance(
        data.get("publication_meta"), Mapping
    )


def _display_text(value: Any) -> str:
    if value is None:
        return UNLABELED
    text = str(value).strip()
    return text if text else UNLABELED


def _skin_mode_from_manifest(manifest: Mapping[str, Any]) -> str:
    value = manifest.get("skin_mode")
    if isinstance(value, bool) or value is None:
        return UNLABELED
    if isinstance(value, (str, int, float)):
        return _display_text(value)
    return UNLABELED


def _count_dicts(value: Any) -> int:
    """Count dict items in a JSON array; missing or non-list values are 0."""
    if not isinstance(value, list):
        return 0
    return sum(1 for item in value if isinstance(item, dict))


def _load_publication(directory: Path) -> tuple[dict[str, Any], str]:
    bundled = _direct_files_matching(directory, "*_bundled.json")
    if bundled:
        path = bundled[0]
        try:
            data = _read_json(path)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise CatalogError(
                "catalog error: invalid bundled publication JSON in %s: %s"
                % (path, exc)
            ) from exc
        if not _is_publication(data):
            raise CatalogError(
                "catalog error: bundled file is not a valid AASDS-001 "
                "publication JSON: %s" % path
            )
        return data, path.name

    candidates = [
        path
        for path in _direct_files_matching(directory, "*.json")
        if path.name != MANIFEST_NAME
    ]
    for path in candidates:
        try:
            data = _read_json(path)
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if _is_publication(data):
            return data, path.name

    raise CatalogError(
        "catalog error: no valid publication JSON in claimed release: %s"
        % directory
    )


def _load_manifest(directory: Path, manifest_path: Path) -> dict[str, Any]:
    try:
        data = _read_json(manifest_path)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CatalogError(
            "catalog error: unreadable or invalid MANIFEST.json in %s: %s"
            % (directory, exc)
        ) from exc
    if not isinstance(data, dict):
        raise CatalogError(
            "catalog error: MANIFEST.json is not a JSON object in %s" % directory
        )
    return data


def _scan_one_release(directory: Path) -> ReleaseEntry:
    manifest_path = directory / MANIFEST_NAME
    manifest = _load_manifest(directory, manifest_path)
    data, json_name = _load_publication(directory)
    meta = data["publication_meta"]
    exact_index = directory / "index.html"
    return ReleaseEntry(
        dir_name=directory.name,
        dir_path=directory,
        publication_id=_display_text(meta.get("publication_id")),
        title=_display_text(meta.get("title")),
        edition=_display_text(meta.get("edition")),
        skin_mode=_skin_mode_from_manifest(manifest),
        event_count=_count_dicts(data.get("events")),
        source_count=_count_dicts(data.get("sources")),
        publication_json_name=json_name,
        index_html=exact_index if exact_index.is_file() else None,
        dossier_html=_first_matching(directory, "*_dossier.html"),
        concierge_html=_first_matching(directory, "*_concierge.html"),
        checklist_md=_first_matching(directory, "*_checklist.md"),
    )


def scan_releases(releases_root: Path) -> list[ReleaseEntry]:
    """Scan direct children of an existing releases root.

    Raises CatalogError when a claimed release (one that has
    MANIFEST.json) cannot be loaded safely. Directories without a
    manifest file are skipped.
    """
    try:
        children = list(releases_root.iterdir())
    except OSError as exc:
        raise CatalogError(
            "catalog error: cannot list releases-root %s: %s"
            % (releases_root, exc)
        ) from exc

    subdirs = [path for path in children if path.is_dir()]
    subdirs.sort(key=lambda item: item.name)

    entries: list[ReleaseEntry] = []
    for directory in subdirs:
        manifest_path = directory / MANIFEST_NAME
        if not manifest_path.is_file():
            continue
        entries.append(_scan_one_release(directory))
    return entries


def relative_href(catalog_path: Path, target: Path) -> str:
    """POSIX-style relative path from the catalog's parent to target."""
    start = catalog_path.resolve().parent
    dest = target.resolve()
    rel = os.path.relpath(str(dest), start=str(start))
    href = rel.replace("\\", "/")
    if href == ".":
        href = dest.name
    return href


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _button(href: str, label: str) -> str:
    return (
        '          <a class="btn" href="%s">%s</a>\n' % (_esc(href), _esc(label))
    )


def _render_card(entry: ReleaseEntry, catalog_path: Path) -> str:
    buttons = []
    if entry.index_html is not None:
        buttons.append(
            _button(relative_href(catalog_path, entry.index_html), LABEL_NAV)
        )
    if entry.dossier_html is not None:
        buttons.append(
            _button(
                relative_href(catalog_path, entry.dossier_html), LABEL_DOSSIER
            )
        )
    if entry.concierge_html is not None:
        buttons.append(
            _button(
                relative_href(catalog_path, entry.concierge_html),
                LABEL_CONCIERGE,
            )
        )
    if entry.checklist_md is not None:
        buttons.append(
            _button(
                relative_href(catalog_path, entry.checklist_md),
                LABEL_CHECKLIST,
            )
        )
    nav = (
        "        <nav class=\"card-links\" aria-label=\"%s\">\n%s        </nav>\n"
        % (_esc(entry.title), "".join(buttons))
        if buttons
        else ""
    )
    return (
        "      <article class=\"card\" data-release-dir=\"%s\" "
        "data-title=\"%s\" data-publication-id=\"%s\" data-edition=\"%s\">\n"
        "        <p class=\"dir-name\">%s</p>\n"
        "        <h2>%s</h2>\n"
        "        <dl class=\"meta\">\n"
        "          <div><dt>编号</dt><dd>%s</dd></div>\n"
        "          <div><dt>期号</dt><dd>%s</dd></div>\n"
        "          <div><dt>皮肤模式</dt><dd>%s</dd></div>\n"
        "          <div><dt>事件</dt><dd>%s</dd></div>\n"
        "          <div><dt>信源</dt><dd>%s</dd></div>\n"
        "        </dl>\n"
        "%s"
        "      </article>\n"
        % (
            _esc(entry.dir_name),
            _esc(entry.title),
            _esc(entry.publication_id),
            _esc(entry.edition),
            _esc(entry.dir_name),
            _esc(entry.title),
            _esc(entry.publication_id),
            _esc(entry.edition),
            _esc(entry.skin_mode),
            _esc(str(entry.event_count)),
            _esc(str(entry.source_count)),
            nav,
        )
    )


def _catalog_css() -> str:
    # System font stacks only. Local CJK face names are installed fonts,
    # not webfont fetches, and no @import or url() is used.
    return """    :root {
      color-scheme: dark;
      --bg: #141414;
      --bg-elev: #1c1c1c;
      --fg: #e8e8e8;
      --muted: #a3a3a3;
      --line: #3f3f3f;
      --accent: #d4d4d4;
    }
    * { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--fg);
      font-family: ui-sans-serif, system-ui, -apple-system, "PingFang SC",
        "Hiragino Sans GB", "Microsoft YaHei", "Segoe UI", sans-serif;
      line-height: 1.5;
    }
    body { min-height: 100vh; }
    .wrap { max-width: 64rem; margin: 0 auto; padding: 2.25rem 1.25rem 3rem; }
    .eyebrow {
      margin: 0 0 0.4rem;
      color: var(--muted);
      letter-spacing: 0.12em;
      font-size: 0.75rem;
      text-transform: uppercase;
    }
    h1 {
      margin: 0 0 0.6rem;
      font-size: 1.55rem;
      font-weight: 600;
      letter-spacing: 0.04em;
    }
    .lede { margin: 0 0 1.4rem; color: var(--muted); max-width: 42rem; }
    .filter-label {
      display: block;
      font-size: 0.85rem;
      color: var(--muted);
      margin-bottom: 1.5rem;
    }
    .filter-label input {
      display: block;
      width: 100%;
      margin-top: 0.4rem;
      padding: 0.7rem 0.8rem;
      border: 1px solid var(--line);
      background: var(--bg-elev);
      color: var(--fg);
      font: inherit;
      min-height: 2.75rem;
    }
    .filter-label input:focus {
      outline: none;
      border-color: var(--accent);
    }
    #filter-status { color: var(--muted); margin: 0 0 1rem; }
    .shelf {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(18rem, 1fr));
      gap: 1rem;
    }
    .card {
      background: var(--bg-elev);
      border: 1px solid var(--line);
      padding: 1.1rem 1.15rem 1.2rem;
      display: flex;
      flex-direction: column;
      gap: 0.65rem;
    }
    .dir-name {
      margin: 0;
      color: var(--muted);
      font-size: 0.75rem;
      letter-spacing: 0.02em;
    }
    .card h2 {
      margin: 0;
      font-size: 1.05rem;
      font-weight: 600;
      letter-spacing: 0.02em;
    }
    .meta { margin: 0; }
    .meta div {
      display: grid;
      grid-template-columns: 5.5rem 1fr;
      gap: 0.4rem;
      padding: 0.2rem 0;
      font-size: 0.88rem;
    }
    .meta dt { margin: 0; color: var(--muted); font-weight: 400; }
    .meta dd { margin: 0; }
    .card-links {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      margin-top: 0.35rem;
    }
    a.btn {
      display: block;
      text-decoration: none;
      color: #f5f5f5;
      border: 1px solid var(--line);
      padding: 0.7rem 0.85rem;
      min-height: 2.75rem;
    }
    a.btn:hover, a.btn:focus { border-color: var(--accent); outline: none; }
    .empty {
      border: 1px dashed var(--line);
      padding: 1.5rem 1.15rem;
      color: var(--muted);
    }
    footer {
      margin-top: 2rem;
      color: var(--muted);
      font-size: 0.75rem;
    }
"""


def _catalog_script() -> str:
    # Client-side only. Filters cards by title, publication_id, or edition.
    return """    (function () {
      var input = document.getElementById("catalog-filter");
      var shelf = document.getElementById("shelf");
      var status = document.getElementById("filter-status");
      if (!input || !shelf) {
        return;
      }
      var cards = shelf.querySelectorAll(".card");
      function norm(value) {
        return String(value || "").toLowerCase();
      }
      function apply() {
        var query = norm(input.value);
        var visible = 0;
        for (var i = 0; i < cards.length; i += 1) {
          var card = cards[i];
          var haystack = [
            card.getAttribute("data-title") || "",
            card.getAttribute("data-publication-id") || "",
            card.getAttribute("data-edition") || ""
          ].join(" ").toLowerCase();
          var show = !query || haystack.indexOf(query) !== -1;
          card.hidden = !show;
          if (show) {
            visible += 1;
          }
        }
        if (status) {
          status.hidden = (cards.length === 0) || (visible !== 0);
        }
      }
      input.addEventListener("input", apply);
      input.addEventListener("change", apply);
    })();
"""


def render_catalog_html(
    entries: Sequence[ReleaseEntry], catalog_path: Path
) -> str:
    """Render a deterministic, fully inlined catalog HTML document."""
    if entries:
        cards = "".join(_render_card(entry, catalog_path) for entry in entries)
        body_main = (
            '    <p id="filter-status" hidden>无匹配出版物</p>\n'
            '    <section class="shelf" id="shelf">\n'
            "%s"
            "    </section>\n" % cards
        )
    else:
        body_main = (
            '    <p class="empty" id="empty-state">%s</p>\n' % _esc(EMPTY_BOOKSHELF)
        )

    title = "AASDS-001 离线书架"
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-Hans">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "  <title>%s</title>\n"
        "  <style>\n"
        "%s"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        '  <div class="wrap">\n'
        "    <header>\n"
        '      <p class="eyebrow">AASDS-001</p>\n'
        "      <h1>离线书架</h1>\n"
        '      <p class="lede">'
        "多期发布包总目录。可在本地或 iPad 离线打开，无需联网。</p>\n"
        '      <label class="filter-label">筛选出版物\n'
        '        <input type="search" id="catalog-filter" '
        'placeholder="按标题、编号或期号筛选" autocomplete="off">\n'
        "      </label>\n"
        "    </header>\n"
        "%s"
        "    <footer>\n"
        "      <p>%s v%s</p>\n"
        "    </footer>\n"
        "  </div>\n"
        "  <script>\n"
        "%s"
        "  </script>\n"
        "</body>\n"
        "</html>\n"
        % (
            _esc(title),
            _catalog_css(),
            body_main,
            _esc(GENERATOR_NAME),
            _esc(GENERATOR_VERSION),
            _catalog_script(),
        )
    )


def build_catalog(
    releases_root: Path, output: Path
) -> tuple[list[ReleaseEntry], str]:
    """Scan --releases-root and render HTML. output is used only for hrefs.

    Does not write any file. Raises CatalogError when the root is
    missing or not a directory, or when a claimed release is corrupt.
    """
    root = Path(releases_root)
    catalog_path = Path(output)
    if not root.exists():
        raise CatalogError(
            "catalog error: releases-root does not exist: %s" % root
        )
    if not root.is_dir():
        raise CatalogError(
            "catalog error: releases-root is not a directory: %s" % root
        )
    entries = scan_releases(root)
    html_text = render_catalog_html(entries, catalog_path)
    return entries, html_text


def write_catalog(releases_root: Path, output: Path) -> list[ReleaseEntry]:
    """Scan, render, and write the catalog HTML at output.

    Creates parent directories of output when missing. Returns the
    scanned release list (empty when the empty-bookshelf page is
    written). Does not mutate --releases-root.
    """
    entries, html_text = build_catalog(releases_root, output)
    try:
        _write_text(Path(output), html_text)
    except OSError as exc:
        raise CatalogError(
            "catalog error: cannot write catalog %s: %s" % (output, exc)
        ) from exc
    return entries


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        entries = write_catalog(Path(args.releases_root), Path(args.output))
    except CatalogError as exc:
        sys.stderr.write("%s\n" % exc)
        return EXIT_FAIL
    sys.stdout.write(
        "catalog: %d release(s) -> %s\n" % (len(entries), args.output)
    )
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
