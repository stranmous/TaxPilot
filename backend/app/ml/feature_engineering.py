from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.base import BaseEstimator, ClassifierMixin, TransformerMixin, clone
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import StandardScaler

_FX_RE = re.compile(r"\b(USD|EUR|GBP|FX|PRC|SBP|REMIT|WIRE|SWIFT|PAYONEER|WISE|UPWORK|FIVERR|DEEL|9186|9185|9471)\b", re.I)
_WHT_RE = re.compile(r"\b(WHT|TAX|SEC|149|151|153|154A|154B|231AB|235|236|236Y|ADV)\b", re.I)
_SBP_RE = re.compile(r"\b918[56]\b|\b9471\b")

_SECTION_CODE_RE = re.compile(r"^(?:154[AB]|231AB|236Y|WHT\d+)$")
_TOKEN_SPLIT_RE = re.compile(r"[A-Za-z0-9]+")

CREDIT_CATEGORIES: tuple[str, ...] = (
    "SALARY",
    "IT_EXPORT_FX_154A",
    "CREATOR_INCOME_154B",
    "LOCAL_SERVICE_153",
    "PROFIT_ON_DEBT_151",
)

DEBIT_CATEGORIES: tuple[str, ...] = (
    "BUSINESS_EXPENSE",
    "PERSONAL_LIVING_EXPENSE",
    "UTILITY_BILL_235",
    "TELECOM_BILL_236",
    "CASH_WITHDRAWAL_231AB",
    "CHARITABLE_DONATION_61",
    "VPS_PENSION_63",
)


def normalize_ocr_narration(text: str) -> str:
    """Restores OCR digit/letter confusion (0/O, 1/I, 5/S) inside alphabetic-majority tokens while preserving section/SBP codes."""
    upper = text.upper()

    def _fix_tok(m: re.Match[str]) -> str:
        tok = m.group(0)
        if _SECTION_CODE_RE.match(tok) or tok.isdigit():
            return tok
        alpha_cnt = sum(c.isalpha() for c in tok)
        digit_cnt = sum(c.isdigit() for c in tok)
        if alpha_cnt >= 2 and digit_cnt >= 1 and not re.match(r"^TX\d+$", tok):
            return tok.replace("0", "O").replace("1", "I").replace("5", "S")
        return tok

    return _TOKEN_SPLIT_RE.sub(_fix_tok, upper)


def build_text_input(df: pd.DataFrame) -> pd.Series:
    """Normalizes narration + direction token for TF-IDF (banks omitted so model does not memorize ID bank names)."""
    narr = df["raw_narration"].fillna("").astype(str).map(normalize_ocr_narration)
    dirn = df["direction"].fillna("").astype(str).str.upper()
    return narr + " | DIR_" + dirn


class PakistanTxTabularExtractor(BaseEstimator, TransformerMixin):
    """Domain-invariant, bank-agnostic tabular features shared identically between training and serving."""

    FEATURE_NAMES: tuple[str, ...] = (
        "log1p_amount",
        "is_credit",
        "is_round_1000",
        "char_len_norm",
        "digit_ratio",
        "has_fx_cue",
        "has_wht_cue",
        "has_sbp_code",
    )

    def fit(self, X: pd.DataFrame, y: Any = None) -> "PakistanTxTabularExtractor":
        return self

    def transform(self, X: pd.DataFrame) -> np.ndarray:
        amounts = pd.to_numeric(X["amount_pkr"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy(dtype=float)
        log1p_amt = np.log1p(amounts)
        is_round_1000 = ((amounts >= 1000.0) & (np.isclose(amounts % 1000.0, 0.0))).astype(float)

        dirs = X["direction"].fillna("").astype(str).str.upper().to_numpy()
        is_credit = (dirs == "CREDIT").astype(float)

        narrs = [normalize_ocr_narration(str(t or "")) for t in X["raw_narration"].tolist()]

        char_len = np.array([min(len(t), 120) / 120.0 for t in narrs], dtype=float)
        digit_ratio = np.array(
            [(sum(c.isdigit() for c in t) / max(1, len(t))) for t in narrs],
            dtype=float,
        )
        has_fx = np.array([1.0 if _FX_RE.search(t) else 0.0 for t in narrs], dtype=float)
        has_wht = np.array([1.0 if _WHT_RE.search(t) else 0.0 for t in narrs], dtype=float)
        has_sbp = np.array([1.0 if _SBP_RE.search(t) else 0.0 for t in narrs], dtype=float)

        return np.column_stack([
            log1p_amt,
            is_credit,
            is_round_1000,
            char_len,
            digit_ratio,
            has_fx,
            has_wht,
            has_sbp,
        ])


class PakistanTxFeaturePipeline(BaseEstimator, TransformerMixin):
    """Combines word n-grams, char_wb n-grams (robust to truncation/OCR typos), and weighted tabular features."""

    def __init__(self, tabular_weight: float = 0.40) -> None:
        self.tabular_weight = tabular_weight
        self.word_tfidf = TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=2,
            max_features=12000,
            sublinear_tf=True,
        )
        self.char_tfidf = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(2, 5),
            min_df=3,
            max_features=20000,
            sublinear_tf=True,
        )
        self.tabular = PakistanTxTabularExtractor()
        self.scaler = StandardScaler()

    def fit(self, X: pd.DataFrame, y: Any = None) -> "PakistanTxFeaturePipeline":
        texts = build_text_input(X)
        self.word_tfidf.fit(texts)
        self.char_tfidf.fit(texts)
        tab = self.tabular.transform(X)
        self.scaler.fit(tab)
        return self

    def transform(self, X: pd.DataFrame) -> sparse.csr_matrix:
        texts = build_text_input(X)
        w = self.word_tfidf.transform(texts)
        c = self.char_tfidf.transform(texts)
        tab = sparse.csr_matrix(self.scaler.transform(self.tabular.transform(X)) * self.tabular_weight)
        return sparse.hstack([w, c, tab], format="csr")


class DirectionConditionedClassifier(BaseEstimator, ClassifierMixin):
    """Enforces the double-entry accounting invariant: CREDIT vs DEBIT route to disjoint category partitions."""

    def __init__(self, base_estimator: BaseEstimator, tabular_weight: float = 0.40) -> None:
        self.base_estimator = base_estimator
        self.tabular_weight = tabular_weight

    def fit(self, X: pd.DataFrame, y: Any) -> "DirectionConditionedClassifier":
        y_arr = np.asarray(y, dtype=str)
        dirs = X["direction"].fillna("").astype(str).str.upper().to_numpy()

        self.credit_features_ = PakistanTxFeaturePipeline(tabular_weight=self.tabular_weight)
        self.debit_features_ = PakistanTxFeaturePipeline(tabular_weight=self.tabular_weight)

        credit_mask = dirs == "CREDIT"
        debit_mask = ~credit_mask

        self.credit_clf_ = clone(self.base_estimator)
        self.debit_clf_ = clone(self.base_estimator)

        if np.any(credit_mask):
            Xc = self.credit_features_.fit_transform(X.loc[credit_mask].reset_index(drop=True))
            self.credit_clf_.fit(Xc, y_arr[credit_mask])
            self.credit_classes_ = [str(c) for c in self.credit_clf_.classes_]
        else:
            self.credit_classes_ = list(CREDIT_CATEGORIES)

        if np.any(debit_mask):
            Xd = self.debit_features_.fit_transform(X.loc[debit_mask].reset_index(drop=True))
            self.debit_clf_.fit(Xd, y_arr[debit_mask])
            self.debit_classes_ = [str(c) for c in self.debit_clf_.classes_]
        else:
            self.debit_classes_ = list(DEBIT_CATEGORIES)

        all_classes = list(dict.fromkeys([*self.credit_classes_, *self.debit_classes_]))
        self.classes_ = np.array(all_classes, dtype=object)
        self._class_to_col = {c: idx for idx, c in enumerate(all_classes)}
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        n = len(X)
        probs = np.zeros((n, len(self.classes_)), dtype=float)
        if n == 0:
            return probs

        dirs = X["direction"].fillna("").astype(str).str.upper().to_numpy()
        credit_idx = np.where(dirs == "CREDIT")[0]
        debit_idx = np.where(dirs != "CREDIT")[0]

        if len(credit_idx) > 0:
            Xc = self.credit_features_.transform(X.iloc[credit_idx].reset_index(drop=True))
            cp = self.credit_clf_.predict_proba(Xc)
            for j, cname in enumerate(self.credit_classes_):
                probs[credit_idx, self._class_to_col[cname]] = cp[:, j]

        if len(debit_idx) > 0:
            Xd = self.debit_features_.transform(X.iloc[debit_idx].reset_index(drop=True))
            dp = self.debit_clf_.predict_proba(Xd)
            for j, cname in enumerate(self.debit_classes_):
                probs[debit_idx, self._class_to_col[cname]] = dp[:, j]

        return probs

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        probs = self.predict_proba(X)
        return self.classes_[probs.argmax(axis=1)]


class DirectionConditionedVotingEnsemble(BaseEstimator, ClassifierMixin):
    """Soft-voting ensemble (LogReg + LightGBM) sharing one feature pipeline per direction for <0.3ms inference."""

    def __init__(
        self,
        est_a: BaseEstimator,
        est_b: BaseEstimator,
        weight_a: float = 0.55,
        tabular_weight: float = 0.40,
    ) -> None:
        self.est_a = est_a
        self.est_b = est_b
        self.weight_a = weight_a
        self.tabular_weight = tabular_weight

    def fit(self, X: pd.DataFrame, y: Any) -> "DirectionConditionedVotingEnsemble":
        y_arr = np.asarray(y, dtype=str)
        dirs = X["direction"].fillna("").astype(str).str.upper().to_numpy()

        self.credit_features_ = PakistanTxFeaturePipeline(tabular_weight=self.tabular_weight)
        self.debit_features_ = PakistanTxFeaturePipeline(tabular_weight=self.tabular_weight)

        credit_mask = dirs == "CREDIT"
        debit_mask = ~credit_mask

        self.credit_a_ = clone(self.est_a)
        self.credit_b_ = clone(self.est_b)
        self.debit_a_ = clone(self.est_a)
        self.debit_b_ = clone(self.est_b)

        if np.any(credit_mask):
            Xc = self.credit_features_.fit_transform(X.loc[credit_mask].reset_index(drop=True))
            yc = y_arr[credit_mask]
            self.credit_a_.fit(Xc, yc)
            self.credit_b_.fit(Xc, yc)
            self.credit_classes_ = [str(c) for c in self.credit_a_.classes_]
        else:
            self.credit_classes_ = list(CREDIT_CATEGORIES)

        if np.any(debit_mask):
            Xd = self.debit_features_.fit_transform(X.loc[debit_mask].reset_index(drop=True))
            yd = y_arr[debit_mask]
            self.debit_a_.fit(Xd, yd)
            self.debit_b_.fit(Xd, yd)
            self.debit_classes_ = [str(c) for c in self.debit_a_.classes_]
        else:
            self.debit_classes_ = list(DEBIT_CATEGORIES)

        all_classes = list(dict.fromkeys([*self.credit_classes_, *self.debit_classes_]))
        self.classes_ = np.array(all_classes, dtype=object)
        self._class_to_col = {c: idx for idx, c in enumerate(all_classes)}
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        n = len(X)
        probs = np.zeros((n, len(self.classes_)), dtype=float)
        if n == 0:
            return probs

        dirs = X["direction"].fillna("").astype(str).str.upper().to_numpy()
        credit_idx = np.where(dirs == "CREDIT")[0]
        debit_idx = np.where(dirs != "CREDIT")[0]
        wa = self.weight_a
        wb = 1.0 - wa

        if len(credit_idx) > 0:
            Xc = self.credit_features_.transform(X.iloc[credit_idx].reset_index(drop=True))
            p_a = self.credit_a_.predict_proba(Xc)
            p_b = self.credit_b_.predict_proba(Xc)
            # Align est_b columns to credit_classes_ if ordered identically (both fit same yc)
            b_idx = [list(self.credit_b_.classes_).index(c) for c in self.credit_classes_]
            cp = wa * p_a + wb * p_b[:, b_idx]
            for j, cname in enumerate(self.credit_classes_):
                probs[credit_idx, self._class_to_col[cname]] = cp[:, j]

        if len(debit_idx) > 0:
            Xd = self.debit_features_.transform(X.iloc[debit_idx].reset_index(drop=True))
            p_a = self.debit_a_.predict_proba(Xd)
            p_b = self.debit_b_.predict_proba(Xd)
            b_idx = [list(self.debit_b_.classes_).index(c) for c in self.debit_classes_]
            dp = wa * p_a + wb * p_b[:, b_idx]
            for j, cname in enumerate(self.debit_classes_):
                probs[debit_idx, self._class_to_col[cname]] = dp[:, j]

        return probs

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        probs = self.predict_proba(X)
        return self.classes_[probs.argmax(axis=1)]
