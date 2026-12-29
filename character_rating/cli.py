"""Command Line Interface for the Character Rating System."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure root package is importable when executed directly
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_rating.service import RatingService


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Character Preference Rating System (Bradley-Terry & Davidson Model)"
    )
    parser.add_argument(
        "--db",
        default="data/characters.db",
        help="Path to SQLite database file (default: data/characters.db)",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Command: import-collection
    p_import = subparsers.add_parser("import-collection", help="Import a character collection JSON file")
    p_import.add_argument("file", help="Path to collection JSON file")
    p_import.add_argument(
        "--replace",
        action="store_true",
        default=False,
        help="Replace existing collection and wipe comparison history instead of merging",
    )
    p_import.add_argument(
        "--initial-active",
        type=int,
        default=None,
        help="Optional count of initially active items (rest queued in backlog)",
    )

    # Command: import-mal-xml
    p_mal = subparsers.add_parser("import-mal-xml", help="Import a MyAnimeList watched.xml file sorted by popularity")
    p_mal.add_argument("file", help="Path to MyAnimeList XML file")
    p_mal.add_argument(
        "--initial-active",
        type=int,
        default=25,
        help="Initial number of active anime (default: 25, <=0 activates all)",
    )
    p_mal.add_argument(
        "--replace",
        action="store_true",
        default=False,
        help="Replace existing collection and wipe comparison history instead of merging",
    )
    p_mal.add_argument(
        "--no-fetch",
        action="store_true",
        default=False,
        help="Do not query remote APIs for entries missing from local cache",
    )

    # Command: admit
    p_admit = subparsers.add_parser("admit", help="Admit the next N queued items into the active pool")
    p_admit.add_argument("count", type=int, nargs="?", default=10, help="Number of queued items to admit (default: 10)")

    # Command: export-collection
    p_export = subparsers.add_parser("export-collection", help="Export updated collection JSON with Rating attribute")
    p_export.add_argument("output", help="Path to save exported JSON")
    p_export.add_argument("--active", action="store_true", default=True, help="Set Rating groupConfig active")

    # Command: export-archive
    p_arch_exp = subparsers.add_parser("export-archive", help="Export complete system data archive")
    p_arch_exp.add_argument("output", help="Path to save system archive JSON")

    # Command: restore-archive
    p_arch_res = subparsers.add_parser("restore-archive", help="Restore database from system archive")
    p_arch_res.add_argument("file", help="Path to archive JSON file")

    # Command: rankings
    p_rank = subparsers.add_parser("rankings", help="Display current character rankings")
    p_rank.add_argument("--sort", default="rating", choices=["rating", "raw_score", "name", "comparisons"], help="Sort field")

    # Command: diagnostics
    subparsers.add_parser("diagnostics", help="Display model diagnostics and coverage statistics")

    # Command: compare (interactive terminal comparisons)
    subparsers.add_parser("compare", help="Run interactive pairwise comparisons in the terminal")

    # Command: recalculate
    subparsers.add_parser("recalculate", help="Trigger Bayesian model recalculation")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    service = RatingService(db_path=args.db)

    if args.command == "import-collection":
        file_path = Path(args.file)
        if not file_path.exists():
            print(f"Error: File '{file_path}' does not exist.", file=sys.stderr)
            sys.exit(1)
        content = file_path.read_text(encoding="utf-8")
        res = service.import_collection_json(
            content,
            replace=args.replace,
            initial_active_count=args.initial_active,
        )
        print(
            f"Import complete: {res['characters_inserted']} inserted, "
            f"{res['characters_updated']} updated "
            f"({res['total_active_characters']} active, {res.get('queued_characters', 0)} queued)."
        )
        if res["warnings"]:
            print("Warnings:")
            for w in res["warnings"]:
                print(f"  - {w}")

    elif args.command == "import-mal-xml":
        file_path = Path(args.file)
        if not file_path.exists():
            print(f"Error: File '{file_path}' does not exist.", file=sys.stderr)
            sys.exit(1)
        content = file_path.read_text(encoding="utf-8")
        init_active = args.initial_active if args.initial_active and args.initial_active > 0 else None
        res = service.import_mal_xml(
            content,
            initial_active_count=init_active,
            replace=args.replace,
            fetch_missing=not args.no_fetch,
        )
        print(
            f"MAL XML import complete ({res['total_mal_entries']} entries): "
            f"{res['characters_inserted']} inserted, {res['characters_updated']} updated "
            f"({res['total_active_characters']} active, {res.get('queued_characters', 0)} queued)."
        )
        # Synchronously cache images for active pool items before CLI exits
        cached_cnt = 0
        for cid in service.db.get_character_ids():
            if service.ensure_character_image_cached(cid):
                cached_cnt += 1
        print(f"Cached {cached_cnt}/{res['total_active_characters']} active cover images locally.")

    elif args.command == "admit":
        res = service.admit_next_items(count=args.count)
        ps = res["pool_status"]
        print(
            f"Admitted {res['admitted_count']} item(s). "
            f"Active: {ps['active_count']}, Queued: {ps['queued_count']}."
        )
        for it in res["admitted_items"]:
            service.ensure_character_image_cached(it["id"])
            print(f"  + {it['name']} ({it['id']})")

    elif args.command == "export-collection":
        out_path = Path(args.output)
        content = service.export_collection_json(group_config_rating_active=args.active)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"Exported updated collection JSON to '{out_path}'.")

    elif args.command == "export-archive":
        out_path = Path(args.output)
        archive_str = service.export_system_archive()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(archive_str, encoding="utf-8")
        print(f"Exported complete system archive to '{out_path}'.")

    elif args.command == "restore-archive":
        file_path = Path(args.file)
        if not file_path.exists():
            print(f"Error: File '{file_path}' not found.", file=sys.stderr)
            sys.exit(1)
        content = file_path.read_text(encoding="utf-8")
        res = service.restore_system_archive(content)
        print(f"Restore complete: {res['characters_restored']} characters, {res['comparisons_restored']} comparisons, {res['snapshots_restored']} snapshots.")

    elif args.command == "rankings":
        rankings = service.get_rankings(sort_by=args.sort)
        if not rankings:
            print("No characters found in database.")
            return

        header = f"{'Rank':<5} {'Character':<30} {'Raw Score (θ)':<15} {'Rating':<12} {'95% CI':<18} {'Comps (W-L-T)'}"
        print("=" * len(header))
        print(header)
        print("=" * len(header))

        prec = service.config.rating_precision
        for r in rankings:
            r_str = f"{r['display_rating']:.{prec}f}" if not r["is_provisional"] else "Provisional"
            ci_str = f"[{r['rating_ci_lower']:.{prec}f} – {r['rating_ci_upper']:.{prec}f}]"
            wlt = f"{r['comparisons_count']} ({r['wins_count']}-{r['losses_count']}-{r['ties_count']})"
            name_trunc = r["name"][:28]
            print(f"{r['rank']:<5} {name_trunc:<30} {r['raw_score']:<15.3f} {r_str:<12} {ci_str:<18} {wlt}")
        print("=" * len(header))

    elif args.command == "diagnostics":
        diag = service.get_diagnostics()
        print("\n--- Model Diagnostics & Graph Coverage ---")
        print(f"Characters (Active):   {diag['character_count']}")
        pool_counts = diag.get("pool_counts") or {}
        if pool_counts.get("queued", 0) > 0:
            print(f"Queued in Backlog:     {pool_counts['queued']}")
        print(f"Total Comparisons:     {diag['total_comparisons']} ({diag['total_wins']} wins, {diag['total_ties']} ties, {diag['total_skips']} skips)")
        print(f"Unique Pairs Compared: {diag['unique_pairs_compared']} / {diag['possible_pairs']} ({diag['pair_coverage_ratio']*100:.1f}%)")
        print(f"Connected Components:  {diag['connected_components_count']}")
        print(f"Log-Likelihood:        {diag['log_likelihood']:.2f}")
        print(f"AIC / BIC:             {diag['aic']:.2f} / {diag['bic']:.2f}")
        print(f"Converged:             {diag['converged']} in {diag['iterations']} iterations (grad norm: {diag['gradient_norm']:.2e})")
        print(f"Rating Mean / Median:  {diag['rating_mean']:.2f} / {diag['rating_median']:.2f} (std: {diag['rating_std']:.2f})")
        print("------------------------------------------\n")

    elif args.command == "recalculate":
        snap = service.recalculate(create_snapshot=True)
        print(f"Model recalculated. Snapshot v{snap.version} created.")

    elif args.command == "compare":
        print("\n--- Interactive Terminal Comparisons ---")
        print("Options: [1] First, [2] Second, [3/t] Equally liked (Tie), [s] Skip, [q] Quit\n")

        while True:
            pair_data = service.get_next_pair()
            if not pair_data:
                print("No pairs available for comparison.")
                break

            c1 = pair_data["char1"]
            c2 = pair_data["char2"]

            print(f"\nWhich character do you like more?")
            print(f"  [1] {c1['name']} ({c1.get('attributes', {}).get('Series', 'Unknown')})")
            print(f"  [2] {c2['name']} ({c2.get('attributes', {}).get('Series', 'Unknown')})")
            print(f"  [3] Equally liked (Tie)")
            print(f"  [s] Skip")
            print(f"  [q] Quit")

            choice = input("Your choice: ").strip().lower()
            if choice == "q":
                break
            elif choice == "1":
                service.record_comparison(c1["id"], c2["id"], "char1")
                print(f"Recorded: {c1['name']} preferred.")
            elif choice == "2":
                service.record_comparison(c1["id"], c2["id"], "char2")
                print(f"Recorded: {c2['name']} preferred.")
            elif choice in ("3", "t"):
                service.record_comparison(c1["id"], c2["id"], "tie")
                print("Recorded: Equal preference (Tie).")
            elif choice == "s":
                service.record_comparison(c1["id"], c2["id"], "skip")
                print("Skipped pair.")
            else:
                print("Invalid choice, skipping.")


if __name__ == "__main__":
    main()
