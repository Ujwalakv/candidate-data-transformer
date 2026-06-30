"""
Merge engine: combines RawRecords from multiple sources into one
CandidateProfile, with provenance + confidence.

Merge priority rule (the design decision to defend in the demo video):
  - For single-value fields (full_name, headline, location), the value from
    the source with the HIGHEST base_confidence wins. Ties broken by source
    order (first one registered wins) for determinism.
  - For list fields (emails, phones), we UNION across sources (dedup),
    since a candidate can legitimately have multiple valid emails/phones.
  - For skills, we union + average confidence when the same skill is
    reported by multiple sources (more corroboration = higher confidence).
  - experience/education lists are concatenated and de-duplicated by
    (company, title) / (institution, degree) since merging partial overlapping
    entries correctly is out of scope for this exercise (documented assumption).
  - overall_confidence = mean of per-field confidences actually populated.

Determinism: record matching across sources is done by normalized email
exact-match first, falling back to normalized full_name exact-match. No
fuzzy matching -- documented as a descoped item in the README.
"""
from __future__ import annotations
from typing import List, Dict, Optional
from collections import defaultdict

from .models import RawRecord, CandidateProfile, ProvenanceEntry, Skill, Location, Links


def _group_records(records: List[RawRecord]) -> List[List[RawRecord]]:
    """Group RawRecords that likely belong to the same candidate."""
    groups: List[List[RawRecord]] = []
    email_index: Dict[str, int] = {}
    name_index: Dict[str, int] = {}

    for rec in records:
        group_idx: Optional[int] = None

        for e in rec.emails:
            if e in email_index:
                group_idx = email_index[e]
                break

        if group_idx is None and rec.full_name:
            key = rec.full_name.strip().lower()
            if key in name_index:
                group_idx = name_index[key]

        if group_idx is None:
            groups.append([])
            group_idx = len(groups) - 1

        groups[group_idx].append(rec)

        for e in rec.emails:
            email_index[e] = group_idx
        if rec.full_name:
            name_index[rec.full_name.strip().lower()] = group_idx

    return groups


def _pick_best(values: List[tuple]) -> Optional[tuple]:
    """values: list of (value, confidence, source). Returns highest-confidence non-empty one."""
    candidates = [v for v in values if v[0]]
    if not candidates:
        return None
    candidates.sort(key=lambda v: -v[1])
    return candidates[0]


def merge_records(grouped: List[RawRecord], candidate_id: str) -> CandidateProfile:
    profile = CandidateProfile(candidate_id=candidate_id)
    provenance: List[ProvenanceEntry] = []
    field_confidences: List[float] = []

    # --- full_name ---
    name_candidates = [(r.full_name, r.base_confidence, r.source_name) for r in grouped]
    best_name = _pick_best(name_candidates)
    if best_name:
        profile.full_name = best_name[0]
        provenance.append(ProvenanceEntry(field="full_name", source=best_name[2], method="highest_confidence"))
        field_confidences.append(best_name[1])

    # --- emails: union ---
    seen_emails = set()
    for r in grouped:
        for e in r.emails:
            if e not in seen_emails:
                seen_emails.add(e)
                profile.emails.append(e)
                provenance.append(ProvenanceEntry(field=f"emails[{len(profile.emails)-1}]", source=r.source_name, method="union"))
                field_confidences.append(r.base_confidence)

    # --- phones: union ---
    seen_phones = set()
    for r in grouped:
        for p in r.phones:
            if p not in seen_phones:
                seen_phones.add(p)
                profile.phones.append(p)
                provenance.append(ProvenanceEntry(field=f"phones[{len(profile.phones)-1}]", source=r.source_name, method="union_normalized_e164"))
                field_confidences.append(r.base_confidence)

    # --- location ---
    loc_candidates = []
    for r in grouped:
        loc = r.location if isinstance(r.location, Location) else Location(**r.location) if r.location else Location()
        if loc.city or loc.region or loc.country:
            loc_candidates.append((loc, r.base_confidence, r.source_name))
    if loc_candidates:
        loc_candidates.sort(key=lambda v: -v[1])
        profile.location = loc_candidates[0][0]
        provenance.append(ProvenanceEntry(field="location", source=loc_candidates[0][2], method="highest_confidence"))
        field_confidences.append(loc_candidates[0][1])

    # --- links: merge (non-conflicting, union "other") ---
    for r in grouped:
        links = r.links if isinstance(r.links, Links) else Links(**r.links) if r.links else Links()
        if links.linkedin and not profile.links.linkedin:
            profile.links.linkedin = links.linkedin
            provenance.append(ProvenanceEntry(field="links.linkedin", source=r.source_name, method="first_found"))
        if links.github and not profile.links.github:
            profile.links.github = links.github
            provenance.append(ProvenanceEntry(field="links.github", source=r.source_name, method="first_found"))
        if links.portfolio and not profile.links.portfolio:
            profile.links.portfolio = links.portfolio
            provenance.append(ProvenanceEntry(field="links.portfolio", source=r.source_name, method="first_found"))
        for o in links.other:
            if o not in profile.links.other:
                profile.links.other.append(o)

    # --- headline ---
    headline_candidates = [(r.headline, r.base_confidence, r.source_name) for r in grouped]
    best_headline = _pick_best(headline_candidates)
    if best_headline:
        profile.headline = best_headline[0]
        provenance.append(ProvenanceEntry(field="headline", source=best_headline[2], method="highest_confidence"))
        field_confidences.append(best_headline[1])

    # --- years_experience ---
    yoe_candidates = [(r.years_experience, r.base_confidence, r.source_name) for r in grouped if r.years_experience is not None]
    if yoe_candidates:
        yoe_candidates.sort(key=lambda v: -v[1])
        profile.years_experience = yoe_candidates[0][0]
        provenance.append(ProvenanceEntry(field="years_experience", source=yoe_candidates[0][2], method="highest_confidence"))
        field_confidences.append(yoe_candidates[0][1])

    # --- skills: union with corroboration boost ---
    skill_acc: Dict[str, Dict] = {}
    for r in grouped:
        for s in r.skills:
            if not s:
                continue
            entry = skill_acc.setdefault(s, {"confidences": [], "sources": []})
            entry["confidences"].append(r.base_confidence)
            entry["sources"].append(r.source_name)
    for name, data in skill_acc.items():
        # corroboration: more sources reporting the same skill -> higher confidence
        avg_conf = sum(data["confidences"]) / len(data["confidences"])
        boosted = min(0.99, avg_conf + 0.1 * (len(data["sources"]) - 1))
        profile.skills.append(Skill(name=name, confidence=round(boosted, 2), sources=data["sources"]))
        provenance.append(ProvenanceEntry(field=f"skills[{name}]", source=",".join(data["sources"]), method="union_corroborated"))
        field_confidences.append(boosted)

    # --- experience: concat + dedup by (company, title) ---
    seen_exp = set()
    for r in grouped:
        for exp in r.experience:
            key = ((exp.company or "").lower(), (exp.title or "").lower())
            if key == ("", "") or key in seen_exp:
                continue
            seen_exp.add(key)
            profile.experience.append(exp)
            provenance.append(ProvenanceEntry(field=f"experience[{len(profile.experience)-1}]", source=r.source_name, method="concat_dedup"))
            field_confidences.append(r.base_confidence)

    # --- education: concat + dedup by (institution, degree) ---
    seen_edu = set()
    for r in grouped:
        for edu in r.education:
            key = ((edu.institution or "").lower(), (edu.degree or "").lower())
            if key == ("", "") or key in seen_edu:
                continue
            seen_edu.add(key)
            profile.education.append(edu)
            provenance.append(ProvenanceEntry(field=f"education[{len(profile.education)-1}]", source=r.source_name, method="concat_dedup"))
            field_confidences.append(r.base_confidence)

    profile.provenance = provenance
    profile.overall_confidence = round(sum(field_confidences) / len(field_confidences), 2) if field_confidences else 0.0

    return profile


def merge_all(records: List[RawRecord], id_prefix: str = "cand") -> List[CandidateProfile]:
    """Groups raw records by likely identity, merges each group into a profile."""
    groups = _group_records(records)
    profiles = []
    for i, group in enumerate(groups):
        cid = f"{id_prefix}_{i+1:04d}"
        profiles.append(merge_records(group, cid))
    return profiles
