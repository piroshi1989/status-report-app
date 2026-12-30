"""レーダーの面積による利用者の順位(職員用の一覧)."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request

from .. import repo
from ..deps import get_db
from ..services.ranking import rank_session
from ..templating import templates

router = APIRouter(prefix="/ranking")


@router.get("")
def ranking(
    request: Request,
    session_id: int | None = None,
    conn: sqlite3.Connection = Depends(get_db),
):
    sessions = repo.list_sessions(conn)
    if session_id is None and sessions:
        session_id = sessions[0]["id"]
    return templates.TemplateResponse(
        "ranking.html",
        {"request": request, "active": "ranking", "sessions": sessions, "session_id": session_id,
         "rows": rank_session(conn, session_id) if session_id else []},
    )
