#!/usr/bin/env python3
"""
Pure, standalone CLI tool to rename research papers (.md and .pdf) in a folder
to `Author-Year.ext` (e.g., `Maiorano-2022.md`, `Smith-2021a.pdf`).

Features:
- Supports both Markdown (.md + companion `*_images` folders) and PDF (.pdf) files.
- Extracts metadata using a multi-stage pipeline:
  1. DOI detection (from content, PDF metadata, or filename) + Crossref/OpenAlex lookup.
  2. Structured filename patterns (e.g., `Author et al. 2022`, `Journal - 2020 - Author - Title`, `author2009`).
  3. Document header heuristics (Citation blocks, Markdown headings, author lines, copyright/publication dates).
  4. Title search fallback via Crossref/OpenAlex when DOI is absent.
- Automatically resolves `Author-Year` collisions by appending `a`, `b`, `c`, etc.
- Updates `<stem>_images` links inside `.md` files and renames companion `*_images` folders.

Usage:
    rename-papers /path/to/papers
    rename-papers /path/to/papers --dry-run
    rename-papers /path/to/papers --offline
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple


_CROSSREF_MAILTO = os.environ.get("CROSSREF_MAILTO", "").strip()
USER_AGENT = (
    f"RenamePapersCLI/2.0 (mailto:{_CROSSREF_MAILTO})"
    if _CROSSREF_MAILTO
    else "RenamePapersCLI/2.0"
)

# Words that should never be mistaken for an author surname
INVALID_AUTHOR_WORDS = {
    "abstract", "accepted", "access", "acknowledgments", "agriculture", "agrarie",
    "analysis", "animal", "animals", "application", "applied", "archive", "article",
    "association", "author", "authors", "available", "based", "bioinformatics",
    "biological", "biology", "biomed", "biotechnology", "bmc", "breeding", "brief",
    "bulletin", "cattle", "cell", "center", "centre", "characterization", "check",
    "citation", "clinical", "college", "communication", "comparative", "computational",
    "conference", "conservation", "contents", "copyright", "correspondence", "current",
    "dairy", "data", "database", "department", "development", "diversity", "division",
    "dna", "document", "doi", "download", "ecology", "edge", "edited", "editor",
    "editorial", "education", "elsevier", "email", "endangered", "engineering",
    "environmental", "evaluation", "evolution", "evolutionary", "experimental",
    "faculty", "file", "files", "first", "food", "forestali", "frontiers", "full",
    "gene", "genes", "genetic", "genetics", "genome", "genomic", "genomics", "global",
    "group", "health", "history", "home", "hospital", "human", "identification",
    "impact", "india", "indian", "industrial", "information", "institute",
    "international", "introduction", "investigation", "issue", "journal", "keywords",
    "laboratory", "labt", "letter", "letters", "life", "lists", "literature",
    "livestock", "livsci", "management", "manuscript", "markers", "materials", "md",
    "mdpi", "medical", "medicine", "metadata", "methods", "microbiology", "micpath",
    "molecular", "multidisciplinary", "national", "natural", "nature", "network",
    "new", "none", "note", "notes", "novel", "nuclear", "number", "nutrition",
    "official", "online", "open", "original", "oxford", "page", "pages", "paper",
    "pathogenesis", "pdf", "peerj", "performance", "perspective", "plos", "polymorphism",
    "polymorphisms", "population", "populations", "poultry", "practice", "press",
    "preview", "proceedings", "production", "program", "project", "protein", "public",
    "publication", "publications", "published", "publisher", "publishing", "quality",
    "received", "recon", "reference", "references", "relationship", "relationships",
    "report", "reports", "reproduction", "republic", "research", "resource", "resources",
    "results", "review", "revised", "rights", "royal", "rural", "scan", "school",
    "science", "sciences", "scientific", "section", "selection", "series", "service",
    "short", "single", "society", "software", "source", "special", "species", "springer",
    "state", "statistical", "structure", "studies", "study", "submission", "submitted",
    "summary", "supplementary", "survey", "system", "systematic", "systems", "table",
    "technical", "technology", "text", "the", "theoretical", "thesis", "title",
    "tool", "tools", "total", "transactions", "tropical", "type", "united", "universal",
    "universidad", "universidade", "universita", "universite", "university", "unknown",
    "update", "updates", "using", "variation", "veterinary", "vetsci", "vetworld",
    "view", "volume", "water", "web", "wiley", "work", "world", "www", "zoology",
    # Months
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}

# Known journal/publisher filename prefixes that are NOT author names
JOURNAL_FILENAME_PREFIXES = {
    "age", "ajas", "animals", "article", "biology", "bmc", "cimb", "doc",
    "document", "fcimb", "fgene", "file", "fmicb", "fpsyg", "fvet", "genes",
    "ijms", "javar", "jbg", "journal", "main", "molecules", "nature", "paper",
    "pathogens", "peerj", "plants", "pnas", "pone", "remotesensing", "rsbl",
    "scan", "scientific", "sensors", "sustainability", "untitled", "vetsci",
    "vetworld", "viruses", "vjgb", "water",
}

ALREADY_RENAMED_RE = re.compile(r"^([A-Z][a-zA-Z\-]+)-(19\d{2}|20\d{2})([a-z])?$")


def normalize_surname(raw_name: str) -> Optional[str]:
    """Clean and normalize an author family name into ASCII `Surname` or `Compound-Surname`."""
    if not raw_name:
        return None

    # Normalize unicode diacritics to ASCII equivalents (e.g. Özkan -> Ozkan, Garduño -> Garduno)
    text = unicodedata.normalize("NFKD", raw_name)
    text = "".join(c for c in text if not unicodedata.combining(c))
    # Replace special dashes with standard hyphen
    text = re.sub(r"[‐‑‒–—―]", "-", text)
    # Remove digits and footnote symbols
    text = re.sub(r"[\d\*†‡§¶#\^\[\]\(\)\{\}_~`\"'.,:;!?/\\]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -")

    if not text:
        return None

    # Keep alphabetic tokens (with optional internal hyphens)
    tokens = [t.strip("-") for t in text.split() if re.match(r"^[A-Za-z][A-Za-z\-]*$", t.strip("-"))]
    if not tokens:
        return None

    # Filter out honorifics/degrees
    honorifics = {"dr", "prof", "mr", "mrs", "ms", "phd", "msc", "bsc", "md", "dvm", "jr", "sr", "ii", "iii"}
    tokens = [t for t in tokens if t.lower() not in honorifics]
    if not tokens:
        return None

    # Handle particles like "de", "van", "von", "al", "el", "di", "da", "del", "dos"
    if len(tokens) >= 2 and tokens[-2].lower() in {"al", "el", "di", "de", "da", "del", "van", "von", "le", "la"}:
        candidate = f"{tokens[-2].capitalize()}-{tokens[-1].capitalize()}"
    else:
        candidate = tokens[-1]

    # Properly capitalize hyphenated parts
    parts = [p.capitalize() for p in candidate.split("-") if p]
    result = "-".join(parts)

    if len(result) < 2:
        return None
    if result.lower() in INVALID_AUTHOR_WORDS:
        return None
    for part in parts:
        if part.lower() in INVALID_AUTHOR_WORDS and len(parts) == 1:
            return None

    return result


def is_valid_year(year_str: Optional[str]) -> bool:
    if not year_str or not re.match(r"^(19\d{2}|20\d{2})$", str(year_str)):
        return False
    y = int(year_str)
    max_year = datetime.date.today().year + 1
    return 1900 <= y <= max_year


def extract_pdf_text_and_meta(filepath: Path) -> Tuple[str, Dict[str, str]]:
    """Extract first pages text and metadata from a PDF file."""
    meta: Dict[str, str] = {}
    text = ""

    # 1. Try pypdf first (portable pure-Python library)
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(filepath))
        if reader.metadata:
            for k, v in reader.metadata.items():
                if v:
                    meta[k.lstrip("/").lower()] = str(v).strip()
        pages_text = []
        for page in reader.pages[:2]:
            pages_text.append(page.extract_text() or "")
        text = "\n".join(pages_text).strip()
    except Exception:
        pass

    # 2. Supplement metadata with pdfinfo if available
    if not meta and shutil.which("pdfinfo"):
        try:
            proc = subprocess.run(
                ["pdfinfo", str(filepath)],
                capture_output=True,
                text=True,
                timeout=10,
                errors="ignore",
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        meta[k.strip().lower()] = v.strip()
        except Exception:
            pass

    # 3. Fallback to pdftotext (first 2 pages) if pypdf text was empty
    if not text and shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", "-f", "1", "-l", "2", str(filepath), "-"],
                capture_output=True,
                text=True,
                timeout=15,
                errors="ignore",
            )
            if proc.returncode == 0 and proc.stdout.strip():
                text = proc.stdout
        except Exception:
            pass

    # 4. Fallback to fitz (PyMuPDF) if installed and text is still empty
    if not text:
        try:
            import fitz  # type: ignore
            doc = fitz.open(str(filepath))
            if doc.metadata:
                for k, v in doc.metadata.items():
                    if v:
                        meta[k.lower()] = str(v)
            pages_text = [doc[i].get_text() for i in range(min(2, len(doc)))]
            text = "\n".join(pages_text)
            doc.close()
        except Exception:
            pass

    return text, meta


def read_document_header(filepath: Path) -> Tuple[List[str], str, Dict[str, str]]:
    """Return (non_empty_lines, combined_header_text, pdf_meta) for .md or .pdf."""
    ext = filepath.suffix.lower()
    if ext == ".pdf":
        raw_text, meta = extract_pdf_text_and_meta(filepath)
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()][:150]
        return lines, "\n".join(lines), meta
    else:
        lines: List[str] = []
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                for _ in range(200):
                    raw_line = f.readline()
                    if not raw_line:
                        break
                    stripped = raw_line.strip()
                    if stripped:
                        lines.append(stripped)
                    if len(lines) >= 140:
                        break
        except Exception:
            pass
        return lines, "\n".join(lines), {}


def extract_candidate_dois(filename: str, content: str, pdf_meta: Dict[str, str]) -> List[str]:
    """Extract candidate DOIs from content, PDF metadata, and filename."""
    candidates: List[str] = []

    def add_doi(raw_doi: str) -> None:
        d = raw_doi.strip()
        # Clean markdown link or trailing punctuation
        d = re.sub(r"[\]\)\.,;>\"']+$", "", d)
        # Balance parentheses if needed
        if d.endswith(")") and d.count("(") < d.count(")"):
            d = d[:-1]
        if re.match(r"^10\.\d{4,9}/\S+$", d) and d not in candidates:
            candidates.append(d)

    # 1. Check PDF metadata
    for k, v in pdf_meta.items():
        for m in re.finditer(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", v):
            add_doi(m.group(0))

    # 2. Check explicit DOI patterns in the header text (first 6000 chars)
    header_slice = content[:6000]
    for m in re.finditer(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", header_slice):
        add_doi(m.group(0))

    # 3. Check filename patterns that encode a DOI
    stem = Path(filename).stem
    # e.g. 10.1007@s11033-014-3239-x
    m_at = re.match(r"^(10\.\d{4,9})[@_](.+)$", stem)
    if m_at:
        add_doi(f"{m_at.group(1)}/{m_at.group(2)}")

    # Springer / BMC: s11033-011-1327-8 or s12864-020-07340-0
    if re.match(r"^s\d{5}-\d{3}-\d{4,5}-[0-9a-zA-Z]$", stem):
        add_doi(f"10.1007/{stem}")
        add_doi(f"10.1186/{stem}")

    # BMC / Springer article number: 12864_2024_Article_10463 or 41598_2025_Article_10225
    m_art = re.match(r"^(\d{5})_(\d{4})_Article_(\d+)$", stem)
    if m_art:
        journal_id, yr, art_id = m_art.groups()
        yr_short = yr[2:]
        if journal_id.startswith("4"):
            add_doi(f"10.1038/s{journal_id}-{yr_short}-{art_id.zfill(5)}")

    # PLOS ONE: pone.0312453
    m_pone = re.match(r"^pone\.(\d{7})$", stem, re.IGNORECASE)
    if m_pone:
        add_doi(f"10.1371/journal.pone.{m_pone.group(1)}")

    # PeerJ: peerj-11-14768
    m_peerj = re.match(r"^peerj-\d+-(\d+)$", stem, re.IGNORECASE)
    if m_peerj:
        add_doi(f"10.7717/peerj.{m_peerj.group(1)}")

    return candidates


def query_crossref_doi(doi: str, timeout: float = 6.0) -> Optional[Tuple[str, str]]:
    """Query Crossref Works API by DOI and return (AuthorSurname, Year) if found."""
    url = f"https://api.crossref.org/works/{urllib.parse.quote(doi)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        msg = data.get("message", {})
        authors = msg.get("author", [])
        if not authors:
            return None
        first_author = authors[0]
        raw_family = first_author.get("family") or first_author.get("name") or ""
        surname = normalize_surname(raw_family)

        year = None
        for date_field in ("published-print", "published-online", "issued", "published", "created"):
            date_parts = msg.get(date_field, {}).get("date-parts", [])
            if date_parts and date_parts[0] and is_valid_year(str(date_parts[0][0])):
                year = str(date_parts[0][0])
                break

        if surname and year:
            return surname, year
    except Exception:
        pass
    return None


def query_openalex_doi(doi: str, timeout: float = 6.0) -> Optional[Tuple[str, str]]:
    """Query OpenAlex Works API by DOI and return (AuthorSurname, Year) if found."""
    clean_doi = urllib.parse.quote(f"https://doi.org/{doi}", safe=":/")
    url = f"https://api.openalex.org/works/{clean_doi}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        authorships = data.get("authorships", [])
        if not authorships:
            return None
        display_name = authorships[0].get("author", {}).get("display_name", "")
        surname = normalize_surname(display_name)
        pub_year = str(data.get("publication_year", ""))
        if surname and is_valid_year(pub_year):
            return surname, pub_year
    except Exception:
        pass
    return None


def query_crossref_by_title(title: str, timeout: float = 6.0) -> Optional[Tuple[str, str]]:
    """Search Crossref by paper title and accept only high-similarity title matches."""
    clean_title = re.sub(r"[#\*_`\[\]]+", " ", title).strip()
    if len(clean_title) < 20:
        return None
    params = urllib.parse.urlencode({"query.bibliographic": clean_title, "rows": "3"})
    url = f"https://api.crossref.org/works?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        items = data.get("message", {}).get("items", [])
        norm_query = re.sub(r"\W+", " ", clean_title.lower()).strip()
        for item in items:
            item_titles = item.get("title", [])
            if not item_titles:
                continue
            norm_cand = re.sub(r"\W+", " ", item_titles[0].lower()).strip()
            ratio = difflib.SequenceMatcher(None, norm_query, norm_cand).ratio()
            if ratio >= 0.82 or (len(norm_query) > 30 and norm_query in norm_cand):
                authors = item.get("author", [])
                if not authors:
                    continue
                raw_family = authors[0].get("family") or authors[0].get("name") or ""
                surname = normalize_surname(raw_family)
                year = None
                for date_field in ("published-print", "published-online", "issued", "published"):
                    date_parts = item.get(date_field, {}).get("date-parts", [])
                    if date_parts and date_parts[0] and is_valid_year(str(date_parts[0][0])):
                        year = str(date_parts[0][0])
                        break
                if surname and year:
                    return surname, year
    except Exception:
        pass
    return None


def extract_from_filename(filename: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract (author, year) from structured filenames when unambiguous."""
    stem = Path(filename).stem
    # Remove trailing copy markers like " (1)" or " [[review to look at]]"
    clean_stem = re.sub(r"\s*\[\[.*?\]\]\s*", "", stem)
    clean_stem = re.sub(r"\s*\(\d+\)\s*$", "", clean_stem).strip()

    # 1. Already in `Author-Year` or `Author-Yeara` format
    m_already = ALREADY_RENAMED_RE.match(clean_stem)
    if m_already:
        prefix = m_already.group(1)
        if prefix.lower() not in JOURNAL_FILENAME_PREFIXES and prefix.lower() not in INVALID_AUTHOR_WORDS:
            return normalize_surname(prefix), m_already.group(2)

    # 2. `Journal - 2020 - Brenig - Title...`
    m_journal_dash = re.match(r"^.+?\s+-\s+(19\d{2}|20\d{2})\s+-\s+([A-Za-zÀ-ÿ\-]+)\s+-\s+", clean_stem)
    if m_journal_dash:
        yr, auth = m_journal_dash.group(1), normalize_surname(m_journal_dash.group(2))
        if auth and is_valid_year(yr):
            return auth, yr

    # 3. `... Ouinten et al. 2026 ...`
    m_etal = re.search(
        r"([A-Za-zÀ-ÿ\-]{2,})[\s_\+\-]+et[\s_\+\-]+al\.?[\s_\+\-\(\[]*(19\d{2}|20\d{2})\b",
        clean_stem,
        re.IGNORECASE,
    )
    if m_etal:
        auth = normalize_surname(m_etal.group(1))
        yr = m_etal.group(2)
        if auth and is_valid_year(yr):
            return auth, yr

    # 4. `author2009` or `syed-shabthar2013`
    m_compact = re.match(r"^([a-zA-Z][a-zA-Z\-]{1,30}?)(19\d{2}|20\d{2})$", clean_stem)
    if m_compact:
        raw_prefix, yr = m_compact.group(1).strip("-"), m_compact.group(2)
        if raw_prefix.lower() not in JOURNAL_FILENAME_PREFIXES and raw_prefix.lower() not in INVALID_AUTHOR_WORDS:
            auth = normalize_surname(raw_prefix)
            if auth and is_valid_year(yr):
                return auth, yr

    return None, None


def extract_year_from_text(lines: List[str], content: str, pdf_meta: Dict[str, str]) -> Optional[str]:
    """Detect publication year from explicit copyright/publication dates or header lines."""
    # 1. Explicit Citation block: e.g., `Citation: Maiorano ... (2022)` or `2022, 12, 1546`
    for line in lines[:40]:
        if re.search(r"\bcitation\s*:", line, re.IGNORECASE):
            years = [y for y in re.findall(r"\b(19\d{2}|20\d{2})\b", line) if is_valid_year(y)]
            if years:
                return years[0]

    # 2. Published / Accepted / Copyright lines
    pub_patterns = [
        r"(?:published\s+online|published|accepted|available\s+online)\s*[:\sA-Za-z0-9,\-]{0,35}?\b(19\d{2}|20\d{2})\b",
        r"(?:©|copyright|copyright\s*©)\s*(?:the\s+author\(s\)\s*)?(19\d{2}|20\d{2})\b",
        r"\breceived\s*[:\sA-Za-z0-9,\-]{0,35}?\b(19\d{2}|20\d{2})\b",
    ]
    for pat in pub_patterns:
        for m in re.finditer(pat, content[:6000], re.IGNORECASE):
            yr = m.group(1)
            if is_valid_year(yr):
                return yr

    # 3. Years found in the first 80 lines (excluding DOIs/URLs)
    for m in re.finditer(r"\b(19\d{2}|20\d{2})\b", content[:5000]):
        yr = m.group(1)
        if not is_valid_year(yr):
            continue
        start, end = m.span()
        ctx = content[max(0, start - 20) : min(len(content), end + 20)].lower()
        if "10." in ctx or "doi" in ctx or "http" in ctx or "issn" in ctx:
            continue
        return yr

    # 4. PDF creation date fallback
    for meta_key in ("creationdate", "moddate"):
        val = pdf_meta.get(meta_key, "")
        m_yr = re.search(r"\b(19\d{2}|20\d{2})\b", val)
        if m_yr and is_valid_year(m_yr.group(1)):
            return m_yr.group(1)

    return None


def parse_author_from_citation_line(line: str) -> Optional[str]:
    """Extract first author surname from a `Citation: Surname, F.M.; ...` line."""
    m = re.search(r"\bcitation\s*:\s*(.+)$", line, re.IGNORECASE)
    if not m:
        return None
    rest = m.group(1).strip()
    # Format 1: `Surname, A.B.;` or `Surname, A.,`
    m_comma = re.match(r"^([A-Za-zÀ-ÿ\-]+(?:\s+[A-Za-zÀ-ÿ\-]+)?)\s*,\s*[A-Z]", rest)
    if m_comma:
        cand = normalize_surname(m_comma.group(1))
        if cand:
            return cand
    # Format 2: `First Last et al.`
    m_etal = re.match(r"^([A-Za-zÀ-ÿ\-\.\s]+?)\s+et\s+al\b", rest, re.IGNORECASE)
    if m_etal:
        cand = normalize_surname(m_etal.group(1))
        if cand:
            return cand
    return None


def looks_like_non_author_line(line: str) -> bool:
    """Return True if a line is clearly a journal banner, affiliation, email, or body text."""
    low = line.lower().strip()
    if not low or len(low) < 3 or len(low) > 350:
        return True
    if low.startswith(("!", "-", "*", ">", "|", "http", "www.", "doi:", "10.")):
        return True

    skip_phrases = (
        "abstract", "introduction", "keywords", "key words", "materials and methods",
        "original article", "research article", "review article", "short communication",
        "open access", "check for updates", "contents lists available", "journal homepage",
        "elsevier", "springer", "mdpi", "frontiers in", " creative commons", "all rights reserved",
        "correspondence", "corresponding author", "e-mail:", "email:", "received:", "accepted:",
        "published:", "department of", "institute of", "university of", "faculty of",
        "school of", "college of", "laboratory of", "ministry of", "academy of",
        "center for", "centre for", "division of", "animal science", "veterinary",
    )
    for phrase in skip_phrases:
        if phrase in low:
            return True

    # Affiliation lines starting with superscript number followed by Department/University/Country
    if re.match(r"^[\d\*†‡a-d]+\s*(?:department|institute|university|faculty|college|school|lab|center|centre)\b", low):
        return True

    return False


def parse_first_author_from_line(line: str) -> Optional[str]:
    """Parse the first author's surname from an author list line."""
    # Remove markdown bold/italics/links
    clean = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", line)
    clean = re.sub(r"[#\*_`~]+", " ", clean).strip()

    if looks_like_non_author_line(clean):
        return None

    # Remove affiliation markers attached to names, e.g., `Amanda Marchi Maiorano1,2,*` or `S. Mastrangelo1†`
    # First split into individual authors by comma, semicolon, or ` and ` / `&`
    # Wait: if the format is `Surname, Firstname`, splitting by comma gives `Surname` as first chunk.
    # Let's check if it's `Surname, F.` or `First Middle Surname, Second Author`:
    chunks = [c.strip() for c in re.split(r";|\band\b|&|,", clean) if c.strip()]
    if not chunks:
        return None

    # Filter out chunks that are purely affiliation numbers/letters like `1`, `2`, `a`, `b`, `*`
    meaningful_chunks = [
        c for c in chunks if not re.match(r"^[\d\*†‡§¶a-f\s\-\(\)]+$", c, re.IGNORECASE)
    ]
    if not meaningful_chunks:
        return None

    first_chunk = meaningful_chunks[0]
    # Remove trailing superscripts/digits/symbols attached to the end of a word (e.g. `Maioranoa,b` or `Mastrangelo1`)
    first_chunk = re.sub(r"[\d\*†‡§¶#\^\[\]\(\)]+", " ", first_chunk)
    first_chunk = re.sub(r"\s+", " ", first_chunk).strip()

    # Check if `first_chunk` is a single word and `meaningful_chunks[1]` looks like initials (e.g. `Maiorano, A.M.`)
    words = [w for w in first_chunk.split() if re.match(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-\.]*$", w)]
    if not words:
        return None

    # Require at least 2 words in a standalone author chunk (e.g. `S. Mastrangelo` or `Amanda Maiorano`)
    # unless the second chunk is initials (e.g. `Maiorano, A.M.`)
    if len(words) == 1:
        if len(meaningful_chunks) >= 2 and re.match(r"^[A-Z]\.?\s*(?:[A-Z]\.?)?$", meaningful_chunks[1].strip()):
            return normalize_surname(words[0])
        return None

    # Avoid lines that look like a long sentence (> 6 words in the first author chunk)
    if len(words) > 6:
        return None

    # Strip trailing single-letter affiliation markers glued to surname if any
    return normalize_surname(" ".join(words))


def extract_title_and_author_heuristically(
    lines: List[str], pdf_meta: Dict[str, str]
) -> Tuple[Optional[str], Optional[str]]:
    """Return (candidate_title, candidate_author_surname) from document lines and PDF metadata."""
    # 1. Check explicit Citation lines first (very reliable in MDPI, PLOS, Frontiers, PeerJ)
    for line in lines[:50]:
        if re.search(r"\bcitation\s*:", line, re.IGNORECASE):
            cit_author = parse_author_from_citation_line(line)
            if cit_author:
                # Still find title if possible
                title = next(
                    (re.sub(r"^#+\s*", "", l) for l in lines[:35] if l.startswith("#") and len(l) > 20),
                    None,
                )
                return title, cit_author

    # 2. Check PDF metadata author if available and valid
    meta_author = pdf_meta.get("author", "")
    if meta_author:
        parsed_meta_author = parse_first_author_from_line(meta_author) or normalize_surname(meta_author.split(",")[0].split(";")[0])
        if parsed_meta_author:
            meta_title = pdf_meta.get("title") if len(pdf_meta.get("title", "")) > 15 else None
            return meta_title, parsed_meta_author

    # 3. Find the main title line in Markdown or PDF text
    title_idx = -1
    candidate_title: Optional[str] = None
    skip_headings = {
        "abstract", "introduction", "summary", "background", "keywords",
        "materials and methods", "results", "discussion", "references",
    }

    for idx, line in enumerate(lines[:45]):
        if line.startswith("#"):
            heading_text = re.sub(r"^#+\s*", "", line).strip()
            heading_clean = re.sub(r"[\*_`]+", "", heading_text).strip()
            if (
                len(heading_clean) >= 18
                and heading_clean.lower() not in skip_headings
                and not looks_like_non_author_line(heading_clean)
            ):
                title_idx = idx
                candidate_title = heading_clean
                break

    # If no `#` heading found (e.g. plain text from PDF), find the first title-like line
    if title_idx == -1:
        for idx, line in enumerate(lines[:25]):
            if not looks_like_non_author_line(line) and len(line) >= 25 and "," not in line[:15]:
                title_idx = idx
                candidate_title = line
                break

    # 4. Search lines immediately after (and just before) the title for the author list
    search_indices: List[int] = []
    if title_idx != -1:
        search_indices.extend(range(title_idx + 1, min(title_idx + 10, len(lines))))
        if title_idx > 0:
            search_indices.extend(range(max(0, title_idx - 3), title_idx))
    else:
        search_indices.extend(range(0, min(15, len(lines))))

    for idx in search_indices:
        line = lines[idx]
        if line.startswith("#"):
            # Sometimes authors are in a secondary heading `## Author1, Author2` right after title
            sub = re.sub(r"^#+\s*", "", line).strip()
            if "," in sub or " and " in sub.lower():
                auth = parse_first_author_from_line(sub)
                if auth:
                    return candidate_title, auth
            continue
        auth = parse_first_author_from_line(line)
        if auth:
            return candidate_title, auth

    return candidate_title, None


def resolve_paper_metadata(
    filepath: Path, offline: bool = False
) -> Tuple[Optional[str], Optional[str], str]:
    """
    Determine (AuthorSurname, Year, SourceMethod) for a single paper (.md or .pdf).
    """
    filename = filepath.name
    lines, content, pdf_meta = read_document_header(filepath)

    # 1. Check filename patterns first
    fn_author, fn_year = extract_from_filename(filename)
    # If already cleanly named `Author-Year`, keep it directly
    if ALREADY_RENAMED_RE.match(filepath.stem) and fn_author and fn_year:
        return fn_author, fn_year, "Already-Named"

    # 2. Try DOI extraction + Crossref / OpenAlex lookup
    if not offline:
        dois = extract_candidate_dois(filename, content, pdf_meta)
        for doi in dois[:3]:
            res = query_crossref_doi(doi)
            if res:
                return res[0], res[1], f"DOI-Crossref ({doi})"
            res = query_openalex_doi(doi)
            if res:
                return res[0], res[1], f"DOI-OpenAlex ({doi})"

    # 3. Extract heuristically from text & headers
    cand_title, heur_author = extract_title_and_author_heuristically(lines, pdf_meta)
    heur_year = extract_year_from_text(lines, content, pdf_meta)

    # Prefer filename author if it came from a clear pattern like `author2009` or `Brenig`
    author = fn_author or heur_author
    # For `author2009` filenames, if content has a copyright/publication year within 1 year, use content year or filename year
    year = heur_year or fn_year
    if fn_year and heur_year and abs(int(fn_year) - int(heur_year)) > 2:
        # Filename year is usually more reliable when content matched an old cited reference year
        year = fn_year

    # 4. If online and author or year is still missing (or only guessed from weak heuristics), try title search
    if not offline and cand_title and (not author or not year or not fn_author):
        title_res = query_crossref_by_title(cand_title)
        if title_res:
            return title_res[0], title_res[1], "Title-Crossref"

    source = "Filename+Header" if fn_author else "Header-Heuristic"
    return author, year, source


def build_rename_plan(
    directory: Path,
    offline: bool = False,
    overrides: Optional[Dict[str, Tuple[str, str]]] = None,
) -> Tuple[List[Dict[str, str]], List[str]]:
    """
    Scan `directory` for `.md` and `.pdf` papers and build a collision-free rename plan.
    Returns (plan_items, unresolved_files).
    """
    overrides = overrides or {}
    supported_exts = {".md", ".pdf"}
    ignored_names = {
        "readme.md", "claude.md", "gemini.md", "notes.md", "summary.md", "index.md",
    }

    files = sorted(
        p
        for p in directory.iterdir()
        if p.is_file()
        and p.suffix.lower() in supported_exts
        and not p.name.startswith(".")
        and p.name.lower() not in ignored_names
    )

    raw_results: List[Dict[str, str]] = []
    unresolved: List[str] = []

    for filepath in files:
        fname = filepath.name
        if fname in overrides:
            author, year = overrides[fname]
            source = "Manual-Override"
        else:
            author, year, source = resolve_paper_metadata(filepath, offline=offline)

        if not author or not year:
            unresolved.append(fname)
            continue

        raw_results.append(
            {
                "old_name": fname,
                "stem": filepath.stem,
                "ext": filepath.suffix,
                "author": author,
                "year": str(year),
                "base": f"{author}-{year}",
                "source": source,
            }
        )

    # Group by (base, ext) or base across the folder to disambiguate collisions with a, b, c...
    groups: Dict[str, List[Dict[str, str]]] = {}
    for item in raw_results:
        groups.setdefault(item["base"], []).append(item)

    plan: List[Dict[str, str]] = []
    for base, items in sorted(groups.items()):
        if len(items) == 1:
            item = items[0]
            item["new_base"] = base
            item["new_name"] = f"{base}{item['ext']}"
            plan.append(item)
        else:
            for idx, item in enumerate(items):
                suffix = chr(ord("a") + idx) if idx < 26 else f"_{idx + 1}"
                new_base = f"{base}{suffix}"
                item["new_base"] = new_base
                item["new_name"] = f"{new_base}{item['ext']}"
                plan.append(item)

    plan.sort(key=lambda x: x["old_name"])
    return plan, unresolved


def execute_rename_plan(
    directory: Path, plan: List[Dict[str, str]], dry_run: bool = False
) -> Tuple[int, int, int, int]:
    """
    Execute (or preview if dry_run=True) the rename plan, including companion `*_images` folders
    and internal Markdown image links.
    Returns (renamed_files, renamed_folders, updated_links, skipped_same).
    """
    renamed_files = 0
    renamed_folders = 0
    updated_links = 0
    skipped_same = 0

    for item in plan:
        old_name = item["old_name"]
        new_name = item["new_name"]
        old_base = item["stem"]
        new_base = item["new_base"]
        ext = item["ext"].lower()

        if old_name == new_name:
            skipped_same += 1
            continue

        old_path = directory / old_name
        new_path = directory / new_name

        if not old_path.exists():
            continue

        # Prevent accidental overwrite of an unrelated existing file
        if new_path.exists() and new_path.resolve() != old_path.resolve():
            print(f"  [WARN] Target {new_name} already exists; skipping {old_name}")
            continue

        if dry_run:
            renamed_files += 1
            if ext == ".md" and (directory / f"{old_base}_images").is_dir():
                renamed_folders += 1
            continue

        # For Markdown files, update `<old_base>_images` links and rename the companion folder
        if ext == ".md":
            old_img_folder_name = f"{old_base}_images"
            new_img_folder_name = f"{new_base}_images"
            old_img_folder = directory / old_img_folder_name
            new_img_folder = directory / new_img_folder_name

            try:
                content = old_path.read_text(encoding="utf-8", errors="ignore")
                if old_img_folder_name in content:
                    content = content.replace(old_img_folder_name, new_img_folder_name)
                    old_path.write_text(content, encoding="utf-8")
                    updated_links += 1
            except Exception as e:
                print(f"  [ERROR] Failed updating image links in {old_name}: {e}")

            if old_img_folder.is_dir():
                try:
                    old_img_folder.rename(new_img_folder)
                    renamed_folders += 1
                except Exception as e:
                    print(f"  [ERROR] Failed renaming folder {old_img_folder_name} -> {new_img_folder_name}: {e}")

        try:
            old_path.rename(new_path)
            renamed_files += 1
        except Exception as e:
            print(f"  [ERROR] Failed renaming {old_name} -> {new_name}: {e}")

    return renamed_files, renamed_folders, updated_links, skipped_same


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rename research papers (.md and .pdf) in a folder to Author-Year format."
    )
    parser.add_argument(
        "folder",
        type=Path,
        nargs="?",
        default=Path("."),
        help="Path to the folder containing the research papers (.md and/or .pdf) to rename (default: current directory).",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Preview the proposed renames without modifying any files.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Disable Crossref/OpenAlex API lookups and rely purely on local heuristics.",
    )
    parser.add_argument(
        "--overrides",
        type=Path,
        default=None,
        help="Optional JSON file mapping specific filenames to {'author': '...', 'year': '...'} or ['Author', 'Year'].",
    )
    parser.add_argument(
        "--save-mapping",
        type=Path,
        default=None,
        help="Optional path to save the resolved mapping as a JSON file.",
    )

    args = parser.parse_args(argv)
    directory = args.folder.expanduser().resolve()

    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    overrides: Dict[str, Tuple[str, str]] = {}
    if args.overrides:
        with open(args.overrides, "r", encoding="utf-8") as f:
            raw_ov = json.load(f)
        for k, v in raw_ov.items():
            if isinstance(v, list) and len(v) == 2:
                overrides[k] = (str(v[0]), str(v[1]))
            elif isinstance(v, dict) and "author" in v and "year" in v:
                overrides[k] = (str(v["author"]), str(v["year"]))

    print(f"Scanning folder: {directory}")
    plan, unresolved = build_rename_plan(directory, offline=args.offline, overrides=overrides)

    if not plan and not unresolved:
        print("No .md or .pdf files found to process.")
        return 0

    print(f"\n{'Original Filename':<52} | {'New Filename':<26} | {'Source'}")
    print("-" * 105)
    for item in plan:
        orig_disp = item["old_name"] if len(item["old_name"]) <= 52 else item["old_name"][:49] + "..."
        print(f"{orig_disp:<52} | {item['new_name']:<26} | {item['source']}")

    if unresolved:
        print(f"\nUnresolved files ({len(unresolved)}) - skipped because Author or Year could not be determined:")
        for u in unresolved:
            print(f"  - {u}")

    if args.save_mapping:
        mapping_out = {
            item["old_name"]: {
                "author": item["author"],
                "year": item["year"],
                "new_name": item["new_name"],
                "source": item["source"],
            }
            for item in plan
        }
        args.save_mapping.write_text(json.dumps(mapping_out, indent=2), encoding="utf-8")
        print(f"\nSaved mapping to: {args.save_mapping}")

    renamed_files, renamed_folders, updated_links, skipped_same = execute_rename_plan(
        directory, plan, dry_run=args.dry_run
    )

    mode_label = "Dry run summary (no changes made)" if args.dry_run else "Renaming completed"
    print(f"\n{mode_label}:")
    print(f"  Files renamed:             {renamed_files}")
    print(f"  Already named (unchanged): {skipped_same}")
    print(f"  Image folders renamed:     {renamed_folders}")
    if not args.dry_run:
        print(f"  Markdown links updated:    {updated_links}")
    print(f"  Unresolved (skipped):      {len(unresolved)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
