@echo off
chcp 65001 >nul
title Reanudar Glosa
cd /d "%~dp0.."
.venv\Scripts\glosa.exe reanudar
pause
