@echo off
setlocal
if not defined GODOT_EXE set "GODOT_EXE=%~dp0..\..\..\Godot_v4.6.1-stable_mono_win64\Godot_v4.6.1-stable_mono_win64.exe"
if not exist "%GODOT_EXE%" (
  echo Set GODOT_EXE to an absolute path to the Godot 4.6 executable.
  exit /b 2
)
python -B -X utf8 "%~dp0tools\stage_assets.py" --prepare-game "%GODOT_EXE%"
if errorlevel 1 exit /b 2
if /I "%~1"=="live" goto live
if /I "%~1"=="model" goto model
if /I "%~1"=="seed" goto seed
"%GODOT_EXE%" --path "%~dp0."
exit /b %errorlevel%

:seed
if "%~2"=="" goto usage
"%GODOT_EXE%" --path "%~dp0." -- "--seed=%~2"
exit /b %errorlevel%

:model
if "%~2"=="" (
  "%GODOT_EXE%" --path "%~dp0." res://model_play.tscn -- "--seed=1703"
) else (
  "%GODOT_EXE%" --path "%~dp0." res://model_play.tscn -- "--seed=%~2"
)
exit /b %errorlevel%

:live
if "%~2"=="" goto usage
if "%~3"=="" goto usage
python -B -X utf8 "%~dp0tools\director.py" play --godot "%GODOT_EXE%" --folder-id "%~2" --key-file "%~f3"
exit /b %errorlevel%

:usage
echo Usage: play.cmd  OR  play.cmd seed NUMBER  OR  play.cmd model [NUMBER]  OR  play.cmd live FOLDER_ID PATH_TO_EXTERNAL_KEY_FILE
exit /b 2
