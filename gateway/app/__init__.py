import os


class Settings:
    SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://searxng:8080")
    VALKEY_URL = os.environ.get("VALKEY_URL", "")
    RERANK_MODEL = os.environ.get("RERANK_MODEL", "BAAI/bge-reranker-v2-m3")
    EMBED_MODEL = os.environ.get("EMBED_MODEL", "intfloat/multilingual-e5-small")
    ONNX_DIR = os.environ.get("ONNX_DIR", "/models/onnx")
    HOST = os.environ.get("HOST", "0.0.0.0")
    PORT = int(os.environ.get("PORT", "8000"))

    CANDIDATES = int(os.environ.get("CANDIDATES", "30"))
    FETCH_TOP = int(os.environ.get("FETCH_TOP", "8"))
    FETCH_TIMEOUT = float(os.environ.get("FETCH_TIMEOUT", "10"))
    FETCH_CONCURRENCY = int(os.environ.get("FETCH_CONCURRENCY", "8"))
    MAX_HTML_BYTES = int(os.environ.get("MAX_HTML_BYTES", str(3 * 1024 * 1024)))
    PER_DOMAIN = int(os.environ.get("PER_DOMAIN", "2"))
    CACHE_TTL = int(os.environ.get("CACHE_TTL", str(6 * 3600)))
    USER_AGENT = os.environ.get("USER_AGENT", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 search-gateway/0.1")

    CONNECT_TIMEOUT = float(os.environ.get("CONNECT_TIMEOUT", "4"))
    RESPECT_ROBOTS = os.environ.get("RESPECT_ROBOTS", "true").lower() == "true"
    DOMAIN_FAIL_LIMIT = int(os.environ.get("DOMAIN_FAIL_LIMIT", "3"))
    DOMAIN_FAIL_TTL = int(os.environ.get("DOMAIN_FAIL_TTL", "3600"))
    WIKIPEDIA_LANGUAGES = os.getenv("WIKIPEDIA_LANGUAGES", "ru,en").split(",")
    ZIM_DIR = os.environ.get("ZIM_DIR", "/zim")
    CRAWL4AI_URL = os.environ.get("CRAWL4AI_URL", "")
    CRAWL4AI_TOKEN = os.environ.get("CRAWL4AI_TOKEN", "")
    CRAWL4AI_TIMEOUT = float(os.environ.get("CRAWL4AI_TIMEOUT", "20"))
    SOFT_TIMEOUT = float(os.environ.get("SOFT_TIMEOUT", "5"))
    HARD_TIMEOUT = float(os.environ.get("HARD_TIMEOUT", "12"))
    RANK_MODE = os.environ.get("RANK_MODE", "searx")
    RRF_K = int(os.environ.get("RRF_K", "10"))
    RERANK_WEIGHT = float(os.environ.get("RERANK_WEIGHT", "1.0"))
    HL_PER_PAGE = int(os.environ.get("HL_PER_PAGE", "3"))


config = Settings()
