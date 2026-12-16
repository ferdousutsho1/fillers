@echo off
REM Optional: installs local (offline) transcription. About 1.5 GB of libraries; models download separately
REM from the Models page. Uses faster-whisper + NVIDIA CUDA 12 libraries (no PyTorch needed).
setlocal
cd /d "%~dp0"
if not exist backend\.venv\Scripts\python.exe call setup.bat || exit /b 1
backend\.venv\Scripts\python -m pip install "faster-whisper>=1.1" "huggingface_hub>=0.24" nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10" || goto :error
echo.
echo Local transcription installed. Restart TextCut, then open Models to download a model.
exit /b 0
:error
echo Install failed. See the messages above.
exit /b 1
