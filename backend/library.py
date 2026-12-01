"""Read-only access to the lab's single-plant colour image database (SQLite + PNG tree on this host).

CANOPY_LIBRARY = folder that holds `greenhouse_color.sqlite` and `dataset/` (see that folder's README.md).
The app only reads it: browsing, thumbnails and copying chosen plants into an experiment.
"""
import os
import sqlite3
from pathlib import Path

from PIL import Image

LIB = Path(os.environ.get("CANOPY_LIBRARY", "/home/claude/data/greenhouse_msi_20261122"))
DB = LIB / "greenhouse_color.sqlite"
FILES = LIB / "dataset"
CACHE = Path(os.environ.get("CANOPY_DATA", Path(__file__).resolve().parent.parent / "data")) / "library_thumbs"
COLS = ("id, batch_code, batch_no, batch_name, light_code, date, captured_at, plant_number, has_color, rel_path, "
        "width_px, height_px, quality_status, mask_source, ndvi_mean")
# color_source: 'instrument' = the instrument's own Color.png; 'composite' = built from mask.png + three bands
# (see the library's README). A database made before composites existed has no such column.
_SRC_OLD = "CASE WHEN has_color THEN 'instrument' END"


def available():
    return DB.exists()


def _con():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _src(con):
    """SQL expression for the image source of a plants row."""
    has = any(r[1] == "color_source" for r in con.execute("PRAGMA table_info(plants)"))
    return "color_source" if has else _SRC_OLD


def overview():
    if not available():
        return dict(available=False, path=str(LIB))
    with _con() as con:
        info = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM info")}
        batches = [dict(r) for r in con.execute("SELECT * FROM batches ORDER BY batch_no")]
        src = _src(con)
        for b in batches:
            b["dates"] = [dict(r) for r in con.execute(
                f"SELECT date, COUNT(*) n, SUM(has_color) n_color, SUM({src} = 'composite') n_composite "
                "FROM plants WHERE batch_code=? GROUP BY date ORDER BY date", (b["batch_code"],))]
            b["n_composite"] = sum(d["n_composite"] or 0 for d in b["dates"])
            b["lights"] = [r[0] for r in con.execute(
                "SELECT DISTINCT light_code FROM plants WHERE batch_code=? ORDER BY light_code", (b["batch_code"],))]
        tot = con.execute("SELECT COUNT(*) n, SUM(has_color) n_color FROM plants").fetchone()
    return dict(available=True, path=str(LIB), info=info, batches=batches, n=tot["n"], n_color=tot["n_color"],
                n_composite=sum(b["n_composite"] for b in batches))


def _where(batch=None, dates=None, lights=None, plant=None, only_color=False):
    w, a = [], []
    if batch:
        w.append("batch_code = ?"); a.append(batch)
    for col, vals in (("date", dates), ("light_code", lights)):
        if vals:
            w.append(f"{col} IN ({','.join('?' * len(vals))})"); a += list(vals)
    if plant:
        w.append("plant_number = ?"); a.append(int(plant))
    if only_color:
        w.append("has_color = 1")
    return (" WHERE " + " AND ".join(w)) if w else "", a


def query(batch=None, dates=None, lights=None, plant=None, only_color=False, limit=1500):
    w, a = _where(batch, dates, lights, plant, only_color)
    with _con() as con:
        total = con.execute(f"SELECT COUNT(*) FROM plants{w}", a).fetchone()[0]
        rows = [dict(r) for r in con.execute(
            f"SELECT {COLS}, {_src(con)} AS color_source FROM plants{w} "
            "ORDER BY batch_no, date, light_code, plant_number LIMIT ?", a + [int(limit)])]
    return dict(total=total, rows=rows, limit=limit)


def ids(batch=None, dates=None, lights=None, plant=None):
    w, a = _where(batch, dates, lights, plant, only_color=True)
    with _con() as con:
        return [r[0] for r in con.execute(f"SELECT id FROM plants{w} ORDER BY batch_no, date, light_code, plant_number", a)]


def get(pid):
    with _con() as con:
        r = con.execute(f"SELECT *, {_src(con)} AS image_source FROM plants WHERE id = ?", (int(pid),)).fetchone()
    if r is None:
        raise KeyError(pid)
    return dict(r)


def frame_lookup(date, time):
    """The light and plant numbers the database holds for one capture time (a raw frame shows several plants).
    None when the database is missing or the time is unknown or ambiguous."""
    if not (available() and date and time):
        return None
    with _con() as con:
        rows = con.execute("SELECT batch_code, light_code, plant_number FROM plants WHERE captured_at = ? ORDER BY plant_number",
                           (f"{date} {time}",)).fetchall()
    groups = {(r["batch_code"], r["light_code"]) for r in rows}
    if len(groups) != 1:
        return None
    batch, light = groups.pop()
    return dict(batch=batch, light=light, plants=[r["plant_number"] for r in rows])


def file_of(row):
    """Absolute path of the stored Color.png; refuses anything outside the dataset folder."""
    if not row.get("rel_path"):
        raise KeyError("no colour image for this record")
    p = (FILES / row["rel_path"]).resolve()
    if FILES.resolve() not in p.parents or not p.exists():
        raise KeyError(row["rel_path"])
    return p


def thumb(pid, size):
    """PNG thumbnail (transparent background kept); small originals are served as they are."""
    row = get(pid)
    src = file_of(row)
    if max(row["width_px"] or 0, row["height_px"] or 0) <= size:
        return src
    out = CACHE / f"{int(pid)}_{int(size)}.png"
    if not out.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        im = Image.open(src)
        im.thumbnail((size, size))
        tmp = out.with_suffix(".tmp")
        im.save(tmp, format="PNG")
        tmp.replace(out)
    return out


def meta_of(row):
    """The naming info the app keeps with an imported image (same keys as naming.parse_path)."""
    return dict(batch=row["batch_code"], date=row["date"], time=(row["captured_at"] or "")[11:] or None,
                light=row["light_code"], plant=row["plant_number"], library_id=row["id"],
                quality=row["quality_status"], mask_source=row["mask_source"], image_source=row.get("image_source"))


def relpath_of(row):
    name = "Color_composite.png" if row.get("image_source") == "composite" else "Color.png"
    return f"{row['batch_code']}/{row['date']}/{row['light_code']}/plant-{int(row['plant_number']):02d}/{name}"
