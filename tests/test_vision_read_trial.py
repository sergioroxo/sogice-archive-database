"""scripts/vision_read_trial.py: read-v4 with and without the page image; located quotes boxed on the page."""
import base64
import json
import sys
from pathlib import Path

from archive import read
from archive.config import RoleConfig
from archive.ollama import ChatResult

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import vision_read_trial as trial  # noqa: E402

PAGE = "Pray the Prayer\n\n“God, please make me willing.”\n\nA ministry of Brothers Road"
ROLE = RoleConfig(name="reading", model="reader:31b", temperature=0.0,
                  extra={"num_predict": 4096, "num_ctx": 32768, "keep_alive": "10m"})


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat_json(self, model, messages, **options):
        self.calls.append((model, messages, options))
        data = self.replies.pop(0)
        return ChatResult(data=data, text=json.dumps(data), model=model, seconds=3.0, prompt_tokens=500,
                          output_tokens=80, done_reason="stop")


def reply(*statements):
    return {"statements": {"P1": [{"quote": q, "speaker": who, "quoted_party": "", "intermediary": "",
                                   "attribution": "direct_quote", "stance": stance, "claim": False}
                                  for q, who, stance in statements]},
            "entities": [], "relations": []}


def test_units_are_slices_of_whole_paragraphs():
    text = "One.\n\nTwo two.\n\n" + "x" * 30 + "\n\nLast."
    units = trial.units_from_text(text, target=20)
    assert [u["text"] for u in units] == ["One.\n\nTwo two.", "x" * 30, "Last."]
    assert all(text[u["start"]:u["start"] + len(u["text"])] == u["text"] for u in units)
    assert trial.units_from_text("Short page.")[0]["start"] == 0


def test_read_page_attaches_the_image_only_when_asked_and_locates_in_the_text():
    client = FakeClient([reply(("please make me willing", "Brothers Road", "endorses"),
                               ("words only on the picture", "X", "unclear"))] * 2)
    prompt = read.load_prompt("read-v4")
    plain = trial.read_page(client, ROLE, prompt, "Site: example.org", PAGE)
    seen = trial.read_page(client, ROLE, prompt, "Site: example.org", PAGE, image=b"\x89PNG")
    first, second = client.calls[0][1][1], client.calls[1][1][1]
    assert "images" not in first and trial.IMAGE_NOTE not in first["content"]
    assert second["content"].startswith(trial.IMAGE_NOTE) and base64.b64decode(second["images"][0]) == b"\x89PNG"
    assert client.calls[0][1][0]["content"] == prompt.text == client.calls[1][1][0]["content"]
    assert client.calls[0][2]["think"] is False and client.calls[0][2]["num_ctx"] == 32768
    for run in (plain, seen):
        located, lost = run["statements"]
        assert located["located"] and PAGE[located["start"]:located["end"]] == "please make me willing"
        assert not lost["located"] and lost["start"] is None


def test_compare_pairs_by_span_and_flags_changes():
    def s(start, end, speaker, stance="endorses"):
        return {"located": True, "start": start, "end": end, "speaker": speaker, "stance": stance,
                "attribution": "direct_quote", "quote": "q"}
    text_run = {"statements": [s(0, 10, "Brothers Road"), s(20, 30, "Alice"), s(50, 60, "Bob"),
                               {"located": False, "quote": "lost"}], "seconds": 10, "input_tokens": 400}
    image_run = {"statements": [s(2, 12, "Eddie Capparucci"), s(20, 30, " alice ", "criticizes"),
                                s(80, 90, "Carol")], "seconds": 14, "input_tokens": 1800}
    c = trial.compare(text_run, image_run)
    assert [(p["speaker_changed"], p["stance_changed"]) for p in c["pairs"]] == [(True, False), (False, True)]
    assert [x["speaker"] for x in c["only_text"]] == ["Bob"] and [x["speaker"] for x in c["only_image"]] == ["Carol"]
    assert len(c["unlocated_text"]) == 1 and c["seconds"] == (10, 14)


TSV = "\t".join(["level", "page_num", "block_num", "par_num", "line_num", "word_num", "left", "top", "width",
                 "height", "conf", "text"]) + "\n"


def tsv_row(block, line, word, left, top, text):
    return "\t".join(map(str, [5, 1, block, 1, line, word, left, top, 40, 12, 95, text])) + "\n"


def test_quotes_are_matched_to_tesseract_words_in_any_order():
    # Tesseract read the right-hand box first; the transcription has the left one first.
    tsv = (TSV + tsv_row(2, 1, 1, 300, 10, "Right") + tsv_row(2, 1, 2, 350, 10, "box.")
           + tsv_row(1, 1, 1, 10, 10, "God,") + tsv_row(1, 1, 2, 60, 10, "please") + tsv_row(1, 2, 1, 10, 30, "make")
           + tsv_row(1, 2, 2, 60, 30, "me") + tsv_row(1, 2, 3, 110, 30, "wilIing.") + tsv_row(1, 2, 4, 160, 30, "|"))
    words = trial.tsv_words(tsv)
    assert [w["norm"] for w in words] == ["right", "box", "god", "please", "make", "me", "wiliing"]
    text = "“God, please make me willing.” Right box."
    quote = trial.span_words(text, 0, text.index(" Right"))
    hits = trial.match_quote(quote, words)
    assert [words[k]["norm"] for k in hits] == ["god", "please", "make", "me"]   # the misread word gets no box
    assert trial.line_rects(words, hits) == [(10, 10, 100, 22), (10, 30, 100, 42)]
    assert trial.match_quote(["nothing", "here"], words) == [] and trial.match_quote([], words) == []
    # a line's first words that Tesseract put in a block of their own are found too
    split = TSV + tsv_row(3, 1, 1, 10, 50, "please") + tsv_row(3, 1, 2, 60, 50, "keep") + tsv_row(3, 1, 3, 110, 50, "going") \
        + tsv_row(4, 1, 1, 10, 90, "Other") + tsv_row(4, 1, 2, 60, 90, "text") + tsv_row(5, 1, 1, 160, 50, "I") \
        + tsv_row(5, 1, 2, 200, 50, "was") + tsv_row(5, 1, 3, 240, 50, "the") + tsv_row(5, 1, 4, 280, 50, "first")
    split_words = trial.tsv_words(split)
    got = trial.match_quote("i was the first please keep going".split(), split_words)
    assert sorted(split_words[k]["norm"] for k in got) == sorted("i was the first please keep going".split())
    # a title Tesseract did not read: one stray common word is no place for a box
    assert trial.match_quote(["power", "to", "change", "box"], words) == []


def test_sentence_spans_skip_short_ones():
    text = "Yes. The first long sentence here. A second one, also long! Third sentence (with a bracket.) End"
    spans = trial.sentence_spans(text, 1)
    assert [text[a:b] for a, b in spans] == ["The first long sentence here.", "A second one, also long!",
                                             "Third sentence (with a bracket.)"]
    assert trial.sentence_spans(text, 2) == spans[::2]
