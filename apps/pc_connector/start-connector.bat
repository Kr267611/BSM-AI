@echo off
rem BSM Connector chalu karo. Task Scheduler isi file ko PC start hone pe chalata hai.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Pehli baar setup ho raha hai...
  py -3 -m venv .venv || goto :nopython
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto :fail
)
".venv\Scripts\python.exe" connector.py config.toml
if %errorlevel%==2 goto :fail
rem 0 = jaan-boojh ke band (key hata di gayi): dobara mat chalao. 1 = crash: Task Scheduler dobara chalayega.
exit /b %errorlevel%

:nopython
echo Python 3.11 ya naya install karo: https://www.python.org/downloads/ (install me "Add to PATH" tick karo)
pause
exit /b 1

:fail
echo Kuch galat hua. connector.log ya upar ka message dekho.
pause
exit /b 1
