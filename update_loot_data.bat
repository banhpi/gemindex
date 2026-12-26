@echo off
echo === Loot Companion: Rebuilding loot data ===
python build_loot_finder_data.py
echo.
if %errorlevel% neq 0 (
  echo [ERROR] Build failed. Check the messages above.
) else (
  echo [OK] data/gem_loot_finder.json regenerated.
)
pause
