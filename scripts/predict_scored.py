#!/usr/bin/env python3
"""Predict with v12b and keep the model's confidence for every piece.

For the guard stage: it needs to know how sure the model was about each line, so it can
reject low-confidence edits. Same decoding as the pipeline (and the parent repository's predict_t5.py) (3 beams, repetition penalty 1.1,
early stopping, 1.5x byte cap, pieces cut on shad); the extra output is `score`, the length
normalised beam log-probability of each piece, and `min_score`, the worst piece of the row.

Input: CSV with source,target,diff_category[,split]. Output: the same rows plus prediction,
scores (JSON list, one value per piece sent to the model), min_score.
Resumable: rows already in --out are skipped.

    python3 scripts/predict_scored.py --weights weights/v12b_transfer \
        --inp scratch/guard_rows.csv --out scratch/guard_pred.csv --device mps
"""
import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd
import torch
from safetensors import safe_open
from transformers import AutoTokenizer, T5Config, T5ForConditionalGeneration

CHUNKS = re.compile(r"[^།]*།+|[^།]+")


def load(weights, device):
    """Load a local checkpoint. v12b stores a separate lm_head, so tying must be switched off or the
    head is overwritten and the output comes out empty."""
    cfg = T5Config.from_pretrained(weights)
    f = Path(weights) / "model.safetensors"
    if f.exists():
        with safe_open(str(f), "pt") as h:
            if "lm_head.weight" in h.keys():
                cfg.tie_word_embeddings = False
    model = T5ForConditionalGeneration.from_pretrained(weights, config=cfg)
    if f.exists():
        with safe_open(str(f), "pt") as h:
            if "encoder.embed_tokens.weight" not in h.keys():
                model.set_input_embeddings(model.shared)
    return model.to(device).eval()


@torch.no_grad()
def run(tok, model, texts, device, batch_size):
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    out = [None] * len(texts)
    for k in range(0, len(order), batch_size):
        idx = order[k:k + batch_size]
        batch = [texts[i] for i in idx]
        enc = tok(batch, return_tensors="pt", padding=True).to(device)
        cap = max(int(len(t.encode("utf-8")) * 1.5) for t in batch)
        gen = model.generate(**enc, max_new_tokens=cap, num_beams=3, repetition_penalty=1.1,
                             early_stopping=True, return_dict_in_generate=True,
                             output_scores=True)
        scores = gen.sequences_scores.float().cpu().tolist()
        for i, row, t, sc in zip(idx, gen.sequences, batch, scores):
            c = int(len(t.encode("utf-8")) * 1.5)
            out[i] = (tok.decode(row[:c + 1], skip_special_tokens=True).replace(" ", ""), sc)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", required=True)
    ap.add_argument("--inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--group", type=int, default=200, help="rows per saved group")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    df = pd.read_csv(a.inp, encoding="utf-8-sig")
    if a.limit:
        df = df.head(a.limit)
    df["row_id"] = range(len(df))
    outp = Path(a.out)
    done = set()
    if outp.exists():
        done = set(pd.read_csv(outp, encoding="utf-8-sig").row_id)
    todo = df[~df.row_id.isin(done)]
    print(f"{len(df)} rows, {len(done)} done, {len(todo)} to do, device={a.device}", flush=True)

    tok = AutoTokenizer.from_pretrained("google/byt5-small")
    model = load(a.weights, a.device)
    for g in range(0, len(todo), a.group):
        part = todo.iloc[g:g + a.group]
        pieces, plan = [], []
        for s in part.source.astype(str):
            row = []
            for ch in CHUNKS.findall(s):
                if ch.strip():
                    row.append(len(pieces))
                    pieces.append(ch)
                else:
                    row.append(ch)
            plan.append(row)
        res = run(tok, model, pieces, a.device, a.batch_size)
        preds, sc_all, mins = [], [], []
        for row in plan:
            text, sc = [], []
            for ref in row:
                if isinstance(ref, int):
                    text.append(res[ref][0])
                    sc.append(round(res[ref][1], 4))
                else:
                    text.append(ref)
            preds.append("".join(text))
            sc_all.append(json.dumps(sc))
            mins.append(min(sc) if sc else 0.0)
        o = part.copy()
        o["prediction"], o["scores"], o["min_score"] = preds, sc_all, mins
        o.to_csv(outp, mode="a", header=not outp.exists(), index=False, encoding="utf-8")
        print(f"saved {g + len(part)}/{len(todo)}", flush=True)
    print("done", a.out)


if __name__ == "__main__":
    main()
