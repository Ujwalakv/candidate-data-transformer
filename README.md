# Multi-Source Candidate Data Transformer

Merges candidate data from multiple sources into one canonical, validated
profile per candidate, with provenance and confidence — and a runtime config
that reshapes the output without touching code.

## Sources implemented

- **Structured:** Recruiter CSV export (`name, email, phone, current_company, title`)
- **Unstructured:** GitHub public profile (REST API — name, bio, languages from repos)

## How to run

```bash
pip install -r requirements.txt

# Default schema output
python main.py --csv sample_inputs/recruiter.csv \
                --github-list sample_inputs/github_urls.txt \
                --out output_default.json

# Custom-config output (reshapes fields, renames, normalizes, omits missing)
python main.py --csv sample_inputs/recruiter.csv \
                --github-list sample_inputs/github_urls.txt \
                --config sample_inputs/custom_config.json \
                --out output_custom.json

# Run tests
python -m pytest tests/ -v
```

`sample_inputs/github_urls.txt` holds one GitHub profile URL per line. You
can also pass a single URL with `--github-url`. Both CSV and GitHub flags are
optional — the pipeline degrades gracefully if a source is missing or empty.

**Note on the GitHub source:** GitHub's public API allows 60 unauthenticated
requests/hour per IP. If you hit `403 rate limit exceeded`, either wait an
hour, run from a different network, or add a personal access token (set
`Authorization: Bearer <token>` in `src/source_github.py`'s `HEADERS` dict).
This rate limit, when hit, is exactly the kind of "missing/garbage source"
case the pipeline is built to survive — it logs a warning and continues with
whatever other sources succeeded, rather than crashing.

## Design overview

```
sources (CSV, GitHub, ...)
        |
        v
  RawRecord (per source, per candidate)        <- src/source_csv.py, src/source_github.py
        |
        v
  group by identity (email exact-match,        <- src/merge.py
  fallback to name exact-match)
        |
        v
  merge into CandidateProfile                  <- canonical, fixed schema (src/models.py)
  (provenance + confidence populated)
        |
        v
  validate against canonical schema             <- src/validate.py
        |
        v
  [optional] project through runtime config     <- src/projection.py
        |
        v
  validate against config schema                <- src/validate.py
        |
        v
       JSON out
```

### Merge priority rule (key design decision)

- **Single-value fields** (full_name, headline, location, years_experience):
  the value from the source with the **highest base_confidence** wins. Ties
  broken by source registration order, so results are deterministic.
- **List fields** (emails, phones): **unioned** across sources and
  deduplicated — a candidate can legitimately have more than one valid
  email or phone, so we don't want to throw any away.
- **Skills**: unioned; a skill reported by multiple sources gets a
  **confidence boost** (corroboration), capped at 0.99.
- **Experience / education**: concatenated and deduplicated by
  `(company, title)` / `(institution, degree)`. Smart merging of partially
  overlapping entries (e.g. same job, different date ranges from two
  sources) is out of scope for this exercise — see Assumptions below.
- `overall_confidence` = mean of all per-field confidences that were
  actually populated for that candidate.

Source base confidences: recruiter CSV (structured, recruiter-entered) =
0.85; GitHub profile (unstructured, self-reported) = 0.55. These reflect how
much we trust each source type by default and can be tuned per-deployment.

### Identity matching

Records are grouped into one candidate if they share a normalized email
exactly, falling back to an exact normalized full-name match. **No fuzzy
matching** is implemented — this is a known, documented limitation (see
Assumptions/Descoped below), not an oversight.

### Configurable output (the "required twist")

`src/projection.py` takes the canonical `CandidateProfile` and a config like:

```json
{
  "fields": [
    { "path": "full_name", "type": "string", "required": true },
    { "path": "primary_email", "from": "emails[0]", "type": "string", "required": true },
    { "path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164" },
    { "path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical" }
  ],
  "include_confidence": true,
  "on_missing": "null"
}
```

It supports: selecting a subset of fields, renaming via `from`, per-field
`normalize` (`E164` for phones, `canonical` for skills), toggling
`include_confidence`, and `on_missing` behavior (`null` / `omit` / `error`).
The canonical record never changes — only the projection does — so the same
engine produces any output shape with zero code changes.

## Normalization

- **Phones** → E.164 via the `phonenumbers` library (default region `IN`,
  configurable). Invalid/garbage numbers become `null`, never invented.
- **Dates** → `YYYY-MM` via `python-dateutil`, fuzzy-parsed; unparseable
  dates become `null`.
- **Skills** → lowercased + a small synonym map (`JS` → `javascript`, `k8s`
  → `kubernetes`, etc.) in `src/normalize.py`. A production system would
  back this with a maintained taxonomy file instead of a hardcoded dict.

## Robustness

- Missing CSV file → warning logged, source skipped, pipeline continues.
- Malformed CSV rows → row skipped with a warning, not fatal.
- GitHub user not found / API error / rate-limited → warning logged, that
  source's contribution is dropped for that candidate, pipeline continues.
- Output is validated (against the canonical schema, or against the active
  config's field types/required flags) before being written. A candidate
  that fails validation is dropped with a logged error rather than
  corrupting the batch.

## Tests

`tests/test_pipeline.py` covers: phone/date/skill/email normalization
(including garbage input), merge union/priority/corroboration behavior,
identity grouping by email vs. name, **edge cases** (missing CSV file,
malformed CSV rows), and the projection layer (renaming, normalization,
`on_missing: omit`, and validation failure on a missing required field).

Run with: `python -m pytest tests/ -v`

## Assumptions & descoped items

- Only 2 sources implemented (CSV + GitHub) per the assignment's "at least
  one from each group" requirement. Resume parsing, LinkedIn, ATS JSON, and
  recruiter notes are not implemented but would plug into the same
  `RawRecord` interface — see `src/source_csv.py` as the template.
- Identity matching is exact-match only (email, then name); no fuzzy
  name/email matching (e.g. nicknames, typos, "J. Doe" vs "Jane Doe").
- Experience/education merge dedup is a simple key-based match; it does not
  attempt to reconcile two sources describing the same job with different
  date ranges into one merged entry.
- Default phone region for normalization is hardcoded to `IN`; a real system
  would infer this from other location signals.
- GitHub's public API is unauthenticated and rate-limited to 60 req/hr/IP —
  fine for a sample run, would need a token for any real volume.

## Project layout

```
main.py                  CLI entrypoint
src/models.py             Canonical schema + RawRecord (pydantic)
src/normalize.py          Phone / date / skill / email normalizers
src/source_csv.py         Structured source adapter
src/source_github.py      Unstructured source adapter
src/merge.py               Merge engine (grouping, priority, provenance)
src/projection.py         Config-driven output reshaping
src/validate.py            Output validation
sample_inputs/             Sample CSV, GitHub URL list, example config
tests/test_pipeline.py    Unit + edge-case tests
```
