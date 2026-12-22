# Baserow fixes (optional)

EDABLO works with the official `baserow/baserow:2.4.1`. The first two patches fix
problems in Baserow itself that show up with many linked tables or several people writing at
once; the third adds the order of a **Join text** rollup:

| Patch | Without it |
|---|---|
| `01-formula-updates.patch`, part 1 | Two people change related records at the same moment: a count, sum or lookup that depends on both can keep an old value until the next edit (upstream issue baserow#6370). |
| `01-formula-updates.patch`, part 2 | A table linked to itself (e.g. "parent record"): after a link is removed, a count two tables away keeps the old value every time. |
| `02-row-create-speed.patch` | Adding a record to a table that many formulas depend on recalculates all of them although nothing links to the new record yet (measured: 13.8 s instead of 0.35 s). |
| `03-sorted-join.patch` | A **Join text** rollup keeps the order of the linked records. The panel offers no sort fields and says why. |

Build and switch (the data stays; only the image changes):

    docker build -t baserow-edablo:2.4.1-p4 baserow-patch
    # in .env:  BASEROW_IMAGE=baserow-edablo:2.4.1-p4
    docker compose up -d

Back to the official image: restore the old value in `.env` and run `docker compose up -d`.
Sorted rollups keep all their values, but the order is no longer kept up to date.
The patches are for 2.4.1 only; the build stops on any other version.

The patched files belong to the open-source (MIT) part of Baserow. The image you build also
contains Baserow's premium and enterprise code, whose licence does not allow passing it on:
use the image on your own server, do not publish it.
