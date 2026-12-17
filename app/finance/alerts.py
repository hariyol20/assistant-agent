"""Peringatan anggaran per kategori saat mencatat pengeluaran (HANDOFF bagian 3, PRD K-07).

Level: '100' (anggaran habis/lewat), '80' (sudah >= 80%), 'pace' (laju lebih cepat dari
porsi hari berjalan, mis. makan 70% padahal baru hari ke-12 dari 30). Hanya kategori
kind='variable' dengan anggaran > 0; 'pace' hanya untuk kategori jatah harian (Listrik dan
Cadangan dibayar sekaligus, lajunya tidak bermakna).

Tiap level dikirim SEKALI per siklus per kategori: statusnya disimpan di tabel budget_alerts
(dicatat di action_log, jadi undo transaksi pemicunya juga menghapus statusnya).
"""

from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.finance.fmt import pct, rp, rp_round
from app.models import BudgetAlert

PACE_MIN = 0.5  # laju baru diperingatkan setelah >= 50% anggaran terpakai
PACE_MARGIN = 0.2  # ... dan >= 20 poin persen di atas porsi hari berjalan
_RANK = {"pace": 1, "80": 2, "100": 3}


def levels_reached(spent: int, budget: int, day_no: int, total: int, pace_ok: bool) -> list[str]:
    """Semua level yang sudah tercapai (fungsi murni)."""
    if budget <= 0 or spent <= 0:
        return []
    frac = spent / budget
    if frac >= 1:
        return ["80", "100"]
    if frac >= 0.8:
        return ["80"]
    elapsed = min(max(day_no, 1), total) / total if total > 0 else 1.0
    if pace_ok and frac >= PACE_MIN and frac >= elapsed + PACE_MARGIN:
        return ["pace"]
    return []


def alert_text(level: str, name: str, spent: int, budget: int, day_no: int, total: int, left_days: int,
               daily: bool) -> str:
    left = budget - spent
    if level == "100":
        if spent > budget:
            return f"🚨 Anggaran {name} sudah lewat: {rp(spent)} dari {rp(budget)} ({pct(spent, budget)}), lebih {rp(-left)}."
        if not daily:  # Listrik/Cadangan biasanya dibayar sekaligus: pas 100% itu wajar
            return f"ℹ️ Anggaran {name} siklus ini sudah terpakai semua ({rp(budget)})."
        return f"🚨 Anggaran {name} sudah habis: {rp(spent)} dari {rp(budget)} (100%)."
    per_day = f" (~{rp_round(left / max(left_days, 1))}/hari)" if daily else ""
    if level == "80":
        return (f"⚠️ {name} sudah {pct(spent, budget)} dari anggaran ({rp(spent)} / {rp(budget)}). "
                f"Sisa {rp(left)} untuk {left_days} hari{per_day}.")
    return (f"📈 {name} sudah {pct(spent, budget)} dari anggaran, padahal baru hari ke-{day_no} dari {total}. "
            f"Rem dikit ya: sisa {rp(left)} untuk {left_days} hari{per_day}.")


def check_budget_alerts(ctx, st, category_ids: set[int]) -> list[str]:
    """Simpan level baru yang tercapai dan kembalikan teks peringatannya (satu per kategori,
    level tertinggi). `st` = Status siklus berjalan (app.finance.service.compute_status)."""
    from app.finance.service import log_action  # impor lambat: service memakai modul ini

    cats = {c.id: c for c in st.cats}
    reached: dict[int, list[str]] = {}
    for cid in sorted(category_ids):
        cat = cats.get(cid)
        if cat is None or cat.kind != "variable":
            continue
        levels = levels_reached(st.spent.get(cid, 0), st.budget.get(cid, 0), st.days.day_no, st.days.total,
                                cid == st.makan_id)  # laju per hari hanya untuk makan; Lain-lain fleksibel
        if levels:
            reached[cid] = levels
    if not reached:
        return []
    cycle_id = st.cycle.id
    rows = [{"cycle_id": cycle_id, "category_id": cid, "level": lv, "source_msg_id": ctx.msg_id}
            for cid, levels in reached.items() for lv in levels]
    stmt = pg_insert(BudgetAlert).values(rows).on_conflict_do_nothing().returning(
        BudgetAlert.category_id, BudgetAlert.level)
    new = list(ctx.session.execute(stmt).tuples())
    best: dict[int, str] = {}
    for cid, lv in new:
        log_action(ctx, "budget_alert", None, "create", None,
                   {"cycle_id": cycle_id, "category_id": cid, "level": lv})
        if _RANK[lv] > _RANK.get(best.get(cid, ""), 0):
            best[cid] = lv
    out = []
    for cid in sorted(best):
        cat = cats[cid]
        out.append(alert_text(best[cid], cat.name, st.spent.get(cid, 0), st.budget.get(cid, 0), st.days.day_no,
                              st.days.total, st.days.left, cid == st.makan_id))
    return out
