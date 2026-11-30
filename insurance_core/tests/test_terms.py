from insurance_core import terms


def test_get_section_by_id():
    section = terms.get_section("ADD-ZD-1")
    assert section["title"]
    assert terms.get_section("NOPE-1") is None


def test_sections_for_includes_general_sections():
    ids = [s["id"] for s in terms.sections_for(["MG"])]
    assert "GEN-IDV-1" in ids
    assert "ADD-EP-1" in ids
    assert "PLAN-TPS-1" not in ids


def test_prompt_text_heads_every_section_with_its_id():
    text = terms.as_prompt_text()
    for section_id in terms.section_ids():
        assert f"[{section_id}]" in text


def test_callers_cannot_change_the_cached_terms():
    terms.all_sections()[0]["text"] = "changed"
    assert terms.all_sections()[0]["text"] != "changed"
