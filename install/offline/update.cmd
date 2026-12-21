@echo off
rem OPERA XRechnung: Update ohne Internet einspielen. Bitte als Administrator starten.
rem Aufruf:  update.cmd  [Installationsordner]  [1^|2^|3]
setlocal
chcp 1252 <nul >nul
set "HIER=%~dp0"
echo.
echo  OPERA XRechnung - Update ohne Internet (Version {VERSION})
echo  ==========================================================
echo.
net session <nul >nul 2>&1
if errorlevel 1 (
  echo  HINWEIS: Dieses Fenster hat keine Administratorrechte.
  echo  Der Dienst laesst sich dann nicht anhalten. Bitte abbrechen und
  echo  update.cmd per Rechtsklick "Als Administrator ausfuehren" starten.
  echo.
)
if not exist "%HIER%werkzeug\tools\offline_update.py" (
  echo  Die Datei werkzeug\tools\offline_update.py fehlt. Bitte das Paket vollstaendig auspacken.
  goto ENDE_FEHLER
)
set "ZIEL=%~1"
if "%ZIEL%"=="" set /p "ZIEL= Installationsordner von OPERA XRechnung (z. B. C:\XRechnung): "
if not defined ZIEL (
  echo  Kein Ordner angegeben. Es wurde nichts geaendert.
  goto ENDE_FEHLER
)
set "ZIEL=%ZIEL:"=%"
if "%ZIEL:~-1%"=="\" set "ZIEL=%ZIEL:~0,-1%"
if not exist "%ZIEL%\.venv\Scripts\python.exe" (
  echo.
  echo  In "%ZIEL%" liegt keine Installation von OPERA XRechnung.
  echo  Es fehlt .venv\Scripts\python.exe. Es wurde nichts geaendert.
  goto ENDE_FEHLER
)
echo.
"%ZIEL%\.venv\Scripts\python.exe" -I "%HIER%werkzeug\tools\offline_update.py" --paket-ordner "%HIER%releases" --ziel "%ZIEL%" --ausgabe "%~2"
set "CODE=%ERRORLEVEL%"
echo.
if "%CODE%"=="0" echo  Fertig.
if "%CODE%"=="2" echo  Abgebrochen.
if "%CODE%"=="3" echo  Das Update ist eingespielt, aber der Dienst laeuft nicht. Bitte in services.msc starten.
if not "%CODE%"=="0" if not "%CODE%"=="2" if not "%CODE%"=="3" echo  Das Update wurde NICHT vollstaendig eingespielt. Bitte die Meldung oben lesen.
pause
exit /b %CODE%
:ENDE_FEHLER
echo.
pause
exit /b 1
