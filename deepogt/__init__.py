"""DeepOGT - optimal growth temperature prediction from genome assemblies."""

__version__ = "v1.0.0"

from . import _pipeline as _pipeline

_original_resolve_mode = _pipeline.resolve_mode


def _validated_resolve_mode(mode="auto"):
    if mode not in ("auto", "cpu", "gpu"):
        raise ValueError("unknown predictor mode: %s" % mode)
    return _original_resolve_mode(mode)


_pipeline.resolve_mode = _validated_resolve_mode
