#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path

from metadata_remover.cleaner import clean_image, clean_video, verify_clean
from metadata_remover.formatters import format_removal_table, format_table
from metadata_remover.metadata import extract_gps_location, read_metadata
from metadata_remover.utils import check_tools, collect_files


def parse_args():
    parser = argparse.ArgumentParser(
        description="Read or remove metadata from images and videos."
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    read_parser = subparsers.add_parser("read", help="Display metadata from files")
    read_parser.add_argument("input", help="Directory (or file) to inspect")
    read_parser.add_argument("--json", action="store_true", help="Output as JSON")

    clean_parser = subparsers.add_parser("clean", help="Remove metadata from files")
    clean_parser.add_argument("input", help="Directory (or file) to process")
    clean_parser.add_argument("-o", "--output", help="Output directory (default: <input>_clean)")
    clean_parser.add_argument("--dry-run", action="store_true", help="Simulate without writing")
    clean_parser.add_argument("-v", "--verbose", action="store_true", help="Per-file logging")
    clean_parser.add_argument("--verify", action="store_true", help="Re-inspect copies and report residual metadata")
    clean_parser.add_argument("--report", action="store_true", help="Show table of metadata removed from each file")

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        sys.exit(0)
    return args


def print_summary(stats):
    print()
    print(f"  \u2714 Images cleaned: {stats['images_cleaned']}")
    print(f"  \u2714 Videos cleaned: {stats['videos_cleaned']}")

    skip_parts = []
    if stats["unsupported"] > 0:
        skip_parts.append(f"{stats['unsupported']} unsupported")
    if stats["missing_tool"] > 0:
        skip_parts.append(f"{stats['missing_tool']} missing tool")
    skip_detail = f"  ({', '.join(skip_parts)})" if skip_parts else ""
    print(f"  \u23ed Skipped:          {stats['skipped']}{skip_detail}")
    print(f"  \u2716 Errors:           {stats['errors']}")
    if stats.get("total_fields_removed", 0) > 0:
        print(f"  \U0001F4CA Total metadata fields removed: {stats['total_fields_removed']}")
    print(f"  \U0001F4C1 Output: {stats['output_dir']}")
    print()


def main_clean(args):
    input_path = Path(args.input).resolve()

    if not input_path.exists():
        print(f"Error: '{args.input}' does not exist.", file=sys.stderr)
        return 2

    if args.output:
        output_path = Path(args.output).resolve()
    else:
        output_path = Path(str(input_path) + "_clean")

    input_real = os.path.realpath(str(input_path))
    output_real = os.path.realpath(str(output_path))

    if input_real == output_real:
        print("Error: output directory must be different from the input.", file=sys.stderr)
        print(f"  Path: {input_real}", file=sys.stderr)
        return 2

    if input_real.startswith(output_real + os.sep):
        print("Error: output directory cannot be a parent of input.", file=sys.stderr)
        print(f"  Input:  {input_real}", file=sys.stderr)
        print(f"  Output: {output_real}", file=sys.stderr)
        return 2

    tools = check_tools()

    if not tools["exiftool"]:
        print("WARNING: exiftool not found. Images will be skipped.")
        print("  Install with: brew install exiftool")
        print()
    if not tools["ffmpeg"]:
        print("WARNING: ffmpeg not found. Videos will be skipped.")
        print("  Install with: brew install ffmpeg")
        print()
    if not tools["ffprobe"]:
        if args.verify:
            print("WARNING: ffprobe not found. Video verification will not work.")
            print("  Install with: brew install ffmpeg  (includes ffprobe)")
            print()

    files = collect_files(input_path)

    stats = {
        "images_cleaned": 0,
        "videos_cleaned": 0,
        "skipped": 0,
        "unsupported": 0,
        "missing_tool": 0,
        "errors": 0,
        "output_dir": str(output_path),
        "total_fields_removed": 0,
    }

    for src, category in files:
        src_resolved = os.path.realpath(str(src))

        if src_resolved.startswith(output_real + os.sep) or src_resolved == output_real:
            continue

        if src.name.endswith("_original"):
            continue

        if category == "unsupported":
            stats["skipped"] += 1
            stats["unsupported"] += 1
            if args.verbose:
                print(f"  SKIP (unsupported): {src}")
            continue

        if category == "image" and not tools["exiftool"]:
            stats["skipped"] += 1
            stats["missing_tool"] += 1
            if args.verbose:
                print(f"  SKIP (exiftool missing): {src}")
            continue

        if category == "video" and not tools["ffmpeg"]:
            stats["skipped"] += 1
            stats["missing_tool"] += 1
            if args.verbose:
                print(f"  SKIP (ffmpeg missing): {src}")
            continue

        if input_path.is_file():
            dst = output_path / src.name
        else:
            rel = src.relative_to(input_path)
            dst = output_path / rel

        if args.dry_run:
            print(f"  WOULD CLEAN: {src} -> {dst}")
            if category == "image":
                stats["images_cleaned"] += 1
            else:
                stats["videos_cleaned"] += 1
            continue

        try:
            dst.parent.mkdir(parents=True, exist_ok=True)

            pre_metadata = None
            if args.report or args.verbose:
                try:
                    pre_metadata = read_metadata(src, category)
                except Exception:
                    pass

            if args.verbose:
                print(f"  CLEANING: {src} -> {dst}")

            if category == "image":
                clean_image(src, dst)
                stats["images_cleaned"] += 1
            else:
                clean_video(src, dst)
                stats["videos_cleaned"] += 1

            if pre_metadata and (args.report or args.verbose):
                print(format_removal_table(src, pre_metadata))
                stats["total_fields_removed"] += len(pre_metadata)

            if args.verify:
                residual = verify_clean(dst, category, tools)
                if residual is None:
                    if args.verbose:
                        print("    VERIFY: skipped (tool not available)")
                elif residual:
                    print(f"    VERIFY WARNING: residual metadata in {dst}:")
                    for line in residual:
                        print(f"      {line}")
                else:
                    if args.verbose:
                        print("    VERIFY OK: no residual metadata")

        except Exception as e:
            stats["errors"] += 1
            print(f"  ERROR: {src}: {e}", file=sys.stderr)

    print_summary(stats)

    if stats["errors"] > 0:
        return 1

    processed = stats["images_cleaned"] + stats["videos_cleaned"]
    if processed == 0 and stats["missing_tool"] > 0:
        return 2

    return 0


def main_read(args):
    input_path = Path(args.input).resolve()

    if not input_path.exists():
        print(f"Error: '{args.input}' does not exist.", file=sys.stderr)
        return 2

    tools = check_tools()

    if not tools["exiftool"]:
        print("WARNING: exiftool not found. Images will be skipped.")
        print("  Install with: brew install exiftool")
        print()
    if not tools["ffprobe"]:
        print("WARNING: ffprobe not found. Videos will be skipped.")
        print("  Install with: brew install ffmpeg  (includes ffprobe)")
        print()

    files = collect_files(input_path)
    json_results = [] if args.json else None

    read_count = 0
    error_count = 0
    missing_tool = 0

    for src, category in files:
        if category == "unsupported":
            continue

        if category == "image" and not tools["exiftool"]:
            missing_tool += 1
            continue

        if category == "video" and not tools["ffprobe"]:
            missing_tool += 1
            continue

        try:
            metadata = read_metadata(src, category)
            read_count += 1

            if args.json:
                result = {"file": str(src), "metadata": metadata}
                gps = extract_gps_location(metadata)
                if gps:
                    result["location"] = gps
                json_results.append(result)
            else:
                print(format_table(src, metadata))

        except Exception as e:
            error_count += 1
            print(f"  ERROR: {src}: {e}", file=sys.stderr)

    if args.json:
        print(json.dumps(json_results, indent=2, ensure_ascii=False))

    if error_count > 0:
        return 1
    if read_count == 0 and missing_tool > 0:
        return 2

    return 0


def main():
    args = parse_args()
    if args.command == "clean":
        sys.exit(main_clean(args))
    elif args.command == "read":
        sys.exit(main_read(args))


if __name__ == "__main__":
    main()
