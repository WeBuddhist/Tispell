# Deploying the real byT5 model on Modal

The TiSpell backend talks to the spell-correction model through one narrow seam
(`tispell.corrector.ModalCorrector`). Out of the box it uses a deterministic
**fake** corrector (whitespace cleanup) so the app runs with no GPU. To use the
real model, deploy `modal_byt5.py` and point the backend at it — **no backend
code change is needed**, only environment variables.

The service runs **`BDRC/tibetan-byt5-v12b`** on a **T4 GPU** that scales to zero
when idle (you pay per request), using the same correction logic as the repo's
Gradio demo (`app.py`): shad-aware chunking + repeat collapsing.

## 1. One-time setup

```bash
pip install modal
modal token new          # sign in to your Modal account
```

Create a Modal secret holding your HuggingFace token (the model is gated) and an
optional shared token the backend will present as a bearer token so the endpoint
isn't open to the public:

```bash
modal secret create tispell-byt5 \
  HF_TOKEN=hf_your_token_here \
  TISPELL_PROXY_TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(32))")
```

> Keep the `TISPELL_PROXY_TOKEN` value — you'll set it on the backend below. If
> you skip it, the endpoint has no auth (fine for a quick test, not for prod).

## 2. Deploy

```bash
modal deploy deploy/modal_byt5.py
```

Modal builds the image (downloading the gated weights once, baked into the
image layer) and prints a **web endpoint URL** like
`https://<you>--tispell-byt5-corrector-web.modal.run`.

## 3. Point the backend at it

Set these env vars on the backend (e.g. Render) and redeploy it:

| Variable | Value |
| --- | --- |
| `TISPELL_MODAL_URL` | the web endpoint URL from step 2 |
| `TISPELL_MODAL_TOKEN` | the `TISPELL_PROXY_TOKEN` value (omit if you skipped it) |
| `TISPELL_MODEL_VERSION` | `tibetan-byt5-v12b` |

`default_corrector()` switches from the fake to the real model automatically once
`TISPELL_MODAL_URL` is set. New uploads (and `rescore`) will now carry real
suggestions, stamped with `model_version = tibetan-byt5-v12b`.

## 4. Smoke-test the endpoint

```bash
curl -s -X POST "$TISPELL_MODAL_URL" \
  -H "Authorization: Bearer $TISPELL_MODAL_TOKEN" \
  -H "Content-Type: application/json" \
  --data '{"text": "བཀྲ་ཤིས་ཀྱིས་དཔེ་དེབ་གསར་པ་ཞིགཉོས་བྱུང་།"}'
# -> {"corrected_text": "...", "confidence": 0.xx, "model_version": "tibetan-byt5-v12b"}
```

## Notes

- **Response contract** (what `ModalCorrector` expects):
  `POST {"text": ...}` → `{"corrected_text": str, "confidence": float, "model_version": str}`.
- **Confidence** is the mean per-token probability of the generated sequence
  (best-effort; falls back to `1.0` if the model build doesn't expose scores).
- **Cost control:** `scaledown_window=300` keeps a warm container for 5 minutes
  after the last request, then scales to zero. Raise it to trade cost for fewer
  cold starts; lower it to save more.
- **Modal version:** this uses the current API (`@app.cls`, `@modal.enter`,
  `@modal.fastapi_endpoint`). On older Modal, `fastapi_endpoint` was
  `web_endpoint` and `scaledown_window` was `container_idle_timeout`.
- **Batteries-included fallback:** if `TISPELL_MODAL_URL` is unset the backend
  keeps using `FakeCorrector`, so local dev and tests need no GPU or network.
