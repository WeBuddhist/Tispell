from .config import Settings, get_settings, load_settings
from .correct import correct, correct_detailed
from .model import DEVICE, MODEL_ID, get_model

__version__ = "0.1.0"
__all__ = ["correct", "correct_detailed", "Settings", "load_settings", "get_settings",
           "get_model", "MODEL_ID", "DEVICE"]
