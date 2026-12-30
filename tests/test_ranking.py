"""レーダーの面積による利用者の順位(順位の一覧画面)."""

from __future__ import annotations

import re

import numpy as np
import pytest

from app import db, repo
from app.services.radar import build_figure
from app.services.ranking import area_ratio, rank_session


# --- 面積の割合 ----------------------------------------------------------------

def test_area_ratio_is_share_of_full_radar():
    assert area_ratio([5, 5, 5, 5]) == 1.0
    assert area_ratio([0, 0, 0]) == 0.0
    # 半径が半分なら面積は 1/4
    assert area_ratio([2.5] * 6) == pytest.approx(0.25)


def test_area_ratio_matches_drawn_polygon():
    """画面に描かれる青い図形の面積(座標から計算)と一致する."""
    import matplotlib.pyplot as plt

    def drawn(scores):
        fig, ax = build_figure([str(i) for i in range(len(scores))], scores)
        theta, r = ax.lines[0].get_data()
        plt.close(fig)
        x, y = np.cos(theta) * r, np.sin(theta) * r
        return abs(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1])) / 2

    scores = [5, 1, 4, 0, 3, 5, 2]
    assert area_ratio(scores) == pytest.approx(drawn(scores) / drawn([5] * 7))


@pytest.mark.parametrize("scores", [[], [5], [5, 5]])
def test_area_ratio_without_a_polygon_is_zero(scores):
    assert area_ratio(scores) == 0.0


# --- 順位 ---------------------------------------------------------------------

@pytest.fixture()
def session(client):
    """帳票を 3 項目(4 段階で評価)だけにした測定回。code → 値 で利用者を作る関数を返す."""
    with db.get_conn() as conn:
        conn.execute("UPDATE eval_items SET is_active=0")
        items = []
        for i in range(3):
            iid = repo.create_item(conn, name=f"項目{i}", category="体力", sort_order=i, in_radar=1)
            for score in range(1, 6):
                repo.add_criterion(conn, iid, None, None, None, score, score, None)
            items.append(iid)
        sid = repo.create_session(conn, 1, "2026-07-01", "m.xlsx")

    def add(code, values, session_id=sid):
        with db.get_conn() as conn:
            pid = repo.create_patient(conn, code=code, name=f"見本{code}", sex="F", birth_date="1950-01-01")
            for iid, v in zip(items, values):
                repo.upsert_measurement(conn, session_id, pid, iid, v, "" if v is None else str(v))
        return pid

    add.sid = sid
    return add


def _ranks(sid):
    with db.get_conn() as conn:
        return [(r.rank, r.patient["code"]) for r in rank_session(conn, sid)]


def test_larger_area_ranks_higher(session):
    session("A", [2, 2, 2])
    session("B", [5, 5, 5])
    session("C", [3, 4, 3])
    assert _ranks(session.sid) == [(1, "B"), (2, "C"), (3, "A")]


def test_same_area_shares_rank_and_next_rank_is_skipped(session):
    session("A", [1, 1, 1])
    session("B", [4, 4, 4])
    session("C", [4, 4, 4])
    assert _ranks(session.sid) == [(1, "B"), (1, "C"), (3, "A")]


def test_unmeasured_item_counts_as_zero_and_is_reported(session):
    session("A", [5, 5, None])
    session("B", [3, 3, 3])
    with db.get_conn() as conn:
        rows = rank_session(conn, session.sid)
    assert [(r.patient["code"], r.measured_count, r.item_count) for r in rows] == [("B", 3, 3), ("A", 2, 3)]
    assert rows[1].ratio == pytest.approx(25 / 75)


def test_patient_without_any_measurement_is_not_ranked(session):
    """未測定でも★が付く項目(HbA1c など)だけで順位が付かないようにする."""
    with db.get_conn() as conn:
        conn.execute("UPDATE eval_items SET unmeasured_score=5 WHERE name LIKE '項目%'")
    session("A", [None, None, None])
    session("B", [1, 1, 1])
    assert _ranks(session.sid) == [(1, "B"), (None, "A")]


# --- 画面 ---------------------------------------------------------------------

def test_ranking_page_lists_patients_in_rank_order(client, session):
    pid = session("A", [2, 2, 2])
    session("B", [5, 5, 5])
    page = client.get(f"/ranking?session_id={session.sid}").text
    assert re.findall(r"見本[AB]", page) == ["見本B", "見本A"]
    assert "100.0%" in page and "16.0%" in page
    assert f"/report?session_id={session.sid}&amp;patient_id={pid}" in page
    assert 'href="/ranking"' in client.get("/").text   # メニューから開ける


def test_ranking_page_defaults_to_latest_session(client, session):
    session("A", [2, 2, 2])
    with db.get_conn() as conn:
        latest = repo.create_session(conn, 2, "2026-08-01", "n.xlsx")
    session("Z", [3, 3, 3], session_id=latest)
    page = client.get("/ranking").text
    assert "見本Z" in page and "見本A" not in page


def test_ranking_page_without_data(client):
    r = client.get("/ranking")
    assert r.status_code == 200 and "測定データがありません" in r.text


def test_rank_is_not_shown_on_the_report(client, session):
    pid = session("A", [2, 2, 2])
    page = client.get(f"/report?session_id={session.sid}&patient_id={pid}").text
    assert "1位" not in page
