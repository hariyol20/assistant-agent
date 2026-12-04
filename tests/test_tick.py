from sqlalchemy import select

from app.core import jobs
from app.models import ErrorLog, TickLog
from tests.conftest import CRON_SECRET


def bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def test_tick_tanpa_secret_ditolak(client, session_factory):
    assert client.post("/internal/tick").status_code == 401
    with session_factory() as s:
        assert s.scalars(select(TickLog)).all() == []


def test_tick_secret_salah_ditolak(client):
    assert client.post("/internal/tick", headers=bearer("salah")).status_code == 401
    assert client.post("/internal/tick", headers={"Authorization": CRON_SECRET}).status_code == 401


def test_tick_cron_secret_belum_disetel_menolak(make_client):
    client = make_client(cron_secret="")
    assert client.post("/internal/tick", headers={"Authorization": "Bearer "}).status_code == 401


def test_tick_mencatat_tick_log(client, session_factory):
    r = client.post("/internal/tick", headers=bearer(CRON_SECRET))
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    with session_factory() as s:
        rows = s.scalars(select(TickLog)).all()
    assert len(rows) == 1
    assert rows[0].duration_ms is not None and rows[0].duration_ms >= 0


def test_tick_error_dicatat_dan_500(client, session_factory, monkeypatch):
    def rusak(session, now):
        raise RuntimeError("job sengaja gagal")

    monkeypatch.setattr(jobs, "JOBS", [rusak])
    r = client.post("/internal/tick", headers=bearer(CRON_SECRET))
    assert r.status_code == 500
    with session_factory() as s:
        errors = s.scalars(select(ErrorLog)).all()
        ticks = s.scalars(select(TickLog)).all()
    assert [e.where_ for e in errors] == ["tick:rusak"]
    assert "job sengaja gagal" in errors[0].message
    assert len(ticks) == 1  # tick tetap tercatat; job lain tetap jalan
