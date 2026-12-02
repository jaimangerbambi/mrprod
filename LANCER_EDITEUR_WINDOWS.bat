@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py admin_server.py
  goto :end
)
where python >nul 2>nul
if %errorlevel%==0 (
  python admin_server.py
  goto :end
)
echo.
echo Python n'est pas installe sur cet ordinateur.
echo Installez Python 3 depuis python.org puis relancez ce fichier.
echo Pendant l'installation, cochez "Add Python to PATH".
echo.
pause
:end
endlocal
