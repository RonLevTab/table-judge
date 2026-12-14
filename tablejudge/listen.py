"""Speech to lines of text, on this computer, with Moonshine (Moonshine AI, MIT licence). No audio is kept."""

from __future__ import annotations

import numpy as np
from moonshine_voice import MicTranscriber, ModelArch, Transcriber, get_diarization_model, get_model_for_language


def _speaker(line) -> int | None:
    spans = line.speaker_spans or []
    if not spans:
        return None
    return max(spans, key=lambda s: getattr(s, "end_char", 0) - getattr(s, "start_char", 0)).speaker_index


def loudness(samples) -> float:
    """How loud a block of sound is, from 0 (a quiet room) to 1 (loud speech close by)."""
    block = np.asarray(samples, dtype=float)
    if not block.size:
        return 0.0
    decibels = 20 * np.log10(np.sqrt(np.mean(block ** 2)) + 1e-9)
    return float(np.clip((decibels + 50) / 35, 0.0, 1.0))


def _listener(heard, saying=None):
    """Call heard(line_id, speaker, text) when a line is finished, and again if the speaker is revised.

    saying(words) is told the line so far while someone is still talking, and "" once it is finished.
    """
    finished: set[int] = set()

    def on_event(event) -> None:
        line = getattr(event, "line", None)
        if line is None or not line.text.strip():
            return
        completed = type(event).__name__ == "LineCompleted"
        if completed:
            finished.add(line.line_id)
        if line.line_id in finished:
            heard(line.line_id, _speaker(line), line.text.strip())
        if saying and (completed or line.line_id not in finished):
            saying("" if completed else line.text.strip())

    return on_event


class _Measured(MicTranscriber):
    """Moonshine's microphone, also telling how loud each block is, for the voice bars on the page."""

    def __init__(self, level):
        super().__init__()
        self._level = level

    def _open_input_stream(self, samplerate, callback):
        def both(in_data, *rest):
            self._level(loudness(in_data))
            callback(in_data, *rest)

        return super()._open_input_stream(samplerate, both)

    def pause(self) -> None:
        """Let go of the microphone, keeping the voices learnt so far."""
        self._should_listen = False
        if self._sd_stream is not None:
            self._sd_stream.stop()
            self._sd_stream.close()
            self._sd_stream = None

    def resume(self) -> None:
        if self._sd_stream is None:
            self._start_listening()
        self._should_listen = True


def load() -> Transcriber:
    path, arch = get_model_for_language("en", ModelArch.MEDIUM_STREAMING)
    return Transcriber(path, arch, options={"identify_speakers": "true",
                                            "diarization_model_dir": get_diarization_model()})


def microphone(heard, saying=None, level=None) -> MicTranscriber:
    mic = _Measured(level or (lambda _: None))
    mic.model_arch(ModelArch.MEDIUM_STREAMING).options({"identify_speakers": "true"})
    mic.add_listener(_listener(heard, saying))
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
