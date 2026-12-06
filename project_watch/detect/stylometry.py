"""Writing-style (stylometry) supporting signal for document similarity."""

import re

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

FUNCTION_WORDS = [
    "the", "and", "or", "shall", "should", "hereby", "thereof",
    "whereas", "therein", "notwithstanding", "subject", "under",
]


def style_features(text: str) -> np.ndarray:
    """Compute a 18-dimensional stylometry feature vector from bid text."""
    text = text or ""
    words = re.findall(r"\b\w+\b", text.lower())
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    total_words = max(len(words), 1)
    total_sentences = max(len(sentences), 1)

    avg_word_len = sum(len(w) for w in words) / total_words
    avg_sentence_len = total_words / total_sentences
    type_token_ratio = len(set(words)) / total_words
    comma_rate = text.count(",") / total_words
    semicolon_rate = text.count(";") / total_words
    digit_rate = len(re.findall(r"\d", text)) / max(len(text), 1)
    fw_rates = [words.count(w) / total_words for w in FUNCTION_WORDS]

    return np.array(
        [
            avg_word_len,
            avg_sentence_len,
            type_token_ratio,
            comma_rate,
            semicolon_rate,
            digit_rate,
            *fw_rates,
        ],
        dtype=float,
    )


def style_similarity(text_a: str, text_b: str) -> float:
    """Return cosine similarity (0..1) between stylometry vectors of two documents."""
    a = style_features(text_a).reshape(1, -1)
    b = style_features(text_b).reshape(1, -1)
    return float(cosine_similarity(a, b)[0][0])
