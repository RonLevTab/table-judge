"""Speech to lines of text, on this computer, with Moonshine (Moonshine AI, MIT licence). No audio is kept."""

from __future__ import annotations

from moonshine_voice import MicTranscriber, ModelArch, Transcriber, get_diarization_model, get_model_for_language


def _speaker(line) -> int | None:
    spans = line.speaker_spans or []
    if not spans:
        return None
    return max(spans, key=lambda s: getattr(s, "end_char", 0) - getattr(s, "start_char", 0)).speaker_index


def _listener(heard):
    """Call heard(line_id, speaker, text) when a line is finished, and again if the speaker is revised."""
    finished: set[int] = set()

    def on_event(event) -> None:
        line = getattr(event, "line", None)
        if line is None or not line.text.strip():
            return
        if type(event).__name__ == "LineCompleted":
            finished.add(line.line_id)
        if line.line_id in finished:
            heard(line.line_id, _speaker(line), line.text.strip())

    return on_event


def load() -> Transcriber:
    path, arch = get_model_for_language("en", ModelArch.MEDIUM_STREAMING)
    return Transcriber(path, arch, options={"identify_speakers": "true",
                                            "diarization_model_dir": get_diarization_model()})


def microphone(heard) -> MicTranscriber:
    mic = MicTranscriber().model_arch(ModelArch.MEDIUM_STREAMING).options({"identify_speakers": "true"})
    mic.add_listener(_listener(heard))
    mic.load()
    mic.start()
    return mic


def replay(model: Transcriber, samples: list[float], rate: int, heard) -> None:
    """A recording through the same live path as the microphone, a tenth of a second at a time."""
    stream = model.create_stream(update_interval=0.5)
    stream.add_listener(_listener(heard))
    stream.start()
    for i in range(0, len(samples), rate // 10):
        stream.add_audio(samples[i:i + rate // 10], rate)
    stream.add_audio([0.0] * rate * 2, rate)
    stream.stop()
