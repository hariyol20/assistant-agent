"""HTML -> teks ringkas. Tautan diganti penanda pendek [L1], [L2], ... (daftar URL disimpan terpisah).

Alasan: URL email alert panjang (ratusan karakter tracking) dan memboroskan token LLM; dengan penanda,
LLM hanya boleh menunjuk tautan yang BENAR-BENAR ada di email (kode memetakan penanda -> URL).
"""

import html
import re
from html.parser import HTMLParser

_BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "ul", "ol"}
_SKIP = {"style", "script", "head", "title"}
_JUNK_LINK_RE = re.compile(
    r"unsubscribe|berhenti|preferences|privacy|privasi|help|bantuan|settings|pengaturan|"
    r"/legal|terms|syarat|manage|kelola|feedback|app\.store|play\.google|apps\.apple|"
    r"facebook\.com|twitter\.com|x\.com/|instagram\.com|youtube\.com|tiktok\.com|"
    r"apps\.microsoft\.com|itunes\.apple\.com|"
    # navigasi LinkedIn di email alert (bukan lowongan)
    r"linkedin\.com/(?:comm/)?(?:feed|messaging|mynetwork|notifications|in/|me/)|"
    # navigasi/akun/artikel JobStreet, Glints, Kalibrr, Indeed (bukan lowongan)
    r"jobstreet\.[a-z.]+/(?:[a-z]{2}/)?(?:profile|career-advice|salary|companies|account|my-?activity|oauth|"
    r"login|sign-?in|sign-?up|about|contact|download|app/|job-?alerts?|email-preferences|community|"
    r"[a-z-]+-jobs(?:[/?#]|$))|"
    r"glints\.com/(?:[a-z]{2}/)?(?:profile|companies|about|blog|articles?|career-advice|login|signup|register|"
    r"notifications|dashboard|my-?jobs|job-?alerts?|download|employers?|opportunities/(?:jobs/explore|companies))|"
    r"kalibrr\.(?:com|id)/(?:[a-z]{2}-[a-z]{2}/)?(?:home|profile|job-board|companies|about|blog|login|signup|"
    r"notifications|dashboard|employers?|downloads?|c/[^/\s?#]+/?(?:[?#]|$))|"
    r"indeed\.com/(?:m/)?(?:account|myjobs|my-jobs|career|cmp/|salaries|hire|promo|legal|about|mobile|resume|"
    r"alert|q-|jobs\?|jobs/?(?:[?#]|$)|career-advice|profile)",
    re.I,
)
# Teks tautan yang jelas navigasi/langganan/aplikasi (untuk tautan redirect yang URL-nya tidak bisa dikenali).
# Dicocokkan PENUH terhadap teks tautan (huruf kecil, tanpa tanda baca di ujung); judul lowongan tidak cocok.
_JUNK_TEXT_RE = re.compile(
    r"(?:unsubscribe|berhenti berlangganan|hentikan langganan|berhenti menerima(?: email)?(?: ini)?|"
    r"(?:lihat|see|view|show|tampilkan)\s+(?:all|semua|more|lebih)\b.{0,40}|"
    r"(?:edit|kelola|ubah|atur|manage|change|update|hapus|delete|matikan|nonaktifkan|turn off)\b.{0,30}"
    r"(?:alerts?|notifikasi|notifications?|preferensi|preferences|pengaturan|settings|langganan|subscriptions?|"
    r"pemberitahuan)\b.{0,20}|"
    r"(?:kebijakan privasi|privacy(?: policy| notice)?|syarat (?:&|dan) ketentuan|terms(?: of use| of service| "
    r"(?:&|and) conditions)?|pusat bantuan|help(?: center| centre)?|bantuan|hubungi kami|contact us|"
    r"tentang kami|about us|feedback|umpan balik)|"
    r"(?:unduh|download|dapatkan|get)\b.{0,30}(?:app|aplikasi)\b.{0,20}|google play|app store|"
    r"(?:buka|open|lihat|view)\b.{0,20}(?:browser|aplikasi|app)\b.{0,20}|"
    r"facebook|instagram|twitter|youtube|tiktok|linkedin|jobstreet|glints|kalibrr|indeed)",
    re.I,
)
# Karakter tak terlihat pengisi pratinjau email (mis. U+034F di LinkedIn): buang, boros token.
_INVISIBLE_RE = re.compile("[\u034f\u00ad\u200b-\u200f\u2060\ufeff\u180e]")


def _is_junk_text(text: str) -> bool:
    t = _INVISIBLE_RE.sub("", text).strip(" \t.,:;!>»›→«‹←|-–—")
    return 0 < len(t) <= 80 and _JUNK_TEXT_RE.fullmatch(t) is not None


class _Converter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[str] = []
        self._index: dict[str, int] = {}
        self._skip = 0
        self._href: list[str | None] = []
        self._anchor: list[list[str]] = []  # teks tiap tautan yang sedang terbuka

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self._skip += 1
        if tag in _BLOCK:
            self.parts.append("\n")
        if tag == "a":
            self._href.append(dict(attrs).get("href"))
            self._anchor.append([])

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP and self._skip:
            self._skip -= 1
        if tag == "a" and self._href:
            href = self._href.pop()
            text = " ".join("".join(self._anchor.pop() if self._anchor else []).split())
            ref = None if _is_junk_text(text) else self.ref_for(href)
            if ref:
                self.parts.append(f" [{ref}] ")
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)
            if self._anchor:
                self._anchor[-1].append(data)

    def ref_for(self, href: str | None) -> str | None:
        if not href or not re.match(r"https?://", href.strip(), re.I) or _JUNK_LINK_RE.search(href):
            return None
        href = href.strip()
        if href not in self._index:
            self.links.append(href)
            self._index[href] = len(self.links)
        return f"L{self._index[href]}"


def _tidy(text: str) -> str:
    lines = []
    for line in _INVISIBLE_RE.sub("", text).splitlines():
        line = " ".join(line.split())
        if line:
            lines.append(line)
    return "\n".join(lines)


def html_to_text(raw: str) -> tuple[str, list[str]]:
    """(teks dengan penanda [Ln], daftar URL; URL ke-n = links[n-1])."""
    conv = _Converter()
    conv.feed(raw)
    conv.close()
    return _tidy("".join(conv.parts)), conv.links


_URL_RE = re.compile(r"https?://[^\s<>()\"']+", re.I)


def plain_with_refs(text: str) -> tuple[str, list[str]]:
    """Email teks biasa: URL telanjang diganti penanda [Ln]."""
    conv = _Converter()

    def sub(m: re.Match[str]) -> str:
        ref = conv.ref_for(m.group(0))
        return f"[{ref}]" if ref else ""

    return _tidy(_URL_RE.sub(sub, text)), conv.links


def strip_html(raw: str | None, limit: int | None = None) -> str:
    """HTML deskripsi lowongan -> teks satu spasi (tanpa penanda tautan)."""
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)
    text = " ".join(html.unescape(text).split())
    return text[:limit] if limit else text
