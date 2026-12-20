"""Find the right paragraph of policy for a question (the "R" in RAG: Retrieval).

    policy files --> split into sections ("chunks") --> two kinds of search --> best sections

WHY CHUNKS?  Nobody wants a whole policy as an answer. We cut each file at its numbered "## 2. ..."
headings, so one chunk = one rule, and "DTI-2" names exactly one place a person can go and check.

TWO KINDS OF SEARCH, because each is blind where the other sees:
  * KEYWORD search (BM25): counts shared words. Rare words matter more than common ones. Excellent for
    exact terms ("W-2", "overdraft"), but it knows nothing about meaning.
  * VECTOR search (embeddings): turns each text into a list of numbers so that texts about similar
    things get similar numbers, then compares the directions.
The two rankings are merged ("hybrid" search).

OUR EMBEDDINGS ARE SMALL AND LOCAL.  They come from LSA: a table of which words appear in which
sections, squeezed by a piece of linear algebra (SVD) so words that appear together end up close. It
needs no download, no internet and no key, and gives the same numbers every time. It is weaker than a
modern neural embedding model, because it only learns from our own few pages. Any object with an
`embed(texts)` method can replace it; `python -m app.eval_policy` shows whether a change really helps.

KNOWING WHEN NOT TO ANSWER.  A search always returns SOMETHING, even for "who won the football game?".
So we also measure how much of the question the best section covers, and below a limit we say "not found".
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

POLICY_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"

MAX_CHUNK_CHARS = 1200   # a longer section is split between paragraphs
LSA_DIMENSIONS = 24      # how many numbers describe one text
RRF_K = 10               # rank merging: higher = the exact position matters less
# Share of the question's important words that the best section must contain. Chosen on the "dev"
# half of data/policy_questions.json only, then checked on the "test" half (see app/eval_policy.py).
MIN_COVERAGE = 0.40


class PolicyError(ValueError):
    """A policy file is malformed. Better to stop at start-up than to answer from a broken rule."""


# --------------------------------------------------------------------------- reading and splitting
@dataclass(frozen=True)
class PolicyChunk:
    chunk_id: str      # "DTI-2", or "DTI-2.1", "DTI-2.2" when a long section had to be split
    section_id: str    # always "DTI-2"
    policy_title: str
    version: str
    effective: str
    heading: str
    text: str


@dataclass(frozen=True)
class Policy:
    policy_id: str
    title: str
    version: str
    effective: str
    status: str        # "current" or "superseded"
    chunks: tuple[PolicyChunk, ...]


def split_long(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split between paragraphs so that pieces stay under `limit` (one huge paragraph stays whole)."""
    pieces: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        if pieces and len(pieces[-1]) + len(paragraph) + 2 <= limit:
            pieces[-1] += "\n\n" + paragraph
        else:
            pieces.append(paragraph)
    return pieces


def parse_policy(raw: str, name: str = "policy") -> Policy:
    """Turn the text of one policy file into a Policy. Raises PolicyError when anything is off."""
    match = re.match(r"---\n(.*?)\n---\n(.*)", raw.replace("\r\n", "\n"), re.DOTALL)
    if not match:
        raise PolicyError(f"{name}: the header between --- lines is missing")
    header = dict(re.findall(r"^(\w+):[ \t]*(.+?)[ \t]*$", match.group(1), re.MULTILINE))
    missing = {"id", "title", "version", "effective", "status"} - set(header)
    if missing:
        raise PolicyError(f"{name}: the header lacks {', '.join(sorted(missing))}")
    if header["status"] not in ("current", "superseded"):
        raise PolicyError(f"{name}: status must be current or superseded")

    # re.split with two groups gives: [text before, number, heading, body, number, heading, body, ...]
    parts = re.split(r"^## (\d+)\. (.+)$", match.group(2), flags=re.MULTILINE)
    if parts[0].strip():
        raise PolicyError(f"{name}: text found outside a numbered section; it could never be cited")
    chunks, seen = [], set()
    for number, heading, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        section_id = f"{header['id']}-{number}"
        if section_id in seen or not body.strip():
            raise PolicyError(f"{name}: section {section_id} is empty or appears twice")
        seen.add(section_id)
        pieces = split_long(body)
        for index, piece in enumerate(pieces, start=1):
            chunks.append(
                PolicyChunk(
                    chunk_id=section_id if len(pieces) == 1 else f"{section_id}.{index}",
                    section_id=section_id,
                    policy_title=header["title"].strip('"'),
                    version=header["version"],
                    effective=header["effective"],
                    heading=heading.strip(),
                    text=piece,
                )
            )
    if not chunks:
        raise PolicyError(f"{name}: no numbered sections found")
    return Policy(
        header["id"], header["title"].strip('"'), header["version"], header["effective"], header["status"], tuple(chunks)
    )


def load_policies(folder: Path = POLICY_DIR) -> list[Policy]:
    policies = [
        parse_policy(path.read_text(encoding="utf-8"), path.name)
        for path in sorted(folder.glob("*.md"))
        if path.name != "README.md"
    ]
    ids = [policy.policy_id for policy in policies]
    if len(ids) != len(set(ids)):
        raise PolicyError("two policy files use the same id")
    return policies


# --------------------------------------------------------------------------- text -> words
STOPWORDS = frozenset(
    "a an and any are as at be been before but by can could did do does done for from get had has have he her hers "
    "him his how i if in into is it its just long many me mean much must my need needed needs no not now of "
    "okay on one only or our out over she should so some than that the their them then there these they this those "
    "to too us use was we were what when where which who whose why will with without would you your".split()
)
# The same thing written in different ways. Each is rewritten to one spelling before searching.
SAME_THING = [
    (re.compile(r"\bdebt[- ]to[- ]income(?: ratio)?\b"), "dti"),
    (re.compile(r"\bw[- ]2s?\b"), "w2"),
    (re.compile(r"\bpaystubs?\b"), "pay stub"),
    (re.compile(r"\bco[- ]sign"), "cosign"),
    (re.compile(r"\bself[- ]employ"), "selfemploy"),
    (re.compile(r"\be-mail"), "email"),
    (re.compile(r"(?<=\w)['\u2019]s\b"), ""),
]


def _stem(word: str) -> str:
    """Cut common endings so "deposits"/"deposit" and "flagged"/"flag" count as the same word."""
    if len(word) <= 3 or word[0].isdigit():
        return word
    for ending, replacement in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if word.endswith(ending) and not word.endswith("ss") and len(word) - len(ending) >= 3:
            word = word[: -len(ending)] + replacement
            if ending in ("ing", "ed") and len(word) > 3 and word[-1] == word[-2] and word[-1] not in "ls":
                word = word[:-1]  # flagg -> flag
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word  # expire / expir(ed)


def words(text: str) -> list[str]:
    text = text.lower()
    for pattern, replacement in SAME_THING:
        text = pattern.sub(replacement, text)
    return [_stem(word) for word in re.findall(r"[a-z0-9]+", text) if word not in STOPWORDS]


# --------------------------------------------------------------------------- text -> numbers
class LsaEmbedder:
    """Small local embeddings, learned from the policy sections themselves."""

    def __init__(self, texts: list[str], dimensions: int = LSA_DIMENSIONS) -> None:
        token_lists = [words(text) for text in texts]
        in_how_many = Counter(word for tokens in token_lists for word in set(tokens))
        self._column = {word: index for index, word in enumerate(sorted(in_how_many))}
        self._idf = np.array([math.log((1 + len(texts)) / (1 + in_how_many[word])) + 1 for word in self._column])
        table = self._weights(token_lists)
        _, _, directions = np.linalg.svd(table, full_matrices=False)
        self._projection = directions[:dimensions].T

    def _weights(self, token_lists: list[list[str]]) -> np.ndarray:
        """One row per text, one column per known word: how often it appears x how rare it is."""
        table = np.zeros((len(token_lists), len(self._column)))
        for row, tokens in enumerate(token_lists):
            for word, count in Counter(tokens).items():
                if word in self._column:
                    table[row, self._column[word]] = 1 + math.log(count)
        return _unit_length(table * self._idf)

    def embed(self, texts: list[str]) -> np.ndarray:
        return _unit_length(self._weights([words(text) for text in texts]) @ self._projection)


def _unit_length(rows: np.ndarray) -> np.ndarray:
    """Scale each row to length 1, so only its direction matters. An all-zero row stays zero."""
    lengths = np.linalg.norm(rows, axis=1, keepdims=True)
    return rows / np.where(lengths == 0, 1, lengths)


# --------------------------------------------------------------------------- searching
@dataclass(frozen=True)
class Hit:
    chunk: PolicyChunk
    score: float       # only for ordering; not a probability
    coverage: float    # 0..1: share of the question's important words found in this section


class PolicyIndex:
    """Everything needed to search. Built once at start-up and never changed, so threads can share it."""

    def __init__(self, policies: list[Policy], embedder=None) -> None:
        self.policies = policies
        # Superseded policies are left out HERE, so no later step can quote an old rule by accident.
        self.chunks = [chunk for policy in policies if policy.status == "current" for chunk in policy.chunks]
        if not self.chunks:
            raise PolicyError("there are no current policies to search")
        # The heading says what a section is about, so it is searched too.
        texts = [f"{c.policy_title}\n{c.heading}\n{c.heading}\n{c.text}" for c in self.chunks]
        self._counts = [Counter(words(text)) for text in texts]
        self._lengths = [sum(counts.values()) for counts in self._counts]
        self._average_length = sum(self._lengths) / len(self._lengths)
        in_how_many = Counter(word for counts in self._counts for word in counts)
        total = len(self.chunks)
        self._idf = {word: math.log(1 + (total - n + 0.5) / (n + 0.5)) for word, n in in_how_many.items()}
        self._unknown_idf = math.log(1 + (total + 0.5) / 0.5)  # a word no policy uses is the rarest of all
        self._embedder = embedder or LsaEmbedder(texts)
        self._vectors = self._embedder.embed(texts)

    def keyword_scores(self, question: str) -> np.ndarray:
        """BM25: rare shared words count most; repeats help less and less; long sections get no free advantage."""
        k1, b = 1.5, 0.75  # the standard values
        scores = np.zeros(len(self.chunks))
        for word in set(words(question)):
            for row, counts in enumerate(self._counts):
                if word in counts:
                    n = counts[word]
                    length_penalty = k1 * (1 - b + b * self._lengths[row] / self._average_length)
                    scores[row] += self._idf[word] * n * (k1 + 1) / (n + length_penalty)
        return scores

    def vector_scores(self, question: str) -> np.ndarray:
        """Cosine similarity: 1 = same direction (same topic), 0 = nothing in common."""
        return self._vectors @ self._embedder.embed([question])[0]

    def _coverage(self, question: str, row: int) -> float:
        weights = {word: self._idf.get(word, self._unknown_idf) for word in set(words(question))}
        total = sum(weights.values())
        return sum(w for word, w in weights.items() if word in self._counts[row]) / total if total else 0.0

    def search(self, question: str, limit: int = 4, mode: str = "hybrid") -> list[Hit]:
        """The best sections for a question, best first. mode: "keyword", "vector" or "hybrid"."""
        rankings = []
        if mode in ("keyword", "hybrid"):
            rankings.append(self.keyword_scores(question))
        if mode in ("vector", "hybrid"):
            rankings.append(self.vector_scores(question))
        if not rankings:
            raise ValueError(f"unknown search mode {mode!r}")

        # The two scores use different scales, so we merge POSITIONS, not scores ("reciprocal rank
        # fusion"): being 1st in a list is worth 1/(K+1), 2nd 1/(K+2), and so on.
        merged = np.zeros(len(self.chunks))
        for scores in rankings:
            for position, row in enumerate(np.argsort(-scores, kind="stable"), start=1):
                if scores[row] > 1e-9:
                    merged[row] += 1 / (RRF_K + position)
        best = [int(row) for row in np.argsort(-merged, kind="stable")[:limit] if merged[row] > 0]
        return [Hit(self.chunks[row], float(merged[row]), self._coverage(question, row)) for row in best]

    @staticmethod
    def is_answerable(hits: list[Hit], minimum: float = MIN_COVERAGE) -> bool:
        """Does any returned section cover enough of the question to be worth showing?"""
        return any(hit.coverage >= minimum for hit in hits)


@lru_cache(maxsize=1)
def default_index() -> PolicyIndex:
    """The index over data/policies/, built the first time somebody asks and then reused."""
    return PolicyIndex(load_policies())
