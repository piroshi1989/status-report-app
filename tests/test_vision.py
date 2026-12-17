"""視力(右)・視力(左)(施設が追加した項目)への測定値と評価基準の取込."""

from __future__ import annotations

import pytest

from app import db, repo
from app.services import criteria_importer as ci
from app.services import importer
from app.services.report import build_report

HEADER = ["評価項目", "評価基準内容", "相対評価", "担当者", "評価コメント", "評価項目説明", "備考"]
VISION = [
    ["視力", 1, 5, None, "優れた視力です。", None, None],
    [None, 0.3, 3, None, "平均付近です。", None, None],
    [None, 0, 1, None, "眼科受診をお願いします。", None, None],
]


def _criteria_xlsx(tmp_path, *blocks):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "70代"
    ws.append(HEADER)
    for block in blocks:
        for row in block:
            ws.append(row)
        ws.append([])
    path = tmp_path / "criteria.xlsx"
    wb.save(path)
    return path


def _add_eyes(conn, right="視力(右)", left="視力(左)", **kw):
    return tuple(
        repo.create_item(conn, name=n, category="看護", sort_order=7, in_radar=1, **kw)
        for n in (right, left)
    )


@pytest.mark.parametrize("item_names", [("視力(右)", "視力(左)"), ("視力（右）", "視力（左）")])
@pytest.mark.parametrize("headers", [("視力(右)", "視力(左)"), ("視力（右）", "視力（左）")])
def test_measurement_header_matches_regardless_of_bracket_width(tmp_env, make_xlsx, item_names, headers):
    db.init_db(seed=True)
    path = make_xlsx([["V1", 0.8, 0.4]], headers=["利用者コード", *headers])
    with db.get_conn() as conn:
        right, left = _add_eyes(conn, *item_names)
        pv = importer.analyze(conn, path)
    assert pv.unmatched_columns == []
    assert pv.rows[0].values[right][0] == 0.8
    assert pv.rows[0].values[left][0] == 0.4


@pytest.mark.parametrize("names", [
    ("視力(右)", "視力(左)"), ("視力（右）", "視力（左）"), ("視力右", "視力左"), ("右視力", "左視力"),
])
def test_vision_criteria_are_imported_into_both_eyes(tmp_env, tmp_path, names):
    db.init_db(seed=True)
    with db.get_conn() as conn:
        eyes = _add_eyes(conn, *names)
        ci.apply(conn, ci.analyze(conn, _criteria_xlsx(tmp_path, VISION)))
        base = repo.get_item_by_name(conn, "視力")["id"]
        for item_id in (base, *eyes):
            rows = repo.list_criteria_for_item(conn, item_id)
            assert sorted((r["threshold"], r["score"]) for r in rows) == [(0, 1), (0.3, 3), (1, 5)]


def test_eye_specific_block_in_excel_wins_over_common_vision(tmp_env, tmp_path):
    db.init_db(seed=True)
    own = [["視力(右)", 0, 2, None, "右専用", None, None]]
    with db.get_conn() as conn:
        right, left = _add_eyes(conn)
        ci.apply(conn, ci.analyze(conn, _criteria_xlsx(tmp_path, VISION, own)))
        assert [r["comment"] for r in repo.list_criteria_for_item(conn, right)] == ["右専用"]
        assert len(repo.list_criteria_for_item(conn, left)) == 3


def test_vision_import_without_eye_items_is_unchanged(tmp_env, tmp_path):
    db.init_db(seed=True)
    with db.get_conn() as conn:
        pv = ci.analyze(conn, _criteria_xlsx(tmp_path, VISION))
    assert [p.item_name for p in pv.plans] == ["視力"]


def test_report_shows_score_and_comment_for_both_eyes(tmp_env, tmp_path, make_xlsx):
    db.init_db(seed=True)
    measured = make_xlsx([["V1", 1.0, 0.1]], headers=["利用者コード", "視力（右）", "視力（左）"])
    with db.get_conn() as conn:
        _add_eyes(conn)
        ci.apply(conn, ci.analyze(conn, _criteria_xlsx(tmp_path, VISION)))
        pid = repo.create_patient(conn, code="V1", name="見本", sex="F", birth_date="1950-01-01")
        sid = importer.commit(conn, measured, 1, "2026-07-01", "m.xlsx")["session_id"]
        lines = {ln.name: ln for ln in build_report(conn, pid, sid).lines}
    assert (lines["視力(右)"].score, lines["視力(右)"].comment) == (5, "優れた視力です。")
    assert (lines["視力(左)"].score, lines["視力(左)"].comment) == (1, "眼科受診をお願いします。")


@pytest.mark.parametrize("right,left", [("視力(右)", "視力(左)"), ("視力（右）", "視力(左)")])
def test_paired_items_stay_adjacent_in_report(tmp_env, right, left):
    """カッコの前が同じ項目(骨密度・視力)は、間の表示順に別の項目があっても続けて並べる."""
    db.init_db(seed=True)
    with db.get_conn() as conn:
        femur = repo.get_item_by_name(conn, "骨密度(大腿骨)")["sort_order"]
        # 右は大腿骨と腰椎の間、左は体力より後ろの表示順
        repo.create_item(conn, name=right, category="看護", sort_order=femur, in_radar=1)
        repo.create_item(conn, name=left, category="看護", sort_order=99, in_radar=1)
        pid = repo.create_patient(conn, code="V1", name="見本", sex="F", birth_date="1950-01-01")
        sid = repo.create_session(conn, 1, "2026-07-01", "m.xlsx")
        data = build_report(conn, pid, sid)
    names = [ln.name for ln in data.lines if ln.category == "看護"]
    assert names[-5:] == ["骨密度(大腿骨)", "骨密度(腰椎)", right, left, "CRP"]
