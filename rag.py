from __future__ import annotations

import math
from pathlib import Path
import re
import sys

# Al-assisted (Gemini), checked by me
STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "to", "of", "and", "or",
    "in", "on", "for", "my", "i", "me", "you", "your", "we", "our",
    "it", "this", "that", "do", "does", "what", "how", "can", "with",
    "be", "if", "at", "by", "from",
}


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [tok for tok in tokens if tok not in STOPWORDS]


def load_chunks(docs_dir: str = "docs") -> list[dict]:
    base = Path(docs_dir)
    chunks: list[dict] = []
    if not base.exists():
        return chunks

    for path in sorted(base.glob("*.md"), key=lambda p: p.name):
        content = path.read_text(encoding="utf-8")
        raw_blocks = re.split(r"\n\s*\n", content)
        chunk_num = 0
        for block in raw_blocks:
            text = block.strip()
            if not text or text.startswith("#"):
                continue
            chunk_num += 1
            chunks.append(
                {
                    "id": f"{path.name}#{chunk_num}",
                    "source": path.name,
                    "text": text,
                }
            )
    return chunks


class PolicySearch:
    def __init__(self, docs_dir: str = "docs", k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.chunks = load_chunks(docs_dir)

        self._doc_tokens: list[list[str]] = [tokenize(c["text"]) for c in self.chunks]
        self._doc_lens: list[int] = [len(toks) for toks in self._doc_tokens]
        self._avgdl: float = (
            sum(self._doc_lens) / len(self._doc_lens) if self._doc_lens else 0.0
        )

        # Document frequency (number of chunks containing each unique term)
        self._df: dict[str, int] = {}
        self._tf_per_doc: list[dict[str, int]] = []
        for toks in self._doc_tokens:
            tf: dict[str, int] = {}
            for tok in toks:
                tf[tok] = tf.get(tok, 0) + 1
            self._tf_per_doc.append(tf)
            for tok in tf:
                self._df[tok] = self._df.get(tok, 0) + 1

    def search(self, query: str, k: int = 3) -> list[dict]:
        q_terms = list(dict.fromkeys(tokenize(query)))
        if not q_terms or not self.chunks or self._avgdl == 0.0:
            return []

        n_docs = len(self.chunks)
        scored: list[tuple[float, str, dict]] = []

        for idx, chunk in enumerate(self.chunks):
            tf_map = self._tf_per_doc[idx]
            dl = self._doc_lens[idx]
            score = 0.0

            for term in q_terms:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                df = self._df.get(term, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self._avgdl))
                score += idf * ((tf * (self.k1 + 1.0)) / denom)

            if score > 0.0:
                rounded = round(score, 3)
                if rounded > 0.0:
                    scored.append(
                        (
                            rounded,
                            chunk["id"],
                            {
                                "id": chunk["id"],
                                "source": chunk["source"],
                                "text": chunk["text"],
                                "score": rounded,
                            },
                        )
                    )

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in scored[:k]]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print('Usage: python rag.py "<question>"', file=sys.stderr)
        return 1

    question = " ".join(args).strip()
    if not question:
        print('Usage: python rag.py "<question>"', file=sys.stderr)
        return 1

    engine = PolicySearch("docs")
    results = engine.search(question, k=3)
    for item in results:
        snippet = item["text"].replace("\n", " ")[:70]
        print(f'{item["score"]:.3f} {item["id"]} {snippet}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())