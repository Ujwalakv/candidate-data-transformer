#!/usr/bin/env python3
"""
CLI entrypoint for the Multi-Source Candidate Data Transformer.

Usage:
    python main.py --csv sample_inputs/recruiter.csv \
                    --github-list sample_inputs/github_urls.txt \
                    --out output_default.json

    python main.py --csv sample_inputs/recruiter.csv \
                    --github-list sample_inputs/github_urls.txt \
                    --config sample_inputs/custom_config.json \
                    --out output_custom.json
"""
from __future__ import annotations
import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.source_csv import load_recruiter_csv
from src.source_github import fetch_github_profile
from src.merge import merge_all
from src.projection import project, default_projection
from src.validate import validate_default, validate_against_config, ValidationError


def main():
    parser = argparse.ArgumentParser(description="Multi-Source Candidate Data Transformer")
    parser.add_argument("--csv", help="Path to recruiter CSV export")
    parser.add_argument("--github-list", help="Path to a .txt file with one GitHub profile URL per line")
    parser.add_argument("--github-url", help="A single GitHub profile URL (alternative to --github-list)")
    parser.add_argument("--config", help="Path to a runtime projection config JSON (omit for default schema)")
    parser.add_argument("--out", default="output.json", help="Path to write the resulting JSON")
    args = parser.parse_args()

    all_raw_records = []

    if args.csv:
        all_raw_records.extend(load_recruiter_csv(args.csv))
    else:
        print("[info] no --csv provided, skipping structured source")

    github_urls = []
    if args.github_list and os.path.exists(args.github_list):
        with open(args.github_list) as f:
            github_urls = [line.strip() for line in f if line.strip()]
    elif args.github_url:
        github_urls = [args.github_url]
    else:
        print("[info] no GitHub source provided, skipping unstructured source")

    for url in github_urls:
        all_raw_records.extend(fetch_github_profile(url))

    if not all_raw_records:
        print("[warn] no records loaded from any source. Emitting empty result.")
        with open(args.out, "w") as f:
            json.dump([], f, indent=2)
        return

    profiles = merge_all(all_raw_records)

    config = None
    if args.config:
        with open(args.config) as f:
            config = json.load(f)

    results = []
    for profile in profiles:
        if config:
            output = project(profile, config)
            try:
                validate_against_config(output, config)
            except ValidationError as e:
                print(f"[error] validation failed for {profile.candidate_id}: {e}")
                continue
        else:
            output = default_projection(profile)
            try:
                validate_default(output)
            except ValidationError as e:
                print(f"[error] validation failed for {profile.candidate_id}: {e}")
                continue
        results.append(output)

    with open(args.out, "w") as f:
        json.dump(results, f, indent=2, default=str)

    print(f"[done] wrote {len(results)} candidate profile(s) to {args.out}")


if __name__ == "__main__":
    main()
