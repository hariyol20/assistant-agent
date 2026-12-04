"""Normalisasi URL lowongan dan kunci dedup (HANDOFF bagian 4 dan 6).

URL email alert penuh parameter tracking, jadi dedup memakai URL yang dibersihkan
(`url_normalized`) dengan cadangan lower(company|title|location) (`dedup_key`).
Tidak ada permintaan jaringan di sini (redirect tidak diikuti: tanpa scraping).
"""

import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Parameter yang mengidentifikasi lowongan; parameter lain dianggap tracking dan dibuang.
_KEEP_PARAMS = {
    "indeed.com": {"jk", "vjk"},
    "linkedin.com": {"currentjobid"},
    "jobstreet.com": {"jobid"},
    "kalibrr.com": set(),
    "glints.com": set(),
}
# Domain redirect/tracking: parameter bisa jadi penting (tujuan redirect), jadi tidak dibuang.
_TRACKING_HOST_RE = re.compile(r"(?:^|\.)(?:click|links?|email|e|mail|t|track(?:ing)?|url\d*)\.", re.I)
_TRACKING_PARAM_RE = re.compile(
    r"^(?:utm_.*|trk.*|tracking.*|refid|ref|lipi|midtoken|midsig|eid|otptoken|ssid|mcid|"
    r"src|source|from|cid|sid|campaign.*|gclid|fbclid|mc_.*|_hs.*|hs.*|si|sc_.*|jobsearch.*|"
    r"tk|alid|ad|sjdu|acatk|pub|xkcb|xpse|xfps|xfwb)$",
    re.I,
)
_LINKEDIN_JOB_RE = re.compile(r"^/(?:comm/)?jobs/view/(?:[^/]*?-)?(\d{6,})", re.I)


def _base_host(host: str) -> str:
    host = host.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def _site(host: str) -> str | None:
    for site in _KEEP_PARAMS:
        if host == site or host.endswith("." + site):
            return site
    return None


def clean_url(url: str | None) -> str | None:
    """URL tanpa parameter tracking (dipakai untuk ditampilkan dan dedup). None bila bukan http(s)."""
    if not url:
        return None
    url = url.strip()
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    host = _base_host(parts.netloc)
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    site = _site(host)
    if site == "linkedin.com":
        m = _LINKEDIN_JOB_RE.match(path)
        if m:
            return f"https://www.linkedin.com/jobs/view/{m.group(1)}/"
    params = parse_qsl(parts.query, keep_blank_values=False)
    if site == "indeed.com":
        jk = next((v for k, v in params if k.lower() in ("jk", "vjk")), None)
        if jk:
            return f"https://{host}/viewjob?jk={jk}"
    if _TRACKING_HOST_RE.search(host):
        pass  # tautan redirect email: parameternya menentukan tujuan, biarkan
    elif site is not None:
        keep = _KEEP_PARAMS[site]
        params = [(k, v) for k, v in params if k.lower() in keep]
    else:
        params = [(k, v) for k, v in params if not _TRACKING_PARAM_RE.match(k)]
    query = urlencode(sorted(params))
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return urlunsplit(("https", parts.netloc.lower().split("@")[-1], path, query, ""))


def normalize_url(url: str | None) -> str | None:
    """Kunci dedup dari URL: host tanpa www + path + parameter penting, huruf kecil untuk host."""
    cleaned = clean_url(url)
    if cleaned is None:
        return None
    parts = urlsplit(cleaned)
    host = _base_host(parts.netloc)
    path = parts.path.rstrip("/") or "/"
    return host + path + (f"?{parts.query}" if parts.query else "")


def _norm_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    text = re.sub(r"\b(?:pt|tbk|cv|inc|ltd|llc)\b\.?", " ", text.lower())
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def dedup_key(company: str | None, title: str | None, location: str | None) -> str | None:
    """lower(company|title|location). None bila perusahaan atau judul kosong (terlalu lemah)."""
    c, t = _norm_text(company), _norm_text(title)
    if not c or not t:
        return None
    return f"{c}|{t}|{_norm_text(location)}"
