import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import config

log = logging.getLogger("gateway.models")
_pool = ThreadPoolExecutor(max_workers=2)


def _onnx_path(model_name: str) -> tuple[str, str] | None:
    d = os.path.join(config.ONNX_DIR, model_name.split("/")[-1])
    for filename in ("model_quint8_avx2.onnx", "model_int8.onnx"):
        path = os.path.join("onnx", filename)
        if os.path.isfile(os.path.join(d, path)):
            return d, path
    return None


class Models:
    def __init__(self):
        from sentence_transformers import CrossEncoder, SentenceTransformer
        import torch
        torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS", "8")))

        kw = {"trust_remote_code": True} if "gte" in config.RERANK_MODEL else {}
        p = _onnx_path(config.RERANK_MODEL)
        if p:
            p, filename = p
            log.info("reranker: int8 onnx %s", p)
            self.reranker = CrossEncoder(p, max_length=256, backend="onnx",
                                         model_kwargs={"file_name": filename}, **kw)
        else:
            log.info("reranker: torch fp32 %s", config.RERANK_MODEL)
            self.reranker = CrossEncoder(config.RERANK_MODEL, max_length=256, **kw)

        p = _onnx_path(config.EMBED_MODEL)
        if p:
            p, filename = p
            log.info("embedder: int8 onnx %s", p)
            self.embedder = SentenceTransformer(p, backend="onnx",
                                                model_kwargs={"file_name": filename})
        else:
            log.info("embedder: torch fp32 %s", config.EMBED_MODEL)
            self.embedder = SentenceTransformer(config.EMBED_MODEL)
        self.embedder.max_seq_length = 256
        self.is_e5 = "e5" in config.EMBED_MODEL
        self.reranker.predict([("warmup", "warmup")])
        self.embedder.encode(["warmup"])

    def _rerank(self, query: str, docs: list[str]) -> np.ndarray:
        if not docs:
            return np.zeros(0)
        return np.asarray(self.reranker.predict([(query, d) for d in docs], batch_size=16))

    def _embed(self, texts: list[str], *, query: bool) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1))
        if self.is_e5:
            texts = [("query: " if query else "passage: ") + t for t in texts]
        return self.embedder.encode(texts, batch_size=16, normalize_embeddings=True)

    async def rerank(self, query: str, docs: list[str]) -> np.ndarray:
        return await asyncio.get_running_loop().run_in_executor(_pool, self._rerank, query, docs)

    async def embed(self, texts: list[str], *, query: bool = False) -> np.ndarray:
        return await asyncio.get_running_loop().run_in_executor(_pool, lambda: self._embed(texts, query=query))


MODELS: Models | None = None


def get() -> Models:
    global MODELS
    if MODELS is None:
        MODELS = Models()
    return MODELS
