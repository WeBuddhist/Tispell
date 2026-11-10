import re
import time

import torch
from tibetan_particles import active_backend, fix_with_report

from .config import Settings, get_settings
from .model import DEVICE, MODEL_ID, get_model
from .results import LineResult, build_detail

TSHEG = "་"

_DEFAULTS = Settings()
CHUNKS = re.compile(r"[^།]*།+|[^།]+")
SYLLABLES = re.compile(r"[^་]*་|[^་]+")
MAX_CHUNK_CHARS = _DEFAULTS.max_chunk_chars
BATCH_SIZE = _DEFAULTS.batch_size
VOWEL_FIX = {"འཾ": "འི", "འྀ": "འི"}


def resolve_settings(settings=None, **overrides):
    """The settings to use: `settings`, or the environment's config, then any explicit
    overrides (None means 'not given')."""
    return (settings or get_settings()).replace(**overrides)


def pre_process_text(text):
    text = re.sub(r'\s+་', '་', text)
    return re.sub(r'་{2,}', '་', text)

def normalize(text):
    syls, out, i = text.split(TSHEG), [], 0
    while i < len(syls):
        j = i
        while j + 1 < len(syls) and syls[j + 1] == syls[i]:
            j += 1
        out.extend(syls[i:min(j, i + 1) + 1])
        i = j + 1
    text = re.sub(r'(.)\1{3,}', r'\1', TSHEG.join(out))
    for bad, good in VOWEL_FIX.items():
        text = text.replace(bad, good)
    return text

def split_long(chunk, limit=MAX_CHUNK_CHARS):
    """Split a chunk longer than limit on tsheg into sub-chunks of at most
    limit characters. Each tsheg stays with the syllable before it, so the
    pieces join back to the original chunk exactly. A single syllable longer
    than limit is left whole."""
    if len(chunk) <= limit:
        return [chunk]
    out, cur = [], ""
    for syl in SYLLABLES.findall(chunk):
        if cur and len(cur) + len(syl) > limit:
            out.append(cur)
            cur = ""
        cur += syl
    if cur:
        out.append(cur)
    return out

def max_new_tokens_for(chunk, ratio=_DEFAULTS.max_new_tokens_ratio):
    return int(len(chunk.encode("utf-8")) * ratio)

def generate_batch(chunks, device, settings=None):
    """One generate() call over chunks. Every chunk keeps its own length cap
    on the result, so a chunk never gets more tokens than it would alone."""
    s = settings or get_settings()
    tok, m = get_model()
    caps = [max_new_tokens_for(c, s.max_new_tokens_ratio) for c in chunks]
    enc = tok(chunks, return_tensors="pt", padding=True).to(device)
    with torch.no_grad():
        out = m.generate(**enc, max_new_tokens=max(caps), num_beams=s.num_beams,
                         repetition_penalty=s.repetition_penalty, early_stopping=s.early_stopping)
    return [tok.decode(row[:cap + 1], skip_special_tokens=True).replace(" ", "")
            for row, cap in zip(out, caps)]

def correct_chunks(chunks, device=DEVICE, batch_size=None, progress=None, settings=None):
    """Correct many chunks in batches, shortest first so padding stays small.
    Returns (outputs, failed): outputs[i] is None where chunk i failed. If a
    batch raises, its chunks are retried one by one."""
    s = resolve_settings(settings, batch_size=batch_size)
    order = sorted(range(len(chunks)), key=lambda i: len(chunks[i].encode("utf-8")))
    outs = [None] * len(chunks)
    for start in range(0, len(order), s.batch_size):
        idx = order[start:start + s.batch_size]
        try:
            for i, o in zip(idx, generate_batch([chunks[i] for i in idx], device, s)):
                outs[i] = o
        except Exception:
            for i in idx:
                try:
                    outs[i] = generate_batch([chunks[i]], device, s)[0]
                except Exception:
                    pass
        if progress is not None:
            progress(len(idx))
    return outs, [i for i, o in enumerate(outs) if o is None]

def correct_chunk(chunk, device=DEVICE, settings=None):
    return generate_batch([chunk], device, settings)[0]

SHAD_AFTER = re.compile("།(?![།\\s\"'”’»)\\]」』])(?=\\S)")

def space_after_shad(text):
    return SHAD_AFTER.sub("། ", text)


def correct_lines_detailed(lines, device=DEVICE, progress=None, settings=None, **overrides):
    """Correct a list of lines and keep what each step did.

    Returns (results, failed): results[i] is a LineResult (original, corrected, step 4 edits);
    failed lists the line indexes where a chunk failed (those lines come back unchanged).
    `overrides` are Settings fields (fix_particles=True, batch_size=8, ...) that win over the
    config."""
    s = resolve_settings(settings, **overrides)
    pieces = [[sub for part in CHUNKS.findall(pre_process_text(line))
               for sub in split_long(part, s.max_chunk_chars)]
              for line in lines]
    todo, owner = [], []
    for n, parts in enumerate(pieces):
        for part in parts:
            if part.strip():
                todo.append(part)
                owner.append(n)
    outs, bad_chunks = correct_chunks(todo, device, s.batch_size, progress, s)
    failed = sorted({owner[i] for i in bad_chunks})
    done = iter(outs)
    results = []
    for n, parts in enumerate(pieces):
        got = [next(done) if part.strip() else part for part in parts]
        if n in failed:
            results.append(LineResult(lines[n], lines[n], failed=True, chunks=len(parts)))
            continue
        out = "".join(got)
        applied = skipped = []
        if s.normalize_output:
            out = normalize(out)
        if s.fix_particles:
            report = fix_with_report(out, protect=s.protect_spans)
            out, applied, skipped = report.text, report.applied, report.skipped
        if s.add_shad_space:
            out = space_after_shad(out)
        results.append(LineResult(lines[n], out, chunks=len(parts),
                                  step4_applied=applied, step4_skipped=skipped))
    return results, failed


def correct_lines(lines, device=DEVICE, normalize_output=None, add_shad_space=None,
                  batch_size=None, progress=None, fix_particles=None, settings=None):
    """Correct a list of lines. Returns (results, failed): results[i] is the
    corrected line, or the original line if any of its chunks failed, and
    failed lists those line indexes. Arguments left as None come from the config."""
    detailed, failed = correct_lines_detailed(
        lines, device, progress, settings, normalize_output=normalize_output,
        add_shad_space=add_shad_space, batch_size=batch_size, fix_particles=fix_particles)
    return [r.corrected for r in detailed], failed


def correct(texts, device=DEVICE, normalize_output=None, add_shad_space=None,
            batch_size=None, fix_particles=None, settings=None):
    split = [t.split("\n") for t in texts]
    flat = [line for lines in split for line in lines]
    results, failed = correct_lines(flat, device, normalize_output,
                                    add_shad_space, batch_size,
                                    fix_particles=fix_particles, settings=settings)
    if failed:
        raise RuntimeError(f"{len(failed)} line(s) failed to correct")
    it = iter(results)
    return ["\n".join(next(it) for _ in lines) for lines in split]


def detail_meta(settings, elapsed):
    return {"model": MODEL_ID, "device": DEVICE, "tokenizer_backend": active_backend(),
            "elapsed_s": round(elapsed, 3)}


def correct_detailed(texts, device=DEVICE, settings=None, **overrides):
    """Like correct(), but returns one dict per text with the original, the corrected text, the
    character spans that changed, what step 4 did, and metadata. A line that fails comes back
    unchanged and is listed under meta.failed_lines (nothing is raised).
    See results.py for the exact shape and coordinate systems."""
    s = resolve_settings(settings, **overrides)
    split = [t.split("\n") for t in texts]
    flat = [line for lines in split for line in lines]
    start = time.time()
    results, _ = correct_lines_detailed(flat, device, None, s)
    meta = detail_meta(s, time.time() - start)
    it = iter(results)
    return [build_detail([next(it) for _ in lines], s, meta) for lines in split]
