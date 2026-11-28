"""Framehouse local director engine, compatible with Python 3.9+."""
from .library import run_skill, skills
from .providers import ProviderError, libtv_available as libtv_ready, model_settings
from .storyboard import plan


def model_ready():
    try:
        model_settings()
        return True
    except ProviderError:
        return False


__all__ = ["plan", "run_skill", "skills", "model_ready", "libtv_ready"]
