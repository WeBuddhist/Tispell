"""Tibetan spell checker on a Modal T4.

One container, scale to zero. Weights stay on the volume `tispell-weights`.
The page is at /ui. POST /correct requires the bearer token in the Modal secret
`tispell` (env TISPELL_API_TOKEN). The same secret's HF_TOKEN reads the private
model repo. Nothing here is a secret.

Do not run this file. Deploy steps are in the README.
"""
import os
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parent
CACHE = "/cache"
# The checkpoint was saved with transformers 5.17 (config scale_decoder_outputs=false).
# transformers 4 always rescales tied T5 embeddings and does not follow that flag.
TRANSFORMERS_VERSION = "5.17.0"
# T4 has no bf16 tensor cores. float16 matched CPU float32 on eight sentences
# (four of them edits) under transformers 5.17, run on an Apple GPU, not a T4.
INFERENCE_DTYPE = "float16"

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("torch")
    .run_commands(
        'python -c "import torch; assert torch.version.cuda, torch.__version__"'
    )
    .pip_install(
        f"transformers=={TRANSFORMERS_VERSION}",
        "sentencepiece",
        "fastapi",
        "uvicorn",
        "botok",
        "gradio>=4.44,<5",
    )
    .env({
        "HF_HOME": f"{CACHE}/huggingface",
        "HF_HUB_CACHE": f"{CACHE}/huggingface/hub",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "TOKENIZERS_PARALLELISM": "false",
    })
    .add_local_dir(
        ROOT / "packages" / "tibetan-particles",
        remote_path="/opt/tibetan-particles",
        copy=True,
        ignore=["**/__pycache__", "**/*.pyc", "**/*egg-info", "**/tests", "**/.pytest_cache"],
    )
    .add_local_dir(
        ROOT / "tibetan_spellcheck",
        remote_path="/opt/src/tibetan_spellcheck",
        copy=True,
        ignore=["**/__pycache__", "**/*.pyc"],
    )
    .add_local_file(ROOT / "pyproject.toml", remote_path="/opt/src/pyproject.toml", copy=True)
    .run_commands(
        "pip install --no-deps /opt/tibetan-particles",
        "pip install --no-deps /opt/src",
    )
)

app = modal.App("tispell")
weights = modal.Volume.from_name("tispell-weights", create_if_missing=True)
secret = modal.Secret.from_name("tispell")


def _big_file(directory, suffix, min_bytes):
    path = Path(directory)
    if not path.exists():
        return False
    for candidate in path.rglob("*" + suffix):
        if candidate.is_file() and candidate.stat().st_size >= min_bytes:
            return True
    return False


def _install_model():
    """Load once per container, from the volume cache when it is already there."""
    import torch
    from transformers import AutoTokenizer, T5ForConditionalGeneration
    from tibetan_spellcheck import model as model_mod

    hub = Path(os.environ["HF_HUB_CACHE"])
    # The safetensors file is about 2.2 GB. A smaller file is a partial download.
    cached = (
        _big_file(hub / "models--BDRC--tibetan-byt5-v12b", ".safetensors", 1_000_000_000)
        and _big_file(hub / "models--google--byt5-small", "tokenizer_config.json", 100)
    )
    if cached:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        print("loading weights from the volume", flush=True)
    else:
        print("downloading weights into the volume", flush=True)

    dtype = {"float16": torch.float16, "float32": torch.float32}[INFERENCE_DTYPE]
    token = os.environ.get("HF_TOKEN") or None
    tok = AutoTokenizer.from_pretrained(model_mod.TOKENIZER_ID, token=token)
    try:
        model = T5ForConditionalGeneration.from_pretrained(
            model_mod.MODEL_ID, token=token, dtype=dtype)
    except TypeError:
        model = T5ForConditionalGeneration.from_pretrained(
            model_mod.MODEL_ID, token=token, torch_dtype=dtype)
    model = model.to("cuda").eval()
    model.generation_config.max_length = None
    with model_mod._lock:
        model_mod._loaded = (tok, model)
    print(f"ready {model_mod.MODEL_ID} cuda {model.dtype}", flush=True)
    if not cached:
        weights.commit()
        print("committed weights to the volume", flush=True)


@app.cls(
    image=image,
    gpu="T4",
    volumes={CACHE: weights},
    secrets=[secret],
    min_containers=0,
    max_containers=1,
    scaledown_window=60,
    timeout=900,
    startup_timeout=600,
    cpu=2.0,
    memory=10240,
)
class Spellcheck:
    @modal.enter()
    def load(self):
        import threading
        if not os.environ.get("HF_TOKEN"):
            raise RuntimeError(
                "HF_TOKEN is empty. The model is private. Put it in the Modal secret 'tispell'.")
        if not os.environ.get("TISPELL_API_TOKEN"):
            raise RuntimeError(
                "TISPELL_API_TOKEN is empty. Put it in the Modal secret 'tispell'.")
        self._lock = threading.Lock()
        self._seen = 0
        _install_model()

    @modal.asgi_app()
    def web(self):
        import time

        from tibetan_spellcheck.correct import correct_detailed
        from tibetan_spellcheck.model import DEVICE
        from tibetan_spellcheck.service import with_runtime
        from tibetan_spellcheck.webapp import build_app

        def run(text, overrides):
            with self._lock:
                cold = self._seen == 0
                started = time.perf_counter()
                detail = correct_detailed([text], **overrides)[0]
                elapsed_ms = (time.perf_counter() - started) * 1000
                self._seen += 1
            return with_runtime(detail, elapsed_ms, DEVICE, cold)

        return build_app(run)
