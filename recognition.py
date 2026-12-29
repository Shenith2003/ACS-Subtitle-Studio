"""Conservative second listening pass for an isolated Whisper utterance."""

from copy import copy
from unicodedata import category, normalize


SAMPLE_RATE = 16_000
RETRY_SPEED = 0.8


def _evidence(segments):
    words = []
    total = 0.0
    for segment in segments:
        for word in segment.words or ():
            text = normalize("NFC", word.word.strip().casefold())
            key = "".join(c for c in text if category(c)[0] in "LMN")
            if key:
                words.append((key, getattr(word, "probability", 1.0)))
                total += getattr(segment, "avg_logprob", 0.0)
    return words, total / max(1, len(words))


def _original_time(item, duration):
    result = copy(item)
    result.start = min(duration, max(0, item.start * RETRY_SPEED))
    result.end = min(duration, max(result.start, item.end * RETRY_SPEED))
    return result


def retry_uncertain(model, audio, options, language, segments):
    """Return segments in original seconds and whether speech needs review.

    Only use for short, isolated utterances during subtitle generation. Keep
    the first reading unless the slower pass resolves a weak section while
    retaining the reliable words in order.
    """
    original = list(segments)
    words, score = _evidence(original)
    if not words or score >= -0.4 or min(p for _, p in words) >= 0.6:
        return original, False

    duration = len(audio) / SAMPLE_RATE
    anchors = [key for key, p in words if p >= 0.9 or any(c.isdigit() for c in key)]
    if (len(words) < 3 or len(anchors) < 2 or not 1 <= duration <= 13
            or any(not s.words or s.no_speech_prob >= 0.6 for s in original)):
        return original, True

    import numpy as np

    slower = np.interp(np.arange(0, len(audio), RETRY_SPEED),
                       np.arange(len(audio)), audio).astype(np.float32)
    retry_options = dict(options, language=language, temperature=0.0)
    transcript, _ = model.transcribe(slower, **retry_options)
    candidate = list(transcript)
    alternate, new_score = _evidence(candidate)
    remaining = (key for key, _ in alternate)
    if (new_score < score + 0.1 or not 0.7 <= len(alternate) / len(words) <= 1.4
            or any(not s.words or s.no_speech_prob >= 0.6 for s in candidate)
            or not all(key in remaining for key in anchors)):
        return original, True

    restored = []
    for segment in candidate:
        timed = _original_time(segment, duration)
        timed.words = [_original_time(word, duration) for word in segment.words]
        restored.append(timed)
    return restored, min(p for _, p in alternate) < 0.6
