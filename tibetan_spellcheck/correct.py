import re
import time

import torch
from tibetan_particles import GROUPS_NEED_BOTOK, active_backend, fix_with_report, protected_spans

from .config import Settings, get_settings
from .guards import PRESETS, apply_guards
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

def generate_batch_scored(chunks, device, settings=None):
    """Like generate_batch, but also returns the model's confidence for each chunk: the length
    normalised beam log-probability (closer to 0 is more confident). Returns (texts, scores)."""
    s = settings or get_settings()
    tok, m = get_model()
    caps = [max_new_tokens_for(c, s.max_new_tokens_ratio) for c in chunks]
    enc = tok(chunks, return_tensors="pt", padding=True).to(device)
    with torch.no_grad():
        out = m.generate(**enc, max_new_tokens=max(caps), num_beams=s.num_beams,
                         repetition_penalty=s.repetition_penalty, early_stopping=s.early_stopping,
                         return_dict_in_generate=True, output_scores=True)
    texts = [tok.decode(row[:cap + 1], skip_special_tokens=True).replace(" ", "")
             for row, cap in zip(out.sequences, caps)]
    return texts, [float(x) for x in out.sequences_scores.float().cpu().tolist()]


def correct_chunks(chunks, device=DEVICE, batch_size=None, progress=None, settings=None,
                   scores_out=None):
    """Correct many chunks in batches, shortest first so padding stays small.
    Returns (outputs, failed): outputs[i] is None where chunk i failed. If a
    batch raises, its chunks are retried one by one. Pass an empty list as `scores_out` to
    also get the model's confidence for every chunk (filled in the same order as `chunks`)."""
    s = resolve_settings(settings, batch_size=batch_size)
    order = sorted(range(len(chunks)), key=lambda i: len(chunks[i].encode("utf-8")))
    outs = [None] * len(chunks)
    scored = [None] * len(chunks)

    def run(idx):
        if scores_out is None:
            return generate_batch([chunks[i] for i in idx], device, s), [None] * len(idx)
        return generate_batch_scored([chunks[i] for i in idx], device, s)

    for start in range(0, len(order), s.batch_size):
        idx = order[start:start + s.batch_size]
        try:
            texts, scs = run(idx)
            for i, o, sc in zip(idx, texts, scs):
                outs[i], scored[i] = o, sc
        except Exception:
            for i in idx:
                try:
                    texts, scs = run([i])
                    outs[i], scored[i] = texts[0], scs[0]
                except Exception:
                    pass
        if progress is not None:
            progress(len(idx))
    if scores_out is not None:
        scores_out[:] = scored
    return outs, [i for i, o in enumerate(outs) if o is None]

def correct_chunk(chunk, device=DEVICE, settings=None):
    return generate_batch([chunk], device, settings)[0]

SHAD_AFTER = re.compile("།(?![།\\s\"'”’»)\\]」』])(?=\\S)")

def space_after_shad(text):
    return SHAD_AFTER.sub("། ", text)


def particles_backend_name(s):
    """What step 4 will run on: off, botok-py, botok-rs or regex."""
    if not s.fix_particles:
        return "off"
    if s.particles_backend == "regex":
        return "regex"
    return {"py": "botok-py", "rs": "botok-rs"}.get(active_backend(), "none")


def require_particle_backend(s):
    """With particles_backend 'botok', raise before any model work if Botok is unavailable."""
    if s.fix_particles and s.particles_backend == "botok" and active_backend() is None:
        raise RuntimeError(
            "particles_backend is 'botok' but no Botok tokenizer is active. Install it "
            "(pip install -e packages/tibetan-particles) and check the TIBETAN_PARTICLES_TOKENIZER "
            "setting, or set particles_backend to 'regex' (genitive, quote and inclusive rules only).")


def particle_groups_for(s):
    """The rules step 4 runs: all of particle_groups with Botok, only the ones that can run without it
    with the regex backend."""
    if s.particles_backend == "botok":
        return list(s.particle_groups)
    return [g for g in s.particle_groups if g not in GROUPS_NEED_BOTOK]


def correct_lines_detailed(lines, device=DEVICE, progress=None, settings=None, **overrides):
    """Correct a list of lines and keep what each step did.

    Returns (results, failed): results[i] is a LineResult (original, corrected, step 4 edits);
    failed lists the line indexes where a chunk failed (those lines come back unchanged).
    `overrides` are Settings fields (fix_particles=True, batch_size=8, ...) that win over the
    config."""
    s = resolve_settings(settings, **overrides)
    require_particle_backend(s)
    pieces = [[sub for part in CHUNKS.findall(pre_process_text(line))
               for sub in split_long(part, s.max_chunk_chars)]
              for line in lines]
    todo, owner = [], []
    for n, parts in enumerate(pieces):
        for part in parts:
            if part.strip():
                todo.append(part)
                owner.append(n)
    guard = PRESETS[s.guards]
    chunk_scores = [] if guard else None
    outs, bad_chunks = correct_chunks(todo, device, s.batch_size, progress, s, chunk_scores)
    failed = sorted({owner[i] for i in bad_chunks})
    done = iter(outs)
    done_scores = iter(chunk_scores) if guard else None
    results = []
    for n, parts in enumerate(pieces):
        got, bounds, pos = [], [], 0
        for part in parts:
            sc = next(done_scores) if guard and part.strip() else None
            got.append(next(done) if part.strip() else part)
            bounds.append((pos, pos + len(part), sc))
            pos += len(part)
        if n in failed:
            results.append(LineResult(lines[n], lines[n], failed=True, chunks=len(parts)))
            continue
        out = "".join(got)
        rejected = []
        if guard:
            sent = "".join(parts)       # exactly what the model was given
            spans = ()
            if guard.protect:
                spans = [(p.start, p.end) for p in protected_spans(sent)]
            out, edits = apply_guards(sent, out, settings=guard, protected=spans, pieces=bounds)
            rejected = [e for e in edits if not e.accepted]
        applied = skipped = []
        if s.normalize_output:
            out = normalize(out)
        if s.fix_particles:
            report = fix_with_report(out, use_botok=s.particles_backend == "botok",
                                     protect=s.protect_spans, groups=particle_groups_for(s))
            out, applied, skipped = report.text, report.applied, report.skipped
        if s.add_shad_space:
            out = space_after_shad(out)
        results.append(LineResult(lines[n], out, chunks=len(parts),
                                  step4_applied=applied, step4_skipped=skipped,
                                  guard_rejected=rejected))
    return results, failed


def correct_lines(lines, device=DEVICE, normalize_output=None, add_shad_space=None,
                  batch_size=None, progress=None, fix_particles=None, settings=None,
                  guards=None, protect_spans=None, particle_groups=None):
    """Correct a list of lines. Returns (results, failed): results[i] is the
    corrected line, or the original line if any of its chunks failed, and
    failed lists those line indexes. Arguments left as None come from the config."""
    detailed, failed = correct_lines_detailed(
        lines, device, progress, settings, normalize_output=normalize_output,
        add_shad_space=add_shad_space, batch_size=batch_size, fix_particles=fix_particles,
        guards=guards, protect_spans=protect_spans, particle_groups=particle_groups)
    return [r.corrected for r in detailed], failed


def correct(texts, device=DEVICE, normalize_output=None, add_shad_space=None,
            batch_size=None, fix_particles=None, settings=None, guards=None, protect_spans=None,
            particle_groups=None):
    split = [t.split("\n") for t in texts]
    flat = [line for lines in split for line in lines]
    results, failed = correct_lines(flat, device, normalize_output,
                                    add_shad_space, batch_size,
                                    fix_particles=fix_particles, settings=settings,
                                    guards=guards, protect_spans=protect_spans,
                                    particle_groups=particle_groups)
    if failed:
        raise RuntimeError(f"{len(failed)} line(s) failed to correct")
    it = iter(results)
    return ["\n".join(next(it) for _ in lines) for lines in split]


def detail_meta(settings, elapsed):
    return {"model": MODEL_ID, "device": DEVICE, "tokenizer_backend": active_backend(),
            "particles_backend": particles_backend_name(settings),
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
