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
from subtitles import cleaned_text, save_generated, subtitle_lines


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
SPOKEN_FORMS = {
    "ඔබගේ": "ඔයාගේ", "ඔබේ": "ඔයාගේ", "ඔබට": "ඔයාට", "ඔබව": "ඔයාව", "ඔබ": "ඔයා",
    "මාගේ": "මගේ", "මෙය": "මේක", "එය": "ඒක", "තැබුවෙමි": "තිබ්බා",
    "යන්නෙමි": "යන්නම්", "කරන්නෙමි": "කරන්නම්", "එන්නෙමි": "එන්නම්",
}
WORD_EDGE = r"\w\u0d80-\u0dff\u200c\u200d"
FORMAL_WORD = re.compile(rf"(?<![{WORD_EDGE}])(?:{'|'.join(SPOKEN_FORMS)})(?![{WORD_EDGE}])")
POLITE_IMPERATIVES = {"වහපන්": "වහන්න", "කරපන්": "කරන්න", "බලපන්": "බලන්න", "කියපන්": "කියන්න", "ගනින්": "ගන්න", "දියන්": "දෙන්න", "හිටපන්": "ඉන්න"}
ROUGH_WORD = re.compile(rf"(?<![{WORD_EDGE}])(?:{'|'.join(POLITE_IMPERATIVES)})(?![{WORD_EDGE}])")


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


def recognize(path, length, windows, settings, translate_unsupported=False):
    from faster_whisper import WhisperModel

    path_to_model = model_files(settings["model"], settings["modelCache"])
    emit("progress", stage="Loading speech recognition model", percent=None)
    model = WhisperModel(str(path_to_model), device="cpu", compute_type="int8", cpu_threads=CPU_THREADS, num_workers=1, local_files_only=True)
    output = []
    heard = Counter()
    total = sum(finish - begin for begin, finish in windows)
    completed = 0
    selected_language = None if settings["language"] == "auto" else settings["language"]
    try:
        with wave.open(str(path), "rb") as reader:
            for begin, finish in windows:
                padded = max(0, begin - 2_000)
                padded_end = min(length, finish + 2_000)
                audio = audio_slice(reader, padded, padded_end)
                options = dict(language=selected_language, beam_size=4, word_timestamps=True, vad_filter=True, vad_parameters={"min_silence_duration_ms": 550, "speech_pad_ms": 200}, condition_on_previous_text=False, hallucination_silence_threshold=2.0)
                transcript, info = model.transcribe(audio, **options)
                language = translation_language(info.language)
                heard[info.language] += finish - begin
                if translate_unsupported and language not in M2M_LANGUAGES:
                    options["language"] = info.language
                    transcript, _ = model.transcribe(audio, task="translate", **options)
                    language = "en"
                words = []
                for segment in transcript:
                    if segment.words:
                        if collapsed_speech(segment):
                            continue
                        for word in segment.words:
                            start = round(word.start * 1000 + padded)
                            end = min(length, round(word.end * 1000 + padded))
                            if begin <= (start + end) / 2 < finish and word.word.strip():
                                if words and start < words[-1][1] - 120 and word.word.strip() == words[-1][2].strip():
                                    continue
                                words.append((start, max(start + 20, end), word.word))
                    elif segment.text.strip():
                        start = round(segment.start * 1000 + padded)
                        end = min(length, round(segment.end * 1000 + padded))
                        if begin <= (start + end) / 2 < finish:
                            words.append((start, max(start + 20, end), segment.text))
                    inspected = min(finish - begin, max(0, round(segment.end * 1000 + padded) - begin))
                    emit("progress", stage=f"Recognizing dialogue ({info.language.upper()})", percent=min(99, round((completed + inspected) * 100 / total)))
                output.extend(join_words(words, language))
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


def to_sinhala(source, settings):
    import ctranslate2
    import sentencepiece

    def load(folder, tokenizer_name):
        emit("progress", stage="Loading Sinhala translation model", percent=None)
        translator = ctranslate2.Translator(str(folder), device="cpu", compute_type="int8", intra_threads=CPU_THREADS, inter_threads=1)
        tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(folder / tokenizer_name))
        return translator, tokenizer

    languages = {cue["language"] for cue in source}
    detailed = settings.get("translationMode") == "detailed"
    groups = {}
    if detailed and languages - {"si"}:
        groups["madlad"] = load(model_files("madlad", settings["modelCache"]), "spiece.model")
    elif not detailed:
        if "en" in languages:
            groups["hplt"] = load(english_model(settings["modelCache"]), "model.en-si.spm")
        if languages - {"en", "si"}:
            groups["m2m"] = load(model_files("translation", settings["modelCache"]), "sentencepiece.bpe.model")
    output = []
    for index in range(0, len(source), 12):
        batch = source[index:index + 12]
        translations = {position: cue["text"] for position, cue in enumerate(batch) if cue["language"] == "si"}
        uncertain = set()
        for backend, (translator, tokenizer) in groups.items():
            group = [
                (position, cue) for position, cue in enumerate(batch)
                if cue["language"] != "si" and (backend == "madlad" or (cue["language"] == "en") == (backend == "hplt"))
            ]
            if not group:
                continue
            # A leading subtitle dash gives HPLT dialogue context without
            # merging speakers or losing the mapping to Whisper timestamps.
            prompted = {position for position, cue in group if backend == "hplt" and cue["text"][:1].isalpha()}
            encoded = [tokenizer.encode(("- " if position in prompted else "") + cue["text"], out_type=str) for position, cue in group]
            options = {"beam_size": 4, "max_decoding_length": 144, "no_repeat_ngram_size": 3}
            if backend == "m2m":
                encoded = [[f"__{cue['language']}__", *tokens, "</s>"] for tokens, (_, cue) in zip(encoded, group)]
                options["target_prefix"] = [["__si__"]] * len(encoded)
            elif backend == "madlad":
                encoded = [tokenizer.encode("<2si> " + cue["text"], out_type=str) + ["</s>"] for _, cue in group]
                options["beam_size"] = 2
            else:
                options.update(beam_size=2, return_scores=True)
            for (position, cue), result in zip(group, translator.translate_batch(encoded, **options)):
                tokens = [token for token in result.hypotheses[0] if token not in {"__si__", "<pad>", "</s>"}]
                translated = FORMAL_WORD.sub(lambda match: SPOKEN_FORMS[match[0]], tokenizer.decode(tokens).strip())
                if position in prompted:
                    translated = re.sub(r"^[-–—]\s*", "", translated)
                # Length-normalized scores are a review hint, not a guarantee.
                if backend == "hplt" and result.scores[0] < -1.0:
                    uncertain.add(position)
                if cue["language"] == "en" and re.search(r"\bplease\b", cue["text"], re.IGNORECASE):
                    translated = ROUGH_WORD.sub(lambda match: POLITE_IMPERATIVES[match[0]], translated)
                translations[position] = translated
        for position, cue in enumerate(batch):
            translated = translations[position]
            has_sinhala = any("\u0d80" <= letter <= "\u0dff" for letter in translated)
            source_is_text = any(letter.isalpha() for letter in cue["text"])
            text = subtitle_lines(translated or cue["text"])
            tokens = re.findall(r"[\w\u0d80-\u0dff]+", translated)
            repeated = any(len(token) >= 3 and count >= 3 and count * 2 >= len(tokens) for token, count in Counter(tokens).items())
            review = position in uncertain or not translated or (source_is_text and not has_sinhala) or "\ufffd" in translated or "<unk>" in translated or "⁇" in translated or repeated
            output.append({**cue, "text": text, "source": cue["text"], "review": review})
        emit("progress", stage="Translating dialogue to Sinhala", percent=round(len(output) * 100 / len(source)))
    return output


def sentence_vectors(texts, settings):
    import numpy as np
    import onnxruntime
    from tokenizers import Tokenizer

    folder = model_files("e5", settings["modelCache"])
    emit("progress", stage="Comparing recognized dialogue with SRT", percent=0)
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
        emit("progress", stage="Comparing recognized dialogue with SRT", percent=min(100, round((index + 24) * 100 / len(texts))))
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
        if current["language"] == upcoming["language"] and upcoming["start"] - current["end"] <= 1_200 and upcoming["end"] - current["start"] <= 8_500:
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

    if action == "generate":
        windows = sampled_windows([], {}, length, True)
        source, languages = recognize(audio, length, windows, settings, translate_unsupported=settings.get("translationMode") != "detailed")
        timeline = clean_timeline(source, length)
        if not timeline:
            raise ValueError("No dialogue was recognized in the selected audio track.")
        extend_speech_ends(timeline, voice_spans(audio, length))
        cues = to_sinhala(timeline, settings)
        result = {"cues": cues, "languages": languages, "review": sum(cue["review"] for cue in cues)}
        if settings["autosave"]:
            try:
                result["saved"] = save_generated(video, cues)
            except OSError as error:
                result["saveError"] = f"Could not save beside the video. Use Save SRT to choose a folder. {error}"
        return result

    from alignment import adjust_cues, dialogue_matches, estimate_audio

    cues = settings["cues"]
    spans = voice_spans(audio, length)
    timing = estimate_audio(cues, spans, length)
    if settings["speedOnly"] or not spans:
        return adjusted_result(cues, timing)
    windows = sampled_windows(cues, timing, length, settings["precise"])
    if not windows:
        return adjusted_result(cues, timing)
    recognized, languages = recognize(audio, length, windows, settings)
    if settings["precise"]:
        extend_speech_ends(recognized, spans)
    candidates = candidates_from(recognized)
    if not candidates:
        return adjusted_result(cues, timing)
    vectors = sentence_vectors([cue["text"] for cue in cues] + [cue["text"] for cue in candidates], settings)
    matches = dialogue_matches(cues, candidates, vectors, timing)
    adjusted, summary = adjust_cues(cues, timing, matches, precise=settings["precise"])
    return {"cues": adjusted, "sync": summary, "languages": languages}


def adjusted_result(cues, timing):
    from alignment import adjust_cues

    adjusted, summary = adjust_cues(cues, timing)
    return {"cues": adjusted, "sync": summary}


if __name__ == "__main__":
    try:
        with Path(sys.argv[1]).open(encoding="utf-8") as stream:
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
