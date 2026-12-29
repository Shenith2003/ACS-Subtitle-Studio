from bisect import bisect_left, bisect_right
from statistics import median

import numpy as np

from subtitles import cleaned_text


STEP = 40
MIN_DRIFT_SPAN = 90_000
FPS_SCALES = (1, 1000 / 1001, 1001 / 1000, 24 / 25, 25 / 24, (24 / 1.001) / 25, 25 / (24 / 1.001))


def activity(spans, size, scale=1):
    mask = np.zeros(size, dtype=np.float32)
    for start, end in spans:
        left = max(0, round(start * scale / STEP))
        right = min(size, max(left + 1, round(end * scale / STEP)))
        if right > left:
            mask[left:right] = 1
    return mask


def correlation(reference, speech, origin, center, radius):
    width = len(reference)
    start = origin + center - radius
    target = np.zeros(width + 2 * radius, dtype=np.float64)
    lower, upper = max(start, 0), min(len(speech), start + len(target))
    if upper > lower:
        target[lower - start:upper - start] = speech[lower:upper]
    reference = reference - reference.mean()
    power = np.dot(reference, reference)
    if power < 1 or len(target) < width:
        return center, 0.0, 0.0
    fft_size = 1 << (len(target) + width - 2).bit_length()
    numerator = np.fft.irfft(np.fft.rfft(target, fft_size) * np.fft.rfft(reference[::-1], fft_size), fft_size)[width - 1:len(target)]
    sums = np.r_[0, np.cumsum(target)]
    sums_squared = np.r_[0, np.cumsum(target * target)]
    energy = sums_squared[width:] - sums_squared[:-width] - (sums[width:] - sums[:-width]) ** 2 / width
    values = numerator / np.sqrt(np.maximum(1, energy) * power)
    values[energy < 2] = 0
    peak = int(np.argmax(values))
    rival = max(np.max(values[:max(0, peak - 16)], initial=0), np.max(values[peak + 17:], initial=0))
    return start - origin + peak, float(values[peak]), float(values[peak] - rival)


def estimate_audio(cues, speech_spans, duration, max_delay=120_000):
    size = max(1, (duration + STEP - 1) // STEP)
    speech = activity(speech_spans, size)
    spans = [(cue["start"], cue["end"]) for cue in cues if cleaned_text(cue["text"]) and cue["end"] - cue["start"] >= 160]
    if not spans or int(speech.sum()) < 12:
        return {"offset": 0, "scale": 1.0, "score": 0.0, "certain": False}
    first, last = min(start for start, _ in spans), max(end for _, end in spans)
    radius = max_delay // STEP
    winner = None
    for scale in (FPS_SCALES if last - first >= MIN_DRIFT_SPAN else (1,)):
        length = min(round(last * scale / STEP) + 1, size + radius)
        start = min(length - 1, max(0, round(first * scale / STEP) - 20))
        mask = activity(spans, length, scale)[start:]
        lag, value, margin = correlation(mask, speech, start, 0, radius)
        rank = value + 0.1 * margin - (0 if scale == 1 else 0.016)
        if winner is None or rank > winner[0]:
            winner = rank, lag, value, margin, scale
    _, lag, score, margin, scale = winner
    enough = (len(spans) >= 3 and score >= 0.30 and margin >= 0.021) or (len(spans) == 2 and score >= 0.55 and margin >= 0.055)
    return {"offset": lag * STEP, "scale": scale, "score": round(score, 3), "certain": bool(enough)}


def dialogue_matches(cues, candidates, vectors, audio_model):
    if not candidates:
        return []
    subtitles, recognized = vectors[:len(cues)], vectors[len(cues):]
    starts = [line["start"] for line in candidates]
    radius = 7_000 if audio_model["certain"] else 18_000
    matches = []
    for index, cue in enumerate(cues):
        text = cleaned_text(cue["text"])
        if len(text) < 9 or not any(char.isalpha() for char in text):
            continue
        target = cue["start"] * audio_model["scale"] + audio_model["offset"]
        lo, hi = bisect_left(starts, target - radius), bisect_right(starts, target + radius)
        if hi <= lo:
            continue
        similarities = recognized[lo:hi] @ subtitles[index]
        ranked = []
        duration = cue["end"] - cue["start"]
        for row, similarity in enumerate(similarities, lo):
            line = candidates[row]
            ratio = min(duration, line["end"] - line["start"]) / max(duration, line["end"] - line["start"])
            score = float(similarity) - 0.040 * abs(line["start"] - target) / radius - 0.030 * (1 - ratio)
            ranked.append((score, float(similarity), row))
        best = max(ranked)
        line = candidates[best[2]]
        rival = max((rank[0] for rank in ranked if abs(candidates[rank[2]]["start"] - line["start"]) > 420), default=0.0)
        margin = best[0] - rival
        if best[1] >= 0.785 and margin >= 0.022:
            matches.append({"cue": index, "source": cue["start"], "start": line["start"], "end": line["end"], "similarity": best[1], "margin": margin})
    selected = []
    for match in sorted(matches, key=lambda item: (item["similarity"] + item["margin"]), reverse=True):
        if not any(abs(match["start"] - other["start"]) < 260 for other in selected):
            selected.append(match)
    return sorted(selected, key=lambda match: match["source"])


def robust_timing(matches, audio):
    if not matches:
        return audio["offset"], audio["scale"], []
    # Use a bounded set of evenly spaced anchors to fit drift on long films.
    stride = max(1, len(matches) // 55)
    sample = matches[::stride]
    scales = [audio["scale"], 1.0]
    for i, first in enumerate(sample):
        for last in sample[i + 1:]:
            gap = last["source"] - first["source"]
            # A single partial sentence match can mimic frame-rate drift on
            # short clips. Require the same baseline as the audio estimate.
            if gap < MIN_DRIFT_SPAN:
                continue
            ratio = (last["start"] - first["start"]) / gap
            if 0.93 < ratio < 1.07:
                scales.append(ratio)

    def support(scale):
        shifts = sorted(match["start"] - scale * match["source"] for match in sample)
        left = 0
        strongest = []
        for right, value in enumerate(shifts):
            while value - shifts[left] > 1_200:
                left += 1
            if right - left + 1 > len(strongest):
                strongest = shifts[left:right + 1]
        offset = median(strongest)
        error = median(abs(value - offset) for value in strongest)
        drift_penalty = 160 if abs(scale - audio["scale"]) > 0.0001 else 0
        return (len(strongest), -(error + drift_penalty)), offset, scale

    _, offset, scale = max(map(support, scales), key=lambda item: item[0])
    agreed = [match for match in matches if abs(match["start"] - offset - scale * match["source"]) <= 720]
    # Partial sentence matches can form a competing cluster. If the speech
    # estimate has comparable dialogue support, prefer the independent evidence.
    if audio["certain"] and scale == audio["scale"] and abs(offset - audio["offset"]) > 720:
        near_audio = [m for m in matches if abs(m["start"] - scale * m["source"] - audio["offset"]) <= 720]
        if len(near_audio) >= max(2, len(agreed) - 1):
            return audio["offset"], scale, near_audio
    minimum = 2 if audio["certain"] else 3
    if len(agreed) < minimum or len(agreed) < len(matches) * 0.5:
        return audio["offset"], audio["scale"], []
    if audio["certain"] and abs(offset - audio["offset"]) > 2_800 and len(agreed) < 4:
        return audio["offset"], audio["scale"], []
    return offset, scale, agreed


def adjust_cues(cues, audio, matches=(), precise=False):
    offset, scale, agreed = robust_timing(matches, audio)
    trusted = bool(agreed or audio["certain"])
    if not trusted:
        return cues, {"confidence": "Review", "anchors": 0, "exact": 0, "applied": False, "offset": 0, "scale": 1, "audioScore": audio["score"]}
    adjusted = []
    used = 0
    matched = {anchor["cue"]: anchor for anchor in agreed} if precise else {}
    mismatches = {
        match["cue"] for match in matches
        if match["similarity"] >= 0.81 and abs(match["start"] - offset - scale * match["source"]) > 1_300
    }
    for index, cue in enumerate(cues):
        start = round(cue["start"] * scale + offset)
        end = max(start + 1, round(cue["end"] * scale + offset))
        match = matched.get(index)
        individually_matched = False
        if match and match["similarity"] >= 0.81:
            previous_end = adjusted[-1]["end"] if adjusted and cues[index - 1]["end"] <= cue["start"] else -10**12
            next_start = round(cues[index + 1]["start"] * scale + offset) if index + 1 < len(cues) and cue["end"] <= cues[index + 1]["start"] else 10**12
            length_ratio = (match["end"] - match["start"]) / (end - start)
            if previous_end <= match["start"] and match["end"] <= next_start and 0.5 <= length_ratio <= 1.65:
                start, end = match["start"], match["end"]
                used += 1
                individually_matched = True
        changed = {**cue, "start": start, "end": end, "syncReview": index in mismatches or (precise and not individually_matched)}
        adjusted.append(changed)
    meaningful = bool(used or abs(offset) >= 75 or abs(scale - 1) * max(cue["end"] for cue in cues) >= 130)
    if not meaningful:
        adjusted = [{**source, "syncReview": timed["syncReview"]} for source, timed in zip(cues, adjusted)]
        offset, scale = 0, 1
    confidence = "High" if len(agreed) >= 4 or audio["score"] >= 0.56 else "Medium"
    return adjusted, {"confidence": confidence, "anchors": len(agreed), "exact": used, "review": sum(cue["syncReview"] for cue in adjusted), "applied": meaningful, "offset": round(offset), "scale": round(scale, 7), "audioScore": audio["score"]}
