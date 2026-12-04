@echo off
setlocal
pushd "%~dp0"
set "PYINSTALLER_CONFIG_DIR=%CD%\build\pyinstaller-cache"
python -m PyInstaller --noconfirm --windowed --onedir --noupx ^
    --name "Cyber Mission" ^
    --collect-data customtkinter ^
    --add-data "cyber_mission\roadmap.json:cyber_mission" ^
    main.py
set "BUILD_EXIT=%ERRORLEVEL%"
if "%BUILD_EXIT%"=="0" echo Run "dist\Cyber Mission\Cyber Mission.exe" from its folder.
popd
exit /b %BUILD_EXIT%
