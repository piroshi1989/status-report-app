"""帳票の項目の並び順(基準マスタの一覧の ↑↓)."""

from __future__ import annotations

import sqlite3
from itertools import groupby

from .. import repo
from ..domain import normalize_category
from .report import group_by_category, pair_key


def ordered_items(conn: sqlite3.Connection) -> tuple[list[sqlite3.Row], list[sqlite3.Row]]:
    """(帳票に出る順に並べた表示項目, 非表示の項目)."""
    items = repo.list_items(conn, include_inactive=True)
    visible = group_by_category([it for it in items if it["is_active"]])
    return visible, [it for it in items if not it["is_active"]]


def _block_key(item: sqlite3.Row):
    """続けて並ぶ項目のまとまり。骨密度などの組と、どちらか片方だけ出る SMI/下腿周囲長."""
    return "pm" if item["pm_display"] else pair_key(item["name"])


def _moved(visible: list[sqlite3.Row], item_id: int, step: int) -> list[sqlite3.Row]:
    """item_id を step(-1=上 / 1=下)だけ動かした並び。区分の端なら変えない."""
    result: list[sqlite3.Row] = []
    for _category, rows in groupby(visible, key=lambda it: normalize_category(it["category"])):
        blocks = [list(g) for _key, g in groupby(rows, key=_block_key)]
        for b, block in enumerate(blocks):
            i = next((i for i, it in enumerate(block) if it["id"] == item_id), None)
            if i is None:
                continue
            if 0 <= i + step < len(block):      # まとまりの中で入れ替え
                block[i], block[i + step] = block[i + step], block[i]
            elif 0 <= b + step < len(blocks):   # 隣のまとまりと入れ替え
                blocks[b], blocks[b + step] = blocks[b + step], blocks[b]
            break
        result += [it for block in blocks for it in block]
    return result


def movable(visible: list[sqlite3.Row]) -> dict[int, tuple[bool, bool]]:
    """項目 id → (上へ動かせるか, 下へ動かせるか)."""
    ids = [it["id"] for it in visible]
    return {
        i: tuple([it["id"] for it in _moved(visible, i, step)] != ids for step in (-1, 1))
        for i in ids
    }


def move_item(conn: sqlite3.Connection, item_id: int, step: int) -> None:
    """項目を 1 つ動かし、表示順を 1 から振り直す(非表示の項目はその後ろ)."""
    visible, hidden = ordered_items(conn)
    moved = _moved(visible, item_id, step)
    if [it["id"] for it in moved] == [it["id"] for it in visible]:
        return
    for order, it in enumerate(moved + hidden, start=1):
        repo.set_item_sort_order(conn, it["id"], order)
