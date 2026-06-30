"""
Unstructured source adapter: GitHub public profile.
Uses the public REST API (no auth needed for basic profile + repo list,
subject to low rate limits). Network/API failures degrade gracefully:
return an empty/partial RawRecord rather than crashing the pipeline.
"""
from __future__ import annotations
import re
from typing import List, Optional

import requests

from .models import RawRecord
from .normalize import normalize_skill

GITHUB_API = "https://api.github.com"
HEADERS = {"User-Agent": "candidate-transformer-app", "Accept": "application/vnd.github+json"}


def _extract_username(profile_url: str) -> Optional[str]:
    m = re.search(r"github\.com/([A-Za-z0-9-]+)/?$", profile_url.strip())
    return m.group(1) if m else None


def fetch_github_profile(profile_url: str, timeout: float = 8.0) -> List[RawRecord]:
    username = _extract_username(profile_url) if profile_url else None
    if not username:
        print(f"[warn] github: could not parse username from '{profile_url}', skipping")
        return []

    try:
        user_resp = requests.get(f"{GITHUB_API}/users/{username}", headers=HEADERS, timeout=timeout)
        if user_resp.status_code != 200:
            print(f"[warn] github: user '{username}' fetch failed ({user_resp.status_code}), skipping")
            return []
        user = user_resp.json()
    except Exception as e:
        print(f"[warn] github: network error fetching user '{username}': {e}")
        return []

    skills: List[str] = []
    try:
        repos_resp = requests.get(
            f"{GITHUB_API}/users/{username}/repos",
            params={"per_page": 100, "sort": "updated"},
            headers=HEADERS,
            timeout=timeout,
        )
        if repos_resp.status_code == 200:
            repos = repos_resp.json()
            langs = set()
            for r in repos:
                lang = r.get("language")
                if lang:
                    langs.add(lang)
            skills = [normalize_skill(l) for l in langs if normalize_skill(l)]
    except Exception as e:
        print(f"[warn] github: failed to fetch repos for '{username}': {e}")
        # not fatal -- proceed with profile-only data

    rec = RawRecord(
        source_name=f"github:{username}",
        full_name=user.get("name") or None,
        headline=user.get("bio") or None,
        links={"github": user.get("html_url")},
        skills=skills,
        base_confidence=0.55,  # unstructured / self-reported, lower trust than recruiter CSV
    )
    if user.get("location"):
        rec.location = {"city": None, "region": None, "country": user.get("location")}

    return [rec]
