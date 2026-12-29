# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_codes.py -- T1530: the panel's code generator.
#
# The Scanner (T1303) reads codes; until now nothing made them, so the warehouse
# loop (assign -> print -> stick -> scan) had its first half in Excel. The
# drawing itself lives in `code_render` (a leaf, no app state); this file is only
# the HTTP surface over it.
#
# WHY THE SERVER DRAWS, and not the browser: two callers need identical output --
# the table/record display and the label-sheet PDF. Drawing in the browser would
# be faster per cell and would also mean TWO implementations of the same symbol,
# which is the debt this very ticket paid off elsewhere (the read-only uidt list
# had four copies of itself, one of them inside its own parity guard). One
# renderer, one answer, and paper matches screen by construction rather than by
# a test nobody wrote.
#
# WHY BATCH-ONLY: the display case is a COLUMN -- a screenful of rows at once. A
# single-code route would be called once per visible cell, which is the shape
# that turns a scroll into a burst of requests. There is no single-item route on
# purpose; a caller with one code sends a list of one.
#
# Any signed-in user may render: the CONTENT is already on their screen (it is a
# field they can read, or a formula over it), so encoding it as a square of dots
# discloses nothing they did not already have. Nothing is persisted and no table
# is touched, so there is no row-level permission to consult here -- the row's
# own read gate ran before the value ever reached the client.
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from .code_render import (CodeError, DEFAULT_ERROR, DEFAULT_SCALE, ERROR_LEVELS, MIN_BORDER,
                          SYMBOLOGIES, code_batch)
from .deps import get_current_user
from .turn_gates import CODE_SHEET, company_turn

router = APIRouter()

# One screenful of a virtualised table, with room to spare. The cap is a bound on
# CPU per request, not a statement about table size: a view with more rows than
# this pages, and a label sheet renders per printed page. Over the cap the answer
# is a refusal naming the number, never a silently truncated list -- a sheet that
# quietly stops at row 500 prints a box of labels with a gap nobody notices until
# the missing parts turn up unlabelled.
MAX_ITEMS = 500
MAX_TEXT = 4000   # T2426: QR capacity is ~3 KB


class CodeItem(BaseModel):
    # `id` is opaque and echoed back untouched: the caller pairs answers to rows,
    # and this router has no idea what a row is.
    id: Optional[str | int] = None
    text: str = ''

    @field_validator('text', mode='before')
    @classmethod
    def _cap_text(cls, v):
        # T2426 p5: 500 items x a megabyte each burned CPU and RAM. A QR holds ~3 KB, so
        # anything past MAX_TEXT cannot be encoded anyway: it is cut one character
        # over the limit and the per-item encoder reports it as THAT row's error, which
        # keeps the rule above (one bad row does not blank a column).
        return v[:MAX_TEXT + 1] if isinstance(v, str) else v


class CodeBody(BaseModel):
    # T1530: which symbology. Defaulted to 'qr' so every caller written before
    # 1-D codes existed keeps working untouched.
    kind: str = 'qr'
    items: List[CodeItem] = Field(default_factory=list)
    error: str = DEFAULT_ERROR
    scale: int = DEFAULT_SCALE
    border: int = MIN_BORDER

    @field_validator('items', mode='before')
    @classmethod
    def _cap_items(cls, v):
        # T2704: one over the limit is enough to be refused; do not build the rest first
        return v[:MAX_ITEMS + 1] if isinstance(v, list) else v


@router.post('/codes/qr', dependencies=[company_turn(CODE_SHEET)])
def codes_qr(body: CodeBody, current=Depends(get_current_user)):
    """[{id, text}] -> [{id, uri}] or [{id, error}], one entry per input.

    A per-item failure is DATA, not an HTTP error: one row with an empty source
    field must not blank a whole column. Only a malformed REQUEST (too many
    items, an unknown error level) is a 4xx, because that is the caller's bug
    rather than the data's.
    """
    if len(body.items) > MAX_ITEMS:
        raise HTTPException(413, 'too many codes in one request, the limit is %d' % MAX_ITEMS)
    if body.kind not in SYMBOLOGIES:
        # A malformed REQUEST, so a 4xx rather than a per-item error: an unknown
        # symbology is the caller's bug, and silently falling back to QR would
        # print the WRONG SYMBOL under a right-sounding name.
        raise HTTPException(422, 'unknown symbology %r (expected one of %s)'
                                 % (body.kind, ', '.join(SYMBOLOGIES)))
    if body.error not in ERROR_LEVELS:
        raise HTTPException(422, 'unknown error-correction level %r (expected one of %s)'
                                 % (body.error, ', '.join(ERROR_LEVELS)))
    try:
        rows = code_batch([{'id': i.id, 'text': i.text} for i in body.items],
                          kind=body.kind, error=body.error, scale=body.scale, border=body.border)
    except CodeError as exc:
        # Raised by the shared knobs (scale/border), which apply to the whole
        # batch -- a bad one is a malformed request, not a bad row.
        raise HTTPException(422, str(exc)) from exc
    return {'codes': rows}
