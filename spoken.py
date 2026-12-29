"""Dialogue-specific phrasing and conservative checks for generated Sinhala."""

import re
from collections import Counter
from functools import lru_cache

from subtitles import subtitle_lines


EDGE = r"\w\u0d80-\u0dff\u200c\u200d"


@lru_cache(maxsize=24)
def terms(mapping):
    words = "|".join(map(re.escape, sorted(mapping, key=len, reverse=True)))
    return re.compile(rf"(?<![{EDGE}])(?:{words})(?![{EDGE}])")


# Only apply whole forms to translated dialogue, never to Sinhala audio or
# imported subtitle text. Don't change tense or turn statements into promises.
SPOKEN = {
    "මා හට": "මට", "අප හට": "අපිට", "අපගේ": "අපේ", "මාගේ": "මගේ",
    "මෙය": "මේක", "එය": "ඒක", "එයට": "ඒකට", "මෙයට": "මේකට",
    "ඔවුන්ගේ": "එයාලගේ", "ඔවුන්ට": "එයාලට", "ඔවුන්": "එයාලා",
    "කොහේද": "කොහෙද", "කුමක්ද": "මොකක්ද", "කුමක්": "මොකක්",
    "කවුරුන්ද": "කවුද", "කෙසේද": "කොහොමද", "කොපමණ": "කොච්චර",
    "කුමක් සඳහාද": "මොකටද", "ප්‍රශ්නයක් නැත": "ප්‍රශ්නයක් නෑ",
    "මා සතුව": "මගේ ළඟ", "අවශ් යයි": "ඕනේ", "අවශ්‍යයි": "ඕනේ", "අවශ්යයි": "ඕනේ",
    "අවශ් යද": "ඕනෙද", "අවශ්‍යද": "ඕනෙද", "අවශ්යද": "ඕනෙද",
    "ප් රංශයේ": "ප්‍රංශයේ", "ප් රංශයට": "ප්‍රංශයට",
    "තැබුවෙමි": "තිබ්බා", "වුනා": "වුණා", "අමතක උනා": "අමතක වුණා", "ස්තුතියි": "ස්තූතියි",
    "ස්ටේශන්": "ස්ටේෂන්", "කරුණාකර": "කරුණාකරලා",
    "මේසය මත": "මේසෙ උඩ", "මිලදී ගත්තාද": "මිලදී ගත්තද",
    "ප්රවේශ පත්ර": "ටිකට්", "ප්‍රවේශ පත්‍ර": "ටිකට්",
    "ජංගම දුරකථනය": "ෆෝන් එක", "අසල": "ළඟ",
}
ADDRESS = {"ඔබගේ": "ඔයාගේ", "ඔබේ": "ඔයාගේ", "ඔබට": "ඔයාට", "ඔබව": "ඔයාව",
           "ඔබ හට": "ඔයාට", "ඔබ": "ඔයා"}
POLITE = {"වහපන්": "වහන්න", "කරපන්": "කරන්න", "බලපන්": "බලන්න", "කියපන්": "කියන්න",
          "ගනින්": "ගන්න", "දියන්": "දෙන්න", "හිටපන්": "ඉන්න", "පලයන්": "යන්න"}
SPOKEN_RE, ADDRESS_RE, POLITE_RE = (terms(tuple(m)) for m in (SPOKEN, ADDRESS, POLITE))
RESPECT = re.compile(r"ඔබ\s*(?:වහන්සේ|තුම|දෙදෙන|දෙන්න|සැම|සියලු|සියල්|හැම|සෑම|ලා|ගරු)")
ENDINGS = {"හැකිය": "පුළුවන්", "නොහැක": "බැහැ", "නැත": "නැහැ", "යන්නෙමි": "යනවා",
           "කරන්නෙමි": "කරනවා", "එන්නෙමි": "එනවා", "කරමි": "කරනවා",
           "යමි": "යනවා", "එමි": "එනවා"}
ENDING_RE = re.compile(terms(tuple(ENDINGS)).pattern + r"(?=\s*[.!?…]*$)")
# Gloss only standalone words with a narrow meaning. Keep a direct
# translation of the unmodified input alongside the English alternative.
GLOSSES = {
    "ta": {"தண்ணீர்": "water", "தண்ணி": "water", "குடை": "umbrella",
           "சாவி": "key", "மருத்துவமனை": "hospital", "விமான நிலையம்": "airport"},
    "hi": {"छाता": "umbrella", "चाबियाँ": "keys", "पासपोर्ट": "passport"},
}


def gloss(text, language):
    glossary = GLOSSES.get(language)
    if not glossary:
        return text
    pattern = r"(?<![\w\u0900-\u097f\u0b80-\u0bff])(" + "|".join(glossary) + r")(?![\w\u0900-\u097f\u0b80-\u0bff])"
    return re.sub(pattern, lambda m: m[0] + " (" + glossary[m[0]] + ")", text)


# A greeting or a farewell can disappear when the decoder only keeps one
# clause. Isolate common formulas at the edge of a sentence, not inside it.
GREETINGS = {"good morning": "සුබ උදෑසනක්", "good evening": "සුබ සන්ධ්‍යාවක්",
             "good night": "සුබ රාත්‍රියක්", "hello": "හෙලෝ", "hi": "හායි"}
FAREWELLS = {"trip": "සුබ ගමනක්!", "journey": "සුබ ගමනක්!", "flight": "සුබ ගුවන් ගමනක්!",
             "day": "සුබ දවසක්!", "weekend": "සුබ සති අන්තයක්!"}


def dialogue_parts(english):
    """Separate only complete formulas so the rest still gets translated."""
    core = english.strip()
    prefix = suffix = ""
    greeting = re.match(r"^(good morning|good evening|good night|hello|hi)(?:[,!.]\s*|$)", core, re.I)
    if greeting:
        prefix = GREETINGS[greeting[1].lower()] + "!"
        core = core[greeting.end():]
    farewell = re.search(r"(?:^(?:may you )?|,? and )have a (?:good|nice|great|safe) (trip|journey|flight|day|weekend)[!.]*$", core, re.I)
    if farewell and (not farewell.start() or re.match(r"^(?:thank you|thanks|goodbye|bye|take care)\b", core, re.I)):
        suffix = FAREWELLS[farewell[1].lower()]
        core = core[:farewell.start()].rstrip()
        if core and core[-1] not in ".!?":
            core += "."
    # Stronger time cues prevent the model from inventing an AM/PM value.
    core = re.sub(r"\b(1[01]|[1-9])(?::[0-5]\d)? in the (morning|afternoon|evening)\b",
                  lambda m: m[0].split()[0] + (" AM" if m[2].lower() == "morning" else " PM"), core, flags=re.I)
    return prefix, core, suffix


PLACE = re.compile(r"\b(in|from|to|near|at) ([A-Z][a-z]{2,})\b(?! [A-Z])")
CALENDAR = set("January February March April May June July August September October November December "
               "Monday Tuesday Wednesday Thursday Friday Saturday Sunday Spring Summer Fall Autumn Winter".split())


OBJECTS = "keys|tickets|books|shoes|phones|bags|glasses|documents|clothes"
OBJECT_LOCATION = re.compile(rf"^The ({OBJECTS}) are (?:on |under |in |near |next to )", re.I)


def contextual_answer(core, previous):
    # An answer locating an object is easily read as a reference to people.
    # Use only an explicit object from the immediately preceding question.
    thing = re.fullmatch(r"where (?:are|were|did (?:you|i|we) (?:put|leave|place|keep)) "
                         r"(?:(?:the|my|your|our|those|these) )?(?:(?:train|house|car) )?"
                         rf"({OBJECTS})\s*\?", previous, re.I)
    if thing:
        core = re.sub(r"^they(?:['’]re| are) (?=on |under |in |near |next to )",
                      "The " + thing[1].lower() + " are ", core, flags=re.I)
    location = OBJECT_LOCATION.match(previous)
    if location:
        core = re.sub(r"^((?:I|we)(?: have)? (?:found|got|packed|took|lost|need)) them([.!?]*)$",
                      rf"\1 the {location[1].lower()}\2", core, flags=re.I)
    return core


def alternative_english(core):
    core = re.sub(r"\b(?:will|(?:are|is|am) going to) visit ([^,.!?]+) in ([A-Z][a-z]{2,})\.$",
                  lambda m: m[0] if m[2] in CALENDAR else f"will go to {m[2]} to visit {m[1]}.", core)
    return PLACE.sub(lambda m: m[0] if m[2] in CALENDAR else f"{m[1]} '{m[2]}'", core)


def spoken_sinhala(text, english="", prompted=False):
    text = text.strip()
    if prompted:
        text = re.sub(r"^[-–—](?!\s*\d)\s+", "", text)
    if not RESPECT.search(text) and not re.search(r"\byou (?:two|both|all|guys)\b", english, re.I):
        text = ADDRESS_RE.sub(lambda m: ADDRESS[m[0]], text)
    text = SPOKEN_RE.sub(lambda m: SPOKEN[m[0]], text)
    text = ENDING_RE.sub(lambda m: ENDINGS[m[0]], text)
    if re.search(r"\bplease\b", english, re.I):
        text = POLITE_RE.sub(lambda m: POLITE[m[0]], text)
    # Preserve unambiguous noun senses only when the source rules out the
    # other reading. Avoid assigning a sibling's age without evidence.
    lower = english.lower()
    if "wait for me outside" in lower:
        text = re.sub(r"එකෙන් එ[ළල]ියට එනකම් ඉන්න", "එකෙන් එළියේ මං එනකම් ඉන්න", text)
    if "how much money" in lower:
        text = text.replace("කොච්චර මුදලක්", "කොච්චර සල්ලි")
    if re.search(r"\bumbrella\b", lower) and not re.search(r"\b(?:beard|poem)\b", lower):
        text = terms(("රැවුල", "කවිය", "කුඩය")).sub("කුඩේ", text)
    if re.search(r"\bsister\b", lower) and not re.search(r"\b(?:brother|older|younger|big|little|elder|baby)\b", lower):
        text = terms(("සහෝදරයා", "අක්කා", "නංගි")).sub("සහෝදරිය", text)
        text = terms(("අක්කයි", "නංගියි")).sub("සහෝදරියයි", text)
    if re.search(r"\bbrother\b", lower) and not re.search(r"\b(?:sister|older|younger|big|little|elder|baby)\b", lower):
        text = terms(("සහෝදරිය", "අයියා", "මල්ලි")).sub("සහෝදරයා", text)
        text = terms(("අයියයි", "මල්ලියි")).sub("සහෝදරයයි", text)
    if re.search(r"\bspain\b", lower):
        text = re.sub(r"ස්පා(?:ඤ්ඞ|ඥ්ඥ)", "ස්පාඤ්ඤ", text)
    if re.search(r"\bmy (sister|brother) and i\b", lower):
        text = re.sub(r"^මමයි (සහෝදරියයි|සහෝදරයයි)", r"මමයි මගේ \1", text)
    if re.search(r"\btickets\b", lower) and not re.search(r"\bticket\b", lower):
        text = text.replace("ටිකට් එක ", "ටිකට් ටික ")
    text = text.replace("දුම්රිය ටිකට්", "කෝච්චි ටිකට්")
    return text


# These are warning signals, not a proof of equivalence. Score choices against
# the original transcript as well as checking details a vector can miss.
NEGATIVE = re.compile(r"\b(?:no|not|never|neither|nor|cannot|nothing|nobody|nowhere|without)\b|n['’]t\b", re.I)
SI_NEGATIVE = re.compile(r"නැ[තහි]|නෑ|එපා|බෑ|බැහැ|බැරි|නො(?!වැම්බර්)|නෙවෙයි|නෙමේ|න්ඩෑ")
NUMBER = re.compile(r"(?<!\d)[−-]?\d+(?:[.,:]\d+)*")
KEY_TERMS = {
    "sister": ("සහෝදරි", "අක්ක", "නංගි"), "brother": ("සහෝදරය", "මල්ලි", "අයිය"),
    "train": ("කෝච්චි", "දුම්රිය"), "ticket": ("ටිකට්", "පත්‍ර", "පත්ර"),
    "table": ("මේස", "වගුව"), "umbrella": ("කුඩ",), "key": ("යතුර", "කී "),
    "phone": ("ෆෝන්", "දුරකථන"), "water": ("වතුර", "ජල"), "bread": ("පාන්",),
    "station": ("ස්ටේ", "නැවතුම්", "පොළ", "පොල"), "family": ("පවුල", "ගෙදර අය"),
    "money": ("සල්ලි", "මුදල්", "මුදල"), "car": ("කාර්", "වාහන", "රථ"),
    "tonight": ("අද රෑ", "අද රාත්‍රි", "අද රාත්‍රිය", "අද හවස"),
    "tomorrow": ("හෙට",), "yesterday": ("ඊයේ",), "outside": ("එළිය", "පිටත", "එලිය"),
    "cold": ("සිසිල්", "සීතල", "හෙම්බිරිස්", "සෙම්ප්‍රතිශ්‍යා"), "hot": ("උණු", "රස්න", "සැර"),
}
BAD = ("�", "<unk>", "⁇")


def issues(original, english, text):
    if not text or any(m in text for m in BAD) or (
            any(c.isalpha() for c in original) and not re.search(r"[\u0d80-\u0dff]", text)):
        return ["Incomplete Sinhala"]
    flags = []
    words = re.findall(r"[\w\u0d80-\u0dff]+", text)
    if any(len(w) >= 3 and n >= 3 and n * 2 >= len(words) for w, n in Counter(words).items()):
        flags.append("Repetition")
    def numbers(line):
        return Counter(n.replace("−", "-").replace(":", ".") for n in NUMBER.findall(line))
    if numbers(original) != numbers(text):
        flags.append("Check numbers or time")
    if original.rstrip().endswith(("?", "？", "؟")) and not text.endswith("?"):
        flags.append("Check question")
    if not english:
        return flags
    if NEGATIVE.search(english) and not SI_NEGATIVE.search(text):
        flags.append("Check negation")
    if "ලංකා" in text and not re.search(r"\b(?:sri lanka|lankan|ceylon)\b", english, re.I):
        flags.append("Check place name")
    if OBJECT_LOCATION.match(english) or re.search(rf"\bthe ({OBJECTS})[.!?]*$", english, re.I):
        if re.search("එයාලා|ඔවුන්", text):
            flags.append("Check object reference")
    for word in dict.fromkeys(re.findall("[a-z]+", english.lower())):
        noun = word if word in KEY_TERMS else word.removesuffix("s")
        if noun in KEY_TERMS and not any(root in text for root in KEY_TERMS[noun]):
            flags.append("Check " + word)
    return flags


def select_translations(source, choices, english, compare):
    """Rank translations per cue. Never move text between speech timestamps."""
    ids = {}
    for cue, options in zip(source, choices):
        if options:
            ids.setdefault(cue["text"], len(ids))
            for text, _, _ in options:
                ids.setdefault(text, len(ids))
    vectors = compare(list(ids)) if ids else None
    output = []
    for pos, (cue, options) in enumerate(zip(source, choices)):
        original = cue["text"]
        if cue["language"] == "si":
            chosen, warnings = original, []
        else:
            best = float("-inf")
            chosen, warnings = original, ["Missing translation"]
            for text, confidence, style in options:
                flags = issues(original, english.get(pos, ""), text)
                if not text:
                    continue
                similarity = float(vectors[ids[original]] @ vectors[ids[text]]) if vectors is not None else 0.
                # Sentence similarity alone often misses a changed number,
                # a missing negative, or a single dropped noun.
                rank = similarity + 0.06 * confidence - 0.16 * len(flags)
                if style == "dialogue":
                    rank += 0.035
                if "Incomplete Sinhala" in flags:
                    rank -= 1
                if rank > best:
                    best, chosen, warnings = rank, text, flags
                    if confidence < (-0.85 if style == "direct" else -1.0):
                        warnings.append("Check wording")
                    if vectors is not None and similarity < 0.78:
                        warnings.append("Check meaning")
        if cue.get("speechReview"):
            warnings.insert(0, "Check recognized words")
        output.append({**cue, "source": original, "text": subtitle_lines(chosen),
                       "review": bool(warnings), "reviewReasons": warnings})
    return output
