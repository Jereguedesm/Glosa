@echo off
chcp 65001 >nul
title Pausar Glosa
cd /d "%~dp0.."
.venv\Scripts\glosa.exe pausar
pause
