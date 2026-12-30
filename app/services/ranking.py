"""レーダー(今回の青い図形)の面積による、同じ測定回の利用者の順位."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from .. import repo
from .report import build_report


@dataclass
class RankRow:
    rank: Optional[int]        # 1 項目も測っていない利用者は None
    patient: sqlite3.Row
    ratio: float               # 全項目★5 のときの面積に対する割合(0〜1)
    measured_count: int        # レーダーの項目のうち実測した数
    item_count: int            # レーダーの項目数


def area_ratio(scores: list[int], max_score: int = 5) -> float:
    """レーダーの図形の面積 ÷ 全項目が満点のときの面積。

    隣り合う 2 項目と中心が作る三角形の面積は「評価×評価」に比例するので、その合計で比べる。
    隣との積なので、★が同じでも項目の並び順が変われば面積も変わる。
    """
    n = len(scores)
    if n < 3:   # 図形にならない
        return 0.0
    return sum(scores[i] * scores[(i + 1) % n] for i in range(n)) / (n * max_score ** 2)


def rank_session(conn: sqlite3.Connection, session_id: int) -> list[RankRow]:
    """面積の大きい順。同じ面積は同順位で、次の順位を飛ばす(1位・1位・3位)."""
    rows = []
    for patient in repo.patients_in_session(conn, session_id):
        data = build_report(conn, patient["id"], session_id)
        items = data.radar_items
        rows.append(RankRow(
            rank=None, patient=patient, ratio=area_ratio(data.radar_scores),
            measured_count=sum(ln.value is not None for ln in items), item_count=len(items),
        ))
    # 未測定でも★が付く項目(HbA1c・血圧)だけの利用者には順位を付けず、最後に並べる
    rows.sort(key=lambda r: (r.measured_count == 0, -r.ratio))   # 安定ソート(同順位はコード順)
    for i, row in enumerate(rows):
        if row.measured_count:
            tied = i > 0 and rows[i - 1].ratio == row.ratio
            row.rank = rows[i - 1].rank if tied else i + 1
    return rows
