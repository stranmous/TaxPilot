from __future__ import annotations

import csv
import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from ml.data_gen.schema import SEGMENTS

ID_BANKS = [
    "HBL",
    "Meezan Bank",
    "UBL",
    "Bank Alfalah",
    "MCB",
    "Standard Chartered PK",
    "Faysal Bank",
    "SadaPay",
    "NayaPay",
    "JazzCash",
    "EasyPaisa",
]

EMPLOYERS = [
    "SYSTEMS LIMITED",
    "10PEARLS PK",
    "ARBISOFT PVT LTD",
    "NETSOL TECHNOLOGIES",
    "ENGRO CORP",
    "NESTLE PAKISTAN",
    "JAZZ PMCL",
    "TKXEL LAHORE",
    "FAUJI FERTILIZER",
    "HBL CORPORATE",
]

FX_PLATFORMS = ["PAYONEER", "UPWORK ESCROW", "FIVERR INTL", "WISE TRANSFER", "DEEL INC", "STRIPE PAYOUT"]
CREATOR_PLATFORMS = ["GOOGLE ADSENSE YOUTUBE", "META PLATFORMS IRELAND", "TIKTOK CREATOR PAYOUT", "PATREON CREATOR"]
LOCAL_CLIENTS = [
    "KHAADI CORP",
    "DARAZ SERVICES",
    "CAREEM NETWORKS",
    "HABIB METRO RETAIL",
    "SERENA HOTELS",
    "PACKAGES GROUP",
    "TRG PAKISTAN",
    "IBEX GLOBAL PK",
]
UTILITY_PROVIDERS = ["LESCO", "K-ELECTRIC", "IESCO", "MEPCO", "SNGPL", "SSGC"]
TELCO_PROVIDERS = ["PTCL", "STORMFIBER", "NAYATEL", "JAZZ POSTPAID", "ZONG 4G", "UFONE", "TELENOR PK"]
LIVING_MERCHANTS = [
    "IMTIAZ SUPER MARKET",
    "METRO CASH CARRY",
    "CARREFOUR PK",
    "AL-FATAH",
    "FOODPANDA",
    "PSO FUEL",
    "SHELL STATION",
    "CAREEM RIDE",
    "INDRIVE",
    "DARAZ.PK",
    "AGHA KHAN LAB",
    "CHUGHTAI LAB",
]
BIZ_VENDORS = [
    "AWS EMEA CLOUD",
    "MICROSOFT AZURE",
    "FIGMA PRO",
    "GITHUB INC",
    "COWORKING COLABS LHR",
    "DAFTARKHWAN ISB",
    "DELL COMPUTER HUB",
    "ADOBE CREATIVE CLOUD",
    "GOOGLE WORKSPACE",
    "HAFEEZ CENTER IT",
]
NPOS = ["SHAUKAT KHANUM SKMCH", "EDHI FOUNDATION", "SAYLANI WELFARE", "SIUT KARACHI", "AKHUWAT FOUNDATION"]
VPS_FUNDS = ["AL-MEEZAN MEEZAN TAHAFFUZ", "NBP FUNDS NAFA PENSION", "HBL PENSION FUND", "ALFALAH GHP VPS"]
CITIES = ["LHR", "KHI", "ISB", "RWP", "FSD", "MUL"]


@dataclass
class ProfileConfig:
    profile_id: str
    split: str  # train | val | id_test
    segment: str
    monthly_base_pkr: float
    is_atl: bool
    is_pseb: bool


def _season_multiplier(month_idx_jul_start: int, segment: str, rng: random.Random) -> float:
    # month_idx_jul_start: 1=Jul .. 12=Jun
    base = 1.0
    if segment == "SALARIED":
        if month_idx_jul_start in (9, 12):  # Eid / Jun fiscal bonus
            base = 1.25 if month_idx_jul_start == 12 else 1.12
    elif segment == "FREELANCER_IT":
        # Slight Q4/Q2 client spikes & summer dip
        if month_idx_jul_start in (4, 5, 11, 12):
            base = 1.14
        elif month_idx_jul_start in (1, 7):
            base = 0.90
    elif segment == "CREATOR":
        # Q4 ad CPM bump (Nov-Dec) & Ramadan spike (Mar-Apr)
        if month_idx_jul_start in (5, 6, 9, 10):
            base = 1.28
    elif segment == "SOLO_BUSINESS_MIXED":
        if month_idx_jul_start in (6, 12):
            base = 1.22
    return max(0.55, base * rng.uniform(0.86, 1.16))


def _fiscal_month_to_date(tax_year: int, m_idx: int, day: int) -> date:
    # m_idx=1 -> Jul (tax_year-1), m_idx=12 -> Jun (tax_year)
    if m_idx <= 6:
        y = tax_year - 1
        m = m_idx + 6
    else:
        y = tax_year
        m = m_idx - 6
    max_day = 28 if m == 2 else (30 if m in (4, 6, 9, 11) else 31)
    return date(y, m, min(day, max_day))


def _maybe_truncate_or_abbreviate(rng: random.Random, tpl: str) -> str:
    if rng.random() < 0.15 and len(tpl) > 24:
        tpl = tpl[: rng.randint(18, len(tpl) - 3)]
    if rng.random() < 0.10:
        tpl = tpl.lower()
    return tpl


def _format_narration(rng: random.Random, category: str, bank: str, city: str, amt: float) -> tuple[str, str, str]:
    ref = f"TX{rng.randint(100000, 999999)}"
    if category == "SALARY":
        emp = rng.choice(EMPLOYERS)
        if rng.random() < 0.015:
            return f"IBFT CR REF {ref}", "CREDIT", "149"
        tpl = rng.choice([
            f"SALARY CREDIT {emp} PAYROLL {city} {ref}",
            f"IBFT CR FRM {emp} MONTHLY PAY {ref}",
            f"RAAST SALARY TRANSFER {emp} WHT149 {ref}",
            f"PAYROLL CR {emp} NET SAL {city}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "CREDIT", "149"

    if category == "IT_EXPORT_FX_154A":
        plat = rng.choice(FX_PLATFORMS)
        code = rng.choices(["9186", "9185", "9471"], weights=[0.78, 0.17, 0.05])[0]
        usd = amt / rng.uniform(278.0, 283.0)
        if rng.random() < 0.015:
            return f"WIRE CR USD {usd:.0f} {ref}", "CREDIT", "154A"
        tpl = rng.choice([
            f"INWARD FX REMITTANCE {plat} PRC SBP-{code} USD {usd:.0f} {ref}",
            f"EXPORT OF SOFTWARE SERVICES {plat} CODE {code} {city} {ref}",
            f"WIRE CR {plat} IT EXPORT PROCEEDS WHT 154A {code}",
            f"{bank} E-PRC REALIZATION {plat} {code} {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "CREDIT", "154A"

    if category == "CREATOR_INCOME_154B":
        plat = rng.choice(CREATOR_PLATFORMS)
        if rng.random() < 0.015:
            return f"RAAST CR DIGITAL PMT {ref}", "CREDIT", "154B"
        tpl = rng.choice([
            f"SOCIAL MEDIA AD REVENUE {plat} WHT 154B {ref}",
            f"INWARD REMITTANCE {plat} MONETIZATION PAYOUT {city}",
            f"CREATOR SPONSORSHIP PAYMENT {plat} {ref}",
            f"DIGITAL CONTENT PAYOUT {plat} SEC154B {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "CREDIT", "154B"

    if category == "LOCAL_SERVICE_153":
        cl = rng.choice(LOCAL_CLIENTS)
        if rng.random() < 0.015:
            return f"IBFT CR REF {ref}", "CREDIT", "153"
        tpl = rng.choice([
            f"CONSULTANCY INV PMT {cl} WHT 153(1)(B) {city} {ref}",
            f"IBFT CR {cl} SOFTWARE DEV FEE TAX DEDUCTED {ref}",
            f"RAAST CR {cl} RETAINER SERVICES {ref}",
            f"LOCAL CLIENT PMT {cl} PROF SERVICES {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "CREDIT", "153"

    if category == "PROFIT_ON_DEBT_151":
        if rng.random() < 0.015:
            return f"BANK CR {bank} {ref}", "CREDIT", "151"
        tpl = rng.choice([
            f"PLS SAVINGS PROFIT CREDIT {bank} WHT 151 {ref}",
            f"MUDARABAH PROFIT DISTRIBUTION {bank} {city} {ref}",
            f"TDR TERM DEPOSIT YIELD {bank} PROFIT ON DEBT",
            f"NSS BEHBOOD PROFIT CREDIT {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "CREDIT", "151"

    if category == "BUSINESS_EXPENSE":
        v = rng.choice(BIZ_VENDORS)
        if rng.random() < 0.015:
            return f"CARD POS DR {city} {ref}", "DEBIT", "DEDUCTIBLE_18"
        tpl = rng.choice([
            f"CARD PMT {v} OFFICE SAAS/OPS {ref}",
            f"IBFT DR {v} BUSINESS INFRASTRUCTURE {city}",
            f"EQUIPMENT & WORKSPACE EXPENSE {v} {ref}",
            f"SUBSCRIPTION RENEWAL {v} DEVELOPER TOOLS",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "DEBIT", "DEDUCTIBLE_18"

    if category == "PERSONAL_LIVING_EXPENSE":
        m = rng.choice(LIVING_MERCHANTS)
        if rng.random() < 0.015:
            return f"CARD POS DR {city} {ref}", "DEBIT", "WEALTH_7089"
        tpl = rng.choice([
            f"POS PURCHASE {m} {city} CARD {rng.randint(1000,9999)}",
            f"RAAST DR GROCERY/DINING {m} {ref}",
            f"E-COMMERCE DEBIT {m} {city}",
            f"MOBILE WALLET QR PMT {m} {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "DEBIT", "WEALTH_7089"

    if category == "UTILITY_BILL_235":
        u = rng.choice(UTILITY_PROVIDERS)
        if rng.random() < 0.015:
            return f"1LINK BILL PMT {ref}", "DEBIT", "235"
        tpl = rng.choice([
            f"BILL PMT {u} ELECTRICITY/GAS CONSUMER {ref}",
            f"1LINK UTILITY BILL {u} ADV TAX 235 {city}",
            f"{bank} MOBILE APP BILL {u} MONTHLY UTILITY",
            f"UTILITY DEBIT {u} REF {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "DEBIT", "235"

    if category == "TELECOM_BILL_236":
        t = rng.choice(TELCO_PROVIDERS)
        if rng.random() < 0.015:
            return f"1BILL TOPUP {ref}", "DEBIT", "236"
        tpl = rng.choice([
            f"TELECOM BILL {t} FIBER/MOBILE WHT 236 {ref}",
            f"1BILL TOPUP {t} INTERNET PACKAGE {city}",
            f"POSTPAID RECHARGE {t} ADV TAX 15PCT {ref}",
            f"{bank} E-BILL {t} BROADBAND {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "DEBIT", "236"

    if category == "CASH_WITHDRAWAL_231AB":
        if rng.random() < 0.015:
            return f"SELF DEBIT BRANCH {city} {ref}", "DEBIT", "231AB"
        tpl = rng.choice([
            f"ATM CASH WITHDRAWAL {bank} {city} BRANCH {ref}",
            f"1LINK ATM CASH WDL {city} {ref}",
            f"CHEQUE CASH WITHDRAWAL SELF COUNTER {bank} {city}",
            f"CASH WDL ATM {bank} SEC 231AB CHECK {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "DEBIT", "231AB"

    if category == "CHARITABLE_DONATION_61":
        npo = rng.choice(NPOS)
        if rng.random() < 0.015:
            return f"IBFT DR WELFARE {ref}", "DEBIT", "61"
        tpl = rng.choice([
            f"CHARITABLE DONATION {npo} SEC 61 IBFT {ref}",
            f"CROSSED CHQ / ONLINE DONATION {npo} {city}",
            f"ZAKAT & WELFARE CONTRIBUTION {npo} {ref}",
            f"RAAST DONATION {npo} TAX CREDIT 61 {ref}",
        ])
        return _maybe_truncate_or_abbreviate(rng, tpl), "DEBIT", "61"

    # VPS_PENSION_63
    vps = rng.choice(VPS_FUNDS)
    if rng.random() < 0.015:
        return f"IBFT DR FUND {ref}", "DEBIT", "63"
    tpl = rng.choice([
        f"VPS PENSION CONTRIBUTION {vps} SEC 63 {ref}",
        f"IBFT DR {vps} RETIREMENT FUND {ref}",
        f"APPROVED PENSION SCHEME DEPOSIT {vps} {city}",
        f"VOLUNTARY PENSION TOPUP {vps} {ref}",
    ])
    return _maybe_truncate_or_abbreviate(rng, tpl), "DEBIT", "63"


def generate_pakistan_dataset(
    output_dir: str | Path,
    *,
    num_profiles: int = 600,
    seed: int = 42,
) -> dict[str, Path]:
    rng = random.Random(seed)
    nar_rng = random.Random(seed + 1000)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 70% train / 15% val / 15% id_test strictly by profile_id
    splits = (["train"] * int(num_profiles * 0.70)) + (["val"] * int(num_profiles * 0.15))
    splits += ["id_test"] * (num_profiles - len(splits))
    rng.shuffle(splits)

    segment_pool = (
        ["FREELANCER_IT"] * int(num_profiles * 0.35)
        + ["SALARIED"] * int(num_profiles * 0.30)
        + ["SOLO_BUSINESS_MIXED"] * int(num_profiles * 0.20)
    )
    segment_pool += ["CREATOR"] * (num_profiles - len(segment_pool))
    rng.shuffle(segment_pool)

    profiles: list[ProfileConfig] = []
    for i in range(num_profiles):
        seg = segment_pool[i]
        if seg == "FREELANCER_IT":
            base_mo = rng.uniform(180_000, 1_950_000)
        elif seg == "SALARIED":
            base_mo = rng.uniform(85_000, 850_000)
        elif seg == "SOLO_BUSINESS_MIXED":
            base_mo = rng.uniform(220_000, 1_400_000)
        else:
            base_mo = rng.uniform(140_000, 950_000)

        profiles.append(
            ProfileConfig(
                profile_id=f"PKP-{i+1:04d}",
                split=splits[i],
                segment=seg,
                monthly_base_pkr=round(base_mo, 2),
                is_atl=rng.random() < 0.82,
                is_pseb=(seg == "FREELANCER_IT" and rng.random() < 0.62),
            )
        )

    tx_rows: list[dict[str, object]] = []
    monthly_rows: list[dict[str, object]] = []

    for prof in profiles:
        city = rng.choice(CITIES)
        primary_bank = rng.choice(ID_BANKS[:7])
        wallet = rng.choice(ID_BANKS[7:])

        # Generate full 12 months of TY2026 + first 5 months (Jul-Nov) of TY2027
        year_months = [(2026, m) for m in range(1, 13)] + [(2027, m) for m in range(1, 6)]

        for ty, m_idx in year_months:
            mult = _season_multiplier(m_idx, prof.segment, rng)
            monthly_primary_income = round(prof.monthly_base_pkr * mult, 2)
            other_income = 0.0

            # 1. Primary income event(s)
            if prof.segment == "SALARIED":
                sal_day = nar_rng.choice([1, 2, 3, 27, 28, 29, 30]) if nar_rng.random() < 0.8 else nar_rng.randint(6, 24)
                d = _fiscal_month_to_date(ty, m_idx, sal_day)
                nar, dirn, sec = _format_narration(nar_rng, "SALARY", primary_bank, city, monthly_primary_income)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": d.isoformat(), "bank_or_wallet": primary_bank,
                    "raw_narration": nar, "amount_pkr": monthly_primary_income,
                    "direction": dirn, "category": "SALARY", "tax_section": sec,
                })
            elif prof.segment == "FREELANCER_IT":
                n_rem = rng.choice([1, 2])
                for k in range(n_rem):
                    part = round(monthly_primary_income / n_rem * rng.uniform(0.9, 1.1), 2)
                    d = _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28))
                    nar, dirn, sec = _format_narration(nar_rng, "IT_EXPORT_FX_154A", primary_bank, city, part)
                    tx_rows.append({
                        "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                        "tax_year": ty, "tx_date": d.isoformat(), "bank_or_wallet": primary_bank,
                        "raw_narration": nar, "amount_pkr": part,
                        "direction": dirn, "category": "IT_EXPORT_FX_154A", "tax_section": sec,
                    })
                if rng.random() < 0.25:
                    loc = round(prof.monthly_base_pkr * rng.uniform(0.15, 0.45), 2)
                    other_income += loc
                    d = _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28))
                    nar, dirn, sec = _format_narration(nar_rng, "LOCAL_SERVICE_153", primary_bank, city, loc)
                    tx_rows.append({
                        "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                        "tax_year": ty, "tx_date": d.isoformat(), "bank_or_wallet": primary_bank,
                        "raw_narration": nar, "amount_pkr": loc,
                        "direction": dirn, "category": "LOCAL_SERVICE_153", "tax_section": sec,
                    })
            elif prof.segment == "SOLO_BUSINESS_MIXED":
                n_inv = rng.choice([1, 2])
                for _ in range(n_inv):
                    part = round(monthly_primary_income / n_inv, 2)
                    d = _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28))
                    nar, dirn, sec = _format_narration(nar_rng, "LOCAL_SERVICE_153", primary_bank, city, part)
                    tx_rows.append({
                        "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                        "tax_year": ty, "tx_date": d.isoformat(), "bank_or_wallet": primary_bank,
                        "raw_narration": nar, "amount_pkr": part,
                        "direction": dirn, "category": "LOCAL_SERVICE_153", "tax_section": sec,
                    })
            else:  # CREATOR
                d = _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28))
                nar, dirn, sec = _format_narration(nar_rng, "CREATOR_INCOME_154B", primary_bank, city, monthly_primary_income)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": d.isoformat(), "bank_or_wallet": primary_bank,
                    "raw_narration": nar, "amount_pkr": monthly_primary_income,
                    "direction": dirn, "category": "CREATOR_INCOME_154B", "tax_section": sec,
                })

            # 2. Periodic Profit on Debt (quarterly/monthly)
            if m_idx in (3, 6, 9, 12) and rng.random() < 0.70:
                pod = round(rng.uniform(8_000, 95_000), 2)
                other_income += pod
                d = _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28))
                nar, dirn, sec = _format_narration(nar_rng, "PROFIT_ON_DEBT_151", primary_bank, city, pod)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": d.isoformat(), "bank_or_wallet": primary_bank,
                    "raw_narration": nar, "amount_pkr": pod,
                    "direction": dirn, "category": "PROFIT_ON_DEBT_151", "tax_section": sec,
                })

            monthly_rows.append({
                "profile_id": prof.profile_id,
                "split": prof.split,
                "segment": prof.segment,
                "tax_year": ty,
                "fiscal_month": m_idx,
                "is_atl": int(prof.is_atl),
                "is_pseb": int(prof.is_pseb),
                "primary_income_pkr": monthly_primary_income,
                "total_inflow_pkr": round(monthly_primary_income + other_income, 2),
            })

            # 3. Monthly Outflows across remaining categories
            # Utility bill (235)
            u_amt = round(nar_rng.uniform(4_500, 48_000), 2)
            nar, dirn, sec = _format_narration(nar_rng, "UTILITY_BILL_235", primary_bank, city, u_amt)
            tx_rows.append({
                "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                "tax_year": ty, "tx_date": _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28)).isoformat(),
                "bank_or_wallet": nar_rng.choice([primary_bank, wallet]),
                "raw_narration": nar, "amount_pkr": u_amt,
                "direction": dirn, "category": "UTILITY_BILL_235", "tax_section": sec,
            })

            # Telecom bill (236)
            t_amt = round(nar_rng.uniform(1_500, 12_500), 2)
            nar, dirn, sec = _format_narration(nar_rng, "TELECOM_BILL_236", wallet, city, t_amt)
            tx_rows.append({
                "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                "tax_year": ty, "tx_date": _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28)).isoformat(),
                "bank_or_wallet": wallet,
                "raw_narration": nar, "amount_pkr": t_amt,
                "direction": dirn, "category": "TELECOM_BILL_236", "tax_section": sec,
            })

            # Personal living (2 tx/month)
            for _ in range(2):
                p_amt = round(nar_rng.uniform(2_500, 65_000), 2)
                nar, dirn, sec = _format_narration(nar_rng, "PERSONAL_LIVING_EXPENSE", wallet, city, p_amt)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28)).isoformat(),
                    "bank_or_wallet": nar_rng.choice([primary_bank, wallet]),
                    "raw_narration": nar, "amount_pkr": p_amt,
                    "direction": dirn, "category": "PERSONAL_LIVING_EXPENSE", "tax_section": sec,
                })

            # Cash withdrawal (231AB)
            if nar_rng.random() < 0.72:
                c_amt = round(nar_rng.choice([10_000, 20_000, 25_000, 50_000, 75_000, 100_000]), 2)
                nar, dirn, sec = _format_narration(nar_rng, "CASH_WITHDRAWAL_231AB", primary_bank, city, c_amt)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28)).isoformat(),
                    "bank_or_wallet": primary_bank,
                    "raw_narration": nar, "amount_pkr": c_amt,
                    "direction": dirn, "category": "CASH_WITHDRAWAL_231AB", "tax_section": sec,
                })

            # Business expense (non-salaried segments)
            if prof.segment != "SALARIED" and nar_rng.random() < 0.85:
                b_amt = round(nar_rng.uniform(8_000, 140_000), 2)
                nar, dirn, sec = _format_narration(nar_rng, "BUSINESS_EXPENSE", primary_bank, city, b_amt)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28)).isoformat(),
                    "bank_or_wallet": primary_bank,
                    "raw_narration": nar, "amount_pkr": b_amt,
                    "direction": dirn, "category": "BUSINESS_EXPENSE", "tax_section": sec,
                })

            # Charitable donation (Sec 61) - higher during Ramadan/fiscal year-end
            if nar_rng.random() < (0.45 if m_idx in (9, 12) else 0.22):
                d_amt = round(nar_rng.uniform(5_000, 120_000), 2)
                nar, dirn, sec = _format_narration(nar_rng, "CHARITABLE_DONATION_61", primary_bank, city, d_amt)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28)).isoformat(),
                    "bank_or_wallet": primary_bank,
                    "raw_narration": nar, "amount_pkr": d_amt,
                    "direction": dirn, "category": "CHARITABLE_DONATION_61", "tax_section": sec,
                })

            # Approved VPS Pension (Sec 63) - frequent in Mar-Jun tax planning window
            if nar_rng.random() < (0.55 if m_idx in (10, 11, 12) else 0.18):
                v_amt = round(nar_rng.uniform(15_000, 180_000), 2)
                nar, dirn, sec = _format_narration(nar_rng, "VPS_PENSION_63", primary_bank, city, v_amt)
                tx_rows.append({
                    "profile_id": prof.profile_id, "split": prof.split, "segment": prof.segment,
                    "tax_year": ty, "tx_date": _fiscal_month_to_date(ty, m_idx, nar_rng.randint(1, 28)).isoformat(),
                    "bank_or_wallet": primary_bank,
                    "raw_narration": nar, "amount_pkr": v_amt,
                    "direction": dirn, "category": "VPS_PENSION_63", "tax_section": sec,
                })

    tx_path = out / "pakistan_transactions.csv"
    with tx_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(tx_rows[0].keys()))
        writer.writeheader()
        writer.writerows(tx_rows)

    monthly_path = out / "pakistan_monthly_inflows.csv"
    with monthly_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(monthly_rows[0].keys()))
        writer.writeheader()
        writer.writerows(monthly_rows)

    summary = {
        "num_profiles": num_profiles,
        "num_transactions": len(tx_rows),
        "num_monthly_rows": len(monthly_rows),
        "splits": {s: sum(1 for r in tx_rows if r["split"] == s) for s in ("train", "val", "id_test")},
        "segments": {seg: sum(1 for p in profiles if p.segment == seg) for seg in SEGMENTS},
    }
    summary_path = out / "dataset_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return {"transactions": tx_path, "monthly": monthly_path, "summary": summary_path}


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parent / "output"
    paths = generate_pakistan_dataset(out_dir)
    print(json.loads(paths["summary"].read_text(encoding="utf-8")))
