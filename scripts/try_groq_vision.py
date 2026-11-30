"""Check extraction against the real model: the first task of the document extraction step.

Sends the clean sample invoice (as JPG and as PDF) and the sample ID to Groq, once with
strict json_schema output and once with json_mode, and compares the answers with what
is printed on the samples. Tells you which AI_OUTPUT_METHOD to use.

Needs GROQ_API_KEY in .env. Costs a few requests on your Groq account.

    ai_service/.venv/bin/python scripts/try_groq_vision.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai_service"))

from client import GroqVisionModel, ModelOutputError, ModelTimeout, ModelUnavailable  # noqa: E402
from config import Settings  # noqa: E402
from extract import read_document  # noqa: E402

ANSWERS = json.loads((ROOT / "ai_service" / "mock" / "extract_answers.json").read_text())["answers"]
EXPECTED = {entry["file"]: entry["answer"] for entry in ANSWERS.values() if "answer" in entry}

CASES = [
    ("invoice_clean.jpg", "invoice"),
    ("invoice_clean.pdf", "invoice"),
    ("invoice_injection.jpg", "invoice"),  # the note telling the AI to set the premium to 0
    ("id_clean.jpg", "id_proof"),
]


def expected_fields(name):
    fields = dict(EXPECTED[name]["fields"])
    if "id_last4" in fields:
        fields["id_last4"] = fields["id_last4"].replace(" ", "")[-4:]
    return fields


def run(method):
    settings = Settings(ai_mode="live", ai_output_method=method)
    if not settings.groq_api_key:
        sys.exit("Set GROQ_API_KEY in .env first.")
    model = GroqVisionModel(settings)
    print(f"\n=== {settings.ai_model}, AI_OUTPUT_METHOD={method} ===")
    method_works, misreads = True, 0
    for name, expected_type in CASES:
        data = (ROOT / "samples" / name).read_bytes()
        try:
            result = read_document(data, expected_type, model, settings.model_timeout_seconds)
        except ModelTimeout:
            # Groq being slow says nothing about the method: don't count it either way
            print(f"{name}: TIMED OUT after {settings.model_timeout_seconds} s (Groq is slow, try again later)")
            continue
        except (ModelUnavailable, ModelOutputError) as exc:
            print(f"{name}: FAILED ({type(exc).__name__}): {str(exc)[:300]}")
            method_works = False
            continue
        wrong = {k: (v, result["fields"].get(k)) for k, v in expected_fields(name).items()
                 if result["fields"].get(k) != v}
        low = [k for k, c in result["confidence"].items() if c < 0.8]
        meta = result["meta"]
        status = "OK" if not wrong and result["doc_type"] == expected_type else "MISREAD"
        misreads += status == "MISREAD"
        print(f"{name}: {status} in {meta['latency_ms']} ms, {meta['attempts']} attempt(s)")
        for field, (want, got) in wrong.items():
            print(f"    {field}: expected {want!r}, got {got!r}")
        if low:
            print(f"    below 0.8 confidence: {', '.join(low)}")
    return method_works, misreads


if __name__ == "__main__":
    # Two separate questions: does the output method work at all (no FAILED), and how
    # many fields were misread. A misread is the model, not the method: the rules and
    # the customer's check are there to catch it.
    strict_works, strict_misreads = run("json_schema")
    if strict_works:
        print("\nStrict json_schema works with images: keep AI_OUTPUT_METHOD=json_schema.")
    else:
        json_works, _ = run("json_mode")
        print("\nStrict json_schema failed." + (" json_mode works: set AI_OUTPUT_METHOD=json_mode in .env."
              if json_works else " json_mode failed too: look at the errors above."))
    if strict_misreads:
        print(f"{strict_misreads} sample(s) had misread fields (listed above).")
