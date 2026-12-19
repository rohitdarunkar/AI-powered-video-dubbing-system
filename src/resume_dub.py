
import asyncio
import json
import time
from pathlib import Path

import edge_tts

from dubber import (
    get_duration,
    make_audio_segment,
    make_silence,
    concat_audio,
    mux_video,
    log,
)

WORKDIR = Path("dub_work")
VIDEO = WORKDIR / "source.mp4"
TRANSLATION = WORKDIR / "translation.json"
OUTPUT = Path("dubbed_english.mp4")

VOICE = "en-US-AriaNeural"
RATE = "+0%"


async def synthesize_with_retry(text, output_file, retries=5):
    for attempt in range(1, retries + 1):
        try:
            if output_file.exists():
                output_file.unlink()

            communicator = edge_tts.Communicate(
                text=text,
                voice=VOICE,
                rate=RATE,
            )

            await communicator.save(str(output_file))

            if output_file.exists() and output_file.stat().st_size > 0:
                return

            raise RuntimeError("Generated MP3 is empty.")

        except Exception as exc:
            log(f"TTS attempt {attempt}/{retries} failed: {exc}")

            if output_file.exists():
                output_file.unlink()

            if attempt == retries:
                raise

            await asyncio.sleep(attempt * 5)


async def main():
    if not VIDEO.exists():
        raise FileNotFoundError(f"Video not found: {VIDEO}")

    if not TRANSLATION.exists():
        raise FileNotFoundError(f"Translation file not found: {TRANSLATION}")

    data = json.loads(TRANSLATION.read_text(encoding="utf-8"))
    segments = data["segments"]
    duration = get_duration(VIDEO)

    log(f"Loaded {len(segments)} translated segments.")
    log("Resuming dubbing using existing audio files...")

    chunks = []
    cursor = 0.0

    for number, segment in enumerate(segments, 1):
        start = min(max(segment["start"], cursor), duration)

        next_start = (
            segments[number]["start"]
            if number < len(segments)
            else duration
        )

        end = min(max(segment["end"], start), next_start, duration)
        target = max(0.12, end - start)

        if start > cursor + 0.025:
            silence = WORKDIR / f"gap_{number:05d}.wav"

            if not silence.exists() or silence.stat().st_size == 0:
                make_silence(silence, start - cursor)

            if silence.exists():
                chunks.append(silence)

        mp3 = WORKDIR / f"speech_{number:05d}.mp3"
        wav = WORKDIR / f"speech_{number:05d}.wav"

        # Reuse an existing valid WAV file.
        if wav.exists() and wav.stat().st_size > 44:
            chunks.append(wav)

        else:
            # Reuse an existing MP3, or retry synthesis if missing/empty.
            if not mp3.exists() or mp3.stat().st_size == 0:
                await synthesize_with_retry(segment["text"], mp3)

            make_audio_segment(mp3, wav, target)
            chunks.append(wav)

        cursor = start + target

        if number % 10 == 0 or number == len(segments):
            log(f"Completed/reused {number}/{len(segments)} segments")

    if cursor < duration - 0.025:
        silence = WORKDIR / "final_silence.wav"

        if not silence.exists() or silence.stat().st_size == 0:
            make_silence(silence, duration - cursor)

        if silence.exists():
            chunks.append(silence)

    audio = WORKDIR / "english_dub.wav"

    log("Assembling the complete English audio track...")
    concat_audio(chunks, audio, WORKDIR)

    log("Combining English audio with the original video...")
    mux_video(VIDEO, audio, OUTPUT)

    log(f"SUCCESS: Dubbed video saved as {OUTPUT.resolve()}")


if __name__ == "__main__":
    asyncio.run(main())