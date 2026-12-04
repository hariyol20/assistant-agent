"""Profil kualifikasi (J-01) dan preferensi (J-02).

Profil bawaan dari HANDOFF keputusan 15 (+ Statistika dan Machine Learning, dijawab pengguna 4 Des 2026)
dan filter PRD bagian 9. CV hanya dipakai untuk memperbarui ringkasan/skill/posisi; kontak pribadi
(email, telepon, alamat, NIK, tanggal lahir, tautan) dibuang SEBELUM teks dikirim ke LLM.
"""

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models import JobProfile

DEFAULT_SKILLS = [
    "SQL (MySQL)", "Python", "R (RStudio)", "Looker Studio", "Power BI", "Statistika", "Machine Learning",
]
DEFAULT_ROLES = [
    "Data Analyst", "Junior Data Analyst", "Data Scientist", "Research Analyst",
    "Business Intelligence Analyst", "Business Analyst", "Analytics Associate", "Statistician",
    "Data Engineer (junior)",
]
DEFAULT_PREFS: dict[str, Any] = {
    "locations": ["Jakarta", "Bekasi", "Remote"],
    "work_modes": ["onsite", "hybrid", "remote"],
    "job_types": ["full-time", "kontrak"],
    "level": "fresh graduate / junior (0-2 tahun)",
    "max_experience_years": 2,
    "max_age_days": 14,
    "min_salary": None,
    "avoid_keywords": [],
    "portfolio_url": None,
}

# Katalog skill: nama tampilan -> pola (dipakai untuk validasi hasil LLM, cadangan tanpa LLM,
# dan skor kode). Power BI dan Looker Studio sama-sama dihitung skill visualisasi (HANDOFF 15).
SKILL_PATTERNS: dict[str, str] = {
    "SQL (MySQL)": r"\bsql\b|mysql|postgres|bigquery",
    "Python": r"\bpython\b|pandas|numpy",
    "R (RStudio)": r"\br\b(?!&)|rstudio|r studio|tidyverse|ggplot",
    "Looker Studio": r"looker|data studio",
    "Power BI": r"power\s*bi",
    "Tableau": r"tableau",
    "Excel": r"\bexcel\b|spreadsheet|google sheets",
    "Statistika": r"statisti|regresi|regression|hypothesis|hipotesis|anova|inferen",
    "Machine Learning": r"machine learning|\bml\b|scikit|sklearn|tensorflow|pytorch|xgboost|modeling|pemodelan",
    "SPSS": r"\bspss\b",
    "Stata": r"\bstata\b",
    "Spark": r"\bspark\b|pyspark",
    "ETL": r"\betl\b|airflow|dbt\b",
    "Dashboard": r"dashboard",
}
VISUAL_SKILLS = {"Looker Studio", "Power BI", "Tableau"}

_CONTACT_PATTERNS = [
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),  # email
    re.compile(r"(?:\+?62|\b0)[\s.-]?8\d{1,3}(?:[\s.-]?\d{2,4}){2,3}\b"),  # HP Indonesia
    re.compile(r"\+?\d[\d\s().-]{8,}\d"),  # nomor telepon lain
    re.compile(r"https?://\S+|www\.\S+|\b(?:linkedin|github)\.com/\S*", re.I),  # tautan
    re.compile(r"\b\d{16}\b"),  # NIK
]
_PERSONAL_LINE_RE = re.compile(
    r"^\s*(?:alamat|address|domisili|jl\.?|jalan|rt\s*\d|kel\.|kec\.|kode pos|nik|ktp|tempat,? tanggal lahir|"
    r"tanggal lahir|ttl|lahir|born|date of birth|dob|agama|religion|status (?:pernikahan|perkawinan)|"
    r"marital|jenis kelamin|gender|telp|telepon|phone|hp|whatsapp|wa|e-?mail)\b.*$",
    re.I | re.M,
)
_PORTFOLIO_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:github\.com|[\w-]+\.github\.io|kaggle\.com|"
                           r"public\.tableau\.com|lookerstudio\.google\.com|medium\.com|notion\.site)/?[^\s,;]*", re.I)
MAX_CV_CHARS = 7000


@dataclass
class Profile:
    summary: str = ""
    skills: list[str] = field(default_factory=lambda: list(DEFAULT_SKILLS))
    target_roles: list[str] = field(default_factory=lambda: list(DEFAULT_ROLES))
    preferences: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_PREFS))

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Profile":
        prefs = {**DEFAULT_PREFS, **(data.get("preferences") or {})}
        return cls(data.get("summary") or "", list(data.get("skills") or []),
                   list(data.get("target_roles") or []), prefs)

    def pref(self, key: str) -> Any:
        return self.preferences.get(key, DEFAULT_PREFS.get(key))


def get_profile(s: Session) -> Profile:
    row = s.get(JobProfile, 1)
    if row is None:
        return Profile()
    return Profile.from_json({"summary": row.summary, "skills": row.skills, "target_roles": row.target_roles,
                              "preferences": row.preferences})


def store_profile(s: Session, p: Profile, now: datetime) -> None:
    row = s.get(JobProfile, 1)
    if row is None:
        row = JobProfile(id=1)
        s.add(row)
    row.summary = p.summary or None
    row.skills = list(p.skills)
    row.target_roles = list(p.target_roles)
    row.preferences = dict(p.preferences)
    row.updated_at = now
    s.flush()


def has_profile_row(s: Session) -> bool:
    return s.get(JobProfile, 1) is not None


# --- CV ---------------------------------------------------------------------------


def find_portfolio(text: str) -> str | None:
    m = _PORTFOLIO_RE.search(text)
    if not m:
        return None
    url = m.group(0).rstrip(".)")
    return url if url.lower().startswith("http") else "https://" + url


def sanitize_cv(text: str) -> str:
    """Buang kontak pribadi sebelum CV dikirim ke LLM (HANDOFF bagian 5)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    # Baris pertama CV biasanya nama: buang bila 1-5 kata tanpa angka dan tanpa kata kunci isi CV.
    if lines and re.fullmatch(r"[A-Za-z.' ,-]{2,60}", lines[0].strip()) and len(lines[0].split()) <= 5 \
            and not re.search(r"curriculum|resume|cv\b|profil|summary|ringkasan", lines[0], re.I):
        lines = lines[1:]
    out = _PERSONAL_LINE_RE.sub("", "\n".join(lines))
    for pat in _CONTACT_PATTERNS:
        out = pat.sub(" ", out)
    out = "\n".join(" ".join(ln.split()) for ln in out.splitlines() if ln.strip())
    return out[:MAX_CV_CHARS]


def strip_contacts(text: str) -> str:
    """Email, nomor telepon, tautan, dan NIK dibuang (teks bebas yang akan dikirim ke LLM)."""
    for pat in _CONTACT_PATTERNS:
        text = pat.sub(" ", text)
    return text


def skills_in_text(text: str) -> list[str]:
    low = text.lower()
    return [name for name, pat in SKILL_PATTERNS.items() if re.search(pat, low)]


def canonical_skill(name: str) -> str:
    """"mysql" -> "SQL (MySQL)", "power bi" -> "Power BI"; nama lain dirapikan apa adanya."""
    n = " ".join(str(name).split())[:40]
    for canon, pat in SKILL_PATTERNS.items():
        if n.lower() == canon.lower() or re.fullmatch(rf"(?:{pat})", n.lower()):
            return canon
    # "Python (pandas)", "machine learning dasar", "R Studio": tepat satu pola katalog yang cocok.
    hits = [c for c, pat in SKILL_PATTERNS.items() if re.search(pat, n.lower())]
    if len(hits) == 1 and len(n.split()) <= 4:
        return hits[0]
    return n


def merge_unique(base: list[str], extra: list[str]) -> list[str]:
    seen = {x.lower() for x in base}
    out = list(base)
    for x in extra:
        if x and x.lower() not in seen:
            out.append(x)
            seen.add(x.lower())
    return out


def extract_pdf_text(data: bytes, max_pages: int = 5) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages[:max_pages])
