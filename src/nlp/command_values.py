"""Reads amounts and times from a command. Anything unclear is reported, never guessed."""

import re
from datetime import datetime, timedelta
from decimal import Decimal
from typing import NamedTuple, Optional, Tuple

import dateparser

try:
    from word2number import w2n
except Exception:  # number words are then left alone, so the amount or time is asked for
    w2n = None

# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------
_WAKE = r"(?:(?:hey|hi|hello|ok|okay|yo)[\s,]+)?milo\b"
_POLITE = (
    r"(?:please|kindly|just|(?:can|could|would|will) you|"
    r"i (?:want|would like) (?:you )?to|i'd like (?:you )?to)\b"
)
_LEAD_RE = re.compile(rf"^(?:{_WAKE}|{_POLITE})[\s,.!?]*")
WAKE_RE = re.compile(rf"^{_WAKE}", re.IGNORECASE)


def strip_lead(text: str) -> str:
    """Lower-case the text and drop 'hey milo', 'please', 'can you' and similar openings."""
    t = re.sub(r"\s+", " ", text.lower().replace("\u2019", "'")).strip(" ,.!?")
    while True:
        shorter = _LEAD_RE.sub("", t)
        if shorter == t:
            return re.sub(r"\s+(?:please|for me)$", "", t)
        t = shorter


def normalize(text: str) -> str:
    """Remove punctuation, but keep what numbers, times and dates need."""
    t = text.lower().replace("\u2019", "'")
    t = re.sub(r"(?<=\d)\s*([apb])\.?\s?m\b\.?", lambda m: " am" if m[1] == "a" else " pm", t)
    t = re.sub(r"(?<=\d)p\b", " pm", t)
    t = re.sub(r"\brs\.", "rs ", t)
    t = re.sub(r"(?<![^\s$\u20b9])\.(?=\d)", "0.", t)
    t = re.sub(r"[!?;\"()*]|(?<!\d)[.,:]|[.,:](?!\d)", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------------------
# Number words
# ---------------------------------------------------------------------------
_UNIT = "(?:one|two|three|four|five|six|seven|eight|nine)"
_TEEN = "(?:ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)"
_TENS = "(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
_SUB100 = rf"(?:{_TENS}(?:[\s-]{_UNIT})?|{_TEEN}|{_UNIT})"
_SUB1000 = rf"(?:{_UNIT} hundred(?:(?: and)? {_SUB100})?|{_SUB100})"
_NUMBER_WORDS_RE = re.compile(rf"\b(?:{_SUB1000} thousand(?:(?: and)? {_SUB1000})?|{_SUB1000})\b")
_SCALES = {"hundred": 100, "k": 1000, "thousand": 1000, "lakh": 100_000, "crore": 10_000_000}


def words_to_digits(text: str) -> str:
    """'twenty five' -> '25', '2k' -> '2000'. 'one fifty' stays two numbers, so it is asked about."""
    t = re.sub(r"\ban?\s+(?=(?:hundred|thousand|lakh|crore)\b)", "one ", text)
    if w2n is not None:
        t = _NUMBER_WORDS_RE.sub(lambda m: str(w2n.word_to_num(m[0].replace("-", " "))), t)
    t = re.sub(r"\b(\d+) point (\d+)\b", r"\1.\2", t)
    return re.sub(
        r"(?<![\d.,])(\d+(?:\.\d+)?)\s*(hundred|k|thousand|lakh|crore)s?\b",
        lambda m: f"{(Decimal(m[1]) * _SCALES[m[2]]).normalize():f}",
        t,
    )


# ---------------------------------------------------------------------------
# Times
# ---------------------------------------------------------------------------
_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_DURATION = (
    r"(half an?|an?|\d+(?:\.\d+)?)(\s+and\s+a\s+half)?\s*"
    r"(sec(?:ond)?|min(?:ute)?|h(?:ou)?r|day|week)s?\b(\s+and\s+a\s+half\b)?"
)
_DURATION_RE = re.compile(_DURATION)
_DURATIONS = rf"{_DURATION}(?:\s+(?:and\s+)?{_DURATION})?"
_RELATIVE_RE = re.compile(rf"\b(?:in|after)\s+(?:exactly\s+|about\s+)?{_DURATIONS}|\b{_DURATIONS}\s+(?:from now|later)\b")

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DAY_RE = re.compile(
    r"\b(?:(?:on|by|for|from)\s+)?(?:the\s+)?(?:"
    r"(?P<after>day after tomorrow)|(?P<tomorrow>tomm?orr?ow|tmrw?)|(?P<today>today|tonight)"
    rf"|(?:(?P<next>next|this|coming)\s+)?(?P<weekday>{'|'.join(_WEEKDAYS)})"
    r"|(?P<iso>\d{4}-\d{1,2}-\d{1,2})"
    rf"|(?P<month>\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?:\s+\d{{4}})?"
    rf"|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s+\d{{4}})?(?!\s*(?:am|pm)\b|:))"
    r"|(?P<slash>\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|(?<=on )\d{1,2}/\d{1,2}))(?!['\w])"
)
_PART_RE = re.compile(
    r"(?:\b(?:in the|this|at)\s+|(?<=tomorrow )|(?<=today )|(?<=day ))(?P<part>morning|afternoon|evening|night)\b"
)
_NOT_A_CLOCK = (
    r"(?!\s*(?:am|pm|%|percent|rs|rupees?|dollars?|bucks|inr|people|items?|"
    r"sec(?:ond)?s?|min(?:ute)?s?|h(?:ou)?rs?|days?|weeks?|months?)\b|[\w/%]|[.,:-]\d)"
)
_CLOCK = r"(?P<hour{0}>\d{{1,2}})(?:[:.](?P<minute{0}>\d{{2}}))?"
_CLOCK_RE = re.compile(
    rf"\b(?:(?:at\s+about|at\s+around|at|by|around|about|for)\s+)?{_CLOCK.format(1)}\s*(?P<meridiem>am|pm)\b"
    rf"|\b(?:at|by|around)\s+{_CLOCK.format(2)}(?:\s*o'?\s?clock)?{_NOT_A_CLOCK}"
    r"|\b(?P<hour3>\d{1,2}):(?P<minute3>\d{2})\b"
    rf"|(?:(?<=today )|(?<=tomorrow )|(?<=tonight )|(?<=day )|(?<=morning )|(?<=evening )|(?<=afternoon )|(?<=night ))"
    rf"{_CLOCK.format(4)}{_NOT_A_CLOCK}"
    rf"|\b{_CLOCK.format(5)}(?=\s+(?:in the|at)\s+(?:morning|afternoon|evening|night)\b|\s*o'?\s?clock\b)"
    r"|\b(?:at\s+)?(?:12\s+)?(?P<named>noon|midday|midnight)\b"
)

# The rest of a time that was read only in part: '1 hour and 30', '17 30', '6 pm london time'.
_MORE_TIME_RE = re.compile(
    r"\s*(?:(?:and\s+)?(?:an?\s+)?(?:quarter|half|\d)|(?:ist|gmt|utc|[ecmp][sd]t|[a-z]+ time)\b)"
)
# Words that move a time or day away from the one that was read, or name a day this file does not know:
# 'quarter to 6 pm', 'next week at 9 am', 'on christmas at 9 am'. Part of a time must not pass as all of it.
_OTHER_DAYS = (
    r"(?:mon|tues?|wed|thur?s?|fri|sat|sun|christmas|xmas|new year'?s?|diwali|deepavali|pongal|easter|eid|holi|birthday)"
)
_SHIFTED_RE = re.compile(
    r"\b(?:quarter|half) (?:past|to) \d|\bon the \d{1,2}(?:st|nd|rd|th)\b|\bweekend\b|\byesterday\b"
    rf"|\b(?:next|this|following|coming) (?:week|month|year)\b|\blast (?:night|week|month|year|{'|'.join(_WEEKDAYS)})\b"
    r"|\b(?:following|next|same|previous|other) (?:day|morning|evening)\b|\b(?:at|by|before|until) (?:the )?end of\b|(?<!the )\bend of\b|\bfortnight\b"
    r"|\b(?:day|week|month|year|night|evening|morning|afternoon)s? (?:from|after|before)\b(?! tomorrow| now)|\bin (?:an? |\d+ |a few |some )?(?:months?|years?)\b"
    rf"|\bweekdays?\b|\bweekends\b|\b(?:{'|'.join(_WEEKDAYS)})s\b"
    rf"|\b(?:of|in|by|this|next) {_MONTH}\b(?! \d)|\bor so\b|\b(?:min(?:ute)?|hour|day|week|month)s? or (?:\d|two|three)"
    rf"|\b(?:on|by|this|next) (?:\w+ ){{0,2}}{_OTHER_DAYS}\b|(?<!the )\b{_OTHER_DAYS}(?: day| eve)?(?=\s*$| at \d| to )"
)
_SHIFTED_BEFORE_RE = re.compile(r"(?:\b(?:before|after|until|till|since|half|quarter)|\d (?:past|to)|\bminutes? (?:past|to))\s*$")

# 'the monday meeting', 'prepare monday slides': the weekday describes something and is not a date.
_AFTER_WEEKDAY_RE = re.compile(
    r"\s+(?!(?:at|by|to|for|around|about|that|and|or|in|on|before|after|morning|afternoon|evening|night|noon|midnight)\b)[a-z]"
)

UNCLEAR = "I couldn't work out one exact time. Please say it again with one date and time, for example 'tomorrow at 6 pm'."
PASSED = "That time has already passed. Please say it again with a later time."


class When(NamedTuple):
    """status: 'ok', 'none', 'day' (no clock time), 'meridiem' (AM or PM missing) or 'unclear'."""

    status: str
    moment: Optional[datetime]
    rest: str  # the text without the time
    problem: str = ""  # for 'unclear': what to tell the user
    retry: str = ""  # for 'meridiem': the text with {answer} where AM or PM belongs


def _cut(text: str, spans) -> str:
    for start, end in sorted(spans, reverse=True):
        text = f"{text[:start]} {text[end:]}"
    return re.sub(r"\s+", " ", text).strip()


def _find_day(found: re.Match, now: datetime) -> Optional[datetime]:
    """Return the day, or None when it is unclear."""
    if found["after"]:
        return now + timedelta(days=2)
    if found["tomorrow"]:
        return now + timedelta(days=1)
    if found["today"]:
        return now
    if found["weekday"]:
        ahead = (_WEEKDAYS.index(found["weekday"]) - now.weekday()) % 7
        # 'monday' on a Monday, or 'next friday' while this week's Friday is still ahead.
        if ahead == 0 or (found["next"] == "next" and now.weekday() + ahead < 7):
            return None
        return now + timedelta(days=ahead)
    if found["iso"]:
        return datetime.strptime(found["iso"], "%Y-%m-%d")
    if found["month"]:
        start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return dateparser.parse(
            found["month"],
            languages=["en"],
            settings={"PREFER_DATES_FROM": "future", "RELATIVE_BASE": start_of_today - timedelta(seconds=1), "REQUIRE_PARTS": ["day", "month"]},
        )
    return None  # 5/6/2026 can be 5 June or 6 May


def _hour_24(hour: int, meridiem: Optional[str], part: Optional[str], written: str) -> Optional[int]:
    """Return the hour from 0 to 23, or None when AM or PM is missing."""
    if meridiem:
        return hour % 12 + (12 if meridiem == "pm" else 0)
    if hour == 0 or hour > 12 or written.startswith("0"):
        return hour
    if part == "morning" and hour < 12:
        return hour
    if part in ("afternoon", "evening") and hour < 12 or part == "night" and 6 <= hour < 12:
        return hour + 12
    return None


def parse_when(text: str, now: datetime) -> When:
    try:
        return _parse_when(text, now)
    except (ValueError, OverflowError):  # 2026-02-30, or a number of days past the year 9999
        return When("unclear", None, text, UNCLEAR)


def _parse_when(text: str, now: datetime) -> When:
    unclear = When("unclear", None, text, UNCLEAR)
    relatives = list(_RELATIVE_RE.finditer(text))
    clocks = list(_CLOCK_RE.finditer(text))
    days = list(_DAY_RE.finditer(text))
    described = [
        d for d in days
        if d["weekday"] and not d["next"] and d.start() > 0
        and (d[0] == d["weekday"] or "the " in d[0]) and _AFTER_WEEKDAY_RE.match(text[d.end():])
    ]
    days = [d for d in days if d not in described]
    if described and clocks and not days:
        return unclear
    if len(relatives) > 1 or len(clocks) > 1 or len(days) > 1 or (relatives and days):
        return unclear
    spans = [m.span() for m in relatives + clocks + days]
    if (spans or re.search(r"\b(?:quarter|half) (?:past|to) \d", text)) and (
        _SHIFTED_RE.search(text) or any(_SHIFTED_BEFORE_RE.search(text[:start]) for start, _ in spans)
        or any(
            _MORE_TIME_RE.match(text[m.end():]) and not any(text[m.end():start] == " " for start, _ in spans)
            for m in relatives + clocks
        )
    ):
        return unclear

    day = None
    if days:
        day = _find_day(days[0], now)
        if day is None:
            return unclear
    if relatives:
        seconds, whole_days = 0.0, True
        for number, half_before, unit, half_after in _DURATION_RE.findall(relatives[0][0]):
            size = _SECONDS[unit[0]]
            amount = 0.5 if number.startswith("half") else 1.0 if number in ("a", "an") else float(number)
            seconds += (amount + (0.5 if half_before or half_after else 0)) * size
            whole_days = whole_days and size >= 86400
        moment = now + timedelta(seconds=seconds)
        if not clocks:
            return When("ok", moment, _cut(text, spans))
        if not whole_days:
            return unclear
        day = moment

    part_match = _PART_RE.search(text)
    part = part_match["part"] if part_match else "night" if "tonight" in text.split() else None
    if part_match and day is None and part_match[0].startswith("this"):
        day = now
    if not clocks:
        return When("day", day, _cut(text, spans)) if day else When("none", None, text)

    clock = clocks[0]
    # 'between 4 and 5 pm' and '5 pm to 6': only one end was read as a time.
    if re.search(r"\d\s*(?:-|to|or|and)\s*$|\bbetween\s*$", text[: clock.start()]) or re.match(
        r"\s*(?:-|to|or)\s*\d", text[clock.end():]
    ):
        return unclear
    if clock["named"]:
        if clock["named"] == "midnight" and day is not None:
            return unclear  # the start or the end of that day
        hour, minute = (0 if clock["named"] == "midnight" else 12), 0
    else:
        index = next(i for i in range(1, 6) if clock[f"hour{i}"])
        written = clock[f"hour{index}"]
        number, minute = int(written), int(clock[f"minute{index}"] or 0)
        meridiem = clock["meridiem"]
        if number > 23 or minute > 59 or (meridiem and not 1 <= number <= 12) or (meridiem, part) == ("pm", "morning"):
            return unclear
        converted = _hour_24(number, meridiem, part, written)
        if converted is None:
            end = clock.end(f"minute{index}") if clock[f"minute{index}"] else clock.end(f"hour{index}")
            retry = f"{text[:end]} {{answer}}{text[end:]}"
            return When("meridiem", None, _cut(text, spans), retry=retry)
        hour = converted
    if part_match:
        spans.append(part_match.span())

    moment = (day or now).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if moment <= now:
        if day is not None:
            return When("unclear", None, _cut(text, spans), PASSED)
        moment += timedelta(days=1)
    return When("ok", moment, _cut(text, spans))


# ---------------------------------------------------------------------------
# Amounts
# ---------------------------------------------------------------------------
_NOT_MONEY_RE = re.compile(
    r"\b\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)\b|\b\d{1,2}:\d{2}\b|\b\d{4}-\d{1,2}-\d{1,2}\b"
    rf"|\b\d{{1,2}}\s+{_MONTH}\b|\b{_MONTH}\s+\d{{1,2}}\b|\b\d+(?:st|nd|rd|th)\b"
    r"|\b\d+(?:\.\d+)?\s*(?:%|(?:percent|kgs?|grams?|km|lit(?:re|er)s?|"
    r"sec(?:ond)?s?|min(?:ute)?s?|h(?:ou)?rs?|days?|weeks?|months?|years?)\b)"
)
_CURRENCY = r"(?:rupees?|rs|inr|bucks?|dollars?|\$|\u20b9)"
_AFTER_AMOUNT = "for|on|and|to|in|at|or|from|with|by|via|using|as|yesterday|today|tomorrow|last|this|only|rent|salary|bill|fees?"
_NUMBER_RE = re.compile(r"(?<![\w.,])-?\d[\d,]*(?:\.\d+)?(?!\w)")
_GROUPED_RE = re.compile(r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)(?:\.\d{1,2})?")

# Words that change an amount: 'hundred and 20', 'half 100000', '100 rupees each', '3 times 100'.
_CHANGES_AMOUNT_RE = re.compile(
    r"\b(?:hundreds?|thousands?|lakhs?|crores?|millions?|half|quarter|minus|negative|each|times|per|twice|double|dozen|"
    r"paise|paisa|cents?)\b|\d\s*[x*]\s*\d"
)
# Without a currency, only a number after one of these is an amount: not the 15 in 'an iphone 15'.
_BEFORE_AMOUNT_RE = re.compile(
    r"(?:^|\b(?:spent|spend|paid|pay|add|log|record|put|costs?|expenses?|income|salary|spending|kharcha|selavu|earned|received|"
    r"for|of|about|around|only|just|exactly|nearly|almost|me|us|an?|was|is|"
    r"food|groceries|lunch|dinner|breakfast|snacks|tea|coffee|milk|rent|bill|petrol|fuel|taxi|cab|uber|bus|shopping|medicine))\s*$"
)

AMOUNT_MISSING = "What was the amount? Please say it again with the amount, for example 'spent 150 rupees on food'."
AMOUNT_UNCLEAR = (
    "I'm not sure about the amount, so I saved nothing. "
    "Please say it again with one amount, for example 'spent 150 rupees on food'."
)


def _is_counting(after: str) -> bool:
    """True for the 2 in '2 coffees', False for the 200 in '200 for food'."""
    return bool(re.match(rf"\s+(?!(?:{_AFTER_AMOUNT})\b)[a-z]", after))


def _spaced(text: str) -> str:
    """Remove times, dates and quantities, and separate numbers from currency signs."""
    t = _NOT_MONEY_RE.sub(" ", text)
    t = re.sub(rf"({_CURRENCY})(?=-?\d)", r"\1 ", t)
    return re.sub(rf"(?<=\d)(?:/-)?(?={_CURRENCY})|(?<=\d)/-", " ", t)


def mentions_money(text: str) -> bool:
    """True when a number can be an amount: 'i bought 3 books' has none."""
    t = _spaced(text)
    if re.search(r"\b(?:hundred|thousand|lakh|crore)s?\b", t):
        return True
    return any(
        re.match(rf"\s*{_CURRENCY}(?!\w)", t[n.end():]) or re.search(rf"(?<!\w){_CURRENCY}\s*$", t[: n.start()])
        or not _is_counting(t[n.end():])
        for n in _NUMBER_RE.finditer(t)
    )


def parse_amount(text: str) -> Tuple[Optional[float], str]:
    """Return (amount, ''), or (None, what to tell the user)."""
    t = _spaced(text)
    numbers = list(_NUMBER_RE.finditer(t))
    if _CHANGES_AMOUNT_RE.search(t):
        return None, AMOUNT_UNCLEAR
    if not numbers:
        return None, AMOUNT_MISSING

    marked, others = [], []
    for number in numbers:
        before, after = t[: number.start()], t[number.end():]
        if re.search(rf"(?<!\w){_CURRENCY}\s*$", before) or re.match(rf"\s*{_CURRENCY}(?!\w)", after):
            marked.append(number[0])
        else:
            others.append((number[0], before, after))
    # Next to a marked amount, '2 coffees' only counts things, but '200 for food' may be a second amount.
    amounts = marked + [value for value, _, after in others if not (marked and _is_counting(after))]
    if not marked and any(not _BEFORE_AMOUNT_RE.search(before) for _, before, _ in others):
        return None, AMOUNT_UNCLEAR
    if len(amounts) != 1 or not _GROUPED_RE.fullmatch(amounts[0]):
        return None, AMOUNT_UNCLEAR
    return float(amounts[0].replace(",", "")), ""


# ---------------------------------------------------------------------------
# Answers to MILO's questions
# ---------------------------------------------------------------------------
def meridiem_answer(text: str, retry: str) -> Optional[str]:
    """Return 'am' or 'pm' only when the whole answer says so ('i am busy' does not)."""
    answer = normalize(strip_lead(text))
    found = re.fullmatch(r"(?:it'?s |it is )?(?:in the |at )?(?:(\d{1,2}(?::\d{2})?) ?)?([ap])\.?\s?m\.?", answer)
    if found:
        return f"{found[2]}m" if not found[1] or f"{found[1]} {{answer}}" in retry else None
    part = re.fullmatch(r"(?:in the )?(morning|afternoon|evening)", answer)
    return None if not part else "am" if part[1] == "morning" else "pm"


def time_answer(text: str, now: datetime) -> Optional[str]:
    """Return the answer when it is only a time, so that a new command is not read as one."""
    answer = words_to_digits(normalize(strip_lead(text)))
    if re.fullmatch(r"\d{1,2}(?::\d{2})?", answer):
        answer = f"at {answer}"
    when = parse_when(answer, now)
    left_over = re.sub(r"\b(?:in the |this )?(?:morning|afternoon|evening|night)\b|\b(?:at|on|by|for|please)\b", "", when.rest)
    return answer if when.status != "none" and not left_over.strip() else None
