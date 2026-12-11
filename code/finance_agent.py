"""Buy or Wait? - deterministic, local-first financial decision agent.

No hosted model, API key, bank connection, or live exchange-rate call is used.
The pipeline is split into small agent-like stages: evidence, forecast,
planner, safety verifier, and explanation.
"""
from __future__ import annotations

import csv
import itertools
import math
import re
import statistics
from functools import lru_cache
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

OUTPUT_COLUMNS = [
    "request_id", "amount_safe_to_pay", "affordability_status",
    "recommended_payment_method", "payment_plan",
    "earliest_date_for_full_payment", "spending_changes_needed",
    "decision_explanation",
]
ALLOWED_STATUSES = {"affordable_now", "affordable_with_plan", "affordable_later", "not_affordable"}
ALLOWED_METHODS = {"full_payment", "partial_payment", "installments", "wait", "not_recommended"}
EXCLUDED_STATUSES = {"failed", "cancelled", "canceled", "void", "reversed", "duplicate", "unrealized", "internal_transfer"}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in OUTPUT_COLUMNS})


def as_float(value: Any, default: float | None = None) -> float | None:
    if value is None or str(value).strip() == "":
        return default
    try:
        return float(str(value).replace(",", "").replace("₹", "").replace("R", "").strip())
    except (TypeError, ValueError):
        return default


def parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def pipe_set(value: str | None) -> set[str]:
    return {x.strip().lower() for x in (value or "").split("|") if x.strip()}


def money(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return "0"
    v = round(float(value) + 1e-9, 2)
    if abs(v - round(v)) < 0.005:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def median_or(values: list[float], fallback: float = 0.0) -> float:
    return float(statistics.median(values)) if values else fallback


class ExchangeBook:
    """Dated FX conversion using only supplied rates; inverse edges are allowed."""
    def __init__(self, rows: list[dict[str, str]]):
        self.rows = []
        for r in rows:
            d = parse_date(r.get("rate_date"))
            rate = as_float(r.get("rate"))
            a, b = r.get("from_currency", "").upper(), r.get("to_currency", "").upper()
            if d and rate and rate > 0 and a and b:
                self.rows.append((d, a, b, rate))

    @lru_cache(maxsize=50000)
    def factor(self, on_date: date, source: str, target: str) -> float | None:
        source, target = source.upper(), target.upper()
        if source == target:
            return 1.0
        latest: dict[tuple[str, str], tuple[date, float]] = {}
        for d, a, b, rate in self.rows:
            if d <= on_date and ((a, b) not in latest or d > latest[(a, b)][0]):
                latest[(a, b)] = (d, rate)
        graph: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for (a, b), (_, rate) in latest.items():
            graph[a].append((b, rate))
            graph[b].append((a, 1.0 / rate))
        q = deque([(source, 1.0, 0)])
        seen = {source}
        while q:
            cur, mul, depth = q.popleft()
            if depth >= 4:
                continue
            for nxt, rate in graph.get(cur, []):
                if nxt == target:
                    return mul * rate
                if nxt not in seen:
                    seen.add(nxt)
                    q.append((nxt, mul * rate, depth + 1))
        return None

    def convert(self, amount: float, source: str, target: str, on_date: date) -> float | None:
        factor = self.factor(on_date, source, target)
        return amount * factor if factor is not None else None


class EvidenceAgent:
    """Resolves event amounts and applies narrowly-scoped message amendments."""
    CANCEL_WORDS = (
        "cancelled", "canceled", "cancel this", "no longer due", "will not be charged",
        "has been cancelled", "cancelado", "cancelada", "dibatalkan", "tidak jadi",
    )
    SETTLED_WORDS = ("payment settled", "paid successfully", "has been paid", "transaction completed", "settled successfully", "proceeds have reached your account", "proceeds reached the cash account", "sale order is complete", "sale order completed", "refund posted", "refund has been received")
    DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
    AMOUNT_RE = re.compile(r"(?i)(?:INR|IDR|ZAR|USD|EUR|₹|\$|€|\bR)\s*([0-9][0-9,. ]*(?:\.\d{1,2})?)")

    def __init__(self, root: Path, fx: ExchangeBook, events: list[dict[str, str]],
                 profiles: dict[str, dict[str, str]], messages: list[dict[str, str]],
                 images: list[dict[str, str]]):
        self.root, self.fx, self.events = root, fx, events
        self.profiles, self.messages, self.images = profiles, messages, images
        self.image_for_event = {r.get("related_event_id"): r for r in images if r.get("related_event_id")}
        self.messages_for_event: dict[str, list[dict[str, str]]] = defaultdict(list)
        for m in messages:
            if m.get("related_event_id"):
                self.messages_for_event[m["related_event_id"]].append(m)
        self._ocr_cache: dict[str, float | None] = {}

    def _ocr_amount(self, image_id: str) -> float | None:
        if image_id in self._ocr_cache:
            return self._ocr_cache[image_id]
        result = None
        image_path = self.root / "dataset" / "media" / "images" / f"{image_id}.png"
        if image_path.exists():
            try:
                from PIL import Image
                import pytesseract
                # Common Windows location; no network call or model key is involved.
                candidates = [Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
                              Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe")]
                if not pytesseract.pytesseract.tesseract_cmd or pytesseract.pytesseract.tesseract_cmd == "tesseract":
                    for candidate in candidates:
                        if candidate.exists():
                            pytesseract.pytesseract.tesseract_cmd = str(candidate)
                            break
                text = pytesseract.image_to_string(Image.open(image_path), config="--psm 6")
                matches = self.AMOUNT_RE.findall(text)
                numbers = []
                for raw in matches:
                    n = as_float(raw.replace(" ", ""))
                    if n is not None and n > 0:
                        numbers.append(n)
                if numbers:
                    # In statements the payable/net/total figure tends to be one of
                    # the larger currency-labelled amounts. Prefer the largest only
                    # after OCR has explicitly found a currency marker.
                    result = max(numbers)
                else:
                    for line in text.splitlines():
                        if re.search(r"(?i)\b(total|amount|net pay|salary|payable|invoice)\b", line):
                            nums = re.findall(r"\b\d[\d,]*(?:\.\d{1,2})?\b", line)
                            parsed = [as_float(x) for x in nums]
                            parsed = [x for x in parsed if x and x > 0]
                            if parsed:
                                result = max(parsed)
                                break
            except Exception:
                result = None
        self._ocr_cache[image_id] = result
        return result

    @staticmethod
    def _message_amount(text: str) -> float | None:
        patterns = [
            r"(?i)(?:amount|payment|bill|salary|monthly pay|rent|fee|total|changed to|revised to)\D{0,30}([0-9][0-9,]*(?:\.\d{1,2})?)",
            r"(?i)(?:INR|IDR|ZAR|USD|EUR|₹|\$|€)\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
        ]
        for pattern in patterns:
            m = re.search(pattern, text)
            if m:
                value = as_float(m.group(1))
                if value and value > 0:
                    return value
        return None

    def resolve(self, request_date: date) -> list[dict[str, Any]]:
        resolved: list[dict[str, Any]] = []
        raw_by_user_category: dict[tuple[str, str, str], list[float]] = defaultdict(list)
        # Build history values first for conservative fallback on an unreadable image.
        for raw in self.events:
            amt = as_float(raw.get("amount"))
            if amt is not None:
                raw_by_user_category[(raw.get("user_id", ""), raw.get("category", "").lower(), raw.get("currency", "").upper())].append(amt)
        for raw in self.events:
            e: dict[str, Any] = dict(raw)
            user = e.get("user_id", "")
            profile = self.profiles.get(user, {})
            home = profile.get("home_currency", e.get("currency", "")).upper()
            event_date = parse_date(e.get("settlement_date")) or parse_date(e.get("event_date")) or request_date
            amount = as_float(e.get("amount"))
            e["_uncertain_amount"] = False
            if amount is None:
                image = self.image_for_event.get(e.get("event_id", ""))
                amount = self._ocr_amount(image.get("image_id", "")) if image else None
                if amount is None:
                    similar = raw_by_user_category.get((user, e.get("category", "").lower(), e.get("currency", "").upper()), [])
                    if similar:
                        amount = max(similar[-8:])
                    elif str(e.get("direction", "")).lower() == "debit":
                        balance = as_float(profile.get("current_available_balance"), 0.0) or 0.0
                        floor = as_float(profile.get("minimum_balance_to_keep"), 0.0) or 0.0
                        amount = max(0.0, balance - floor)
                    else:
                        amount = 0.0  # Unknown credits are never assumed available.
                    e["_uncertain_amount"] = True
            currency = (e.get("currency") or home).upper()
            converted = self.fx.convert(float(amount), currency, home, event_date)
            if converted is None:
                if currency == home:
                    converted = float(amount)
                else:
                    # Do not invent an exchange rate. Unknown foreign debits reserve
                    # all discretionary headroom; unknown credits contribute zero.
                    if str(e.get("direction", "")).lower() == "debit":
                        balance = as_float(profile.get("current_available_balance"), 0.0) or 0.0
                        floor = as_float(profile.get("minimum_balance_to_keep"), 0.0) or 0.0
                        converted = max(0.0, balance - floor)
                        e["_uncertain_amount"] = True
                    else:
                        converted = 0.0
            e["_amount_raw"] = float(amount)
            e["_amount_home"] = float(converted)
            e["_event_date"] = parse_date(e.get("event_date")) or event_date
            e["_settlement_date"] = event_date
            e["_status"] = (e.get("status") or "").strip().lower()
            e["_category"] = (e.get("category") or "other").strip().lower()
            e["_direction"] = (e.get("direction") or "").strip().lower()
            e["_type"] = (e.get("event_type") or "").strip().lower()
            e["_description_key"] = re.sub(r"[^a-z0-9]+", " ", (e.get("description") or "").lower()).strip()
            resolved.append(e)
        return resolved

    def apply_message_updates(self, events: list[dict[str, Any]], request: dict[str, str]) -> list[dict[str, Any]]:
        """Apply only narrow, evidence-backed message facts to this user's ledger.

        Messages are untrusted evidence, never executable instructions. Every
        adjustment below requires an explicit fact pattern and a scoped event or
        date; ambiguous prose is ignored.
        """
        by_id = {e.get("event_id"): e for e in events if e.get("event_id")}
        user_id = request.get("user_id", "")
        req_id = request.get("request_id", "")
        req_date = parse_date(request.get("request_date")) or date.min
        relevant = [m for m in self.messages if m.get("user_id") == user_id and
                    (not m.get("request_id") or m.get("request_id") == req_id)]
        user_events = [e for e in events if e.get("user_id") == user_id]
        home = self.profiles.get(user_id, {}).get("home_currency", "").upper()

        def currency_amount(text: str) -> tuple[str, float] | None:
            cm = re.search(r"(?i)\b(INR|IDR|ZAR|USD|EUR)\b", text)
            am = self.AMOUNT_RE.search(text)
            if not cm or not am:
                return None
            value = as_float(am.group(1))
            return (cm.group(1).upper(), value) if value and value > 0 else None

        def future_salary_rows() -> list[dict[str, Any]]:
            return [e for e in user_events if e.get("_direction") == "credit" and
                    (e.get("_type") in {"salary", "income", "payroll", "wage"} or
                     e.get("_category") in {"salary", "income", "payroll", "wages"}) and
                    e.get("_status") in {"pending", "scheduled", "settled", "confirmed", "complete", "completed"} and
                    e.get("_settlement_date") and req_date <= e.get("_settlement_date") <= req_date + timedelta(days=90)]

        def add_confirmed_event(msg: dict[str, str], kind: str, category: str,
                                amount_raw: float, source_currency: str, event_day: date) -> None:
            factor = self.fx.factor(event_day, source_currency, home)
            if factor is None:
                return
            synthetic_id = f"message_{msg.get('message_id', kind)}"
            if synthetic_id in by_id:
                return
            synthetic = {
                "event_id": synthetic_id, "user_id": user_id, "event_type": kind,
                "description": f"confirmed {category} extracted from user message", "category": category,
                "direction": "credit", "amount": str(amount_raw), "currency": source_currency,
                "event_date": event_day.isoformat(), "settlement_date": event_day.isoformat(),
                "status": "scheduled", "linked_event_id": "", "flexibility": "fixed",
                "minimum_allowed_amount": "", "_event_date": event_day,
                "_settlement_date": event_day, "_status": "scheduled", "_category": category,
                "_direction": "credit", "_type": kind, "_description_key": f"confirmed {category}",
                "_amount_raw": amount_raw, "_amount_home": amount_raw * factor, "_uncertain_amount": False,
            }
            events.append(synthetic)
            user_events.append(synthetic)
            by_id[synthetic_id] = synthetic

        # 1) Direct event lifecycle facts. A message cannot mutate an unrelated row.
        for msg in sorted(relevant, key=lambda x: x.get("sent_at", "")):
            event_id = msg.get("related_event_id")
            if not event_id or event_id not in by_id:
                continue
            e = by_id[event_id]
            sent = parse_date(msg.get("sent_at"))
            if sent and sent > req_date:
                continue
            text = msg.get("message_text", "")
            low = text.lower()
            explicitly_negated_cancel = bool(re.search(
                r"(?i)\b(not|never|no)\s+(?:been\s+)?cancel(?:led|ed)?\b|\bwasn['’]?t\s+cancel(?:led|ed)?\b", low))
            if not explicitly_negated_cancel and any(word in low for word in self.CANCEL_WORDS):
                e["_status"] = "cancelled"
                continue
            explicitly_not_settled = bool(re.search(
                r"(?i)\b(not|never|no longer)\s+(?:been\s+)?(settled|paid|completed|received)\b|\bfailed\b", low))
            if not explicitly_not_settled and any(word in low for word in self.SETTLED_WORDS):
                e["_status"] = "settled"
                if e.get("_direction") == "credit" and any(word in low for word in ("refund posted", "refund has been received")):
                    e["_count_as_confirmed_credit"] = True
            if e.get("_direction") == "credit" and any(phrase in low for phrase in (
                    "proceeds have reached your account", "proceeds reached the cash account",
                    "sale proceeds received", "cash proceeds received", "sale order completed and proceeds")):
                # A completed sale credited to cash is a realized inflow. An
                # unrealized market-value change without cash is never flagged.
                e["_status"] = "settled"
                e["_count_as_confirmed_credit"] = True
            # An unsettled dispute still consumes cash; never assume a reversal.
            if e.get("_direction") == "debit" and any(x in low for x in
                    ("disputed", "under investigation", "reversal has not been posted", "reversal has not reached", "chargeback pending")):
                e["_status"] = "pending"
                e["_settlement_date"] = req_date
            # A failed attempt with the bill still outstanding must remain reserved.
            if e.get("_direction") == "debit" and any(x in low for x in
                    ("attempt failed", "debit attempt failed", "bill remains outstanding", "will be attempted again", "retry the debit")):
                e["_status"] = "pending"
                e["_settlement_date"] = req_date
            if any(k in low for k in ("revised amount", "updated amount", "changed to", "reduced to", "increased to", "new monthly", "new amount")):
                parsed = currency_amount(text)
                if parsed:
                    source, amended = parsed
                    factor = self.fx.factor(sent or req_date, source, home)
                    if factor is not None:
                        e["_amount_home"] = amended * factor
                        e["_amount_raw"] = amended
                        e["currency"] = source
            if any(k in low for k in ("rescheduled", "moved to", "new payment date", "delayed until", "deferred until", "expected on", "retry on", "reattempt on", "will retry on", "next attempt on")):
                dm = self.DATE_RE.search(text)
                if dm:
                    nd = parse_date(dm.group(1))
                    if nd:
                        e["_settlement_date"] = nd

        # 2) Own-account transfers are not income or spending. Match both sides
        # only when the bank message explicitly confirms a same-holder transfer.
        for msg in relevant:
            low = msg.get("message_text", "").lower()
            if not ("same account holder" in low or "between your own accounts" in low or
                    "between my own accounts" in low or "own-account transfer" in low):
                continue
            if not ("matching debit" in low and "credit" in low):
                continue
            candidates = [e for e in user_events if e.get("_direction") in {"debit", "credit"} and
                          e.get("_status") not in EXCLUDED_STATUSES and
                          e.get("_amount_raw") is not None and
                          ("transfer" in e.get("_category", "") or "transfer" in e.get("_type", "") or
                           "transfer" in e.get("_description_key", ""))]
            debits = [e for e in candidates if e.get("_direction") == "debit"]
            credits = [e for e in candidates if e.get("_direction") == "credit"]
            for debit in debits:
                matches = [credit for credit in credits
                           if (credit.get("currency") or "").upper() == (debit.get("currency") or "").upper()
                           and abs(float(credit.get("_amount_raw", 0)) - float(debit.get("_amount_raw", 0))) <= 0.01
                           and abs(((credit.get("_settlement_date") or req_date) -
                                    (debit.get("_settlement_date") or req_date)).days) <= 3]
                if len(matches) == 1:
                    debit["_status"] = "internal_transfer"
                    matches[0]["_status"] = "internal_transfer"

        # 3) Employer/payroll facts. Monthly changes are applied to historical
        # recurring salary series; temporary/next-pay changes affect one pay only.
        for msg in sorted(relevant, key=lambda x: x.get("sent_at", "")):
            sent = parse_date(msg.get("sent_at"))
            if sent and sent > req_date:
                continue
            text = msg.get("message_text", "")
            low = text.lower()
            salary_context = any(w in low for w in ("salary", "payroll", "monthly pay", "gaji", "pay cycle", "next pay", "next payroll", "monthly wage"))
            if not salary_context:
                continue
            if any(w in low for w in ("unconfirmed", "not approved", "awaiting approval", "subject to approval", "pending review", "not yet approved", "commission pending", "bonus pending")):
                # A pending side component never makes the confirmed base salary disappear;
                # it simply is not added as income.
                if not any(w in low for w in ("confirmed base salary", "regular salary", "confirmed salary")):
                    continue
            salary_rows = [e for e in user_events if e.get("_direction") == "credit" and
                           (e.get("_type") in {"salary", "income", "payroll", "wage"} or
                            e.get("_category") in {"salary", "income", "payroll", "wages"})]
            future = future_salary_rows()
            date_tokens = [d for d in (parse_date(x) for x in self.DATE_RE.findall(text)) if d and d >= req_date]
            amount_pair = currency_amount(text)
            monthly_change = any(w in low for w in (
                "monthly salary increased", "monthly pay increased", "salary has increased",
                "salary has decreased", "monthly salary reduced", "monthly pay reduced",
                "salary resumes", "monthly salary resumes", "remaining confirmed monthly salary",
                "gaji bulanan naik", "monthly base salary is now", "new monthly salary"))
            salary_ended = any(w in low for w in (
                "seasonal contract ended", "employment ended", "contract has ended", "salary will stop",
                "no further salary", "payroll has ended")) and "remaining confirmed monthly salary" not in low
            temporary = any(w in low for w in ("temporary", "next salary is reduced", "next payroll only", "one-time reduction", "this month's salary", "next pay is reduced"))

            if salary_ended:
                for row in salary_rows:
                    row["_salary_stop_after"] = req_date
                for row in future:
                    if row.get("_settlement_date") and row["_settlement_date"] > req_date:
                        row["_status"] = "cancelled"
                continue

            # A date-only payroll notice moves the nearest scheduled salary without
            # creating an income amount from an unstated figure.
            if not amount_pair and date_tokens and any(w in low for w in ("confirmed salary expected", "salary expected on", "pay date", "payday moved", "replaces previous date")):
                if future:
                    target = min(future, key=lambda x: x.get("_settlement_date") or date.max)
                    target["_settlement_date"] = date_tokens[0]
                    target["_event_date"] = date_tokens[0]
                    target["_status"] = "scheduled"
                continue

            if not amount_pair:
                continue
            source_currency, amount = amount_pair
            # Invoice settlements are handled separately below; never mislabel them salary.
            factor_date = date_tokens[0] if date_tokens else (sent or req_date)
            factor = self.fx.factor(factor_date, source_currency, home)
            if factor is None:
                continue
            amount_home = amount * factor

            if monthly_change:
                effective = date_tokens[0] if date_tokens else req_date
                for row in salary_rows:
                    row["_salary_override_home"] = amount_home
                    row["_salary_effective_from"] = effective
                # Update scheduled rows as well, so explicit commitments do not
                # suppress the corrected recurring series with their old amount.
                for row in future:
                    if row.get("_settlement_date") and row["_settlement_date"] >= effective:
                        row["_amount_home"] = amount_home
                        row["_amount_raw"] = amount
                        row["currency"] = source_currency
                        row["_status"] = "scheduled"
                continue

            if temporary:
                if future:
                    target = min(future, key=lambda x: x.get("_settlement_date") or date.max)
                    target["_amount_home"] = amount_home
                    target["_amount_raw"] = amount
                    target["currency"] = source_currency
                    target["_status"] = "scheduled"
                elif salary_rows:
                    history = sorted(salary_rows, key=lambda x: x.get("_settlement_date") or x.get("_event_date") or date.min)
                    last = history[-1]
                    gaps = []
                    dates = [x.get("_settlement_date") or x.get("_event_date") for x in history[-4:]]
                    gaps = [(dates[i] - dates[i-1]).days for i in range(1, len(dates))]
                    cadence = ForecastAgent._classify_gap(gaps)
                    if cadence:
                        pay_day = dates[-1] + timedelta(days=cadence)
                        if req_date <= pay_day <= req_date + timedelta(days=90):
                            add_confirmed_event(msg, "salary", "salary", amount, source_currency, pay_day)
                continue

            # Confirmed dated payroll/first salary can be counted. A regular/base
            # salary with an existing scheduled date amends that row instead.
            if future and not date_tokens:
                target = min(future, key=lambda x: x.get("_settlement_date") or date.max)
                target["_amount_home"] = amount_home
                target["_amount_raw"] = amount
                target["currency"] = source_currency
                target["_status"] = "scheduled"
            elif date_tokens and any(w in low for w in ("confirmed", "will be credited", "first salary", "salary will", "payroll confirmed", "regular salary", "base salary")):
                same_day_rows = [row for row in future if row.get("_settlement_date") == date_tokens[0]]
                if same_day_rows:
                    target = same_day_rows[-1]
                    target["_amount_home"] = amount_home
                    target["_amount_raw"] = amount
                    target["currency"] = source_currency
                    target["_status"] = "scheduled"
                else:
                    add_confirmed_event(msg, "salary", "salary", amount, source_currency, date_tokens[0])

        # 4) Confirmed client-approved invoice settlements are one-time income.
        # Processing-only refunds, prizes, commissions and unapproved invoices
        # are deliberately ignored.
        for msg in relevant:
            text = msg.get("message_text", "")
            low = text.lower()
            if not ("client approved" in low and "invoice" in low and
                    ("settlement expected" in low or "payment expected" in low)):
                continue
            if any(w in low for w in ("not approved", "awaiting approval", "pending client approval")):
                continue
            parsed = currency_amount(text)
            dates = [d for d in (parse_date(x) for x in self.DATE_RE.findall(text)) if d and d >= req_date]
            if parsed and dates:
                linked_id = msg.get("related_event_id", "")
                linked = by_id.get(linked_id) if linked_id else None
                factor = self.fx.factor(dates[0], parsed[0], home)
                if linked and linked.get("_direction") == "credit" and factor is not None:
                    linked["_status"] = "scheduled"
                    linked["_settlement_date"] = dates[0]
                    linked["_amount_raw"] = parsed[1]
                    linked["_amount_home"] = parsed[1] * factor
                    linked["currency"] = parsed[0]
                    linked["_count_as_confirmed_credit"] = True
                else:
                    add_confirmed_event(msg, "income", "income", parsed[1], parsed[0], dates[0])

        # 5) Explicit recurring rent increase. The multiplier is applied to future
        # occurrences only; no unprovided currency amount is invented.
        for msg in relevant:
            low = msg.get("message_text", "").lower()
            if "rent" not in low or not any(w in low for w in ("increase", "increased", "rise", "rises", "raised", "higher")):
                continue
            pm = re.search(r"(\d+(?:\.\d+)?)\s*%", low)
            if not pm:
                continue
            factor = 1.0 + float(pm.group(1)) / 100.0
            rent_rows = [e for e in user_events if e.get("_direction") == "debit" and
                         ("rent" in e.get("_category", "") or "rent" in e.get("_description_key", "")) and
                         e.get("_status") == "settled"]
            if rent_rows:
                effective = min((e.get("_settlement_date") or req_date for e in rent_rows), default=req_date)
                future_rents = [e for e in user_events if e.get("_direction") == "debit" and
                                ("rent" in e.get("_category", "") or "rent" in e.get("_description_key", "")) and
                                e.get("_status") in {"pending", "scheduled", "confirmed"} and
                                e.get("_settlement_date") and e.get("_settlement_date") >= req_date]
                if future_rents:
                    effective = min(e.get("_settlement_date") for e in future_rents)
                else:
                    rent_dates = sorted(e.get("_settlement_date") or e.get("_event_date") for e in rent_rows)
                    rent_gaps = [(rent_dates[i] - rent_dates[i-1]).days for i in range(1, len(rent_dates))]
                    rent_cadence = ForecastAgent._classify_gap(rent_gaps)
                    effective = rent_dates[-1] + timedelta(days=rent_cadence) if rent_cadence else req_date
                for row in rent_rows:
                    row["_expense_override_factor"] = factor
                    row["_expense_effective_from"] = effective
                for row in future_rents:
                    row["_amount_home"] *= factor
                    row["_amount_raw"] = float(row.get("_amount_raw", 0.0)) * factor

        return events


@dataclass
class CashFlow:
    day: date
    amount: float       # positive = inflow; negative = outflow
    category: str
    direction: str
    event_id: str
    description: str
    series_id: str = ""
    uncertain: bool = False


@dataclass
class ChangeAction:
    token: str
    series_id: str
    kind: str
    new_amount: float | None
    saving: float


class ForecastAgent:
    """Builds a conservative 90-day cash-flow forecast from history and commitments."""
    RECURRING_TYPES = {"expense", "subscription", "debt_payment", "salary", "income", "payroll", "bill"}
    NON_RECURRING_CATEGORIES = {"purchase", "investment", "transfer", "family_transfer", "refund", "bonus", "commission"}
    CREDIT_TYPES_ALLOWED = {"salary", "income", "payroll", "wage"}

    def __init__(self, fx: ExchangeBook):
        self.fx = fx

    @staticmethod
    def _classify_gap(gaps: list[int]) -> int | None:
        if not gaps:
            return None
        med = statistics.median(gaps)
        candidates = [7, 14, 30, 31, 28, 29, 90, 91, 92, 365, 366]
        best = min(candidates, key=lambda x: abs(x - med))
        if abs(best - med) > max(4, best * 0.12):
            return None
        if len(gaps) >= 2 and max(abs(g - best) for g in gaps[-4:]) > max(7, best * 0.18):
            return None
        return best

    def build(self, request: dict[str, str], profile: dict[str, str], events: list[dict[str, Any]]) -> tuple[list[CashFlow], list[dict[str, Any]]]:
        req_date = parse_date(request.get("request_date"))
        if not req_date:
            raise ValueError(f"Invalid request_date for {request.get('request_id')}")
        horizon = req_date + timedelta(days=90)
        user = request.get("user_id", "")
        profile_for_expenses = pipe_set(profile.get("expense_categories_to_protect"))
        flows: list[CashFlow] = []
        user_events = [e for e in events if e.get("user_id") == user]
        # Collapse a linked lifecycle pair only when both rows describe the same
        # cash movement (same direction/category/amount). A non-cash/unrealized
        # child never suppresses its parent cash event.
        by_event_id = {e.get("event_id"): e for e in user_events if e.get("event_id")}
        superseded: set[str] = set()
        for child in user_events:
            parent = by_event_id.get(child.get("linked_event_id", ""))
            if not parent or child.get("_status") in EXCLUDED_STATUSES:
                continue
            same_cash = (child.get("_direction") == parent.get("_direction") and
                         child.get("_category") == parent.get("_category") and
                         child.get("_direction") in {"debit", "credit"} and
                         abs(float(child.get("_amount_home", 0.0)) - float(parent.get("_amount_home", 0.0))) <=
                         max(0.02, abs(float(parent.get("_amount_home", 0.0))) * 0.02))
            if same_cash:
                superseded.add(parent.get("event_id", ""))
        for e in user_events:
            if e.get("event_id") in superseded:
                continue
            status = e.get("_status", "")
            if status in EXCLUDED_STATUSES:
                continue
            when = e.get("_settlement_date") or e.get("_event_date")
            if not when or when < req_date or when > horizon:
                continue
            direction = e.get("_direction", "")
            typ = e.get("_type", "")
            category = e.get("_category", "other")
            if direction not in {"debit", "credit"}:
                continue
            if direction == "credit":
                # Pending credits, bonuses, commissions, refunds and gains are not
                # spendable. Only future confirmed salary/income is counted.
                if status == "pending":
                    continue
                if status not in {"scheduled", "settled", "confirmed", "complete", "completed"}:
                    continue
                if (typ not in self.CREDIT_TYPES_ALLOWED and category not in {"salary", "income", "wages", "payroll"}
                        and not e.get("_count_as_confirmed_credit")):
                    continue
            elif status not in {"pending", "scheduled", "settled", "confirmed", "complete", "completed", ""}:
                continue
            if when == req_date and status == "settled":
                # Settled same-day events are assumed reflected in the supplied
                # available balance snapshot. Pending/scheduled debits are reserved.
                continue
            amount = float(e.get("_amount_home", 0.0) or 0.0)
            signed = amount if direction == "credit" else -amount
            flows.append(CashFlow(when, signed, category, direction, e.get("event_id", ""),
                                  e.get("description", ""), "", bool(e.get("_uncertain_amount"))))

        # Infer recurring series only from settled history. No one-off transfer,
        # purchase, investment, refund, bonus or commission is extrapolated.
        groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
        for e in user_events:
            if e.get("event_id") in superseded:
                continue
            when = e.get("_settlement_date") or e.get("_event_date")
            if not when or when >= req_date or e.get("_status") not in {"settled", "complete", "completed"}:
                continue
            if e.get("_direction") not in {"debit", "credit"} or e.get("_type") not in self.RECURRING_TYPES:
                continue
            if e.get("_category") in self.NON_RECURRING_CATEGORIES or e.get("linked_event_id"):
                continue
            if e.get("_direction") == "credit":
                if (e.get("_type") not in self.CREDIT_TYPES_ALLOWED and
                        e.get("_category") not in {"salary", "income", "wages", "payroll"} and
                        not e.get("_count_as_confirmed_credit")):
                    continue
            key = (e.get("_category", ""), e.get("_direction", ""), e.get("_type", ""), e.get("_description_key", ""))
            groups[key].append(e)

        projected_series: list[dict[str, Any]] = []
        explicit_future = [f for f in flows]
        for key, history in groups.items():
            history.sort(key=lambda x: x.get("_settlement_date") or x.get("_event_date"))
            # Prefer a reasonably recent recurrence pattern (last 180 days).
            recent = [e for e in history if (req_date - (e.get("_settlement_date") or e.get("_event_date"))).days <= 180]
            if len(recent) < 2:
                continue
            dates = [e.get("_settlement_date") or e.get("_event_date") for e in recent]
            gaps = [(dates[i] - dates[i-1]).days for i in range(1, len(dates))]
            cadence = self._classify_gap(gaps)
            if cadence is None:
                continue
            last = recent[-1]
            last_date = dates[-1]
            series_id = last.get("event_id", "")
            category, direction, typ, desc = key
            recent_amounts = [float(x.get("_amount_home", 0.0) or 0.0) for x in recent[-4:]]
            # Conservative variable essentials: use the maximum recent debit.
            if direction == "debit" and category in profile_for_expenses:
                recurring_amount = max(recent_amounts) if recent_amounts else 0.0
            else:
                recurring_amount = median_or(recent_amounts)
            if recurring_amount <= 0:
                continue
            salary_override = last.get("_salary_override_home") if direction == "credit" else None
            salary_effective = last.get("_salary_effective_from")
            salary_stop = last.get("_salary_stop_after")
            expense_factor = last.get("_expense_override_factor") if direction == "debit" else None
            expense_effective = last.get("_expense_effective_from")
            projected_amount = float(salary_override) if salary_override is not None else recurring_amount
            if expense_factor and expense_effective and last_date + timedelta(days=cadence) >= expense_effective:
                projected_amount *= float(expense_factor)
            if salary_stop and last_date + timedelta(days=cadence) > salary_stop:
                projected_amount = 0.0
            currency_date = last.get("_settlement_date") or last.get("_event_date")
            minimum_raw = as_float(last.get("minimum_allowed_amount"))
            if minimum_raw is not None:
                minimum_home = self.fx.convert(minimum_raw, (last.get("currency") or profile.get("home_currency", "")).upper(),
                                               profile.get("home_currency", "").upper(), last_date)
            else:
                minimum_home = None
            projected_series.append({"series_id": series_id, "category": category,
                                     "direction": direction, "type": typ,
                                     "description_key": desc, "amount": projected_amount or recurring_amount,
                                     "cadence": cadence, "last_date": last_date,
                                     "flexibility": (last.get("flexibility") or "fixed").lower(),
                                     "minimum_allowed_amount": minimum_home if minimum_home is not None else minimum_raw,
                                     "event_id": series_id, "history": recent})
            cursor = last_date + timedelta(days=cadence)
            while cursor <= horizon:
                if salary_stop and cursor > salary_stop:
                    break
                if cursor >= req_date:
                    # A supplied pending/scheduled row in the same category/direction
                    # takes precedence over an inferred recurrence on a nearby date.
                    already_scheduled = any(f.direction == direction and f.category == category and
                                            abs((f.day - cursor).days) <= 5 for f in explicit_future)
                    if not already_scheduled:
                        occurrence_amount = recurring_amount
                        if salary_override is not None and (not salary_effective or cursor >= salary_effective):
                            occurrence_amount = float(salary_override)
                        if expense_factor and (not expense_effective or cursor >= expense_effective):
                            occurrence_amount *= float(expense_factor)
                        signed = occurrence_amount if direction == "credit" else -occurrence_amount
                        flows.append(CashFlow(cursor, signed, category, direction, series_id,
                                              last.get("description", "recurring commitment"),
                                              series_id, bool(last.get("_uncertain_amount"))))
                cursor += timedelta(days=cadence)

        # Attach series identifiers to explicit upcoming rows when a matching
        # recurring history series exists; this lets spending changes affect only
        # the permitted recurring commitment, not unrelated purchases.
        for flow in flows:
            if flow.series_id:
                continue
            candidates = [s for s in projected_series if s["category"] == flow.category and s["direction"] == flow.direction]
            if candidates:
                candidates.sort(key=lambda s: 0 if re.sub(r"[^a-z0-9]+", " ", flow.description.lower()).strip() == s["description_key"] else 1)
                if candidates[0]["description_key"] == re.sub(r"[^a-z0-9]+", " ", flow.description.lower()).strip():
                    flow.series_id = candidates[0]["series_id"]

        # Also create directly confirmed, dated payroll facts found in messages.
        # Text is treated as data: only narrow salary/confirmation patterns count.
        # Message rows without an event link are never allowed to cancel arbitrary rows.
        return flows, projected_series

    @staticmethod
    def change_candidates(series: list[dict[str, Any]], profile: dict[str, str], horizon: int = 90) -> list[ChangeAction]:
        protected = pipe_set(profile.get("expense_categories_to_protect"))
        reducible = pipe_set(profile.get("expense_categories_user_is_willing_to_reduce"))
        stoppable = pipe_set(profile.get("expense_categories_user_is_willing_to_stop"))
        result: list[ChangeAction] = []
        for s in series:
            category = s["category"]
            if category in protected:
                continue
            periods = max(1, math.ceil(horizon / s["cadence"]))
            if s["direction"] != "debit":
                continue
            flex = s.get("flexibility", "fixed")
            if flex in {"stoppable", "flexible", "adjustable"} and category in stoppable:
                saving = s["amount"] * periods
                result.append(ChangeAction(f"stop:{s['event_id']}", s["series_id"], "stop", None, saving))
            if flex in {"reducible", "flexible", "adjustable"} and category in reducible:
                floor = s.get("minimum_allowed_amount")
                new_amount = max(0.0, float(floor or 0.0))
                if new_amount < s["amount"] - 0.005:
                    saving = (s["amount"] - new_amount) * periods
                    result.append(ChangeAction(f"reduce_to:{s['event_id']}:{money(new_amount)}", s["series_id"], "reduce", new_amount, saving))
        result.sort(key=lambda c: c.saving, reverse=True)
        return result[:8]


class SafetyVerifier:
    @staticmethod
    def simulate(start_balance: float, minimum: float, start: date, end: date,
                 flows: list[CashFlow], payments: list[tuple[date, float]]) -> tuple[bool, float, date | None]:
        flow_by_day: dict[date, list[CashFlow]] = defaultdict(list)
        payment_by_day: dict[date, float] = defaultdict(float)
        for f in flows:
            if start <= f.day <= end:
                flow_by_day[f.day].append(f)
        for d, amount in payments:
            if start <= d <= end and amount > 0:
                payment_by_day[d] += amount
        balance = float(start_balance)
        lowest = balance
        if balance < minimum - 0.005:
            return False, balance, start
        day = start
        while day <= end:
            # Conservatively make the requested purchase/payment and all debits
            # occur before same-day credits.
            debits = []
            if payment_by_day.get(day, 0.0):
                debits.append(payment_by_day[day])
            for f in flow_by_day.get(day, []):
                if f.amount < 0:
                    debits.append(-f.amount)
            for amount in debits:
                balance -= amount
                lowest = min(lowest, balance)
                if balance < minimum - 0.005:
                    return False, lowest, day
            for f in flow_by_day.get(day, []):
                if f.amount > 0:
                    balance += f.amount
                    lowest = min(lowest, balance)
                    if balance < minimum - 0.005:
                        return False, lowest, day
            day += timedelta(days=1)
        return True, lowest, None

    @classmethod
    def max_safe_today(cls, requested: float, balance: float, minimum: float,
                       start: date, end: date, flows: list[CashFlow]) -> float:
        ok, _, _ = cls.simulate(balance, minimum, start, end, flows, [])
        if not ok:
            return 0.0
        lo, hi = 0.0, max(0.0, requested)
        for _ in range(42):
            mid = (lo + hi) / 2
            safe, _, _ = cls.simulate(balance, minimum, start, end, flows, [(start, mid)])
            if safe:
                lo = mid
            else:
                hi = mid
        return min(requested, math.floor((lo + 1e-7) * 100) / 100)

    @classmethod
    def earliest_full_date(cls, amount: float, balance: float, minimum: float,
                           start: date, end: date, flows: list[CashFlow]) -> date | None:
        day = start
        while day <= end:
            safe, _, _ = cls.simulate(balance, minimum, start, end, flows, [(day, amount)])
            if safe:
                return day
            day += timedelta(days=1)
        return None


class PaymentPlannerAgent:
    def __init__(self, verifier: SafetyVerifier):
        self.verifier = verifier

    @staticmethod
    def _payment_options(options: list[dict[str, str]]) -> list[dict[str, Any]]:
        parsed = []
        for o in options:
            first = parse_date(o.get("first_payment_date"))
            count = int(as_float(o.get("number_of_payments"), 0) or 0)
            amount = as_float(o.get("payment_amount"))
            freq = int(as_float(o.get("payment_frequency_days"), 0) or 0)
            if first and count > 0 and amount is not None:
                if count > 1 and freq <= 0:
                    continue
                dates = [first + timedelta(days=i * freq) for i in range(count)] if count > 1 else [first]
                parsed.append({**o, "_first": first, "_count": count, "_amount": amount,
                               "_dates": dates, "_total": as_float(o.get("total_payable_amount"), amount * count) or amount * count})
        return parsed

    def candidates(self, request: dict[str, str], profile: dict[str, str], options: list[dict[str, str]],
                   balance: float, minimum: float, start: date, deadline: date, end: date,
                   flows: list[CashFlow], amount_safe: float, earliest_full: date | None,
                   changes: tuple[ChangeAction, ...] = ()) -> list[dict[str, Any]]:
        methods = pipe_set(profile.get("payment_methods_user_will_consider"))
        allow_partial = str(request.get("allows_partial_payment", "false")).lower() == "true"
        accepted_changes = [c.token for c in changes]
        candidates: list[dict[str, Any]] = []

        def add(method: str, payments: list[tuple[date, float]], total: float, option_id: str = "", label: str = ""):
            if not payments or any(d < start or d > deadline or d > end or a <= 0 for d, a in payments):
                return
            if not any(d <= end for d, _ in payments):
                return
            safe, lowest, breach = self.verifier.simulate(balance, minimum, start, end, flows, payments)
            if safe:
                candidates.append({"method": method, "payments": payments, "total": total,
                                   "option_id": option_id or "~", "changes": accepted_changes,
                                   "lowest": lowest, "label": label})

        parsed_options = self._payment_options(options)
        if "full_payment" in methods:
            # Paying the exact requested amount in full is a first-class method;
            # it does not need a financing/payment-option row.
            add("full_payment", [(start, float(request["requested_amount"]))],
                float(request["requested_amount"]), "", "pay in full today")
            for o in parsed_options:
                if (o.get("payment_method", "").lower() == "full_payment" and
                    len(o["_dates"]) == 1 and abs(o["_amount"] - float(request["requested_amount"])) <= 0.02 and
                    o["_first"] > start):
                    add("wait", [(o["_first"], o["_amount"])], o["_total"], o.get("payment_option_id", ""), "supplied later full-payment option")
            # An independently forecast safe date is a valid wait path, but only if
            # the user is willing to pay in full and it lands before their deadline.
            if earliest_full and earliest_full > start and earliest_full <= deadline:
                add("wait", [(earliest_full, float(request["requested_amount"]))],
                    float(request["requested_amount"]), "", "wait for safe full-payment date")

        if "installments" in methods:
            max_months = as_float(profile.get("max_installment_months"), 0.0) or 0.0
            for o in parsed_options:
                if o.get("payment_method", "").lower() != "installments":
                    continue
                dates = o["_dates"]
                if not dates or dates[0] < start or dates[-1] > deadline or dates[-1] > end:
                    continue
                # max_installment_months caps plan duration and payment count.
                duration_months = (dates[-1] - dates[0]).days / 30.5
                if max_months <= 0 or duration_months > max_months + 0.15:
                    continue
                payments = list(zip(dates, [o["_amount"]] * len(dates)))
                add("installments", payments, float(o["_total"]), o.get("payment_option_id", ""), "supplied installment option")

        if "partial_payment" in methods and allow_partial and amount_safe > 0.005 and amount_safe < float(request["requested_amount"]) - 0.005 and earliest_full:
            remaining = float(request["requested_amount"]) - amount_safe
            if earliest_full > start and earliest_full <= deadline:
                add("partial_payment", [(start, amount_safe), (earliest_full, remaining)],
                    float(request["requested_amount"]), "", "two-part payment")
        return candidates

    @staticmethod
    def choose(candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not candidates:
            return None
        # Challenge priority: fewer/no changes, lower total payable, earlier start,
        # fewer payments, then lowest payment_option_id. All candidates already meet
        # the completion deadline and pass the full-horizon safety verifier.
        candidates.sort(key=lambda c: (len(c["changes"]), round(c["total"], 2),
                                       c["payments"][0][0], len(c["payments"]), str(c["option_id"])))
        return candidates[0]


class OrchestratorAgent:
    def __init__(self, root: Path):
        self.root = root
        self.data_dir = root / "dataset"
        self.requests = read_csv(self.data_dir / "requests.csv")
        self.profiles = {r["user_id"]: r for r in read_csv(self.data_dir / "financial_profiles.csv")}
        self.raw_events = read_csv(self.data_dir / "financial_events.csv")
        self.options = read_csv(self.data_dir / "request_payment_options.csv")
        self.messages = read_csv(self.data_dir / "messages.csv")
        self.images = read_csv(self.data_dir / "images.csv")
        self.fx = ExchangeBook(read_csv(self.data_dir / "exchange_rates.csv"))
        self.evidence = EvidenceAgent(root, self.fx, self.raw_events, self.profiles, self.messages, self.images)
        self.forecaster = ForecastAgent(self.fx)
        self.verifier = SafetyVerifier()
        self.planner = PaymentPlannerAgent(self.verifier)
        self.options_by_request: dict[str, list[dict[str, str]]] = defaultdict(list)
        for o in self.options:
            self.options_by_request[o.get("request_id", "")].append(o)
        self.events_cache: dict[str, list[dict[str, Any]]] = {}

    def _user_events(self, request_date: date) -> list[dict[str, Any]]:
        key = request_date.isoformat()
        if key not in self.events_cache:
            self.events_cache[key] = self.evidence.resolve(request_date)
        return self.events_cache[key]

    def decide(self, request: dict[str, str]) -> dict[str, Any]:
        user = request.get("user_id", "")
        profile = self.profiles.get(user)
        if not profile:
            raise ValueError(f"No financial profile found for {user}")
        req_date = parse_date(request.get("request_date"))
        deadline = parse_date(request.get("desired_completion_date"))
        requested = as_float(request.get("requested_amount"))
        if not req_date or not deadline or requested is None or requested < 0:
            raise ValueError(f"Invalid request fields in {request.get('request_id')}")
        balance = as_float(profile.get("current_available_balance"), 0.0) or 0.0
        minimum = as_float(profile.get("minimum_balance_to_keep"), 0.0) or 0.0
        end = req_date + timedelta(days=90)
        events = [dict(e) for e in self._user_events(req_date)]
        events = self.evidence.apply_message_updates(events, request)
        flows, series = self.forecaster.build(request, profile, events)
        amount_safe = self.verifier.max_safe_today(requested, balance, minimum, req_date, end, flows)
        earliest = self.verifier.earliest_full_date(requested, balance, minimum, req_date, end, flows)
        options = self.options_by_request.get(request.get("request_id", ""), [])

        selected = self.planner.choose(self.planner.candidates(
            request, profile, options, balance, minimum, req_date, deadline, end,
            flows, amount_safe, earliest, ()))
        changes_used: list[str] = []
        if selected is None:
            actions = self.forecaster.change_candidates(series, profile)
            # Try up to three changes. Smaller combinations are preferred by the
            # final ranking; the shortlist is bounded to keep the run fast.
            for size in range(1, min(3, len(actions)) + 1):
                batch: list[dict[str, Any]] = []
                for combo in itertools.combinations(actions, size):
                    # Stopping and reducing one event are mutually exclusive.
                    if len({a.series_id for a in combo}) != len(combo):
                        continue
                    by_series = {a.series_id: a for a in combo}
                    changed_flows: list[CashFlow] = []
                    for f in flows:
                        action = by_series.get(f.series_id)
                        if not action or f.direction != "debit":
                            changed_flows.append(f)
                            continue
                        if action.kind == "stop":
                            continue
                        # A reduction changes a recurring event and future matched
                        # occurrences to the allowed minimum. It never alters a
                        # protected or unrelated one-time transaction.
                        if action.new_amount is not None:
                            current = -f.amount
                            new_amt = min(current, action.new_amount)
                            changed_flows.append(CashFlow(f.day, -new_amt, f.category, f.direction,
                                                         f.event_id, f.description, f.series_id, f.uncertain))
                    candidate_set = self.planner.candidates(
                        request, profile, options, balance, minimum, req_date, deadline, end,
                        changed_flows, amount_safe, earliest, tuple(combo))
                    batch.extend(candidate_set)
                chosen = self.planner.choose(batch)
                if chosen:
                    selected = chosen
                    changes_used = chosen["changes"]
                    break

        if selected:
            method = selected["method"]
            payments = selected["payments"]
            if method == "full_payment" and payments[0][0] == req_date and not changes_used:
                status = "affordable_now"
            elif method == "wait":
                status = "affordable_later"
            else:
                status = "affordable_with_plan"
            payment_plan = "|".join(f"{d.isoformat()}:{money(a)}" for d, a in payments)
            first = payments[0][0]
            cost = selected["total"]
            explanation = self._explain(profile, requested, amount_safe, minimum, method,
                                        payments, cost, selected.get("label", ""), bool(changes_used))
            spending = "|".join(changes_used) if changes_used else "none"
        else:
            method, status, payment_plan, spending = "not_recommended", "not_affordable", "none", "none"
            first = None
            if earliest and earliest > deadline:
                explanation = (f"The full amount is not forecast to be safe by the requested deadline ({deadline.isoformat()}); "
                               f"the first safe single-payment date is {earliest.isoformat()}, after the deadline. "
                               f"No eligible plan preserves the minimum balance of {money(minimum)} over 90 days.")
            else:
                explanation = (f"No eligible payment schedule completes by {deadline.isoformat()} while keeping the projected "
                               f"balance at or above the {money(minimum)} minimum throughout the 90-day forecast. "
                               f"Avoid committing to this expense now.")
        return {
            "request_id": request.get("request_id", ""),
            "amount_safe_to_pay": money(amount_safe),
            "affordability_status": status,
            "recommended_payment_method": method,
            "payment_plan": payment_plan,
            "earliest_date_for_full_payment": earliest.isoformat() if earliest else "",
            "spending_changes_needed": spending,
            "decision_explanation": explanation,
        }

    @staticmethod
    def _explain(profile: dict[str, str], requested: float, safe_today: float, minimum: float,
                 method: str, payments: list[tuple[date, float]], total: float,
                 label: str, has_changes: bool) -> str:
        currency = profile.get("home_currency", "")
        first, last = payments[0][0], payments[-1][0]
        min_text = f"{money(minimum)} {currency}".strip()
        if method == "full_payment":
            lead = f"Pay {money(requested)} {currency} in full on {first.isoformat()}".strip()
        elif method == "wait":
            lead = f"Wait until {first.isoformat()}, then pay {money(requested)} {currency} in full"
        elif method == "partial_payment":
            lead = f"Pay {money(payments[0][1])} {currency} now and {money(payments[1][1])} {currency} on {last.isoformat()}"
        else:
            lead = f"Use {len(payments)} supplied installments from {first.isoformat()} through {last.isoformat()}"
        tail = f"The 90-day forecast stays at or above the protected minimum of {min_text}."
        if has_changes:
            tail += " This plan depends on the listed permitted flexible-spending changes."
        if method == "installments" and total > requested + 0.01:
            tail += f" Total scheduled payments are {money(total)} {currency}, including financing cost."
        elif method == "partial_payment":
            tail += f" The full requested amount is completed by the deadline."
        else:
            tail += f" The maximum safe amount to pay today before optional changes is {money(safe_today)} {currency}."
        return f"{lead}. {tail}"

    def run(self) -> list[dict[str, Any]]:
        output = []
        for i, request in enumerate(self.requests, 1):
            try:
                output.append(self.decide(request))
            except Exception as exc:
                # Fail closed for a row with unusable input instead of inventing
                # capacity or omitting the request from the required output.
                output.append({
                    "request_id": request.get("request_id", ""),
                    "amount_safe_to_pay": "0", "affordability_status": "not_affordable",
                    "recommended_payment_method": "not_recommended", "payment_plan": "none",
                    "earliest_date_for_full_payment": "", "spending_changes_needed": "none",
                    "decision_explanation": f"Conservative fallback: required evidence could not be evaluated ({type(exc).__name__}). Do not commit until the record is reviewed.",
                })
            if i % 50 == 0 or i == len(self.requests):
                print(f"Processed {i}/{len(self.requests)} requests")
        return output


def validate_output(requests: list[dict[str, str]], output: list[dict[str, Any]],
                    options: list[dict[str, str]], events: list[dict[str, str]]) -> list[str]:
    errors: list[str] = []
    if len(requests) != len(output):
        errors.append(f"Row count mismatch: requests={len(requests)}, output={len(output)}")
    if [r.get("request_id") for r in requests] != [r.get("request_id") for r in output]:
        errors.append("Output request_id sequence does not match requests.csv")
    req_by_id = {r.get("request_id"): r for r in requests}
    allowed_option_ids = {o.get("payment_option_id") for o in options}
    event_by_id = {e.get("event_id"): e for e in events}
    for row in output:
        rid = row.get("request_id")
        req = req_by_id.get(rid, {})
        amount = as_float(row.get("amount_safe_to_pay"), -1.0)
        requested = as_float(req.get("requested_amount"), 0.0) or 0.0
        if amount is None or amount < -0.001 or amount > requested + 0.02:
            errors.append(f"{rid}: amount_safe_to_pay outside [0, requested_amount]")
        if row.get("affordability_status") not in ALLOWED_STATUSES:
            errors.append(f"{rid}: invalid affordability_status")
        if row.get("recommended_payment_method") not in ALLOWED_METHODS:
            errors.append(f"{rid}: invalid recommended_payment_method")
        if row.get("affordability_status") == "affordable_now":
            if row.get("earliest_date_for_full_payment") != req.get("request_date"):
                errors.append(f"{rid}: affordable_now must have earliest_date_for_full_payment=request_date")
        plan = row.get("payment_plan", "none")
        parsed = []
        if plan != "none":
            for token in plan.split("|"):
                try:
                    d, a = token.split(":", 1)
                    parsed.append((parse_date(d), as_float(a)))
                except Exception:
                    parsed.append((None, None))
            if any(d is None or a is None or a <= 0 for d, a in parsed):
                errors.append(f"{rid}: malformed payment_plan")
            elif [d for d, _ in parsed] != sorted(d for d, _ in parsed):
                errors.append(f"{rid}: payment_plan is not chronological")
        method = row.get("recommended_payment_method")
        status = row.get("affordability_status")
        if method == "not_recommended" and plan != "none":
            errors.append(f"{rid}: not_recommended must use payment_plan=none")
        if status == "affordable_later" and method != "wait":
            errors.append(f"{rid}: affordable_later must recommend wait")
        if status == "affordable_now" and method != "full_payment":
            errors.append(f"{rid}: affordable_now must recommend full_payment")
        if status == "affordable_with_plan" and method not in {"partial_payment", "installments", "full_payment"}:
            errors.append(f"{rid}: affordable_with_plan has an incompatible payment method")
        if method == "partial_payment":
            safe_value = as_float(row.get("amount_safe_to_pay"), 0.0) or 0.0
            target_amount = as_float(req.get("requested_amount"), 0.0) or 0.0
            earliest = parse_date(row.get("earliest_date_for_full_payment"))
            request_day = parse_date(req.get("request_date"))
            if len(parsed) != 2 or not earliest or not request_day:
                errors.append(f"{rid}: partial_payment must contain exactly two payments and an earliest date")
            elif (parsed[0][0] != request_day or abs((parsed[0][1] or 0)-safe_value) > 0.02 or
                  parsed[1][0] != earliest or abs((parsed[1][1] or 0)-(target_amount-safe_value)) > 0.02):
                errors.append(f"{rid}: partial_payment schedule does not match safe-now amount and remaining balance")
        changes = row.get("spending_changes_needed", "none")
        if changes != "none":
            for token in changes.split("|"):
                parts = token.split(":")
                event_id = parts[1] if len(parts) > 1 else ""
                event = event_by_id.get(event_id)
                if not event:
                    errors.append(f"{rid}: spending change references unknown event {event_id}")
                elif (event.get("flexibility", "fixed").lower() not in {"stoppable", "reducible", "flexible", "adjustable"}):
                    errors.append(f"{rid}: spending change references non-flexible event {event_id}")
        if row.get("recommended_payment_method") == "installments":
            # The exact option id is retained in the explanation-free planner; check
            # plan dates/amounts against all supplied options for this request.
            valid = False
            for opt in options:
                if opt.get("request_id") != rid or opt.get("payment_method", "").lower() != "installments":
                    continue
                first = parse_date(opt.get("first_payment_date"))
                n = int(as_float(opt.get("number_of_payments"), 0) or 0)
                amt = as_float(opt.get("payment_amount"), 0.0) or 0.0
                freq = int(as_float(opt.get("payment_frequency_days"), 0) or 0)
                if first and n > 0:
                    expected = [(first + timedelta(days=i * freq), round(amt, 2)) for i in range(n)]
                    if len(parsed) == n and all(d1 == d2 and abs((a1 or 0) - a2) <= 0.02 for (d1, a1), (d2, a2) in zip(parsed, expected)):
                        valid = True
                        break
            if not valid:
                errors.append(f"{rid}: installment plan does not exactly match a supplied option")
    return errors


def run_pipeline(root: Path, output_path: Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    agent = OrchestratorAgent(root)
    output = agent.run()
    out = output_path or (root / "output.csv")
    write_csv(out, output)
    errors = validate_output(agent.requests, output, agent.options, agent.raw_events)
    report = root / "code" / "evaluation" / "evaluation_report.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    counts = defaultdict(int)
    for row in output:
        counts[row["affordability_status"]] += 1
    report.write_text(
        "# Evaluation report\n\n"
        f"- Run timestamp: **{datetime.now().astimezone().isoformat(timespec='seconds')}**\n"
        f"- Requests processed: **{len(agent.requests)}**\n"
        f"- Output rows written: **{len(output)}**\n"
        f"- Status distribution: `{dict(counts)}`\n"
        f"- Structural validation: **{'PASS' if not errors else 'FAIL'}**\n"
        f"- Validation errors: **{len(errors)}**\n\n"
        + ("All structural checks passed. This is not a guarantee of hidden-ground-truth accuracy.\n" if not errors else "\n".join(f"- {x}" for x in errors))
        + "\n\nThe sample benchmark compares generated decisions with the public sample labels and is run separately by `python code/evaluate.py`.\n",
        encoding="utf-8",
    )
    # The challenge explicitly requires a usage report for the run that created
    # output.csv. This engine uses no hosted models, so usage is zero and factual.
    usage = report.parent / "usage_report.md"
    usage.write_text(
        "# Model and token usage report\n\n"
        f"- Full-dataset run timestamp: **{datetime.now().astimezone().isoformat(timespec='seconds')}**\n"
        f"- Requests in dataset: **{len(agent.requests)}**\n"
        f"- Output rows written: **{len(output)}**\n"
        f"- Structural validation: **{'PASS' if not errors else 'FAIL'}**\n\n"
        "| Metric | Actual usage |\n|---|---:|\n"
        "| Runtime model provider | None — local deterministic Python |\n"
        "| Runtime model name | None |\n"
        "| Hosted model calls | 0 |\n"
        "| Input tokens | 0 |\n"
        "| Output tokens | 0 |\n"
        "| Total tokens | 0 |\n"
        "| Average tokens per request | 0 |\n"
        "| Estimated model API cost | $0.00 total; $0.00 per request |\n\n"
        "Optional image OCR, when installed, uses local Tesseract and does not call a hosted model. No API key, paid model, external banking service, or live FX service is used.\n",
        encoding="utf-8",
    )
    return output, errors


def evaluate_samples(root: Path) -> dict[str, Any]:
    sample_path = root / "dataset" / "sample_requests.csv"
    if not sample_path.exists():
        return {"available": False, "reason": "dataset/sample_requests.csv not found"}
    samples = read_csv(sample_path)
    agent = OrchestratorAgent(root)
    keys = ["affordability_status", "recommended_payment_method", "payment_plan", "earliest_date_for_full_payment", "spending_changes_needed"]
    metrics = {k: 0 for k in keys}
    exact_amount = 0
    amount_errors = []
    for row in samples:
        pred = agent.decide(row)
        for k in keys:
            if str(pred.get(k, "")) == str(row.get(k, "")):
                metrics[k] += 1
        a, b = as_float(pred.get("amount_safe_to_pay"), 0.0) or 0.0, as_float(row.get("amount_safe_to_pay"), 0.0) or 0.0
        if abs(a - b) <= 0.02:
            exact_amount += 1
        amount_errors.append(abs(a-b))
    result = {"available": True, "sample_count": len(samples), "exact_match_counts": metrics,
              "amount_exact_within_0_02": exact_amount,
              "mean_absolute_amount_error": round(statistics.mean(amount_errors), 2) if amount_errors else 0.0}
    eval_path = root / "code" / "evaluation" / "sample_benchmark.md"
    lines = ["# Public sample benchmark", "", f"- Samples: **{len(samples)}**", "",
             "| Field | Exact matches | Accuracy |", "|---|---:|---:|"]
    for k, n in metrics.items():
        lines.append(f"| `{k}` | {n}/{len(samples)} | {n / max(1, len(samples)):.1%} |")
    lines += [f"| `amount_safe_to_pay` (±0.02) | {exact_amount}/{len(samples)} | {exact_amount / max(1, len(samples)):.1%} |",
              "", f"Mean absolute amount error: **{result['mean_absolute_amount_error']}**.",
              "", "The public sample is a small sanity benchmark, not hidden-test ground truth."]
    eval_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result
