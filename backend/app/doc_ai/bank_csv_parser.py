from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel

from app.tax_engine.calculator import ZERO, q2

_BANK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Meezan Bank", re.compile(r"\bMEEZAN\b|\bMEZN\b", re.I)),
    ("HBL", re.compile(r"\bHABIB\s+BANK\b|\bHBL\b|\bHABB\b", re.I)),
    ("UBL", re.compile(r"\bUNITED\s+BANK\b|\bUBL\b|\bUNIL\b", re.I)),
    ("Bank Alfalah", re.compile(r"\bALFALAH\b|\bBAFL\b|\bALFH\b", re.I)),
    ("MCB", re.compile(r"\bMCB\b|\bMUCB\b", re.I)),
    ("Standard Chartered PK", re.compile(r"\bSTANDARD\s+CHARTERED\b|\bSCB\b", re.I)),
    ("Faysal Bank", re.compile(r"\bFAYSAL\b|\bFAYS\b", re.I)),
    ("SadaPay", re.compile(r"\bSADAPAY\b|\bSADA\b", re.I)),
    ("NayaPay", re.compile(r"\bNAYAPAY\b|\bNAYA\b", re.I)),
    ("JazzCash", re.compile(r"\bJAZZCASH\b", re.I)),
    ("EasyPaisa", re.compile(r"\bEASYPAISA\b|\bTELENOR\s+MICROFINANCE\b", re.I)),
    ("Payoneer", re.compile(r"\bPAYONEER\b", re.I)),
)

_SBP_CODE_RE = re.compile(r"\b(9186|9185|9471)\b")
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d %b %Y",
    "%d %B %Y",
    "%m/%d/%Y",
)


class ParsedBankTx(BaseModel):
    tx_date: date
    bank_or_wallet: str
    raw_narration: str
    amount_pkr: Decimal
    direction: Literal["CREDIT", "DEBIT"]
    wht_amount_pkr: Decimal = ZERO
    sbp_purpose_code: str | None = None
    running_balance_pkr: Decimal | None = None


class BankCSVParseResult(BaseModel):
    detected_bank: str
    transactions: list[ParsedBankTx]
    arithmetic_valid: bool
    arithmetic_issues: list[str]
    skipped_rows: int


def _detect_bank_name(preamble_text: str, default_bank: str) -> str:
    if default_bank and default_bank.strip().lower() not in {"unknown", "auto", ""}:
        return default_bank.strip()
    for bank_name, pat in _BANK_PATTERNS:
        if pat.search(preamble_text):
            return bank_name
    return default_bank.strip() if default_bank and default_bank.strip() else "Unknown"


def _parse_date(val: str) -> date | None:
    cleaned = val.strip().split("T")[0].split(" ")[0] if "T" in val else val.strip()
    for candidate in (cleaned, val.strip()):
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(candidate, fmt).date()
            except ValueError:
                continue
    return None


def _parse_amount(val: str | None) -> Decimal | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in {"-", "--", "N/A", "na", "null", "None"}:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    s = re.sub(r"(?i)(?:pkr|rs\.?)", "", s).replace(",", "").strip()
    if not s:
        return None
    try:
        d = Decimal(s)
        return q2(-d if neg else d)
    except InvalidOperation:
        return None


def _norm_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _find_col(headers: list[str], candidates: tuple[str, ...]) -> int | None:
    normed = [_norm_col(h) for h in headers]
    for cand in candidates:
        for idx, h in enumerate(normed):
            if h == cand or cand in h:
                return idx
    return None


def parse_bank_csv(
    csv_text: str,
    *,
    default_bank: str = "Unknown",
    filename: str = "",
    max_rows: int = 5000,
) -> BankCSVParseResult:
    """Parses Pakistani bank/wallet CSV statements and audits running-balance arithmetic."""
    all_rows = list(csv.reader(io.StringIO(csv_text)))
    non_empty = [r for r in all_rows if any(c.strip() for c in r)]
    if not non_empty:
        raise ValueError("CSV contains no readable rows.")

    header_idx: int | None = None
    for idx, row in enumerate(non_empty[:12]):
        cols_norm = {_norm_col(c) for c in row if c.strip()}
        has_date = any("date" in c for c in cols_norm)
        has_desc = any(k in c for c in cols_norm for k in ("narration", "description", "particular", "detail", "memo", "remark"))
        has_amt = any(k in c for c in cols_norm for k in ("amount", "debit", "credit", "withdrawal", "deposit"))
        if has_date and has_desc and has_amt:
            header_idx = idx
            break

    if header_idx is None:
        raise ValueError(
            "Unable to locate bank CSV header row (expected Date, Narration/Description, and Debit/Credit or Amount columns)."
        )

    data_row_count = len(non_empty) - (header_idx + 1)
    if data_row_count > max_rows:
        raise ValueError(f"Bank CSV exceeds maximum supported row limit ({max_rows:,} rows).")

    preamble = " ".join(" ".join(r) for r in non_empty[:header_idx]) + " " + (filename or "")
    detected_bank = _detect_bank_name(preamble, default_bank)

    headers = non_empty[header_idx]
    date_i = _find_col(headers, ("tx_date", "transaction_date", "value_date", "posting_date", "date"))
    narr_i = _find_col(headers, ("raw_narration", "narration", "description", "particulars", "details", "remarks", "memo"))
    debit_i = _find_col(headers, ("debit", "withdrawal", "dr", "paid_out", "outflow"))
    credit_i = _find_col(headers, ("credit", "deposit", "cr", "paid_in", "inflow"))
    amt_i = _find_col(headers, ("amount_pkr", "amount", "tx_amount"))
    dir_i = _find_col(headers, ("direction", "type", "dr_cr", "drcr"))
    bal_i = _find_col(headers, ("running_balance", "balance", "closing_balance", "bal"))
    wht_i = _find_col(headers, ("wht_amount", "wht", "tax_deducted", "tax"))
    sbp_i = _find_col(headers, ("sbp_purpose_code", "purpose_code", "sbp_code"))

    if date_i is None or narr_i is None:
        raise ValueError("Bank CSV header missing required Date or Narration/Description column.")

    parsed: list[ParsedBankTx] = []
    skipped = 0

    for row in non_empty[header_idx + 1:]:
        if max(date_i, narr_i) >= len(row):
            skipped += 1
            continue
        tx_date = _parse_date(row[date_i])
        narration = row[narr_i].strip()
        if tx_date is None or not narration:
            skipped += 1
            continue

        amount: Decimal | None = None
        direction: Literal["CREDIT", "DEBIT"] | None = None

        dr_val = _parse_amount(row[debit_i]) if debit_i is not None and debit_i < len(row) else None
        cr_val = _parse_amount(row[credit_i]) if credit_i is not None and credit_i < len(row) else None
        if cr_val is not None and abs(cr_val) > ZERO:
            amount = q2(abs(cr_val))
            direction = "CREDIT"
        elif dr_val is not None and abs(dr_val) > ZERO:
            amount = q2(abs(dr_val))
            direction = "DEBIT"
        elif amt_i is not None and amt_i < len(row):
            raw_amt = _parse_amount(row[amt_i])
            if raw_amt is not None and raw_amt != ZERO:
                amount = q2(abs(raw_amt))
                if dir_i is not None and dir_i < len(row):
                    d_str = row[dir_i].strip().upper()
                    if d_str in {"CR", "CREDIT", "C", "IN", "DEPOSIT"}:
                        direction = "CREDIT"
                    elif d_str in {"DR", "DEBIT", "D", "OUT", "WITHDRAWAL"}:
                        direction = "DEBIT"
                if direction is None:
                    direction = "CREDIT" if raw_amt > ZERO else "DEBIT"

        if amount is None or direction is None or amount <= ZERO:
            skipped += 1
            continue

        wht_val = _parse_amount(row[wht_i]) if wht_i is not None and wht_i < len(row) else None
        bal_val = _parse_amount(row[bal_i]) if bal_i is not None and bal_i < len(row) else None
        sbp_code = row[sbp_i].strip() if sbp_i is not None and sbp_i < len(row) and row[sbp_i].strip() else None
        if not sbp_code:
            m_sbp = _SBP_CODE_RE.search(narration)
            if m_sbp:
                sbp_code = m_sbp.group(1)

        parsed.append(
            ParsedBankTx(
                tx_date=tx_date,
                bank_or_wallet=detected_bank,
                raw_narration=narration,
                amount_pkr=amount,
                direction=direction,
                wht_amount_pkr=q2(abs(wht_val)) if wht_val is not None else ZERO,
                sbp_purpose_code=sbp_code,
                running_balance_pkr=bal_val,
            )
        )

    if not parsed:
        raise ValueError("No valid financial transactions were extracted from the CSV file.")

    # Running balance consistency validation (supports oldest-first and newest-first exports)
    issues: list[str] = []
    bal_pairs = [(i, tx) for i, tx in enumerate(parsed) if tx.running_balance_pkr is not None]
    if len(bal_pairs) >= 2:
        asc_ok = 0
        desc_ok = 0
        for p_idx in range(1, len(bal_pairs)):
            prev_i, prev_tx = bal_pairs[p_idx - 1]
            cur_i, cur_tx = bal_pairs[p_idx]
            if cur_i != prev_i + 1:
                continue
            cur_signed = cur_tx.amount_pkr if cur_tx.direction == "CREDIT" else -cur_tx.amount_pkr
            prev_signed = prev_tx.amount_pkr if prev_tx.direction == "CREDIT" else -prev_tx.amount_pkr
            if abs((prev_tx.running_balance_pkr + cur_signed) - cur_tx.running_balance_pkr) <= Decimal("1.00"):  # type: ignore[operator]
                asc_ok += 1
            if abs((cur_tx.running_balance_pkr + prev_signed) - prev_tx.running_balance_pkr) <= Decimal("1.00"):  # type: ignore[operator]
                desc_ok += 1

        reverse_order = desc_ok > asc_ok
        for p_idx in range(1, len(bal_pairs)):
            prev_i, prev_tx = bal_pairs[p_idx - 1]
            cur_i, cur_tx = bal_pairs[p_idx]
            if cur_i != prev_i + 1:
                continue
            assert prev_tx.running_balance_pkr is not None and cur_tx.running_balance_pkr is not None
            if not reverse_order:
                signed = cur_tx.amount_pkr if cur_tx.direction == "CREDIT" else -cur_tx.amount_pkr
                expected = q2(prev_tx.running_balance_pkr + signed)
                diff = abs(expected - cur_tx.running_balance_pkr)
                if diff > Decimal("1.00"):
                    issues.append(
                        f"Row {cur_i + 1} ({cur_tx.tx_date}): expected running balance Rs {expected:,.2f} "
                        f"(prev {prev_tx.running_balance_pkr:,.2f} {'+' if signed >= 0 else '-'} {abs(signed):,.2f}), "
                        f"got Rs {cur_tx.running_balance_pkr:,.2f} (diff Rs {diff:,.2f})."
                    )
            else:
                signed = prev_tx.amount_pkr if prev_tx.direction == "CREDIT" else -prev_tx.amount_pkr
                expected = q2(cur_tx.running_balance_pkr + signed)
                diff = abs(expected - prev_tx.running_balance_pkr)
                if diff > Decimal("1.00"):
                    issues.append(
                        f"Row {prev_i + 1} ({prev_tx.tx_date}): reverse-order balance mismatch "
                        f"(expected Rs {expected:,.2f}, got Rs {prev_tx.running_balance_pkr:,.2f}, diff Rs {diff:,.2f})."
                    )

    return BankCSVParseResult(
        detected_bank=detected_bank,
        transactions=parsed,
        arithmetic_valid=len(issues) == 0,
        arithmetic_issues=issues,
        skipped_rows=skipped,
    )
