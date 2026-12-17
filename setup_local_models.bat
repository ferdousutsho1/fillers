@echo off
REM Optional: installs local (offline) transcription. Downloads ~4 GB of libraries; models download
REM separately from the Models page.
REM   - CrisperWhisper 2.0 (verbatim, keeps fillers): PyTorch with CUDA 12.8 (RTX 50-series ready)
REM   - Whisper large-v3: faster-whisper with NVIDIA CUDA 12 libraries
setlocal
cd /d "%~dp0"
if not exist backend\.venv\Scripts\python.exe call setup.bat || exit /b 1
set PY=backend\.venv\Scripts\python
%PY% -m pip install torch --index-url https://download.pytorch.org/whl/cu128 || goto :error
%PY% -m pip install "crisperwhisper[transformers]>=2.2.0" || goto :error
REM Forced aligner: sharp word timings (cuts land exactly on the words); eSpeak NG bundled, nothing system-wide
%PY% -m pip install "nyra-forced-aligner>=0.3.1" "espeakng-loader>=0.2" soxr numba || goto :error
%PY% -m pip install "faster-whisper>=1.1" "huggingface_hub>=0.24" nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10" || goto :error
echo.
echo Local transcription installed. Restart Fillers, then open Models to download a model.
exit /b 0
:error
echo Install failed. See the messages above.
exit /b 1
