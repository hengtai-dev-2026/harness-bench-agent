@echo off
REM Convenience source-mode launcher (development only).
REM For official scoring prefer ..\dist\dsh\dsh.exe (no cmd.exe arg mangling).
"C:\Users\huawei\.workbuddy\binaries\python\versions\3.13.12\python.exe" "%~dp0..\dsh.py" %*
