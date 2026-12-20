@echo off
rem Janela antiga: baixa um capítulo do MangaDex pelo link e traduz.
cd /d "%~dp0"
call venv\Scripts\activate
python tradutor\main.py
pause
