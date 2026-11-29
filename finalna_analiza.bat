@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Finalna analiza: samo potezi gde si imao bolju opciju... (zatvori ovaj prozor da ga ugasis)
python viewer.py --finalna
pause
