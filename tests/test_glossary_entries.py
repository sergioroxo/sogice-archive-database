"""scripts/glossary_entries.py: definitions in the glossaries, found by their layout (no model)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import glossary_entries as ge  # noqa: E402

TEXT = """Glossary of terms
- Asexual - Someone who has little or no interest in sexual activity.
Conversion therapy: Efforts to change a person's sexual orientation
or gender identity, often in religious settings.
Note: this list is not complete and will be updated.
R Radical Feminism: a strand of feminism that began in the 1960s.
Retrieved April 10, 2023, from https://example.org/glossary.pdf and elsewhere too
trans people as perpetually transitioning: e.g. they may see woman as
Ally — A person who supports others in many ways.
"""


def test_entries_keep_verbatim_spans_and_run_on_over_broken_lines():
    found = ge.entries(TEXT)
    terms = [e["term"] for e in found]
    assert terms == ["Asexual", "Conversion therapy", "Radical Feminism", "Ally"]
    for e in found:                                           # every span is the text itself
        assert TEXT[e["term_start"]:e["term_end"]] == e["term"]
        assert TEXT[e["def_start"]:e["def_end"]] == e["definition"]
    ct = found[1]["definition"]
    assert ct.startswith("Efforts to change") and ct.endswith("often in religious settings.")   # run on
    assert found[0]["definition"] == "Someone who has little or no interest in sexual activity."


def test_variants_strip_parentheses_and_split_slashes():
    assert ge._variants("AFAB / AMAB (Assigned at birth)") == ["AFAB / AMAB (Assigned at birth)", "AFAB / AMAB", "AFAB", "AMAB"]
