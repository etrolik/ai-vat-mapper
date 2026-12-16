"""Offline VAT ID validation: VIES format + national check-digit algorithms (v3.10.0).

validate(vat_id) -> OfflineResult with status
  FORMAT_ERROR   - wrong length / characters for the country (or unknown prefix)
  CHECKSUM_ERROR - format fine, check digit(s) wrong: most likely a typo in the master data
  VALID_FORMAT   - format fine and check digit(s) correct (or the country has no published check digit
                   for this form - see checksum_applied); this is NOT proof the number is active: use VIES

Check-digit algorithms implemented (body = number after the 2-letter prefix):
  AT BE BG CY CZ DE DK EE EL ES FI FR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK + XI
  Partial coverage (format only for these forms):
    CZ - 9-digit birth numbers issued before 1954 (no check digit),
    LV - personal codes of natural persons (first digit 0-3).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from vat_mapper.intrastat.reference import UNKNOWN_VAT_ID, VAT_ID_PATTERNS

FORMAT_ERROR, CHECKSUM_ERROR, VALID_FORMAT, UNKNOWN = "FORMAT_ERROR", "CHECKSUM_ERROR", "VALID_FORMAT", "UNKNOWN_PARTNER"
_VAT_RE = {k: re.compile(rf"^(?:{v})$") for k, v in VAT_ID_PATTERNS.items()}
FULL = frozenset({"AT", "BE", "BG", "CY", "DE", "DK", "EE", "EL", "ES", "FI", "FR", "HR", "HU", "IE", "IT", "LT", "LU",
                  "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK", "XI"})
PARTIAL = {"CZ": "9-digit birth numbers before 1954 have no check digit",
           "LV": "personal codes of natural persons (first digit 0-3) are format-checked only"}
CHECKSUM_COUNTRIES = tuple(sorted(FULL | set(PARTIAL)))


@dataclass(frozen=True)
class OfflineResult:
    vat_id: str           # normalised: prefix + body, no spaces / dots / dashes
    country: str          # 2-letter VIES prefix (EL for Greece)
    number: str           # body without the prefix
    status: str           # FORMAT_ERROR / CHECKSUM_ERROR / VALID_FORMAT / UNKNOWN_PARTNER
    checksum_applied: bool
    reason: str           # short English reason code (texts.py translates it)


def normalize(vat_id) -> str:
    vat = re.sub(r"[\s.\-/_,]", "", str(vat_id or "")).upper()
    if vat.startswith("GR"):
        vat = "EL" + vat[2:]
    return vat


def _d(s: str) -> list[int]:
    return [int(c) for c in s]


def _luhn_ok(s: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(s)):
        n = int(c)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def _mod11_10(s: str) -> int:
    """ISO 7064 MOD 11,10 check digit of s (DE, HR)."""
    p = 10
    for c in s:
        x = (int(c) + p) % 10 or 10
        p = (2 * x) % 11
    return (11 - p) % 10


def _wsum(s: str, weights) -> int:
    return sum(int(c) * w for c, w in zip(s, weights))


def _at(b):  # U + 8 digits
    n = b[1:]
    s = 0
    for i, c in enumerate(n[:7]):
        x = int(c)
        if i % 2:
            x *= 2
            x = x // 10 + x % 10
        s += x
    return (10 - (s + 4) % 10) % 10 == int(n[7])


def _be(b):
    return 97 - int(b[:8]) % 97 == int(b[8:])


def _bg(b):
    d = _d(b)
    if len(b) == 9:
        c = _wsum(b[:8], range(1, 9)) % 11
        if c == 10:
            c = _wsum(b[:8], range(3, 11)) % 11 % 10
        return c == d[8]
    # 10 digits: personal number (EGN), foreigner number or other
    egn = _wsum(b[:9], [2, 4, 8, 5, 10, 9, 7, 3, 6]) % 11 % 10
    foreigner = _wsum(b[:9], [21, 19, 17, 13, 11, 9, 7, 3, 1]) % 10
    other = 11 - _wsum(b[:9], [4, 3, 2, 7, 6, 5, 4, 3, 2]) % 11
    other = 0 if other == 11 else other
    return (d[9] == egn and _bg_birth_date_ok(b)) or d[9] == foreigner or (other != 10 and d[9] == other)


def _bg_birth_date_ok(b: str) -> bool:
    import datetime
    y, m, day = int(b[:2]), int(b[2:4]), int(b[4:6])
    year = 1900 + y
    if m > 40:
        m, year = m - 40, 2000 + y
    elif m > 20:
        m, year = m - 20, 1800 + y
    try:
        datetime.date(year, m, day)
    except ValueError:
        return False
    return True


def _cy(b):
    if b[:2] == "12":  # not issued as VAT IDs
        return False
    tr = [1, 0, 5, 7, 9, 13, 15, 17, 19, 21]
    s = sum(tr[int(c)] if i % 2 == 0 else int(c) for i, c in enumerate(b[:8]))
    return "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[s % 26] == b[8]


def _cz(b):
    if len(b) == 8:
        if b[0] == "9":
            return False
        c = (11 - _wsum(b[:7], range(8, 1, -1))) % 11 % 10
        return c == int(b[7])
    if len(b) == 9 and b[0] == "6":  # special individual number
        c = (8 - (11 - _wsum(b[1:8], range(8, 1, -1))) % 11) % 10
        return c == int(b[8])
    if len(b) == 9:
        return None  # birth number before 1954: no check digit
    n = int(b)
    return n % 11 == 0 or (int(b[:9]) % 11 == 10 and b[9] == "0")


def _de(b):
    return b[0] != "0" and _mod11_10(b[:8]) == int(b[8])


def _dk(b):
    return b[0] != "0" and _wsum(b, [2, 7, 6, 5, 4, 3, 2, 1]) % 11 == 0


def _ee(b):
    return _wsum(b, [3, 7, 1, 3, 7, 1, 3, 7, 1]) % 10 == 0


def _el(b):
    return _wsum(b[:8], [256, 128, 64, 32, 16, 8, 4, 2]) % 11 % 10 == int(b[8])


_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"


def _es(b):
    first, mid, last = b[0], b[1:8], b[8]
    if first.isdigit():  # Spanish national (DNI): 8 digits + letter
        return b[:8].isdigit() and _DNI[int(b[:8]) % 23] == last
    if first in "XYZ":  # foreigner (NIE)
        return mid.isdigit() and _DNI[int(str("XYZ".index(first)) + mid) % 23] == last
    if not mid.isdigit():
        return False
    if first in "KLM":  # natural persons without DNI: DNI letter on the 7 digits
        return _DNI[int(mid) % 23] == last
    if first not in "ABCDEFGHJNPQRSUVW":
        return False
    # legal entities (CIF)
    s = sum(int(c) for c in mid[1::2])
    for c in mid[0::2]:
        x = int(c) * 2
        s += x // 10 + x % 10
    check = (10 - s % 10) % 10
    letter = "JABCDEFGHI"[check]
    return last == str(check) or last == letter  # official guidance on digit vs letter per entity type is inconsistent


def _fi(b):
    return _wsum(b, [7, 9, 10, 5, 8, 4, 2, 1]) % 11 == 0


_FR_ALPHA = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _fr(b):
    key, siren = b[:2], b[2:]
    if siren[:3] != "000" and not _luhn_ok(siren):  # SIREN has its own Luhn check digit (000... = Monaco)
        return False
    if key.isdigit():
        return int(key) == (12 + 3 * (int(siren) % 97)) % 97
    # new-style keys with letters
    if key[0].isdigit():
        check = _FR_ALPHA.index(key[0]) * 24 + _FR_ALPHA.index(key[1]) - 10
    else:
        check = _FR_ALPHA.index(key[0]) * 34 + _FR_ALPHA.index(key[1]) - 100
    return (int(siren) + 1 + check // 11) % 11 == check % 11


def _hr(b):
    return _mod11_10(b[:10]) == int(b[10])


def _hu(b):
    return _wsum(b, [9, 7, 3, 1, 9, 7, 3, 1]) % 10 == 0


def _ie(b):
    alpha = "WABCDEFGHIJKLMNOPQRSTUV"
    if re.fullmatch(r"\d[A-Z+*]\d{5}[A-W]", b):  # old format: convert to the new layout
        b = "0" + b[2:7] + b[0] + b[7]
    digits, check = b[:7], b[7]
    s = _wsum(digits, range(8, 1, -1))
    if len(b) == 9:
        s += 9 * "WABCDEFGHI".index(b[8]) if b[8] in "WABCDEFGHI" else 10**6
    return alpha[s % 23] == check if s < 10**6 else False


def _it(b):
    return _luhn_ok(b) and int(b[7:10]) > 0 and (int(b[7:10]) <= 100 or b[7:10] in ("120", "121", "888", "999"))


def _lt(b):
    if (len(b) == 9 and b[7] != "1") or (len(b) == 12 and b[10] != "1"):
        return False
    body = b[:-1]
    c = sum((1 + i % 9) * int(x) for i, x in enumerate(body)) % 11
    if c == 10:
        c = sum((1 + (i + 2) % 9) * int(x) for i, x in enumerate(body)) % 11
    return c % 10 == int(b[-1])


def _lu(b):
    return int(b[:6]) % 89 == int(b[6:])


def _lv(b):
    if b[0] in "0123":
        return None  # personal code of a natural person
    return _wsum(b, [9, 1, 4, 8, 3, 10, 2, 5, 7, 6, 1]) % 11 == 3


def _mt(b):
    return b[0] != "0" and _wsum(b, [3, 4, 6, 7, 8, 9, 10, 1]) % 37 == 0


def _nl(b):
    num = b[:9]
    s = _wsum(num[:8], range(9, 1, -1)) - int(num[8])
    if b[-2:] == "00":
        return False
    if s % 11 == 0 and int(num) > 0:
        return True
    # sole proprietors since 2020: ISO 7064 MOD 97-10 over "NL" + number (letters -> 10..35)
    digits = "".join(str(int(c, 36)) for c in "NL" + b)
    return int(digits) % 97 == 1


def _pl(b):
    c = _wsum(b[:9], [6, 5, 7, 2, 3, 4, 5, 6, 7]) % 11
    return c != 10 and c == int(b[9])


def _pt(b):
    c = (11 - _wsum(b[:8], range(9, 1, -1)) % 11) % 11 % 10
    return b[0] != "0" and c == int(b[8])


def _ro(b):
    if b[0] == "0":
        return False
    body = b.zfill(10)
    c = _wsum(body[:9], [7, 5, 3, 2, 1, 7, 5, 3, 2]) * 10 % 11 % 10
    return c == int(body[9])


def _se(b):
    return _luhn_ok(b[:10])


def _si(b):
    if b[0] == "0":
        return False
    c = 11 - _wsum(b[:7], range(8, 1, -1)) % 11
    if c == 11:
        return False
    return c % 10 == int(b[7])


def _sk(b):
    if b[0] != "0" and b[2] in "234789" and int(b) % 11 == 0:  # legal entity / entrepreneur
        return True
    # birth number (rodné číslo) used as VAT ID: embedded date + check digit
    return _birth_number_date_ok(b) and int(b[:9]) % 11 % 10 == int(b[9])


def _birth_number_date_ok(b: str) -> bool:
    import datetime
    y, m, day = int(b[:2]), int(b[2:4]), int(b[4:6])
    for off in (0, 20, 50, 70):
        if 1 <= m - off <= 12:
            m -= off
            break
    else:
        return False
    year = 1900 + y if y >= 54 else 2000 + y
    try:
        datetime.date(year, m, day)
    except ValueError:
        return False
    return True


def _xi(b):
    if b[:2] == "GD":  # government departments
        return int(b[2:]) < 500
    if b[:2] == "HA":  # health authorities
        return int(b[2:]) >= 500
    n = b[:9]
    s = (_wsum(n[:7], range(8, 1, -1)) + int(n[7:9])) % 97
    return s in (0, 42, 55) if int(n[:3]) >= 100 else s == 0


_ALGO = {"AT": _at, "BE": _be, "BG": _bg, "CY": _cy, "CZ": _cz, "DE": _de, "DK": _dk, "EE": _ee, "EL": _el, "ES": _es,
         "FI": _fi, "FR": _fr, "HR": _hr, "HU": _hu, "IE": _ie, "IT": _it, "LT": _lt, "LU": _lu, "LV": _lv, "MT": _mt,
         "NL": _nl, "PL": _pl, "PT": _pt, "RO": _ro, "SE": _se, "SI": _si, "SK": _sk, "XI": _xi}


def validate(vat_id) -> OfflineResult:
    vat = normalize(vat_id)
    if not vat:
        return OfflineResult("", "", "", FORMAT_ERROR, False, "empty")
    if vat == UNKNOWN_VAT_ID:
        return OfflineResult(vat, "QV", vat[2:], UNKNOWN, False, "unknown_partner")
    prefix, body = vat[:2], vat[2:]
    if prefix not in _VAT_RE:
        return OfflineResult(vat, prefix, body, FORMAT_ERROR, False, "unknown_prefix")
    if not _VAT_RE[prefix].match(body):
        return OfflineResult(vat, prefix, body, FORMAT_ERROR, False, "bad_format")
    algo = _ALGO.get(prefix)
    try:
        ok = algo(body) if algo else None
    except (ValueError, IndexError):
        ok = False
    if ok is None:
        return OfflineResult(vat, prefix, body, VALID_FORMAT, False, "no_check_digit")
    if not ok:
        return OfflineResult(vat, prefix, body, CHECKSUM_ERROR, True, "check_digit")
    return OfflineResult(vat, prefix, body, VALID_FORMAT, True, "check_digit_ok")
