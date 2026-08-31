#!/usr/bin/env python3
import argparse
import os
import sys

# Ensure the root of the project is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from app.ingestion import process_unstructured_text


def main():
    parser = argparse.ArgumentParser(description="Ingest unstructured task updates from text files.")
    parser.add_argument("file_path", help="Path to the text file containing updates.")
    parser.add_argument("--source-type", default="Meeting Notes", help="Source category (e.g., Slack, Email, Meeting Notes).")

    args = parser.parse_args()

    if not os.path.exists(args.file_path):
        print(f"Error: File not found at {args.file_path}", file=sys.stderr)
        sys.exit(1)

    try:
        with open(args.file_path, encoding="utf-8") as f:
            raw_text = f.read()
    except Exception as e:
        print(f"Error reading file {args.file_path}: {e}", file=sys.stderr)
        sys.exit(1)

    summary = process_unstructured_text(args.source_type, args.file_path, raw_text)

    print("=== Ingestion Summary ===")
    print(f"Extracted Count: {summary['extracted_count']}")
    print(f"Consistent Count: {summary['consistent_count']}")
    print(f"Auto-routed Count: {summary['auto_routed_count']}")
    print(f"Unresolved Count: {summary['unresolved_count']}")

    if summary['pm_prompts']:
        print("\n=== Discrepancy Prompts (Pending PM Review) ===")
        print(summary['pm_prompts'])

if __name__ == "__main__":
    main()
