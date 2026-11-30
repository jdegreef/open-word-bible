"""Reading grade of English text: the Flesch-Kincaid grade level.

    grade = 0.39 * words per sentence + 11.8 * syllables per word - 15.59

Syllables are counted by a rule of thumb (vowel groups, a silent final e),
which is close enough for comparing the three levels with each other and
from book to book. tests/test_readability.py checks that the Readable level
stays plainer than the Balanced and the Balanced than the Literal.
"""
import re

_WORD = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")
_SENTENCE_END = re.compile(r"[.!?]+(?:[\"'”’)\]]*)(?=\s|$)")
_VOWELS = re.compile(r"[aeiouy]+")


def syllables(word):
    w = word.lower().split("'")[0]
    if len(w) <= 3:
        return 1
    n = len(_VOWELS.findall(w))
    if w.endswith("e") and not w.endswith(("le", "ee", "ye")) and n > 1:
        n -= 1
    if w.endswith("ed") and not w.endswith(("ted", "ded")) and n > 1:
        n -= 1
    return max(n, 1)


def counts(text):
    """(sentences, words, syllables) in text."""
    words = _WORD.findall(text)
    sentences = max(len(_SENTENCE_END.findall(text)), 1) if words else 0
    return sentences, len(words), sum(syllables(w) for w in words)


def grade(sentences, words, syll):
    if not words or not sentences:
        return 0.0
    return 0.39 * words / sentences + 11.8 * syll / words - 15.59
