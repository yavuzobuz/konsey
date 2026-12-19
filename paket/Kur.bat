@echo off
chcp 65001 >nul
title Konsey Kurulumu
cd /d "%~dp0"
where py >nul 2>nul && (py -3 "%~dp0kur.py" %* & goto :bitti)
where python >nul 2>nul && (python "%~dp0kur.py" %* & goto :bitti)
echo Python bulunamadi. python.org adresinden Python 3.11 veya ustunu kur
echo (kurarken "Add python.exe to PATH" kutusunu isaretle), sonra bu dosyayi tekrar calistir.
:bitti
echo.
pause
