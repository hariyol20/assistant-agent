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
    r"linkedin\.com/(?:comm/)?(?:feed|messaging|mynetwork|notifications|in/|me/)",
    re.I,
)
# Karakter tak terlihat pengisi pratinjau email (mis. U+034F di LinkedIn): buang, boros token.
_INVISIBLE_RE = re.compile("[\u034f\u00ad\u200b-\u200f\u2060\ufeff\u180e]")


class _Converter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[str] = []
        self._index: dict[str, int] = {}
        self._skip = 0
        self._href: list[str | None] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self._skip += 1
        if tag in _BLOCK:
            self.parts.append("\n")
        if tag == "a":
            self._href.append(dict(attrs).get("href"))

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP and self._skip:
            self._skip -= 1
        if tag == "a" and self._href:
            href = self._href.pop()
            ref = self.ref_for(href)
            if ref:
                self.parts.append(f" [{ref}] ")
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)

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
