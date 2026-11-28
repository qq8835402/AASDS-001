@echo off
setlocal
cd /d "%~dp0"

if not exist "reports" mkdir reports
if not exist "data" mkdir data

python scripts\giie_batch_importer.py --input data\GIIE-TASK-20261126-A.json --db data\giie_ledger.sqlite --cards-dir reports\obsidian_cards
if errorlevel 1 (
    echo ERROR: failed to import data\GIIE-TASK-20261126-A.json
    exit /b %ERRORLEVEL%
)

python scripts\giie_batch_importer.py --input data\GIIE-TASK-20261126-A2.json --db data\giie_ledger.sqlite --cards-dir reports\obsidian_cards
if errorlevel 1 (
    echo ERROR: failed to import data\GIIE-TASK-20261126-A2.json
    exit /b %ERRORLEVEL%
)

if exist "data\GIIE-TASK-20261126-A3.json" (
    python scripts\giie_batch_importer.py --input data\GIIE-TASK-20261126-A3.json --db data\giie_ledger.sqlite --cards-dir reports\obsidian_cards
    if errorlevel 1 (
        echo ERROR: failed to import data\GIIE-TASK-20261126-A3.json
        exit /b %ERRORLEVEL%
    )
)

if exist "data\GIIE-TASK-20261126-A4.json" (
    python scripts\giie_batch_importer.py --input data\GIIE-TASK-20261126-A4.json --db data\giie_ledger.sqlite --cards-dir reports\obsidian_cards
    if errorlevel 1 (
        echo ERROR: failed to import data\GIIE-TASK-20261126-A4.json
        exit /b %ERRORLEVEL%
    )
)

REM Growing --input list: A and A2 are always passed; A3 and A4 only if present.
set INPUTS=--input data\GIIE-TASK-20261126-A.json --input data\GIIE-TASK-20261126-A2.json
if exist "data\GIIE-TASK-20261126-A3.json" set INPUTS=%INPUTS% --input data\GIIE-TASK-20261126-A3.json
if exist "data\GIIE-TASK-20261126-A4.json" set INPUTS=%INPUTS% --input data\GIIE-TASK-20261126-A4.json

python scripts\giie_to_aasds_exporter.py --db data\giie_ledger.sqlite %INPUTS% --output reports\aasds_intel_publication.json
if errorlevel 1 (
    echo ERROR: failed to export reports\aasds_intel_publication.json
    exit /b %ERRORLEVEL%
)

python scripts\giie_publication_filter.py --db data\giie_ledger.sqlite --in-json reports\aasds_intel_publication.json --out-json reports\aasds_governed_publication.json
if errorlevel 1 (
    echo ERROR: failed to filter reports\aasds_governed_publication.json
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

python scripts\giie_human_gate.py --db data\giie_ledger.sqlite --list
if errorlevel 1 (
    echo ERROR: failed to list pending human-gate records
    exit /b %ERRORLEVEL%
)

echo Governed pipeline complete: reports\aasds_governed_publication.json
exit /b 0
