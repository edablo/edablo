# SPDX-License-Identifier: AGPL-3.0-or-later
"""The user manual for an outside AI assistant (T2380): search it, read a chapter.

  GET /api/docs/search?q=&limit=   the best sections, best first
  GET /api/docs/page?path=         one chapter; without `path`, the table of contents

Any signed-in person, or a personal API token of either kind (personal_tokens._ALLOW).
The same text the Help button answers from; it holds no data of any company.
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from . import manual
from .deps import get_current_user

router = APIRouter(prefix="/api/docs", tags=["docs"], dependencies=[Depends(get_current_user)])


@router.get("/search")
def docs_search(q: str = Query(..., max_length=500), limit: int = Query(5, ge=1, le=10)):
    return {"query": q, "results": [dict(s, url=manual.url(s["path"], s["anchor"]))
                                    for s in manual.search(q, limit)]}


@router.get("/page")
def docs_page(path: str = ""):
    if not path:
        return {"pages": [{"path": p["path"], "title": p["title"], "part": p["part"],
                           "url": manual.url(p["path"])} for p in manual.pages()]}
    found = manual.page(path)
    if not found:
        raise HTTPException(status_code=404, detail="The manual has no such chapter")
    return {"path": found["path"], "title": found["title"], "content": found["content"],
            "url": manual.url(found["path"])}
