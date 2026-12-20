@echo off
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%A in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%A\VC\Auxiliary\Build\vcvars64.bat"
)
cd /d "%ROOT%"
if not defined NDUA_QT set "NDUA_QT=%ROOT%\.local\qt"
set "PATH=%NDUA_QT%\bin;%PATH%"
if not defined ASTRA_JOBS set "ASTRA_JOBS=5"
if not defined ASTRA_LOCAL_BASS set "ASTRA_LOCAL_BASS=OFF"
cmake -S desktop -B .local\desktop-build -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_PREFIX_PATH=%NDUA_QT%" "-DASTRA_LOCAL_BASS=%ASTRA_LOCAL_BASS%"
if errorlevel 1 exit /b 1
cmake --build .local\desktop-build --parallel %ASTRA_JOBS% --target AstraNotes
if errorlevel 1 exit /b 2
".venv\Scripts\python.exe" -B -m tools.package_desktop --stage
exit /b %errorlevel%
