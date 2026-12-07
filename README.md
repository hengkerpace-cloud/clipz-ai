# CLIPZ AI — Video clipper + auto subtitles + highlight finder

## Requirements
- Python 3.10+
- FFmpeg + ffprobe installed and available in PATH
- Internet access on first run to download the Whisper model
- yt-dlp (optional; only for supported downloadable media URLs)

## Install and run
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install yt-dlp
python app.py
```
Open http://localhost:5000.

## Features
- Upload a video file or provide a direct downloadable media URL.
- Manual clipping by start/end time.
- Automatic highlight suggestions based on transcript features (speech density, selected hook words, and question/exclamation cues).
- Faster-Whisper transcription with automatic language detection.
- SRT subtitles and burned-in captions on the exported clip.
- Vertical 9:16 1080x1920 output.

## Model settings
The first transcription downloads a model and may take time. Default is `base` on CPU using INT8.
Optional environment variables:
- `CLIPZ_WHISPER_MODEL=small` (higher compute needs, potentially better transcription)
- `CLIPZ_DEVICE=cpu` or `cuda`
- `CLIPZ_COMPUTE_TYPE=int8` or `float16`

## Important limitations
- Highlight selection is a transcript-based heuristic, not a trained viral prediction model. It cannot understand full visual context or guarantee engagement.
- Subtitle accuracy depends on audio quality, accents, overlapping speakers, and language. Review subtitles before publishing.
- Public deployment needs authentication, file size/duration limits, a job queue, automatic cleanup, and security hardening.
- URL processing is for media the user owns or is authorized to download. It does not bypass DRM, login, paywalls, or platform restrictions.
