"""Tampilan link, catatan, dan lampiran satu tugas di dashboard (dipakai halaman To-Do dan pencarian).

Link hanya http/https (diambil lewat `urls_in`), semua teks di-escape, `rel="noopener noreferrer"`. Berkas
dilayani lewat /dashboard/lampiran/<id> (membutuhkan sesi); foto tampil kecil di tempat, berkas lain berupa tautan unduh.
"""

from collections.abc import Sequence
from html import escape

from app.tasks.attachments import URL_RE, note_lines, size_text
from app.tasks.report_data import FileRef

IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")
MAX_INLINE_IMAGES = 6  # tiap foto = satu pengambilan dari Telegram; sisanya jadi tautan biasa
SHORT_URL = 60


class Budget:
    """Jatah foto yang boleh ditampilkan langsung dalam satu halaman."""

    def __init__(self, inline_images: int = MAX_INLINE_IMAGES) -> None:
        self.inline_images = inline_images

    def take(self) -> bool:
        if self.inline_images <= 0:
            return False
        self.inline_images -= 1
        return True


def is_image(mime: str, kind: str) -> bool:
    return kind == "photo" or mime.lower() in IMAGE_TYPES


def _linkify(text: str) -> str:
    out, last = [], 0
    for m in URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;:!?)]}")
        end = m.start() + len(url)
        shown = url if len(url) <= SHORT_URL else url[: SHORT_URL - 1] + "…"
        out.append(escape(text[last:m.start()]))
        out.append(f'<a href="{escape(url)}" rel="noopener noreferrer" title="{escape(url)}">{escape(shown)}</a>')
        last = end
    out.append(escape(text[last:]))
    return "".join(out)


def file_html(f: FileRef, budget: Budget | None) -> str:
    href = f"/dashboard/lampiran/{f.id}"
    if is_image(f.mime, f.kind) and budget is not None and budget.take():
        return (f'<a class="att-pic" href="{href}"><img class="att-img" src="{href}" alt="{escape(f.name)}" '
                'loading="lazy"></a>')
    size = f" · {escape(size_text(f.size))}" if f.size else ""
    return f'<a class="att" href="{href}">📎 {escape(f.name)}{size}</a>'


def details_html(notes: str | None, files: Sequence[FileRef], budget: Budget | None = None) -> str:
    """Blok kecil di bawah judul tugas; "" bila tidak ada link/catatan/lampiran."""
    parts = [
        f'<span class="note">{"🔗" if kind == "link" else "📝"} {_linkify(text)}</span>'
        for kind, text in note_lines(notes)
    ]
    parts += [file_html(f, budget) for f in files]
    return f'<span class="att-box">{"".join(parts)}</span>' if parts else ""
