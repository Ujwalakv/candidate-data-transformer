import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from src.normalize import normalize_phone, normalize_date_to_yyyymm, normalize_skill, normalize_email
from src.models import RawRecord
from src.merge import merge_all
from src.projection import project
from src.validate import validate_against_config, ValidationError
from src.source_csv import load_recruiter_csv


# --- normalize ---

def test_normalize_phone_valid():
    assert normalize_phone("9876543210", default_region="IN") == "+919876543210"

def test_normalize_phone_garbage_returns_none():
    assert normalize_phone("not-a-phone") is None

def test_normalize_phone_empty_returns_none():
    assert normalize_phone("") is None
    assert normalize_phone(None) is None

def test_normalize_date():
    assert normalize_date_to_yyyymm("March 2021") == "2021-03"
    assert normalize_date_to_yyyymm("present") == "present"
    assert normalize_date_to_yyyymm("garbage!!") is None

def test_normalize_skill_synonym():
    assert normalize_skill("JS") == "javascript"
    assert normalize_skill("  Python ") == "python"
    assert normalize_skill("SomeRandomSkill") == "somerandomskill"

def test_normalize_email():
    assert normalize_email("Foo@Example.COM") == "foo@example.com"
    assert normalize_email("not-an-email") is None


# --- merge ---

def test_merge_unions_emails_and_phones():
    r1 = RawRecord(source_name="src_a", full_name="Alice", emails=["alice@x.com"], base_confidence=0.8)
    r2 = RawRecord(source_name="src_b", full_name="Alice", phones=["+15551234567"], base_confidence=0.6)
    profiles = merge_all([r1, r2])
    assert len(profiles) == 1
    p = profiles[0]
    assert p.emails == ["alice@x.com"]
    assert p.phones == ["+15551234567"]
    assert p.full_name == "Alice"  # higher confidence source (0.8) wins for single-value field

def test_merge_groups_by_email_not_just_name():
    r1 = RawRecord(source_name="src_a", full_name="Bob", emails=["bob@x.com"], base_confidence=0.8)
    r2 = RawRecord(source_name="src_b", full_name="Bob Smith", emails=["bob@x.com"], base_confidence=0.6)
    profiles = merge_all([r1, r2])
    assert len(profiles) == 1  # same email -> same candidate despite different name strings

def test_merge_distinct_candidates_stay_separate():
    r1 = RawRecord(source_name="src_a", full_name="Carol", emails=["carol@x.com"], base_confidence=0.8)
    r2 = RawRecord(source_name="src_a", full_name="Dave", emails=["dave@x.com"], base_confidence=0.8)
    profiles = merge_all([r1, r2])
    assert len(profiles) == 2

def test_merge_skill_corroboration_boosts_confidence():
    r1 = RawRecord(source_name="src_a", full_name="Eve", emails=["eve@x.com"], skills=["python"], base_confidence=0.6)
    r2 = RawRecord(source_name="src_b", full_name="Eve", emails=["eve@x.com"], skills=["python"], base_confidence=0.6)
    profiles = merge_all([r1, r2])
    skill = profiles[0].skills[0]
    assert skill.name == "python"
    assert skill.confidence > 0.6  # corroborated by 2 sources -> boosted
    assert len(skill.sources) == 2


# --- edge cases: missing/garbage sources must not crash ---

def test_csv_missing_file_returns_empty_not_crash():
    records = load_recruiter_csv("/path/does/not/exist.csv")
    assert records == []

def test_csv_malformed_rows_skipped_not_fatal(tmp_path):
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("name,email,phone,current_company,title\nGood Person,good@x.com,9876543210,Co,Eng\n,,,,\n")
    records = load_recruiter_csv(str(bad_csv))
    assert len(records) == 1
    assert records[0].full_name == "Good Person"


# --- projection / config ---

def test_projection_applies_normalize_and_rename():
    r1 = RawRecord(source_name="csv", full_name="Frank", emails=["frank@x.com"], phones=["9876543210"], base_confidence=0.8)
    profile = merge_all([r1])[0]
    config = {
        "fields": [
            {"path": "full_name", "type": "string", "required": True},
            {"path": "primary_email", "from": "emails[0]", "type": "string", "required": True},
            {"path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164"},
        ],
        "include_confidence": True,
        "on_missing": "null",
    }
    out = project(profile, config)
    assert out["primary_email"] == "frank@x.com"
    assert out["phone"] == "+919876543210"
    assert "skills" not in out  # not requested in config -> not present

def test_projection_on_missing_omit():
    r1 = RawRecord(source_name="csv", full_name="Grace", base_confidence=0.8)  # no email
    profile = merge_all([r1])[0]
    config = {
        "fields": [
            {"path": "full_name", "type": "string", "required": True},
            {"path": "primary_email", "from": "emails[0]", "type": "string"},
        ],
        "on_missing": "omit",
    }
    out = project(profile, config)
    assert "primary_email" not in out

def test_validate_against_config_raises_on_missing_required():
    output = {"full_name": "Henry"}  # primary_email missing
    config = {"fields": [{"path": "primary_email", "type": "string", "required": True}]}
    with pytest.raises(ValidationError):
        validate_against_config(output, config)
