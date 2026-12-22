@echo off
REM Build dist\OpenSweep.exe on your own Windows PC.
REM Run this from the folder that contains pyproject.toml.
setlocal
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller || goto :error
python packaging\make_version_file.py || goto :error

python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name OpenSweep ^
  --icon packaging\opensweep.ico ^
  --version-file packaging\version_info.txt ^
  --add-data "opensweep\assets;opensweep\assets" ^
  --paths . ^
  packaging\launch.py || goto :error

dist\OpenSweep.exe --selftest
if errorlevel 1 goto :error

echo.
echo Built and checked: %cd%\dist\OpenSweep.exe
exit /b 0

:error
echo.
echo Build failed. Scroll up for the first error message.
exit /b 1
