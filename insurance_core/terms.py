"""Policy terms, split into sections with IDs such as ADD-ZD-1 (docs/design.md section 8.2).

The assistant's lookup_policy_terms tool passes these to the model, and its guard checks
that every section ID a policy answer cites is one returned by section_ids().
"""

import json
from functools import lru_cache

from insurance_core import DATA_DIR

ALL = "ALL"


@lru_cache
def _load():
    with open(DATA_DIR / "policy_terms.json", encoding="utf-8") as f:
        sections = json.load(f)["sections"]
    return tuple(sections)


def all_sections():
    """Every section, in file order. Copies, so callers can't change the cached data."""
    return [dict(s) for s in _load()]


def section_ids():
    return {s["id"] for s in _load()}


def get_section(section_id):
    """One section by ID, or None."""
    for s in _load():
        if s["id"] == section_id:
            return dict(s)
    return None


def sections_for(codes):
    """Sections that apply to any of the given plan or add-on codes, plus the general ones."""
    wanted = set(codes) | {ALL}
    return [dict(s) for s in _load() if wanted & set(s["applies_to"])]


def as_prompt_text(sections=None):
    """Sections as plain text for a model prompt, one block per section, each headed by its ID."""
    sections = all_sections() if sections is None else sections
    return "\n\n".join(f"[{s['id']}] {s['title']}\n{s['text']}" for s in sections)
