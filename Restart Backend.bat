@echo off
title Restart Credit Memo Builder backend
echo.
echo  Restarting the Credit Memo Builder backend.
echo  The browser can stay open - just reload the page when this finishes.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0restart-backend.ps1"
echo.
pause
