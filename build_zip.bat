@echo off
rem build_zip.bat — собрать Target\context.addtolib-<version>[-suffix].zip двойным кликом.
rem Использует Python (build_zip.py): только Python-сборка гарантированно
rem устанавливается в Kodi (.NET/PowerShell-сборка Kodi не читает).
rem D6: %* пробрасывает суффикс (build_zip.bat r12 -> уникальное имя zip,
rem обход кэшей Kodi, ключеванных по URL zip).
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python not found in PATH. Install Python 3 and retry.
    pause
    exit /b 1
)

python build_zip.py %*
if errorlevel 1 (
    echo.
    echo BUILD FAILED
    pause
    exit /b 1
)

echo.
echo Done. Install the new Target\context.addtolib-*.zip in Kodi.
pause
