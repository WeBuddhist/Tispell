"""Deploy the Tibetan byT5 spell-corrector (BDRC/tibetan-byt5-v12b) on Modal.

This serves the SAME correction logic as the repo's Gradio demo (``app.py``) —
shad-aware chunking + repeat collapsing — behind a small HTTP endpoint that the
TiSpell platform's ``tispell.corrector.ModalCorrector`` already speaks:

    POST  { "text": "<tibetan>" }
      ->  { "corrected_text": "...", "confidence": 0.0-1.0, "model_version": "..." }

The model is gated on HuggingFace, so weights are baked into the image at build
time using an ``HF_TOKEN`` from a Modal secret, and inference runs on a T4 GPU
that scales to zero when idle (you pay per request).

--------------------------------------------------------------------------
Deploy (one-time)
--------------------------------------------------------------------------
    pip install modal
    modal token new                       # sign in to your Modal account

    # One secret holds the HF token (required) and an optional shared auth
    # token the backend will send as a bearer token (recommended, so the
    # endpoint isn't open to the world):
    modal secret create tispell-byt5 \
        HF_TOKEN=hf_xxx \
        TISPELL_PROXY_TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(32))")

    modal deploy deploy/modal_byt5.py     # prints the web endpoint URL

Then set these on the backend (e.g. Render env) and redeploy it:
    TISPELL_MODAL_URL=<the web endpoint URL printed by modal deploy>
    TISPELL_MODAL_TOKEN=<the TISPELL_PROXY_TOKEN value above>   # omit if you skipped it
    TISPELL_MODEL_VERSION=tibetan-byt5-v12b

``tispell.corrector.default_corrector()`` switches from the fake to this model
automatically once ``TISPELL_MODAL_URL`` is set — no code change on the backend.

    # Smoke-test the endpoint directly:
    curl -s -X POST "$TISPELL_MODAL_URL" \
        -H "Authorization: Bearer $TISPELL_MODAL_TOKEN" \
        -H "Content-Type: application/json" \
        --data '{"text": "བཀྲ་ཤིས་ཀྱིས་དཔེ་དེབ་གསར་པ་ཞིགཉོས་བྱུང་།"}'
"""
import os
import re

import modal
# fastapi ships with the modal client, so these import wherever modal is
# installed (locally for `modal deploy`, and in the container at runtime).
from fastapi import Header, HTTPException

MODEL_ID = "BDRC/tibetan-byt5-v12b"
TOKENIZER_ID = "google/byt5-small"
MODEL_VERSION = "tibetan-byt5-v12b"
SECRET_NAME = "tispell-byt5"

# Repeat-collapse regexes, identical to the Gradio demo (app.py).
SYLLABLE_RUN = re.compile(r"([^་།\s]+་)\1{2,}")
CHAR_RUN = re.compile(r"(.)\1{2,}")


def _collapse_repeats(text: str) -> str:
    text = SYLLABLE_RUN.sub(r"\1", text)
    return CHAR_RUN.sub(r"\1", text)


def _download_weights() -> None:
    """Bake the (gated) model + tokenizer into the image layer at build time."""
    from transformers import AutoTokenizer, T5ForConditionalGeneration

    token = os.environ.get("HF_TOKEN")
    AutoTokenizer.from_pretrained(TOKENIZER_ID)
    T5ForConditionalGeneration.from_pretrained(MODEL_ID, token=token)


image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.4.1",
        "transformers==4.46.1",
        "sentencepiece==0.2.0",
        "fastapi[standard]",
    )
    .run_function(_download_weights, secrets=[modal.Secret.from_name(SECRET_NAME)])
)

app = modal.App("tispell-byt5")


@app.cls(
    image=image,
    gpu="T4",
    secrets=[modal.Secret.from_name(SECRET_NAME)],
    scaledown_window=300,  # keep a warm container 5 min after the last request
)
class Corrector:
    @modal.enter()
    def load(self) -> None:
        import torch
        from transformers import AutoTokenizer, T5ForConditionalGeneration

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        token = os.environ.get("HF_TOKEN")
        self.tokenizer = AutoTokenizer.from_pretrained(TOKENIZER_ID)
        self.model = (
            T5ForConditionalGeneration.from_pretrained(MODEL_ID, token=token)
            .to(self.device)
            .eval()
        )

    def _correct_chunk(self, chunk: str):
        torch = self.torch
        input_ids = self.tokenizer(chunk, return_tensors="pt").input_ids.to(self.device)
        n = input_ids.shape[1]
        # Keep output length close to the input so the model can't pad the chunk
        # with hallucinated syllables (matches app.py's len*1.1 heuristic).
        max_new_tokens = max(1, int(n * 1.1))
        with torch.no_grad():
            out = self.model.generate(
                input_ids,
                max_new_tokens=max_new_tokens,
                output_scores=True,
                return_dict_in_generate=True,
            )
        text = self.tokenizer.decode(out.sequences[0], skip_special_tokens=True)
        # Confidence: mean per-token probability of the generated sequence.
        try:
            scores = self.model.compute_transition_scores(
                out.sequences, out.scores, normalize_logits=True)
            probs = scores[0].exp()
            confidence = float(probs.mean().item()) if probs.numel() else 1.0
        except Exception:  # noqa: BLE001 - confidence is best-effort, never fatal
            confidence = 1.0
        return text, confidence

    def _correct_line(self, line: str):
        parts = re.split(r"(།+)", line)
        pieces, confs = [], []
        for i, part in enumerate(parts):
            if not part.strip() or part.startswith("།"):
                pieces.append(part)
                continue
            corrected, conf = self._correct_chunk(part)
            corrected = _collapse_repeats(corrected)
            nxt = parts[i + 1] if i + 1 < len(parts) else ""
            if nxt.startswith("།"):
                corrected = corrected.rstrip("།")
            pieces.append(corrected)
            confs.append(conf)
        avg = sum(confs) / len(confs) if confs else 1.0
        return "".join(pieces), avg

    def _correct(self, text: str):
        lines, confs = [], []
        for line in text.split("\n"):
            corrected, conf = self._correct_line(line)
            lines.append(corrected)
            confs.append(conf)
        avg = sum(confs) / len(confs) if confs else 1.0
        return "\n".join(lines), round(avg, 6)

    @modal.fastapi_endpoint(method="POST", docs=True)
    def web(self, item: dict, authorization: str = Header(default="")):
        """HTTP seam for ModalCorrector. Optional bearer auth via TISPELL_PROXY_TOKEN."""
        expected = os.environ.get("TISPELL_PROXY_TOKEN")
        if expected:
            presented = (authorization or "").removeprefix("Bearer ").strip()
            if presented != expected:
                raise HTTPException(status_code=401, detail="Unauthorized")

        text = (item or {}).get("text", "")
        corrected, confidence = self._correct(text)
        return {
            "corrected_text": corrected,
            "confidence": confidence,
            "model_version": MODEL_VERSION,
        }
