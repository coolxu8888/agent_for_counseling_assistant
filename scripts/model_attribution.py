"""Public model names, kept separate from credentials and provider diagnostics."""

import re

from run_model_eval import load_deepseek_config


_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z")
_SECRET_LIKE = re.compile(
    r"(?:^|[-_/])(?:sk|rk|pk|secret|password|bearer|token|api[_-]?key)(?:[-_/]|$)",
    re.IGNORECASE,
)


def sanitize_model_id(value):
    if not isinstance(value, str):
        return None
    model_id = value.strip()
    if (not _MODEL_ID.fullmatch(model_id) or "//" in model_id or ".." in model_id
            or _SECRET_LIKE.search(model_id)):
        return None
    return model_id


def model_display_name(model_id):
    """Format identifiers without inventing a version for a moving alias."""
    if model_id.lower() in {"deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"}:
        return "DeepSeek Flash"
    if not model_id.lower().startswith("deepseek-"):
        return model_id
    labels = {"flash": "Flash", "pro": "Pro", "chat": "Chat", "reasoner": "Reasoner"}
    parts = model_id[len("deepseek-"):].split("-")
    formatted = [
        "V" + part[1:] if re.fullmatch(r"v\d+(?:\.\d+)*", part, re.IGNORECASE)
        else labels.get(part.lower(), part)
        for part in parts
    ]
    return "DeepSeek " + " ".join(formatted)


def model_attribution(model_id, *, source="configured"):
    clean_id = sanitize_model_id(model_id)
    if clean_id is None or source not in {"configured", "response"}:
        return None
    return {"model_id": clean_id, "display_name": model_display_name(clean_id), "source": source}


def configured_model_attribution(config_loader=None):
    """Read the same configuration as generation without issuing a model request."""
    try:
        config = (config_loader or load_deepseek_config)()
        return model_attribution(config.model)
    except Exception:
        return None


def run_model_attribution(metadata):
    if not isinstance(metadata, dict):
        return None
    return (model_attribution(metadata.get("response_model"), source="response")
            or model_attribution(metadata.get("model")))
