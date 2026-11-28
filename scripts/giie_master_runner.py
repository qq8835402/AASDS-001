"""GIIE master runner: orchestrate, MOC, HTML, and healthcheck.

Zero-memory CLI:

    python scripts/giie_master_runner.py --root <repo_root> [--only-approved]

--root defaults to the current working directory, not the script directory.
--only-approved is forwarded only to giie_batch_orchestrator.orchestrate.
Default filter mode is otherwise unchanged (drop REJECTED; keep APPROVED,
PENDING_HUMAN, and exemption R4).

Four-stage Fail Closed pipeline. Any stage exception or a failed
healthcheck stops later stages and returns exit code 2.

  1) giie_batch_orchestrator.orchestrate -- discover GIIE-TASK-*.json
     under <root>/data, import, export raw JSON, filter to governed
     JSON, and write the executive brief.
  2) giie_obsidian_moc.write_moc -- refresh the Obsidian MOC index at
     <root>/reports/obsidian_cards/_GIIE_INDEX_MOC.md. Existing cards
     are not rewritten.
  3) Render offline HTML from the FILTERED governed JSON:
     if <root>/scripts/aasds_skin_router.py exists, import that file
     and call render_and_export(..., skin="all") into
     <root>/reports/governed_html; otherwise call
     intelligence_dossier_skin.render_file and write
     <root>/reports/giie_governed_dossier.html.
  4) giie_healthcheck.run_healthcheck(root, db_path). If not result.ok,
     print every issue and exit 2.

Text file reads always use encoding="utf-8-sig".
Text file writes always use encoding="utf-8".
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Optional, Sequence, Union


_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from giie_batch_orchestrator import orchestrate  # noqa: E402
from giie_healthcheck import HealthcheckResult, run_healthcheck  # noqa: E402
from giie_obsidian_moc import DEFAULT_MOC_FILENAME, write_moc  # noqa: E402
from intelligence_dossier_skin import render_file  # noqa: E402


READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

EXIT_OK = 0
EXIT_FAIL = 2

ROUTER_FILENAME = "aasds_skin_router.py"
HTML_MODE_ROUTER = "router"
HTML_MODE_FALLBACK = "fallback"

PathLike = Union[str, Path]


class HealthcheckFailed(RuntimeError):
    """Raised when stage 4 returns a HealthcheckResult that is not ok."""

    def __init__(self, result: HealthcheckResult) -> None:
        self.result = result
        count = len(result.issues or [])
        super().__init__("healthcheck failed ({0} issue(s))".format(count))


def read_text(path: PathLike) -> str:
    """Read a text file with encoding="utf-8-sig" (BOM-tolerant)."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def write_text(path: PathLike, content: str) -> None:
    """Write a text file with encoding="utf-8" (no BOM)."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "w", encoding="utf-8") as handle:
        handle.write(content)


def default_paths(root: PathLike) -> dict[str, Path]:
    """Return the canonical pipeline paths under --root."""
    base = Path(root)
    cards_dir = base / "reports" / "obsidian_cards"
    return {
        "root": base,
        "data_dir": base / "data",
        "db_path": base / "data" / "giie_ledger.sqlite",
        "cards_dir": cards_dir,
        "raw_json": base / "reports" / "aasds_intel_publication.json",
        "governed_json": base / "reports" / "aasds_governed_publication.json",
        "brief_md": base / "reports" / "GIIE_EXECUTIVE_BRIEF.md",
        "moc_path": cards_dir / DEFAULT_MOC_FILENAME,
        "html_fallback": base / "reports" / "giie_governed_dossier.html",
        "html_out_dir": base / "reports" / "governed_html",
        "router_path": base / "scripts" / ROUTER_FILENAME,
    }


def ensure_directories(paths: dict[str, Path]) -> None:
    """Create data, reports, and cards directories before calling stages."""
    paths["data_dir"].mkdir(parents=True, exist_ok=True)
    paths["cards_dir"].mkdir(parents=True, exist_ok=True)
    paths["raw_json"].parent.mkdir(parents=True, exist_ok=True)


def resolve_root(root: Optional[PathLike] = None) -> Path:
    """Return --root, or the current working directory when omitted."""
    if root is None:
        return Path.cwd()
    return Path(root)


def validate_root(root: PathLike) -> Path:
    """Require a real directory; missing or non-directory paths fail closed."""
    base = Path(root)
    if not base.exists():
        raise FileNotFoundError("root path not found: {0}".format(base))
    if not base.is_dir():
        raise FileNotFoundError("root path is not a directory: {0}".format(base))
    return base


def load_skin_router(router_path: PathLike) -> Any:
    """Import aasds_skin_router from the exact file under <root>/scripts/."""
    destination = Path(router_path)
    if not destination.is_file():
        raise FileNotFoundError("skin router not found: {0}".format(destination))
    module_name = "giie_master_aasds_skin_router"
    spec = importlib.util.spec_from_file_location(module_name, destination)
    if spec is None or spec.loader is None:
        raise ImportError("cannot import skin router from {0}".format(destination))
    module = importlib.util.module_from_spec(spec)
    router_dir = str(destination.parent.resolve())
    if router_dir not in sys.path:
        sys.path.insert(0, router_dir)
    spec.loader.exec_module(module)
    if not hasattr(module, "render_and_export"):
        raise ImportError(
            "skin router has no render_and_export: {0}".format(destination)
        )
    return module


def render_offline_html(paths: dict[str, Path]) -> tuple[Path, str]:
    """Stage 3: render HTML from the filtered governed JSON.

    Returns (artifact_path, mode) where mode is "router" or "fallback".
    """
    governed = paths["governed_json"]
    router_path = paths["router_path"]
    if router_path.is_file():
        module = load_skin_router(router_path)
        out_dir = paths["html_out_dir"]
        out_dir.mkdir(parents=True, exist_ok=True)
        module.render_and_export(
            input_path=governed,
            out_dir=out_dir,
            skin="all",
        )
        return out_dir, HTML_MODE_ROUTER
    output = paths["html_fallback"]
    render_file(input_path=governed, output_path=output)
    return output, HTML_MODE_FALLBACK


def run_master(
    root: Optional[PathLike] = None,
    only_approved: bool = False,
) -> dict[str, Any]:
    """Run the four-stage master pipeline. Raises on any stage failure."""
    base = validate_root(resolve_root(root))
    paths = default_paths(base)
    ensure_directories(paths)

    orchestration = orchestrate(
        data_dir=paths["data_dir"],
        db_path=paths["db_path"],
        cards_dir=paths["cards_dir"],
        raw_json=paths["raw_json"],
        governed_json=paths["governed_json"],
        brief_md=paths["brief_md"],
        only_approved=only_approved,
    )

    moc_path = write_moc(
        db_path=paths["db_path"],
        cards_dir=paths["cards_dir"],
        output=paths["moc_path"],
    )

    html_path, html_mode = render_offline_html(paths)

    health = run_healthcheck(paths["root"], paths["db_path"])
    if not health.ok:
        raise HealthcheckFailed(health)

    return {
        "root": str(paths["root"]),
        "only_approved": bool(only_approved),
        "orchestration": orchestration,
        "brief_md": str(paths["brief_md"]),
        "moc_path": str(moc_path),
        "html_path": str(html_path),
        "html_mode": html_mode,
        "governed_json": str(paths["governed_json"]),
        "raw_json": str(paths["raw_json"]),
        "db_path": str(paths["db_path"]),
        "healthcheck": health,
    }


def format_success(result: dict[str, Any]) -> str:
    """Render a short ASCII success summary for stdout."""
    return (
        "MASTER OK\n"
        "brief: {0}\n"
        "moc: {1}\n"
        "html: {2}\n"
        "healthcheck: OK\n".format(
            result.get("brief_md") or "",
            result.get("moc_path") or "",
            result.get("html_path") or "",
        )
    )


def write_healthcheck_issues(result: HealthcheckResult) -> None:
    """Print every healthcheck issue to stderr, then a closing ERROR."""
    for issue in result.issues or []:
        text = issue if str(issue).startswith("ERROR:") else "ERROR: {0}".format(issue)
        sys.stderr.write(text + "\n")
    sys.stderr.write("ERROR: healthcheck failed\n")
    sys.stderr.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the GIIE master pipeline: orchestrate packs, refresh the "
            "Obsidian MOC, render offline HTML, and run a healthcheck."
        )
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Repository root (default: current working directory)",
    )
    parser.add_argument(
        "--only-approved",
        action="store_true",
        dest="only_approved",
        help=(
            "Forwarded only to orchestrate; keep only APPROVED and "
            "exemption R4 records in the governed JSON"
        ),
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    root = Path(args.root) if args.root is not None else Path.cwd()
    try:
        result = run_master(root=root, only_approved=args.only_approved)
    except HealthcheckFailed as exc:
        write_healthcheck_issues(exc.result)
        return EXIT_FAIL
    except FileNotFoundError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return EXIT_FAIL
    except (
        OSError,
        ValueError,
        ImportError,
        sqlite3.Error,
        json.JSONDecodeError,
    ) as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return EXIT_FAIL
    except Exception as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return EXIT_FAIL
    sys.stdout.write(format_success(result))
    sys.stdout.flush()
    return EXIT_OK


__all__ = [
    "EXIT_FAIL",
    "EXIT_OK",
    "HTML_MODE_FALLBACK",
    "HTML_MODE_ROUTER",
    "HealthcheckFailed",
    "READ_ENCODING",
    "ROUTER_FILENAME",
    "WRITE_ENCODING",
    "build_parser",
    "default_paths",
    "ensure_directories",
    "format_success",
    "load_skin_router",
    "main",
    "read_text",
    "render_offline_html",
    "resolve_root",
    "run_master",
    "validate_root",
    "write_healthcheck_issues",
    "write_text",
]


if __name__ == "__main__":
    raise SystemExit(main())
