"""Command line: python -m archive <command>.

    python -m archive import-queue [--queue PATH] [--db PATH] [--dry-run]
    python -m archive preserve [--limit N] [--kind K ...] [--target ID ...] [--retry-failed]
                               [--workers N] [--no-youtube-captions] [--captions-backlog]
                               [--no-index]
    python -m archive index [--limit N] [--retry-failed]
    python -m archive ocr [--source ID ...] [--limit N] [--dry-run]     # scanned PDFs -> OCR copy, indexed
    python -m archive ocr --check-layers [--sources-file F]            # read-only: old OCR layers vs Tesseract
    python -m archive ocr --redo-layers --sources-file F [--dry-run]   # fresh OCR copies (rule ocr-layers/v1)
    python -m archive ocr --undo DECISION_ID --reason "why"
    python -m archive report
    python -m archive attach-pdfs FOLDER [--dry-run]
    python -m archive attach-pdfs FILE --to URL [--dry-run]           # one PDF or Word file, source named
    python -m archive stance --sources-file F [--models both|first|second] [--rule-only]   # D1 stance pass
    python -m archive seed
    python -m archive match
    python -m archive read [--sources-file FILE] [--source ID ...] [--testset [--split dev] [--entry KEY ...]]
                           [--limit N]
                           [--prompt read-v3] [--chunk-chars N] [--again] [--dry-run]
    python -m archive read --status
    python -m archive read --testset --both     # two readers, then reconcile
    python -m archive reconcile [--testset|--all|--source ID] [--report-only] [--no-rules]
    python -m archive tag|check [--sources-file FILE] [--source ID ...] [--testset …] [--limit N] …
    python -m archive review prepare|apply|status|undo   # the review queue (data/review/)
                                   # prepare takes --sources-file, --source, --testset and --limit too
    python -m archive speakers SOURCE [--set "Name=role" …] [--note TEXT]   # who speaks in a recording
    python -m archive serve [--port 8766] [--db PATH] [--folder data/review] [--origin URL …]
                            [--training-page INDEX_HTML --training-sheet SHEET]
                                   # the researcher interface on 127.0.0.1 (S7; archive/server.py)
    python -m archive queue-add URL … [--file F] [--origin NAME]        # add pages to the source queue
    python -m archive fingerprints [--again] [--source ID …] [--queue-sites [--skip-site S …]]
                                   # identifiers in page code shared by several sites (report)
    python -m archive titles [--no-model] [--source ID …] [--limit N] [--dry-run]
                                   # repair missing and poor source titles (page code, then first page)
    python -m archive authors [--source ID …] [--again] [--dry-run]
                                   # source authors from DOI records and page code (no model)
    python -m archive printed [--source ID …] [--dry-run] [--report FILE] [--read-again FILE]
                                   # dates, authors, publishers the source prints, as drafts (rule printed/v1, W5)
    python -m archive credits [--sources-file F] [--source ID …] [--testset [--split dev]] [--read] [--dry-run]
    python -m archive credits --undo RUN_ID --reason "why"
                                   # credit lines ("adapted with permission from …"), no model (rule credits/v1)
    python -m archive notes [--sources-file F] [--source ID …] [--testset [--split dev]] [--read] [--dry-run]
    python -m archive notes --undo RUN_ID --reason "why"
                                   # the note a marker "[3]" after a reader's statement points at, no model (notes/v1)
    python -m archive transcribe --candidates [--sources-file F] [--source ID …]   # read-only: pages that need vision
    python -m archive transcribe (--sources-file F | --source ID …) [--limit N] [--dry-run] [--prompt transcribe-v2]
    python -m archive transcribe --undo DECISION_ID --reason "why"
    python -m archive transcribe --apply-review [--reviewer NAME]
    python -m archive transcribe --read-again FILE    # sources whose copy changed since their last reading, to read again
                                   # vision copies of hard pages: two models copy, software compares (docs/TRANSCRIBE.md)
    python -m archive registry-twins [--dry-run]
    python -m archive registry-twins --undo DECISION_ID --reason "why"
                                   # reader-made records attached to the curated record of the same name (also run by seed)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from . import attach, db, dedupe, fingerprints, match, paths, queue_import, read, report, seeds, tag, testset, titles
from .depot import Depot
from .index_text import TextIndexer, pending_versions
from .acquire import pending_targets, recheck_stored
from .preserve import pilot_sample, run_preserve


def cmd_import_queue(args: argparse.Namespace) -> int:
    target = ":memory:" if args.dry_run else args.db
    conn = db.connect(target)
    db.init_db(conn)
    report = queue_import.run_import(args.queue, conn)
    conn.close()
    report["dry_run"] = args.dry_run
    report["database"] = str(target)
    name = f"queue-import-{time.strftime('%Y%m%d-%H%M%S')}{'-dry' if args.dry_run else ''}.json"
    path = queue_import.write_report(report, paths.reports_dir(), name)
    short = {k: v for k, v in report.items() if k not in ("top_domains", "rejected")}
    short["rejected"] = len(report["rejected"])
    print(json.dumps(short, indent=2))
    print(f"report: {path}")
    return 0


def cmd_preserve(args: argparse.Namespace) -> int:
    targets = None
    if args.pilot:
        conn = db.connect(args.db)
        db.init_db(conn)
        targets = pilot_sample(pending_targets(conn, kinds=args.kind), args.pilot, args.seed)
        conn.close()
    summary = run_preserve(args.db, paths.data_dir(), targets=targets, limit=args.limit, kinds=args.kind,
                           target_ids=args.target, retry_failed=args.retry_failed,
                           workers=args.workers, youtube_captions=not args.no_youtube_captions,
                           captions_backlog=args.captions_backlog,
                           index=not args.no_index, log=lambda line: print(line, flush=True))
    print(json.dumps(summary, indent=2))
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_db(conn)
    data = report.build_report(conn)
    conn.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = paths.reports_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"preserve-{stamp}.json").write_text(report.report_json(data), encoding="utf-8")
    markdown = report.to_markdown(data)
    (folder / f"preserve-{stamp}.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"report: {folder / f'preserve-{stamp}.md'}")
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_db(conn)
    versions = pending_versions(conn, limit=args.limit, retry_failed=args.retry_failed)
    print(f"{len(versions)} versions to index", flush=True)
    indexer = TextIndexer(conn, Depot(paths.data_dir()))
    tally: Counter = Counter()
    for number, version in enumerate(versions, 1):
        result = indexer.index(version)
        tally[result.status] += 1
        langs = ",".join(f"{k}:{v}" for k, v in list(result.languages.items())[:3])
        print(f"[{number}/{len(versions)}] {result.status:7} {result.chars:>8} chars "
              f"{result.passages:>4} passages  {langs:24} {','.join(result.flags)} "
              f"{result.error or ''}", flush=True)
    conn.close()
    print(json.dumps(dict(tally)))
    return 0


def cmd_attach_pdfs(args: argparse.Namespace) -> int:
    folder = args.folder.expanduser()
    if args.to:
        return _attach_named(args, folder)
    if not folder.is_dir():
        print(f"not a folder: {folder}")
        return 2
    conn = db.connect(args.db)
    db.init_db(conn)
    depot = Depot(paths.data_dir())
    summary = attach.run_attach(conn, depot, folder, dry_run=args.dry_run,
                                log=lambda line: print(line, flush=True))
    if not args.dry_run:
        indexer = TextIndexer(conn, depot)
        versions = pending_versions(conn)
        summary["indexed"] = dict(Counter(indexer.index(v).status for v in versions))
    conn.close()
    name = f"attach-{time.strftime('%Y%m%d-%H%M%S')}{'-dry' if args.dry_run else ''}.json"
    path = queue_import.write_report(summary, paths.reports_dir(), name)
    print(json.dumps({k: summary[k] for k in ("files", "counts")} | {"indexed": summary.get("indexed")}, indent=2))
    print(f"{len(summary['review'])} to review, {len(summary['unmatched'])} unmatched; report: {path}")
    return 0


def cmd_ocr(args: argparse.Namespace) -> int:
    """OCR scanned PDFs (marked needs_ocr) into a new copy of each source, then index it."""
    from . import ocr
    if args.check_layers or args.redo_layers or args.undo:
        return _ocr_layers(args)
    conn = db.connect(args.db)
    db.init_db(conn)
    if not args.dry_run and not ocr.have_tools():
        print("ocrmypdf, tesseract and pdftotext are needed (brew install ocrmypdf tesseract-lang poppler)")
        return 2
    depot = Depot(paths.data_dir())
    log = lambda line: print(line, flush=True)  # noqa: E731
    if args.redo_poor:
        summary = ocr.redo_poor(conn, depot, dry_run=args.dry_run, log=log)
        summary["done"] = [{"version_id": r["new"]} for r in summary["replaced"]]
    else:
        summary = ocr.run(conn, depot, source_ids=args.source, limit=args.limit, dry_run=args.dry_run, log=log)
    if summary["done"]:
        indexer = TextIndexer(conn, depot)
        new = {d["version_id"] for d in summary["done"]}
        summary["indexed"] = dict(Counter(indexer.index(v).status for v in pending_versions(conn) if v["id"] in new))
    conn.close()
    name = f"ocr-{time.strftime('%Y%m%d-%H%M%S')}{'-dry' if args.dry_run else ''}.json"
    path = queue_import.write_report(summary, paths.reports_dir(), name)
    print(json.dumps({k: summary.get(k) for k in ("pending", "poor", "indexed") if k in summary} |
                     {"done": len(summary["done"]), "failed": len(summary["failed"])} |
                     ({"kept": len(summary["kept"])} if "kept" in summary else {}), indent=2))
    print(f"report: {path}" + ("; run `archive match` to match the new text" if summary["done"] else ""))
    return 0 if not summary["failed"] else 1


def _ocr_layers(args: argparse.Namespace) -> int:
    """Old OCR layers (rule ocr-layers/v1, archive/layers.py): the check (read-only), fresh copies, an undo."""
    import sqlite3
    from . import layers, ocr, transcribe
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = lambda line: print(line, flush=True)  # noqa: E731
    chosen = (sources_from_file(args.sources_file) if args.sources_file else []) + list(args.source or [])
    if args.undo:
        if not args.reason:
            print("--undo needs --reason", file=sys.stderr)
            return 2
        conn = db.connect(args.db)
        db.init_db(conn)
        try:
            print(json.dumps(layers.undo(conn, args.undo, reason=args.reason, actor_id=args.actor), indent=2))
        except transcribe.TranscribeError as exc:
            print(f"not undone: {exc}", file=sys.stderr)
            return 1
        return 0
    if not (ocr.have_tools() and transcribe.have_tools()):
        print("ocrmypdf, tesseract, pdftotext, pdftoppm and magick are needed"
              " (brew install ocrmypdf tesseract-lang poppler imagemagick)")
        return 2
    depot = Depot(paths.data_dir())
    folder = paths.reports_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if args.check_layers:          # read-only: the database is opened for reading only
        conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        result = layers.check(conn, depot, source_ids=chosen or None, log=log)
        conn.close()
        json_path = queue_import.write_report(result, folder, f"ocr-layers-{stamp}.json")
        json_path.with_suffix(".md").write_text(layers.check_markdown(result), encoding="utf-8")
        by = {r["source_id"]: r for r in result["versions"]}
        for action in ("ocr", "vision"):
            (folder / f"ocr-layers-{stamp}-{action}.txt").write_text(
                f"# Old OCR layers over the threshold ({layers.RULE}): a {'fresh OCR' if action == 'ocr' else 'vision'}"
                " copy\n" + "".join(f"{s}  # sure words missing {by[s]['score']['confident_missing']:.1%}, "
                                    f"{by[s]['pages']} pages\n" for s in result[action]), encoding="utf-8")
        print(json.dumps({"versions": len(result["versions"]), "over": len(result["over"]), "ocr": len(result["ocr"]),
                          "vision": len(result["vision"]), "failed": len(result["failed"])}, indent=2))
        print(f"report: {json_path.with_suffix('.md')}; sources files: {folder}/ocr-layers-{stamp}-ocr.txt (archive ocr"
              f" --redo-layers) and -vision.txt (archive transcribe)")
        return 0
    if not chosen:
        print("--redo-layers needs --sources-file or --source (see --check-layers)", file=sys.stderr)
        return 2
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    summary = layers.redo(conn, depot, source_ids=[read.keeper(conn, s) for s in chosen], dry_run=args.dry_run,
                          log=log)
    if summary["done"]:
        indexer = TextIndexer(conn, depot)
        new = {d["version_id"] for d in summary["done"]}
        summary["indexed"] = dict(Counter(indexer.index(v).status for v in pending_versions(conn) if v["id"] in new))
    conn.close()
    path = queue_import.write_report(summary, folder, f"ocr-layers-redo-{stamp}{'-dry' if args.dry_run else ''}.json")
    print(json.dumps({"planned": len(summary.get("plan", [])), "done": len(summary["done"]),
                      "not_better": len(summary.get("not_better", [])), "skipped": len(summary["skipped"]),
                      "failed": len(summary["failed"]), "indexed": summary.get("indexed")}, indent=2))
    print(f"report: {path}" + ("; then `archive match`, and `archive transcribe --read-again FILE`"
                               if summary["done"] else ""))
    return 0 if not summary["failed"] else 1


def cmd_transcribe(args: argparse.Namespace) -> int:
    """Vision copies of hard pages (docs/TRANSCRIBE.md): candidates (read-only), a run, an undo, or the review."""
    import dataclasses
    import sqlite3
    from . import transcribe
    from .config import load_models_config
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = lambda line: print(line, flush=True)  # noqa: E731
    if args.read_again:            # read-only: the sources to read again, as a sources file
        conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        queue = transcribe.read_again_queue(conn)
        conn.close()
        args.read_again.write_text(
            "# Sources whose vision copy or fresh OCR copy was stored since their last reading (archive transcribe --read-again)\n"
            + "".join(f"{q['source_id']}  # {q['version_id']} stored {q['stored_at'][:16]}, last read {q['last_read'][:16]}\n"
                      for q in queue), encoding="utf-8")
        print(json.dumps({"sources": len(queue), "file": str(args.read_again)}))
        return 0
    cfg = load_models_config()
    first = cfg.role(transcribe.FIRST_ROLE)
    if not transcribe.have_tools():
        print("pdftoppm, pdfinfo, tesseract and magick are needed (brew install poppler tesseract-lang imagemagick)")
        return 2
    if args.candidates:            # read-only: the database is opened for reading only
        conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        chosen = select_sources(conn, args) if (args.sources_file or args.source) else None
        per_page = 2 * float(first.extra.get("seconds_per_page", transcribe.DEFAULT_SECONDS_PER_PAGE))
        result = transcribe.candidates(conn, Depot(paths.data_dir()), log=log, seconds_per_page=per_page,
                                       source_ids=[read.keeper(conn, s) for s in chosen] if chosen else None,
                                       cache_path=paths.data_dir() / "transcribe" / "candidates-cache.json")
        conn.close()
        folder = paths.reports_dir()
        json_path = queue_import.write_report(result, folder, f"transcribe-candidates-{stamp}.json")
        (folder / f"transcribe-candidates-{stamp}.md").write_text(transcribe.candidates_markdown(result), encoding="utf-8")
        listing = folder / f"transcribe-candidates-{stamp}.txt"
        listing.write_text("".join(f"{r['source_id']}  # {r['kind']}, {r['pages']} pages\n" for r in result["candidates"]),
                           encoding="utf-8")
        print(json.dumps({"by_kind": result["by_kind"], "pages": result["pages"], "hours": result["hours"],
                          "left_out": len(result["left_out"]), "failed": len(result["failed"])}, indent=2))
        print(f"report: {json_path.with_suffix('.md')}; sources file for a run: {listing}")
        return 0
    conn = db.connect(args.db)
    db.init_db(conn)
    if args.undo:
        if not args.reason:
            print("--undo needs --reason", file=sys.stderr)
            return 2
        try:
            print(json.dumps(transcribe.undo(conn, args.undo, reason=args.reason, actor_id=args.actor), indent=2))
        except transcribe.TranscribeError as exc:
            print(f"not undone: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.apply_review:
        # A Claude Code session works the queue as the review model (config); --reviewer names a researcher.
        result = transcribe.apply_review(conn, reviewer=args.reviewer or cfg.review_model or "reviewer",
                                         actor_kind="researcher" if args.reviewer else "model")
        if result["new_versions"]:          # copies stored again with pages from another copy or left blank (transcribe-pages)
            indexer = TextIndexer(conn, Depot(paths.data_dir()))
            result["indexed"] = dict(Counter(indexer.index(v).status for v in pending_versions(conn)
                                             if v["id"] in set(result["new_versions"])))
        print(json.dumps(result, indent=2))
        return 0 if not result["problems"] else 1
    if not (args.sources_file or args.source):
        print("nothing to transcribe: give --sources-file or --source (see --candidates)", file=sys.stderr)
        return 2
    chosen = [read.keeper(conn, s) for s in select_sources(conn, args)]
    second = dataclasses.replace(first, name=transcribe.SECOND_ROLE, model=cfg.model_for(transcribe.SECOND_ROLE))
    depot = Depot(paths.data_dir())
    summary = transcribe.run(conn, depot, cfg.client(), first, second,
                             source_ids=chosen, dry_run=args.dry_run, prompt=args.prompt, log=log)
    new = {d["version_id"] for d in summary["done"] + summary["held"]}
    if new:
        indexer = TextIndexer(conn, depot)
        summary["indexed"] = dict(Counter(indexer.index(v).status for v in pending_versions(conn) if v["id"] in new))
    conn.close()
    path = queue_import.write_report(summary, paths.reports_dir(), f"transcribe-{stamp}{'-dry' if args.dry_run else ''}.json")
    print(json.dumps({k: summary.get(k) for k in ("versions", "pages", "estimated_hours", "indexed")} |
                     {"done": len(summary["done"]), "held": len(summary["held"]), "failed": len(summary["failed"])},
                     indent=2))
    print(f"report: {path}" + ("; then `archive match`, and read the new copies" if new else ""))
    return 0 if not summary["failed"] else 1


def _attach_named(args: argparse.Namespace, path: Path) -> int:
    """attach-pdfs FILE --to URL: one PDF or Word file, to the source queued under URL."""
    if not path.is_file():
        print(f"not a file: {path}")
        return 2
    conn = db.connect(args.db)
    db.init_db(conn)
    depot = Depot(paths.data_dir())
    result = attach.attach_named(conn, depot, path, args.to, dry_run=args.dry_run)
    if result["status"] == "attached":
        indexer = TextIndexer(conn, depot)
        result["indexed"] = dict(Counter(indexer.index(v).status for v in pending_versions(conn)))
    conn.close()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] in ("matched", "attached", "already") else 1


def cmd_seed(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_db(conn)
    result = seeds.load_all(conn)
    conn.close()
    path = queue_import.write_report(result, paths.reports_dir(), f"seed-{time.strftime('%Y%m%d-%H%M%S')}.json")
    print(json.dumps(result["stats"], indent=2))
    print(f"placeholder concepts (cross-references without an entry): {result['placeholders']}")
    twins = result["registry_twins"]
    print(f"registry twins ({twins['rule']}): {len(twins['decisions'])} decision(s), rows moved"
          f" {twins['totals']['attach']['rows']}; {len(twins['held'])} held (python -m archive registry-twins"
          f" --dry-run lists them)")
    print(f"report: {path}")
    return 0


def cmd_registry_twins(args: argparse.Namespace) -> int:
    from . import registry_twins
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    if args.undo:
        if not args.reason:
            print("--undo needs --reason", file=sys.stderr)
            return 2
        with conn:
            rows = registry_twins.undo_twin(conn, args.undo, reason=args.reason, actor_id=args.actor)
        conn.close()
        print(json.dumps([{k: r[k] for k in ("id", "target_id", "reverts_decision_id", "new_state")} for r in rows],
                         indent=1))
        return 0
    data = registry_twins.run_twins(conn, dry_run=args.dry_run)
    conn.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = paths.reports_dir()
    queue_import.write_report(data, folder, f"registry-twins-{stamp}.json")
    markdown = registry_twins.to_markdown(data)
    (folder / f"registry-twins-{stamp}.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"report: {folder / f'registry-twins-{stamp}.md'}")
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_db(conn)
    data = match.run_match(conn, log=lambda line: print(line, flush=True))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = paths.reports_dir()
    queue_import.write_report(data, folder, f"match-{stamp}.json")
    markdown = match.to_markdown(data)
    (folder / f"match-{stamp}.md").write_text(markdown, encoding="utf-8")
    print(markdown[:3000])
    print(f"report: {folder / f'match-{stamp}.md'}")
    if not args.no_acronyms:   # D34: every match is followed by the acronym check, so new links are seen
        from . import acronyms
        print(json.dumps(acronyms.find_pairs(conn, log=lambda line: None)), flush=True)
        result = acronyms.check(conn)
        print(json.dumps({k: result[k] for k in ("run_id", "rule", "matches", "counts")}), flush=True)
        print("acronym report:", acronyms.write_report(conn, result, folder))
    conn.close()
    return 0


def cmd_recheck(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    found = recheck_stored(conn, Depot(paths.data_dir()), dry_run=args.dry_run)
    for item in found:
        url = conn.execute("SELECT url FROM source WHERE id = ?", (item["source_id"],)).fetchone()[0]
        print(f"{'would flag' if args.dry_run else 'flagged'} {item['version_id']} {item['challenge']} {url}")
    targets = sorted({r[0] for r in conn.execute(
        "SELECT t.id FROM source_target t JOIN fetch_attempt a ON a.target_id = t.id"
        f" WHERE a.version_id IN ({','.join('?' for _ in found)})", [f["version_id"] for f in found])}) if found else []
    conn.close()
    print(f"{len(found)} stored pages are bot checks; their {len(targets)} targets are pending again.")
    if targets and not args.dry_run:
        print("fetch again: python -m archive preserve " + " ".join(f"--target {t}" for t in targets))
    return 0


def cmd_dedupe(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    if args.undo:
        with conn:
            row = dedupe.undo_merge(conn, args.undo, reason=args.reason or "undone by researcher",
                                    actor_id=args.actor)
        print(f"undone: {args.undo} -> {row['id']}")
        return 0
    data = dedupe.run_dedupe(conn, dry_run=args.dry_run)
    conn.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = paths.reports_dir()
    queue_import.write_report(data, folder, f"dedupe-{stamp}.json")
    markdown = dedupe.to_markdown(data)
    (folder / f"dedupe-{stamp}.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"report: {folder / f'dedupe-{stamp}.md'}")
    return 0


def cmd_testset(args: argparse.Namespace) -> int:
    data = testset.load_testset(args.file)
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = paths.reports_dir()
    if args.action == "prepare":
        depot = Depot(paths.data_dir())
        result = testset.prepare(conn, depot, data, package_root=args.package)
        sources = [s for e in data["entries"] for s in testset.entry_sources(e)]
        pending = {t["id"] for t in pending_targets(conn, target_ids=[
            v["target_id"] for v in result["targets"].values()])}
        conn.close()
        print(json.dumps({k: v for k, v in result.items() if k != "targets"}, indent=2))
        if pending and not args.no_fetch:
            run_preserve(args.db, paths.data_dir(), target_ids=sorted(pending), workers=4, index=False,
                         log=lambda line: print(line, flush=True))
        conn = db.connect(args.db)
        conn.execute("PRAGMA busy_timeout = 30000")
        indexer = TextIndexer(conn, Depot(paths.data_dir()))
        for version in testset.unindexed_versions(conn, sources):
            outcome = indexer.index(version)
            print(f"indexed {version['source_id']} {outcome.status} {outcome.passages} passages")
        conn.close()
        return 1 if result["problems"] else 0
    # Holdout secrecy (S16): show and score use holdout entries only with --split holdout, and warn then.
    if args.action == "show":
        entry = next((e for e in data["entries"] if e["key"] == args.key), None)
        if entry is None:
            print(f"no entry {args.key!r}", file=sys.stderr)
            return 2
        if entry["split"] == "holdout" and args.split != "holdout":
            print(f"{args.key} is a holdout entry: not shown. Only a session that has never tuned may look at it,"
                  " with --split holdout (docs/TESTSET.md).", file=sys.stderr)
            return 2
        if args.split and entry["split"] != args.split:
            print(f"{args.key} is in the {entry['split']} split, not {args.split}", file=sys.stderr)
            return 2
        if args.split == "holdout":
            print(testset.HOLDOUT_WARNING, file=sys.stderr)
        print(testset.show(conn, entry, grep=args.grep, width=args.width))
        return 0
    judgements = json.loads(args.judgements.read_text(encoding="utf-8")) if args.judgements else {}
    if args.tags:   # the tag and excerpt expectations alone (docs/TAGGING.md)
        data = testset.load_with_tags(args.file, args.tags)
    data, notices = testset.select_split(data, args.split)
    for notice in notices:
        print(notice, file=sys.stderr)
    split = args.split or "dev"
    result = testset.score(conn, data, judgements, split=split, tagger=args.tagger)
    conn.close()
    name = f"testset-holdout-{stamp}" if split == "holdout" else f"testset-{stamp}"   # tuners: do not open
    queue_import.write_report(result, folder, f"{name}.json")
    markdown = testset.to_markdown(result)
    (folder / f"{name}.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"report: {folder / f'{name}.md'}")
    return 0


class SelectionError(ValueError):
    """A sources file or source id that cannot be used."""


def sources_from_file(path: Path) -> list[str]:
    """Source ids from a file, one per line, in file order; blank lines and ``#`` comments are ignored.

    A comment may follow an id on its line (``src_… # 12,000 chars``), as ``scripts/reading_order.py`` writes.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise SelectionError(f"cannot read sources file {path}: {exc.strerror or exc}") from exc
    ids = []
    for number, line in enumerate(text.splitlines(), 1):
        item = line.split("#", 1)[0].strip()
        if not item:
            continue
        if len(item.split()) > 1:
            raise SelectionError(f"{path}, line {number}: one source id per line, got {item!r}")
        ids.append(item)
    return ids


def select_sources(conn, args: argparse.Namespace) -> list[str]:
    """The sources a command works on: ``--sources-file`` (file order), then ``--source``, then ``--testset``.

    Duplicates, and ids merged into a source already selected, are kept once (``read.keeper``); the id as
    requested is returned, so that a reading records what was asked for. ``--limit N`` keeps the first N.
    Unknown ids stop the command before anything runs.
    """
    requested = sources_from_file(args.sources_file) if getattr(args, "sources_file", None) else []
    requested += list(args.source or [])
    if args.testset:
        data = testset.load_testset(args.file)
        entries = getattr(args, "entry", None)
        requested += [s for e in data["entries"] if (not args.split or e["split"] == args.split)
                      and (not entries or e["key"] in entries) for s in testset.entry_sources(e)]
    chosen, seen, unknown = [], set(), []
    for sid in requested:
        try:
            kept = read.keeper(conn, sid)
        except read.ReadError:
            unknown.append(sid)
            continue
        if kept not in seen:
            seen.add(kept)
            chosen.append(sid)
    if unknown:
        shown = ", ".join(unknown[:5]) + (f" and {len(unknown) - 5} more" if len(unknown) > 5 else "")
        raise SelectionError(f"{len(unknown)} unknown source id(s): {shown}")
    limit = getattr(args, "limit", None)
    return chosen[:limit] if limit is not None else chosen


def add_selection_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--sources-file", type=Path, metavar="FILE",
                   help="source ids, one per line (# comments), in this order; with --source/--testset: all of them")
    p.add_argument("--limit", type=_positive, metavar="N", help="at most the first N selected sources")


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def cmd_read(args: argparse.Namespace) -> int:
    from .config import load_models_config
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    if args.status:
        rows = read.run_status(conn)
        for r in rows:
            p = r["progress"] or {}
            print(f"{r['id']} {r['source_id']}: section {p.get('sections_done', 0)}/{p.get('sections', '?')}, "
                  f"last progress {r['minutes_since_heartbeat']} min ago" + ("  STALLED" if r["stalled"] else ""))
        print(f"{len(rows)} reading run(s) in progress")
        return 1 if any(r["stalled"] for r in rows) else 0
    try:
        sources = select_sources(conn, args)
    except SelectionError as exc:
        print(exc, file=sys.stderr)
        return 2
    if not sources:
        print("nothing to read: give --sources-file, --source or --testset", file=sys.stderr)
        return 2
    prompt = read.load_prompt(args.prompt)
    if args.dry_run:
        for requested in sources:
            sid = read.keeper(conn, requested)
            units, skipped = read.source_units(conn, sid)
            chunks = read.make_chunks(units, args.chunk_chars)
            print(f"{sid}: {len(units)} passages, {len(chunks)} sections, "
                  f"{sum(len(u['text']) for u in units)} chars; skipped {skipped}")
        if chunks:
            messages, _ = read.build_messages(prompt, read.source_header(conn, sid), chunks[0], None,
                                              (1, len(chunks)))
            print("\n--- first section of the last source ---\n" + messages[1]["content"][:3000])
        return 0
    cfg = load_models_config()
    role = cfg.role("reading")
    if args.model_role != "reading":  # another role's model with the reading settings (comparisons)
        import dataclasses
        if args.model_role == "embedding":
            print("the embedding model cannot read", file=sys.stderr)
            return 2
        if args.model_role.startswith("trial_") and Path(args.db).resolve() == paths.database_path().resolve():
            print("trial models read into a copy of the database only (--db data/scratch/…)", file=sys.stderr)
            return 2
        other = cfg.role(args.model_role)
        # a trial role may set its own options (a reasoning level, a larger cap) over the reading settings
        extra = {**role.extra, **other.extra} if args.model_role.startswith("trial_") else role.extra
        role = dataclasses.replace(role, model=other.model, extra=extra)
    client = cfg.client()
    log = lambda line: print(line, flush=True)
    if args.both:  # two independent readings, batch by batch (one resident model at a time), then compare
        import dataclasses
        from . import reconcile
        second = dataclasses.replace(role, model=cfg.model_for("reading_second"))
        results = []
        for start in range(0, len(sources), args.batch):
            batch = sources[start:start + args.batch]
            for layer in (role, second):
                log(f"=== batch {start // args.batch + 1}: {layer.model} reads {len(batch)} source(s)")
                results += read.read_sources(conn, client, layer, batch, prompt=prompt, chunk_chars=args.chunk_chars,
                                             again=args.again, log=log)
            keepers = sorted({read.keeper(conn, s) for s in batch})
            log(f"=== batch {start // args.batch + 1}: reconcile {json.dumps(reconcile.reconcile(conn, keepers, primary_model=role.model, models=[role.model, second.model])['counts'])}")
            from . import rules
            log(f"=== batch {start // args.batch + 1}: rules {json.dumps(rules.apply_rules(conn, keepers)['counts'])}")
    else:
        results = read.read_sources(conn, client, role, sources, prompt=prompt, chunk_chars=args.chunk_chars,
                                    again=args.again, log=log)
    conn.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    queue_import.write_report({"prompt": prompt.version, "model": role.model, "results": results},
                              paths.reports_dir(), f"read-{stamp}.json")
    outcomes = Counter(r["outcome"] for r in results)
    print(json.dumps(dict(outcomes)))
    return 1 if outcomes.get("failed") else 0


def cmd_tag(args: argparse.Namespace) -> int:
    """Two taggers over the readers' statements, batch by batch, then compare (docs/TAGGING.md)."""
    import dataclasses
    from . import tag
    from .config import load_models_config
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        sources = select_sources(conn, args)
    except SelectionError as exc:
        print(exc, file=sys.stderr)
        return 2
    if not sources:
        print("nothing to tag: give --sources-file, --source or --testset", file=sys.stderr)
        return 2
    cfg = load_models_config()
    first = cfg.role("tagging")
    second = dataclasses.replace(first, model=cfg.model_for("tagging_second"))
    prompt = read.load_prompt(args.prompt)
    if args.dry_run:   # keeps no data: the lists are seeded inside a transaction that is rolled back
        try:
            tag.seed_lists(conn)
            vocab = tag.vocabulary(conn, prompt.version)
            for requested in sources:
                sid = read.keeper(conn, requested)
                statements, runs = tag.statements_for(conn, sid, primary_model=cfg.model_for("reading"))
                sections, unplaced = tag.sections_for(conn, sid, statements, tag.terms_in(conn, statements))
                print(f"{sid}: {len(statements)} statements from {len(runs)} reading run(s), {len(sections)} sections"
                      + (f", {unplaced} not in a section" if unplaced else ""))
            if sources and sections:
                messages = tag.build_messages(prompt, vocab, read.source_header(conn, sid), sections[0],
                                              (1, len(sections)))
                print(f"\n--- system: {len(messages[0]['content'])} characters; first section of the last source ---\n"
                      + messages[1]["content"][:3000])
        finally:
            conn.rollback()
            conn.close()
        return 0
    client = cfg.client()
    log = lambda line: print(line, flush=True)
    results, compared = [], []
    rules_on = args.rules_only or args.actor_rules or "actor_rules" in tag.PROMPT_FEATURES.get(prompt.version, ())
    for start in range(0, len(sources), args.batch):
        batch = sources[start:start + args.batch]
        for layer in ((first, second) if not (args.one or args.rules_only) else (first,) if args.one else ()):
            log(f"=== batch {start // args.batch + 1}: {layer.model} tags {len(batch)} source(s)")
            results += tag.tag_sources(conn, client, layer, batch, primary_model=cfg.model_for("reading"),
                                       prompt=prompt, again=args.again, log=log)
        keepers = sorted({read.keeper(conn, s) for s in batch})
        if rules_on:   # actor types that need no judgement, before the taggers are compared (no model)
            ruled = tag.apply_actor_rules(conn, keepers, models=[first.model, second.model])
            log(f"=== batch {start // args.batch + 1}: actor rules {json.dumps(ruled)}")
        outcome = tag.compare(conn, keepers, primary_model=first.model, second_model=second.model)
        compared.append(outcome)
        log(f"=== batch {start // args.batch + 1}: compare {json.dumps(outcome['counts'])}")
    conn.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    queue_import.write_report({"prompt": prompt.version, "models": [first.model, second.model], "results": results,
                               "compared": compared}, paths.reports_dir(), f"tag-{stamp}.json")
    outcomes = Counter(r["outcome"] for r in results)
    print(json.dumps(dict(outcomes)))
    return 1 if outcomes.get("failed") else 0


def cmd_check(args: argparse.Namespace) -> int:
    """A model that tagged nothing checks the agreed excerpts and "uses" tags (docs/TAGGING.md, layer 3)."""
    from . import check
    from .config import load_models_config
    if args.model_role.startswith("trial_") and Path(args.db).resolve() == paths.database_path().resolve():
        print("a trial role checks a copy of the database only (--db)", file=sys.stderr)
        return 2
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        sources = [read.keeper(conn, s) for s in select_sources(conn, args)]
    except SelectionError as exc:
        print(exc, file=sys.stderr)
        return 2
    only = json.loads(Path(args.items).read_text()) if args.items else None
    if not sources and not only:
        print("nothing to check: give --sources-file, --source, --testset or --items", file=sys.stderr)
        return 2
    cfg = load_models_config()
    role = cfg.role(args.model_role)
    client = cfg.client()
    result = check.check(conn, client, role, sources, prompt=read.load_prompt(args.prompt), decoys=args.decoys,
                         held=args.held, only=only, schemes=tuple(args.schemes or check.SCHEMES),
                         log=lambda line: print(line, flush=True))
    conn.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    queue_import.write_report(result, paths.reports_dir(), f"check-{stamp}.json")
    print(json.dumps({k: result[k] for k in ("model", "items", "calls", "seconds", "counts")}))
    return 0


def cmd_stance(args: argparse.Namespace) -> int:
    """The stance pass (D1, 19 Nov): two models answer only position and ban per statement; rule stance/v1."""
    import dataclasses
    from . import stance
    from .config import load_models_config
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        sources = list(dict.fromkeys(read.keeper(conn, s) for s in select_sources(conn, args)))
    except SelectionError as exc:
        print(exc, file=sys.stderr)
        return 2
    if not sources:
        print("nothing to do: give --sources-file, --source or --testset", file=sys.stderr)
        return 2
    cfg = load_models_config()
    first = cfg.role("stance")
    second = dataclasses.replace(first, model=cfg.model_for("stance_second"))
    roles = {"both": (first, second), "first": (first,), "second": (second,)}[args.models]
    prompt = read.load_prompt(args.prompt)
    client = cfg.client()
    log = lambda line: print(line, flush=True)
    results = {"answers": [], "rule": []}
    for start in range(0, len(sources), args.batch):
        batch = sources[start:start + args.batch]
        print(f"=== batch {start // args.batch + 1}: {len(batch)} sources", flush=True)
        if not args.rule_only:
            for role in roles:
                result = stance.answer_sources(conn, client, role, batch, primary_model=cfg.model_for("reading"),
                                               prompt=prompt, again=args.again, log=log)
                results["answers"].append(result)
                print(json.dumps({k: result[k] for k in ("model", "seconds", "counts")}), flush=True)
        if not args.no_rule:
            rule = stance.apply_rule(conn, batch, models=[first.model, second.model],
                                     primary_model=cfg.model_for("reading"))
            results["rule"].append(rule)
            print(json.dumps(rule), flush=True)
    conn.close()
    queue_import.write_report(results, paths.reports_dir(), f"stance-{time.strftime('%Y%m%d-%H%M%S')}.json")
    return 1 if any(r["failed"] for r in results["answers"]) else 0


def cmd_acronyms(args: argparse.Namespace) -> int:
    """Acronyms the sources spell out, and a check on every acronym match (rule acronyms/v1, docs/ACRONYMS.md)."""
    from . import acronyms
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        if args.report_only:
            matches, verdicts = acronyms.assess(conn)
            result = {"run_id": "(report only: nothing changed)", "matches": len(matches), "counts": {},
                      "verdicts": verdicts, "matches_list": matches}
        else:
            if not args.check_only:
                print(json.dumps(acronyms.find_pairs(conn, log=lambda m: print(m, flush=True))), flush=True)
            result = acronyms.check(conn, hold=not args.no_hold)
            print(json.dumps({k: result[k] for k in ("run_id", "rule", "matches", "counts")}), flush=True)
        print("report:", acronyms.write_report(conn, result, paths.reports_dir()))
    finally:
        conn.close()
    return 0


def cmd_credits(args: argparse.Namespace) -> int:
    """Credit lines a source gives for itself (Sérgio's week-1 sample, 26 Nov): software, rule credits/v1."""
    from . import credits
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        if args.undo:
            if not args.reason:
                print("--undo needs --reason", file=sys.stderr)
                return 2
            print(json.dumps({"undone": credits.undo(conn, args.undo, reason=args.reason)}))
            return 0
        try:
            sources = [read.keeper(conn, s) for s in select_sources(conn, args)]
        except SelectionError as exc:
            print(exc, file=sys.stderr)
            return 2
        if args.read:   # every source with a succeeded reading
            sources += [read.keeper(conn, r[0]) for r in conn.execute(
                "SELECT DISTINCT json_extract(inputs, '$.source_id') FROM run WHERE role = 'reading' AND outcome = 'succeeded'")]
        sources = list(dict.fromkeys(sources))
        if not sources:
            print("nothing to do: give --sources-file, --source, --testset or --read", file=sys.stderr)
            return 2
        if args.dry_run:
            found = []
            for sid in sources:
                units, _ = read.source_units(conn, sid)
                for u in units:
                    if u["language"] == "en":
                        found += [{"source_id": sid, "kind": c.kind, "quote": c.quote(u["text"]), "names": c.names}
                                  for c in credits.find_credits(u["text"])]
            print(json.dumps({"sources": len(sources), "credit_lines": len(found), "found": found}, ensure_ascii=False,
                             indent=1))
            return 0
        result = credits.run(conn, sources)
        print(json.dumps({k: result[k] for k in ("run_id", "sources", "counts")}, indent=1))
        print("report:", credits.write_report(conn, result, paths.reports_dir()))
    finally:
        conn.close()
    return 0


def cmd_notes(args: argparse.Namespace) -> int:
    """Note markers (Sérgio's week-1 sample, 24 Nov): the note a "[3]" after a statement points at; rule notes/v1."""
    from . import notes
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        if args.undo:
            if not args.reason:
                print("--undo needs --reason", file=sys.stderr)
                return 2
            print(json.dumps({"undone": notes.undo(conn, args.undo, reason=args.reason)}))
            return 0
        try:
            sources = [read.keeper(conn, s) for s in select_sources(conn, args)]
        except SelectionError as exc:
            print(exc, file=sys.stderr)
            return 2
        if args.read:   # every source with a succeeded reading
            sources += [read.keeper(conn, r[0]) for r in conn.execute(
                "SELECT DISTINCT json_extract(inputs, '$.source_id') FROM run WHERE role = 'reading' AND outcome = 'succeeded'")]
        sources = list(dict.fromkeys(sources))
        if not sources:
            print("nothing to do: give --sources-file, --source, --testset or --read", file=sys.stderr)
            return 2
        if args.dry_run:
            found, left_out, counts = [], [], {}
            for sid in sources:
                result = notes.find_in_source(conn, sid)
                found += [{k: item[k] for k in ("source_id", "markers", "number", "note", "check", "quotes")}
                          for item in result["notes"]]
                left_out += result["left_out"]
                for k, n in result["counts"].items():
                    counts[k] = counts.get(k, 0) + n
            print(json.dumps({"sources": len(sources), "counts": dict(sorted(counts.items())), "notes": found,
                              "left_out": left_out}, ensure_ascii=False, indent=1))
            return 0
        result = notes.run(conn, sources)
        print(json.dumps({k: result[k] for k in ("run_id", "sources", "counts")}, indent=1))
        print("report:", notes.write_report(conn, result, paths.reports_dir()))
    finally:
        conn.close()
    return 0


def _rule_sources(conn, args) -> list[str]:
    """The sources a software rule runs on: --source/--testset/--sources-file, and --read (every source read)."""
    sources = [read.keeper(conn, s) for s in select_sources(conn, args)]
    if args.read:   # every source with a succeeded reading
        sources += [read.keeper(conn, r[0]) for r in conn.execute(
            "SELECT DISTINCT json_extract(inputs, '$.source_id') FROM run WHERE role = 'reading' AND outcome = 'succeeded'")]
    return list(dict.fromkeys(sources))


def _undo_rule_run(conn, args) -> int:
    from . import rule_runs
    if not args.reason:
        print("--undo needs --reason", file=sys.stderr)
        return 2
    actor_kind = "researcher" if args.actor == "sergio" else "model"
    print(json.dumps(rule_runs.undo(conn, args.undo, reason=args.reason, actor_id=args.actor, actor_kind=actor_kind)))
    return 0


def cmd_names(args: argparse.Namespace) -> int:
    """Names in one source (Sérgio's W4, 9 Dec): a cut or first name joins the one full name it begins; a document's
    authors from its recorded authors, one authorship relation each; rule names/v1, no model."""
    from . import names
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        if args.undo:
            return _undo_rule_run(conn, args)
        if args.as_written:
            print(json.dumps(names.as_written(conn, args.source[0] if args.source else None), ensure_ascii=False,
                             indent=1))
            return 0
        try:
            sources = _rule_sources(conn, args)
        except SelectionError as exc:
            print(exc, file=sys.stderr)
            return 2
        if not sources:
            print("nothing to do: give --sources-file, --source, --testset or --read", file=sys.stderr)
            return 2
        parts = tuple(args.parts.split(","))
        result = names.run(conn, sources, dry_run=args.dry_run, parts=parts)
        print(json.dumps({k: result[k] for k in ("run_id", "sources", "counts")}, indent=1))
        print("report:", names.write_report(conn, result, paths.reports_dir()))
    finally:
        conn.close()
    return 0


def cmd_citations(args: argparse.Namespace) -> int:
    """Cited claims and reference entries (Sérgio's W2, 9 Dec): the cited work speaks, the citing author relays;
    entries of a reference list become cites records; rule citations/v1, no model."""
    from . import citations
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        if args.undo:
            return _undo_rule_run(conn, args)
        try:
            sources = _rule_sources(conn, args)
        except SelectionError as exc:
            print(exc, file=sys.stderr)
            return 2
        if not sources:
            print("nothing to do: give --sources-file, --source, --testset or --read", file=sys.stderr)
            return 2
        result = citations.run(conn, sources, dry_run=args.dry_run)
        print(json.dumps({k: result[k] for k in ("run_id", "sources", "counts")}, indent=1))
        print("report:", citations.write_report(conn, result, paths.reports_dir()))
    finally:
        conn.close()
    return 0


def cmd_relook(args: argparse.Namespace) -> int:
    """W7 (Sérgio, 9 Dec): look again, under relations/v2, at every relation v1 rejected as not a name."""
    from . import rules
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        if args.undo:
            return _undo_rule_run(conn, args)
        result = rules.relook(conn, [read.keeper(conn, s) for s in args.source] if args.source else None,
                              dry_run=args.dry_run)
        print(json.dumps({k: result[k] for k in ("run_id", "counts")}, indent=1))
        folder = paths.reports_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"relook-{time.strftime('%Y%m%d-%H%M%S')}.json"
        path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print("report:", path)
    finally:
        conn.close()
    return 0


def cmd_definitions(args: argparse.Namespace) -> int:
    """Definitions (D32, 24 Nov): the reading pair copies each term a text defines; rule definitions/v1."""
    import dataclasses
    from . import definitions
    from .config import load_models_config
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        sources = list(dict.fromkeys(read.keeper(conn, s) for s in select_sources(conn, args)))
    except SelectionError as exc:
        print(exc, file=sys.stderr)
        return 2
    if not sources:
        print("nothing to do: give --sources-file, --source or --testset", file=sys.stderr)
        return 2
    cfg = load_models_config()
    first = cfg.role("definitions")
    second = dataclasses.replace(first, model=cfg.model_for("definitions_second"))
    models = [first.model, second.model]
    roles = {"both": (first, second), "first": (first,), "second": (second,)}[args.models]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    results = {"readings": [], "compare": []}
    if args.kind or args.kind_rule_only:   # defines, or names as a form of (rule definitions/kind-v1)
        client = cfg.client()
        log = lambda line: print(line, flush=True)
        results["kind"] = []
        for start in range(0, len(sources), args.batch):
            batch = sources[start:start + args.batch]
            if not args.kind_rule_only:
                for role in roles:
                    result = definitions.answer_kinds(conn, client, role, batch, models=models, again=args.again, log=log)
                    results["kind"].append(result)
                    print(json.dumps({k: result[k] for k in ("model", "seconds", "counts")}), flush=True)
            outcome = definitions.apply_kind_rule(conn, batch, models=models)
            results["kind"].append(outcome)
            print(json.dumps(outcome), flush=True)
        queue_import.write_report(results, paths.reports_dir(), f"definitions-kind-{stamp}.json")
    elif not args.report_only:
        prompt = read.load_prompt(args.prompt)
        client = cfg.client()
        log = lambda line: print(line, flush=True)
        for start in range(0, len(sources), args.batch):
            batch = sources[start:start + args.batch]
            print(f"=== batch {start // args.batch + 1}: {len(batch)} sources", flush=True)
            if not args.compare_only:
                for role in roles:
                    result = definitions.define_sources(conn, client, role, batch, prompt=prompt, again=args.again,
                                                        log=log)
                    results["readings"].append(result)
                    print(json.dumps({k: result[k] for k in ("model", "seconds", "counts")}), flush=True)
            if not args.no_compare:
                outcome = definitions.compare(conn, batch, primary_model=models[0], second_model=models[1])
                results["compare"].append(outcome)
                print(json.dumps(outcome), flush=True)
        queue_import.write_report(results, paths.reports_dir(), f"definitions-{stamp}.json")
    out = paths.reports_dir() / f"definitions-{stamp}.md"
    out.write_text(definitions.report_markdown(conn, sources, models), encoding="utf-8")
    print(f"report: {out}")
    conn.close()
    return 1 if any(r.get("failed") for r in results["readings"] + results.get("kind", [])) else 0


def cmd_reconcile(args: argparse.Namespace) -> int:
    from . import reconcile
    from .config import load_models_config
    if tuple(args.roles) != ("reading", "reading_second") and not args.report_only \
            and Path(args.db).resolve() == paths.database_path().resolve():
        print("other reading roles only on a copy of the database (--db data/scratch/…)", file=sys.stderr)
        return 2
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    sources = list(args.source or [])
    if args.testset:
        data = testset.load_testset(args.file)
        sources += [s for e in data["entries"] if not args.split or e["split"] == args.split
                    for s in testset.entry_sources(e)]
    if args.all:
        sources += [r[0] for r in conn.execute(
            "SELECT DISTINCT json_extract(inputs, '$.source_id') FROM run WHERE role = 'reading' AND outcome = 'succeeded'")]
    from .read import keeper
    sources = sorted({keeper(conn, s) for s in sources})
    if sources and not args.report_only:
        cfg = load_models_config()
        primary, second = cfg.model_for(args.roles[0]), cfg.model_for(args.roles[1])
        print(json.dumps(reconcile.reconcile(conn, sources, primary_model=primary, models=[primary, second]), indent=1))
        if not args.no_rules:   # the software rules on relations (archive/rules.py)
            from . import rules
            print(json.dumps(rules.apply_rules(conn, sources), indent=1))
    report = reconcile.difficulties(conn, sources or None)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = paths.reports_dir()
    queue_import.write_report(report, folder, f"difficulties-{stamp}.json")
    markdown = reconcile.difficulties_markdown(report)
    (folder / f"difficulties-{stamp}.md").write_text(markdown, encoding="utf-8")
    print(markdown[:4000])
    print(f"report: {folder / f'difficulties-{stamp}.md'}")
    conn.close()
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    from . import review
    from .config import load_models_config
    base = args.folder
    if args.action == "status":
        print(json.dumps(review.status(base), indent=1))
        return 0
    conn = db.connect(args.db)
    db.init_db(conn)
    conn.execute("PRAGMA busy_timeout = 30000")
    if args.action == "prepare":
        try:
            sources = [read.keeper(conn, s) for s in select_sources(conn, args)] or None
        except SelectionError as exc:
            print(exc, file=sys.stderr)
            return 2
        if sources is None and (args.sources_file or args.source or args.testset):
            # no sources means the whole archive to prepare(); an empty selection must not become that
            print("the selection is empty: nothing to prepare", file=sys.stderr)
            return 2
        if args.sample_only and not args.sample_agreed:
            print("--sample-only needs --sample-agreed N", file=sys.stderr)
            return 2
        print(json.dumps(review.prepare(conn, sources, base=base, sample_agreed=args.sample_agreed,
                                        sample_only=args.sample_only, seed=args.seed), indent=1))
    elif args.action == "candidates":   # new terms the taggers proposed: a list for the lexicon, not packets
        found = review.write_candidates(conn, None, base=base)
        print(json.dumps({"lexicon_candidates": len(found), "file": str(review.folder(base) / review.CANDIDATES)}))
    elif args.action == "apply":
        cfg = load_models_config()
        reviewer = args.reviewer or cfg.review_model
        if not reviewer:
            print("no reviewer: set review.model in config/models.yaml or pass --reviewer", file=sys.stderr)
            return 2
        result = review.apply(conn, reviewer=reviewer, base=base, prompt_version=cfg.review_prompt or review.PROMPT)
        print(json.dumps(result, indent=1, ensure_ascii=False))
    elif args.action == "undo":
        if not args.run:
            print("undo needs --run RUN_ID (the review run to reverse)", file=sys.stderr)
            return 2
        n = review.undo(conn, args.run, reason=args.reason or "review run undone by researcher", actor_id=args.actor)
        print(f"undone: {n} decision(s) of {args.run}")
    conn.close()
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    """The researcher interface (S7): a local web app on 127.0.0.1."""
    from urllib.parse import urlsplit
    from . import server
    from .config import load_models_config
    origins = tuple(o.rstrip("/") for o in args.origin or [])
    for o in origins:
        if urlsplit(o).scheme not in ("http", "https") or not urlsplit(o).netloc:
            print(f"not an origin: {o}", file=sys.stderr)
            return 2
    if args.port == 8765:
        print("8765 is the review page's port: choose another", file=sys.stderr)
        return 2
    try:
        primary = load_models_config().model_for("reading")
    except Exception:
        primary = None
    if bool(args.training_page) != bool(args.training_sheet):
        print("--training-page and --training-sheet go together", file=sys.stderr)
        return 2
    training = None
    if args.training_page:
        from .training_view import TrainingView
        training = TrainingView(index=Path(args.training_page), sheet=Path(args.training_sheet))
    server.serve(server.App(db_path=args.db, folder=args.folder or paths.data_dir() / "review", port=args.port,
                            origins=origins, primary_model=primary, training=training))
    return 0


def cmd_speakers(args: argparse.Namespace) -> int:
    """The researcher's list of who speaks in a recording without speaker labels (read-v5 header)."""
    conn = db.connect(args.db)
    sid = read.keeper(conn, args.source)
    conn.close()
    path = read.speaker_map_path(sid)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"speakers": []}
    for item in args.set or []:
        name, _, role = item.partition("=")
        if not name.strip():
            print(f"--set needs 'Name=role', got {item!r}", file=sys.stderr)
            return 2
        data["speakers"] = [s for s in data["speakers"] if s["name"] != name.strip()]
        data["speakers"].append({"name": name.strip(), "role": role.strip()})
    for name in args.remove or []:
        data["speakers"] = [s for s in data["speakers"] if s["name"] != name]
    if args.note is not None:
        data["note"] = args.note
    if args.set or args.remove or args.note is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data["source_id"], data["updated_at"] = sid, db.utc_now()
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(data, ensure_ascii=False, indent=1))
    print("\n".join(read.speaker_lines(read.speaker_map(sid))) or "no speaker map", file=sys.stderr)
    return 0


def cmd_queue_add(args: argparse.Namespace) -> int:
    """Add pages (live URLs or Wayback captures) to the source queue; existing sources stay as they are."""
    urls = list(args.urls or [])
    if args.file:
        urls += [line.strip() for line in args.file.read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
    if not urls:
        print("give URLs or --file", file=sys.stderr)
        return 2
    conn = db.connect(args.db)
    db.init_db(conn)
    added = queue_import.add_urls(conn, urls, origin=args.origin or f"manual-{time.strftime('%Y-%m-%d')}")
    conn.close()
    print(json.dumps({k: v for k, v in added.items() if k != "targets"}, indent=2, ensure_ascii=False))
    return 0


def cmd_fingerprints(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_db(conn)
    if not args.report_only:
        counts = fingerprints.scan(conn, again=args.again, source_ids=args.source,
                                   log=lambda line: print(line, flush=True))
        print(json.dumps(counts, indent=2))
    if args.queue_sites:
        queued = fingerprints.queue_sites(conn, skip=set(args.skip_site or []), origin=args.origin)
        print(json.dumps({k: v for k, v in queued.items() if k not in ("targets", "sites")}, indent=2))
        for site, info in queued["sites"].items():
            print(f"  {site}: {', '.join(info['urls'])}  [{'; '.join(info['why'])}]")
    path = fingerprints.write_report(conn)
    conn.close()
    print(f"report: {path}")
    return 0


def cmd_titles(args: argparse.Namespace) -> int:
    from .config import load_models_config
    conn = db.connect(args.db)
    db.init_db(conn)
    client = role = None
    if not args.no_model:
        cfg = load_models_config()
        client, role = cfg.client(), cfg.role(titles.ROLE)
    if args.reissue:
        if client is None:
            raise SystemExit("--reissue needs the model (drop --no-model)")
        result = titles.reissue(conn, client=client, role=role, source_ids=args.source, limit=args.limit,
                                dry_run=args.dry_run, log=lambda line: print(line, flush=True))
        conn.close()
        print(json.dumps({"runs": result["runs"], "counts": result["counts"]}, indent=2))
        print(f"report: {titles.write_reissue_report(result, dry_run=args.dry_run)}")
        return 0
    result = titles.repair(conn, client=client, role=role, source_ids=args.source, exclude=set(args.exclude),
                           limit=args.limit,
                           dry_run=args.dry_run, log=lambda line: print(line, flush=True))
    conn.close()
    print(json.dumps({"runs": result["runs"], "counts": result["counts"]}, indent=2))
    print(f"report: {titles.write_report(result, dry_run=args.dry_run)}")
    return 0


def cmd_authors(args: argparse.Namespace) -> int:
    from . import authors
    conn = db.connect(args.db)
    db.init_db(conn)
    result = authors.assign(conn, source_ids=args.source, again=args.again, dry_run=args.dry_run,
                            log=lambda line: print(line, flush=True))
    conn.close()
    print(json.dumps({"runs": result["runs"], "counts": result["counts"]}, indent=2))
    print(f"report: {authors.write_report(result, dry_run=args.dry_run)}")
    return 0


def cmd_printed(args: argparse.Namespace) -> int:
    from . import printed
    conn = db.connect(args.db)
    db.init_db(conn)
    result = printed.run(conn, source_ids=args.source, dry_run=args.dry_run, log=lambda line: print(line, flush=True))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    report = printed.write_report(result, args.report, dry_run=args.dry_run, conn=None if args.dry_run else conn)
    again = printed.write_read_again(result, args.read_again or paths.reports_dir() /
                                     f"printed-read-again-{stamp}{'-dry' if args.dry_run else ''}.txt")
    conn.close()
    print(json.dumps({"runs": result["runs"], "counts": result["counts"], "read_again": len(result["read_again"])},
                     indent=2))
    print(f"report: {report}\nread again: {again}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m archive")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import-queue", help="copy the old source queue into source/source_target")
    p.add_argument("--queue", type=Path, default=paths.OLD_QUEUE, help="old source_queue.db (opened read-only)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--dry-run", action="store_true", help="import into memory only and report")
    p.set_defaults(func=cmd_import_queue)

    p = sub.add_parser("preserve", help="fetch pending targets, then index their text")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--limit", type=int)
    p.add_argument("--kind", action="append", help="only this kind_hint (repeatable)")
    p.add_argument("--target", action="append", help="only this target id (repeatable)")
    p.add_argument("--retry-failed", action="store_true", help="also retry targets that failed before")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--no-youtube-captions", action="store_true",
                   help="skip YouTube captions (served from /api/, which robots.txt disallows)")
    p.add_argument("--captions-backlog", action="store_true",
                   help="only fetch YouTube captions that earlier runs skipped")
    p.add_argument("--no-index", action="store_true", help="fetch only")
    p.add_argument("--pilot", type=int, metavar="N", help="a stratified sample of N pending targets")
    p.add_argument("--seed", type=int, default=1, help="random seed for --pilot")
    p.set_defaults(func=cmd_preserve)

    p = sub.add_parser("index", help="extract text, cut passages, detect language for stored versions")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--limit", type=int)
    p.add_argument("--retry-failed", action="store_true")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("ocr", help="OCR scanned PDFs (needs_ocr) into a new copy of each source, then index it")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", help="only this source (repeatable)")
    p.add_argument("--limit", type=int)
    p.add_argument("--dry-run", action="store_true", help="list the scans, change nothing")
    p.add_argument("--redo-poor", action="store_true",
                   help="read again, every page re-rendered, the scans whose OCR copy has little or garbled text")
    p.add_argument("--check-layers", action="store_true",
                   help="read-only: score each scanned PDF's own old text layer against Tesseract's reading of sample"
                        " pages (rule ocr-layers/v1); a report and two sources files")
    p.add_argument("--redo-layers", action="store_true",
                   help="a fresh OCR copy of the chosen sources' old layers that the rule sends to OCR; the layer is"
                        " then read from it (superseded_by_ocr)")
    p.add_argument("--sources-file", type=Path, metavar="FILE", help="with --check-layers or --redo-layers: source ids")
    p.add_argument("--undo", metavar="DECISION_ID", help="take out the fresh OCR copy this decision stored")
    p.add_argument("--reason", help="with --undo: why")
    p.add_argument("--actor", default="sergio", help="with --undo: researcher id")
    p.set_defaults(func=cmd_ocr)

    p = sub.add_parser("transcribe", help="vision copies of hard pages: two models copy each page, software compares"
                                          " them; a new copy of each source (docs/TRANSCRIBE.md)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--candidates", action="store_true",
                   help="read-only: rank the scans and images that need vision, with pages and hours")
    p.add_argument("--source", action="append", help="this source (repeatable)")
    add_selection_arguments(p)
    p.add_argument("--dry-run", action="store_true", help="list the versions, pages and hours; change nothing")
    p.add_argument("--prompt", default="transcribe-v2")
    p.add_argument("--undo", metavar="DECISION_ID", help="take out the vision copy this decision stored")
    p.add_argument("--reason", help="with --undo: why")
    p.add_argument("--actor", default="sergio", help="with --undo: researcher id")
    p.add_argument("--apply-review", action="store_true",
                   help="record the verdicts in data/review/transcription/verdicts/")
    p.add_argument("--reviewer", help="with --apply-review: the researcher who ruled (default: the review model in"
                                      " config, for a Claude Code session)")
    p.add_argument("--read-again", type=Path, metavar="FILE",
                   help="read-only: write the sources whose vision copy or fresh OCR copy changed since their last reading to FILE"
                        " (for read --again --sources-file FILE)")
    p.set_defaults(func=cmd_transcribe, testset=False)

    p = sub.add_parser("report", help="gate figure, targets by kind, failures by domain")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("attach-pdfs", help="attach the researcher's own PDFs to their sources")
    p.add_argument("folder", type=Path, help="folder of PDFs (searched recursively, only read);"
                   " with --to, one PDF or Word file")
    p.add_argument("--to", metavar="URL", help="attach the one file to the source queued under this URL")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--dry-run", action="store_true", help="show the matches, attach nothing")
    p.set_defaults(func=cmd_attach_pdfs)

    p = sub.add_parser("seed", help="load seed vocabularies, entities and merge decisions")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.set_defaults(func=cmd_seed)

    p = sub.add_parser("registry-twins", help="attach reader-made records to the curated record of the same name"
                                              " and kind, as recorded decisions (rule registry-twins/v1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--dry-run", action="store_true", help="list the attachments and the held names, change nothing")
    p.add_argument("--undo", metavar="DECISION_ID", help="reverse one attachment (its merge and later attaches)")
    p.add_argument("--reason", help="with --undo: why")
    p.add_argument("--actor", default="sergio", help="with --undo: researcher id")
    p.set_defaults(func=cmd_registry_twins)

    p = sub.add_parser("match", help="exact matching of seed labels across all passages, then the acronym check (D34)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--no-acronyms", action="store_true", help="skip the acronym check after matching")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("recheck", help="flag stored pages that today's detection calls bot checks")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_recheck)

    p = sub.add_parser("dedupe", help="merge sources that are the same work (YouTube id, DOI) as recorded decisions")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--dry-run", action="store_true", help="list the merges, change nothing")
    p.add_argument("--undo", metavar="DECISION_ID", help="reverse one merge decision")
    p.add_argument("--reason", help="with --undo: why")
    p.add_argument("--actor", default="sergio", help="with --undo: researcher id")
    p.set_defaults(func=cmd_dedupe)

    p = sub.add_parser("testset", help="Phase 3 test set: prepare sources, show text, score results")
    p.add_argument("action", choices=["prepare", "show", "score"])
    p.add_argument("key", nargs="?", help="entry key (for show)")
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--package", type=Path, default=testset.PACKAGE_ROOT, help="Transfer package folder")
    p.add_argument("--no-fetch", action="store_true", help="prepare: queue and attach only")
    p.add_argument("--grep", help="show: only passages containing this text")
    p.add_argument("--width", type=int, help="show: cut each passage to this many characters")
    p.add_argument("--split", choices=["dev", "holdout"],
                   help="show, score: dev is the default; holdout only for a session that has never tuned")
    p.add_argument("--judgements", type=Path, help="score: verdicts for judged expectations (JSON)")
    p.add_argument("--tags", type=Path, help="score: the tag and excerpt expectations in this file instead")
    p.add_argument("--tagger", help="score --tags: one tagger's own proposals (model name) instead of what both agree on")
    p.set_defaults(func=cmd_testset)

    p = sub.add_parser("read", help="Phase 3: local model reads sources; software locates the quotes")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", help="source id (repeatable)")
    p.add_argument("--testset", action="store_true", help="read the test-set sources")
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--split", choices=["dev", "holdout"], help="with --testset: one split only")
    p.add_argument("--entry", action="append", help="with --testset: only this entry key (repeatable)")
    p.add_argument("--prompt", default=read.DEFAULT_PROMPT, help="prompt version (file in prompts/)")
    p.add_argument("--chunk-chars", type=int, default=read.DEFAULT_CHUNK_CHARS)
    p.add_argument("--again", action="store_true", help="read even if already read with this prompt")
    p.add_argument("--dry-run", action="store_true", help="show sections and the first prompt; no model call")
    p.add_argument("--status", action="store_true", help="show runs in progress; exit 1 if one has stalled")
    p.add_argument("--both", action="store_true",
                   help="read with the reading and reading_second models, then reconcile (batch by batch)")
    p.add_argument("--batch", type=int, default=25, help="with --both: sources per batch")
    p.add_argument("--model-role", default="reading",
                   help="use this role's model (config/models.yaml: audit, trial_…) with the reading settings")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_read)

    p = sub.add_parser("reconcile", help="compare the two models' readings; write the difficulties report")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--all", action="store_true", help="every source with a reading")
    p.add_argument("--report-only", action="store_true", help="write the difficulties report, change nothing")
    p.add_argument("--no-rules", action="store_true", help="compare the readings only; skip the relation rules")
    p.add_argument("--roles", nargs=2, metavar=("FIRST", "SECOND"), default=["reading", "reading_second"],
                   help="the two reading roles to compare, the first as primary; other roles only on a copy "
                        "(a reader trial: --roles trial_… reading_second --db data/scratch/…)")
    p.set_defaults(func=cmd_reconcile)

    p = sub.add_parser("tag", help="two taggers label the readers' statements and mark excerpts; then compare")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--entry", action="append", help="with --testset: only this entry key")
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--prompt", default=tag.DEFAULT_PROMPT, help="prompt version (docs/TAGGING.md: trials)")
    p.add_argument("--again", action="store_true", help="tag sources already tagged with this prompt")
    p.add_argument("--batch", type=int, default=25, help="sources per batch (both taggers, then compare)")
    p.add_argument("--one", action="store_true", help="the first tagger only (trials)")
    p.add_argument("--actor-rules", action="store_true",
                   help="apply the actor rules (actors/v2) before comparing; always on from tag-v4")
    p.add_argument("--rules-only", action="store_true",
                   help="no model: apply the actor rules to the stored tags, then compare again")
    p.add_argument("--dry-run", action="store_true", help="show what would be tagged and the first section")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_tag)

    p = sub.add_parser("stance", help="the stance pass: two models answer position and ban; rule stance/v1 (D1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--entry", action="append", help="with --testset: only this entry key")
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--prompt", default="stance-v1")
    p.add_argument("--models", choices=["both", "first", "second"], default="both",
                   help="which stance model answers (roles stance and stance_second)")
    p.add_argument("--again", action="store_true", help="answer statements already answered with this prompt")
    p.add_argument("--batch", type=int, default=100, help="sources per batch (both models, then the rule)")
    p.add_argument("--rule-only", action="store_true", help="no model: apply rule stance/v1 to the stored answers")
    p.add_argument("--no-rule", action="store_true", help="record the answers only")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_stance)

    p = sub.add_parser("definitions", help="the reading pair copies the terms a text defines; rule definitions/v1 (D32)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--entry", action="append", help="with --testset: only this entry key")
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--prompt", default="definitions-v1")
    p.add_argument("--models", choices=["both", "first", "second"], default="both",
                   help="which reader reads (roles definitions and definitions_second)")
    p.add_argument("--again", action="store_true", help="read sources already read with this prompt")
    p.add_argument("--batch", type=int, default=100, help="sources per batch (both readers, then the comparison)")
    p.add_argument("--compare-only", action="store_true", help="no model: compare the stored readings (rule definitions/v1)")
    p.add_argument("--no-compare", action="store_true", help="record the readings only")
    p.add_argument("--report-only", action="store_true", help="write the report from what is stored")
    p.add_argument("--kind", action="store_true",
                   help="ask both readers whether each stored explanation defines its term or names it a form of "
                        "something else (prompt definitions-kind-v1), then apply rule definitions/kind-v1")
    p.add_argument("--kind-rule-only", action="store_true", help="no model: apply rule definitions/kind-v1 to the answers")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_definitions)

    p = sub.add_parser("acronyms", help="pairs the sources spell out; check every acronym match, hold the doubtful (rule acronyms/v1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--check-only", action="store_true", help="use the stored pairs; do not scan the passages again")
    p.add_argument("--no-hold", action="store_true", help="judge and report; hold or release nothing")
    p.add_argument("--report-only", action="store_true", help="no changes at all: judge and write the report")
    p.set_defaults(func=cmd_acronyms)

    p = sub.add_parser("credits", help="credit lines a source gives for itself ('adapted with permission from …'), "
                                       "no model (rule credits/v1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--read", action="store_true", help="every source with a succeeded reading")
    p.add_argument("--dry-run", action="store_true", help="list what would be recorded; change nothing")
    p.add_argument("--undo", metavar="RUN_ID", help="reject every record a credits run proposed")
    p.add_argument("--reason", help="with --undo: why")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_credits)

    p = sub.add_parser("notes", help="the note a marker '[3]' after a reader's statement points at, and the work "
                                     "it names; no model (rule notes/v1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--read", action="store_true", help="every source with a succeeded reading")
    p.add_argument("--dry-run", action="store_true", help="list what would be recorded; change nothing")
    p.add_argument("--undo", metavar="RUN_ID", help="reject every record a notes run proposed")
    p.add_argument("--reason", help="with --undo: why")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_notes)

    p = sub.add_parser("names", help="names in one source: a cut or first name joins the one full name it begins; "
                                     "a document's authors, one authorship relation each; no model (rule names/v1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--read", action="store_true", help="every source with a succeeded reading")
    p.add_argument("--parts", default="speakers,authorship", help="speakers, authorship or both (comma-separated)")
    p.add_argument("--dry-run", action="store_true", help="report what would change; change nothing")
    p.add_argument("--as-written", action="store_true", help="list every standing join with the name as written")
    p.add_argument("--undo", metavar="RUN_ID", help="reverse one names run")
    p.add_argument("--reason", help="with --undo: why")
    p.add_argument("--actor", default="sergio", help="with --undo: who undoes it (default sergio, his ruling; "
                                                     "another id, such as a Claude model's, is a model decision)")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_names)

    p = sub.add_parser("citations", help="a statement carrying a citation is spoken by the cited work; entries of a "
                                         "reference list become cites records; no model (rule citations/v1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--read", action="store_true", help="every source with a succeeded reading")
    p.add_argument("--dry-run", action="store_true", help="report what would change; change nothing")
    p.add_argument("--undo", metavar="RUN_ID", help="reverse one citations run")
    p.add_argument("--reason", help="with --undo: why")
    p.add_argument("--actor", default="sergio", help="with --undo: who undoes it (default sergio, his ruling; "
                                                     "another id, such as a Claude model's, is a model decision)")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_citations)

    p = sub.add_parser("relook", help="look again, under relations/v2, at the relations v1 rejected as not a name "
                                      "(web addresses, titles in references; W7)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", help="only these sources (default: all)")
    p.add_argument("--dry-run", action="store_true", help="report what would be reopened; change nothing")
    p.add_argument("--undo", metavar="RUN_ID", help="reverse one relook run")
    p.add_argument("--reason", help="with --undo: why")
    p.add_argument("--actor", default="sergio", help="with --undo: who undoes it (default sergio, his ruling; "
                                                     "another id, such as a Claude model's, is a model decision)")
    p.set_defaults(func=cmd_relook)

    p = sub.add_parser("check", help="a third model checks the agreed excerpts and 'uses' tags (yes/no + words)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append")
    p.add_argument("--testset", action="store_true")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--entry", action="append", help="with --testset: only this entry key")
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--prompt", default="check-v2")
    p.add_argument("--model-role", default="checking", help="role in config/models.yaml (trial_* on a copy only)")
    p.add_argument("--decoys", action="store_true", help="also ask about a label each item was not given (trials)")
    p.add_argument("--held", action="store_true", help="also check what only one tagger gave (trials)")
    p.add_argument("--schemes", nargs="+", choices=["cluster", "practice", "tactic"],
                   help="which agreed 'uses' tags to ask about (default: practice; excerpts are always checked)")
    p.add_argument("--items", type=Path, help="trials: check these records only, JSON {\"tag\": [ids], \"asset\": [ids]}")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("review", help="the review queue: packets for disputed and held records, verdicts, undo")
    p.add_argument("action", choices=["prepare", "apply", "status", "undo", "candidates"])
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--folder", type=Path, help="queue folder (default data/review)")
    p.add_argument("--source", action="append", help="with prepare: only this source")
    p.add_argument("--testset", action="store_true", help="with prepare: the test-set sources")
    p.add_argument("--split", choices=["dev", "holdout"])
    p.add_argument("--file", type=Path, default=paths.REPO_ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--sample-agreed", type=int, default=0, metavar="N",
                   help="with prepare: also N packets for random tags both taggers agree on (to measure their error rate)")
    p.add_argument("--sample-only", action="store_true",
                   help="with prepare and --sample-agreed: only the sample packets, in a folder of their own for blind "
                        "reviewers (nothing else is written or dropped)")
    p.add_argument("--seed", type=int, default=0, help="with prepare: seed for the A/B order and the sample")
    p.add_argument("--reviewer", help="with apply: the reviewing model's name (default: review.model in the config)")
    p.add_argument("--run", help="with undo: the review run to reverse")
    p.add_argument("--reason", help="with undo: why")
    p.add_argument("--actor", default="sergio", help="with undo: researcher id")
    add_selection_arguments(p)
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("speakers", help="who speaks in a recording without speaker labels (shown to the readers)")
    p.add_argument("source", help="source id")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--set", action="append", metavar="NAME=ROLE", help="add or change a speaker, e.g. 'Jane Doe=host'")
    p.add_argument("--remove", action="append", metavar="NAME", help="remove a speaker")
    p.add_argument("--note", help="a note for the readers (e.g. 'the host tells her own story at 12:00')")
    p.set_defaults(func=cmd_speakers)

    p = sub.add_parser("serve", help="the researcher interface: a local web app on 127.0.0.1 (S7)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--folder", type=Path, help="review folder (default data/review)")
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--origin", action="append", metavar="URL",
                   help="another address the pages are opened at, e.g. the Tailscale one; saves from it are accepted")
    p.add_argument("--training-page", metavar="INDEX_HTML",
                   help="the training-data review page (D35), served at /training-data/; corpora in sites.json beside it")
    p.add_argument("--training-sheet", metavar="SHEET", help="its review sheet, where the ticks are saved")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("queue-add", help="add pages (live URLs or Wayback captures) to the source queue")
    p.add_argument("urls", nargs="*", help="URLs to add")
    p.add_argument("--file", type=Path, help="a file with one URL per line (# starts a comment)")
    p.add_argument("--origin", help="where they came from (kept as their reference), e.g. 'fingerprints-2026-11-11'")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.set_defaults(func=cmd_queue_add)

    p = sub.add_parser("fingerprints", help="identifiers in page code shared by several sites (no model)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", help="scan only this source (repeatable)")
    p.add_argument("--again", action="store_true", help="scan pages already scanned by this scanner version")
    p.add_argument("--report-only", action="store_true", help="write the report without scanning")
    p.add_argument("--queue-sites", action="store_true", help="add the home pages of clustered sites to the queue")
    p.add_argument("--skip-site", action="append", help="with --queue-sites: leave this site out (repeatable)")
    p.add_argument("--origin", help="with --queue-sites: reference for the queued pages")
    p.set_defaults(func=cmd_fingerprints)

    p = sub.add_parser("titles", help="repair missing and poor source titles (page code, then first page by model)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", help="only this source (repeatable)")
    p.add_argument("--limit", type=int, help="at most N poor titles")
    p.add_argument("--no-model", action="store_true", help="page code only; no model call")
    p.add_argument("--exclude", action="append", default=[],
                   help="leave this source out (e.g. a domain now used by someone else); repeatable")
    p.add_argument("--reissue", action="store_true",
                   help="read again the first pages whose publisher title-v1 set (issuer and authors apart)")
    p.add_argument("--dry-run", action="store_true", help="report what would change; write nothing")
    p.set_defaults(func=cmd_titles)

    p = sub.add_parser("authors", help="set source authors from DOI records, page code and first pages")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", help="only this source (repeatable)")
    p.add_argument("--again", action="store_true", help="also sources that have an author (never a researcher's)")
    p.add_argument("--dry-run", action="store_true", help="report what would change; write nothing")
    p.set_defaults(func=cmd_authors)

    p = sub.add_parser("printed", help="dates, authors and publishers the sources print, as drafts (rule printed/v1)")
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", help="only this source (repeatable)")
    p.add_argument("--dry-run", action="store_true", help="report what would change; write nothing")
    p.add_argument("--report", type=Path, help="the report (default data/reports/printed-STAMP.md)")
    p.add_argument("--read-again", type=Path, help="the sources whose author changed and were read before"
                                                     " (default data/reports/printed-read-again-STAMP.txt)")
    p.set_defaults(func=cmd_printed)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
