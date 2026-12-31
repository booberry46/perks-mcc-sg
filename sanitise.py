"""Sanitise a credit-card statement before it reaches an LLM: redact identity,
shift customer dates, keep money values exact.

You run this yourself, before prompting:

    ./san.sh CUSTOMER_A data/customers/CUSTOMER_A/raw/statement.pdf

The one rule: **identity is redacted, money values are exact, dates are
shifted.** Every amount, merchant description and rate is left untouched,
because the reasoning *is* the arithmetic. Your name, card numbers, account
numbers, NRICs, addresses, emails and phone numbers become stable tokens
(CUSTOMER_A, PERSON_A, CARD_A) so the same entity is the same token in every
document for every customer.

Stable means across runs and across customers: the token map lives in
`data/raw/mapping.json` and is only ever appended to.

Dates are never kept. Each customer gets one random `date_offset_days`, minted
on first use into `data/customers/<TOKEN>/raw/offset.json` and applied to every
date in every document of that customer — including dates in the filename.
Intervals, statement periods and ordering survive; absolute dates never leave
`raw/`. The offset itself never appears in the sanitised tree. A date-shaped
string the shifter did not consume (a two-digit year, an unreadable form) is
unclassified and fails closed.

DOB is identity, not a date: a date on a "DOB" label becomes a stable token
rather than a shifted date.

Exit status:

    0  everything sensitive was classified; output is in customers/<TOKEN>/sanitised/
    1  something looked sensitive and could not be classified. Nothing is
       trusted; the candidate lands in <name>.REVIEW.md for you to look at.
    2  bad usage, or nothing readable came out of the file.

PDFs are read with pypdf. Extraction is lossy: a scanned page yields no text at
all, and "no text" would otherwise look exactly like "nothing sensitive here".
So pages that come back empty are counted and reported, and a file that yields
nothing is refused rather than declared clean.

Status 1 is the whole point. The risk this tool exists for is the sensitive
string nobody wrote a rule for, so an unrecognised value fails closed rather
than passing quietly.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CUSTOMERS = DATA / "customers"
# Global, gitignored: the token map and your identity list.
DATA_RAW = DATA / "raw"
MAPPING = DATA_RAW / "mapping.json"
IDENTITIES = DATA_RAW / "identities.local.txt"

PREFIX = {
    "customer": "CUSTOMER",
    "person": "PERSON",
    "card": "CARD",
    "account": "ACCT",
    "ref": "REF",
    "nric": "NRIC",
    "phone": "PHONE",
    "email": "EMAIL",
    "address": "ADDR",
}

# Patterns that are always sensitive and always the same shape. Anything that
# needs judgement (a name, a hospital) comes from the identity list instead.
#
# No boundary anchors on the NRIC, for the reason identity_pattern gives: pypdf
# glues adjacent fields together with no separator, so an NRIC ran straight into
# the neighbouring field, the trailing \b refused, and it walked into a file the
# run reported clean.
#
# Email and phone keep their \b. Both are shapes that occur *inside* longer runs
# — a phone number is eight digits, and eight digits sit inside a reference
# number — so a boundary is load-bearing there.
RULES = [
    ("nric", re.compile(r"[STFGM]\d{7}[A-Z]")),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("phone", re.compile(
        r"(?:\+?65[\s-]?)?\b[89]\d{3}[\s-]?\d{4}\b|\+\d{1,3}[\s-]?\d{7,12}\b"
        # US number printed without the "+", e.g. "DeepSeek 18811630207 HK".
        r"|\b1[2-9]\d{9}\b"
    )),
    # Card number: 13-19 digits, optionally grouped (e.g. 4111 2222 3333 4444).
    ("card", re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")),
    # Masked PAN: optional leading digits, mask characters, trailing 4 digits.
    ("card", re.compile(r"(?<!\w)\d{0,6}[ -]?[*\u2022xX][*\u2022xX -]*\d{4}(?!\w)")),
    # Transit trip reference printed after BUS/MRT: "BUS/MRT 965203911 SINGAPORE SG".
    ("ref", re.compile(r"(?<=BUS/MRT )\d{9}(?!\d)")),
    # UOB statement transaction reference: "Ref No. : <20+ digits>". A statement
    # reference, not identity, tokenised like the trip reference above.
    ("ref", re.compile(r"(?<=Ref No\. : )\d{10,30}(?!\d)")),
]

# Below this many alphanumeric characters, an identity entry is anchored at both
# ends. See identity_pattern: a short entry matched as a substring is a
# substring bomb, and one was. Four is a judgement, not a derived number.
SHORT_VALUE = 4

# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_MONTH_INDEX = {name[:3].lower(): index + 1 for index, name in enumerate(_MONTH_NAMES)}
_MONTH = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?"
)

# The date shapes a Singapore lab report prints. Numeric dates are day-first:
# DD/MM/YYYY is the local convention, not a guess.
#
# _YMD_NUM covers ISO too (YYYY-MM-DD is the 2-digit case of it) and keeps the
# document's zero-padding, so the two shapes cannot double-shift each other.
# Separators between a day and a month name stay on one line: a shift must
# never swallow a newline.
_YMD_NUM = re.compile(
    r"(?<!\d)(?P<y>\d{4})(?P<sep>[/.\-])(?P<m>\d{1,2})(?P=sep)(?P<d>\d{1,2})(?!\d)"
)
_DMY_NUM = re.compile(
    r"(?<!\d)(?P<d>\d{1,2})(?P<sep>[/.\-])(?P<m>\d{1,2})(?P=sep)(?P<y>\d{4}|\d{2})(?!\d)"
)
# Month-name dates, one pass so branches cannot re-shift each other's output:
#   day month year   12 DEC 26 / 12 December 2026   (2- or 4-digit year)
#   month day year   December 26, 2026              (4-digit year only)
#   month year       Nov 2026 / DEC 26              (not "Dec 26, 2026")
# Statements print "DD MMM YY" and month-year labels; two-digit years are 20YY.
_ALPHA_DATE = re.compile(
    r"(?<!\w)(?:"
    r"(?P<d>\d{1,2})(?P<s1>[ \t\-/.]*)(?P<mon>" + _MONTH + r")"
    r"(?P<s2>[ \t\-/.,]*)(?P<y>(?:\d{4}|\d{2}))(?!\d)"
    r"(?!\s*(?:" + _MONTH + r")\b)"
    r"|"
    r"(?P<mon_md>" + _MONTH + r")(?P<s3>[ \t\-/.]*)(?P<d_md>\d{1,2})"
    r"(?P<s4>[ \t\-/.,]*)(?P<y_md>\d{4})(?!\d)"
    r"|"
    r"(?P<mon_my>" + _MONTH + r")(?P<s5>[ \t\-/.,]+)(?P<y_my>\d{4})"
    r"(?!\d)(?!\s*[,/-]\s*\d)"
    r"|"
    # Two-digit month-year ("DEC 26") is ambiguous with a day after a month
    # ("30 Oct 31 Oct" prints the next date's day there): only read it when no
    # day number sits just before the month.
    r"(?<!\d[ \t])(?<!\d\d[ \t])(?P<mon_my2>" + _MONTH + r")(?P<s6>[ \t\-/.,]+)(?P<y_my2>\d{2})"
    r"(?!\d)(?!\s*[,/-]\s*\d)"
    r")",
    re.IGNORECASE,
)
_DATE_PATTERNS = (_YMD_NUM, _DMY_NUM, _ALPHA_DATE)

# Transaction rows print DD/MM with no year ("09/11"). Shifted using the
# document's first full date as anchor: a month later than the anchor's month
# belongs to the previous year (a Jan statement lists Dec dates).
_SHORT_DMY = re.compile(r"(?<![\d/])(?P<d>\d{1,2})/(?P<m>\d{1,2})(?![\d/])")

# Same trick for day-month names with no year ("22 Jun", "30 April"), which
# statements print in the transaction-date column. Not part of any number and
# not followed by a year or another digit (that would be a full date, or two
# dates side by side).
_SHORT_ALPHA = re.compile(
    r"(?<![\w\d.])(?P<d>\d{1,2})(?P<s1>[ \t\-/.]*)(?P<mon>" + _MONTH + r")(?!\w)\.?"
    # Block a following year ("2026", "26") or the next date's day ("05 Jun 07 Jun").
    # A following money amount ("164.00", "124,000.00") or other number
    # ("00000", 5+ digits) is not a year: allow the shift.
    r"(?![ \t\-/.,]*(?:\d{4}(?!\d)(?!\.\d)(?!,\d{3})|\d{2}(?!\d)(?!\.\d)(?!,\d{3})(?!\s+(?:" + _MONTH + r")\b)))",
    re.IGNORECASE,
)


def _find_anchor(text: str) -> tuple[int, int] | None:
    """(year, month) of the first full date in the document."""
    for pattern in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            date = _match_date(match)
            if date is not None:
                return date.year, date.month
    return None


def _short_date(
    year: int, month: int, day: int, anchor: tuple[int, int]
) -> _dt.date | None:
    """Year for a day-month printed without one: the year that puts it
    nearest the anchor month.

    "A month after the anchor means last year" breaks when the anchor is a
    cycle start rather than the statement date: a Dec date on a 18 Nov - 18 Dec
    cycle got year-1, and shifting that across 29 Feb 2028 printed "29 Feb",
    a date the shifted year (2029) does not have.
    """
    ref = _dt.date(anchor[0], anchor[1], 15)
    best = None
    for y in (year, year - 1):
        try:
            cand = _dt.date(y, month, day)
        except ValueError:
            continue
        if best is None or abs((cand - ref).days) < abs((best - ref).days):
            best = cand
    return best


def _short_dmy_sub(match: re.Match[str], offset_days: int, anchor: tuple[int, int]) -> str:
    d, m = int(match["d"]), int(match["m"])
    date = _short_date(anchor[0], m, d, anchor)
    if date is None:
        return match.group(0)
    new = date + _dt.timedelta(days=offset_days)
    day = f"{new.day:02d}" if len(match["d"]) == 2 else str(new.day)
    month = f"{new.month:02d}" if len(match["m"]) == 2 else str(new.month)
    return f"{day}/{month}"


def _short_alpha_date(match: re.Match[str], anchor: tuple[int, int]) -> _dt.date | None:
    return _short_date(anchor[0], _month_number(match["mon"]), int(match["d"]), anchor)


def _short_alpha_sub(match: re.Match[str], offset_days: int, anchor: tuple[int, int]) -> str:
    date = _short_alpha_date(match, anchor)
    if date is None:
        return match.group(0)
    new = date + _dt.timedelta(days=offset_days)
    d, mon, sep = match["d"], match["mon"], match["s1"]
    day = f"{new.day:02d}" if len(d) == 2 else str(new.day)
    month = _format_month(mon, new.month)
    return f"{day}{sep}{month}"

# A date on a DOB label is identity, not a date to shift.
_DOB_LABEL = re.compile(
    r"(?i)(?<!\w)(?:date\s+of\s+birth|birth\s*date|birthdate|d\.?\s*o\.?\s*b\.?)"
    r"(?!\w)\s*[:：]?\s*"
)

# Date-shaped strings (a two-digit year, a month-day with no year, an
# impossible date the shifter refused to move) that the shifter does NOT
# consume. Checked against the pre-shift text: a shifted date still looks like
# a date, so shape alone cannot tell the two apart — what matters is whether
# the shifter claimed that span.
_DATE_RESIDUE = (
    re.compile(r"(?<!\d)\d{1,2}(?P<sep>[/.\-])\d{1,2}(?P=sep)\d{2,4}(?!\d)"),
    re.compile(r"(?<!\d)\d{4}(?P<sep>[/\-])\d{1,2}(?P=sep)\d{1,2}(?!\d)"),
    re.compile(
        r"(?i)(?<!\w)\d{1,2}[ \t\-/.]*(?:" + _MONTH + r")(?!\w)\.?[ \t\-/.,]*\d{2,4}(?!\d)"
    ),
    re.compile(
        r"(?i)(?<!\w)(?:" + _MONTH + r")(?!\w)\.?[ \t\-/.,]*\d{1,2}(?:st|nd|rd|th)?,?[ \t\-/.,]*\d{2,4}(?!\d)"
    ),
    re.compile(
        r"(?i)(?<!\w)(?:" + _MONTH + r")(?!\w)\.?[ \t\-/.,]+\d{4}(?!\d)"
    ),
    re.compile(
        r"(?i)(?<!\w)\d{1,2}[ \t\-/.]*(?:" + _MONTH + r")(?!\w)\.?(?![ \t\-/.,]*\d)"
    ),
    re.compile(
        r"(?i)(?<!\w)(?:" + _MONTH + r")(?!\w)\.?[ \t\-/.,]+\d{1,2}(?![ \t\-/.,]*\d)"
    ),
)

# A run of 9+ digits that no rule claimed: a reference, accession or account
# number, most likely. Deliberately not guessed at.
UNCLASSIFIED_DIGITS = re.compile(r"(?<!\$)\b\d{9,}\b")

# How far the per-patient offset may move a date. Wide enough that no absolute
# date survives, narrow enough that the shifted dates stay one plausible
# lifetime apart.
MIN_OFFSET_DAYS = 60
MAX_OFFSET_DAYS = 900
OFFSET_FILE = "offset.json"


def _shifted(year, month, day, offset_days: int) -> _dt.date | None:
    try:
        return _dt.date(int(year), int(month), int(day)) + _dt.timedelta(days=offset_days)
    except ValueError:
        return None


def _month_number(token: str) -> int:
    return _MONTH_INDEX[token[:3].lower()]


def _format_month(original: str, month: int) -> str:
    """Keep the document's month style: 3-letter stays short, case stays."""
    full = _MONTH_NAMES[month - 1]
    name = full[:3] if len(original) == 3 else full
    if original.isupper():
        return name.upper()
    if original.islower():
        return name.lower()
    return name


def _ymd_num_sub(match: re.Match[str], offset_days: int) -> str:
    new = _shifted(match["y"], match["m"], match["d"], offset_days)
    if new is None:
        return match.group(0)
    sep = match["sep"]
    month = f"{new.month:02d}" if len(match["m"]) == 2 else str(new.month)
    day = f"{new.day:02d}" if len(match["d"]) == 2 else str(new.day)
    return f"{new.year:04d}{sep}{month}{sep}{day}"


def _dmy_num_sub(match: re.Match[str], offset_days: int) -> str:
    new = _shifted(_year_number(match["y"]), match["m"], match["d"], offset_days)
    if new is None:
        return match.group(0)
    sep = match["sep"]
    day = f"{new.day:02d}" if len(match["d"]) == 2 else str(new.day)
    month = f"{new.month:02d}" if len(match["m"]) == 2 else str(new.month)
    return f"{day}{sep}{month}{sep}{_format_year(match['y'], new.year)}"


def _year_number(year: str) -> int:
    """Two-digit statement years are 20YY; four-digit years are themselves."""
    return int(year) if len(year) == 4 else 2000 + int(year)


def _format_year(original: str, year: int) -> str:
    return f"{year:04d}" if len(original) == 4 else f"{year % 100:02d}"


def _alpha_sub(match: re.Match[str], offset_days: int) -> str:
    if match["d"] is not None:            # day month year
        d, mon, y, s1, s2 = match["d"], match["mon"], match["y"], match["s1"], match["s2"]
        day_first = True
    elif match["d_md"] is not None:       # month day year
        d, mon, y, s1, s2 = match["d_md"], match["mon_md"], match["y_md"], match["s3"], match["s4"]
        day_first = False
    else:                                 # month year: shift from the 1st
        if match["mon_my"] is not None:
            mon_my, y_my, s_my = match["mon_my"], match["y_my"], match["s5"]
        else:
            mon_my, y_my, s_my = match["mon_my2"], match["y_my2"], match["s6"]
        new = _shifted(_year_number(y_my), _month_number(mon_my), 1, offset_days)
        if new is None:
            return match.group(0)
        month = _format_month(mon_my, new.month)
        return f"{month}{s_my}{_format_year(y_my, new.year)}"
    new = _shifted(_year_number(y), _month_number(mon), d, offset_days)
    if new is None:
        return match.group(0)
    day = f"{new.day:02d}" if len(d) == 2 else str(new.day)
    month = _format_month(mon, new.month)
    year = _format_year(y, new.year)
    return f"{day}{s1}{month}{s2}{year}" if day_first else f"{month}{s1}{day}{s2}{year}"


def shift_dates(
    text: str, offset_days: int, anchor: tuple[int, int] | None = None
) -> str:
    """Move every recognised date by `offset_days`, keeping its shape."""
    if not offset_days:
        return text
    text = _YMD_NUM.sub(lambda m: _ymd_num_sub(m, offset_days), text)
    text = _DMY_NUM.sub(lambda m: _dmy_num_sub(m, offset_days), text)
    text = _ALPHA_DATE.sub(lambda m: _alpha_sub(m, offset_days), text)
    if anchor is not None:
        text = _SHORT_DMY.sub(lambda m: _short_dmy_sub(m, offset_days, anchor), text)
        text = _SHORT_ALPHA.sub(lambda m: _short_alpha_sub(m, offset_days, anchor), text)
    return text


def _match_date(match: re.Match[str]) -> _dt.date | None:
    """The calendar date a shifter pattern matched, or None if impossible."""
    g = match.groupdict()
    if g.get("m"):
        return _shifted(_year_number(g["y"]), g["m"], g["d"], 0)
    if g.get("y"):
        return _shifted(_year_number(g["y"]), _month_number(g["mon"]), g["d"], 0)
    if g.get("y_md"):
        return _shifted(g["y_md"], _month_number(g["mon_md"]), g["d_md"], 0)
    if g.get("y_my") or g.get("y_my2"):
        y_my = g.get("y_my") or g.get("y_my2")
        mon_my = g.get("mon_my") or g.get("mon_my2")
        return _shifted(_year_number(y_my), _month_number(mon_my), 1, 0)
    return None


def find_residue(text: str) -> list[str]:
    """Date-shaped strings the shifter will not consume.

    Run before shifting: any span the shifter claims is excluded, so dates
    about to be shifted are not reported and dates that would survive are.
    """
    consumed = [False] * len(text)
    for pattern in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            if _match_date(match) is not None:
                for index in range(match.start(), match.end()):
                    consumed[index] = True
    anchor = _find_anchor(text)
    if anchor is not None:
        for match in _SHORT_ALPHA.finditer(text):
            if _short_alpha_date(match, anchor) is not None:
                for index in range(match.start(), match.end()):
                    consumed[index] = True
    out: list[str] = []
    blanked = "".join(" " if used else char for char, used in zip(text, consumed))
    for pattern in _DATE_RESIDUE:
        for match in pattern.finditer(blanked):
            out.append(text[match.start():match.end()])
    return out


def tokenise_dobs(
    text: str,
    mapping: dict[str, dict[str, str]],
    report: dict[str, list[str]] | None = None,
) -> str:
    """Replace a date on a DOB label with a stable token, not a shifted date."""
    out: list[str] = []
    pos = 0
    for label in _DOB_LABEL.finditer(text):
        if label.start() < pos:
            continue
        start = label.end()
        best = None
        for pattern in _DATE_PATTERNS:
            match = pattern.match(text, start)
            if match and (best is None or match.end() > best.end()):
                best = match
        if best is None:
            continue
        raw = best.group(0)
        if report is not None:
            report.setdefault("dob", []).append(raw)
        out.append(text[pos:best.start()])
        out.append(token_for(mapping, "dob", raw))
        pos = best.end()
    out.append(text[pos:])
    return "".join(out)


def load_or_create_offset(raw_dir: Path) -> int:
    """One random offset per patient, minted once into raw/, never moved.

    It is stored with the un-sanitised originals because anyone holding the
    offset holds the real dates.
    """
    path = Path(raw_dir) / OFFSET_FILE
    if path.exists():
        return int(json.loads(path.read_text(encoding="utf-8"))["date_offset_days"])
    days = MIN_OFFSET_DAYS + secrets.randbelow(MAX_OFFSET_DAYS - MIN_OFFSET_DAYS + 1)
    offset = -days if secrets.randbelow(2) else days
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"date_offset_days": offset}) + "\n", encoding="utf-8")
    return offset


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------


def load_identities(path: Path) -> dict[str, list[str]]:
    """Read `category: value` lines. Longest first, so 'Alex Example' beats 'Alex'."""
    out: dict[str, list[str]] = {}
    if not Path(path).exists():
        return out
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        category, _, value = line.partition(":")
        value = value.strip()
        if value:
            out.setdefault(category.strip().lower(), []).append(value)
    for values in out.values():
        values.sort(key=len, reverse=True)
    return out


def load_mapping(path: Path) -> dict[str, dict[str, str]]:
    """The durable token map. Read it, never rebuild it."""
    path = Path(path)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_mapping(mapping: dict[str, dict[str, str]], path: Path | None = None) -> None:
    path = Path(path) if path else MAPPING
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(mapping, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def token_for(mapping: dict[str, dict[str, str]], category: str, value: str) -> str:
    """Get or mint a token. Matching is case-insensitive; the original case is kept."""
    bucket = mapping.setdefault(category, {})
    for existing, token in bucket.items():
        if existing.lower() == value.lower():
            return token
    prefix = PREFIX.get(category, category.upper())
    index = len(bucket)
    token = f"{prefix}_{chr(ord('A') + index)}" if index < 26 else f"{prefix}_{index + 1}"
    bucket[value] = token
    return token


def mask(value: str) -> str:
    """First character only. Enough to recognise a value, not enough to leak it."""
    def mask_word(word: str) -> str:
        return word[0] + "*" * (len(word) - 1) if word else ""

    return " ".join(mask_word(w) for w in value.split())


def find_unclassified(text: str, residue: list[str] = ()) -> list[str]:
    """Digit runs no rule claimed, plus date residue from before the shift."""
    return [m.group(0) for m in UNCLASSIFIED_DIGITS.finditer(text)] + list(residue)


def _masked(text: str, values) -> str:
    text = UNCLASSIFIED_DIGITS.sub(lambda match: mask(match.group(0)), text)
    for value in sorted(set(values), key=len, reverse=True):
        text = text.replace(value, mask(value))
    return text


def mask_unclassified(text: str, values=()) -> str:
    """The cleaned text with every value nobody could classify masked out.

    The review file exists so a failed run can be read back — and it must not
    carry the very values no rule redacted.
    """
    return _masked(text, values)


def identity_pattern(value: str) -> re.Pattern[str]:
    """The one definition of how an identity value is matched.

    **No boundaries, in either direction** for long values: pypdf glues fields
    together with no separator, and a name starting or ending with punctuation
    defeats \\b. Dropping the guards costs an over-redaction, which is the safe
    direction.

    Whitespace between words matches any whitespace, so a long name the
    extractor wrapped across two lines is still found. Inside separators are
    freed (`Pte. Ltd.` matches `PTE LTD`); whatever the value starts with stays
    required.

    **A short value is anchored at both ends**, because a value too short to be
    distinctive matched as a substring eats the inside of ordinary words.
    """
    words = re.findall(r"[^\W_]+", value)
    lead = re.match(r"^\W*", value).group(0)
    body = r"[\s\W_]+".join(re.escape(word) for word in words)
    pattern = re.escape(lead) + body
    if sum(len(word) for word in words) < SHORT_VALUE:
        pattern = r"(?<!\w)" + pattern + r"(?!\w)"
    return re.compile(pattern, re.IGNORECASE)


def unmatched_identities(
    text: str, identities: dict[str, list[str]]
) -> list[tuple[str, str]]:
    """Entries that match nothing in `text` — reported so they are not invisible."""
    return [
        (category, value)
        for category in sorted(identities)
        for value in identities[category]
        if not identity_pattern(value).search(text)
    ]


def substitute(
    text: str,
    mapping: dict[str, dict[str, str]],
    identities: dict[str, list[str]],
    report: dict[str, list[str]] | None = None,
) -> str:
    """Replace every known identity and every pattern match. Append hits to `report`."""
    for category in sorted(identities):
        for value in identities[category]:
            pattern = identity_pattern(value)
            hits = pattern.findall(text)
            if hits and report is not None:
                report.setdefault(category, []).extend(hits)
            text = pattern.sub(token_for(mapping, category, value), text)

    for category, rule in RULES:
        def replace(match: re.Match[str], category: str = category) -> str:
            if report is not None:
                report.setdefault(category, []).append(match.group(0))
            return token_for(mapping, category, match.group(0))

        text = rule.sub(replace, text)

    return text


def sanitise(
    text: str,
    mapping: dict[str, dict[str, str]],
    identities: dict[str, list[str]],
    offset_days: int,
) -> tuple[str, dict[str, list[str]], list[str]]:
    """Return (cleaned, report, unclassified)."""
    report: dict[str, list[str]] = {}
    cleaned = substitute(text, mapping, identities, report)
    cleaned = tokenise_dobs(cleaned, mapping, report)
    residue = find_residue(cleaned)
    anchor = _find_anchor(cleaned)
    cleaned = shift_dates(cleaned, offset_days, anchor)
    return cleaned, report, find_unclassified(cleaned, residue)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def masked_excerpt(line: str, values=(), limit: int = 72) -> str:
    """A line from the cleaned text, with unclassified values masked."""
    collapsed = " ".join(_masked(line, values).split())
    return collapsed[:limit] + ("…" if len(collapsed) > limit else "")


def unclassified_excerpts(text: str, values=()) -> list[tuple[int, str]]:
    """(1-based line number, masked excerpt) for each line holding an unclassified value."""
    return [
        (number, masked_excerpt(line, values))
        for number, line in enumerate(text.splitlines(), start=1)
        if UNCLASSIFIED_DIGITS.search(line) or any(value in line for value in values)
    ]


def unclassified_lines(text: str) -> list[int]:
    """Just the line numbers, for the one-line summary."""
    return [number for number, _ in unclassified_excerpts(text)]


def report_lines(
    stem: str,
    live: int,
    noun: str,
    unmatched: list[tuple[str, str]],
    report: dict[str, list[str]],
    unclassified: list[str],
    excerpts: list[tuple[int, str]],
) -> list[str]:
    """The whole run summary. Printed, and kept in patients/<TOKEN>/sanitised/_runs/."""
    out = [f"{stem}:  {live} live identity {noun}"]
    if unmatched:
        out.append(f"  {len(unmatched)} of {live} matched nothing in this document:")
        for category, value in unmatched[:8]:
            out.append(f"    {category:<12} {mask(value)}")
        if len(unmatched) > 8:
            out.append(f"    (+{len(unmatched) - 8} more)")
    if not report and not unclassified:
        out.append("  nothing detected — check this is the document you meant")
    for category in sorted(report):
        values = report[category]
        preview = ", ".join(mask(v) for v in values[:3])
        more = f" (+{len(values) - 3} more)" if len(values) > 3 else ""
        out.append(f"  {category:<12} {len(values):>4}  {preview}{more}")
    if unclassified:
        preview = ", ".join(mask(v) for v in unclassified[:3])
        where = f"   lines {', '.join(str(n) for n, _ in excerpts)}" if excerpts else ""
        out.append(f"  {'UNCLASSIFIED':<12} {len(unclassified):>4}  {preview}{where}")
        for number, excerpt in excerpts[:4]:
            out.append(f"    line {number}: {excerpt}")
    return out


def suggested_entries(unclassified: list[str]) -> list[str]:
    """`account:` lines that would clear these values.

    Printed to the terminal only, never written into the run report: the
    report is the copy that gets read back, so it stays masked.
    """
    return [f"account: {value}" for value in dict.fromkeys(unclassified)]


def write_report(directory: Path, stem: str, lines: list[str]) -> Path:
    """Keep the run summary beside the output, where it can be read back.

    It lives in a `_runs/` subdirectory so it is never mistaken for a sanitised
    document. Safe to read: identity values are tokens and unclassified ones are
    masked.
    """
    destination = directory / "_runs" / f"{stem}.report.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        "\n".join([f"# Sanitise run: {stem}", "", *lines, ""]), encoding="utf-8"
    )
    return destination


def extract_pdf_text(path: Path) -> tuple[str, int, int]:
    """Return (text, page_count, pages_that_yielded_nothing).

    Imported lazily, so the module and its tests work with pypdf absent and the
    dependency is visible only on the path that needs it. The extracted text is
    returned in memory and never written anywhere raw.
    """
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    chunks: list[str] = []
    blank = 0
    for page in reader.pages:
        page_text = page.extract_text() or ""
        if not page_text.strip():
            blank += 1
        chunks.append(page_text)
    return "\n".join(chunks), len(reader.pages), blank


def write_output(directory: Path, stem: str, suffix: str, text: str) -> Path:
    """Write `<stem><suffix>` and remove its counterpart.

    Exactly one of `<stem>.md` and `<stem>.REVIEW.md` exists per source, so a
    stale copy from an earlier run cannot sit there looking current.
    """
    destination = directory / f"{stem}{suffix}"
    counterpart = ".md" if suffix != ".md" else ".REVIEW.md"
    (directory / f"{stem}{counterpart}").unlink(missing_ok=True)
    destination.write_text(text, encoding="utf-8")
    return destination


# Index of last stems written per source. It lives in raw/ because it keys on
# the source path, and the source path carries the un-shifted filename — an
# absolute date must not appear anywhere in the sanitised tree.
SOURCES_INDEX = "_sources.json"


def retire_previous_stem(source: Path, stem: str, directory: Path, raw_dir: Path) -> None:
    """Retire the files an earlier run wrote for this source, if the stem moved."""
    index_path = Path(raw_dir) / SOURCES_INDEX
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        index = {}
    key = str(source.resolve())
    previous = index.get(key)
    if previous and previous != stem:
        for name in (f"{previous}.md", f"{previous}.REVIEW.md"):
            (directory / name).unlink(missing_ok=True)
        (directory / "_runs" / f"{previous}.report.md").unlink(missing_ok=True)
    if previous != stem:
        index[key] = stem
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(
            json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if len(args) < 2:
        print(
            "usage: ./san.sh CUSTOMER SOURCE\n"
            "  e.g. ./san.sh CUSTOMER_A data/customers/CUSTOMER_A/raw/statement.pdf",
            file=sys.stderr,
        )
        return 2

    customer, source = args[0], Path(args[1])
    customer_dir = CUSTOMERS / customer
    raw_dir = customer_dir / "raw"
    sanitised_dir = customer_dir / "sanitised"
    if not raw_dir.is_dir():
        print(f"no such customer folder: {customer_dir}", file=sys.stderr)
        return 2
    if not source.exists():
        print(f"no such file: {source}", file=sys.stderr)
        return 2

    if source.suffix.lower() == ".pdf":
        try:
            text, pages, blank = extract_pdf_text(source)
        except ImportError:
            print(
                "PDF support needs pypdf:\n"
                "  .venv/bin/pip install -r requirements.txt",
                file=sys.stderr,
            )
            return 2
        except Exception as error:  # encrypted, truncated, or not really a PDF
            print(f"could not read that PDF: {error}", file=sys.stderr)
            return 2
        if blank:
            print(
                f"note: {blank} of {pages} page(s) yielded no text — probably scans.\n"
                f"      Those pages were NOT sanitised. Read them yourself.",
                file=sys.stderr,
            )
    else:
        text = source.read_text(encoding="utf-8", errors="replace")

    if not text.strip():
        print(
            "refusing: nothing readable came out of that file, so a report of\n"
            "'nothing detected' would mean nothing at all. Check the file opens.",
            file=sys.stderr,
        )
        return 2

    mapping = load_mapping(MAPPING)
    identities = load_identities(IDENTITIES)
    if not identities:
        # Refuse, not warn. With no identity list the pattern rules still fire,
        # so the output looks sanitised — but every name, card number and account number
        # walked through untouched.
        print(
            f"refusing: {IDENTITIES} is missing, or holds no live entries.\n"
            f"          With no identity list, names, card numbers and account numbers pass\n"
            f"          through untouched and the output still looks sanitised.\n"
            f"          Lines starting with '#' are comments. Remove the '#' to\n"
            f"          activate one. See README.md, section Sanitisation contract.",
            file=sys.stderr,
        )
        return 2

    try:
        offset_days = load_or_create_offset(raw_dir)
    except (OSError, ValueError, KeyError) as error:
        print(f"could not read {raw_dir / OFFSET_FILE}: {error}", file=sys.stderr)
        return 2

    cleaned, report, unclassified = sanitise(text, mapping, identities, offset_days)

    # The filename carries dates and can carry a name just as the body can.
    stem, _, _ = sanitise(source.stem, mapping, identities, offset_days)
    retire_previous_stem(source, stem, sanitised_dir, raw_dir)

    live = sum(len(values) for values in identities.values())
    noun = "entry" if live == 1 else "entries"
    lines = report_lines(
        stem,
        live,
        noun,
        unmatched_identities(text, identities),
        report,
        unclassified,
        unclassified_excerpts(cleaned, unclassified),
    )
    for line in lines:
        print(line)
    write_report(sanitised_dir, stem, lines)
    if unclassified:
        print(f"\nadd to {IDENTITIES.name}, then re-run:")
        for line in suggested_entries(unclassified):
            print(f"  {line}")

    sanitised_dir.mkdir(parents=True, exist_ok=True)
    if unclassified:
        destination = write_output(
            sanitised_dir, stem, ".REVIEW.md", mask_unclassified(cleaned, unclassified)
        )
        save_mapping(mapping)
        print(
            f"\nNOT sanitised: {len(unclassified)} value(s) could not be classified.",
            file=sys.stderr,
        )
        print(
            f"Nothing here is trusted. Look at {destination},\n"
            f"add what belongs in {IDENTITIES.name}, and run it again.",
            file=sys.stderr,
        )
        return 1

    destination = write_output(sanitised_dir, stem, ".md", cleaned)
    save_mapping(mapping)
    try:  # tests point CUSTOMERS at a tmp dir, which is outside the repo
        shown = destination.relative_to(ROOT)
    except ValueError:
        shown = destination
    print(f"\nwrote {shown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
