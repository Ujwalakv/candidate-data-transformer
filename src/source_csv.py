"""
Structured source adapter: Recruiter CSV export.
Expected columns (case-insensitive, flexible order):
  name, email, phone, current_company, title
Malformed rows are skipped, not fatal. Missing file -> empty list, warning printed.
"""
from __future__ import annotations
import csv
import os
from typing import List

from .models import RawRecord, Experience
from .normalize import normalize_email, normalize_phone


def load_recruiter_csv(path: str) -> List[RawRecord]:
    records: List[RawRecord] = []
    if not path or not os.path.exists(path):
        print(f"[warn] recruiter_csv: file not found at '{path}', skipping source")
        return records

    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                print("[warn] recruiter_csv: empty or headerless file, skipping")
                return records
            # normalize header lookup case-insensitively
            field_map = {fn.strip().lower(): fn for fn in reader.fieldnames}

            for i, row in enumerate(reader):
                try:
                    def get(col):
                        key = field_map.get(col)
                        return row.get(key, "").strip() if key else ""

                    name = get("name") or None
                    email = normalize_email(get("email"))
                    phone = normalize_phone(get("phone"))
                    company = get("current_company") or None
                    title = get("title") or None

                    if not any([name, email, phone, company, title]):
                        continue  # fully blank row, skip silently

                    rec = RawRecord(
                        source_name="recruiter_csv",
                        full_name=name,
                        emails=[email] if email else [],
                        phones=[phone] if phone else [],
                        base_confidence=0.85,  # structured, recruiter-entered -> fairly trusted
                    )
                    if company or title:
                        rec.experience = [Experience(company=company, title=title)]
                    records.append(rec)
                except Exception as e:
                    print(f"[warn] recruiter_csv: skipping malformed row {i}: {e}")
                    continue
    except Exception as e:
        print(f"[warn] recruiter_csv: failed to read '{path}': {e}")
        return []

    return records
