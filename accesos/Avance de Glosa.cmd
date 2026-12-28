@echo off
chcp 65001 >nul
title Avance de Glosa
cd /d "%~dp0.."
.venv\Scripts\glosa.exe avance
pause
