@echo off
call "%~dp0play.cmd" model "%~1"
if errorlevel 1 pause
