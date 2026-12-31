import re

import numpy as np
import bm25s
import Stemmer

from .models import Models

_ru = Stemmer.Stemmer("russian")
_en = Stemmer.Stemmer("english")
_SENT = re.compile(r"(?<=[.!?…])\s+(?=[A-ZА-ЯЁ0-9«\"(\[#*])")
_TOKEN = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9_]+")


def _stem(tokens: list[str]) -> list[str]:
    out = []
    for t in tokens:
        t = t.lower()
        out.append(_ru.stemWord(t) if re.search(r"[а-яё]", t) else _en.stemWord(t))
    return out


def tokenize(text: str) -> list[str]:
    return _stem(_TOKEN.findall(text))


def chunk(text: str, target: int = 500, max_len: int = 900) -> list[str]:
    chunks: list[str] = []
    buf = ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) > max_len:
            for s in _SENT.split(para):
                if len(buf) + len(s) > target and buf:
                    chunks.append(buf.strip()); buf = ""
                buf += " " + s
            continue
        if len(buf) + len(para) > target and buf:
            chunks.append(buf.strip()); buf = ""
        buf += "\n" + para
    if buf.strip():
        chunks.append(buf.strip())
    return [c for c in chunks if len(c) >= 60]


def _rrf(ranks: list[np.ndarray], k: int = 30) -> np.ndarray:
    total = np.zeros(len(ranks[0]))
    for order in ranks:
        for rank, idx in enumerate(order):
            total[idx] += 1.0 / (k + rank + 1)
    return total


async def select(models: Models, query: str, text: str, *, per_page: int = 3, use_dense: bool = True) -> list[tuple[str, float]]:
    chunks = chunk(text)
    if not chunks:
        return []
    if len(chunks) <= per_page:
        return [(c, 1.0) for c in chunks]
    corpus_tokens = [tokenize(c) for c in chunks]
    retriever = bm25s.BM25()
    retriever.index(corpus_tokens, show_progress=False)
    q_tokens = tokenize(query)
    bm_scores = retriever.get_scores(q_tokens) if q_tokens else np.zeros(len(chunks))
    orders = [np.argsort(-bm_scores)]
    dense = None
    if use_dense:
        cand = list(dict.fromkeys(list(orders[0][:24]) + list(range(min(8, len(chunks))))))
        cand = cand[:24]
        emb = await models.embed([chunks[i] for i in cand])
        qv = (await models.embed([query], query=True))[0]
        sims = emb @ qv
        dense = np.full(len(chunks), -1.0)
        dense[cand] = sims
        orders.append(np.argsort(-dense))
    fused = _rrf(orders)
    top = np.argsort(-fused)[:per_page]
    return [(chunks[i], float(fused[i])) for i in top]
