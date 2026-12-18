@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo Creating virtual environment...
    python -m venv .venv
)
call .venv\Scripts\activate.bat
python -c "import litellm, yaml, dotenv" 2>nul
if errorlevel 1 (
    echo Installing libraries - first run only, this can take a few minutes...
    python -m pip install --progress-bar on -r requirements.txt
)
echo Running evals...
python -m accueval.run %*
