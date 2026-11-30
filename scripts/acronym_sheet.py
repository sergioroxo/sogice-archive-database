"""Sérgio's acronym sheet (D34, docs/ACRONYMS.md): what the acronym check found, as items he answers once.

  .venv/bin/python scripts/acronym_sheet.py            # draw the next sheet from the archive as it is now
  .venv/bin/python scripts/acronym_sheet.py --apply 1  # his answers on sheet 1 -> dated seed files in seeds/
  .venv/bin/python scripts/acronym_sheet.py --pre-answer 1 --rulings R.json   # Claude's rulings, shown first

Four parts, each answered once per item, never per match:
  A. another wording of a record ("Sexual orientation conversion effort" for SOCE): yes / held / no;
  B. a full form that means something else (the Norwegian "skadelig seksuell atferd (SSA)"): same / other;
  C. a longer name around an organisation acronym (ILGA Portugal, ILGA World): branch / same / of <record> /
     neither;
  D. a pair neither the lexicon nor the registry has (ADF, PATH): organisation / term / no.

Nothing changes in the archive until ``--apply``, which writes his yes answers into
``seeds/lexicon_additions_<date>_acronyms.json`` and ``seeds/registry_additions_<date>.json`` (never over a
file that exists). Loading them (``archive seed``) and matching again (``archive match``, which runs the
check) lifts the holds they explain and finds the new names.

Recurring: each sheet is drawn from the archive as it is then. An item answered before is not asked again;
one he declined (no, other, neither) comes back only when it is in clearly more sources than then (two more,
and half as many again), with his earlier answer shown.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from archive import acronyms, db, paths  # noqa: E402
from archive.definitions import _cell, _full_key  # noqa: E402
from archive.seeds import is_acronym, normalize_label, slug  # noqa: E402

ANSWERS = {"A": ("yes", "held", "no"), "B": ("same", "other"), "C": ("branch", "same", "of", "neither"),
           "D": ("organisation", "organization", "publication", "term", "no")}
DECLINED = {"no", "other", "neither"}
REGISTRY_KINDS = ("alt", "misspelling", "former_name", "translation", "abbreviation")
LIMIT_D = 40
PER_SHEET = {"A": 25, "B": 25, "C": 15, "D": 20}   # the most widespread first; the rest wait for a later sheet


def _language(conn: sqlite3.Connection, evidence_id: str | None) -> str:
    row = conn.execute("SELECT p.language FROM abbreviation a JOIN passage p ON p.id = a.passage_id WHERE a.id = ?",
                       (evidence_id,)).fetchone() if evidence_id else None
    return (row[0] if row and row[0] else "en")


def _record_name(labels: dict, target: str) -> str:
    """The record's full wording when it has one ("Same-Sex Attraction" for term:ssa), else its name."""
    names = labels.get(target, [target])
    return next((n for n in names if not is_acronym(n)), names[0])


_KEY_NAME = re.compile(r"acronyms-sheet-(\d+)\.json")


def sheet_keys(folder: Path) -> list[Path]:
    """The sheets' keys (acronyms-sheet-NN.json) in sheet order; Claude's rulings kept beside them
    (acronyms-sheet-NN-claude.json) are not keys."""
    keys = [p for p in (folder / "keys").glob("acronyms-sheet-*.json") if _KEY_NAME.fullmatch(p.name)]
    return sorted(keys, key=lambda p: int(_KEY_NAME.fullmatch(p.name).group(1)))


def earlier(folder: Path) -> dict:
    """memory key -> {sheet, date, answer, sources}: every item answered on an earlier sheet."""
    out = {}
    for key_path in sheet_keys(folder):
        key = json.loads(key_path.read_text(encoding="utf-8"))
        sheet = folder / "researcher" / key["file"]
        if not sheet.exists():
            continue
        answers = read_answers(sheet.read_text(encoding="utf-8"))
        for item in key["items"]:
            a = answers.get(item["n"], {})
            if a.get("answer"):
                out[item["memory"]] = {"sheet": key["sheet"], "date": key["date"], "answer": a["answer"],
                                       "sources": item["sources"]}
    return out


def _again(before: dict | None, sources: int) -> bool:
    """Ask again? Never if answered; if declined, only when in clearly more sources than then."""
    if not before:
        return True
    return before["answer"] in DECLINED and sources >= before["sources"] + 2 and sources >= 1.5 * before["sources"]


def draw(conn: sqlite3.Connection, memory: dict) -> list[dict]:
    """The items of the next sheet, in parts A to D."""
    matches, verdicts = acronyms.assess(conn)
    labels = acronyms.wordings(conn)
    variants, other, _ = acronyms.wording_groups(matches, verdicts)
    items = []

    def add(part: str, memory_key: str, sources: int, **fields) -> None:
        if _again(memory.get(memory_key), sources):
            items.append({"part": part, "memory": memory_key, "sources": sources, "before": memory.get(memory_key),
                          **fields})

    for (quote, target, folded), g in sorted(variants.items(), key=lambda i: (i[0][0], -len(i[1]["sources"]))):
        if re.search(r"\w- \w", g["full"]):              # a word broken across lines in a PDF
            continue
        add("A", f"A|{target}|{folded}", len(g["sources"]), acronym=quote, target=target, label=g["full"],
            matches=g["matches"], example=g["quote"], source=g["source"], record=_record_name(labels, target),
            language=_language(conn, g.get("evidence_id")))
    for (quote, target, folded), g in sorted(other.items(), key=lambda i: -len(i[1]["sources"])):
        add("B", f"B|{target}|{folded}", len(g["sources"]), acronym=quote, target=target, label=g["full"],
            matches=g["matches"], example=g["quote"], source=g["source"], record=_record_name(labels, target),
            language=_language(conn, g.get("evidence_id")))
    for (quote, target, word), g in sorted(acronyms.longer_names(conn, matches, labels).items(),
                                           key=lambda i: (-len(i[1]["sources"]), i[0])):
        if len(g["sources"]) >= 2:
            name = f"{quote} {word}"
            add("C", f"C|{normalize_label(name)}", len(g["sources"]), acronym=quote, target=target, label=name,
                matches=g["matches"], source=g["source"], record=_record_name(labels, target))
    pairs = sorted(((k, g) for k, g in acronyms.candidate_pairs(conn, labels).items() if len(g["sources"]) >= 3),
                   key=lambda i: (-len(i[1]["sources"]), i[0]))
    for key, g in pairs[:LIMIT_D]:
        full = g["fulls"].most_common(1)[0][0]
        add("D", f"D|{key}", len(g["sources"]), acronym=g["short"], label=full,
            fulls=[f for f, _ in g["fulls"].most_common(3)], example=g["example"][0], source=g["example"][1])
    kept, waiting = [], {}
    for part in "ABCD":
        group = sorted((i for i in items if i["part"] == part), key=lambda i: -i["sources"])
        kept += group[:PER_SHEET[part]]
        waiting[part] = len(group) - len(group[:PER_SHEET[part]])
    for n, item in enumerate(kept, 1):
        item["n"] = n
    draw.waiting = waiting
    return kept


INTRO = {
    "A": ("A. Another wording of a record",
          "The source spells the acronym in other words than the record's. **yes**: a wording of the record (it is "
          "added, and matched from then on); **held**: maybe, keep it for verification (lexicon only: stored, not "
          "matched); **no**. For a registry name you may add its kind after yes: misspelling, former_name or "
          "translation (otherwise alt)."),
    "B": ("B. Spelled out as something else",
          "The source gives the acronym another meaning, and its matches are held. **same**: it is a wording of "
          "the record after all (added; the holds lift); **other**: another meaning (the holds stay)."),
    "C": ("C. Longer names around an organisation acronym",
          "**branch**: a separate organisation (added to the registry under the name below; edit it if needed); "
          "**same**: another name of the record's organisation; **of** followed by a record id: a name of that "
          "record (for example `of organization:ilga-europe`); **neither**: the organisation's own product or "
          "event (nothing is added). Several names: separate them with ` / `, the current one first."),
    "D": ("D. Pairs neither the lexicon nor the registry has",
          "Spelled out in three sources or more. **organisation** (or **publication**): added to the registry "
          "under the name below, with the short form; **term**: added to the lexicon as a new term, with the short "
          "form as a wording; after term, **reference** marks a term outside the change-effort vocabulary (an "
          "identity or clinical word, like LGBTQ+), and a term id links it (`term reference term:intersex`); "
          "**no**: not for the archive (it comes back only if it spreads). Several names: separate them with "
          "` / `, the current one first."),
}
CONFIDENCE = ("high", "medium", "low")
PRE_ANSWERED = (
    "**Pre-answered by {by} on {on}.** Each item has Claude's ruling, how sure it is, and why. Where it is sure "
    "enough (high or medium), the Answer line is filled in: change any answer you disagree with, or empty it to "
    "skip the item. Where it is not (low), the Answer line is empty and the ruling says which way it leans: those "
    "are yours to answer. When you say the sheet is done, every answer on it is applied as yours, and the seed "
    "files record which answers were Claude's, which you kept and which you changed.")
CHOICES = {"A": "yes / held / no", "B": "same / other", "C": "branch / same / of <record> / neither",
           "D": "organisation / publication / term / no"}


def render(conn: sqlite3.Connection, items: list[dict], sheet: int, date: str, report: str | None,
           waiting: dict | None = None) -> str:
    waiting = waiting or {}
    titles = {r[0]: r[1] or "" for r in conn.execute("SELECT id, title FROM source")}
    lines = [f"# Acronyms to rule on: sheet {sheet} ({date})", "",
             "From the archive's acronym check (rule acronyms/v1, docs/ACRONYMS.md"
             + (f"; report `{report}`" if report else "") + "). Each item is one pair or name, whatever the number "
             "of matches behind it. Answer on its Answer line; leave it empty to skip it for now. Nothing changes in "
             "the archive until you say the sheet is done: then your yes answers go into dated seed files, and the "
             "next match and check use them.", ""]
    for part in "ABCD":
        group = [i for i in items if i["part"] == part]
        title, how = INTRO[part]
        lines += [f"# {title} ({len(group)})", "", how, ""]
        if waiting.get(part):
            lines += [f"{waiting[part]} more, in fewer sources, wait for a later sheet.", ""]
        for i in group:
            head = f"## {i['n']} · {i['acronym']}"
            if i.get("target"):
                head += f" → {i['record']} (`{i['target']}`)"
            lines += [head, ""]
            if part == "D":
                lines.append(f"- Spelled out as: {' / '.join(_cell(f, 100) for f in i['fulls'])}")
            elif part != "C":
                lines.append(f"- Spelled: “{_cell(i['label'], 140)}”")
            lines.append(f"- In {i['sources']} sources" + (f", {i['matches']} matches" if i.get("matches") else "") + ".")
            if i.get("example"):
                lines.append(f"- Example: “{_cell(i['example'], 200)}” ({_cell(titles.get(i['source']), 70) or 'no title'}, "
                             f"`{i['source']}`)")
            elif i.get("source"):
                lines.append(f"- First source: {_cell(titles.get(i['source']), 70)} (`{i['source']}`)")
            if i.get("before"):
                b = i["before"]
                lines.append(f"- You answered **{b['answer']}** on sheet {b['sheet']} ({b['date']}), when it was in "
                             f"{b['sources']} sources.")
            if part in ("C", "D"):
                lines.append(f"- Name (edit if needed): {i['label']}")
            lines += [f"- Answer ({CHOICES[part]}): ", "- Note: ", ""]
        if not group:
            lines += ["None.", ""]
    return "\n".join(lines)


def read_answers(text: str) -> dict:
    """{item number: {answer, extra, name, note}} from a filled-in sheet."""
    out = {}
    for block in re.split(r"\n(?=## \d+ · )", text)[1:]:
        n = int(re.match(r"## (\d+)", block).group(1))
        said = (re.search(r"^- Answer[^:]*:(.*)$", block, re.M) or [None, ""])[1].strip()
        name = (re.search(r"^- Name \(edit if needed\):(.*)$", block, re.M) or [None, ""])[1].strip()
        note = (re.search(r"^- Note:(.*)$", block, re.M) or [None, ""])[1].strip()
        words = said.split()
        answer = words[0].lower().strip(".,;") if words else None
        out[n] = {"answer": answer, "extra": " ".join(words[1:]).strip(), "name": name, "note": note}
    return out


def pre_answer(folder: Path, sheet: int, rulings_path: Path) -> int:
    """Claude's rulings on a drawn sheet, before Sérgio answers it.

    Each ruling is shown on its item with its confidence and reason. A sure one (high, medium) fills the Answer
    line (and the Name line, if it gives one); a low one leaves the Answer empty and says which way it leans.
    The rulings are kept in the sheet's key, so that ``--apply`` records which answers were Claude's and whether
    he kept them. A sheet that has answers already, or was applied, is left alone.

    rulings_path: {"by": "...", "on": "YYYY-MM-DD", "rulings": [{"n", "answer", "confidence", "reason", "name"?}]}
    """
    key_path = folder / "keys" / f"acronyms-sheet-{sheet:02d}.json"
    key = json.loads(key_path.read_text(encoding="utf-8"))
    sheet_path = folder / "researcher" / key["file"]
    text = sheet_path.read_text(encoding="utf-8")
    if key.get("applied") or any(a.get("answer") for a in read_answers(text).values()):
        print("Not pre-answered: the sheet has answers already, or was applied", file=sys.stderr)
        return 2
    data = json.loads(rulings_path.read_text(encoding="utf-8"))
    items = {i["n"]: i for i in key["items"]}
    rulings, problems = {}, []
    for r in data["rulings"]:
        item, words = items.get(r.get("n")), (r.get("answer") or "").split()
        if not item:
            problems.append(f"ruling {r.get('n')}: no such item")
        elif not words or words[0] not in ANSWERS[item["part"]]:
            problems.append(f"item {r['n']}: '{r.get('answer')}' is not one of {', '.join(ANSWERS[item['part']])}")
        elif r.get("confidence") not in CONFIDENCE or not r.get("reason"):
            problems.append(f"item {r['n']}: a ruling needs a confidence ({', '.join(CONFIDENCE)}) and a reason")
        else:
            rulings[r["n"]] = r
    if problems:
        print("Not pre-answered:\n- " + "\n- ".join(problems), file=sys.stderr)
        return 2
    blocks = re.split(r"\n(?=## \d+ · )", text)
    head = blocks[0].replace("\n\n# A. ", "\n\n" + PRE_ANSWERED.format(by=data["by"], on=data["on"]) + "\n\n# A. ", 1)
    out = [head]
    for block in blocks[1:]:
        r = rulings.get(int(re.match(r"## (\d+)", block).group(1)))
        if r:
            sure = r["confidence"] != "low"
            said = r["answer"] if sure else ""
            lean = "" if sure else f"leaning **{r['answer']}**" + (f" ({r['name']})" if r.get("name") else "") + ". "
            line = f"- Claude ({r['confidence']}): {lean}{r['reason']}"
            block = re.sub(r"^(- Answer \([^)]*\):) ?$", lambda m: f"{line}\n{m.group(1)} {said}", block, count=1,
                           flags=re.M)
            if sure and r.get("name"):
                block = re.sub(r"^- Name \(edit if needed\):.*$", lambda m: f"- Name (edit if needed): {r['name']}",
                               block, count=1, flags=re.M)
        out.append(block)
    sheet_path.write_text("\n".join(out), encoding="utf-8")
    for n, r in rulings.items():
        items[n]["claude"] = {"answer": r["answer"], "name": r.get("name"), "confidence": r["confidence"],
                              "reason": r["reason"], "by": data["by"], "on": data["on"]}
    key["pre_answered"] = {"by": data["by"], "on": data["on"], "rulings": str(rulings_path)}
    key_path.write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {c: sum(1 for r in rulings.values() if r["confidence"] == c) for c in CONFIDENCE}
    print(json.dumps({"pre-answered": len(rulings), "filled in": counts["high"] + counts["medium"],
                      "left open": counts["low"], **counts}))
    return 0


def _claude(item: dict, a: dict) -> dict | None:
    """Claude's ruling on the item, and whether his answer is the same (answer, kind or record, and name)."""
    c = item.get("claude")
    if not c:
        return None
    words = c["answer"].lower().split()
    same = (a.get("answer") or "") == words[0]
    if item["part"] != "D":                              # a registry kind or record counts
        same = same and (a.get("extra") or "").lower() == " ".join(words[1:])
    elif c["confidence"] != "low":   # D: 'reference' decides whether a term counts for the gate, so it counts where
        same = same and (("reference" in (a.get("extra") or "").lower().split())   # Claude filled it in; linked
                         == ("reference" in words[1:]))                              # term ids do not
    if item["part"] in ("C", "D") and c["confidence"] != "low":   # a name counts only where Claude filled it in
        same = same and a.get("name", "") == (c.get("name") or item["label"])
    return {"answer": c["answer"] + (f" ({c['name']})" if c.get("name") else ""), "confidence": c["confidence"],
            "filled_in": c["confidence"] != "low", "same": same}


def seeds_from(conn: sqlite3.Connection, key: dict, answers: dict) -> tuple[dict, dict, list[str]]:
    """(lexicon additions, registry additions, problems) from his answers."""
    lexicon = {"concepts": [], "variants": [], "held": []}
    registry = {"entities": [], "variants": []}
    problems = []
    for item in key["items"]:
        a = answers.get(item["n"], {})
        answer, part = a.get("answer"), item["part"]
        if not answer:
            continue
        if answer not in ANSWERS[part]:
            problems.append(f"item {item['n']}: '{answer}' is not one of {', '.join(ANSWERS[part])}")
            continue
        base = {"decision": "D34", "sources": item["sources"]}
        if a.get("note"):
            base["note"] = a["note"]
        if _claude(item, a):
            base["claude"] = _claude(item, a)
        target, label = item.get("target"), item["label"]
        names = [n.strip() for n in (a.get("name") or label).split(" / ") if n.strip()]
        name = names[0]
        is_concept = bool(target) and bool(conn.execute("SELECT 1 FROM concept WHERE id = ?", (target,)).fetchone())
        if (part == "A" and answer in ("yes", "held")) or (part == "B" and answer == "same"):
            if is_concept:
                entry = {"concept": target, "label": label, "language": item.get("language", "en"), **base}
                lexicon["held" if answer == "held" else "variants"].append(entry)
            elif answer == "held":
                problems.append(f"item {item['n']}: held is for lexicon wordings; a registry name is yes or no")
            else:
                kind = a.get("extra") or "alt"
                if kind not in REGISTRY_KINDS:
                    problems.append(f"item {item['n']}: kind '{kind}' is not one of {', '.join(REGISTRY_KINDS)}")
                    continue
                registry["variants"].append({"entity": target, "label": label, "kind": kind, **base})
        elif part == "C" and answer == "branch":
            registry["entities"].append({"kind": "organization", "labels": names, **base,
                                         "note": f"named with {item['acronym']} beside {target}"
                                                 + (f"; {a['note']}" if a.get("note") else "")})
        elif part == "C" and answer in ("same", "of"):
            entity = target if answer == "same" else a.get("extra", "").strip()
            if not entity or not conn.execute("SELECT 1 FROM entity WHERE id = ?", (entity,)).fetchone():
                problems.append(f"item {item['n']}: no registry record '{entity}'")
                continue
            registry["variants"] += [{"entity": entity, "label": n, "kind": "alt", **base} for n in names]
        elif part == "D" and answer in ("organisation", "organization", "publication"):
            registry["entities"].append({"kind": "publication" if answer == "publication" else "organization",
                                         "labels": names + [item["acronym"]] * (item["acronym"] not in names), **base})
        elif part == "D" and answer == "term":
            concept = f"term:{slug(name)}"
            if conn.execute("SELECT 1 FROM concept WHERE id = ?", (concept,)).fetchone():
                problems.append(f"item {item['n']}: {concept} exists already; answer A-style on its wording instead")
                continue
            extra = (a.get("extra") or "").split()
            related = [w for w in extra if ":" in w]
            unknown = [w for w in extra if w not in related and w != "reference"]
            missing = [r for r in related if not conn.execute("SELECT 1 FROM concept WHERE id = ?", (r,)).fetchone()]
            if unknown or missing:
                problems.append(f"item {item['n']}: after term, only 'reference' and term ids "
                                f"({', '.join(unknown + missing)})")
                continue
            entry = {"id": concept, "pref_label": name, "labels": names[1:] + [item["acronym"]], "language": "en"}
            if "reference" in extra:
                entry["notation"] = "reference"
            if related:
                entry["related"] = related
            lexicon["concepts"].append({**entry, **base})
    return lexicon, registry, problems


def _free(path: Path) -> Path:
    n = 2
    while path.exists():
        path = path.with_name(f"{path.stem.rsplit('_v', 1)[0]}_v{n}{path.suffix}")
        n += 1
    return path


def apply(conn: sqlite3.Connection, folder: Path, sheet: int, seeds: Path) -> int:
    key = json.loads((folder / "keys" / f"acronyms-sheet-{sheet:02d}.json").read_text(encoding="utf-8"))
    sheet_path = folder / "researcher" / key["file"]
    answers = read_answers(sheet_path.read_text(encoding="utf-8"))
    lexicon, registry, problems = seeds_from(conn, key, answers)
    if problems:
        print("Not applied; fix these answers first:\n- " + "\n- ".join(problems), file=sys.stderr)
        return 2
    today = time.strftime("%Y-%m-%d")
    meta = {"decided_by": "Sérgio Galvão Roxo (researcher)", "decided_on": today, "review_state": "confirmed",
            "evidence": (f"D34: acronym sheet {sheet} ({sheet_path.name}, drawn {key['date']}), answered by Sérgio; "
                         f"from the acronym check (rule acronyms/v1, docs/ACRONYMS.md){', report ' + key['report'] if key.get('report') else ''}. "
                         "Each wording is a full form the sources give the acronym; 'sources' counts them.")}
    if key.get("pre_answered"):
        pre = key["pre_answered"]
        meta["evidence"] += (f" Pre-answered by {pre['by']} on {pre['on']}; 'claude' on an entry gives Claude's ruling "
                             "and whether Sérgio's answer is the same.")
    written = []
    if any(lexicon.values()):
        path = _free(seeds / f"lexicon_additions_{today}_acronyms.json")
        path.write_text(json.dumps({"schema_version": "lexicon-additions-v1", **meta,
                                    **{k: v for k, v in lexicon.items() if v}}, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        written.append(path)
    if any(registry.values()):
        path = _free(seeds / f"registry_additions_{today}.json")
        path.write_text(json.dumps({"schema_version": "registry-additions-v1", **meta,
                                    **{k: v for k, v in registry.items() if v}}, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        written.append(path)
    key["applied"] = today
    (folder / "keys" / f"acronyms-sheet-{sheet:02d}.json").write_text(json.dumps(key, ensure_ascii=False, indent=1),
                                                                       encoding="utf-8")
    counts = {"lexicon wordings": len(lexicon["variants"]), "held wordings": len(lexicon["held"]),
              "new terms": len(lexicon["concepts"]), "registry names": len(registry["variants"]),
              "new organisations": len(registry["entities"])}
    print(json.dumps(counts))
    if key.get("pre_answered"):        # how far Claude's rulings held: the measure of the Claude review layer
        tally = {"filled in, kept": 0, "filled in, changed": 0, "filled in, emptied": 0,
                 "left open, answered as it leaned": 0, "left open, answered otherwise": 0, "left open, unanswered": 0}
        for item in key["items"]:
            a = answers.get(item["n"], {})
            c = _claude(item, a)
            if not c:
                continue
            first = "filled in" if c["filled_in"] else "left open"
            if not a.get("answer"):
                tally[f"{first}, {'emptied' if c['filled_in'] else 'unanswered'}"] += 1
            elif c["filled_in"]:
                tally[f"filled in, {'kept' if c['same'] else 'changed'}"] += 1
            else:
                tally[f"left open, {'answered as it leaned' if c['same'] else 'answered otherwise'}"] += 1
        print(json.dumps({"Claude's rulings": tally}))
    for path in written:
        print("wrote", path)
    if written:
        print("next: .venv/bin/python -m archive seed && .venv/bin/python -m archive match")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--folder", type=Path, default=paths.data_dir() / "review")
    p.add_argument("--seeds", type=Path, default=ROOT / "seeds")
    p.add_argument("--apply", type=int, metavar="SHEET", help="write his answers on this sheet into seed files")
    p.add_argument("--pre-answer", type=int, metavar="SHEET", help="show Claude's rulings on this sheet (--rulings)")
    p.add_argument("--rulings", type=Path, help="Claude's rulings, JSON (see pre_answer)")
    args = p.parse_args(argv)
    if args.pre_answer:
        if not args.rulings:
            p.error("--pre-answer needs --rulings")
        return pre_answer(args.folder, args.pre_answer, args.rulings)
    conn = db.connect(args.db)
    db.init_db(conn)
    try:
        if args.apply:
            return apply(conn, args.folder, args.apply, args.seeds)
        keys = sheet_keys(args.folder)
        sheet = (int(_KEY_NAME.fullmatch(keys[-1].name).group(1)) if keys else 0) + 1
        for path in keys:   # a sheet answered but not applied would be drawn again: say so
            key = json.loads(path.read_text(encoding="utf-8"))
            if not key.get("applied") and (args.folder / "researcher" / key["file"]).exists():
                answered = read_answers((args.folder / "researcher" / key["file"]).read_text(encoding="utf-8"))
                if any(a.get("answer") for a in answered.values()):
                    print(f"note: sheet {key['sheet']} has answers not applied yet (--apply {key['sheet']})")
        reports = sorted(paths.reports_dir().glob("acronyms-*.md"))
        report = str(reports[-1].relative_to(paths.data_dir().parent)) if reports else None
        items = draw(conn, earlier(args.folder))
        date = time.strftime("%Y-%m-%d")
        name = f"acronyms-{sheet:02d}-{date}.md"
        (args.folder / "researcher").mkdir(parents=True, exist_ok=True)
        (args.folder / "keys").mkdir(parents=True, exist_ok=True)
        (args.folder / "researcher" / name).write_text(render(conn, items, sheet, date, report, getattr(draw, "waiting", {})), encoding="utf-8")
        (args.folder / "keys" / f"acronyms-sheet-{sheet:02d}.json").write_text(json.dumps(
            {"sheet": sheet, "date": date, "file": name, "report": report, "items": items}, ensure_ascii=False,
            indent=1), encoding="utf-8")
        parts = {part: sum(1 for i in items if i["part"] == part) for part in "ABCD"}
        print(json.dumps({"sheet": sheet, "items": len(items), **parts, "waiting": getattr(draw, "waiting", {})}))
        print("sheet:", args.folder / "researcher" / name)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
