from __future__ import annotations

import csv
import random
from datetime import date
from pathlib import Path

from ml.data_gen.schema import CATEGORY_TO_TAX_SECTION, TAX_CATEGORIES

# Strictly disjoint banks, merchants, employers, Roman-Urdu phrasing & OCR corruption
OOD_BANKS = ["Soneri Bank", "JS Bank", "BankIslami", "Zindigi", "UPaisa", "Askari Bank"]
OOD_EMPLOYERS = ["CONFIZ LTD", "CONTOUR TECH", "DEVSINC", "FOLIO3 CORP", "MARI PETROLEUM", "LUCKY CEMENT"]
OOD_CLIENTS = ["GUL AHMED", "SAPPHIRE TEXTILE", "BAYER LIFE", "TPL CORP", "MILLAT TRACTORS"]
OOD_BIZ = ["HETZNER CLOUD", "DIGITALOCEAN", "LINODE SERVER", "JETBRAINS TOOLS", "KICKSTART SPACE", "MACBOOK REPAIR"]
OOD_LIVING = ["CHASE UP", "JALAL SONS", "BYKEA RIDE", "SAVOUR FOODS", "SHIFA HOSPITAL", "BROADWAY PIZZA"]
OOD_NPOS = ["ALKHIDMAT ORG", "INDUS HOSPITAL", "TCF CITIZENS", "CHIPPA TRUST"]
OOD_VPS = ["ABL PENSION SCHEME", "JS RETIREMENT SAVINGS", "ATLAS PENSION TRUST"]
OOD_UTILITY = ["GEPCO", "FESCO", "PESCO", "QESCO", "HESCO", "SEPCO", "TESCO"]
OOD_TELCO = ["TRANSWORLD HOME", "CYBERNET", "OPTIX FIBER", "SCO TELECOM", "ONIC MOBILE", "WORLDCALL"]
OOD_FX = ["PYNR-USD", "TOPTAL-ESC", "UPWK-ESC", "FVRR-OUT", "REM-SWIFT", "XFER-EUR"]
OOD_CREATOR = ["YOUTB-ADSNSE", "IG-REELS-PAY", "TWITCH-PAY", "RUMBLE-REV", "SUBSTACK-CR"]


def _corrupt_ocr(rng: random.Random, text: str) -> str:
    # Apply realistic bank truncation + OCR confusion (0/O, 1/I, 5/S)
    if rng.random() < 0.40 and len(text) > 22:
        text = text[: rng.randint(18, len(text) - 3)]
    chars = list(text)
    if rng.random() < 0.45:
        swaps = {"O": "0", "I": "1", "S": "5", "0": "O"}
        for idx, ch in enumerate(chars):
            if ch in swaps and rng.random() < 0.16:
                chars[idx] = swaps[ch]
    out = "".join(chars)
    if rng.random() < 0.30:
        out = out.lower()
    return out


def generate_ood_stress_set(
    output_path: str | Path,
    *,
    num_rows: int = 5000,
    seed: int = 9999,
) -> Path:
    rng = random.Random(seed)
    rows: list[dict[str, object]] = []

    # Balanced sampling across all 12 categories
    for i in range(num_rows):
        cat = TAX_CATEGORIES[i % len(TAX_CATEGORIES)]
        bank = rng.choice(OOD_BANKS)
        ref = f"{rng.randint(10000, 99999)}"
        day = rng.randint(1, 28)
        m = rng.randint(1, 12)
        d = date(2026, m, day).isoformat()

        if cat == "SALARY":
            amt = round(rng.uniform(80_000, 750_000), 2)
            nar = rng.choices([
                f"RAAST-SAL-{rng.choice(OOD_EMPLOYERS)} MONTHLY {ref}",
                f"EMP PAYROLL DEP {rng.choice(OOD_EMPLOYERS)} NET {ref}",
                f"MONTHLY STAFF PAYROLL {rng.choice(OOD_EMPLOYERS)} CR {ref}",
                f"NET SALARY REMUNERATION {rng.choice(OOD_EMPLOYERS)} {ref}",
                f"TANKHWAH MAHANA {rng.choice(OOD_EMPLOYERS)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "CREDIT"
        elif cat == "IT_EXPORT_FX_154A":
            amt = round(rng.uniform(140_000, 1_800_000), 2)
            nar = rng.choices([
                f"{rng.choice(OOD_FX)} FREELANCE INWARD REMIT {ref}",
                f"FX PROCEEDS {rng.choice(OOD_FX)} SOFTWARE EXP {ref}",
                f"USD REALIZATION {rng.choice(OOD_FX)} ITES EXPORT {ref}",
                f"SBP-9186 {rng.choice(OOD_FX)} EXPORT PRC CR {ref}",
                f"BAHR SE PAYMENT {rng.choice(OOD_FX)} IT-9186 {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "CREDIT"
        elif cat == "CREATOR_INCOME_154B":
            amt = round(rng.uniform(90_000, 900_000), 2)
            nar = rng.choices([
                f"ADSNSE*YT PAYOUT VIDEO MONETIZTN {ref}",
                f"INFLUENCER SPONSOR PAYOUT {rng.choice(OOD_CREATOR)} {ref}",
                f"SOCIAL MEDIA CR {rng.choice(OOD_CREATOR)} MIN TAX {ref}",
                f"DIGITAL CREATOR REVENUE {rng.choice(OOD_CREATOR)} {ref}",
                f"YOUTUBE AD KI AAMDAN {rng.choice(OOD_CREATOR)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "CREDIT"
        elif cat == "LOCAL_SERVICE_153":
            amt = round(rng.uniform(60_000, 800_000), 2)
            nar = rng.choices([
                f"CONSULTING BILL CLEARED {rng.choice(OOD_CLIENTS)} {ref}",
                f"CONTRACTOR PMT {rng.choice(OOD_CLIENTS)} LOCAL PROF {ref}",
                f"TECH PROJECT FEE {rng.choice(OOD_CLIENTS)} DED TAX {ref}",
                f"RETAINER SERVICES INV {rng.choice(OOD_CLIENTS)} {ref}",
                f"MASHWARA FEE {rng.choice(OOD_CLIENTS)} DED TAX {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "CREDIT"
        elif cat == "PROFIT_ON_DEBT_151":
            amt = round(rng.uniform(5_000, 120_000), 2)
            nar = rng.choices([
                f"SHARIAH RETURN / YIELD CREDIT {bank} {ref}",
                f"SAVINGS INTEREST CR {bank} {ref}",
                f"TERM CERT PROFIT PAYOUT {bank} {ref}",
                f"MUDARABAH BANK YIELD CR {bank} {ref}",
                f"MUNAFA BACHAT ACCOUNT {bank} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "CREDIT"
        elif cat == "BUSINESS_EXPENSE":
            amt = round(rng.uniform(6_000, 160_000), 2)
            nar = rng.choices([
                f"SERVER HOSTING FEE {rng.choice(OOD_BIZ)} {ref}",
                f"OFFICE WORKSTATION / HARDWARE {rng.choice(OOD_BIZ)} {ref}",
                f"CLOUD INVOICE PMT {rng.choice(OOD_BIZ)} SAAS {ref}",
                f"DEVELOPER SUBSCRIPTION RENEWAL {rng.choice(OOD_BIZ)} {ref}",
                f"DAFTARI KHARCHA {rng.choice(OOD_BIZ)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "DEBIT"
        elif cat == "PERSONAL_LIVING_EXPENSE":
            amt = round(rng.uniform(1_200, 55_000), 2)
            nar = rng.choices([
                f"RESTAURANT POS {rng.choice(OOD_LIVING)} CARD {ref}",
                f"PHARMACY / CLINIC VISIT {rng.choice(OOD_LIVING)} {ref}",
                f"GROCERY & COMMUTE {rng.choice(OOD_LIVING)} {ref}",
                f"SUPERSTORE E-COMMERCE DR {rng.choice(OOD_LIVING)} {ref}",
                f"GHARELU SODA / GROCERY {rng.choice(OOD_LIVING)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "DEBIT"
        elif cat == "UTILITY_BILL_235":
            amt = round(rng.uniform(3_500, 52_000), 2)
            nar = rng.choices([
                f"WAPDA / GAS METER BILL {rng.choice(OOD_UTILITY)} {ref}",
                f"KELEC-CON UTILITY PMT {rng.choice(OOD_UTILITY)} {ref}",
                f"POWER CONSUMER CHALLAN {rng.choice(OOD_UTILITY)} {ref}",
                f"ELECTRICITY CONSUMER BILL {rng.choice(OOD_UTILITY)} {ref}",
                f"BIJLI BILL {rng.choice(OOD_UTILITY)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "DEBIT"
        elif cat == "TELECOM_BILL_236":
            amt = round(rng.uniform(1_000, 14_000), 2)
            nar = rng.choices([
                f"MOBILE LOAD / FIBER {rng.choice(OOD_TELCO)} {ref}",
                f"WHT236-PKG / TELCO BILL {rng.choice(OOD_TELCO)} {ref}",
                f"WIFI BROADBAND MONTHLY {rng.choice(OOD_TELCO)} {ref}",
                f"INTERNET RECHARGE TOPUP {rng.choice(OOD_TELCO)} {ref}",
                f"NET RECHARGE {rng.choice(OOD_TELCO)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "DEBIT"
        elif cat == "CASH_WITHDRAWAL_231AB":
            amt = round(rng.choice([5_000, 15_000, 25_000, 60_000, 80_000, 120_000]), 2)
            nar = rng.choices([
                f"CASH DISPENSE ATM WDL {bank} {ref}",
                f"COUNTER CASH WITHDRAWAL {bank} {ref}",
                f"CHQ ENCASHMENT SELF {bank} {ref}",
                f"BRANCH ATM WDL SEC231AB {bank} {ref}",
                f"NAQAD ATM {bank} MACHINE {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "DEBIT"
        elif cat == "CHARITABLE_DONATION_61":
            amt = round(rng.uniform(3_000, 110_000), 2)
            nar = rng.choices([
                f"WELFARE RELIEF FUND DR {rng.choice(OOD_NPOS)} {ref}",
                f"WELFARE TRUST TRANSFER {rng.choice(OOD_NPOS)} {ref}",
                f"NPO CHARITY CONTRIB {rng.choice(OOD_NPOS)} {ref}",
                f"ONLINE DONATION ZAKAT {rng.choice(OOD_NPOS)} {ref}",
                f"CHANDA KHAIRAT {rng.choice(OOD_NPOS)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "DEBIT"
        else:  # VPS_PENSION_63
            amt = round(rng.uniform(12_000, 190_000), 2)
            nar = rng.choices([
                f"RETIREMENT SAVING PLAN {rng.choice(OOD_VPS)} {ref}",
                f"SECP APPROVED VPS {rng.choice(OOD_VPS)} {ref}",
                f"VOLUNTARY PENSION INV {rng.choice(OOD_VPS)} {ref}",
                f"APPROVED PENSION CONTRIB {rng.choice(OOD_VPS)} {ref}",
                f"BUDHAPA PENSION FUND {rng.choice(OOD_VPS)} {ref}",
            ], weights=[0.225, 0.225, 0.225, 0.225, 0.10])[0]
            dirn = "DEBIT"

        rows.append({
            "profile_id": f"OOD-{i+1:04d}",
            "split": "ood_test",
            "segment": "OOD_MIXED",
            "tax_year": 2026,
            "tx_date": d,
            "bank_or_wallet": bank,
            "raw_narration": _corrupt_ocr(rng, nar),
            "amount_pkr": amt,
            "direction": dirn,
            "category": cat,
            "tax_section": CATEGORY_TO_TAX_SECTION[cat],
        })

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return out


if __name__ == "__main__":
    p = Path(__file__).resolve().parent / "output" / "ood_stress_transactions.csv"
    generate_ood_stress_set(p)
    print("Generated OOD stress test set:", p)
