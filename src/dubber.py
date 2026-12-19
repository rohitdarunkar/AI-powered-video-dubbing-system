#!/usr/bin/env python3
"""
YouTube Video English Dubber
Downloads a video, translates speech to English with Whisper, synthesizes English
speech with edge-tts, aligns each line to its source timestamp, and muxes the
dubbed track into the original video without re-encoding the video stream.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable

import edge_tts
from faster_whisper import WhisperModel
from yt_dlp import YoutubeDL


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def run(command: list[str], *, capture: bool = False) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, check=True, text=True,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Required executable not found: {command[0]}. Install FFmpeg and add it to PATH.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "")[-2500:]
        raise RuntimeError(f"Command failed: {' '.join(command)}\n{detail}") from exc


def require_tools() -> None:
    for executable in ("ffmpeg", "ffprobe"):
        if shutil.which(executable) is None:
            raise RuntimeError(f"{executable} was not found. Install FFmpeg and ensure its bin folder is on PATH.")


def download_video(url: str, workdir: Path) -> Path:
    log("Downloading source video with yt-dlp...")
    options = {
        "format": "bv*+ba/b",
        "outtmpl": str(workdir / "source.%(ext)s"),
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
    }
    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
        downloaded = Path(ydl.prepare_filename(info))
    # yt-dlp may merge to mp4 even when the original extension differs.
    candidates = [workdir / "source.mp4", downloaded]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    matches = list(workdir.glob("source.*"))
    if matches:
        return matches[0]
    raise RuntimeError("yt-dlp completed but the downloaded video file could not be found.")


def get_duration(media: Path) -> float:
    result = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(media)
    ], capture=True)
    return float(result.stdout.strip())


def transcribe_translate(video: Path, model_size: str, device: str, compute_type: str):
    log(f"Loading Whisper model ({model_size}, device={device})...")
    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    log("Transcribing and translating speech to English...")
    segments, info = model.transcribe(
        str(video),
        task="translate",
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )
    output = []
    for index, segment in enumerate(segments, 1):
        text = (segment.text or "").strip()
        if text:
            output.append({
                "id": index,
                "start": max(0.0, float(segment.start)),
                "end": max(float(segment.start), float(segment.end)),
                "text": text,
            })
            if index % 25 == 0:
                log(f"Translated {index} speech segments...")
    log(f"Detected source language: {info.language} (probability {info.language_probability:.2f})")
    return output, info.language


async def synthesize(text: str, voice: str, output_file: Path, rate: str) -> None:
    communicator = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicator.save(str(output_file))


def atempo_chain(speed: float) -> str:
    """Build an FFmpeg atempo chain; each filter must be between 0.5 and 2.0."""
    filters = []
    while speed > 2.0:
        filters.append("atempo=2.0")
        speed /= 2.0
    while speed < 0.5:
        filters.append("atempo=0.5")
        speed /= 0.5
    filters.append(f"atempo={speed:.5f}")
    return ",".join(filters)


def make_audio_segment(source_mp3: Path, target_wav: Path, target_duration: float) -> None:
    if target_duration <= 0.08:
        raise ValueError("Speech segment is too short to synthesize.")
    actual_duration = get_duration(source_mp3)
    speed = max(0.5, actual_duration / target_duration)
    # Keep a modest safety margin so the final syllable is not cut off.
    speed = min(speed, 1.65)
    filters = f"{atempo_chain(speed)},apad,atrim=duration={target_duration:.3f}"
    run([
        "ffmpeg", "-y", "-v", "error", "-i", str(source_mp3),
        "-af", filters, "-ac", "2", "-ar", "48000", str(target_wav)
    ])


def make_silence(path: Path, duration: float) -> None:
    if duration <= 0.025:
        return
    run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "anullsrc=r=48000:cl=stereo", "-t", f"{duration:.3f}",
        "-ac", "2", "-ar", "48000", str(path)
    ])


def concat_audio(chunks: list[Path], output_wav: Path, workdir: Path) -> None:
    list_file = workdir / "audio_concat.txt"
    with list_file.open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            # ffmpeg concat demuxer uses single-quoted paths.
            safe = str(chunk.resolve()).replace("'", r"'\''")
            handle.write(f"file '{safe}'\n")
    run([
        "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
        "-i", str(list_file), "-c:a", "pcm_s16le", str(output_wav)
    ])


async def build_dub_track(
    segments: list[dict], duration: float, workdir: Path, voice: str, rate: str
) -> Path:
    log(f"Synthesizing {len(segments)} English speech segments with edge-tts...")
    chunks: list[Path] = []
    cursor = 0.0
    for number, segment in enumerate(segments, 1):
        start = min(max(segment["start"], cursor), duration)
        # Never let a line overlap the next line; reserve the next segment's start.
        next_start = segments[number]["start"] if number < len(segments) else duration
        end = min(max(segment["end"], start), next_start, duration)
        if start > cursor + 0.025:
            silence = workdir / f"gap_{number:05d}.wav"
            make_silence(silence, start - cursor)
            if silence.exists():
                chunks.append(silence)

        target = max(0.12, end - start)
        mp3 = workdir / f"speech_{number:05d}.mp3"
        wav = workdir / f"speech_{number:05d}.wav"
        await synthesize(segment["text"], voice, mp3, rate)
        make_audio_segment(mp3, wav, target)
        chunks.append(wav)
        cursor = start + target
        if number % 10 == 0 or number == len(segments):
            log(f"Generated voice for {number}/{len(segments)} segments")

    if cursor < duration - 0.025:
        silence = workdir / "final_silence.wav"
        make_silence(silence, duration - cursor)
        if silence.exists():
            chunks.append(silence)

    if not chunks:
        raise RuntimeError("No speech was detected, so there is nothing to dub.")
    output = workdir / "english_dub.wav"
    log("Assembling the timestamp-aligned English audio track...")
    concat_audio(chunks, output, workdir)
    return output


def mux_video(video: Path, audio: Path, output: Path) -> None:
    log("Replacing original audio and preserving the original video stream...")
    run([
        "ffmpeg", "-y", "-i", str(video), "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        "-movflags", "+faststart", str(output)
    ])


def parse_args():
    parser = argparse.ArgumentParser(
        description="Download a YouTube video and create an English-dubbed version."
    )
    parser.add_argument("url", help="YouTube video URL")
    parser.add_argument("-o", "--output", default="dubbed_english.mp4", help="Output video path")
    parser.add_argument("--voice", default="en-US-AriaNeural", help="Edge TTS voice (default: en-US-AriaNeural)")
    parser.add_argument("--rate", default="+0%", help="TTS speaking rate, e.g. +5%% or -5%%")
    parser.add_argument("--model", default="small", choices=["tiny", "base", "small", "medium", "large-v3"],
                        help="Whisper model size; larger models are slower but often more accurate")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"], help="Whisper device")
    parser.add_argument("--compute-type", default="int8", help="Whisper compute type (CPU default: int8)")
    parser.add_argument("--workdir", default="dub_work", help="Temporary working directory")
    parser.add_argument("--keep-work", action="store_true", help="Keep intermediate files for debugging")
    return parser.parse_args()


def main():
    args = parse_args()
    started = time.monotonic()
    workdir = Path(args.workdir).resolve()
    output = Path(args.output).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        require_tools()
        video = download_video(args.url, workdir)
        duration = get_duration(video)
        log(f"Video downloaded: {video.name} ({duration / 60:.1f} minutes)")
        segments, source_language = transcribe_translate(
            video, args.model, args.device, args.compute_type
        )
        if not segments:
            raise RuntimeError("Whisper did not detect any speech in this video.")
        (workdir / "translation.json").write_text(
            json.dumps({"source_language": source_language, "segments": segments},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        audio = asyncio.run(build_dub_track(
            segments, duration, workdir, args.voice, args.rate
        ))
        mux_video(video, audio, output)
        elapsed = time.monotonic() - started
        log(f"SUCCESS: English-dubbed video saved to: {output}")
        log(f"Processing time: {elapsed / 60:.1f} minutes")
    except KeyboardInterrupt:
        log("Cancelled by user.")
        sys.exit(130)
    except Exception as exc:
        log(f"ERROR: {exc}")
        sys.exit(1)
    finally:
        if not args.keep_work and workdir.exists():
            shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
