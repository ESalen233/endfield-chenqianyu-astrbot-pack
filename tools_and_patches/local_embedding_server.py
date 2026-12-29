r"""Local CPU-only OpenAI-compatible Embedding Microservice (Plan A1: BAAI/bge-small-zh-v1.5, 512-dim).

- Zero GPU VRAM usage (strictly CPUExecutionProvider via ONNX Runtime)
- Model files & caches stored under HF_HOME (defaults to ./hf_cache; set HF_HOME env var to customize)
- Standard /v1/embeddings endpoint for AstrBot LivingMemory & Knowledge Base
"""

from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Union

# Force all caches to D: before importing huggingface_hub
os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parent / "hf_cache"))
os.environ.setdefault("HF_HUB_CACHE", str(Path(os.environ["HF_HOME"]) / "hub"))
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import numpy as np
import onnxruntime as ort
import uvicorn
from fastapi import FastAPI
from huggingface_hub import hf_hub_download
from pydantic import BaseModel
from tokenizers import Tokenizer

MODEL_REPO = os.environ.get("LOCAL_EMBED_REPO", "BAAI/bge-small-zh-v1.5")
HOST = os.environ.get("LOCAL_EMBED_HOST", "127.0.0.1")
PORT = int(os.environ.get("LOCAL_EMBED_PORT", "18100"))
MAX_LENGTH = 512

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    t0 = time.time()
    engine.load()
    print(
        f"[local_embed] Ready: {MODEL_REPO} (dim={engine.dim}, CPU-only, "
        f"model={engine.model_path}, loaded in {time.time() - t0:.2f}s)",
        flush=True,
    )
    yield


app = FastAPI(title="DaFeiYu Local CPU Embedding Service (A1)", lifespan=_lifespan)


class EmbedRequest(BaseModel):
    input: Union[str, list[str]]
    model: str = MODEL_REPO
    encoding_format: str | None = None


class _LocalBGE:
    def __init__(self) -> None:
        self.session: ort.InferenceSession | None = None
        self.tokenizer: Tokenizer | None = None
        self.input_names: set[str] = set()
        self.dim: int = 512
        self.model_path: str = ""

    def load(self) -> None:
        cache_dir = Path(os.environ["HF_HOME"]) / "bge_small_zh_onnx"
        cache_dir.mkdir(parents=True, exist_ok=True)

        # Download tokenizer.json + onnx/model.onnx (fallback to Xenova mirror if repo lacks onnx/)
        tok_path = hf_hub_download(
            repo_id=MODEL_REPO,
            filename="tokenizer.json",
            local_dir=str(cache_dir),
        )
        try:
            onnx_path = hf_hub_download(
                repo_id=MODEL_REPO,
                filename="onnx/model.onnx",
                local_dir=str(cache_dir),
            )
        except Exception:
            onnx_path = hf_hub_download(
                repo_id="Xenova/bge-small-zh-v1.5",
                filename="onnx/model_quantized.onnx",
                local_dir=str(cache_dir),
            )

        self.model_path = onnx_path
        raw_tok = Tokenizer.from_file(tok_path)
        self.tokenizer = raw_tok.compile() if hasattr(raw_tok, "compile") else raw_tok

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            onnx_path,
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self.input_names = {inp.name for inp in self.session.get_inputs()}
        # Warmup once to detect exact output dimension
        vec = self.encode(["预热"])
        self.dim = int(vec.shape[1])

    def encode(self, texts: list[str]) -> np.ndarray:
        assert self.session is not None and self.tokenizer is not None
        cleaned = [t if (isinstance(t, str) and t.strip()) else " " for t in texts]
        # Micro-batch at size 4 to cap peak CPU RAM during bulk KB indexing
        if len(cleaned) > 4:
            parts = [self.encode(cleaned[i : i + 4]) for i in range(0, len(cleaned), 4)]
            return np.vstack(parts)
        encs = self.tokenizer.encode_batch(cleaned)
        # Manual truncate + dynamic pad to batch max length (compatible with tokenizers 0.x & 1.x)
        ids_list = [list(e.ids)[:MAX_LENGTH] for e in encs]
        mask_list = [list(e.attention_mask)[:MAX_LENGTH] for e in encs]
        max_len = max(len(x) for x in ids_list) if ids_list else 1
        input_ids = np.zeros((len(ids_list), max_len), dtype=np.int64)
        attention_mask = np.zeros((len(mask_list), max_len), dtype=np.int64)
        for i, (ids, msk) in enumerate(zip(ids_list, mask_list)):
            input_ids[i, : len(ids)] = ids
            attention_mask[i, : len(msk)] = msk
        feed = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        if "token_type_ids" in self.input_names:
            feed["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)

        outputs = self.session.run(None, feed)
        # BGE models use CLS pooling on last_hidden_state[:, 0] + L2 normalization
        hidden = outputs[0]
        cls_emb = hidden[:, 0, :] if hidden.ndim == 3 else hidden
        norms = np.linalg.norm(cls_emb, axis=1, keepdims=True)
        norms = np.maximum(norms, 1e-12)
        normed = (cls_emb / norms).astype(np.float32)
        return normed


engine = _LocalBGE()


@app.get("/health")
def health() -> dict:
    return {
        "ok": engine.session is not None,
        "model": MODEL_REPO,
        "dimensions": engine.dim,
        "provider": "CPUExecutionProvider",
    }


@app.post("/v1/embeddings")
def embeddings(req: EmbedRequest) -> dict:
    texts = [req.input] if isinstance(req.input, str) else list(req.input)
    if not texts:
        return {"object": "list", "data": [], "model": req.model, "usage": {"prompt_tokens": 0, "total_tokens": 0}}
    vecs = engine.encode(texts)
    total_chars = sum(len(t) for t in texts)
    return {
        "object": "list",
        "data": [
            {
                "object": "embedding",
                "index": i,
                "embedding": vecs[i].tolist(),
            }
            for i in range(len(texts))
        ],
        "model": req.model,
        "usage": {"prompt_tokens": total_chars, "total_tokens": total_chars},
    }


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
