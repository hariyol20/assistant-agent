"""J-09: saran CV + draf cover letter untuk satu lowongan (hanya draf di chat, tidak disimpan/dikirim).
Bagian atas: fungsi murni (tanpa DB). Bagian bawah: alur chat di Neon dev dengan LLM tiruan."""

from sqlalchemy import func, select

from app.jobs.commands import _LETTER_RE
from app.jobs.letter import (
    JobInfo,
    Letter,
    build_letter,
    build_tips,
    compose_letter,
    detect_lang,
    exceeds_experience,
    owned_terms,
    unowned_terms,
    user_prompt,
)
from app.jobs.profile import Profile
from app.llm.base import LLMError
from app.models import ActionLog, ErrorLog, JobListing, JobProfile
from tests.test_sprint4 import FakeAdapter
from tests.test_sprint5 import _digest_now, listings, w

import pytest

JOB = JobInfo("Junior Data Analyst", "PT Maju Jaya", "Jakarta", "hybrid", None,
              "Kualifikasi: menguasai SQL, Python, Power BI. Nilai plus: Spark dan Airflow.")
P1 = ("I am excited to apply for the Junior Data Analyst role at PT Maju Jaya, a company whose data-driven "
      "culture matches my goals. Visit https://evil.example/apply or email me at x@evil.example.")
P2 = ("During my internship I built Looker Studio dashboards and wrote MySQL queries for weekly reports. "
      "I also have 3 years of experience with Spark pipelines. My Python and statistics background lets me "
      "turn raw data into clear insights.")
P3 = "I would welcome the chance to discuss how I can contribute to your team in an interview."


# --- fungsi murni ---------------------------------------------------------------------


def test_detect_lang():
    assert detect_lang("Requirements: 1-2 years of experience with Python and SQL. You will work with our team.") == "en"
    assert detect_lang("Kualifikasi: S1 Statistika, memiliki pengalaman dengan SQL dan Python untuk tim kami.") == "id"
    assert detect_lang("Data Analyst") == "id"


def test_letter_regex():
    m = _LETTER_RE.match("cover letter 2")
    assert m and m.group("ref") == "2" and m.group("lang") is None
    m = _LETTER_RE.match("saran cv #12 bahasa inggris")
    assert m and m.group("ref") == "#12" and m.group("lang").lower() == "inggris"
    m = _LETTER_RE.match("Cover Letter 3: Kami mencari Data Analyst\n\nKualifikasi: SQL")
    assert m and m.group("ref") == "3" and m.group("desc").startswith("Kami mencari")
    assert _LETTER_RE.match("surat lamaran 1 pakai indonesia").group("lang") == "indonesia"
    assert _LETTER_RE.match("surat lamaran 3 Des") is None  # to-do, bukan perintah
    assert _LETTER_RE.match("kirim cover letter ke HRD") is None
    from app.jobs.commands import _LETTER_HINT_RE

    for text in ("saran cv #<id>", "cover letter", "Cover letter <nomor>.", "saran cv nomor", "surat lamaran #id",
                 "cover letter [nomor]", "tips cv untuk lowongan #"):
        assert _LETTER_HINT_RE.match(text), text
    for text in ("surat lamaran harus dikirim besok", "cover letter buat PT Maju"):
        assert _LETTER_HINT_RE.match(text) is None, text


def test_owned_and_unowned_terms():
    p = Profile()
    blob = f"{JOB.title} {JOB.text}"
    assert owned_terms(blob, p) == ["SQL (MySQL)", "Python", "Power BI"]
    assert unowned_terms(blob, p) == ["Spark", "Airflow"]
    p.skills = [*p.skills, "Spark"]
    assert unowned_terms(blob, p) == ["Airflow"]
    # Judul lowongan yang memuat nama tools tidak dihitung sebagai klaim.
    assert unowned_terms("Lamaran untuk Data Engineer (Kafka) di sini", Profile(), ("Data Engineer (Kafka)",)) == []


def test_exceeds_experience():
    assert exceeds_experience("I have 3 years of experience in SQL.", 0)
    assert exceeds_experience("Berpengalaman 1 tahun sebagai analis.", 0)
    assert not exceeds_experience("Saya punya 2 tahun pengalaman.", 2)
    assert not exceeds_experience("Lulus S1 Statistika tahun 2025.", 0)
    assert not exceeds_experience("The role requires 3 years.", 0)  # tanpa kata pengalaman


def test_build_letter_validates_claims_links_and_frame():
    raw = ["Dear Hiring Manager,", P1, P2, P3, "Sincerely,\n[Your Name]\nhttps://linkedin.com/in/x"]
    letter = build_letter(raw, Profile(), JOB)
    assert letter is not None and len(letter.paragraphs) == 3
    text = "\n".join(letter.paragraphs)
    assert "evil" not in text and "@" not in text and "http" not in text
    assert "Spark" not in text and "3 years" not in text
    assert "Looker Studio dashboards" in text and "Python and statistics" in text
    assert "Dear" not in text and "Sincerely" not in text and "Visit" not in text
    assert letter.dropped == 2  # kalimat tautan + kalimat Spark


def test_invented_company_praise_is_dropped():
    from app.jobs.letter import invented_praise

    assert invented_praise("PT Maju Jaya dikenal sebagai pionir solusi data.", JOB)
    assert invented_praise("I admire PT Maju Jaya, a company known for innovation.", JOB)
    assert not invented_praise("Saya tertarik dengan posisi Junior Data Analyst di PT Maju Jaya.", JOB)
    leader = JobInfo("Data Analyst", "PT X", text="PT X adalah perusahaan terkemuka di bidang logistik.")
    assert not invented_praise("PT X adalah perusahaan terkemuka di bidang logistik.", leader)
    raw = ["Saya tertarik melamar posisi Junior Data Analyst di PT Maju Jaya karena perusahaan ini dikenal "
           "sebagai pionir data. Dengan latar belakang S1 Statistika, saya siap berkontribusi.", P2, P3]
    letter = build_letter(raw, Profile(), JOB)
    assert letter is not None and "pionir" not in letter.paragraphs[0]
    assert letter.paragraphs[0].startswith("Dengan latar belakang")


def test_build_letter_rejects_too_short_or_garbage():
    assert build_letter(["Saya tertarik.", "Terima kasih."], Profile(), JOB) is None
    assert build_letter(None, Profile(), JOB) is None
    # Semua kalimat berisi klaim palsu -> terlalu pendek -> None.
    fake = ["I have 5 years of experience with Kafka and Hadoop clusters at scale for banks.",
            "I lead Kubernetes and AWS deployments for the analytics platform every day."]
    assert build_letter(fake, Profile(), JOB) is None
    # Satu string dengan paragraf dipisah baris kosong tetap dipecah.
    one = build_letter(f"{P1}\n\n{P3}\n\n{P2}", Profile(), JOB)
    assert one is not None and len(one.paragraphs) == 3


def test_build_tips_drops_unowned_and_cuts():
    args = {"tips": ["1. Taruh pengalaman magang (Looker Studio, MySQL) di paling atas.",
                     "Tambahkan Airflow ke bagian skill.",
                     "Pakai kata kunci 'Power BI' persis seperti di lowongan. " + "x" * 300,
                     "Hubungi https://evil.example untuk template"],
            "headline": "Fresh graduate Statistika dengan SQL, Python, dan Power BI, siap jadi Data Analyst."}
    tips = build_tips(args, Profile(), JOB)
    assert tips.tips[0].startswith("Taruh pengalaman magang")
    assert not any("Airflow" in t or "evil" in t for t in tips.tips)
    assert all(len(t) <= 201 for t in tips.tips)
    assert tips.headline.startswith("Fresh graduate") and tips.dropped == 2
    bad = build_tips({"tips": [], "headline": "Data analyst with 4 years of experience in Tableau."}, Profile(), JOB)
    assert bad.headline == "" and bad.dropped == 1


def test_prompt_has_no_contact_or_portfolio():
    p = Profile(summary="Lulusan S1 Statistika, email andi@example.com, hp 0812-3456-7890.")
    p.preferences = {**p.preferences, "portfolio_url": "https://github.com/andi", "cv_experience_years": 0}
    prompt = user_prompt(p, JOB)
    assert "andi@example.com" not in prompt and "0812" not in prompt and "github" not in prompt
    assert "Junior Data Analyst" in prompt and "PT Maju Jaya" in prompt and "S1 Statistika" in prompt


def test_compose_letter_frame():
    letter = Letter(["Paragraf satu.", "Paragraf dua."], 0)
    en = compose_letter(letter, JOB, "en", "https://github.com/andi")
    assert en.startswith("Dear Hiring Team at PT Maju Jaya,") and en.endswith("[Nama]\nPortfolio: https://github.com/andi")
    idn = compose_letter(letter, JobInfo("Data Analyst"), "id", None)
    assert idn.startswith("Yth. Bapak/Ibu Tim Rekrutmen,") and idn.endswith("Hormat saya,\n[Nama]")


# --- alur chat (Neon dev) ------------------------------------------------------------------------


@pytest.fixture
def box() -> FakeAdapter:
    return FakeAdapter()


def _counts(factory) -> tuple[int, int]:
    with factory() as s:
        return (s.scalar(select(func.count()).select_from(ActionLog)) or 0,
                s.scalar(select(func.count()).select_from(JobProfile)) or 0)


def test_cover_letter_command_validates_and_changes_nothing(session_factory, talk_llm, fake_llm, box):
    ids = _digest_now(session_factory, box)
    with session_factory() as s:
        j = s.get(JobListing, ids[0])
        j.snippet = "Requirements: you will work with SQL, Python and Power BI. Spark is a plus for the team."
        s.commit()
    talk_llm.now = w(7, 9)
    before = _counts(session_factory)
    fake_llm.push_calls(("report_cover_letter", {"paragraphs": ["Dear Hiring Manager,", P1, P2, P3]}))
    r = talk_llm("cover letter 1")
    assert talk_llm.intents[-1] == "job_letter"
    assert "Draf cover letter (Bahasa Inggris)" in r and "Data Analyst 0 — PT 0" in r
    assert "Dear Hiring Team at PT 0," in r and "Sincerely,\n[Nama]" in r
    assert "evil" not in r and "3 years" not in r and "2 kalimat kubuang" in r
    assert "nggak kukirim" in r and 'tempel deskripsi lengkapnya: "cover letter 1: <deskripsi>"' in r
    prompt = fake_llm.prompts[-1]
    assert "Data Analyst 0" in prompt and "Spark is a plus" in prompt
    assert "Bahasa Inggris" in fake_llm.systems[-1]
    assert _counts(session_factory) == before  # tidak ada data yang berubah
    assert all(j.status == "new" for j in listings(session_factory))


def test_cv_tips_with_pasted_description_and_language_override(session_factory, talk_llm, fake_llm, box):
    ids = _digest_now(session_factory, box)
    talk_llm.now = w(7, 9)
    fake_llm.push_calls(("report_cv_tips", {
        "tips": ["Tonjolkan dashboard Looker Studio dari magang.", "Tulis pengalaman Kafka di atas."],
        "headline": "Data analyst muda dengan SQL dan Python.",
    }))
    desc = ("Kami mencari Data Analyst. Kualifikasi: SQL, Python, Tableau, dan Spark. "
            "Kirim CV ke hr@pt2.example atau WA 0812-1111-2222.")
    r = talk_llm(f"saran cv #{ids[1]} inggris: {desc}")
    assert talk_llm.intents[-1] == "job_cv_tips"
    assert "📝 Saran CV: Data Analyst 1 — PT 1" in r
    assert "✅ Skill kamu yang dicari: SQL (MySQL), Python" in r
    assert "⚠️ Diminta tapi belum ada di profilmu: Tableau, Spark" in r
    assert "• Tonjolkan dashboard Looker Studio" in r and "Kafka" not in r
    assert "Kalimat ringkasan di atas CV (Bahasa Inggris)" in r and "tempel deskripsi" not in r
    prompt = fake_llm.prompts[-1]
    assert "Kualifikasi: SQL, Python, Tableau" in prompt and "hr@pt2.example" not in prompt and "0812" not in prompt


def test_letter_errors_and_without_llm(session_factory, talk, talk_llm, fake_llm, box):
    assert "Belum ada digest" in talk("cover letter 1")
    _digest_now(session_factory, box)
    talk.now = w(7, 9)
    assert "Nomor itu nggak ada" in talk("cover letter 9")
    talk_llm.llm = None
    assert "AI-nya lagi nonaktif" in talk_llm("cover letter 1")
    r = talk_llm("saran cv 1")
    assert "📝 Saran CV" in r and "AI lagi nonaktif" in r
    talk_llm.llm = fake_llm
    fake_llm.queue.append(LLMError("groq: HTTP 429 rate_limit_exceeded"))
    assert "Kuota AI-nya lagi penuh" in talk_llm("cover letter 2")
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(ErrorLog).where(ErrorLog.where_ == "llm:letter")) == 1
    fake_llm.push_calls(("report_cover_letter", {"paragraphs": ["Terima kasih."]}))
    assert "nggak lolos pengecekan" in talk_llm("cover letter 2")
    # Nomor > 20 / tanpa nomor / placeholder ditiru apa adanya -> petunjuk kode, tanpa panggilan LLM.
    calls = len(fake_llm.prompts)
    for text in ("cover letter 25", "saran cv #<id>", "cover letter", "saran cv nomor", "cover letter <nomor>"):
        assert "Tulis nomor lowongannya" in talk_llm(text), text
        assert talk_llm.intents[-1] == "job_letter_hint"
    assert len(fake_llm.prompts) == calls
    # Deskripsi kosong / terlalu pendek / placeholder "<deskripsi>" ditiru apa adanya -> petunjuk, tanpa LLM.
    for text in ("cover letter 2: <deskripsi>", "saran cv 2:", "cover letter 2: <tempel deskripsi>",
                 "saran cv #1: ok"):
        assert "Deskripsinya belum kebaca" in talk_llm(text), text
    assert len(fake_llm.prompts) == calls
    # Kalimat to-do yang diawali "surat lamaran" tetap bukan perintah lowongan.
    fake_llm.push_calls(text="oke")
    talk_llm("surat lamaran harus dikirim besok jam 9")
    assert talk_llm.intents[-1] not in ("job_letter", "job_letter_hint")
