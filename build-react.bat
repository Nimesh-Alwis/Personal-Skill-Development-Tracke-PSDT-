@echo off
setlocal
pushd "%~dp0"
call npm.cmd --prefix frontend run build
if errorlevel 1 goto :done
set "PYINSTALLER_CONFIG_DIR=%CD%\build\pyinstaller-cache"
if not defined ASURA_DIST_PATH set "ASURA_DIST_PATH=dist\React"
python -m PyInstaller --noconfirm --windowed --onedir --noupx ^
    --name "ASURA" --specpath "build\React" ^
    --distpath "%ASURA_DIST_PATH%" --workpath "build\React" ^
    --collect-data webview --collect-data pythonnet --collect-data clr_loader ^
    --collect-data customtkinter --collect-data tzdata ^
    --hidden-import pystray._win32 --collect-data tkinterdnd2 ^
    --icon "%CD%\cyber_mission\assets\asura.ico" ^
    --add-data "%CD%\cyber_mission\assets\asura.ico:cyber_mission\assets" ^
    --add-data "%CD%\cyber_mission\roadmap.json:cyber_mission" ^
    --add-data "%CD%\frontend\dist:frontend\dist" ^
    "%CD%\desktop_main.py"
:done
set "BUILD_EXIT=%ERRORLEVEL%"
if "%BUILD_EXIT%"=="0" echo Run "%ASURA_DIST_PATH%\ASURA\ASURA.exe".
popd
exit /b %BUILD_EXIT%
