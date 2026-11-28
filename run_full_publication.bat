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

if exist "data\GIIE-TASK-20261126-A3.json" (
    python scripts\giie_to_aasds_exporter.py --db data\giie_ledger.sqlite --input data\GIIE-TASK-20261126-A.json --input data\GIIE-TASK-20261126-A2.json --input data\GIIE-TASK-20261126-A3.json --output reports\aasds_intel_publication.json
    if errorlevel 1 (
        echo ERROR: failed to export reports\aasds_intel_publication.json
        exit /b %ERRORLEVEL%
    )
) else (
    python scripts\giie_to_aasds_exporter.py --db data\giie_ledger.sqlite --input data\GIIE-TASK-20261126-A.json --input data\GIIE-TASK-20261126-A2.json --output reports\aasds_intel_publication.json
    if errorlevel 1 (
        echo ERROR: failed to export reports\aasds_intel_publication.json
        exit /b %ERRORLEVEL%
    )
)

python scripts\intelligence_dossier_skin.py --input reports\aasds_intel_publication.json --output reports\giie_intel_dossier.html
if errorlevel 1 (
    echo ERROR: failed to render reports\giie_intel_dossier.html
    exit /b %ERRORLEVEL%
)

python scripts\giie_human_gate.py --db data\giie_ledger.sqlite --list
if errorlevel 1 (
    echo ERROR: failed to list pending human-gate records
    exit /b %ERRORLEVEL%
)

echo Pipeline complete: reports\giie_intel_dossier.html
exit /b 0
