from app.db import insert_ignore
from app.models import MessageLog


def test_insert_ignore_baru_true_duplikat_false(session_factory):
    values = {"channel": "telegram", "msg_id": "777", "direction": "in"}
    with session_factory() as s:
        assert insert_ignore(s, MessageLog.__table__, values, ["channel", "msg_id"]) is True
        assert insert_ignore(s, MessageLog.__table__, values, ["channel", "msg_id"]) is False
        s.commit()
