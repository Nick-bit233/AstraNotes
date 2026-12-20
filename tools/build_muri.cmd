@echo off
setlocal
cd /d "%~dp0.."
set "SRC=%CD%\.local\miacode"
if not defined NDUA_QT set "NDUA_QT=%CD%\.local\qt"
set "QT=%NDUA_QT%"
set "OUT=%CD%\.local\muri"
if not exist "%OUT%" mkdir "%OUT%"
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%A in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%A\VC\Auxiliary\Build\vcvars64.bat"
)
cd /d "%OUT%"
set "PATH=%QT%\bin;%PATH%"
if not exist "%QT%\lib\Qt6Core.lib" exit /b 4
"%QT%\bin\rcc.exe" --name slide_data --no-compress -o slide_data.cpp "%SRC%\resources\slide_data.qrc"
if errorlevel 1 exit /b 5
set "CLFLAGS=/nologo /MD /EHsc /bigobj /Zc:__cplusplus /permissive- /utf-8 /std:c++20 /O1 /MP5 /DQT_NO_DEBUG /DNOMINMAX /DNDEBUG /DUNICODE /D_UNICODE"
cl %CLFLAGS% /experimental:deterministic "/pathmap:%SRC%=MiaCode" /I"%QT%\include" /I"%QT%\include\QtCore" /I"%QT%\include\QtGui" /I"%QT%\include\QtWidgets" /I"%SRC%\src" /Fe:miacode_muri_dump.exe "%SRC%\src\devtools\MuriDump.cpp" "%SRC%\src\core\analysis\Muri*.cpp" "%SRC%\src\core\chart\SlideReferenceData.cpp" "%SRC%\src\core\chart\document\*.cpp" "%SRC%\src\core\chart\parser\SimaiParser.cpp" "%SRC%\src\core\chart\parser\SimaiCommentScan.cpp" "%SRC%\src\common\*.cpp" slide_data.cpp /link /LIBPATH:"%QT%\lib" Qt6Core.lib Qt6Gui.lib Qt6Widgets.lib User32.lib Advapi32.lib
if errorlevel 1 exit /b 6
for %%L in (Qt6Core Qt6Gui Qt6Widgets) do copy /Y "%QT%\bin\%%L.dll" "%OUT%\" >nul
echo (120){4}1,2,3,4,E | miacode_muri_dump.exe
if errorlevel 1 exit /b 7
call "%~dp0build_preview.cmd"
exit /b %errorlevel%
