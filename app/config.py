"""JSON config at %LOCALAPPDATA%\\dictate\\config.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields

from .paths import config_path

# ------------------------------------------------------------------ languages
# Every language Chrome's Web Speech API recognizes (same list as Google's
# official speech demo).  Each row is (key, BCP-47 speech code, label).
#
# Why "hinglish" is its own key:
#   - Chrome has NO Roman-script Hindi model.  The en-IN (Indian English)
#     recognizer is the one that hears Hinglish speech and writes it in
#     Roman letters — so "Hinglish (Roman English)" drives en-IN.
#   - hi-IN recognizes Hindi and writes Devanagari — so "हिन्दी (Hindi)"
#     drives hi-IN.
# Config stores the *key*; speech_code() maps it to what Chrome wants.
#
# "auto" runs TWO recognizers at once (hi-IN + en-IN) inside the speech page
# and picks, phrase by phrase, whichever language the words actually are:
# English speech -> English text, Hindi speech -> Devanagari.  The single
# recognizer modes stay available in the picker.
DEFAULT_LANGUAGE = "auto"

# bump when a saved config needs a one-time migration on load
CONFIG_VERSION = 4

# -------------------------------------------------------------------- engines
# Ranked dictation engines, most accurate first.  All are free — no API key
# anywhere; v1.3's key-based cloud engines are gone and old configs that point
# at them normalize back to the default.
#
# Ranks 1-3 are each website's own dictation: the app drives chatgpt.com /
# gemini.google.com / claude.ai in its own hidden Chrome window (signed in
# once per site), clicks the composer's mic button and types whatever that
# site heard.
# Rank 4 is Chrome's built-in Web Speech recognizer — live word-by-word, no
# login.  The language, mic and VAD options apply to it.
ENGINES: list[dict] = [
    {
        "key": "chatgpt",
        "name": "ChatGPT website dictation",
        "short": "ChatGPT",
        "badge": "Recommended",
        "rank": 1,
        "needs_login": True,
        "note": "Uses the chatgpt.com website's own dictation inside a hidden Chrome window — "
                "no API key. Sign in once with Login; words type live as you speak. "
                "ChatGPT picks Hindi / English by itself.",
    },
    {
        "key": "gemini",
        "name": "Gemini website dictation",
        "short": "Gemini",
        "badge": "2nd",
        "rank": 2,
        "needs_login": True,
        "note": "Uses the gemini.google.com website's own dictation inside a hidden Chrome window — "
                "no API key. Sign in once with Login; words type live as you speak. "
                "Gemini picks Hindi / English by itself.",
    },
    {
        "key": "claude",
        "name": "Claude AI website dictation",
        "short": "Claude",
        "badge": "3rd",
        "rank": 3,
        "needs_login": True,
        "note": "Uses the claude.ai website's own dictation inside a hidden Chrome window — "
                "no API key. Sign in once with Login; words type live as you speak. "
                "Claude picks Hindi / English by itself.",
    },
    {
        "key": "chrome",
        "name": "Chrome Web Speech",
        "short": "Chrome",
        "badge": "4th",
        "rank": 4,
        "needs_login": False,
        "note": "No key, no login, live word-by-word — Chrome's built-in Web Speech recognizer. "
                "Best for Hinglish Roman typing; the language, mic and VAD options apply here.",
    },
]

ENGINE_KEYS: list[str] = [e["key"] for e in ENGINES]
DEFAULT_ENGINE = "chrome"


def engine_meta(key: str) -> dict:
    for e in ENGINES:
        if e["key"] == key:
            return e
    for e in ENGINES:
        if e["key"] == DEFAULT_ENGINE:
            return e
    return ENGINES[-1]

_LANGUAGE_ROWS: list[tuple[str, str, str]] = [
    # quick picks
    ("auto", "auto", "Auto detect (Hindi / English)"),
    ("hinglish", "en-IN", "Hinglish (Roman English)"),
    ("hi-IN", "hi-IN", "हिन्दी (Hindi)"),
    ("en-US", "en-US", "English (United States)"),
    ("en-GB", "en-GB", "English (United Kingdom)"),
    ("en-AU", "en-AU", "English (Australia)"),
    ("en-CA", "en-CA", "English (Canada)"),
    ("en-NZ", "en-NZ", "English (New Zealand)"),
    ("en-ZA", "en-ZA", "English (South Africa)"),
    ("en-KE", "en-KE", "English (Kenya)"),
    ("en-TZ", "en-TZ", "English (Tanzania)"),
    ("en-GH", "en-GH", "English (Ghana)"),
    ("en-NG", "en-NG", "English (Nigeria)"),
    ("en-PH", "en-PH", "English (Philippines)"),
    # the rest, alphabetical
    ("af-ZA", "af-ZA", "Afrikaans"),
    ("am-ET", "am-ET", "አማርኛ (Amharic)"),
    ("az-AZ", "az-AZ", "Azərbaycanca (Azerbaijani)"),
    ("bn-BD", "bn-BD", "বাংলা (Bengali, Bangladesh)"),
    ("bn-IN", "bn-IN", "বাংলা (Bengali, India)"),
    ("eu-ES", "eu-ES", "Euskara (Basque)"),
    ("bg-BG", "bg-BG", "български (Bulgarian)"),
    ("ca-ES", "ca-ES", "Català (Catalan)"),
    ("cmn-Hans-CN", "cmn-Hans-CN", "中文 — 普通话 (Chinese, Simplified)"),
    ("cmn-Hans-HK", "cmn-Hans-HK", "中文 — 普通话 (Chinese, Hong Kong)"),
    ("cmn-Hant-TW", "cmn-Hant-TW", "中文 — 國語 (Chinese, Taiwan)"),
    ("yue-Hant-HK", "yue-Hant-HK", "粵語 (Cantonese, Hong Kong)"),
    ("hr-HR", "hr-HR", "Hrvatski (Croatian)"),
    ("cs-CZ", "cs-CZ", "Čeština (Czech)"),
    ("da-DK", "da-DK", "Dansk (Danish)"),
    ("nl-NL", "nl-NL", "Nederlands (Dutch)"),
    ("fil-PH", "fil-PH", "Filipino"),
    ("fi-FI", "fi-FI", "Suomi (Finnish)"),
    ("fr-FR", "fr-FR", "Français (French)"),
    ("gl-ES", "gl-ES", "Galego (Galician)"),
    ("ka-GE", "ka-GE", "ქართული (Georgian)"),
    ("de-DE", "de-DE", "Deutsch (German)"),
    ("el-GR", "el-GR", "Ελληνικά (Greek)"),
    ("gu-IN", "gu-IN", "ગુજરાતી (Gujarati)"),
    ("hu-HU", "hu-HU", "Magyar (Hungarian)"),
    ("is-IS", "is-IS", "Íslenska (Icelandic)"),
    ("id-ID", "id-ID", "Bahasa Indonesia (Indonesian)"),
    ("it-IT", "it-IT", "Italiano (Italian, Italy)"),
    ("it-CH", "it-CH", "Italiano (Italian, Switzerland)"),
    ("ja-JP", "ja-JP", "日本語 (Japanese)"),
    ("jv-ID", "jv-ID", "Basa Jawa (Javanese)"),
    ("kn-IN", "kn-IN", "ಕನ್ನಡ (Kannada)"),
    ("km-KH", "km-KH", "ភាសាខ្មែរ (Khmer)"),
    ("ko-KR", "ko-KR", "한국어 (Korean)"),
    ("lo-LA", "lo-LA", "ລາວ (Lao)"),
    ("lv-LV", "lv-LV", "Latviešu (Latvian)"),
    ("lt-LT", "lt-LT", "Lietuvių (Lithuanian)"),
    ("ms-MY", "ms-MY", "Bahasa Melayu (Malay)"),
    ("ml-IN", "ml-IN", "മലയാളം (Malayalam)"),
    ("mr-IN", "mr-IN", "मराठी (Marathi)"),
    ("ne-NP", "ne-NP", "नेपाली (Nepali)"),
    ("nb-NO", "nb-NO", "Norsk bokmål (Norwegian)"),
    ("pl-PL", "pl-PL", "Polski (Polish)"),
    ("pt-BR", "pt-BR", "Português (Portuguese, Brazil)"),
    ("pt-PT", "pt-PT", "Português (Portuguese, Portugal)"),
    ("ro-RO", "ro-RO", "Română (Romanian)"),
    ("ru-RU", "ru-RU", "Русский (Russian)"),
    ("sr-RS", "sr-RS", "Српски (Serbian)"),
    ("si-LK", "si-LK", "සිංහල (Sinhala)"),
    ("sk-SK", "sk-SK", "Slovenčina (Slovak)"),
    ("sl-SI", "sl-SI", "Slovenščina (Slovenian)"),
    ("es-AR", "es-AR", "Español (Spanish, Argentina)"),
    ("es-BO", "es-BO", "Español (Spanish, Bolivia)"),
    ("es-CL", "es-CL", "Español (Spanish, Chile)"),
    ("es-CO", "es-CO", "Español (Spanish, Colombia)"),
    ("es-CR", "es-CR", "Español (Spanish, Costa Rica)"),
    ("es-DO", "es-DO", "Español (Spanish, Dominican Republic)"),
    ("es-EC", "es-EC", "Español (Spanish, Ecuador)"),
    ("es-SV", "es-SV", "Español (Spanish, El Salvador)"),
    ("es-GT", "es-GT", "Español (Spanish, Guatemala)"),
    ("es-HN", "es-HN", "Español (Spanish, Honduras)"),
    ("es-MX", "es-MX", "Español (Spanish, Mexico)"),
    ("es-NI", "es-NI", "Español (Spanish, Nicaragua)"),
    ("es-PA", "es-PA", "Español (Spanish, Panama)"),
    ("es-PY", "es-PY", "Español (Spanish, Paraguay)"),
    ("es-PE", "es-PE", "Español (Spanish, Peru)"),
    ("es-PR", "es-PR", "Español (Spanish, Puerto Rico)"),
    ("es-ES", "es-ES", "Español (Spanish, Spain)"),
    ("es-US", "es-US", "Español (Spanish, United States)"),
    ("es-UY", "es-UY", "Español (Spanish, Uruguay)"),
    ("es-VE", "es-VE", "Español (Spanish, Venezuela)"),
    ("su-ID", "su-ID", "Basa Sunda (Sundanese)"),
    ("sw-KE", "sw-KE", "Kiswahili (Swahili, Kenya)"),
    ("sw-TZ", "sw-TZ", "Kiswahili (Swahili, Tanzania)"),
    ("sv-SE", "sv-SE", "Svenska (Swedish)"),
    ("ta-IN", "ta-IN", "தமிழ் (Tamil, India)"),
    ("ta-MY", "ta-MY", "தமிழ் (Tamil, Malaysia)"),
    ("ta-SG", "ta-SG", "தமிழ் (Tamil, Singapore)"),
    ("ta-LK", "ta-LK", "தமிழ் (Tamil, Sri Lanka)"),
    ("te-IN", "te-IN", "తెలుగు (Telugu)"),
    ("th-TH", "th-TH", "ภาษาไทย (Thai)"),
    ("tr-TR", "tr-TR", "Türkçe (Turkish)"),
    ("uk-UA", "uk-UA", "Українська (Ukrainian)"),
    ("ur-IN", "ur-IN", "اُردُو (Urdu, India)"),
    ("ur-PK", "ur-PK", "اُردُو (Urdu, Pakistan)"),
    ("vi-VN", "vi-VN", "Tiếng Việt (Vietnamese)"),
    ("zu-ZA", "zu-ZA", "IsiZulu (Zulu)"),
]

# key -> (speech code, label)
LANGUAGES: dict[str, tuple[str, str]] = {
    key: (code, label) for key, code, label in _LANGUAGE_ROWS
}

# v1 saved "en-IN" for its "English (IN)" chip, which actually produced Roman
# Hinglish.  That behaviour is now the "hinglish" entry, so old configs land
# on the right chip.  v1 "hi-IN" (labelled Hinglish, produced Devanagari) is
# now honestly labelled Hindi and stays as-is.
_LEGACY_KEYS = {"en-IN": "hinglish"}


def speech_code(key: str) -> str:
    """Config key -> BCP-47 code Chrome's SpeechRecognition expects."""
    row = LANGUAGES.get(key)
    return row[0] if row else LANGUAGES[DEFAULT_LANGUAGE][0]


def language_label(key: str) -> str:
    row = LANGUAGES.get(key)
    return row[1] if row else LANGUAGES[DEFAULT_LANGUAGE][1]


@dataclass
class Config:
    # dictation engine — "chatgpt" | "gemini" | "claude" (website dictation) | "chrome" (Web Speech)
    engine: str = DEFAULT_ENGINE
    # speech — key from LANGUAGES; default is Auto (Hindi/English detect)
    language: str = DEFAULT_LANGUAGE
    # mic capture
    vad_mode: bool = False             # mic passes audio only while you speak
    mic_device: str = ""               # "" = system default input device
    # typing
    type_live: bool = True             # words appear while you speak
    chunk_chars: int = 24
    chunk_delay_ms: int = 6
    # hotkey — empty by default. The operator picks his own.
    hotkey: str = ""                   # pynput syntax, e.g. "<ctrl>+<alt>+d"
    hotkey_hold: bool = False          # True = push-to-talk (hold to keep mic on)
    # window
    pill_enabled: bool = True
    pill_x: int = -1                   # -1 = remember / default (right edge, mid screen)
    pill_y: int = -1
    field_mic: bool = True             # small dictate button next to any clicked text box
    start_minimized: bool = False
    start_with_windows: bool = False
    # browser used as the speech runtime
    browser: str = ""                  # empty = auto-detect chrome / edge
    stats_chars: int = 0
    config_version: int = CONFIG_VERSION

    def save(self) -> None:
        # atomic: a crash mid-write must never leave a truncated config that
        # silently resets every saved setting on next launch.
        try:
            path = config_path()
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
            )
            tmp.replace(path)
        except Exception:
            pass

    @classmethod
    def load(cls) -> "Config":
        c = cls()
        try:
            raw = json.loads(config_path().read_text(encoding="utf-8"))
        except Exception:
            return c
        known = {f.name for f in fields(cls)}
        for k, v in raw.items():
            if k in known:
                setattr(c, k, v)
        old_version = 0
        try:
            old_version = int(raw.get("config_version", 0) or 0)
        except Exception:
            old_version = 0
        lang = _LEGACY_KEYS.get(c.language, c.language)
        # v1.1 shipped "hinglish" as its default. v1.2 makes Auto the default,
        # so old configs that never chose anything else move to Auto; an
        # explicit pick made on v1.2+ is kept (config_version >= 2).
        if old_version < 2 and lang == "hinglish":
            lang = "auto"
        if lang not in LANGUAGES:
            lang = DEFAULT_LANGUAGE
        c.language = lang
        # v1.3's "openai" / "gemini" API-key engines are gone.  "gemini" is a
        # valid v1.5 key again (website dictation), so pre-v1.4 configs that
        # pointed at the old API-key engine move to the default Web Speech
        # engine; everything unknown falls back there too.
        if old_version < 3 and c.engine == "gemini":
            c.engine = DEFAULT_ENGINE
        if c.engine not in ENGINE_KEYS:
            c.engine = DEFAULT_ENGINE
        c.config_version = CONFIG_VERSION
        return c
