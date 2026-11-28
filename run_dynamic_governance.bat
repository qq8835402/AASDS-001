@echo off
setlocal
cd /d "%~dp0"

if not exist "reports" mkdir reports
if not exist "data" mkdir data

python scripts\giie_batch_orchestrator.py --data-dir data --db data\giie_ledger.sqlite --cards-dir reports\obsidian_cards --raw-json reports\aasds_intel_publication.json --governed-json reports\aasds_governed_publication.json --brief-md reports\GIIE_EXECUTIVE_BRIEF.md
if errorlevel 1 (
    echo ERROR: failed to orchestrate governed publication and executive brief
    exit /b %ERRORLEVEL%
)

REM Prefer scripts\aasds_skin_router.py when present; otherwise fall back to intelligence_dossier_skin.py.
if exist "scripts\aasds_skin_router.py" (
    python scripts\aasds_skin_router.py --input reports\aasds_governed_publication.json --out-dir reports\governed_html --skin all
    if errorlevel 1 (
        echo ERROR: failed to render reports\governed_html
        exit /b %ERRORLEVEL%
    )
) else (
    python scripts\intelligence_dossier_skin.py --input reports\aasds_governed_publication.json --output reports\giie_governed_dossier.html
    if errorlevel 1 (
        echo ERROR: failed to render reports\giie_governed_dossier.html
        exit /b %ERRORLEVEL%
    )
)

python scripts\giie_healthcheck.py --root . --db data\giie_ledger.sqlite
if errorlevel 1 (
    echo ERROR: failed healthcheck for the delivery tree and ledger
    exit /b %ERRORLEVEL%
)

echo Dynamic governance complete: reports\GIIE_EXECUTIVE_BRIEF.md
exit /b 0
