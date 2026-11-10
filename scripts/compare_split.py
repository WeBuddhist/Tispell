"""Compare the shad split and the botok-rs sentence split on the same text, with the real model.

    python scripts/compare_split.py PAGE.txt [--model PATH_OR_HF_ID]

The Botok split lives only in this script. It is an experiment, not a pipeline option: on 40 real
manuscript pages it made v12b's output worse (it loses shads, which the model expects at the end of
each piece), so the pipeline keeps the shad split.

Prints how each line is cut in both modes, the model output for both, and which lines differ.
Needs botok-rs and the model weights (a local folder works: --model weights/v12b_transfer).
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import importlib  # noqa: E402
C = importlib.import_module("tibetan_spellcheck.correct")  # the package re-exports a function named correct
M = importlib.import_module("tibetan_spellcheck.model")
SHAD = C.CHUNKS  # the pipeline's own shad split


def botok_chunks(text):
    """Cut a line into sentences with the botok-rs sentence tokenizer. If the pieces do not join
    back to the original text exactly, that line falls back to the shad split."""
    from tibetan_particles import segment
    if segment.active_backend() != "rs":
        raise RuntimeError("needs botok-rs (pip install -e .[botok-rs])")
    import botok_rs
    wt = segment.get_tokenizer()
    pieces = [s.text() for s in botok_rs.sentence_tokenize(wt.tokenize(text, split_affixes=False))]
    return pieces if "".join(pieces) == text else SHAD.findall(text)


class _Cutter:
    """Stands in for correct.CHUNKS so correct_lines cuts with the given function."""
    def __init__(self, fn):
        self.findall = fn


def run(lines, mode):
    original = C.CHUNKS
    C.CHUNKS = _Cutter(botok_chunks) if mode == "botok" else original
    try:
        return C.correct_lines(lines)[0]
    finally:
        C.CHUNKS = original


def load_local(path):
    """Load a local checkpoint the way the eval scripts do. Some checkpoints store a separate
    lm_head; the default loader would tie it to the embeddings and the model would then return
    empty text."""
    from safetensors import safe_open
    from transformers import AutoTokenizer, T5Config, T5ForConditionalGeneration
    cfg = T5Config.from_pretrained(path)
    f = Path(path) / "model.safetensors"
    with safe_open(str(f), "pt") as h:
        keys = set(h.keys())
    if "lm_head.weight" in keys:
        cfg.tie_word_embeddings = False
    model = T5ForConditionalGeneration.from_pretrained(path, config=cfg)
    if "encoder.embed_tokens.weight" not in keys:
        model.set_input_embeddings(model.shared)
    model = model.to(M.DEVICE).eval()
    model.generation_config.max_length = None
    M._loaded = (AutoTokenizer.from_pretrained(M.TOKENIZER_ID), model)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("--model", default=None, help="local folder or HF id for the model")
    ap.add_argument("--max-lines", type=int, default=0)
    a = ap.parse_args()
    if a.model and Path(a.model).is_dir():
        load_local(a.model)
    elif a.model:
        M.MODEL_ID = a.model
    lines = [l for l in a.input.read_text(encoding="utf-8").split("\n") if l.strip()]
    if a.max_lines:
        lines = lines[:a.max_lines]
    cut_diff = [i for i, l in enumerate(lines)
                if [x for x in C.CHUNKS.findall(C.pre_process_text(l)) if x.strip()]
                != [x for x in botok_chunks(C.pre_process_text(l)) if x.strip()]]
    print(f"{len(lines)} lines; the two splits cut {len(cut_diff)} of them differently")
    shad = run(lines, "shad")
    botok = run(lines, "botok")
    diff = [i for i in range(len(lines)) if shad[i] != botok[i]]
    print(f"model output differs on {len(diff)} of {len(lines)} lines\n")
    for i in diff:
        print(f"[{i}] input : {lines[i]}\n    shad  : {shad[i]}\n    botok : {botok[i]}\n")


if __name__ == "__main__":
    main()
