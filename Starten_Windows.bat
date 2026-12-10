@echo off
rem Boersen-Signal starten: einfach doppelklicken.
rem Beim ersten Mal werden die Pakete installiert und Telegram verbunden,
rem danach startet der Live-Modus. Was genau passiert, steht in deploy\starter.py.
title Boersen-Signal
cd /d "%~dp0"
if not exist "deploy\starter.py" goto nicht_entpackt

where py >nul 2>nul
if errorlevel 1 goto ohne_py
py "deploy\starter.py"
goto pruefen

:ohne_py
where python >nul 2>nul
if errorlevel 1 goto ohne_python
python "deploy\starter.py"

:pruefen
if errorlevel 9009 goto ohne_python
goto ende

:nicht_entpackt
echo.
echo Bitte die ZIP-Datei zuerst entpacken: Rechtsklick auf die ZIP-Datei,
echo "Alle extrahieren", dann im entpackten Ordner Starten_Windows doppelklicken.
goto ende

:ohne_python
echo.
echo Python fehlt noch. So geht es:
echo   1. Gleich oeffnet sich python.org. Dort den gelben Download-Knopf klicken,
echo      die Datei oeffnen und installieren. Gibt es das Haekchen
echo      "Add python.exe to PATH", dieses anhaken.
echo   2. Danach Starten_Windows noch einmal doppelklicken.
start "" "https://www.python.org/downloads/"

:ende
echo.
pause
