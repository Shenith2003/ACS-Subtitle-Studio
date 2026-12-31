import gc
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import wave
from bisect import bisect_left
from collections import Counter
from pathlib import Path

from media import create_preview, extract_audio
from recognition import retry_uncertain
from subtitles import cleaned_text, save_generated


MODELS = {
    "small": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]),
    "base": ("Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]),
    "translation": ("mydubber-org/m2m100-418M-ct2-int8", "71ff251591f41fa743595db5577a144460d77296", ["config.json", "model.bin", "sentencepiece.bpe.model", "shared_vocabulary.json"]),
    "hplt": ("HPLT/translate-en-si-v2.0-hplt_opus", "6662991a9b3f292c42dcb0e7fff5f700e607edf7", ["model.en-si.spm", "model.en-si.vocab", "model.npz.best-chrf.npz"]),
    "madlad": ("Zoowr/madlad400-3b-mt-ct2-int8", "dc87a252892a42d835675f68543d574709d1d8f1", ["config.json", "model.bin", "spiece.model", "shared_vocabulary.json"]),
    "e5": ("Xenova/multilingual-e5-small", "761b726dd34fb83930e26aab4e9ac3899aa1fa78", ["tokenizer.json", "onnx/model_quantized.onnx"]),
}
MODEL_LABELS = {"small": "Whisper Small", "base": "Whisper Base", "translation": "multilingual translation", "hplt": "English to Sinhala translation", "madlad": "detailed Sinhala translation", "e5": "dialogue matching"}
WEIGHTS_SHA256 = {
    "small": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "base": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
    "e5": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    "translation": "590e9c7e229e84de8affe7b15487660a286d3d76e44a4ca10e33099b198d9a76",
    "hplt": "ebee7c774bf13d0fca4feb0e58a009ae2122cd39b3b6c164d65bdd029b0bc855",
    "madlad": "2725586867e4ed59b2d16ecdfb58ed80086c9d60084572e64afd8765d62cac3f",
}
M2M_LANGUAGES = set("af am ar ast az ba be bg bn br bs ca ceb cs cy da de el en es et fa ff fi fr fy ga gd gl gu ha he hi hr ht hu hy id ig ilo is it ja jv ka kk km kn ko lb lg ln lo lt lv mg mk ml mn mr ms my ne nl no ns oc or pa pl ps pt ro ru sd si sk sl so sq sr ss su sv sw ta th tl tn tr uk ur uz vi wo xh yi yo zh zu".split())
SAMPLE_RATE = 16_000
CPU_THREADS = min(4, max(1, (os.cpu_count() or 4) - 1))


def emit(kind, **fields):
    print(json.dumps({"type": kind, **fields}, ensure_ascii=True), flush=True)


def model_files(key, cache):
    repo, revision, files = MODELS[key]
    folder = Path(cache) / key
    for name in files:
        destination = folder / name
        if destination.is_file() and destination.stat().st_size:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_suffix(f"{destination.suffix}.{os.getpid()}.part")
        label = f"Downloading {MODEL_LABELS[key]} model"
        emit("progress", stage=label, percent=None)
        url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
        try:
            with urllib.request.urlopen(url, timeout=75) as incoming, partial.open("wb") as output:
                total = int(incoming.headers.get("Content-Length") or 0)
                downloaded = 0
                last_percent = -1
                digest = hashlib.sha256()
                while data := incoming.read(1024 * 1024):
                    output.write(data)
                    digest.update(data)
                    downloaded += len(data)
                    percent = int(downloaded * 100 / total) if total else None
                    if percent is not None and total >= 8_000_000 and percent != last_percent:
                        emit("progress", stage=label, percent=min(100, percent))
                        last_percent = percent
            if not downloaded or (total and downloaded != total):
                raise ValueError("The model file download is incomplete.")
            expected = WEIGHTS_SHA256.get(key) if name.endswith((".bin", ".onnx", ".npz")) else None
            if expected and digest.hexdigest() != expected:
                raise ValueError("The downloaded model file did not pass verification.")
            if destination.exists():
                partial.unlink()
            else:
                partial.replace(destination)
        except (OSError, ValueError) as error:
            partial.unlink(missing_ok=True)
            raise ValueError(f"Could not download the {MODEL_LABELS[key]} model. Check the internet connection, available disk space and retry. {error}") from error
    return folder


def audio_slice(reader, start, end):
    import numpy as np

    reader.setpos(min(reader.getnframes(), round(start * SAMPLE_RATE / 1000)))
    count = round((end - start) * SAMPLE_RATE / 1000)
    return np.frombuffer(reader.readframes(count), dtype="<i2").astype(np.float32) / 32768


def audio_duration(path):
    with wave.open(str(path), "rb") as reader:
        return round(reader.getnframes() * 1000 / SAMPLE_RATE)


def voice_spans(path, length):
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    spans = []
    chunk = 60_000
    options = VadOptions(min_silence_duration_ms=300, speech_pad_ms=90)
    with wave.open(str(path), "rb") as reader:
        for start in range(0, length, chunk):
            end = min(length, start + chunk)
            padded = max(0, start - 600)
            audio = audio_slice(reader, padded, min(length, end + 600))
            for span in get_speech_timestamps(audio, options, sampling_rate=SAMPLE_RATE):
                left = max(start, round(padded + span["start"] * 1000 / SAMPLE_RATE))
                right = min(end, round(padded + span["end"] * 1000 / SAMPLE_RATE))
                if right > left:
                    spans.append((left, right))
            emit("progress", stage="Checking speech boundaries", percent=round(100 * end / length))
    return spans


def join_words(words, language):
    results = []
    group = []
    sentence_end = (".", "!", "?", "…", "。", "！", "？", "।", "؟")

    def flush():
        if group:
            text = "".join(word[2] for word in group).strip()
            if text:
                results.append({"start": group[0][0], "end": max(group[0][0] + 100, group[-1][1]), "text": text, "language": language})
            group.clear()

    for start, end, word in words:
        if group:
            span = end - group[0][0]
            ended = group[-1][2].rstrip().endswith(sentence_end)
            length = sum(len(item[2]) for item in group)
            if start - group[-1][1] >= 620 or span > 6_800 or length + len(word) > 110 or (ended and group[-1][1] - group[0][0] >= 750):
                flush()
        group.append((start, end, word))
    flush()
    return results


def translation_language(language):
    return {"jw": "jv", "yue": "zh", "nn": "no", "fil": "tl"}.get(language, language)


def collapsed_speech(segment):
    # Whisper can fit an invented sign-off into the last few frames of a clip.
    # Keep short interjections and normal speech, even when audio is noisy.
    words = segment.words
    return (
        segment.no_speech_prob >= 0.6 and len(words) >= 3
        and segment.end - segment.start < 0.08 * len(words)
        and sum(word.end <= word.start for word in words) * 2 >= len(words)
    )


def speech_regions(spans, windows, length):
    """Isolate each utterance without splitting it at file-reading boundaries."""
    def merge(intervals):
        merged = []
        for start, end in intervals:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        return merged

    regions = []
    speech = merge(spans)
    for left, right in merge(windows):
        for index, (start, end) in enumerate(speech):
            if start >= right:
                break
            if end <= left:
                continue
            # Share silent gaps between neighbours. A different speaker's
            # language in the padding can dominate a short answer.
            before = (speech[index - 1][1] + start) // 2 if index else 0
            after = (end + speech[index + 1][0]) // 2 if index + 1 < len(speech) else length
            start, end = max(start, left), min(end, right)
            count = (end - start + 11_999) // 12_000
            first = max(left, before, start - 180)
            last = min(right, after, end + 180)
            for part in range(count):
                begin = start + (end - start) * part // count
                finish = start + (end - start) * (part + 1) // count
                regions.append((begin, finish, max(first, begin - 180), min(last, finish + 180)))
    return regions


def recognize(path, length, windows, settings, translate_unsupported=False, spans=None):
    from faster_whisper import WhisperModel

    multi = settings["language"] == "multi"
    if multi:
        regions = speech_regions(spans if spans is not None else voice_spans(path, length), windows, length)
        if not regions:
            return [], []
    else:
        regions = [(start, end, max(0, start - 2_000), min(length, end + 2_000)) for start, end in windows]
    path_to_model = model_files(settings["model"], settings["modelCache"])
    emit("progress", stage="Loading speech recognition model", percent=None)
    model = WhisperModel(str(path_to_model), device="cpu", compute_type="int8", cpu_threads=CPU_THREADS, num_workers=1, local_files_only=True)
    output = []
    heard = Counter()
    total = sum(finish - begin for begin, finish, _, _ in regions)
    completed = 0
    selected_language = None if settings["language"] in ("auto", "multi") else settings["language"]
    try:
        with wave.open(str(path), "rb") as reader:
            for index, (begin, finish, padded, padded_end) in enumerate(regions):
                # Whisper often starts the first word at zero in a slice.
                # Keep it, but don't count padding as speech or duplicate
                # words where two parts of continuous dialogue overlap.
                left = padded if multi and (not index or regions[index - 1][1] < begin) else begin
                right = padded_end if multi and (index + 1 == len(regions) or regions[index + 1][0] > finish) else finish
                audio = audio_slice(reader, padded, padded_end)
                options = dict(language=selected_language, beam_size=4, word_timestamps=True, vad_filter=not multi,
                               condition_on_previous_text=False, hallucination_silence_threshold=2.0)
                if not multi:
                    options["vad_parameters"] = {"min_silence_duration_ms": 550, "speech_pad_ms": 200}
                transcript, info = model.transcribe(audio, **options)
                language = translation_language(info.language)
                if translate_unsupported and language not in M2M_LANGUAGES:
                    options.update(language=info.language, task="translate")
                    transcript, _ = model.transcribe(audio, **options)
                    language = "en"
                speech_review = False
                if settings.get("action") == "generate" and padded_end - padded <= 13_000:
                    transcript, speech_review = retry_uncertain(model, audio, options, info.language, transcript)
                words = []
                for segment in transcript:
                    if segment.words:
                        if collapsed_speech(segment):
                            continue
                        for word in segment.words:
                            start = round(word.start * 1000 + padded)
                            end = min(length, round(word.end * 1000 + padded))
                            if left <= (start + end) / 2 < right and word.word.strip():
                                if words and start < words[-1][1] - 120 and word.word.strip() == words[-1][2].strip():
                                    continue
                                words.append((start, max(start + 20, end), word.word))
                    elif segment.text.strip():
                        start = round(segment.start * 1000 + padded)
                        end = min(length, round(segment.end * 1000 + padded))
                        if left <= (start + end) / 2 < right:
                            words.append((start, max(start + 20, end), segment.text))
                    inspected = min(finish - begin, max(0, round(segment.end * 1000 + padded) - begin))
                    emit("progress", stage=f"Recognizing dialogue ({info.language.upper()})", percent=min(99, round((completed + inspected) * 100 / total)))
                lines = join_words(words, language)
                if speech_review:
                    for line in lines:
                        line["speechReview"] = True
                if lines:
                    heard[info.language] += finish - begin
                if multi:
                    probability = float(info.language_probability)
                    for line in lines:
                        line["start"] = max(begin, line["start"])
                        line["end"] = min(padded_end, max(line["start"] + 100, line["end"]))
                        line.update(detectedLanguage=info.language, languageProbability=probability,
                                    languageReview=probability < 0.65 or finish - begin < 900)
                output.extend(lines)
                completed += finish - begin
                emit("progress", stage="Recognizing dialogue", percent=round(completed * 100 / total))
    finally:
        del model
        gc.collect()
    return sorted(output, key=lambda cue: cue["start"]), [key for key, _ in heard.most_common()]


def english_model(cache):
    from ctranslate2.converters import MarianConverter

    converted = Path(cache) / "hplt-ct2"
    tokenizer = "model.en-si.spm"
    if (converted / "model.bin").is_file() and (converted / tokenizer).is_file():
        return converted
    source = model_files("hplt", cache)
    emit("progress", stage="Preparing English to Sinhala translation model", percent=None)
    with tempfile.TemporaryDirectory(prefix="hplt-build-", dir=source.parent) as directory:
        folder = Path(directory)
        with (source / "model.en-si.vocab").open(encoding="utf-8") as original, (folder / "vocab.yml").open("w", encoding="utf-8", newline="\n") as output:
            for index, line in enumerate(original):
                token = line.rstrip("\r\n").rsplit("\t", 1)[0].replace("'", "''")
                output.write(f"'{token}': {index}\n")
        candidate = folder / "converted"
        MarianConverter(str(source / "model.npz.best-chrf.npz"), [str(folder / "vocab.yml")]).convert(str(candidate), quantization="int8")
        shutil.copyfile(source / tokenizer, candidate / tokenizer)
        try:
            candidate.rename(converted)
        except OSError:
            if not ((converted / "model.bin").is_file() and (converted / tokenizer).is_file()):
                raise
    return converted


def translation_pass(backend, entries, settings):
    """Decode one model at a time. Each entry keeps its original cue index."""
    import ctranslate2
    import sentencepiece

    cache = settings["modelCache"]
    if backend == "hplt":
        folder, name = english_model(cache), "model.en-si.spm"
    elif backend == "madlad":
        folder, name = model_files("madlad", cache), "spiece.model"
    else:
        folder, name = model_files("translation", cache), "sentencepiece.bpe.model"
    emit("progress", stage="Loading Sinhala translation model", percent=None)
    translator = ctranslate2.Translator(str(folder), device="cpu", compute_type="int8",
                                       intra_threads=CPU_THREADS, inter_threads=1)
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(folder / name))
    for index in range(0, len(entries), 12):
        group = entries[index:index + 12]
        encoded = []
        for _, language, text, _ in group:
            tokens = tokenizer.encode(text, out_type=str)
            if backend == "m2m":
                tokens = [f"__{language}__", *tokens, "</s>"]
            elif backend == "madlad":
                tokens = tokenizer.encode("<2si> " + text, out_type=str) + ["</s>"]
            encoded.append(tokens)
        options = dict(beam_size=2 if backend == "madlad" else 4, max_decoding_length=144,
                       no_repeat_ngram_size=3, return_scores=True, num_hypotheses=2)
        if backend == "m2m":
            options["target_prefix"] = [[f"__{target}__"] for _, _, _, target in group]
        for entry, result in zip(group, translator.translate_batch(encoded, **options)):
            choices = []
            for tokens, score in zip(result.hypotheses, result.scores):
                tokens = [t for t in tokens if t not in {"__si__", "__en__", "<pad>", "</s>"}]
                choices.append((tokenizer.decode(tokens).strip(), score))
            yield entry, choices
        emit("progress", stage="Translating dialogue to Sinhala",
             percent=round(min(index + 12, len(entries)) * 100 / len(entries)))


def to_sinhala(source, settings):
    from spoken import (alternative_english, contextual_answer, dialogue_parts, gloss,
                        spoken_sinhala, select_translations)

    detailed = settings.get("translationMode") == "detailed"
    choices = [[] for _ in source]
    english = {}
    primary = []
    for pos, cue in enumerate(source):
        language, text = cue["language"], cue["text"]
        if language == "si":
            continue
        if language == "en":
            english[pos] = text
        if detailed:
            primary.append((pos, language, text, "si"))
        elif language != "en":
            # The direct route preserves the original phrasing. A second
            # English reading lets the dialogue model propose alternatives.
            primary.extend([(pos, language, text, "si"), (pos, language, gloss(text, language), "en")])

    if primary:
        direct = {}
        for (pos, _, _, target), hypotheses in translation_pass("madlad" if detailed else "m2m", primary, settings):
            if target == "en":
                text, score = hypotheses[0]
                if score >= -1 and re.search("[A-Za-z]", text):
                    english[pos] = text
            else:
                direct[pos] = hypotheses
        for pos, hypotheses in direct.items():
            for text, score in hypotheses:
                choices[pos].append((spoken_sinhala(text, english.get(pos, "")), score, "direct"))
        gc.collect()

    if not detailed and english and all(cue["language"] != "en" for cue in source):
        try:
            english_model(settings["modelCache"])
        except ValueError:
            # Existing offline multilingual installations may have only M2M.
            emit("progress", stage="Using direct translation only", percent=None)
            english.clear()
    if not detailed and english:
        entries = []
        parts = {}
        for pos, line in sorted(english.items()):
            prefix, core, suffix = parts[pos] = dialogue_parts(line)
            if not core:
                choices[pos].append(((prefix + " " + suffix).strip(), 0., "dialogue"))
                continue
            # Dialogue and plain text prompts have different failure modes.
            # Quoting proper names also discourages replacing a foreign place
            # with a more frequent local place in the subtitle corpus.
            previous = ""
            if pos and 0 <= source[pos].get("start", -1) - source[pos - 1].get("end", 0) <= 4000:
                previous = english.get(pos - 1, "")
            contextual = contextual_answer(core, previous)
            if contextual != core:
                english[pos] = contextual
            protected = alternative_english(contextual)
            if core[0].isalpha():
                entries.append((pos, "en", "- " + core, "dialogue"))
            entries.append((pos, "en", core, "plain"))
            if protected != core:
                entries.append((pos, "en", "- " + protected, "dialogue"))
        if entries:
            for (pos, _, prompt, style), hypotheses in translation_pass("hplt", entries, settings):
                prefix, _, suffix = parts[pos]
                for text, score in hypotheses:
                    line = spoken_sinhala(text, prompt, prompted=style == "dialogue")
                    if line:
                        choices[pos].append((" ".join(filter(None, (prefix, line, suffix))), score, style))
            gc.collect()

    # Keep an offline installation usable if the optional comparison model
    # has not been downloaded and the network is unavailable.
    def compare(texts):
        try:
            return sentence_vectors(texts, settings, stage="Checking translation meaning")
        except ValueError:
            if (Path(settings["modelCache"]) / "e5/onnx/model_quantized.onnx").is_file():
                raise
            return None

    return select_translations(source, choices, english, compare)


def sentence_vectors(texts, settings, stage="Comparing recognized dialogue with SRT"):
    import numpy as np
    import onnxruntime
    from tokenizers import Tokenizer

    folder = model_files("e5", settings["modelCache"])
    emit("progress", stage=stage, percent=0)
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = CPU_THREADS
    options.inter_op_num_threads = 1
    session = onnxruntime.InferenceSession(str(folder / "onnx" / "model_quantized.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=160)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
    names = [item.name for item in session.get_inputs()]
    output = []
    for index in range(0, len(texts), 24):
        encodings = tokenizer.encode_batch(["query: " + (cleaned_text(text) or " ") for text in texts[index:index + 24]])
        mask = np.array([encoding.attention_mask for encoding in encodings], dtype=np.int64)
        values = {
            "input_ids": np.array([encoding.ids for encoding in encodings], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.array([encoding.type_ids for encoding in encodings], dtype=np.int64),
        }
        hidden = session.run(None, {name: values[name] for name in names})[0]
        if hidden.ndim == 3:
            hidden = (hidden * mask[:, :, None].astype(np.float32)).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        output.append((hidden / np.maximum(1e-8, np.linalg.norm(hidden, axis=1, keepdims=True))).astype(np.float32))
        emit("progress", stage=stage, percent=min(100, round((index + 24) * 100 / len(texts))))
    return np.concatenate(output)


def sampled_windows(cues, timing, length, precise):
    if precise or length <= 360_000:
        return [(start, min(length, start + 150_000)) for start in range(0, length, 150_000)]
    windows = []
    for fraction in (0.08, 0.23, 0.39, 0.56, 0.73, 0.89):
        cue = cues[min(len(cues) - 1, round((len(cues) - 1) * fraction))]
        center = round(cue["start"] * timing["scale"] + timing["offset"])
        begin, end = max(0, center - 25_000), min(length, center + 25_000)
        if end - begin < 8_000:
            continue
        if windows and begin <= windows[-1][1]:
            windows[-1] = (windows[-1][0], max(windows[-1][1], end))
        else:
            windows.append((begin, end))
    return windows


def candidates_from(lines):
    candidates = list(lines)
    for current, upcoming in zip(lines, lines[1:]):
        # An SRT cue can contain two sentences separated by a short pause.
        # Keep the individual candidates as well as the combined dialogue.
        same_language = current.get("detectedLanguage", current["language"]) == upcoming.get("detectedLanguage", upcoming["language"])
        if same_language and upcoming["start"] - current["end"] <= 1_200 and upcoming["end"] - current["start"] <= 8_500:
            candidates.append({**current, "end": upcoming["end"], "text": current["text"] + " " + upcoming["text"]})
    return sorted(candidates, key=lambda cue: cue["start"])


def extend_speech_ends(cues, spans):
    # Word alignment may stop in the middle of the last syllable. Only extend
    # to a nearby end of the same speech interval, never across a pause.
    ends = [end for _, end in spans]
    for index, cue in enumerate(cues):
        end = cue["end"]
        pos = bisect_left(ends, end)
        if pos == len(spans):
            continue
        left, right = spans[pos]
        if left <= end < right <= end + 500:
            next_start = cues[index + 1]["start"] if index + 1 < len(cues) else right
            cue["end"] = max(end, min(right, next_start))


def clean_timeline(cues, duration):
    output = []
    for index, cue in enumerate(cues):
        start = max(0, cue["start"], output[-1]["end"] if output else 0)
        next_start = cues[index + 1]["start"] if index + 1 < len(cues) else duration
        end = min(duration, max(start + 90, min(cue["end"] + 90, next_start)))
        if duration - start >= 40 and end > start:
            output.append({**cue, "start": start, "end": end})
    return output


def label_dialogue(cues, lines):
    """Label only overlapping speech after sync. Sampled gaps stay unlabelled."""
    first = 0
    for cue in sorted(cues, key=lambda row: row["start"]):
        while first < len(lines) and lines[first]["end"] <= cue["start"]:
            first += 1
        durations = Counter()
        scores = Counter()
        uncertain = False
        for index in range(first, len(lines)):
            line = lines[index]
            if line["start"] >= cue["end"]:
                break
            overlap = min(cue["end"], line["end"]) - max(cue["start"], line["start"])
            shorter = min(cue["end"] - cue["start"], line["end"] - line["start"])
            if overlap <= 0 or overlap * 4 < shorter:
                continue
            language = line["detectedLanguage"]
            durations[language] += overlap
            scores[language] += overlap * line["languageProbability"]
            uncertain |= line["languageReview"]
        if durations:
            language, duration = durations.most_common(1)[0]
            cue.update(detectedLanguage=language, languageProbability=scores[language] / duration,
                       languageReview=uncertain or len(durations) > 1)


def run(settings):
    action = settings["action"]
    video = Path(settings["video"])
    if action == "preview":
        create_preview(video, settings["info"], settings["track"], Path(settings["preview"]), lambda value: emit("progress", stage="Preparing compatible video", percent=round(value)), settings["forceEncode"])
        return {"preview": settings["preview"]}

    audio = Path(settings["audio"])
    if not audio.is_file():
        emit("progress", stage="Reading the selected audio track", percent=0)
        partial = audio.with_suffix(".part.wav")
        extract_audio(video, settings["track"], settings["info"]["duration"], partial, lambda value: emit("progress", stage="Reading the selected audio track", percent=round(value)))
        partial.replace(audio)
    length = audio_duration(audio)
    if length < 250:
        raise ValueError("The selected track is too short to analyze.")

    multi = settings["language"] == "multi"
    if action == "generate":
        windows = sampled_windows([], {}, length, True)
        spans = voice_spans(audio, length) if multi else None
        source, languages = recognize(audio, length, windows, settings, translate_unsupported=settings.get("translationMode") != "detailed", spans=spans)
        timeline = clean_timeline(source, length)
        if not timeline:
            raise ValueError("No dialogue was recognized in the selected audio track.")
        extend_speech_ends(timeline, spans if multi else voice_spans(audio, length))
        cues = to_sinhala(timeline, settings)
        result = {"cues": cues, "languages": languages,
                  "languageReview": sum(cue.get("languageReview", False) for cue in cues),
                  "review": sum(cue["review"] or cue.get("languageReview", False) for cue in cues)}
        if settings["autosave"]:
            try:
                result["saved"] = save_generated(video, cues)
            except OSError as error:
                result["saveError"] = f"Could not save beside the video. Use Save SRT to choose a folder. {error}"
        return result

    from alignment import adjust_cues, dialogue_matches, estimate_audio

    # A retry can use a different track, sampled range, or matching method.
    # Only show detections supported by the current audio.
    detection_fields = {"detectedLanguage", "languageProbability", "languageReview"}
    cues = [{key: value for key, value in cue.items() if key not in detection_fields}
            for cue in settings["cues"]]
    spans = voice_spans(audio, length)
    timing = estimate_audio(cues, spans, length)
    if settings["speedOnly"] or not spans:
        return adjusted_result(cues, timing)
    windows = sampled_windows(cues, timing, length, settings["precise"])
    if not windows:
        return adjusted_result(cues, timing)
    recognized, languages = recognize(audio, length, windows, settings, spans=spans)
    if settings["precise"]:
        extend_speech_ends(recognized, spans)
    candidates = candidates_from(recognized)
    if not candidates:
        return adjusted_result(cues, timing)
    vectors = sentence_vectors([cue["text"] for cue in cues] + [cue["text"] for cue in candidates], settings)
    matches = dialogue_matches(cues, candidates, vectors, timing)
    adjusted, summary = adjust_cues(cues, timing, matches, precise=settings["precise"])
    if multi and summary["confidence"] != "Review":
        label_dialogue(adjusted, recognized)
    return {"cues": adjusted, "sync": summary, "languages": languages,
            "languageReview": sum(cue.get("languageReview", False) for cue in adjusted)}


def adjusted_result(cues, timing):
    from alignment import adjust_cues

    adjusted, summary = adjust_cues(cues, timing)
    return {"cues": adjusted, "sync": summary}


def main(request):
    try:
        with Path(request).open(encoding="utf-8") as stream:
            settings = json.load(stream)
        payload = run(settings)
        result = Path(settings["result"])
        part = result.with_suffix(".part.json")
        part.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        part.replace(result)
    except Exception as error:
        emit("error", message=str(error))
        if not isinstance(error, (OSError, ValueError)):
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
