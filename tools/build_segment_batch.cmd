@echo off
setlocal
cd /d "%~dp0.."
set "SRC=%CD%\.local\miacode"
if not defined NDUA_QT set "NDUA_QT=%CD%\.local\qt"
set "QT=%NDUA_QT%"
if not exist ".local\muri\slide_data.obj" exit /b 4
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%A in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%A\VC\Auxiliary\Build\vcvars64.bat"
)
cd /d "%~dp0..\.local\muri"
cl /nologo /MD /EHsc /bigobj /Zc:__cplusplus /permissive- /utf-8 /std:c++20 /O1 /DQT_NO_DEBUG /DNOMINMAX /DNDEBUG /DUNICODE /D_UNICODE /I"%QT%\include" /I"%QT%\include\QtCore" /I"%QT%\include\QtGui" /I"%QT%\include\QtWidgets" /I"%SRC%\src" /Fe:segment_batch.exe "%~dp0segment_batch.cpp" DebugLog.obj MuriAnalyzer*.obj MuriDiagnostic*.obj MuriOverlay*.obj MuriPanel*.obj MuriRuntime*.obj MuriSimple*.obj MuriSlide*.obj MuriStatic*.obj MuriTypes.obj OperationLog.obj Simai*.obj slide_data.obj SlideReferenceData.obj /link /LIBPATH:"%QT%\lib" Qt6Core.lib Qt6Gui.lib Qt6Widgets.lib User32.lib Advapi32.lib
exit /b %errorlevel%
