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

python scripts\giie_to_aasds_exporter.py --db data\giie_ledger.sqlite --input data\GIIE-TASK-20261126-A.json --input data\GIIE-TASK-20261126-A2.json --output reports\aasds_intel_publication.json
if errorlevel 1 (
    echo ERROR: failed to export reports\aasds_intel_publication.json
    exit /b %ERRORLEVEL%
)

echo Pipeline complete: reports\aasds_intel_publication.json
exit /b 0
