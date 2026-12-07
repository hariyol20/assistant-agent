"""K-09 fase B2: angka dan halaman To-Do (Postgres dev)."""

from datetime import UTC, date, datetime, time, timedelta

from app.finance.fmt import WIB, today_wib
from app.models import Task
from app.tasks.report_data import task_data
from app.web import charts
from app.web.modules import tasks as page

from .test_web import sign_in, web  # noqa: F401  (fixture `web`)

TODAY = date(2026, 12, 23)  # Rabu
MONDAY = date(2026, 12, 21)


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=WIB).astimezone(UTC)


def task(title, day=None, status="open", **extra) -> Task:
    return Task(title=title, due_date=day, status=status, priority=extra.pop("priority", 2), **extra)


def seed(session_factory, today: date = TODAY) -> None:
    d = lambda n: today + timedelta(days=n)  # noqa: E731
    with session_factory() as s:
        s.add_all([
            task("Sore", d(0), due_at=at(d(0), 15)),
            task("Pagi penting", d(0), due_at=at(d(0), 9), priority=1),
            task("Tanpa jam", d(0)),
            task("Besok", d(1), priority=3),
            task("Hari ke-7", d(7)),
            task("Hari ke-8", d(8)),
            task("Kemarin", d(-1)),
            task("Seminggu lalu", d(-7)),
            task("Basi", d(-20)),
            task("Kapan-kapan"),
            task("Dibatalkan", d(0), status="cancelled"),
            task("Tepat", d(-8), status="done", completed_at=at(d(-8), 23, 50)),
            task("Telat", d(-8), status="done", completed_at=at(d(-7), 0, 10)),
            task("Olahraga", d(2), recurrence="weekly:fri", series_id=900),
            task("Olahraga", d(9), recurrence="weekly:fri", series_id=900),
        ])
        s.commit()


def load(session_factory, today: date = TODAY):
    with session_factory() as s:
        return task_data(s, today)


def test_agenda_terlewat_dan_tanpa_tanggal(session_factory):
    seed(session_factory)
    d = load(session_factory)
    assert [day for day, _ in d.agenda] == [TODAY, date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 30)]
    assert [r.title for r in d.agenda[0][1]] == ["Pagi penting", "Sore", "Tanpa jam"]  # berjam dulu, urut jam
    assert (d.agenda[0][1][0].clock, d.agenda[0][1][0].high) == ("09.00", True)
    assert d.today_count == 3 and d.upcoming_count == 3  # besok, olahraga, hari ke-7
    assert [r.title for r in d.overdue] == ["Seminggu lalu", "Kemarin"]
    assert d.overdue_older == 1
    assert [r.title for r in d.undated] == ["Kapan-kapan"] and d.undated_total == 1
    assert d.priority == {1: 1, 2: 7, 3: 1}


def test_beban_dan_per_minggu(session_factory):
    seed(session_factory)
    d = load(session_factory)
    load_by_day = dict(d.load)
    assert len(d.load) == 14 and d.load[0][0] == MONDAY
    assert load_by_day[TODAY] == 3  # yang dibatalkan tidak dihitung
    assert load_by_day[date(2026, 12, 22)] == 1  # "Kemarin"
    weeks = {w.monday: w for w in d.weeks}
    first = weeks[date(2026, 12, 14)]  # d(-8) = 15 Des, d(-7) = 16 Des
    assert (first.on_time, first.late, first.missed, first.upcoming) == (1, 1, 1, 0)
    now_week = weeks[MONDAY]
    assert (now_week.missed, now_week.upcoming) == (1, 5)  # Kemarin; 3 hari ini + besok + olahraga
    assert d.weeks[0].total > 0  # minggu kosong di depan dibuang
    assert d.on_time_share == round(100 * 1 / (1 + 1 + 3))  # + Basi, Seminggu lalu, Kemarin


def test_tugas_berulang(session_factory):
    seed(session_factory)
    (series,) = load(session_factory).series
    assert (series.title, series.rule, series.next_day, series.remaining) == (
        "Olahraga", "tiap Jumat", date(2026, 12, 25), 2)


def test_tanpa_data(session_factory):
    d = load(session_factory)
    assert d.agenda == [(TODAY, [])] and d.on_time_share is None and len(d.weeks) == 1
    html = page.render(d)
    assert "Tidak ada tugas terbuka" in html and "Terlewat</h2>" not in html


def test_grafik_jumlah_sumbu_bulat():
    out = charts.count_columns([("1", 3, "Sen"), ("2", 0, "Sel")])
    assert ">4</text>" in out and ">2</text>" in out and out.count("<path") == 1
    stacked = charts.stacked_columns([("21 Des", [1, 0, 2])], [("a", "st-good"), ("b", "st-late"), ("c", "st-missed")])
    assert stacked.count("<rect") == 1 and stacked.count("<path") == 1 and 'class="legend wrap"' in stacked
    assert charts.stacked_columns([], []) == "" and charts.count_columns([]) == ""


def test_halaman_tugas_dan_escape(web, session_factory):  # noqa: F811
    seed(session_factory, today_wib(datetime.now(UTC)))
    with session_factory() as s:
        s.add(task("<script>alert(1)</script>", today_wib(datetime.now(UTC))))
        s.commit()
    assert web.get("/dashboard/tugas").status_code == 401
    sign_in(web, session_factory)
    response = web.get("/dashboard/tugas")
    assert response.status_code == 200
    for part in ("Agenda 7 hari", "Terlewat", "Tanpa tanggal", "Tugas berulang", "Unduh CSV tugas", "Pagi penting"):
        assert part in response.text
    assert "<script" not in response.text and "&lt;script&gt;" in response.text
    assert "Dibatalkan" not in response.text
    assert 'href="/dashboard/tugas"' in web.get("/dashboard").text
