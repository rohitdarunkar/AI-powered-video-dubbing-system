# AI-Powered Video Dubbing System

An automated Python-based video dubbing system that converts speech in videos into English while preserving the original video.

The application downloads a video from YouTube, transcribes and translates its speech into English, generates natural English voiceovers, synchronizes the generated audio with the original timeline, and exports a dubbed MP4 video.

## Features

- YouTube video downloading using yt-dlp.
- Automatic speech recognition using Faster-Whisper.
- Speech translation into English.
- AI-generated English voiceovers using Edge TTS.
- Audio segment timing and synchronization.
- Automatic silence generation between speech segments.
- Audio and video merging using FFmpeg.
- Original video stream preservation without video re-encoding.
- Resume support for previously generated speech segments.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application |
| Faster-Whisper | Speech recognition and translation |
| Edge TTS | English voice generation |
| yt-dlp | YouTube video downloading |
| FFmpeg | Audio processing and video muxing |

## Project Structure

```text
idealabs-video-dubber/
│
├── src/
│   ├── dubber.py
│   └── resume_dub.py
│
├── requirements.txt
├── README.md
├── dubbed_english.mp4
│
└── dub_work/
    ├── source.mp4
    ├── translation.json
    ├── speech_*.mp3
    ├── speech_*.wav
    └── english_dub.wav
```

Note: The `dub_work/` directory and generated MP4 are runtime outputs and are not required to be committed to GitHub.

## Prerequisites

- Python 3.11
- FFmpeg
- Deno (for YouTube JavaScript challenge support)
- Internet connection

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/rohitdarunkar/AI-powered-video-dubbing-system.git
cd AI-powered-video-dubbing-system
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows:

```cmd
.venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Install external tools

Install FFmpeg and Deno, and ensure both are available in your system PATH.

## Usage

Run the application with a YouTube video URL:

```bash
python src/dubber.py "YOUTUBE_VIDEO_URL" --output "dubbed_english.mp4"
```

Example:

```bash
python src/dubber.py "https://www.youtube.com/watch?v=Y28flrAL4pE" --output "dubbed_english.mp4" --keep-work
```

### Optional Arguments

| Argument | Description |
|---|---|
| `--output` | Output MP4 filename |
| `--voice` | English voice used for synthesis |
| `--rate` | Speech generation speed |
| `--model` | Whisper model size |
| `--device` | Processing device |
| `--compute-type` | Model computation type |
| `--workdir` | Working directory |
| `--keep-work` | Preserve intermediate files |

## Output

The application generates an MP4 file containing:

- Original video stream.
- Newly generated English audio.
- Synchronized speech segments.

## Processing Pipeline

```text
YouTube Video URL
       |
       v
Video Download (yt-dlp)
       |
       v
Speech Recognition (Faster-Whisper)
       |
       v
English Translation
       |
       v
English Voice Generation (Edge TTS)
       |
       v
Audio Synchronization
       |
       v
Audio Assembly (FFmpeg)
       |
       v
Final Dubbed MP4
```

## Notes

- The first execution may take longer because the Whisper model needs to be downloaded.
- Processing time depends on video duration, hardware and internet speed.
- Intermediate files can be retained using `--keep-work`.
- The final video is saved at the specified output path.

## License

This project was developed as part of a technical assignment.
