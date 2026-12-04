"""Hosted FastAPI app and the single Gradio page.

`tibetan_spellcheck.api` is the local server. This module is what Modal serves:
the same correction pipeline, the structured result, and a page at /ui.
It does not import Modal. `run(text, overrides)` returns that result plus
latency_ms, device and cold.
"""
import html
import json
import os
import tempfile
import traceback
from pathlib import Path
from typing import Optional

import gradio as gr
from fastapi import Body, FastAPI, Header, HTTPException
from tibetan_particles import GROUPS

from .model import DEVICE, MODEL_ID
from .service import (MAX_TEXT_CHARS, EXAMPLES, RequestError, bearer_ok,
                      default_particle_groups, example_by_title, format_status, load_txt,
                      render_diff_html, validate_correct_request)

_OUT = Path(tempfile.gettempdir()) / "tispell-corrected"

_CSS = """
.diff { white-space: pre-wrap; font-size: 1.05rem; line-height: 1.7; }
.diff-del { background: #ffd5d5; text-decoration: line-through; }
.diff-ins { background: #d7f5d7; text-decoration: none; }
.diff-same { margin: 0 0 0.4rem 0; color: #2d5a2d; }
"""


def _checked(run, text, fix_particles, groups, guards, add_shad_space):
    payload = {
        "text": "" if text is None else text,
        "fix_particles": bool(fix_particles),
        "guards": guards or "off",
        "add_shad_space": bool(add_shad_space),
        "particle_groups": list(groups or []),
    }
    text, overrides = validate_correct_request(payload)
    return run(text, overrides)


def _message(exc):
    traceback.print_exc()
    if isinstance(exc, RequestError):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


def _options():
    with gr.Row():
        fix_particles = gr.Checkbox(label="Fix particles", value=False)
        add_shad_space = gr.Checkbox(label="Add space after shad (།)", value=False)
    guards = gr.Radio(["off", "balanced", "strict"], value="off", label="Guard preset")
    groups = gr.CheckboxGroup(list(GROUPS), value=default_particle_groups(), label="Particle groups")
    return fix_particles, groups, guards, add_shad_space


def build_demo(run):
    """Inference tab and testing tab."""
    first = EXAMPLES[0]
    opening_note, _ = _about(first["title"])

    def infer(text, fix_particles, groups, guards, add_shad_space):
        try:
            result = _checked(run, text, fix_particles, groups, guards, add_shad_space)
        except Exception as exc:
            message = _message(exc)
            return "", f"<p>{html.escape(message)}</p>", message
        return (result["corrected"],
                render_diff_html(result["original"], result["corrected"]),
                format_status(result))

    def show_example(title):
        try:
            return _about(title)
        except RequestError as exc:
            return str(exc), ""

    def run_example(title):
        try:
            example = example_by_title(title)
            result = _checked(run, example["text"], example["fix_particles"],
                              default_particle_groups(), example["guards"], example["add_shad_space"])
        except Exception as exc:
            message = _message(exc)
            return "", "", f"<p>{html.escape(message)}</p>", message, ""
        return (result["original"], result["corrected"],
                render_diff_html(result["original"], result["corrected"]),
                format_status(result), json.dumps(result, ensure_ascii=False, indent=2))

    def run_file(upload, fix_particles, groups, guards, add_shad_space):
        if not upload:
            return None, "Choose a .txt file.", ""
        path = upload if isinstance(upload, str) else getattr(upload, "name", "")
        try:
            text = load_txt(Path(path).name, Path(path).read_bytes())
            result = _checked(run, text, fix_particles, groups, guards, add_shad_space)
        except Exception as exc:
            return None, _message(exc), ""
        _OUT.mkdir(exist_ok=True)
        handle, name = tempfile.mkstemp(
            prefix=Path(path).stem + ".", suffix=".corrected.txt", dir=_OUT)
        os.close(handle)
        Path(name).write_text(result["corrected"], encoding="utf-8")
        return name, format_status(result), json.dumps(result, ensure_ascii=False, indent=2)

    with gr.Blocks(title="Tibetan spell checker", css=_CSS) as demo:
        gr.Markdown(
            f"# Tibetan spell checker\n\nModel `{MODEL_ID}`. "
            f"Up to {MAX_TEXT_CHARS:,} characters; longer text is split into pieces by the checker."
        )
        with gr.Tabs():
            with gr.Tab("Inference"):
                text = gr.Textbox(label="Tibetan text", lines=8)
                fix_particles, groups, guards, add_shad_space = _options()
                go = gr.Button("Correct")
                corrected = gr.Textbox(label="Corrected text", lines=8)
                diff = gr.HTML()
                status = gr.Textbox(label="Latency", interactive=False)
                go.click(infer, [text, fix_particles, groups, guards, add_shad_space],
                         [corrected, diff, status], concurrency_limit=1)

            with gr.Tab("Testing"):
                gr.Markdown("### Examples")
                picked = gr.Dropdown([e["title"] for e in EXAMPLES], value=first["title"],
                                     label="Example")
                note = gr.Textbox(label="About this example", interactive=False, value=opening_note)
                example_text = gr.Textbox(label="Example text", lines=3, interactive=False,
                                          value=first["text"])
                run_ex = gr.Button("Run example")
                ex_out = gr.Textbox(label="Corrected text", lines=3)
                ex_diff = gr.HTML()
                ex_status = gr.Textbox(label="Latency", interactive=False)

                gr.Markdown("### Upload a .txt file")
                upload = gr.File(label="Text file", file_types=[".txt"], type="filepath")
                f_fix, f_groups, f_guards, f_shad = _options()
                run_up = gr.Button("Correct file")
                download = gr.File(label="Corrected .txt")
                file_status = gr.Textbox(label="Latency", interactive=False)

                gr.Markdown("### Raw JSON")
                raw = gr.Code(language="json", label="Last example or file", lines=18)

                picked.change(show_example, [picked], [note, example_text])
                run_ex.click(run_example, [picked],
                             [example_text, ex_out, ex_diff, ex_status, raw], concurrency_limit=1)
                run_up.click(run_file, [upload, f_fix, f_groups, f_guards, f_shad],
                             [download, file_status, raw], concurrency_limit=1)
    demo.queue(max_size=8)
    return demo


def _about(title):
    example = example_by_title(title)
    flags = "particles on" if example["fix_particles"] else "particles off"
    return (f"{example['note']} This run uses {flags}, guards {example['guards']}.",
            example["text"])


def build_app(run):
    """FastAPI app: /health, /correct, and the page mounted at /ui."""
    app = FastAPI(title="Tibetan spell checker")

    @app.get("/")
    def root():
        return {"health": "/health", "correct": "/correct", "ui": "/ui"}

    @app.get("/health")
    def health():
        return {"status": "ok", "model": MODEL_ID, "device": DEVICE}

    @app.post("/correct")
    def correct(payload: dict = Body(...), authorization: Optional[str] = Header(default=None)):
        expected = os.environ.get("TISPELL_API_TOKEN", "")
        if not bearer_ok(authorization, expected):
            raise HTTPException(status_code=401, detail="Missing or invalid bearer token")
        try:
            text, overrides = validate_correct_request(payload)
        except RequestError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return run(text, overrides)

    demo = build_demo(run)
    _OUT.mkdir(parents=True, exist_ok=True)
    return gr.mount_gradio_app(
        app, demo, path="/ui",
        allowed_paths=[str(_OUT)],
        max_file_size="2mb",
    )
