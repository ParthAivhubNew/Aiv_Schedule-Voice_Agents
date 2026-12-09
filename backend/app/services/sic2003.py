"""Old SIC 2003 codes (four digits, such as 4533 Plumbing) mapped to the SIC 2007 codes Companies House uses today (five digits).

Only 2007 codes are offered in the Industry picker; a company still filed under an old code is found by the new one. A four-digit code with no
mapping here is not offered. The list is the common trades, not every 2003 class.
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

TO_2007: Dict[str, Tuple[str, ...]] = {
    "4511": ("43110",), "4521": ("41201", "41202"), "4522": ("43910",), "4525": ("43999",), "4531": ("43210",), "4533": ("43220",), "4534": ("43290",),
    "4541": ("43310",), "4542": ("43320",), "4543": ("43330",), "4544": ("43341", "43342"), "4545": ("43390",),
    "7011": ("41100",), "7020": ("68209",), "7031": ("68310",), "7411": ("69101", "69102"), "7412": ("69201", "69202", "69203"),
    "7420": ("71111", "71112", "71121"), "7415": ("70100",), "7487": ("82990",), "8512": ("86210", "86220"), "8513": ("86230",),
    "5211": ("47110",), "5510": ("55100",), "5530": ("56101",), "5540": ("56301",), "6022": ("49320",), "9301": ("96010",), "9302": ("96020",),
    "9305": ("96090",),
}
OLD_FOR_NEW: Dict[str, List[str]] = {}
for _old, _news in TO_2007.items():
    for _new in _news:
        OLD_FOR_NEW.setdefault(_new, []).append(_old)


def is_old(code: str) -> bool:
    return bool(re.fullmatch(r"\d{4}", str(code or "").strip()))


def modern(code: str) -> List[str]:
    """The 2007 code(s) for a code a person typed or a company holds: itself when it already is one, the mapping for a 2003 code, [] when it has none."""
    c = str(code or "").strip()
    if not is_old(c):
        return [c] if c else []
    return list(TO_2007.get(c, ()))
