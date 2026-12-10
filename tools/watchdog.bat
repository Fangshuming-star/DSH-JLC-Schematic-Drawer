@echo off
REM 看门狗：未全达标则输出提示词并返回 1；全达标返回 0。
setlocal
set MATCH=%1
if "%MATCH%"=="" set MATCH=RevE
python "%~dp0watchdog.py" --match %MATCH%
exit /b %ERRORLEVEL%
