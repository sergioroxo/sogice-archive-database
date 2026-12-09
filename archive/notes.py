"""Note markers: the note a "[3]" in a reader's statement points at, and the work that note names (rule notes/v1).

Sérgio's week-1 sample (24 Nov 2026) found a statement in RationalWiki's "TERF glossary" ending in a note marker
"[3]" whose note names the article the statement came from ("TERF Warning Signs to Look Out For", Medium.com,
2018). The readers quote the statement and pass over the marker. This pass follows the marker
to its note. Software only, no model; the marker and the note are found by their shape, never by meaning.

1. **Markers** (``find_markers``): "[3]", "[4–6]", "[4, 5]" anywhere; a bare superscript number glued to a word or
   its punctuation ("retracted.1 Another", "Example,10 Next", "trait.2,8") when the page has no bracketed ones.
   Group markers ("[note 2]", "[a]") point at another list and are left out.
2. **Note lists** (``find_lists``), in the whole text of one version (its passages joined, gap-free):

   - *MediaWiki* ("arrow"): lines opening with "↑" (or "^"), numbered by their order. A note cited more than once
     prints back-links: "↑ 3.0 3.1" (RationalWiki; the printed number is a checkpoint) or "1 2 3 Title"
     (Wikipedia, no arrow; the count of uses). A heading line ("Notes[edit]", "References") ends a list; lines
     between two notes (sub-items) belong to the note before.
   - *Numbered*: lines opening with "[3]", "3." or "3)" (or a bare "3 " under a notes heading), counting 1, 2, 3…
     A bare or dotted list must follow a notes heading (Notes, Endnotes, Footnotes, References, Sources,
     Bibliography, Works cited, Citations), so a numbered list in the body is not taken for notes. A note runs to
     the next number, or to a blank line or page break once it reads as finished (a PDF breaks lines inside one);
     the last note of a list takes a further line only while it reads as unfinished.
   - *Bullets*: an ordered list whose numbers the page's text lost ("- A. Writer, Workbook …") right under a notes
     heading, numbered by order.

3. **Certainty** (``resolve``): a marker is resolved only when the list it points at is beyond doubt.

   - MediaWiki: exactly one arrow list has as many notes as the highest marker number in the rest of the text, at
     least 90% of the numbers are cited, every printed checkpoint is the note's place in the list, and at least
     90% of the notes cited several times are cited as often as their back-links say (give or take one marker the
     extraction lost or repeated). Wikipedia prints such a note "1 2 3 Title", without the arrow.
   - Numbered and bullet lists: the markers between the previous list (or the start) and this one count up from 1
     (a number may repeat; up to three superscripts in a row the extraction lost may be missing), start again
     nowhere (chapter notes
     gathered at the end of a book are left out), reach exactly the list's last number, and cite at least 80% of
     its notes. A list served by bare superscripts, or numbered by order only, has at least 3 notes.

   Anything else is left out, with the reason counted in the report.
4. **The record**, for each reader statement (a standing, located usage of a reading run that names no entity or
   concept: a name mention is not a statement) whose quote holds a marker or is followed by one (after closing
   punctuation at most):

   - a **usage**: the note, its words located by software in its passage (``found_by`` 'exact_match': a fixed
     shape, like the credit lines), attributed to the source's author, else its publisher, editorial narration;
   - a **relation** ``<this source> cites <the work the note names>`` (the vocabulary's ``cites``), the note usage
     its evidence. The work is named as the note writes it (the citation, whitespace folded); a quoted title is
     kept in the decision. It links to a registry entity only by exact label or variant (``definitions.Names``),
     the title first; any other is a candidate, never added;
   - the **statements** that carry the marker are linked in both 'propose' decisions (``new_state.statements``:
     their usage ids), not through ``relation_usage``: reconcile finds a reading run's relations through the
     usages linked to them, and would take a note's relation for one reader's;
   - a note that names no work is left out and counted: "Ibid." and the like (they point at the note before),
     a note that is only a number or a link mark, and an explanatory note under a Notes heading (``names_a_work``:
     prose with no address, page, publisher, "et al.", scripture reference or year in it). Under a References
     (Sources, Bibliography…) heading every note is taken as a citation.

5. **Decisions**: a 'propose' decision under ``rule:notes/v1`` for every usage and relation, with the marker, the
   note number, the list and the check it passed. Running a source again supersedes its earlier note records
   (not those a person has ruled on); ``undo(run_id)`` rejects a run's records. The relation rules leave these
   relations alone (``rules.SOFTWARE_RELATIONS``).
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .db import canonical_json, record_decision, utc_now
from .passages import sha256_text

RULE = "notes/v1"
ACTOR_ID = f"rule:{RULE}"
JOB = "notes"
MAX_NUMBER = 999
ARROW_COVERAGE = 0.9        # share of a MediaWiki list's numbers the text must cite
CHAIN_COVERAGE = 0.8        # share of a numbered or bullet list's numbers the markers must cite
MIN_ORDER_ONLY_NOTES = 3    # a list checked by superscripts or by order only has at least this many notes
MAX_LOST = 3                # superscripts in a row the text may have lost (the count still has to reach the list's end)
MAX_GAP = 4                 # characters of closing punctuation between a quote and the marker that follows it
MAX_NOTE_CHARS = 1500       # the last note of a list ends here at the latest
MAX_NOTE_LINES = 40         # lines one MediaWiki note may run over (sub-items)
SHORT_TITLE_WORDS = 12      # a note this short with no citation signs is a title or link text
LONG_NOTE_WORDS = 40        # a longer note needs an address or a citation sign, or a year at its end
CITATION_TAIL_WORDS = 12    # "the end" of a long note

# --------------------------------------------------------------------------- markers

_BRACKET = re.compile(r"\[(\d{1,3})((?:[ \t]*[,–-][ \t]*\d{1,3})*)\]")
_GROUP = re.compile(r"\[(?:note|Note|NOTE|nb|NB|n|lower-alpha|upper-alpha)[ \t]?\d{1,3}\]|\[[a-z]\]")
# A superscript the text kept as a bare number: glued to a lower-case letter or to closing punctuation after a word,
# followed by a space, a line break or the end. Not after a digit ("2:16", "2.5") and not after an abbreviation that
# takes a number ("p.12", "No.5").
_SUPER = re.compile(r"(?<=[a-z.,;:!?\"'”’)])(?<!\d[.,:;])(\d{1,3}(?:[,–-]\d{1,3})*)(?=\s|$)")
_NUMBERED_ABBREVIATION = re.compile(r"(?:^|[\s(])(?:p|pp|no|nos|vol|vols|ch|chap|v|vv|fig|figs|art|sec|para|ed|op|"
                                    r"nr|n|ps|ver|cf|tab|ex)\.$", re.IGNORECASE)


@dataclass
class Marker:
    start: int
    end: int
    numbers: tuple[int, ...]
    style: str                      # bracket | superscript | group
    raw: str = ""                   # as written
    note: "Note | None" = None      # the note it points at, when resolved (first number)
    notes: list = field(default_factory=list)   # one per number, when resolved
    why: str = ""                   # why it is left out, when not resolved
    check: str = ""                 # the check its list passed

    @property
    def label(self) -> str:
        return "[" + ",".join(str(n) for n in self.numbers) + "]" if self.numbers else self.raw


def _numbers(first: str, rest: str) -> tuple[int, ...]:
    """'4' and '–6' → (4, 5, 6); '4' and ', 5' → (4, 5). A range runs upward and stays short."""
    out = [int(first)]
    for sep, n in re.findall(r"([,–-])[ \t]*(\d{1,3})", rest):
        n = int(n)
        if sep in "–-" and out[-1] < n <= out[-1] + 20:
            out += list(range(out[-1] + 1, n + 1))
        else:
            out.append(n)
    return tuple(out)


def find_markers(text: str) -> list[Marker]:
    """Every bracketed, group and superscript marker in the text, in order (superscripts are candidates only)."""
    found: list[Marker] = []
    for m in _BRACKET.finditer(text):
        numbers = _numbers(m.group(1), m.group(2))
        if all(1 <= n <= MAX_NUMBER for n in numbers):
            found.append(Marker(m.start(), m.end(), numbers, "bracket", m.group(0)))
    for m in _GROUP.finditer(text):
        found.append(Marker(m.start(), m.end(), (), "group", m.group(0)))
    for m in _SUPER.finditer(text):
        before = text[max(0, m.start() - 8):m.start()]
        if _NUMBERED_ABBREVIATION.search(before):
            continue
        word = re.search(r"([A-Za-z)])[.,;:!?\"'”’)]{0,3}$", before)
        if not word:
            continue                         # punctuation that follows no word ("2018.”3", "— 4")
        first, *rest = re.split(r"([,–-])", m.group(1))
        numbers = _numbers(first, "".join(rest))
        if all(1 <= n <= MAX_NUMBER for n in numbers):
            found.append(Marker(m.start(), m.end(), numbers, "superscript", m.group(0)))
    found.sort(key=lambda mk: mk.start)
    return found


# --------------------------------------------------------------------------- note lists

_HEADING_WORDS = (r"notes?|end\s?notes?|foot\s?notes?|references?(?:\s+and\s+notes)?|notes\s+and\s+references|sources?|"
                  r"bibliography|works\s+cited|citations?|literature(?:\s+cited)?|references\s+cited")
_REFERENCE_WORDS = re.compile(r"references?|sources?|bibliography|works\s+cited|citations?|literature",
                              re.IGNORECASE)
_HEADING = re.compile(rf"^[ \t#*\-–—\d.]*(?:{_HEADING_WORDS})[ \t]*:?[ \t]*(?:\[edit\])?[ \t]*$", re.IGNORECASE)
_ANY_HEADING = re.compile(r"\[edit(?: source)?\][ \t]*$")
_ARROW = re.compile(r"^[ \t]*(?:[-*•][ \t]*)?[↑^][ \t]*")
# Wikipedia prints a note cited k times without the arrow, its back-links counting "1 2 … k" (and maybe a page)
_COUNTED = re.compile(r"^[ \t]*[-*•][ \t]*(1(?:[ \t]+\d{1,3})+)(?:[ \t]*:[ \t]*[\d–\-, ]+?)?[ \t]+(?=\S)")
_ARROW_BACK = re.compile(r"((?:\d{1,3}\.\d{1,3}[ \t]+)+)|((?:[a-z][ \t]+){2,})")
_NUMBERED = re.compile(r"^[ \t]*(?:\[(?P<b>\d{1,3})\]|(?P<n>\d{1,3})(?P<p>[.)]?))[ \t]+(?=\S)", re.MULTILINE)
_BULLET = re.compile(r"^[ \t]*[-*•][ \t]+(?=\S)")
_FINISHED = re.compile(r"(?:[.)\]”\"’']|\b\d{2,4}|/[^\s]*)\s*$")      # a note that reads as finished


@dataclass
class Note:
    number: int
    start: int                  # the note's words in the version text (after its number, bullet or back-links)
    end: int
    backlinks: int = 1          # how many places cite it, as printed ("3.0 3.1": 2)
    printed: int | None = None  # the number it prints, if any

    def text(self, text: str) -> str:
        return text[self.start:self.end]


@dataclass
class NoteList:
    style: str                  # arrow | numbered | bullet
    start: int                  # from its first note's line to its last note's end
    end: int
    notes: list[Note]
    heading: str = ""           # the heading over it, as written
    form: str = ""              # numbered lists: bracket, dot, paren, bare

    @property
    def references(self) -> bool:
        """Under a References (Sources, Bibliography…) heading: every note is a citation."""
        return bool(self.heading) and bool(_REFERENCE_WORDS.search(self.heading))


def _lines(text: str) -> list[tuple[int, int]]:
    """(start, end) of every line, the end before its line break."""
    out, at = [], 0
    for line in text.split("\n"):
        out.append((at, at + len(line)))
        at += len(line) + 1
    return out


def _is_heading(line: str) -> bool:
    return bool(_HEADING.match(line) or _ANY_HEADING.search(line))


def _heading_before(text: str, lines: list[tuple[int, int]], i: int, *, reach: int = 3) -> str:
    """The notes heading among the few non-blank lines before line i, if any ("" if none)."""
    seen = 0
    for j in range(i - 1, -1, -1):
        line = text[lines[j][0]:lines[j][1]].strip()
        if not line or line == "\f":
            continue
        if _HEADING.match(line):
            return re.sub(r"\[edit(?: source)?\]", "", line).strip(" #*:-")
        seen += 1
        if seen >= reach:
            break
    return ""


def _blank(line: str) -> bool:
    return not line.strip() or "\f" in line and not line.replace("\f", "").strip()


def _arrow_lists(text: str, lines: list[tuple[int, int]]) -> list[NoteList]:
    lists: list[NoteList] = []
    current: NoteList | None = None
    for i, (a, b) in enumerate(lines):
        line = text[a:b]
        m = _ARROW.match(line)
        counted = None if m else _COUNTED.match(line)
        if counted and counted.group(1).split() != [str(k) for k in range(1, len(counted.group(1).split()) + 1)]:
            counted = None
        if m or counted:
            if current is None:
                heading = ""
                for j in range(i - 1, max(-1, i - 5), -1):
                    prev = text[lines[j][0]:lines[j][1]].strip()
                    if prev and _is_heading(prev):
                        heading = re.sub(r"\[edit(?: source)?\]", "", prev).strip(" #*:-")
                        if heading:          # "References\n[edit]": the words are on the line above
                            break
                current = NoteList("arrow", a, b, [], heading)
                lists.append(current)
            backlinks, printed = 1, None
            if counted:
                current.notes.append(Note(len(current.notes) + 1, a + counted.end(), b,
                                          len(counted.group(1).split()), None))
                current.end = b
                continue
            start = a + m.end()
            back = _ARROW_BACK.match(text, start, b)
            if back and back.group(1):
                labels = back.group(1).split()
                majors = {lab.split(".")[0] for lab in labels}
                if len(majors) == 1:
                    printed, backlinks = int(majors.pop()), len(labels)
                    start = back.end()
            elif back and back.group(2):
                letters = back.group(2).split()
                if letters == [chr(ord("a") + k) for k in range(len(letters))]:
                    backlinks = len(letters)
                    start = back.end()
            current.notes.append(Note(len(current.notes) + 1, start, b, backlinks, printed))
            current.end = b
            continue
        if current is None:
            continue
        if _blank(line):
            continue
        if _is_heading(line.strip()):
            current = None
            continue
        # lines between two notes belong to the note before (a note with sub-items); any other line ends the list
        between = False
        for x, y in lines[i + 1:i + 1 + MAX_NOTE_LINES]:
            nxt = text[x:y]
            if _ARROW.match(nxt) or _COUNTED.match(nxt):
                between = True
                break
            if _is_heading(nxt.strip()):
                break
        if between and current.notes:
            current.notes[-1].end = b
            current.end = b
        else:
            current = None
    return [lst for lst in lists if lst.notes]


def _numbered_lists(text: str, lines: list[tuple[int, int]]) -> list[NoteList]:
    """Runs of lines numbered 1, 2, 3… of one form; bare and dotted runs only under a notes heading."""
    chains: list[tuple[str, list[tuple[int, int, int]]]] = []     # (form, [(number, line index, words start)])
    open_by_form: dict[str, list] = {}
    for i, (a, b) in enumerate(lines):
        m = _NUMBERED.match(text, a, b)
        if not m:
            continue
        if m.group("b"):
            form, n = "bracket", int(m.group("b"))
        else:
            form, n = {".": "dot", ")": "paren", "": "bare"}[m.group("p")], int(m.group("n"))
        chain = open_by_form.get(form)
        if n == 1:
            chain = [(n, i, m.end())]
            chains.append((form, chain))
            open_by_form[form] = chain
        elif chain and n == chain[-1][0] + 1:
            chain.append((n, i, m.end()))
    out: list[NoteList] = []
    for form, chain in chains:
        heading = _heading_before(text, lines, chain[0][1])
        if form != "bracket" and not heading:
            continue
        notes = []
        for k, (n, i, start) in enumerate(chain):
            last = k + 1 == len(chain)
            stop = min(len(text), start + MAX_NOTE_CHARS) if last else lines[chain[k + 1][1]][0]
            end = _note_end(text, lines, i, start, stop, last=last)
            notes.append(Note(n, start, end, printed=n))
        out.append(NoteList("numbered", lines[chain[0][1]][0], notes[-1].end, notes, heading, form))
    return out


def _note_end(text: str, lines: list[tuple[int, int]], i: int, start: int, stop: int, *, last: bool = False) -> int:
    """Where a note that starts on line i ends: before ``stop``, at a heading, or at a blank line or page break
    once what it says so far reads as finished. The last note of a list (nothing numbered after it to stop it)
    takes a further line only while it reads as unfinished, so the text after the list stays out of it."""
    end = lines[i][1]
    for a, b in lines[i + 1:]:
        if a >= stop:
            break
        line = text[a:b]
        finished = bool(_FINISHED.search(text[start:end]))
        if _blank(line) or "\f" in line:
            if finished:
                break
            continue
        if _is_heading(line.strip()) or _NUMBERED.match(line) or (last and finished):
            break
        end = b
    end = min(end, stop)
    while end > start and text[end - 1].isspace():
        end -= 1
    return end


def _bullet_lists(text: str, lines: list[tuple[int, int]]) -> list[NoteList]:
    """An ordered list the text lost the numbers of: bullet lines right under a notes heading (one sub-heading
    line may come between)."""
    out: list[NoteList] = []
    i = 0
    while i < len(lines):
        a, b = lines[i]
        line = text[a:b].strip()
        if not _HEADING.match(line):
            i += 1
            continue
        heading = re.sub(r"\[edit(?: source)?\]", "", line).strip(" #*:-")
        j, skipped = i + 1, 0
        while j < len(lines):
            s = text[lines[j][0]:lines[j][1]]
            if _blank(s):
                j += 1
                continue
            if _BULLET.match(s) or skipped:
                break
            skipped += 1
            j += 1
        notes: list[Note] = []
        while j < len(lines):
            x, y = lines[j]
            s = text[x:y]
            m = _BULLET.match(s)
            if m and not _ARROW.match(s) and not _COUNTED.match(s):
                notes.append(Note(len(notes) + 1, x + m.end(), y))
            elif not _blank(s):
                break
            j += 1
        if len(notes) >= 2:
            for note in notes:
                while note.end > note.start and text[note.end - 1].isspace():
                    note.end -= 1
            first = text.rfind("\n", 0, notes[0].start) + 1
            out.append(NoteList("bullet", first, notes[-1].end, notes, heading))
        i = max(i + 1, j)
    return out


def find_lists(text: str) -> list[NoteList]:
    """Every note list, in order. Where two overlap, a MediaWiki list wins over a numbered one, and a numbered one
    over a list of bullets (the same lines read twice)."""
    lines = _lines(text)
    kept: list[NoteList] = []
    for found in (_arrow_lists(text, lines), _numbered_lists(text, lines), _bullet_lists(text, lines)):
        kept += [lst for lst in found if not any(lst.start < k.end and k.start < lst.end for k in kept)]
    return sorted(kept, key=lambda lst: lst.start)


# --------------------------------------------------------------------------- resolving

def _inside(marker: Marker, lst: NoteList) -> bool:
    return lst.start <= marker.start < lst.end


def _check_arrow(lst: NoteList, markers: list[Marker]) -> tuple[bool, str]:
    numbers = [n for mk in markers if mk.style == "bracket" and not _inside(mk, lst) for n in mk.numbers]
    if not numbers:
        return False, "no markers"
    size, top, cited = len(lst.notes), max(numbers), len(set(numbers))
    wrong = [n.number for n in lst.notes if n.printed is not None and n.printed != n.number]
    checkpoints = sum(1 for n in lst.notes if n.printed is not None)
    if wrong:
        return False, f"printed numbers out of place at {wrong[:3]}"
    if top != size:
        return False, f"{size} notes, highest marker [{top}]"
    if cited < ARROW_COVERAGE * size:
        return False, f"only {cited} of {size} notes cited"
    uses = Counter(n for mk in markers if mk.style == "bracket" for n in mk.numbers)   # a note may cite another
    multi = [n for n in lst.notes if n.backlinks > 1]
    agree = sum(1 for n in multi if abs(uses[n.number] - n.backlinks) <= 1)    # one marker lost or repeated
    if multi and agree < ARROW_COVERAGE * len(multi):
        return False, f"notes cited several times: {agree} of {len(multi)} cited as often as their back-links say"
    return True, (f"MediaWiki list{' under ' + repr(lst.heading) if lst.heading else ''}: {size} notes = highest "
                  f"marker [{top}], {cited} cited, {checkpoints} printed numbers in place, {agree} of {len(multi)} "
                  f"notes cited several times cited as often as their back-links say (±1)")


def _chain(markers: list[Marker], style: str) -> tuple[list[Marker], str]:
    """The markers of one stretch that count up from 1, and '' or why the stretch is in doubt."""
    if style == "bracket":
        # each new number is the next one; a number already cited may come again
        chosen = [mk for mk in markers if mk.style == "bracket"]
        top = 0
        for mk in chosen:
            first = mk.numbers[0]
            if first > top + 1:
                return [], f"markers jump from [{top}] to [{first}]"
            top = max(top, *mk.numbers)
        ones = sum(1 for mk in chosen if 1 in mk.numbers)
        twos = sum(1 for mk in chosen if 2 in mk.numbers)
        if ones > 1 and twos > 1:
            return [], "the markers start again from 1 (notes of several chapters?)"
        return chosen, ""
    # superscripts: candidates that continue the count. A group may cite earlier notes again with a new one
    # ("2,8"); up to MAX_LOST superscripts in a row may be missing (an extraction that kept some as "Moberly 23");
    # a lone earlier number is not taken (a stray number, or a note
    # cited again: no way to tell).
    candidates = [mk for mk in markers if mk.style == "superscript"]
    chosen, top = [], 0
    for mk in candidates:
        new = [n for n in mk.numbers if n > top]
        if new and new[0] <= top + 1 + MAX_LOST and new == sorted(new):
            chosen.append(mk)
            top = new[-1]
        elif not new and chosen and mk.numbers == chosen[-1].numbers:
            chosen.append(mk)                   # the same note cited again right after
    if len(chosen) >= 2:   # a second count from 1 after the first one began: notes of several chapters
        again, want = 0, 1
        for mk in candidates:
            if mk.start > chosen[1].start and mk.numbers[0] == want:
                again, want = again + 1, want + 1
        if again >= 3:
            return [], "the markers start again from 1 (notes of several chapters?)"
    return chosen, ""


def _check_chain(lst: NoteList, chosen: list[Marker], style: str) -> tuple[bool, str]:
    if not chosen:
        return False, "no markers before it"
    numbers = [n for mk in chosen for n in mk.numbers]
    size, top, cited = len(lst.notes), max(numbers), len(set(numbers))
    if (style == "superscript" or lst.style == "bullet") and size < MIN_ORDER_ONLY_NOTES:
        return False, f"only {size} notes"
    if top != size:
        return False, f"{size} notes, highest marker {top}"
    if cited < CHAIN_COVERAGE * size:
        return False, f"only {cited} of {size} notes cited"
    kind = {"numbered": f"numbered list ({lst.form})", "bullet": "list numbered by order"}[lst.style]
    return True, (f"{kind}{' under ' + repr(lst.heading) if lst.heading else ''}: {size} notes = highest "
                  f"{'superscript' if style == 'superscript' else 'marker'} {top}, {cited} cited, counting up from 1")


def resolve(text: str) -> tuple[list[Marker], list[NoteList]]:
    """Every marker of one version's text, each with the note it points at or why it is left out."""
    markers = find_markers(text)
    lists = find_lists(text)
    for mk in markers:
        if mk.style == "group":
            mk.why = "group marker (another list)"
    brackets = [mk for mk in markers if mk.style == "bracket"]
    # MediaWiki lists: one list must match the markers
    arrows = [lst for lst in lists if lst.style == "arrow"]
    if arrows and brackets:
        checks = [(lst, *_check_arrow(lst, markers)) for lst in arrows]
        passed = [(lst, why) for lst, ok, why in checks if ok]
        if len(passed) == 1:
            lst, why = passed[0]
            for mk in brackets:
                if _inside(mk, lst):
                    continue
                notes = [lst.notes[n - 1] for n in mk.numbers if n <= len(lst.notes)]
                if len(notes) == len(mk.numbers):
                    mk.note, mk.notes, mk.check = notes[0], notes, why
                else:
                    mk.why = "beyond the list"
        else:
            why = ("several MediaWiki lists fit the markers" if passed else
                   "no MediaWiki list fits the markers (" + "; ".join(w for _, _, w in checks) + ")")
            for mk in brackets:
                if not any(_inside(mk, lst) for lst in arrows):
                    mk.why = mk.why or why
    # numbered and bullet lists: each serves the markers between the list before it and itself
    ordered = sorted(lists, key=lambda lst: lst.start)
    for k, lst in enumerate(ordered):
        if lst.style == "arrow":
            continue
        lo = ordered[k - 1].end if k else 0
        stretch = [mk for mk in markers if lo <= mk.start < lst.start and mk.note is None and mk.style != "group"
                   and not any(_inside(mk, other) for other in lists)]
        style = "bracket" if any(mk.style == "bracket" for mk in stretch) else "superscript"
        chosen, doubt = _chain(stretch, style)
        ok, why = (False, doubt) if doubt else _check_chain(lst, chosen, style)
        targets = chosen if ok else [mk for mk in stretch if mk.style == style]
        for mk in targets:
            if ok:
                notes = [lst.notes[n - 1] for n in mk.numbers if n <= len(lst.notes)]
                if len(notes) == len(mk.numbers):
                    mk.note, mk.notes, mk.check = notes[0], notes, why
                    continue
                mk.why = "beyond the list"
            else:
                mk.why = mk.why or f"the list after it does not fit ({why})"
    for mk in markers:
        if mk.note is None and not mk.why:
            if any(_inside(mk, lst) for lst in lists):
                mk.why = "inside a note list"
            elif mk.style == "superscript":
                mk.why = "a bare number, not counted as a marker"
            else:
                mk.why = "no note list fits it" if lists else "no note list in the text"
    return markers, lists


# --------------------------------------------------------------------------- what a note names

_URL = re.compile(r"(?:https?://|www\.)[^\s)\]>\"”]+", re.IGNORECASE)
_YEAR = re.compile(r"\b(?:1[5-9]\d\d|20\d\d)\b")
_CITATION_SIGN = re.compile(r"\bet\s+al\b|\bpp?\.\s*\d|\bvol\.\s*\d|\bisbn\b|\bdoi\b|\bno\.\s*\d|\([^()]*:[^()]*\)|"
                            r"\b(?-i:Press|Publish\w*|Journal|Review|Quarterly|Magazine|Newsletter|Times|Post|News)\b",
                            re.IGNORECASE)
_SCRIPTURE = re.compile(r"^(?:[1-3]\s?)?[A-Z][a-z]+\.?\s\d{1,3}:\d{1,3}\b")
_IBID = re.compile(r"^(?:ibid|ibidem|id|op\.?\s*cit|loc\.?\s*cit|idem)\b\.?(?:[\s,].{0,40})?$", re.IGNORECASE)
_QUOTED = re.compile(r"[“\"]([^”\"]{3,200}?)[,.;:]?[”\"]")


def clean(note: str) -> str:
    return re.sub(r"\s+", " ", note).strip().rstrip(" .;,")


def names_a_work(note: str, *, references: bool) -> tuple[bool, str]:
    """Whether a note names a work (and if not, why): Ibid. and empty notes never; under a References heading
    always; otherwise when it carries a citation sign (an address, a page, a publisher in brackets, et al., a
    capitalised Press, Journal, Times…), opens with a scripture reference, has a year (in a note over 40 words,
    among its last 12), or is short enough to be a title or link text (12 words)."""
    text = clean(note)
    if not re.search(r"[A-Za-z]{2}", re.sub(r"\[\d+\]", "", text)):
        return False, "names nothing (a number or a link mark)"
    if _IBID.match(text):
        return False, "Ibid. (the note before)"
    if references:
        return True, ""
    words = len(text.split())
    if _URL.search(text) or _CITATION_SIGN.search(text):
        return True, ""
    if _SCRIPTURE.match(text):                               # "John 3:1-3 King James Version (KJV) …"
        return True, ""
    tail = " ".join(text.split()[-CITATION_TAIL_WORDS:])
    if _YEAR.search(text if words <= LONG_NOTE_WORDS else tail):   # in a long note, a year only at its end (where
        return True, ""                                              # the source follows a quotation) counts
    if words <= SHORT_TITLE_WORDS:
        return True, ""
    return False, "an explanatory note (prose, no citation in it)"


def title_of(note: str) -> str | None:
    """The first quoted title of two words or more in a note, without its closing comma."""
    m = _QUOTED.search(note)
    if m and len(m.group(1).split()) >= 2:
        return m.group(1).strip(" ,.;:")
    return None


# --------------------------------------------------------------------------- statements

def version_text(conn: sqlite3.Connection, version_id: str) -> tuple[str, list[dict]]:
    """The whole text of one version (its passages are gap-free) and where each passage sits in it."""
    rows = conn.execute("SELECT id, text, language FROM passage WHERE version_id = ? ORDER BY sequence",
                        (version_id,)).fetchall()
    parts, spans, at = [], [], 0
    for r in rows:
        parts.append(r["text"])
        spans.append({"passage_id": r["id"], "start": at, "end": at + len(r["text"]), "language": r["language"]})
        at += len(r["text"])
    return "".join(parts), spans


def statements(conn: sqlite3.Connection, version_id: str) -> list[dict]:
    """The readers' standing statements on this version's passages: located usages of reading runs that name no
    entity or concept (a name mention is not a statement)."""
    return [dict(r) for r in conn.execute(
        """SELECT u.id, u.passage_id, u.char_start, u.char_end, u.quote, u.speaker, p.language FROM passage p
           CROSS JOIN usage u ON u.passage_id = p.id JOIN run r ON r.id = u.run_id
           WHERE p.version_id = ? AND r.role = 'reading' AND u.char_start IS NOT NULL
             AND +u.entity_id IS NULL AND +u.concept_id IS NULL
             AND u.review_state NOT IN ('rejected', 'superseded') ORDER BY p.sequence, u.char_start""",
        (version_id,))]


def markers_of_statement(text: str, start: int, end: int, markers: list[Marker]) -> list[Marker]:
    """The markers a quote holds, and the run of markers right after it (closing punctuation between at most)."""
    held = [mk for mk in markers if start <= mk.start and mk.end <= end]
    after = [mk for mk in markers if mk.start >= end]
    if after:
        first = after[0]
        gap = text[end:first.start]
        if len(gap) <= MAX_GAP and re.fullmatch(r"[.,;:!?\"'”’)\s]*", gap) and "\n" not in gap:
            run = [first]
            for mk in after[1:]:
                if mk.start - run[-1].end <= 1 and re.fullmatch(r"[,\s]?", text[run[-1].end:mk.start]):
                    run.append(mk)
                else:
                    break
            held += [mk for mk in run if mk not in held]
    return held


def _passage_at(spans: list[dict], at: int) -> dict:
    for s in spans:
        if s["start"] <= at < s["end"]:
            return s
    return spans[-1]


# --------------------------------------------------------------------------- recording

def earlier_records(conn: sqlite3.Connection, source_id: str) -> tuple[list[str], list[str]]:
    """The standing note usages and relations of earlier notes runs on this source."""
    runs = [r[0] for r in conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = ? AND outcome = 'succeeded'",
                                       (JOB,))]
    if not runs:
        return [], []
    marks = ",".join("?" for _ in runs)
    usages = [r[0] for r in conn.execute(
        f"""SELECT u.id FROM usage u JOIN passage p ON p.id = u.passage_id JOIN source_version v ON v.id = p.version_id
            JOIN source s ON s.id = v.source_id WHERE u.run_id IN ({marks}) AND COALESCE(s.merged_into, s.id) = ?
            AND u.review_state NOT IN ('rejected', 'superseded')""", (*runs, source_id))]
    relations: list[str] = []
    for usage_id in usages:
        relations += [r[0] for r in conn.execute(
            """SELECT r.id FROM relation r JOIN relation_usage ru ON ru.relation_id = r.id
               WHERE ru.usage_id = ? AND ru.role = 'evidence' AND r.review_state NOT IN ('rejected', 'superseded')""",
            (usage_id,))]
    return usages, list(dict.fromkeys(relations))


def find_in_source(conn: sqlite3.Connection, source_id: str, *, languages: tuple[str, ...] = ("en",)) -> dict:
    """What the pass finds in one source, changing nothing: per version, the statements with markers and the
    notes they resolve to. Returns {'counts': Counter, 'notes': [...], 'left_out': [...]}."""
    from . import read
    counts: Counter = Counter()
    found: list[dict] = []
    left_out: list[dict] = []
    units, _ = read.source_units(conn, source_id)
    for version_id in dict.fromkeys(u["version_id"] for u in units):
        stmts = [s for s in statements(conn, version_id) if not languages or s["language"] in languages]
        if not stmts:
            continue
        text, spans = version_text(conn, version_id)
        if not any(c in text for c in "[0123456789"):
            continue
        offset = {s["passage_id"]: s["start"] for s in spans}
        markers, lists = resolve(text)
        in_text = [mk for mk in markers if not any(_inside(mk, lst) for lst in lists)
                   and (mk.style != "superscript" or mk.note is not None)]
        counts["markers"] += len(in_text)
        counts["markers_resolved"] += sum(1 for mk in in_text if mk.note is not None)
        by_note: dict[tuple[int, int], dict] = {}
        for st in stmts:
            a = offset[st["passage_id"]] + st["char_start"]
            b = offset[st["passage_id"]] + st["char_end"]
            if any(lst.start <= a < lst.end for lst in lists):
                continue                                    # a reader quoting a note itself
            held = [mk for mk in markers_of_statement(text, a, b, markers)
                    if mk.style != "superscript" or mk.note is not None]
            if not held:
                continue
            counts["statements_with_markers"] += 1
            for mk in held:
                if mk.note is None:
                    counts["left_out_markers"] += 1
                    counts[f"left_out:{mk.why.split(' (')[0]}"] += 1
                    left_out.append({"source_id": source_id, "statement": st["id"], "marker": mk.label, "why": mk.why})
                    continue
                for note in mk.notes:
                    key = (note.start, note.end)
                    item = by_note.get(key)
                    if item is None:
                        note_text = note.text(text)
                        lst = next(lst for lst in lists if note in lst.notes)
                        works, why = names_a_work(note_text, references=lst.references)
                        item = by_note[key] = {
                            "source_id": source_id, "version_id": version_id, "number": note.number,
                            "note": clean(note_text), "start": note.start, "end": note.end, "list": lst.style,
                            "heading": lst.heading, "check": mk.check, "names_a_work": works, "why": why,
                            "title": title_of(note_text), "urls": _URL.findall(note_text),
                            "markers": [], "statements": [], "quotes": []}
                    if mk.label not in item["markers"]:
                        item["markers"].append(mk.label)
                    if st["id"] not in item["statements"]:
                        item["statements"].append(st["id"])
                        item["quotes"].append(st["quote"])
        for item in by_note.values():
            p = _passage_at(spans, item["start"])
            item["passage_id"], item["passage_start"] = p["passage_id"], p["start"]
            item["language"] = p["language"]
            item["split"] = item["end"] > p["end"]          # the note runs on into the next passage
            if item["names_a_work"]:
                counts["notes"] += 1
                counts[f"list:{item['list']}"] += 1
                found.append(item)
            else:
                counts["notes_naming_no_work"] += 1
                counts[f"no_work:{item['why']}"] += 1
                left_out.append({"source_id": source_id, "statement": item["statements"][0],
                                 "marker": ",".join(item["markers"]), "why": item["why"], "note": item["note"][:200]})
    return {"counts": counts, "notes": found, "left_out": left_out}


def _registry_entity(names, item: dict) -> str | None:
    from .credits import _registry_entity as by_label
    for label in (item["title"], item["note"]):
        if label:
            entity_id = by_label(names, label)
            if entity_id:
                return entity_id
    return None


def note_source(conn: sqlite3.Connection, source_id: str, *, run_id: str, names,
                languages: tuple[str, ...] = ("en",)) -> tuple[Counter, list[dict], list[dict]]:
    """Find and record the notes this source's statements point at (caller commits)."""
    from .credits import _document_label, _ruled_by_people
    from .definitions import speaker_of
    counts: Counter = Counter()
    now = utc_now()
    old_usages, old_relations = earlier_records(conn, source_id)
    for table, ids in (("relation", old_relations), ("usage", old_usages)):
        for record_id in ids:
            if _ruled_by_people(conn, table, record_id):
                counts["kept_ruled"] += 1
                continue
            conn.execute(f"UPDATE {table} SET review_state = 'superseded' WHERE id = ?", (record_id,))
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="supersede",
                            target_table=table, target_id=record_id, reason=f"[{RULE}] Found again by {run_id}.",
                            previous_state={"review_state": "proposed"}, new_state={"review_state": "superseded"})
            counts[f"superseded_{table}s"] += 1
    result = find_in_source(conn, source_id, languages=languages)
    counts += result["counts"]
    speaker = speaker_of(conn, source_id)
    document = _document_label(conn, source_id)
    for item in result["notes"]:
        passage = conn.execute("SELECT text FROM passage WHERE id = ?", (item["passage_id"],)).fetchone()[0]
        start = item["start"] - item["passage_start"]
        end = min(item["end"] - item["passage_start"], len(passage))
        while end > start and passage[end - 1].isspace():
            end -= 1
        quote = passage[start:end]
        usage_id = f"use_{uuid.uuid4().hex[:20]}"
        conn.execute(
            "INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker, attribution_mode,"
            " stance, language, found_by, run_id, created_at, evidence_state, review_state)"
            " VALUES (?,?,?,?,?,?,?, 'editorial_narration', 'not_applicable', ?, 'exact_match', ?, ?, 'located',"
            " 'proposed')",
            (usage_id, item["passage_id"], start, end, quote, sha256_text(quote), speaker, item["language"], run_id,
             now))
        markers = ", ".join(item["markers"])
        where = f"note {item['number']} of the {'list under ' + repr(item['heading']) if item['heading'] else 'list'}"
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
                        target_table="usage", target_id=usage_id, quote=quote,
                        reason=f"[{RULE}] The note marker {markers} after a reader's statement points at {where}: "
                               f"{item['check']}. Found by software (marker and list shapes), located in the passage"
                               + (" (the note runs on into the next passage; quoted up to the passage's end)."
                                  if item["split"] else "."),
                        new_state={"rule": RULE, "note": item["number"], "markers": item["markers"],
                                   "list": item["list"], "heading": item["heading"], "check": item["check"],
                                   "statements": item["statements"], "split": item["split"]})
        entity_id = _registry_entity(names, item)
        relation_id = f"rel_{uuid.uuid4().hex[:20]}"
        conn.execute(
            "INSERT INTO relation(id, subject_label, type, object_entity_id, object_label, attribution,"
            " attributed_source_id, layer, resolution_status, created_at, evidence_state, review_state)"
            " VALUES (?,?, 'cites', ?,?,?,?, 'asserted', ?, ?, 'located', 'proposed')",
            (relation_id, document, entity_id, item["note"], speaker, source_id,
             "object_resolved" if entity_id else "unresolved", now))
        conn.execute("INSERT INTO relation_usage(relation_id, usage_id, role) VALUES (?, ?, 'evidence')",
                     (relation_id, usage_id))
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
                        target_table="relation", target_id=relation_id, quote=quote,
                        reason=f"[{RULE}] {document!r} cites the work its {where} names; "
                               f"{len(item['statements'])} reader statement(s) carry the marker {markers}"
                               + (f"; registry entity {entity_id} (exact label or variant)." if entity_id
                                  else "; not in the registry (a candidate, not added)."),
                        new_state={"rule": RULE, "note": item["number"], "markers": item["markers"],
                                   "statements": item["statements"], "title": item["title"], "urls": item["urls"],
                                   "object_entity_id": entity_id})
        counts["relations"] += 1
        counts["registry" if entity_id else "candidates"] += 1
        item.update(usage_id=usage_id, relation_id=relation_id, entity_id=entity_id, quote=quote)
    return counts, result["notes"], result["left_out"]


def run(conn: sqlite3.Connection, source_ids: list[str], *, languages: tuple[str, ...] = ("en",)) -> dict:
    """Resolve the note markers of these sources' statements in one run (commits)."""
    from .definitions import Names
    conn.row_factory = sqlite3.Row
    run_id = f"run_{uuid.uuid4().hex}"
    names = Names(conn)
    totals: Counter = Counter()
    found: list[dict] = []
    left_out: list[dict] = []
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'matching', ?, ?)",
                     (run_id, canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids),
                                              "languages": list(languages)}), utc_now()))
        for sid in source_ids:
            counts, items, missed = note_source(conn, sid, run_id=run_id, names=names, languages=languages)
            totals += counts
            totals["sources_with_notes"] += bool(items)
            found += items
            left_out += missed
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                     (utc_now(), canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids),
                                                 "languages": list(languages), "counts": dict(totals)}), run_id))
    return {"run_id": run_id, "sources": len(source_ids), "counts": dict(sorted(totals.items())), "found": found,
            "left_out": left_out}


def undo(conn: sqlite3.Connection, run_id: str, *, reason: str, actor_id: str = "sergio") -> int:
    """Reject every standing record a notes run proposed (an 'undo' decision each); returns how many."""
    from .credits import _ruled_by_people
    conn.row_factory = sqlite3.Row
    undone = 0
    with conn:
        for d in conn.execute("""SELECT * FROM decision WHERE run_id = ? AND action = 'propose' AND actor_id = ?
                                 ORDER BY seq DESC""", (run_id, ACTOR_ID)).fetchall():
            table, record_id = d["target_table"], d["target_id"]
            state = conn.execute(f"SELECT review_state FROM {table} WHERE id = ?", (record_id,)).fetchone()[0]
            if state in ("rejected", "superseded") or _ruled_by_people(conn, table, record_id):
                continue
            conn.execute(f"UPDATE {table} SET review_state = 'rejected' WHERE id = ?", (record_id,))
            record_decision(conn, actor_kind="researcher", actor_id=actor_id, action="undo", target_table=table,
                            target_id=record_id, reason=reason, reverts_decision_id=d["id"],
                            previous_state={"review_state": state}, new_state={"review_state": "rejected"})
            undone += 1
    return undone


# --------------------------------------------------------------------------- report

def report_markdown(conn: sqlite3.Connection, result: dict) -> str:
    found, counts = result["found"], result["counts"]
    titles = dict(conn.execute("SELECT id, COALESCE(title, url) FROM source").fetchall())
    lines = [f"# Note markers ({RULE})", "",
             f"Run `{result['run_id']}` over {result['sources']} sources: {counts.get('statements_with_markers', 0)} "
             f"reader statements carry a note marker; {counts.get('notes', 0)} notes recorded in "
             f"{counts.get('sources_with_notes', 0)} sources ({counts.get('registry', 0)} works in the registry, "
             f"{counts.get('candidates', 0)} candidates); {counts.get('left_out_markers', 0)} markers left out, "
             f"{counts.get('notes_naming_no_work', 0)} notes naming no work.",
             "", "Each note is a usage (its words located in the text, attributed to the source) and a relation "
             "`<source> cites <the work the note names>`; the statements that carry the marker are named in its "
             "decisions. Works not "
             "in the registry are candidates for Sérgio, never added. Undo the run: `python -m archive notes --undo "
             "RUN_ID --reason …`.", "", "| Count | n |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(counts.items())]
    lines += ["", "## Notes recorded", ""]
    for item in found:
        quote = re.sub(r"\s+", " ", item["quotes"][0])[:160].replace("|", "/")
        lines.append(f"- **{titles.get(item['source_id'], item['source_id'])}** (`{item['source_id']}`): "
                     f"“…{quote}” {', '.join(item['markers'])} → note {item['number']}: “{item['note'][:220]}”"
                     + (f" ({item['entity_id']})" if item.get("entity_id") else ""))
    reasons = Counter(x["why"].split(" (")[0] for x in result["left_out"])
    if reasons:
        lines += ["", "## Left out", "", "| Why | Markers |", "|---|---:|"]
        lines += [f"| {why} | {n} |" for why, n in reasons.most_common()]
    return "\n".join(lines) + "\n"


def write_report(conn: sqlite3.Connection, result: dict, folder: Path) -> Path:
    import time
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = folder / f"notes-{stamp}.md"
    path.write_text(report_markdown(conn, result), encoding="utf-8")
    (folder / f"notes-{stamp}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return path
