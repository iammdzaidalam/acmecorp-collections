"""Who paid: score the cleaned narration against each customer name, gated on the first word."""

from collections.abc import Sequence
from dataclasses import dataclass

from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer

from app.domain.matching.narration import LEGAL, clean_tokens
from app.domain.models import Customer

UNRECOGNISED_CAP = 50.0


@dataclass(frozen=True, slots=True)
class PayerMatch:
    score: float  # 0-100
    recognised: bool  # a narration word matches the customer's distinctive first word
    extra_words: bool  # recognised, but the narration has a word that is not in the name
    substituted: bool  # ...and a word of the name is missing: KESTREL TRAVELS for KESTREL FOODS


def display_name(customer: Customer) -> str:
    """Brightline Logistics Pvt Ltd -> Brightline Logistics."""
    words = [w for w in customer.name.split() if w.upper().strip(".") not in LEGAL]
    return " ".join(words) or customer.name


def _is_subsequence(short: str, long: str) -> bool:
    rest = iter(long)
    return all(ch in rest for ch in short)


def token_matches(word: str, name_word: str) -> bool:
    """Equal, a near-typo, a prefix of 4+ letters (TECH), or a same-initial subsequence (PKG)."""
    return (
        word == name_word
        or fuzz.ratio(word, name_word) >= 85
        or (len(word) >= 4 and name_word.startswith(word))
        or (len(word) >= 3 and word[0] == name_word[0] and _is_subsequence(word, name_word))
    )


class PayerIndex:
    """Customer names prepared once per statement. TF-IDF is fitted on the names passed in."""

    def __init__(self, customers: Sequence[Customer]) -> None:
        self._names = {c.customer_id: tokens for c in customers if (tokens := clean_tokens(c.name))}
        self._ids = list(self._names)
        self._vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4))
        if self._ids:
            self._matrix = self._vectorizer.fit_transform(
                " ".join(self._names[i]) for i in self._ids
            )

    def match(self, tokens: tuple[str, ...]) -> dict[str, PayerMatch]:
        """One PayerMatch per customer for the cleaned narration words."""
        if not tokens or not self._ids:
            return {i: PayerMatch(0.0, False, False, False) for i in self._ids}
        # Each narration word is spelled out as the customer word it abbreviates, per customer.
        expanded: list[str] = []
        unmatched: list[bool] = []
        for customer_id in self._ids:
            name = self._names[customer_id]
            words = [next((n for n in name if token_matches(w, n)), None) for w in tokens]
            expanded.append(" ".join(e or w for e, w in zip(words, tokens, strict=True)))
            unmatched.append(None in words)
        vectors = self._vectorizer.transform(expanded)
        cosines = vectors.multiply(self._matrix).sum(axis=1)
        result: dict[str, PayerMatch] = {}
        for row, customer_id in enumerate(self._ids):
            name = self._names[customer_id]
            target, text = " ".join(name), expanded[row]
            score = max(
                fuzz.ratio(text, target),
                fuzz.token_sort_ratio(text, target),
                100.0 * float(cosines[row, 0]),
            )
            recognised = any(token_matches(w, name[0]) for w in tokens)
            covered = sum(any(token_matches(w, n) for w in tokens) for n in name)
            if not recognised:
                score = min(score, UNRECOGNISED_CAP)
            elif not unmatched[row]:
                # Every narration word belongs to this name (SAFFRON PEAK, or just KESTREL).
                score = max(score, 90.0 if covered >= 2 else 80.0)
            extra = recognised and unmatched[row]
            result[customer_id] = PayerMatch(
                score, recognised, extra, extra and covered < len(name)
            )
        return result
