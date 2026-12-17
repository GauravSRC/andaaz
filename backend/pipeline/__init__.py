"""Lightweight public API. Media dependencies are loaded only by worker stages."""

from pathlib import Path

from .fixture import chai
from .matcher import compile_recipe
from .models import PipelineError, Recipe, confirm

__all__ = ["PipelineError", "Recipe", "confirm", "run_stage", "sample"]


def sample(source_id: str = "sample") -> Recipe:
    return compile_recipe(chai(source_id))


def run_stage(stage: str, directory: Path, context: dict) -> dict:
    from .stages import run

    return run(stage, directory, context)
