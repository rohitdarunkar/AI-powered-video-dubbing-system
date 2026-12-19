# Architecture and engineering decisions

## Components

| Component | Responsibility | Why it was selected |
|---|---|---|
| yt-dlp | Fetch YouTube media | Mature downloader with format selection and merging |
| faster-whisper | Speech recognition + English translation | Local open-source Whisper implementation; emits timed segments |
| edge-tts | English speech synthesis | Natural neural voices with a simple Python interface |
| FFmpeg / ffprobe | Duration inspection, timing, audio assembly, final mux | Reliable media processing; preserves video stream without re-encoding |

## Data flow

`YouTube URL → yt-dlp → source video → faster-whisper (translate) → timestamped English segments → edge-tts → timed audio chunks → FFmpeg concat → final MP4`

## Timing strategy

Whisper returns start/end timestamps for each segment. Each translated segment is synthesized independently. The generated clip's duration is measured, then `atempo` is applied to fit the original segment window. Silence is inserted between non-contiguous speech windows. The assembled WAV is muxed with the source video; `-c:v copy` avoids a costly video re-encode.

## Known limitations and next improvements

- One TTS voice is used for the entire video; diarization is a stretch goal.
- Very long translated sentences may need more than the permitted speed-up to fit naturally. A production version should use sentence splitting, overlap-aware scheduling, and optional subtitle-guided retiming.
- Edge TTS requires network access and its service availability can change.
- Long videos are compute-intensive. GPU acceleration and persistent intermediate checkpoints would improve throughput and recovery.
- For production, add retries, structured logs, a job manifest, resumable downloads, and automated audio/video quality checks.
