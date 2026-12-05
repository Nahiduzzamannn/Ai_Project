"""Tolerant parsing of JSON replies from AI models."""

import json
import re

# Commands starting with n/r/t look like the JSON escapes \n \r \t, so they are listed by name.
_NRT_COMMANDS = (
    r"(?:neq|nabla|neg|notin|not|nmid"
    r"|rho|rightarrow|right|rangle|rceil|rfloor|rm"
    r"|times|theta|tanh|tan|tau|textbf|textit|textrm|text|tfrac|tilde|triangle|therefore|top)(?![a-zA-Z])"
    # Short ones also reject "e)" / "u." / "o." so that a newline before a list label survives
    r"|(?:ne|nu|to)(?![a-zA-Z.)])"
)
_BACKSLASH = re.compile(
    r'(\\[\\"/])'                      # group 1: an escape that is already correct, keep it
    r"|\\(?=[bf][a-zA-Z]"              # \frac, \beta: models never mean form feed / backspace
    r"|" + _NRT_COMMANDS +
    r"|u(?![0-9a-fA-F]{4})"            # \underline, \uparrow
    r'|[^bfnrtu"\\/])'                 # \sqrt, \alpha, \{ ... (invalid JSON as written)
)


def robust_json_loads(raw: str) -> dict:
    """Parse a model's JSON reply, repairing LaTeX backslashes, trailing commas, keys and fences."""
    if not raw or not isinstance(raw, str):
        return {}

    text = raw.strip()
    # Only look for a fence when the reply is not already JSON: a "reply" string may contain one
    if "```" in text and not text.startswith(("{", "[")):
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
        text = match.group(1).strip() if match else re.sub(r"```(?:json)?", "", text, flags=re.IGNORECASE).strip()

    # Must run before the first parse: "\frac" is valid JSON and would silently become a form feed
    text = _BACKSLASH.sub(lambda m: m.group(1) or "\\\\", text)
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        pass

    # Trailing commas before } or ]
    text = re.sub(r",\s*([\]}])", r"\1", text)
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        pass

    # Unquoted or single-quoted property keys
    text = re.sub(r"([{,\s])([a-zA-Z_][a-zA-Z0-9_]*)\s*:", r'\1"\2":', text)
    text = re.sub(r"'([a-zA-Z0-9_]+)'\s*:", r'"\1":', text)
    return json.loads(text, strict=False)
