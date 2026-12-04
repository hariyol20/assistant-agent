"""Filter KODE sebelum LLM (PRD bagian 9: hemat kuota LLM gratis). Fungsi murni + unit test.

Lolos bila: judul cocok peran data, bukan senior/lead/manager/head/principal (dan sejenisnya), bukan
magang/part-time, syarat pengalaman minimum <= max_experience_years (bawaan 2), lokasi Jakarta/Bekasi/
remote yang menerima kandidat Indonesia (lokasi kosong = biarkan LLM menilai), usia <= 14 hari, tanpa
kata kunci yang dihindari, gaji (bila jelas dalam Rupiah) tidak di bawah gaji minimum.
"""

import re
from dataclasses import dataclass
from datetime import date

from app.jobs.profile import Profile

ROLE_RE = re.compile(
    r"data\s*(?:analyst|analis|analytics?|scien(?:tist|ce)|engineer|specialist|officer|management|quality)|"
    r"analis\s+data|research\s+analyst|analis\s+riset|business\s+intelligence|\bbi\s+(?:analyst|developer|engineer|specialist)|"
    r"business\s+analyst|analytics|statisti(?:cian|k|cal)|insights?\s+analyst|reporting\s+analyst|"
    r"machine\s+learning|\bml\s+engineer|quantitative\s+analyst|market\s+research",
    re.I,
)
SENIOR_RE = re.compile(
    r"\b(?:senior|sr\.?|lead|leader|manager|mgr|head|principal|director|direktur|vp|vice\s+president|chief|"
    r"supervisor|spv|kepala|staff\s+engineer|architect)\b",
    re.I,
)
INTERN_RE = re.compile(r"\b(?:intern|internship|interns|magang|pkl|praktik\s+kerja|kerja\s+praktik)\b", re.I)
PARTTIME_RE = re.compile(r"\b(?:part[\s-]?time|paruh\s+waktu|freelance|freelancer)\b", re.I)
_EXP_NUM_RE = re.compile(
    r"(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to|sampai|s/d|hingga)\s*(\d{1,2}))?\s*\+?\s*"
    r"(?:tahun|thn|th\b|years?|yrs?)",
    re.I,
)
_EXP_CONTEXT_RE = re.compile(r"pengalaman|berpengalaman|experience|experienced|exp\b|bekerja|working", re.I)
_LOC_ALIASES = {
    "jakarta": r"jakarta|dki|jabodetabek|jaksel|jakbar|jaktim|jakut|jakpus|south jakarta|west jakarta",
    "bekasi": r"bekasi|cikarang",
    "remote": r"remote|wfh|work from home|anywhere",
}
REMOTE_REGION_OK_RE = re.compile(
    r"worldwide|anywhere|global|asia|apac|indonesia|southeast|sea\b|asean|utc\s*\+\s*[5-9]|gmt\s*\+\s*[5-9]|"
    r"emea\s*,\s*apac|no restriction",
    re.I,
)
_IDR_HINT_RE = re.compile(r"rp|idr|jt|juta|rb|ribu|\d{1,3}(?:\.\d{3}){2,}", re.I)


@dataclass(frozen=True)
class Candidate:
    """Data lowongan untuk filter (teks lengkap deskripsi boleh lebih panjang dari snippet tersimpan)."""

    title: str
    company: str | None = None
    location: str | None = None
    work_mode: str | None = None
    job_type: str | None = None
    salary: str | None = None
    text: str = ""  # deskripsi/snippet lengkap
    posted: date | None = None


def min_experience_years(text: str) -> int | None:
    """Syarat pengalaman MINIMUM terkecil yang disebut ("2-3 tahun pengalaman" -> 2). None bila tidak ada."""
    found: list[int] = []
    for m in _EXP_NUM_RE.finditer(text):
        window = text[max(0, m.start() - 50): m.end() + 60]
        if not _EXP_CONTEXT_RE.search(window):
            continue
        n = int(m.group(1))
        if 0 <= n <= 30:
            found.append(n)
    return min(found) if found else None


def role_matches(title: str, profile: Profile) -> bool:
    if ROLE_RE.search(title):
        return True
    t = title.lower()
    for role in profile.target_roles:
        r = re.sub(r"\(.*?\)", "", role).strip().lower()
        if r and r in t:
            return True
    return False


def _loc_ok(location: str, profile: Profile) -> tuple[bool, str]:
    loc = location.lower()
    wanted = [str(x).lower() for x in profile.pref("locations") or []]
    pats = [_LOC_ALIASES.get(w, re.escape(w)) for w in wanted]
    if not any(re.search(p, loc) for p in pats):
        if re.search(r"^\s*indonesia\s*$", loc):
            return True, ""  # kota tidak disebut: biarkan LLM menilai
        return False, f"lokasi {location}"
    if re.search(_LOC_ALIASES["remote"], loc) and not re.search(_LOC_ALIASES["jakarta"] + "|" + _LOC_ALIASES["bekasi"], loc):
        region = re.search(r"\((.*?)\)", location)
        if region and region.group(1).strip() and not REMOTE_REGION_OK_RE.search(region.group(1)):
            return False, f"remote hanya untuk {region.group(1).strip()}"
    return True, ""


def _salary_below(salary: str | None, minimum: int | None) -> bool:
    if not salary or not minimum or not _IDR_HINT_RE.search(salary):
        return False
    from app.finance.parsing import find_amounts

    values = [a.value for a in find_amounts(salary) if a.value >= 100_000]
    return bool(values) and max(values) < minimum


def check(c: Candidate, profile: Profile, today: date) -> str | None:
    """None = lolos; selain itu alasan ditolak (disimpan di filter_reason)."""
    title = " ".join(c.title.split())
    if not title:
        return "judul kosong"
    if SENIOR_RE.search(title):
        return "level senior/manajerial"
    if INTERN_RE.search(title) or INTERN_RE.search(c.job_type or ""):
        return "magang"
    if PARTTIME_RE.search(title) or PARTTIME_RE.search(c.job_type or ""):
        return "part-time/freelance"
    if not role_matches(title, profile):
        return "bukan peran data"
    blob = " ".join(x for x in (title, c.company or "", c.text) if x).lower()
    for kw in profile.pref("avoid_keywords") or []:
        if kw and re.search(rf"(?<!\w){re.escape(str(kw).lower())}(?!\w)", blob):
            return f"kata dihindari: {kw}"
    max_exp = int(profile.pref("max_experience_years") or 2)
    exp = min_experience_years(f"{title}\n{c.text}")
    if exp is not None and exp > max_exp:
        return f"pengalaman min {exp} tahun"
    location = " ".join(filter(None, [c.location or "", "remote" if (c.work_mode or "").lower() == "remote"
                                       and "remote" not in (c.location or "").lower() else ""]))
    if location.strip():
        ok, why = _loc_ok(location, profile)
        if not ok:
            return why
    max_age = int(profile.pref("max_age_days") or 14)
    if c.posted is not None and (today - c.posted).days > max_age:
        return f"lebih dari {max_age} hari"
    if _salary_below(c.salary, profile.pref("min_salary")):
        return "gaji di bawah minimum"
    return None
