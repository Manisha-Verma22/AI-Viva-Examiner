"""Gets text ready to be SPOKEN, so ELYSIAN pronounces technical words properly.

Text-to-speech engines read "DBMS", "TCP/IP", "3NF", "O(n log n)" or "viva"
badly. This module rewrites such text into plain spoken English before it
reaches the voice, so every provider sounds fluent and consistent.

You can fix any word you hear wrongly WITHOUT touching code: add a line to
backend/pronunciations.txt, for example
    viva = vye-vuh | ˈvaɪvə
(the part after | is optional IPA, used by voices that understand it).
"""

import html
import re
from pathlib import Path

from ..config import BASE_DIR

# word (lowercase) -> (spoken respelling, optional IPA)
DEFAULT_LEXICON: dict[str, tuple[str, str | None]] = {
    "elysian": ("Eh-lee-zhun", "ɪˈliːʒən"),
    "viva": ("vye-vuh", "ˈvaɪvə"),
    "dijkstra": ("Dike-struh", "ˈdaɪkstrə"),
    "knuth": ("Kuh-nooth", "kəˈnuːθ"),
    "mutex": ("mew-tex", None),
    "kernel": ("kernel", None),
    "cache": ("cash", None),
    "sql": ("S Q L", None),
}

# Read as words, not spelled out
PRONOUNCED = {"ACID", "FIFO", "LIFO", "NASA", "RAM", "ROM", "LAN", "WAN", "SCSI", "BIOS"}

SPOKEN_FORMS = {
    "1NF": "first normal form",
    "2NF": "second normal form",
    "3NF": "third normal form",
    "TCP/IP": "T C P I P",
    "I/O": "I O",
    "AI": "A I",
    "IoT": "I O T",
}

ABBREVIATIONS = [
    (re.compile(r"\be\.g\.", re.I), "for example"),
    (re.compile(r"\bi\.e\.", re.I), "that is"),
    (re.compile(r"\bvs\.?(?=\s)", re.I), "versus"),
    (re.compile(r"\betc\.", re.I), "et cetera"),
    (re.compile(r"\bw\.r\.t\.", re.I), "with respect to"),
]

_PLACEHOLDER = "\ue000{}\ue001"
_PLACEHOLDER_RE = re.compile("\ue000(\\d+)\ue001")

_cache: dict[str, object] = {"mtime": None, "lexicon": {}}


def _user_file() -> Path:
    return BASE_DIR / "pronunciations.txt"


def lexicon() -> dict[str, tuple[str, str | None]]:
    """Built-in words plus anything in backend/pronunciations.txt."""
    path = _user_file()
    mtime = path.stat().st_mtime if path.exists() else None

    if _cache["mtime"] == mtime and _cache["lexicon"]:
        return _cache["lexicon"]  # type: ignore[return-value]

    merged = dict(DEFAULT_LEXICON)

    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()

            if not line or line.startswith("#") or "=" not in line:
                continue

            word, rest = line.split("=", 1)
            spoken, _, ipa = rest.partition("|")
            word = word.strip().lower()

            if word and spoken.strip():
                merged[word] = (spoken.strip(), ipa.strip() or None)

    _cache["mtime"] = mtime
    _cache["lexicon"] = merged

    return merged


def _strip_markup(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"[`*_#~>|]", " ", text)
    text = text.replace("&", " and ").replace("%", " percent")
    text = text.replace("→", " to ").replace("->", " to ").replace("…", "...")

    return text


def _spell_out(match: re.Match[str]) -> str:
    word = match.group(1)

    if word in PRONOUNCED:
        return word

    return " ".join(word)


def prepare_for_speech(text: str, ssml: bool = False) -> str:
    """Plain spoken English. With ssml=True the result is safe to put inside
    <speak>...</speak> and uses <phoneme> tags where IPA is known."""
    text = _strip_markup(text)

    for pattern, replacement in ABBREVIATIONS:
        text = pattern.sub(replacement, text)

    # Complexity and exponents:  O(n log n)  n^2  2^n
    text = re.sub(r"\bO\(([^)]*)\)", r"O of \1", text)
    text = re.sub(r"\b(\w)\^2\b", r"\1 squared", text)
    text = re.sub(r"\b(\w+)\^(\w+)\b", r"\1 to the power \2", text)

    # Fixed spoken forms (longest first so TCP/IP wins over TCP)
    for written, spoken in sorted(SPOKEN_FORMS.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(rf"(?<!\w){re.escape(written)}(?!\w)", spoken, text)

    # Words with a known pronunciation
    entries: list[tuple[str, str | None, str]] = []

    def hold(match: re.Match[str]) -> str:
        spoken, ipa = lexicon()[match.group(0).lower()]
        entries.append((spoken, ipa, match.group(0)))
        return _PLACEHOLDER.format(len(entries) - 1)

    words = sorted(lexicon(), key=len, reverse=True)

    if words:
        pattern = re.compile(
            r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.I
        )
        text = pattern.sub(hold, text)

    # Plural and normal acronyms: DBMS, BSTs, CPU ...
    text = re.sub(
        r"\b([A-Z]{2,6})s\b",
        lambda m: _spell_out(re.match(r"(.*)", m.group(1)))  # type: ignore[arg-type]
        + "s"
        if m.group(1) not in PRONOUNCED
        else m.group(0),
        text,
    )
    text = re.sub(r"\b([A-Z]{2,6})\b", _spell_out, text)

    # Other slashes read as a space (client/server -> client server)
    text = re.sub(r"(?<=\w)/(?=\w)", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    if ssml:
        text = html.escape(text, quote=False)

        def phoneme(match: re.Match[str]) -> str:
            spoken, ipa, original = entries[int(match.group(1))]

            if ipa:
                return (
                    f'<phoneme alphabet="ipa" ph="{html.escape(ipa)}">'
                    f"{html.escape(original)}</phoneme>"
                )

            return html.escape(spoken)

        return _PLACEHOLDER_RE.sub(phoneme, text)

    return _PLACEHOLDER_RE.sub(lambda m: entries[int(m.group(1))][0], text)
