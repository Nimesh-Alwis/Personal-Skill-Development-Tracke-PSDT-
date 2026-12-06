@echo off
setlocal
pushd "%~dp0"
set "PYINSTALLER_CONFIG_DIR=%CD%\build\pyinstaller-cache"
python -m PyInstaller --noconfirm --windowed --onedir --noupx ^
    --name "ASURA" ^
    --distpath "dist\V3" --workpath "build\V3" ^
    --collect-data customtkinter ^
    --collect-data tzdata --hidden-import pystray._win32 ^
    --collect-data tkinterdnd2 ^
    --icon "cyber_mission\assets\asura.ico" ^
    --add-data "cyber_mission\assets\asura.ico:cyber_mission\assets" ^
    --add-data "cyber_mission\roadmap.json:cyber_mission" ^
    main.py
set "BUILD_EXIT=%ERRORLEVEL%"
if "%BUILD_EXIT%"=="0" echo Run "dist\V3\ASURA\ASURA.exe" from its folder.
popd
exit /b %BUILD_EXIT%
