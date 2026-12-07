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
    "jobstreet.co.id": {"jobid"},
    "kalibrr.com": set(),
    "kalibrr.id": set(),
    "glints.com": set(),
}
# Domain redirect/tracking: parameter bisa jadi penting (tujuan redirect), jadi tidak dibuang.
_TRACKING_HOST_RE = re.compile(
    r"(?:^|\.)(?:click|links?|email|e|mail|t|track(?:ing)?|url\d*|cts?|trk|go|em|r|u\d+|s)\.|"
    r"(?:^|\.)(?:sendgrid\.net|mandrillapp\.com|list-manage\.com|awstrack\.me|mailgun\.org|"
    r"sparkpostmail\.com|mailchi\.mp|customeriomail\.com|braze\.com)$",
    re.I,
)
# Tautan klik Indeed (sponsor/redirect) tanpa jk: tujuan ada di parameter (ad=, mo=, ...), jangan dibuang.
_INDEED_CLICK_RE = re.compile(r"^(?:/m)?(?:/(?:pagead|rc))?/clk(?:/|$)", re.I)
_TRACKING_PARAM_RE = re.compile(
    r"^(?:utm_.*|trk.*|tracking.*|refid|ref|lipi|midtoken|midsig|eid|otptoken|ssid|mcid|"
    r"src|source|from|cid|sid|campaign.*|gclid|fbclid|mc_.*|_hs.*|hs.*|si|sc_.*|jobsearch.*|"
    r"tk|alid|ad|sjdu|acatk|pub|xkcb|xpse|xfps|xfwb)$",
    re.I,
)
_LINKEDIN_JOB_RE = re.compile(r"^/(?:comm/)?jobs/view/(?:[^/]*?-)?(\d{6,})", re.I)
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Glints: /id/opportunities/jobs/<uuid> atau bentuk lama /opportunities/jobs/<slug>/<uuid>
_GLINTS_JOB_RE = re.compile(rf"^(?:/[a-z]{{2}})?/opportunities/jobs/(?:[^/]+/)?({_UUID})/?$", re.I)
# JobStreet (SEEK): /id/job/<id> atau /job/<id>[/...]
_JOBSTREET_JOB_RE = re.compile(r"^(?:/[a-z]{2})?/job/(\d{5,})(?:/.*)?$", re.I)
# Kalibrr: /c/<perusahaan>/jobs/<id>[/<slug>], boleh berawalan lokale (/id-ID)
_KALIBRR_JOB_RE = re.compile(r"^(?:/[a-z]{2}(?:-[a-z]{2})?)?/c/([^/]+)/jobs/(\d+)(?:/[^/]*)?/?$", re.I)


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
    if site == "indeed.com" and not _TRACKING_HOST_RE.search(host):
        jk = next((v for k, v in params if k.lower() in ("jk", "vjk")), None)
        if jk:
            return f"https://{host}/viewjob?jk={jk}"
    if _TRACKING_HOST_RE.search(host) or (site == "indeed.com" and _INDEED_CLICK_RE.match(path)):
        pass  # tautan redirect email: parameternya menentukan tujuan, biarkan
    elif site is not None:
        keep = _KEEP_PARAMS[site]
        kept = [(k, v) for k, v in params if k.lower() in keep]
        if kept or _job_key(site, host, path):
            params = kept  # tautan lowongan: identitasnya ada di path / parameter penting
        else:  # halaman lain di situs itu (pencarian dst.): buang hanya parameter tracking
            params = [(k, v) for k, v in params if not _TRACKING_PARAM_RE.match(k)]
    else:
        params = [(k, v) for k, v in params if not _TRACKING_PARAM_RE.match(k)]
    query = urlencode(sorted(params))
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return urlunsplit(("https", parts.netloc.lower().split("@")[-1], path, query, ""))


def _job_key(site: str | None, host: str, path: str) -> str | None:
    """Kunci lowongan dari id di path (lokale, slug, subdomain regional tidak dihitung). None bila bukan
    tautan lowongan langsung di situs itu."""
    if site == "glints.com" and (m := _GLINTS_JOB_RE.match(path)):
        return f"glints.com/opportunities/jobs/{m.group(1).lower()}"
    if site in ("jobstreet.com", "jobstreet.co.id") and (m := _JOBSTREET_JOB_RE.match(path)):
        return f"{host}/job/{m.group(1)}"
    if site in ("kalibrr.com", "kalibrr.id") and (m := _KALIBRR_JOB_RE.match(path)):
        return f"kalibrr.com/c/{m.group(1).lower()}/jobs/{m.group(2)}"
    return None


def normalize_url(url: str | None) -> str | None:
    """Kunci dedup dari URL: host tanpa www + path + parameter penting, huruf kecil untuk host.
    Lowongan Glints/JobStreet/Kalibrr/Indeed: kunci dari id lowongan (tahan beda lokale/slug/host regional)."""
    cleaned = clean_url(url)
    if cleaned is None:
        return None
    parts = urlsplit(cleaned)
    host = _base_host(parts.netloc)
    path = parts.path.rstrip("/") or "/"
    site = _site(host)
    if (key := _job_key(site, host, path)) is not None:
        return key
    if site == "indeed.com" and path == "/viewjob" and parts.query.startswith("jk="):
        return f"indeed.com/viewjob?{parts.query}"  # jk global: id.indeed.com == indeed.com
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
