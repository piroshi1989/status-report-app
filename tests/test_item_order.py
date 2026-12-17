"""基準マスタの一覧から ↑↓ で帳票の並び順を変える."""

from __future__ import annotations

import re

import pytest

from app import db, repo
from app.services.report import build_report


def _report_names(category=None):
    with db.get_conn() as conn:
        patient = repo.get_patient_by_code(conn, "V1")
        pid = patient["id"] if patient else repo.create_patient(
            conn, code="V1", name="見本", sex="F", birth_date="1950-01-01")
        sid = repo.create_session(conn, 1, "2026-07-01", "m.xlsx")
        lines = build_report(conn, pid, sid).lines
    return [ln.name for ln in lines if category in (None, ln.category)]


def _id(name):
    with db.get_conn() as conn:
        return repo.get_item_by_name(conn, name)["id"]


def _move(client, name, direction):
    return client.post(f"/criteria/{_id(name)}/move", data={"direction": direction}, follow_redirects=False)


def _list_names(client):
    """一覧の表に出ている順の項目名."""
    found = re.findall(r'<td class="item-name">([^<]+)', client.get("/criteria").text)
    return [n.strip() for n in found]


def test_move_up_and_down_changes_report_order(client):
    assert _report_names("体力")[:3] == ["Barthel Index", "FIM", "mini-Cog"]
    r = _move(client, "mini-Cog", "up")
    assert r.status_code == 303
    assert r.headers["location"] == f"/criteria#item-{_id('mini-Cog')}"
    assert _report_names("体力")[:3] == ["Barthel Index", "mini-Cog", "FIM"]
    _move(client, "mini-Cog", "down")
    assert _report_names("体力")[:3] == ["Barthel Index", "FIM", "mini-Cog"]


def test_item_does_not_leave_its_category(client):
    before = _report_names()
    _move(client, "Barthel Index", "up")     # 体力の先頭
    _move(client, "握力", "down")            # 体力の末尾
    assert _report_names() == before


def test_item_jumps_over_a_pair_as_one(client):
    _move(client, "CRP", "up")
    assert _report_names("看護")[-3:] == ["CRP", "骨密度(大腿骨)", "骨密度(腰椎)"]


def test_pair_moves_together_and_can_swap_inside(client):
    _move(client, "骨密度(腰椎)", "down")     # 組の下側を下へ → 組ごと CRP の後ろへ
    assert _report_names("看護")[-3:] == ["CRP", "骨密度(大腿骨)", "骨密度(腰椎)"]
    _move(client, "骨密度(腰椎)", "up")       # 組の中で入れ替え
    assert _report_names("看護")[-3:] == ["CRP", "骨密度(腰椎)", "骨密度(大腿骨)"]


def test_smi_and_calf_count_as_one_row(client):
    """SMI と下腿周囲長は利用者により片方だけ出るので、BMI は 1 回で両方を越える."""
    _move(client, "BMI", "up")
    assert _report_names("栄養")[:2] == ["BMI", "SMI"]
    names = [n for n in _list_names(client) if n in ("BMI", "SMI", "下腿周囲長")]
    assert names == ["BMI", "SMI", "下腿周囲長"]


def test_list_is_in_report_order_with_hidden_items_last(client):
    with db.get_conn() as conn:
        repo.create_item(conn, name="視力(右)", category="看護", sort_order=99)   # 番号は体力より後ろ
        hidden = [it["name"] for it in repo.list_items(conn, include_inactive=True) if not it["is_active"]]
    names = [n for n in _list_names(client) if n != "下腿周囲長"]
    assert names[:-len(hidden)] == _report_names()
    assert names[-len(hidden):] == hidden


def test_hidden_item_can_not_be_moved(client):
    before = _list_names(client)
    _move(client, "身長", "up")
    assert _list_names(client) == before
    assert f'action="/criteria/{_id("身長")}/move"' not in client.get("/criteria").text


@pytest.mark.parametrize("path,direction,status", [("/criteria/99999/move", "up", 404), (None, "sideways", 422)])
def test_bad_move_request_is_rejected(client, path, direction, status):
    path = path or f"/criteria/{_id('FIM')}/move"
    assert client.post(path, data={"direction": direction}, follow_redirects=False).status_code == status


def test_order_survives_restart(client):
    _move(client, "mini-Cog", "up")
    db.init_db(seed=True)
    assert _report_names("体力")[:3] == ["Barthel Index", "mini-Cog", "FIM"]
