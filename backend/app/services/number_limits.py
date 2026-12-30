"""Reads a number limit ("no more than 20 employees") out of a sentence. One vocabulary for every limit the search guard checks.

It claims a limit only when the wording is understood. For anything else it lists what could be meant, so the person can be asked."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

_THAN = r"\s+the?[na]n?"  # "than", and the common slip "then"
_BELOW = rf"(?:(?:less|fewer|smaller|lower){_THAN}|under|below|beneath|sub(?=[\s-]*\d)|<(?!\s*=))"
_ABOVE = rf"(?:(?:more|greater|bigger|larger|higher){_THAN}|over|above|exceeding|in\s+excess\s+of|>(?!\s*=))"
_AT_MOST = r"(?:up\s*to|at\s+(?:the\s+)?most|max(?:imum)?(?:\s+of)?|as\s+many\s+as|not\s+exceeding|<\s*=|=\s*<|≤)"
_AT_LEAST = r"(?:at\s+(?:the\s+)?least|min(?:imum)?(?:\s+of)?|>\s*=|=\s*>|≥)"
COMPARATOR = rf"(?<![\w])(?:(?:no|not)\s+(?:{_BELOW}|{_ABOVE})|{_AT_MOST}|{_AT_LEAST}|{_BELOW}|{_ABOVE})"
_SUFFIX_MAX = r"(?:(?:or|and)\s+(?:fewer|less|under|below|smaller)|max(?:imum)?|at\s+most|tops)\b"
_SUFFIX_MIN = r"(?:(?:or|and)\s+(?:more|over|above|up|upwards?|greater|bigger|larger|plus)\b|\+|plus\b|min(?:imum)?\b|at\s+least\b)"
SUFFIX = rf"(?:{_SUFFIX_MAX}|{_SUFFIX_MIN})(?!\s*(?:£|\d|of\b|the?[na]n?\b))"


def limit(words: str, n: int) -> Tuple[Optional[int], Optional[int]]:
    """(fewest, most) for a comparator or a suffix and its number: ("less than", 20) -> (None, 19)."""
    w = re.sub(r"\s+", " ", words.strip().lower())
    neg = re.match(r"(?:no|not) (?!exceeding)", w)
    w = w[neg.end():] if neg else w
    if re.fullmatch(_BELOW, w) or w == "sub" or w == "<":
        return (n, None) if neg else (None, n - 1)
    if re.fullmatch(_ABOVE, w):
        return (None, n) if neg else (n + 1, None)
    if re.fullmatch(_AT_MOST, w) or re.fullmatch(_SUFFIX_MAX, w):
        return None, n
    return n, None


@dataclass
class Reading:
    kind: str = "none"  # none: no staff count; bare: a number with no direction; limit: understood; unclear: a staff count that was not understood
    lo: Optional[int] = None
    hi: Optional[int] = None
    options: List[Tuple[Optional[int], Optional[int]]] = field(default_factory=list)  # what an unclear or bare count could mean


def words(lo: Optional[int], hi: Optional[int]) -> str:
    if lo is not None and hi is not None:
        return f"exactly {lo:,}" if lo == hi else f"{lo:,} to {hi:,}"
    return f"{lo:,} or more" if lo is not None else f"{hi:,} or fewer"


def answer(lo: Optional[int], hi: Optional[int]) -> str:
    """The button for one meaning. `answered` reads exactly this back."""
    return f"{words(lo, hi)} employees"


def answered(message: str) -> Optional[Tuple[Optional[int], Optional[int]]]:
    """The meaning the person picked: their sentence is sent again with the button's words after a comma."""
    for part in reversed(plain(message).split(",")):
        if m := re.fullmatch(r"\s*(?:(\d+) or more|(\d+) or fewer|exactly (\d+)|(\d+) to (\d+)) employees\s*", part):
            least, most, same, lo, hi = (int(g) if g else None for g in m.groups())
            return (same, same) if same is not None else (least if lo is None else lo, most if hi is None else hi)
    return None


def _either_side(lo: Optional[int], hi: Optional[int]) -> List[Tuple[Optional[int], Optional[int]]]:
    if lo is not None and hi is not None:
        return [(lo, hi), (hi + 1, None), (None, lo - 1)] if lo > 0 else [(lo, hi), (hi + 1, None)]
    return [(None, hi), (hi + 1, None)] if hi is not None else [(lo, None), (None, max(lo - 1, 0))]


_NOUN = r"(?:members\s+of\s+staff|team\s+members|staff|employe?es?|emplyees?|employess|people|workers|personnel|workforce|ftes?|headcount|head\s+count)\b"
_NUM = r"(?<![\w£$€/.])\d+(?![\w/%]|\.\d)"
_TOKENS = [
    ("range", rf"(?:(?:between|from)\s+)?{_NUM}\s*(?:to|-|–|—)\s*{_NUM}|between\s+{_NUM}\s+and\s+{_NUM}"),
    ("limit", rf"(?:{COMPARATOR})[\s-]*{_NUM}"),
    ("limit_noun", rf"(?:less|fewer|more)\s+{_NOUN}\s+the?[na]n?\s+{_NUM}"),
    ("exact", rf"(?:exactly|precisely)\s+{_NUM}"),
    ("num", _NUM),
    ("suffix", SUFFIX),
    ("noun", _NOUN),
    ("conn", rf"(?:but|and|or|&)(?!\w)|,(?=\s*(?:(?:but|and)\s+)?{COMPARATOR})"),
    ("fill", r"(?:full[\s-]*time|part[\s-]*time|permanent|paid|total|in\s+total|or\s+so|approx(?:imately)?|around|about|roughly|between|from|of|is|are|be|being|must|should|"
             r"counts?|size|numbers?|numbering|a|the)\b|[:=-]"),
    ("word", r"\w[\w']*"),
    ("stop", r"[^\s\w]"),
]
_SCAN = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in _TOKENS))
_NOT_THEIRS = re.compile(r"(?:\b(?:we|i)(?:\s+(?:only|currently|have|are|employ|got|a|team|of))+|\b(?:we|i)'ve(?:\s+got)?|\b(?:our|my)\s+(?:\w+\s+){0,2}(?:has|have|with|of|employs?))\s*$")
_A_QUANTITY = re.compile(r"\b(?:find|show|get|call|contact|email|list|give|add|want|need|top|first|next|me|us)\s*$")  # "call 20 people": how many to call
_NEGATED = re.compile(r"\b(?:not|no|never|without|exclude|excluding|except|remove|avoid|ignore|skip|omit|nothing|leave\s+out|leaving\s+out|other\s+than|apart\s+from)\b|n['’]t\b")
# A "not" that belongs to a place or a contact, not to the staff limit after it: "not in London with under 20 staff", "no website and under 20 staff".
_OTHER_NOT = re.compile(r"\b(?:not|except|excluding)\s+(?:based\s+|located\s+)?(?:in|from|near|around)\b.*?(?=\b(?:with|having|employing|and|but)\b|$)"
                        r"|\b(?:no|without)\s+(?:an?\s+|any\s+)?(?:websites?|e-?mails?|phones?)(?:\s+(?:address|numbers?))?\b")
_MAY_FOLLOW = re.compile(r"(?:in|at|near|around|based|from|within|across|with|or|that|who|which|for|located|please|only|per|each|there|here|total)$")


def _numbers(text: str) -> List[int]:
    return [int(n) for n in re.findall(r"\d+", text)]


_UNITS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 1)}
_TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_ONE_WORD = "|".join([*_TENS, *sorted(_UNITS, key=len, reverse=True)])
_BIG = r"(?:hundred|thousand)"
_SPELT = re.compile(rf"(?:(?<![£$€.\d])\d+(?=\s+{_BIG}\b)|\b(?:{_ONE_WORD}|an?(?=\s+{_BIG}))\b|\b{_BIG}\b)(?:(?:\s+|-)(?:{_BIG}|(?<=hundred\s)and\s+(?:{_ONE_WORD})|(?<=thousand\s)and\s+(?:{_ONE_WORD})|"
                    rf"(?<=ty[\s-])(?:{'|'.join(list(_UNITS)[:9])})|(?<=hundred\s)(?:{_ONE_WORD})|(?<=thousand\s)(?:{_ONE_WORD}))\b)*")


def _spelt(m: "re.Match[str]") -> str:
    total = part = 0
    for w in re.findall(r"[a-z]+|\d+", m.group(0)):
        if w == "hundred":
            part = (part or 1) * 100
        elif w == "thousand":
            total, part = total + (part or 1) * 1000, 0
        else:
            part += int(w) if w.isdigit() else _UNITS.get(w) or _TENS.get(w) or 0
    return str(total + part)


def plain(message: str) -> str:
    """Lower case, with "1,000" and "twenty five" as digits."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", str(message or "").lower().replace("’", "'"))
    return _SPELT.sub(_spelt, re.sub(r"(?<![\w£$€.])(\d+)k\b", r"\g<1>000", text))


def numbers_in(message: str) -> List[int]:
    return _numbers(plain(message))


def _read_run(run: List[Tuple[str, str]], after: Tuple[str, str]) -> Reading:
    """One unbroken stretch of numbers, limits and staff words."""
    kinds = [k for k, _ in run]
    if not any(k in ("noun", "limit_noun") for k in kinds):
        return Reading()
    last_noun = max(i for i, k in enumerate(kinds) if k in ("noun", "limit_noun"))
    if after[0] == "word" and not _MAY_FOLLOW.match(after[1]):  # "20 staff and over 5 directors": the last number counts something else
        tail = [i for i, k in enumerate(kinds) if i > last_noun and k in ("range", "limit", "exact", "num")]
        if tail:
            run = run[:tail[0]]
            if not any(k in ("range", "limit", "limit_noun", "exact", "num") for k, _ in run):
                return Reading()
    los: List[int] = []
    his: List[int] = []
    bare: List[int] = []
    for kind, text in run:
        nums = _numbers(text)
        if kind == "range":
            los.append(min(nums))
            his.append(max(nums))
        elif kind == "exact":
            los.append(nums[0])
            his.append(nums[0])
        elif kind in ("limit", "limit_noun"):
            words = re.sub(rf"\s+{_NOUN}", "", text) if kind == "limit_noun" else text
            lo, hi = limit(re.sub(r"[\s-]*\d+$", "", words), nums[0])
            los += [lo] if lo is not None else []
            his += [hi] if hi is not None else []
        elif kind == "num":
            bare.append(nums[0])
        elif kind == "suffix":
            if not bare:
                seen = [n for _, t in run for n in _numbers(t)]
                if not seen:
                    continue
                lo, hi = limit(text, seen[-1])
                if (lo is None or not his) and (hi is None or not los):  # "over 20+", "up to 20 max": the suffix repeats the limit
                    continue
                return Reading("unclear", options=[(los[0] if los else None, his[0] if his else None), (lo, hi)])
            lo, hi = limit(text, bare.pop())
            los += [lo] if lo is not None else []
            his += [hi] if hi is not None else []
    several = len(set(los)) > 1 or len(set(his)) > 1 or len(set(bare)) > 1 or bool(bare and (los or his))
    if several or (los and his and los[0] > his[0]):
        return Reading("unclear", options=[(None, h) for h in dict.fromkeys(his)] + [(n, None) for n in dict.fromkeys(los + bare)])
    if los or his:
        return Reading("limit", los[0] if los else None, his[0] if his else None)
    return Reading("bare", bare[0], None, [(bare[0], None), (None, bare[0]), (bare[0], bare[0])]) if bare else Reading()


def staff(message: str) -> Reading:
    """The staff limit a sentence asks for."""
    text = plain(message)
    found: List[Reading] = []
    run: List[Tuple[str, str]] = []
    start = 0

    def close(after: Tuple[str, str]) -> None:
        got = _read_run(run, after)
        before = text[:start]
        if got.kind == "none" or _NOT_THEIRS.search(before) or _A_QUANTITY.search(before):
            return
        clause = re.split(r"[,.;\n]", before)[-1]
        if _NEGATED.search(_OTHER_NOT.sub(" ", clause)):
            got = Reading("unclear", options=got.options or _either_side(got.lo, got.hi))
        found.append(got)

    for m in _SCAN.finditer(text):
        kind = str(m.lastgroup)
        if kind in ("word", "stop"):
            close((kind, m.group(0)))
            run = []
            continue
        if not run:
            start = m.start()
        run.append((kind, m.group(0)))
    close(("", ""))
    if len(found) > 1 and any(r != found[0] for r in found):
        return Reading("unclear", options=list(dict.fromkeys(o for r in found for o in (r.options or [(r.lo, r.hi)]))))
    return found[0] if found else Reading()


_LOOSE = re.compile(rf"(?P<range>(?:between\s+)?{_NUM}\s*(?:to|-|–|—|and)\s*{_NUM})|(?P<cmp>{COMPARATOR})[\s-]*(?P<n>{_NUM})|(?P<bare>{_NUM})(?:\s*(?P<suf>{SUFFIX}))?")
_OTHER_UNIT = re.compile(r"\s*(?:years?|yrs?|months?|weeks?|days?|miles?|km|directors?|officers?|sites?|branches|locations?|vehicles?|million|m\b|%)")


def loose(message: str, sent: Tuple[Optional[int], Optional[int]]) -> Reading:
    """The AI set a staff limit from a sentence with no staff word this code knows ("firms smaller than 20"): what the sentence says about
    that number. "other" when the number counts something else (10 years); "none" when it is not in the sentence."""
    text = plain(message)
    near = {v + d for v in sent if v is not None for d in (-1, 0, 1)}
    found: List[Reading] = []
    other = False
    for m in _LOOSE.finditer(text):
        nums = _numbers(m.group(0))
        if not near & set(nums):
            continue
        if _OTHER_UNIT.match(text, m.end()):
            other = True
            continue
        if m.group("range"):
            got = Reading("limit", min(nums), max(nums))
        elif m.group("cmp") or m.group("suf"):
            got = Reading("limit", *limit(m.group("cmp") or m.group("suf"), nums[0]))
        else:
            got = Reading("bare", nums[0], None, [(nums[0], None), (None, nums[0]), (nums[0], nums[0])])
        if _NEGATED.search(_OTHER_NOT.sub(" ", re.split(r"[,.;\n]", text[:m.start()])[-1])):
            got = Reading("unclear", options=got.options or _either_side(got.lo, got.hi))
        found.append(got)
    if not found:
        return Reading("other" if other else "none")
    if any(r != found[0] for r in found):
        return Reading("unclear", options=list(dict.fromkeys(o for r in found for o in (r.options or [(r.lo, r.hi)]))))
    return found[0]
