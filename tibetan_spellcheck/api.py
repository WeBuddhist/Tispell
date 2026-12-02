"""REST API: uvicorn tibetan_spellcheck.api:app"""
import threading
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import FastAPI
from pydantic import BaseModel

from .config import get_settings
from .correct import correct, correct_detailed
from .model import DEVICE, MODEL_ID, get_model

_infer_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app):
    get_model()
    yield


app = FastAPI(title="Tibetan spell checker", lifespan=lifespan)


class CorrectRequest(BaseModel):
    text: str
    # None = use the server's config (default: off); true/false overrides it for this request
    add_shad_space: Optional[bool] = None
    fix_particles: Optional[bool] = None
    protect_spans: Optional[bool] = None
    guards: Optional[str] = None            # "off", "balanced" or "strict"
    particle_groups: Optional[List[str]] = None   # e.g. ["genitive", "quote"]
    # true = also return the structured result (changed spans, step 4 edits, metadata)
    detailed: bool = False


class CorrectResponse(BaseModel):
    corrected: str
    detail: Optional[dict] = None


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_ID, "device": DEVICE}


@app.get("/config")
def config():
    """The settings the server is running with (from TIBETAN_SPELLCHECK_CONFIG, else defaults)."""
    return get_settings().to_dict()


@app.post("/correct", response_model=CorrectResponse)
def correct_endpoint(req: CorrectRequest):
    overrides = dict(add_shad_space=req.add_shad_space, fix_particles=req.fix_particles,
                     protect_spans=req.protect_spans, guards=req.guards,
                     particle_groups=req.particle_groups)
    with _infer_lock:
        if req.detailed:
            detail = correct_detailed([req.text], **overrides)[0]
            return CorrectResponse(corrected=detail["corrected"], detail=detail)
        corrected = correct([req.text], add_shad_space=req.add_shad_space,
                            fix_particles=req.fix_particles, protect_spans=req.protect_spans,
                            guards=req.guards, particle_groups=req.particle_groups)[0]
    return CorrectResponse(corrected=corrected)
