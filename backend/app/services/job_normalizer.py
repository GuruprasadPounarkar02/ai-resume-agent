"""Deterministic clean-up of job listings from different sources.

Everything here is rule-based and explainable: no model is involved, and nothing is
guessed beyond what the listing says. When a fact (country, work mode, level) is not
stated, the field stays empty or "unknown" rather than being filled in.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from html.parser import HTMLParser

from app.utils.text_processing import normalise

# ----------------------------------------------------------------------------- HTML → text

_BLOCK_TAGS = {
    "p", "div", "br", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "tr", "table", "section", "article", "header", "footer", "blockquote", "pre", "hr",
}  # fmt: skip
_SKIP_TAGS = {"script", "style", "noscript", "iframe", "svg"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag == "li":
            self.parts.append("\n• ")
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(value: str | None) -> str:
    """Turn listing HTML into readable plain text with paragraphs and "•" bullets.

    Some sources (Greenhouse) send HTML that is itself entity-encoded
    (``&lt;p&gt;``); that is decoded first. Scripts and styles are dropped.
    """
    if not value:
        return ""
    if "&lt;" in value and value.count("<") < value.count("&lt;"):
        value = html.unescape(value)
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line in ("", "•"):
            if out and out[-1] != "":
                out.append("")
            continue
        if line.startswith("• ") and len(out) >= 2 and out[-1] == "" and out[-2].startswith("• "):
            out.pop()  # keep list items together
        out.append(line)
    return "\n".join(out).strip()


def plain_text(value: str | None) -> str:
    """Normalise text a source already sends as plain text."""
    if not value:
        return ""
    lines = [" ".join(line.split()) for line in value.replace("\r", "").split("\n")]
    out: list[str] = []
    for line in lines:
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        out.append(line)
    return "\n".join(out).strip()


def short(value: str | None, limit: int) -> str:
    value = " ".join((value or "").split())
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


# ----------------------------------------------------------------------------- dates


def parse_datetime(value: object) -> datetime | None:
    """ISO strings, Unix seconds or milliseconds → aware UTC datetime."""
    if value in (None, "", 0):
        return None
    try:
        if isinstance(value, int | float):
            seconds = value / 1000 if value > 10**11 else value
            return datetime.fromtimestamp(seconds, tz=UTC)
        text = str(value).strip()
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", text):  # Reed: dd/mm/yyyy
            return datetime.strptime(text, "%d/%m/%Y").replace(tzinfo=UTC)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError):
        return None


def parse_date(value: object) -> date | None:
    parsed = parse_datetime(value)
    return parsed.date() if parsed else None


# ----------------------------------------------------------------------------- places

COUNTRY_ALIASES: dict[str, list[str]] = {
    "United Kingdom": [
        "united kingdom", "uk", "u.k.", "great britain", "britain", "england", "scotland", "wales",
        "northern ireland", "london", "manchester", "birmingham", "leeds", "glasgow", "edinburgh",
        "bristol", "cardiff", "swansea", "liverpool", "sheffield", "newcastle", "nottingham",
        "cambridge", "oxford", "reading", "belfast", "brighton", "southampton", "leicester",
        "coventry", "milton keynes", "aberdeen", "dundee", "bath", "exeter", "york",
    ],
    "India": [
        "india", "bengaluru", "bangalore", "mumbai", "pune", "hyderabad", "chennai", "delhi",
        "new delhi", "gurgaon", "gurugram", "noida", "kolkata", "ahmedabad", "kochi", "jaipur",
        "chandigarh", "indore", "coimbatore", "thiruvananthapuram", "nagpur",
    ],
    "Ireland": ["ireland", "dublin", "cork", "galway", "limerick"],
    "Germany": [
        "germany", "deutschland", "berlin", "munich", "münchen", "hamburg", "frankfurt", "cologne",
        "köln", "stuttgart", "düsseldorf", "dusseldorf", "leipzig", "dresden", "hannover",
        "nuremberg", "nürnberg", "bonn", "karlsruhe", "mannheim", "essen", "dortmund", "bremen",
    ],
    "Netherlands": [
        "netherlands", "the netherlands", "holland", "amsterdam", "rotterdam", "utrecht",
        "eindhoven", "the hague", "den haag", "delft", "groningen",
    ],
    "France": ["france", "paris", "lyon", "marseille", "toulouse", "lille", "nantes", "bordeaux"],
    "Spain": ["spain", "españa", "madrid", "barcelona", "valencia", "seville", "malaga", "málaga"],
    "Poland": ["poland", "polska", "warsaw", "warszawa", "kraków", "krakow", "wrocław", "wroclaw",
               "gdańsk", "gdansk", "poznań", "poznan", "łódź", "lodz"],
    "Sweden": ["sweden", "stockholm", "gothenburg", "göteborg", "malmö", "malmo", "uppsala"],
    "Portugal": ["portugal", "lisbon", "lisboa", "porto"],
    "Italy": ["italy", "italia", "milan", "milano", "rome", "roma", "turin", "torino"],
    "Belgium": ["belgium", "brussels", "antwerp", "ghent"],
    "Switzerland": ["switzerland", "zurich", "zürich", "geneva", "basel", "lausanne"],
    "Austria": ["austria", "vienna", "wien", "graz"],
    "Denmark": ["denmark", "copenhagen", "aarhus"],
    "Norway": ["norway", "oslo", "bergen"],
    "Finland": ["finland", "helsinki", "espoo", "tampere"],
    "Czechia": ["czechia", "czech republic", "prague", "brno"],
    "Romania": ["romania", "bucharest", "cluj"],
    "Greece": ["greece", "athens"],
    "Estonia": ["estonia", "tallinn"],
    "Lithuania": ["lithuania", "vilnius"],
    "United States": [
        "united states", "usa", "u.s.", "us", "new york", "san francisco", "seattle", "boston",
        "austin", "chicago", "los angeles", "denver", "atlanta", "washington, dc", "nyc",
    ],
    "Canada": ["canada", "toronto", "vancouver", "montreal", "montréal", "ottawa", "calgary"],
    "Australia": ["australia", "sydney", "melbourne", "brisbane", "perth"],
    "Singapore": ["singapore"],
    "United Arab Emirates": ["united arab emirates", "uae", "dubai", "abu dhabi"],
}  # fmt: skip

ISO_COUNTRY: dict[str, str] = {
    "gb": "United Kingdom", "uk": "United Kingdom", "in": "India", "ie": "Ireland", "de": "Germany",
    "nl": "Netherlands", "fr": "France", "es": "Spain", "pl": "Poland", "se": "Sweden",
    "pt": "Portugal", "it": "Italy", "be": "Belgium", "ch": "Switzerland", "at": "Austria",
    "dk": "Denmark", "no": "Norway", "fi": "Finland", "cz": "Czechia", "ro": "Romania",
    "gr": "Greece", "ee": "Estonia", "lt": "Lithuania", "us": "United States", "ca": "Canada",
    "au": "Australia", "sg": "Singapore", "ae": "United Arab Emirates",
}  # fmt: skip

EUROPE = {
    "United Kingdom", "Ireland", "Germany", "Netherlands", "France", "Spain", "Poland", "Sweden",
    "Portugal", "Italy", "Belgium", "Switzerland", "Austria", "Denmark", "Norway", "Finland",
    "Czechia", "Romania", "Greece", "Estonia", "Lithuania",
}  # fmt: skip

_ALIAS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (country, re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])"))
    for country, aliases in COUNTRY_ALIASES.items()
    for alias in sorted(aliases, key=len, reverse=True)
]


def _fold(text: str) -> str:
    return normalise(unicodedata.normalize("NFKC", text))


def detect_country(location: str, hint: str | None = None) -> str:
    """Country named by the location text, else the source's own country code.
    Returns "" when neither says."""
    folded = _fold(location)
    for country, pattern in _ALIAS_PATTERNS:
        if pattern.search(folded):
            return country
    if hint:
        hint = hint.strip()
        return ISO_COUNTRY.get(hint.lower(), hint if hint in COUNTRY_ALIASES else "")
    return ""


_EUROPE_WORDS = re.compile(r"(?<![a-z])(europe|european|emea|eu|eea|cet|cest)(?![a-z])")
_WORLDWIDE_WORDS = re.compile(r"(?<![a-z])(worldwide|anywhere|global|globally|world ?wide)(?![a-z])")


def remote_scope(location: str, country: str) -> str:
    folded = _fold(location)
    if _WORLDWIDE_WORDS.search(folded):
        return "worldwide"
    if _EUROPE_WORDS.search(folded) or country in EUROPE:
        return "europe"
    return "other" if folded or country else ""


_REMOTE_STRONG = re.compile(
    r"(fully remote|100% remote|remote[- ]first|work from anywhere|remote position|remote role|"
    r"this is a remote|remote working is available|fully-remote)"
)
_HYBRID = re.compile(r"(?<![a-z])hybrid(?![a-z])")
_ONSITE = re.compile(r"(?<![a-z])(on[- ]?site|in[- ]office|office[- ]based)(?![a-z])")
_REMOTE = re.compile(r"(?<![a-z])remote(?![a-z])")


def detect_work_mode(explicit: str | None, title: str, location: str, description: str) -> str:
    """remote | hybrid | onsite | "" — from the source's own field, then title/location,
    then clear phrases in the description. Never assumed."""
    explicit = (explicit or "").strip().lower().replace("_", "-")
    if explicit in ("remote", "hybrid"):
        return explicit
    if explicit in ("onsite", "on-site", "in-office", "office"):
        return "onsite"
    head = _fold(f"{title} {location}")
    if _HYBRID.search(head):
        return "hybrid"
    if _REMOTE.search(head):
        return "remote"
    body = _fold(description[:6000])
    if _HYBRID.search(body):
        return "hybrid"
    if _REMOTE_STRONG.search(body):
        return "remote"
    if _ONSITE.search(head) or _ONSITE.search(body):
        return "onsite"
    return ""


# ----------------------------------------------------------------------------- level

EARLY_CAREER_LEVELS = {"internship", "graduate", "entry_level", "junior"}
SENIOR_LEVELS = {"senior"}

_LEVEL_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "internship",
        re.compile(
            r"(?<![a-z])(intern|interns|internship|internships|placement|industrial placement|"
            r"working student|werkstudent\w*|praktikum|praktikant\w*|co-?op|summer student)(?![a-z])"
        ),
        "title says “{m}”",
    ),
    (
        "graduate",
        re.compile(
            r"(?<![a-z])(graduate|graduates|grad|new grad|recent graduate|campus|university leaver|"
            r"early careers?|absolvent\w*|berufseinsteiger\w*)(?![a-z])"
        ),
        "title says “{m}”",
    ),
    ("junior", re.compile(r"(?<![a-z])(junior|jr|jnr)(?![a-z])"), "title says “{m}”"),
    (
        "entry_level",
        re.compile(
            r"(?<![a-z])(entry[- ]level|entry|trainee|apprentice|apprenticeship|fresher|freshers)(?![a-z])"
        ),
        "title says “{m}”",
    ),
    (
        "senior",
        re.compile(
            r"(?<![a-z])(senior|sr|snr|lead|principal|staff|head of|director|vp|vice president|"
            r"manager|architect|chief)(?![a-z])"
        ),
        "title says “{m}”",
    ),
    ("senior", re.compile(r"(?<![a-z])(iii|iv|v|3|4)$"), "title has level “{m}”"),
    (
        "mid",
        re.compile(r"(?<![a-z])(mid[- ]level|mid|intermediate)(?![a-z])|(?<![a-z])(ii|2)$"),
        "title says “{m}”",
    ),
    ("entry_level", re.compile(r"(?<![a-z])(associate|i|1)$|^associate(?![a-z])"), "title says “{m}”"),
]

_YEARS = re.compile(
    r"(?<![\d.])(\d{1,2})\s*\+?\s*(?:(?:-|to|–)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)(?:’|')?\s+"
    r"(?:of\s+)?(?:[a-z+#./-]+\s+){0,5}?(?:experience|exp\b)"
)


def years_required(description: str) -> int | None:
    """The largest "N+ years … experience" figure in the listing, if any."""
    found = [int(m.group(1)) for m in _YEARS.finditer(_fold(description[:20000]))]
    found = [n for n in found if n <= 20]
    return max(found) if found else None


def detect_level(title: str, description: str) -> tuple[str, str, int | None]:
    """(level, human-readable reason, years asked for). The title decides first; years of
    experience in the description are used only when the title says nothing."""
    folded = _fold(re.sub(r"\(.*?\)", " ", title))
    folded = re.sub(r"[^a-z0-9 +#-]", " ", folded)
    folded = " ".join(folded.split())
    years = years_required(description)
    for level, pattern, reason in _LEVEL_RULES:
        match = pattern.search(folded)
        if match:
            return level, reason.format(m=match.group(0).strip()), years
    if years is not None:
        if years >= 5:
            return "senior", f"asks for {years}+ years of experience", years
        if years >= 3:
            return "mid", f"asks for {years}+ years of experience", years
        if years == 2:
            return "junior", "asks for 2 years of experience", years
        return "entry_level", f"asks for {years} year{'s' if years != 1 else ''} of experience", years
    return "unknown", "level not stated", years


# ----------------------------------------------------------------------------- visa mentions

_VISA = re.compile(
    r"(?<![a-z])(visa|visas|sponsor|sponsors|sponsorship|sponsoring|sponsored|work permit|"
    r"right to work|skilled worker|tier 2|blue card|relocation)(?![a-z])",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def visa_mentions(description: str, limit: int = 3) -> list[str]:
    """Sentences from the listing that mention visas, sponsorship or right to work,
    quoted as written. Nothing is inferred: no mention → empty list."""
    found: list[str] = []
    for sentence in _SENTENCE_SPLIT.split(description):
        sentence = sentence.strip(" •-\t")
        if sentence and _VISA.search(sentence):
            quoted = short(sentence, 300)
            if quoted not in found:
                found.append(quoted)
            if len(found) >= limit:
                break
    return found


# ----------------------------------------------------------------------------- dedup

_GENDER_MARKERS = re.compile(
    r"\((?:[mwfdxh]\s*/\s*){1,3}[mwfdxh]\)|\(all genders?\)|\(gn\)|\(d/f/m\)|\(f/m/d\)|\(m/f/d\)",
    re.IGNORECASE,
)
_COMPANY_SUFFIXES = re.compile(
    r"(?<![a-z])(ltd|limited|gmbh|inc|llc|plc|ag|co|corp|corporation|company|sa|sas|bv|b\.v|"
    r"pvt|private|se|srl|oy|ab|as|group|holdings?)(?![a-z])"
)


def clean_title(title: str) -> str:
    return " ".join(_GENDER_MARKERS.sub(" ", title).split())


def _key_part(text: str) -> str:
    text = _fold(text)
    text = re.sub(r"[^a-z0-9+#]+", " ", text)
    return " ".join(text.split())


def dedup_key(company: str, title: str, location: str) -> str:
    """company|title|place, normalised so the same listing from two sources collides:
    legal suffixes, gender markers, punctuation and case are ignored, and only the first
    part of the location ("London, United Kingdom" → "london") is used."""
    company_key = " ".join(_COMPANY_SUFFIXES.sub(" ", _key_part(company)).split())
    title_key = _key_part(clean_title(title))
    place = _key_part(re.split(r"[,;/|(]", location, maxsplit=1)[0]) if location else ""
    if "remote" in _fold(location):
        place = "remote"
    return f"{company_key}|{title_key}|{place}"[:400]


ADVERT_MIN_CHARS = 60


def advert_fingerprint(description: str) -> str:
    """The start of a description, normalised, to recognise one advert posted several times.

    Empty when there's too little text to tell two adverts apart safely."""
    text = " ".join(re.sub(r"[^\w]+", " ", _fold(description or "")).split())
    return text[:400] if len(text) >= ADVERT_MIN_CHARS else ""


# ----------------------------------------------------------------------------- salary

_CURRENCY_SYMBOL = {"GBP": "£", "EUR": "€", "USD": "$", "INR": "₹"}


def salary_text(
    minimum: float | None, maximum: float | None, currency: str, period: str = "", estimate: bool = False
) -> str:
    if not minimum and not maximum:
        return ""
    symbol = _CURRENCY_SYMBOL.get(currency.upper(), f"{currency.upper()} " if currency else "")

    def fmt(value: float) -> str:
        return f"{symbol}{int(round(value)):,}"

    if minimum and maximum and int(minimum) != int(maximum):
        text = f"{fmt(minimum)} – {fmt(maximum)}"
    else:
        text = fmt(minimum or maximum or 0)
    if period:
        text += f" {period}"
    if estimate:
        text += " (estimate)"
    return text


# ----------------------------------------------------------------------------- relevance

_ROLE_NOUNS = {
    "engineer", "engineers", "engineering", "developer", "developers", "development", "scientist",
    "analyst", "programmer", "architect", "intern", "internship", "graduate", "trainee",
    "apprentice", "researcher", "specialist", "consultant", "werkstudent", "entwickler",
    "ingenieur", "mlops", "devops", "sre",
}  # fmt: skip
_GENERIC = _ROLE_NOUNS | {"and", "of", "the", "for", "a", "an", "&", "/", "-", "in"}
_SYNONYMS: dict[str, list[str]] = {
    "machine learning": ["ml", "machine learning"],
    "ai": ["ai", "artificial intelligence", "genai", "gen ai", "generative ai", "llm"],
    "artificial intelligence": ["ai", "artificial intelligence"],
    "generative ai": ["generative ai", "genai", "gen ai", "llm"],
    "llm": ["llm", "large language model"],
    "full-stack": ["full stack", "fullstack", "full-stack"],
    "full stack": ["full stack", "fullstack", "full-stack"],
    "backend": ["backend", "back end", "back-end"],
    "back-end": ["backend", "back end", "back-end"],
    "frontend": ["frontend", "front end", "front-end"],
    "front-end": ["frontend", "front end", "front-end"],
    "software": ["software", "swe"],
    "data": ["data"],
    "cloud": ["cloud"],
    "python": ["python"],
}  # fmt: skip


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(_key_part(phrase)).replace("\\ ", "[ -]?")
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])")


@dataclass
class RoleMatcher:
    """Decides whether a job title is about one of the user's target roles.

    A title matches when it contains a whole role phrase ("Python Developer"), one of the
    user's keywords, or a role's subject word ("Python", "ML", "Software") together with a
    role noun ("engineer", "developer", "intern", …).
    """

    phrases: list[re.Pattern[str]]
    subjects: list[re.Pattern[str]]
    nouns: re.Pattern[str]

    @classmethod
    def from_preferences(cls, roles: list[str], keywords: list[str]) -> RoleMatcher:
        phrases = [_phrase_pattern(p) for p in [*roles, *keywords] if _key_part(p)]
        subject_terms: set[str] = set()
        for role in roles:
            key = _key_part(role.replace("-", " "))
            for multi in ("machine learning", "artificial intelligence", "generative ai", "full stack"):
                if multi in key:
                    subject_terms.update(_SYNONYMS.get(multi, [multi]))
                    key = key.replace(multi, " ")
            for word in key.split():
                if word not in _GENERIC:
                    subject_terms.update(_SYNONYMS.get(word, [word]))
        subjects = [_phrase_pattern(t) for t in sorted(subject_terms)]
        nouns = re.compile(rf"(?<![a-z])({'|'.join(sorted(_ROLE_NOUNS))})(?![a-z])")
        return cls(phrases=phrases, subjects=subjects, nouns=nouns)

    def match_kind(self, title: str) -> str | None:
        """ "phrase" (a whole role or keyword), "subject" (subject word + role noun) or None."""
        if not self.phrases and not self.subjects:
            return None
        key = _key_part(clean_title(title))
        if any(p.search(key) for p in self.phrases):
            return "phrase"
        if self.nouns.search(key) and any(s.search(key) for s in self.subjects):
            return "subject"
        return None

    def matches(self, title: str) -> bool:
        if not self.phrases and not self.subjects:
            return True
        key = _key_part(clean_title(title))
        if any(p.search(key) for p in self.phrases):
            return True
        return bool(self.nouns.search(key)) and any(s.search(key) for s in self.subjects)
