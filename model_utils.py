"""
Shared model-loading utilities used by both detection pipelines
(plate_detection.py and road_damage_detection.py).
"""

import os


class ModelNotFoundError(Exception):
    """Raised when a YOLO weights file can't be found on disk."""
    pass


_yolo_models = {}   # model_path -> loaded YOLO instance
_ocr_reader = None  # single shared EasyOCR reader


def load_yolo_model(model_path):
    """Loads (and caches) a YOLO model from the given weights path.
    Supports loading multiple distinct models (e.g. plate detector and
    road damage detector) by caching per path."""
    if model_path in _yolo_models:
        return _yolo_models[model_path]

    if not os.path.exists(model_path):
        raise ModelNotFoundError(
            f"YOLO weights not found at '{model_path}'. "
            f"Place your trained model file there."
        )

    # PyTorch >= 2.6 defaults torch.load's weights_only to True, which
    # blocks loading YOLO checkpoints (they pickle model classes, not
    # just raw tensors). These are your own trained model files, so
    # it's safe to load fully - patch the default back to False just
    # for this load.
    import torch
    _original_torch_load = torch.load

    def _patched_torch_load(*args, **kwargs):
        kwargs.setdefault("weights_only", False)
        return _original_torch_load(*args, **kwargs)

    torch.load = _patched_torch_load
    try:
        from ultralytics import YOLO
        model = YOLO(model_path)
    finally:
        torch.load = _original_torch_load

    _yolo_models[model_path] = model
    return model


def get_ocr_reader():
    global _ocr_reader
    if _ocr_reader is None:
        import easyocr
        try:
            import torch
            use_gpu = torch.cuda.is_available()
        except Exception:
            use_gpu = False
        _ocr_reader = easyocr.Reader(["en"], gpu=use_gpu)
    return _ocr_reader


def warmup_model(model_path):
    """Returns True if the model at model_path loaded successfully,
    False if the weights file is missing (doesn't raise)."""
    try:
        load_yolo_model(model_path)
        return True
    except ModelNotFoundError:
        return False
