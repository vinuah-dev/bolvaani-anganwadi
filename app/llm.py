"""Optional Claude-based extraction. Used only when ANTHROPIC_API_KEY is set.

Without a key, or if the call fails, the server falls back to parser.extract().
"""
import json
import os

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")

_NULLABLE_STR = {"type": ["string", "null"]}
_NULLABLE_NUM = {"type": ["number", "null"]}
_NULLABLE_BOOL = {"type": ["boolean", "null"]}

SCHEMA = {
    "type": "object",
    "properties": {
        "beneficiary_name": _NULLABLE_STR,
        "guardian_name": _NULLABLE_STR,
        "type": {"type": ["string", "null"], "enum": ["child", "pregnant", "lactating", None]},
        "sex": {"type": ["string", "null"], "enum": ["M", "F", None]},
        "age_months": _NULLABLE_NUM,
        "pregnancy_months": _NULLABLE_NUM,
        "weight_kg": _NULLABLE_NUM,
        "height_cm": _NULLABLE_NUM,
        "vaccines_given": {"type": "array", "items": {"type": "string", "enum": [
            "BCG", "OPV", "Penta", "Rota", "IPV", "MR", "DPT", "Hep B", "Vitamin A", "JE"]}},
        "ration_given": _NULLABLE_BOOL,
        "ration_next_month": {"type": "boolean"},
    },
    "required": ["beneficiary_name", "guardian_name", "type", "sex", "age_months", "pregnancy_months",
                 "weight_kg", "height_cm", "vaccines_given", "ration_given", "ration_next_month"],
    "additionalProperties": False,
}

SYSTEM = (
    "You turn one spoken note from an Indian Anganwadi worker into a register entry. "
    "The note may be in Hindi, Marathi, Bhojpuri or English, in Devanagari or romanised, often code-mixed. "
    "Extract only what was said; use null for anything not said. Never guess a weight, height or age. "
    "beneficiary_name is the child (or the woman, for pregnant/lactating entries); guardian_name is the parent. "
    "Keep names in the script they were spoken in. 'beti/मुलगी' means sex F, 'beta/मुलगा' means M. "
    "Convert spoken fractions: saadhe 8 = 8.5, dedh = 1.5, dhai = 2.5. Age in months: '2 saal' = 24. "
    "vaccines_given lists vaccines given today, using the enum names (khasra/measles = MR, polio = OPV). "
    "ration_given is true only if ration was given today; ration_next_month is true if it is due next month."
)


def enabled():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def extract(text):
    """Return a fields dict, or None if the LLM is unavailable or declined."""
    if not enabled():
        return None
    try:
        import anthropic
    except ImportError:
        return None
    try:
        client = anthropic.Anthropic(timeout=20.0, max_retries=1)
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=2000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": text}],
        )
    except anthropic.APIConnectionError:
        return None
    except anthropic.RateLimitError:
        return None
    except anthropic.APIStatusError:
        return None
    if response.stop_reason in ("refusal", "max_tokens"):
        return None
    for block in response.content:
        if block.type == "text":
            try:
                return json.loads(block.text)
            except json.JSONDecodeError:
                return None
    return None
