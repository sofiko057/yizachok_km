"""Rule engine: timeline, daily allowances, EUR conversion and checks.

No AI here — everything is deterministic and explainable, so the accountant
can trace each number. Allowance rules are a simplified prototype of
Slovak Act 283/2002 (see config/rates.json; values are placeholders).
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .currency import to_eur
from .models import TRANSPORT_TYPES, Document, Trip

RATES = json.loads((Path(__file__).parent / "config" / "rates.json").read_text())
CONFIDENCE_THRESHOLD = 0.75
REQUIRED_EXPENSE_FIELDS = ("date", "amount", "currency")
CATEGORY = {
    "train_ticket": "Transport", "bus_ticket": "Transport", "flight_ticket": "Transport",
    "taxi": "Local transport", "public_transport": "Local transport", "parking": "Parking", "fuel": "Fuel", "hotel_booking": "Accommodation",
    "meal": "Meals", "other": "Other", "note": "Other",
}


def _dt(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def _usable(docs: list[Document]) -> list[Document]:
    return [d for d in docs if d.extraction is not None]


# ---------------------------------------------------------------- timeline
def transport_legs(docs: list[Document]) -> list[Document]:
    legs = [d for d in _usable(docs) if d.extraction.fields.doc_type in TRANSPORT_TYPES
            and _dt(d.extraction.fields.departure_datetime)]
    return sorted(legs, key=lambda d: _dt(d.extraction.fields.departure_datetime))


def presence_segments(trip: Trip, legs: list[Document]) -> list[tuple[datetime, datetime, str]]:
    """Where the employee was, as (from, to, country) intervals.

    Simplification: time spent travelling on a cross-border leg is counted to the
    foreign country of that leg.
    """
    home = trip.info.home_country
    start, end = _dt(trip.info.start), _dt(trip.info.end)
    segs: list[tuple[datetime, datetime, str]] = []
    cursor, country = start, home
    for leg in legs:
        f = leg.extraction.fields
        dep, arr = _dt(f.departure_datetime), _dt(f.arrival_datetime)
        if not dep or not arr or arr <= dep:
            continue
        if cursor and dep > cursor:
            segs.append((cursor, dep, country))
        if f.from_country == home:
            travel_country = f.to_country
        elif f.to_country == home:
            travel_country = f.from_country
        else:
            travel_country = f.to_country
        seg_start = max(dep, cursor) if cursor else dep
        segs.append((seg_start, arr, travel_country or country))
        cursor, country = arr, f.to_country or country
    if cursor and end and end > cursor:
        segs.append((cursor, end, country))
    return segs


def hours_per_day(segs) -> dict[tuple[str, str], float]:
    out: dict[tuple[str, str], float] = defaultdict(float)
    for a, b, country in segs:
        t = a
        while t < b:
            midnight = datetime.combine(t.date() + timedelta(days=1), datetime.min.time())
            nxt = min(b, midnight)
            out[(t.date().isoformat(), country)] += (nxt - t).total_seconds() / 3600
            t = nxt
    return out


# ---------------------------------------------------------------- allowances
def _domestic(hours: float) -> float:
    for tier in RATES["domestic_eur"]:
        if tier["min_hours"] <= hours < tier["max_hours"] or (hours >= 24 and tier["max_hours"] == 24):
            return tier["amount"]
    return 0.0


def _foreign_pct(hours: float) -> float:
    for tier in RATES["foreign_tiers"]:
        if hours <= tier["max_hours"]:
            return tier["pct"]
    return 1.0


def allowances(trip: Trip, docs: list[Document]) -> tuple[list[dict], list[str]]:
    home = trip.info.home_country
    problems: list[str] = []
    hours = hours_per_day(presence_segments(trip, transport_legs(docs)))
    lines: list[dict] = []
    for (day, country), h in sorted(hours.items()):
        h = round(h, 2)
        if country == home:
            base = _domestic(h)
            if base == 0:
                continue
            lines.append({"date": day, "country": country, "hours": h, "full_rate": RATES["domestic_eur"][-1]["amount"],
                          "base": base, "pct": None, "currency": "EUR", "reductions": [], "kind": "domestic"})
        else:
            rate = RATES["foreign_daily"].get(country)
            if not rate:
                problems.append(f"No foreign allowance rate configured for country {country}.")
                continue
            pct = _foreign_pct(h)
            lines.append({"date": day, "country": country, "hours": h, "full_rate": rate["amount"],
                          "base": round(rate["amount"] * pct, 2), "pct": pct, "currency": rate["currency"],
                          "reductions": [], "kind": "foreign"})

    # meals provided free of charge reduce the allowance (breakfast in hotel price)
    for d in _usable(docs):
        f = d.extraction.fields
        if f.doc_type != "hotel_booking" or not f.breakfast_included:
            continue
        ci, co = _dt(f.check_in), _dt(f.check_out)
        if not ci or not co:
            continue
        day = ci.date() + timedelta(days=1)
        while day <= co.date():
            line = next((l for l in lines if l["date"] == day.isoformat() and l["country"] == (f.country or l["country"])), None)
            if line:
                cut = round(line["full_rate"] * RATES["meal_reduction_pct"]["breakfast"], 2)
                line["reductions"].append({"reason": f"Breakfast included ({f.vendor or 'hotel'})", "amount": cut})
            else:
                problems.append(f"Breakfast on {day} could not be matched to an allowance day.")
            day += timedelta(days=1)

    for l in lines:
        amount = max(0.0, l["base"] - sum(r["amount"] for r in l["reductions"]))
        l["amount"] = round(amount, 2)
        conv = to_eur(amount, l["currency"], l["date"])
        l["eur"] = conv["eur"]
    return lines, problems


# ---------------------------------------------------------------- expenses
def expense_lines(trip: Trip, docs: list[Document]) -> list[dict]:
    lines = []
    for d in _usable(docs):
        f = d.extraction.fields
        if f.amount is None or not f.currency or not f.date:
            continue
        status = "ok"
        if f.doc_type == "meal" and not d.reimbursable:
            status = "excluded"
        elif not f.has_receipt:
            status = "statement" if f"missing_receipt:{d.id}" in trip.explanations else "on_hold"
        line = {"doc_id": d.id, "filename": d.filename, "date": f.date, "category": CATEGORY.get(f.doc_type, "Other"),
                "doc_type": f.doc_type, "vendor": f.vendor, "description": f.description, "amount": f.amount,
                "currency": f.currency.upper(), "status": status, "verified": d.status == "verified"}
        try:
            line.update(to_eur(f.amount, f.currency, f.date))
        except ValueError as e:
            line.update({"eur": None, "rate": None, "rate_date": None, "source": str(e)})
        lines.append(line)
    return sorted(lines, key=lambda l: l["date"])


# ---------------------------------------------------------------- checks
def issues(trip: Trip, docs: list[Document], exp_lines: list[dict], allowance_problems: list[str]) -> list[dict]:
    out: list[dict] = []
    home = trip.info.home_country

    def add(id, severity, title, detail, action, resolved=False, doc_id=None, data=None):
        out.append({"id": id, "severity": severity, "title": title, "detail": detail, "action": action,
                    "resolved": resolved, "doc_id": doc_id, "data": data or {}})

    if not trip.info.start or not trip.info.end:
        add("trip_dates", "error", "Trip start/end missing", "Enter when the trip started and ended.", "trip")

    for d in docs:
        if d.status == "failed":
            add(f"failed:{d.id}", "error", f"AI could not read {d.filename}",
                (d.error or "Extraction failed.") + " Enter the fields manually.", "edit", doc_id=d.id)
            continue
        if d.extraction is None:
            continue
        f = d.extraction.fields
        verified = d.status == "verified"
        if d.extraction.confidence < CONFIDENCE_THRESHOLD or d.extraction.uncertain_fields:
            fields = ", ".join(d.extraction.uncertain_fields) or "all fields"
            add(f"low_conf:{d.id}", "warning", f"Check {d.filename}",
                f"AI is not sure about: {fields}. " + " ".join(d.extraction.notes), "edit", verified, d.id)
        if f.doc_type != "note":
            missing = [k for k in REQUIRED_EXPENSE_FIELDS if getattr(f, k) in (None, "")]
            if missing:
                add(f"missing_fields:{d.id}", "error", f"Missing data in {d.filename}",
                    "Required: " + ", ".join(missing), "edit", doc_id=d.id)
        if not f.has_receipt and f.amount is not None:
            iid = f"missing_receipt:{d.id}"
            add(iid, "error", f"No receipt for {CATEGORY.get(f.doc_type, 'expense').lower()} {f.amount:g} {f.currency or ''}",
                "Only a note mentions this expense. Upload the receipt or accept a statement in lieu of receipt.",
                "explain", iid in trip.explanations, d.id,
                {"date": f.date, "amount": f.amount, "currency": f.currency, "description": f.description,
                 "vendor": f.vendor, "city": f.city})
        if f.doc_type == "meal":
            add(f"meal:{d.id}", "warning", f"Meal receipt {f.amount or ''} {f.currency or ''}",
                "Meals are normally covered by the daily allowance. Mark it as client hospitality to claim it, "
                "or keep it excluded.", "decide", d.reimbursable is not None, d.id)
        start, end = _dt(trip.info.start), _dt(trip.info.end)
        if f.date and start and end and not (start.date().isoformat() <= f.date <= end.date().isoformat()):
            add(f"out_of_range:{d.id}", "warning", f"{d.filename} is dated outside the trip",
                f"Document date {f.date}, trip {start.date()}–{end.date()}.", "edit", verified, d.id)

    legs = transport_legs(docs)
    if docs and not legs:
        add("no_transport", "error", "No travel tickets found", "Upload the tickets for the journey.", "upload")
    if legs:
        first, last = legs[0].extraction.fields, legs[-1].extraction.fields
        if first.from_country and first.from_country != home:
            add("outbound", "warning", "Outbound journey not documented",
                f"First ticket starts in {first.from_city or first.from_country}, not in {trip.info.home_city}.", "upload")
        if last.to_country and last.to_country != home:
            add("return", "error", "Return journey not documented",
                f"Last ticket ends in {last.to_city or last.to_country}. Upload the ticket back to {trip.info.home_city}.", "upload")
        for a, b in zip(legs, legs[1:]):
            fa, fb = a.extraction.fields, b.extraction.fields
            if fa.to_city and fb.from_city and fa.to_city.lower() != fb.from_city.lower():
                add(f"gap:{a.id}:{b.id}", "warning", f"Gap in route: {fa.to_city} → {fb.from_city}",
                    "No ticket connects these places. Upload it or confirm it was not paid by you.", "upload")

    start, end = _dt(trip.info.start), _dt(trip.info.end)
    if start and end:
        trip_nights = (end.date() - start.date()).days
        hotel_nights = sum((d.extraction.fields.nights or 0) for d in _usable(docs)
                           if d.extraction.fields.doc_type == "hotel_booking")
        if trip_nights > hotel_nights:
            add("nights", "warning", "Accommodation missing for some nights",
                f"Trip has {trip_nights} night(s), hotel documents cover {hotel_nights}.", "upload")

    seen: dict[tuple, str] = {}
    for l in exp_lines:
        key = (l["doc_type"], l["date"], l["amount"], l["currency"])
        if key in seen:
            add(f"dup:{l['doc_id']}", "warning", f"Possible duplicate: {l['filename']}",
                f"Same type, date and amount as {seen[key]}.", "edit", doc_id=l["doc_id"])
        seen[key] = l["filename"]
        if l["eur"] is None:
            add(f"rate:{l['doc_id']}", "error", f"No exchange rate for {l['currency']}", l["source"], "edit",
                doc_id=l["doc_id"])

    for i, p in enumerate(allowance_problems):
        add(f"allowance:{i}", "warning", "Allowance calculation note", p, "none")
    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(out, key=lambda x: (x["resolved"], order[x["severity"]]))


# ---------------------------------------------------------------- summary
def analyse(trip: Trip) -> dict:
    docs = list(trip.documents.values())
    exp = expense_lines(trip, docs)
    allow, problems = allowances(trip, docs)
    iss = issues(trip, docs, exp, problems)

    claimed = [l for l in exp if l["status"] in ("ok", "statement") and l["eur"] is not None]
    expenses_eur = round(sum(l["eur"] for l in claimed), 2)
    allowance_eur = round(sum(l["eur"] for l in allow), 2)

    timeline = []
    for d in _usable(docs):
        f = d.extraction.fields
        when = f.departure_datetime or (f.check_in and f.check_in + "T15:00") or (f.date and f.date + "T12:00")
        if when:
            timeline.append({"at": when, "end": f.arrival_datetime or (f.check_out and f.check_out + "T10:00"),
                             "doc_id": d.id, "doc_type": f.doc_type, "title": f.vendor or d.filename,
                             "place": (f"{f.from_city} → {f.to_city}" if f.from_city else f.city),
                             "has_receipt": f.has_receipt})
    timeline.sort(key=lambda t: t["at"])

    unresolved_errors = [i for i in iss if i["severity"] == "error" and not i["resolved"]]
    unverified = [d.id for d in docs if d.status != "verified"]
    ready = bool(docs) and not unresolved_errors and not unverified

    now = time.time()
    auto_filled = sum(
        sum(1 for k, v in d.original_fields.model_dump().items()
            if v not in (None, "", False) and k not in ("doc_type", "has_receipt", "description"))
        for d in docs if d.original_fields and d.source != "manual")
    metrics = {
        "documents": len(docs),
        "auto_filled_fields": auto_filled,
        "human_edits": sum(len(d.edited_fields) for d in docs),
        "manual_documents": sum(1 for d in docs if d.source == "manual"),
        "issues_found": len(iss),
        "elapsed_seconds": round((trip.report_at or now) - trip.first_upload_at) if trip.first_upload_at else None,
    }
    return {
        "timeline": timeline,
        "expenses": exp,
        "allowances": allow,
        "issues": iss,
        "totals": {"expenses_eur": expenses_eur, "allowances_eur": allowance_eur,
                   "total_eur": round(expenses_eur + allowance_eur, 2),
                   "on_hold_eur": round(sum(l["eur"] or 0 for l in exp if l["status"] == "on_hold"), 2),
                   "excluded_eur": round(sum(l["eur"] or 0 for l in exp if l["status"] == "excluded"), 2)},
        "ready": ready,
        "blocking": {"errors": len(unresolved_errors), "unverified_documents": len(unverified)},
        "metrics": metrics,
        "rates_status": RATES["_status"],
    }
