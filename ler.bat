@echo off
rem Abre o Tobi Manga's sem janela de console (o servidor fica rodando em segundo plano).
start "" "%~dp0venv\Scripts\pythonw.exe" "%~dp0app\leitor.py"
