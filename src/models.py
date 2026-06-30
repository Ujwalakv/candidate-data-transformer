"""
Canonical internal data model for a candidate profile.
This is the single source of truth shape. The config-driven projection
layer (projection.py) reshapes this into whatever output schema is requested,
but internally we always merge into THIS shape first.
"""
from __future__ import annotations
from typing import List, Optional
from pydantic import BaseModel, Field


class Links(BaseModel):
    linkedin: Optional[str] = None
    github: Optional[str] = None
    portfolio: Optional[str] = None
    other: List[str] = Field(default_factory=list)


class Location(BaseModel):
    city: Optional[str] = None
    region: Optional[str] = None
    country: Optional[str] = None  # ISO-3166 alpha-2


class Skill(BaseModel):
    name: str
    confidence: float
    sources: List[str] = Field(default_factory=list)


class Experience(BaseModel):
    company: Optional[str] = None
    title: Optional[str] = None
    start: Optional[str] = None  # YYYY-MM
    end: Optional[str] = None    # YYYY-MM or "present"
    summary: Optional[str] = None


class Education(BaseModel):
    institution: Optional[str] = None
    degree: Optional[str] = None
    field: Optional[str] = None
    end_year: Optional[int] = None


class ProvenanceEntry(BaseModel):
    field: str          # canonical field path, e.g. "emails[0]" or "phones"
    source: str          # e.g. "recruiter_csv", "github:octocat"
    method: str          # e.g. "direct", "normalized_e164", "merged_majority"


class CandidateProfile(BaseModel):
    candidate_id: str
    full_name: Optional[str] = None
    emails: List[str] = Field(default_factory=list)
    phones: List[str] = Field(default_factory=list)
    location: Location = Field(default_factory=Location)
    links: Links = Field(default_factory=Links)
    headline: Optional[str] = None
    years_experience: Optional[float] = None
    skills: List[Skill] = Field(default_factory=list)
    experience: List[Experience] = Field(default_factory=list)
    education: List[Education] = Field(default_factory=list)
    provenance: List[ProvenanceEntry] = Field(default_factory=list)
    overall_confidence: float = 0.0


class RawRecord(BaseModel):
    """
    Intermediate shape produced by EACH source adapter, before merging.
    Loosely typed on purpose -- adapters fill in only what they found.
    `source_name` + `source_method` are stamped on every field they touch
    so the merge engine can build provenance entries automatically.
    """
    source_name: str
    full_name: Optional[str] = None
    emails: List[str] = Field(default_factory=list)
    phones: List[str] = Field(default_factory=list)
    location: Location = Field(default_factory=Location)
    links: Links = Field(default_factory=Links)
    headline: Optional[str] = None
    years_experience: Optional[float] = None
    skills: List[str] = Field(default_factory=list)  # raw skill strings, canonicalized later
    experience: List[Experience] = Field(default_factory=list)
    education: List[Education] = Field(default_factory=list)
    # confidence per-field source thinks is appropriate; default by source type
    base_confidence: float = 0.7
