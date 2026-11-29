@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Pokrecem pregled partija sa Stockfish-om... (zatvori ovaj prozor da ga ugasis)
python viewer.py
pause
