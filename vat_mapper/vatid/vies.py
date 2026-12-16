"""Live VAT ID check against the official EC VIES REST API (v3.10.0).

Endpoint (verified 2026-12-16):
  POST https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number
  body {"countryCode": "PL", "vatNumber": "5260250995"[, "requesterMemberStateCode": "DE", "requesterNumber": "811115368"]}
  200 -> {"countryCode", "vatNumber", "requestDate", "valid", "requestIdentifier", "name", "address", ...}
         name / address are "---" when the Member State does not disclose them (e.g. DE)
         requestIdentifier (consultation number) is filled only when a valid requester VAT ID is sent
  error -> {"actionSucceed": false, "errorWrappers": [{"error": "MS_UNAVAILABLE", "message": ...}]} (HTTP 200, 400 or 5xx)
  GET  .../rest-api/check-status -> availability per Member State

Design: never raises to the caller. Every VAT ID gets a ViesResult with status VALID / INVALID / ERROR / SKIPPED.
- offline pre-check (format + check digit) - IDs that cannot be valid are not sent (status SKIPPED)
- throttling (min interval between calls), retry with exponential backoff for transient errors
  (MS_UNAVAILABLE, MS_MAX_CONCURRENT_REQ, GLOBAL_MAX_CONCURRENT_REQ, SERVICE_UNAVAILABLE, TIMEOUT, HTTP 429 / 5xx, network)
- in-memory cache of definitive answers (VALID / INVALID) per VAT ID + requester, with a TTL
- the HTTP transport is injectable, so tests never touch the network
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Callable, Iterable

from vat_mapper.vatid.checksum import CHECKSUM_ERROR, FORMAT_ERROR, UNKNOWN, OfflineResult, normalize, validate

API = "https://ec.europa.eu/taxation_customs/vies/rest-api"
CHECK_URL = f"{API}/check-vat-number"
STATUS_URL = f"{API}/check-status"
VALID, INVALID, ERROR, SKIPPED = "VALID", "INVALID", "ERROR", "SKIPPED"
TRANSIENT = frozenset({"MS_UNAVAILABLE", "MS_MAX_CONCURRENT_REQ", "GLOBAL_MAX_CONCURRENT_REQ", "SERVICE_UNAVAILABLE",
                       "TIMEOUT", "HTTP_429", "HTTP_5XX", "NETWORK_ERROR", "MS_MAX_CONCURRENT_REQ_TIME"})
VIES_COUNTRIES = frozenset({"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES", "FI", "FR", "HR", "HU", "IE", "IT",
                            "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK", "XI"})
MAX_BATCH = 300

# transport(url, payload_or_None, timeout) -> (http_status, parsed_json_or_None); raises OSError / TimeoutError on network failure
Transport = Callable[[str, "dict | None", float], "tuple[int, dict | None]"]


def urllib_transport(url: str, payload: dict | None, timeout: float) -> tuple[int, dict | None]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="GET" if payload is None else "POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "User-Agent": "ai-vat-mapper (educational portfolio project)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as exc:  # 4xx / 5xx still carry a JSON error body
        body = exc.read().decode("utf-8", "replace") if exc.fp else ""
        status = exc.code
    try:
        return status, json.loads(body) if body else None
    except ValueError:
        return status, None


@dataclass
class ViesResult:
    vat_id: str
    country: str
    number: str
    status: str                       # VALID / INVALID / ERROR / SKIPPED
    offline_status: str               # FORMAT_ERROR / CHECKSUM_ERROR / VALID_FORMAT / UNKNOWN_PARTNER
    offline_reason: str
    checksum_applied: bool
    name: str = ""
    address: str = ""
    request_date: str = ""            # VIES requestDate (UTC, ISO 8601)
    consultation_number: str = ""     # requestIdentifier - evidence for intra-EU supplies
    requester: str = ""
    error_code: str = ""
    error_message: str = ""
    source: str = ""                  # live / cache / offline
    attempts: int = 0
    checked_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def to_dict(self) -> dict:
        return asdict(self)


def _clean(value) -> str:
    text = str(value or "").strip()
    return "" if text in ("---", "--", "-") else " ".join(text.split())


class ViesClient:
    def __init__(self, transport: Transport | None = None, *, timeout: float = 15.0, min_interval: float = 0.6,
                 max_retries: int = 3, backoff: float = 1.5, cache_ttl: float = 6 * 3600,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self.transport = transport or urllib_transport
        self.timeout, self.min_interval, self.max_retries, self.backoff = timeout, min_interval, max_retries, backoff
        self.cache_ttl, self.sleep, self.clock = cache_ttl, sleep, clock
        self._cache: dict[tuple[str, str], tuple[float, ViesResult]] = {}
        self._last_call = -1e9
        self._lock = threading.Lock()
        self.calls = 0

    # ---- helpers
    def _throttle(self) -> None:
        wait = self.min_interval - (self.clock() - self._last_call)
        if wait > 0:
            self.sleep(wait)
        self._last_call = self.clock()

    def _call(self, url: str, payload: dict | None, require_valid: bool = True) -> tuple[str, dict | None, str]:
        """One HTTP call -> (error_code or "", json, message)."""
        self._throttle()
        self.calls += 1
        try:
            status, data = self.transport(url, payload, self.timeout)
        except TimeoutError as exc:
            return "TIMEOUT", None, str(exc) or "timeout"
        except (OSError, ValueError) as exc:  # URLError, connection reset, DNS ...
            text = str(exc)
            return ("TIMEOUT" if "timed out" in text.lower() else "NETWORK_ERROR"), None, text
        except Exception as exc:  # noqa: BLE001 - a broken transport must not crash the app
            return "NETWORK_ERROR", None, f"{type(exc).__name__}: {exc}"
        if isinstance(data, dict) and data.get("actionSucceed") is False:
            wrappers = data.get("errorWrappers") or [{}]
            code = str(wrappers[0].get("error") or "UNKNOWN_ERROR")
            return code, data, str(wrappers[0].get("message") or "")
        if status == 429:
            return "HTTP_429", data, "too many requests"
        if status >= 500:
            return "HTTP_5XX", data, f"HTTP {status}"
        if status >= 400 or not isinstance(data, dict):
            return f"HTTP_{status}", data, "unexpected response"
        if require_valid and "valid" not in data:
            return "UNEXPECTED_RESPONSE", data, "no 'valid' field"
        return "", data, ""

    # ---- public API
    def status(self) -> dict:
        """Availability per Member State: {"available": bool, "countries": {"DE": "Available", ...}, "error": ""}."""
        code, data, msg = self._call(STATUS_URL, None, require_valid=False)
        if code or not data:
            return {"available": False, "countries": {}, "error": code or "NO_DATA", "message": msg}
        countries = {c.get("countryCode"): c.get("availability") for c in data.get("countries", [])}
        return {"available": bool((data.get("vow") or {}).get("available")), "countries": countries, "error": ""}

    def check(self, vat_id, requester: str = "") -> ViesResult:
        off = validate(vat_id)
        req = normalize(requester)
        base = dict(vat_id=off.vat_id, country=off.country, number=off.number, offline_status=off.status,
                    offline_reason=off.reason, checksum_applied=off.checksum_applied, requester=req)
        if off.status in (FORMAT_ERROR, CHECKSUM_ERROR, UNKNOWN) or off.country not in VIES_COUNTRIES:
            return ViesResult(status=SKIPPED, source="offline", error_code="OFFLINE_" + off.status, **base)
        key = (off.vat_id, req)
        hit = self._cache.get(key)
        if hit and self.clock() - hit[0] < self.cache_ttl:
            cached = ViesResult(**{**hit[1].to_dict(), "source": "cache"})
            return cached
        payload = {"countryCode": off.country, "vatNumber": off.number}
        if req:
            payload.update(requesterMemberStateCode=req[:2], requesterNumber=req[2:])
        attempts, code, data, msg = 0, "", None, ""
        with self._lock:
            for attempt in range(self.max_retries + 1):
                attempts = attempt + 1
                code, data, msg = self._call(CHECK_URL, payload)
                if not code or code not in TRANSIENT:
                    break
                if attempt < self.max_retries:
                    self.sleep(self.backoff * (2 ** attempt))
        if code:
            return ViesResult(status=ERROR, source="live", error_code=code, error_message=msg, attempts=attempts, **base)
        result = ViesResult(status=VALID if data.get("valid") else INVALID, source="live", attempts=attempts,
                            name=_clean(data.get("name")), address=_clean(data.get("address")),
                            request_date=str(data.get("requestDate") or ""),
                            consultation_number=str(data.get("requestIdentifier") or ""), **base)
        self._cache[key] = (self.clock(), result)
        return result

    def check_many(self, vat_ids: Iterable, requester: str = "", progress: Callable[[int, int], None] | None = None,
                   limit: int = MAX_BATCH) -> list[ViesResult]:
        """Unique VAT IDs in input order (at most limit live checks); progress(done, total) after each one."""
        seen, order = set(), []
        for v in vat_ids:
            n = normalize(v)
            if n and n not in seen:
                seen.add(n)
                order.append(n)
        order = order[:limit]
        out = []
        for i, v in enumerate(order, 1):
            out.append(self.check(v, requester))
            if progress:
                progress(i, len(order))
        return out


def offline_only(vat_ids: Iterable) -> list[ViesResult]:
    """Offline fallback: format + check digit only (status SKIPPED for impossible IDs, ERROR=OFFLINE_MODE otherwise)."""
    out, seen = [], set()
    for v in vat_ids:
        off: OfflineResult = validate(v)
        if not off.vat_id or off.vat_id in seen:
            continue
        seen.add(off.vat_id)
        bad = off.status in (FORMAT_ERROR, CHECKSUM_ERROR, UNKNOWN)
        out.append(ViesResult(vat_id=off.vat_id, country=off.country, number=off.number,
                              status=SKIPPED if bad else ERROR, offline_status=off.status, offline_reason=off.reason,
                              checksum_applied=off.checksum_applied, source="offline",
                              error_code=("OFFLINE_" + off.status) if bad else "OFFLINE_MODE"))
    return out
