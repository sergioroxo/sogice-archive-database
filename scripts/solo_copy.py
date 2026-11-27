"""A copy of the database with one reader's latest readings alone, for scoring a model by itself.

    python scripts/solo_copy.py --db data/scratch/read-v5.db --model MODEL --prompt read-v5 --rules \
        --out data/scratch/solo-v5-first.db      # MODEL: a model tag from config/models.yaml
    python scripts/solo_copy.py --db data/scratch/olmo-trial/olmo-dev.db --model MODEL --with MODEL2 \
        --prompt read-v4 --rules --out data/scratch/olmo-trial/pair.db   # a pair of readers

In the copy, the named model's latest reading runs with this prompt keep all their records as proposed
(what the reader alone would say), the other readers' runs with this prompt are marked rejected, and no
assessment is current (nothing is held or compared). With --rules, the rules' earlier decisions are
undone in the copy and the rules are applied to this reader's records alone.

With --with MODEL2 the copy is a pair (a reader trial, D35): the two models' readings of the sources
both have read are reconciled (``archive/reconcile.py``, --model as primary), every other reader's runs
with this prompt are then marked rejected, and with --rules the rules are applied to the pair. Built
the same way for the readers of record and for a trial pair, the copies can be scored side by side.
Only for scoring: never point the archive at it.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--with", dest="with_model", help="a second reader: reconcile the pair, --model as primary")
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rules", action="store_true", help="apply the relation rules to this reader (or pair) alone")
    args = ap.parse_args(argv)
    if args.out.resolve() == args.db.resolve() or args.out.name == "archive.db":
        print("write the copy somewhere else (data/scratch/…)", file=sys.stderr)
        return 2
    src, dst = sqlite3.connect(args.db), sqlite3.connect(args.out)
    src.backup(dst)
    src.close()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if args.rules:
        from archive import review
        dst.row_factory = sqlite3.Row
        for (rule_run,) in dst.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'rules' "
                                       "ORDER BY started_at DESC").fetchall():
            review.undo(dst, rule_run, reason="solo copy for scoring: the rules are applied again to one reader",
                        actor_kind="model", actor_id="script:solo_copy")
        dst.row_factory = None
    kept = {args.model} | ({args.with_model} if args.with_model else set())
    sources = [r[0] for r in dst.execute(
        "SELECT DISTINCT json_extract(inputs, '$.source_id') FROM run WHERE role = 'reading' AND model = ? "
        "AND prompt_version = ? AND outcome = 'succeeded'", (args.model, args.prompt))]
    if args.with_model:
        from archive import reconcile
        second = {r[0] for r in dst.execute(
            "SELECT DISTINCT json_extract(inputs, '$.source_id') FROM run WHERE role = 'reading' AND model = ? "
            "AND prompt_version = ? AND outcome = 'succeeded'", (args.with_model, args.prompt))}
        sources = [s for s in sources if s in second]
        dst.row_factory = sqlite3.Row
        result = reconcile.reconcile(dst, sources, primary_model=args.model, models=[args.model, args.with_model])
        print("reconcile:", result["counts"])
        dst.row_factory = None
    runs = dst.execute("""SELECT id, model FROM run r WHERE role = 'reading' AND outcome = 'succeeded'
                          AND prompt_version = ? AND NOT EXISTS (SELECT 1 FROM run later WHERE later.role = 'reading'
                          AND later.outcome = 'succeeded' AND later.model = r.model AND later.started_at > r.started_at
                          AND json_extract(later.inputs, '$.source_id') = json_extract(r.inputs, '$.source_id'))""",
                       (args.prompt,)).fetchall()
    with dst:
        for run_id, model in runs:
            if args.with_model and model in kept:
                continue   # reconcile has set the pair's states
            state = "proposed" if model in kept else "rejected"
            usages = "SELECT id FROM usage WHERE run_id = ?"
            dst.execute(f"UPDATE claim SET review_state = ? WHERE id IN (SELECT claim_id FROM claim_usage "
                        f"WHERE usage_id IN ({usages}))", (state, run_id))
            dst.execute(f"UPDATE relation SET review_state = ? WHERE id IN (SELECT relation_id FROM relation_usage "
                        f"WHERE usage_id IN ({usages}))", (state, run_id))
            dst.execute("UPDATE usage SET review_state = ? WHERE run_id = ?", (state, run_id))
        if not args.with_model:
            dst.execute("UPDATE assessment SET current = 0")
    if args.rules:
        from archive import rules
        print("rules:", rules.apply_rules(dst, sources))
    print(f"{args.out}: {sum(m in kept for _, m in runs)} runs by {', '.join(sorted(kept))} kept, "
          f"{sum(m not in kept for _, m in runs)} other runs hidden")
    dst.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
