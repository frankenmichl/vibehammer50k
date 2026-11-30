import json
import sqlite3
from wh40kdc import Dataset

DB_PATH = "wh40k.db"


def get_raw_dict(obj) -> dict:
    for attr in ("raw", "data", "_raw", "_data", "_d"):
        val = getattr(obj, attr, None)
        if isinstance(val, dict):
            return val
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return {}


def build_sqlite_from_40kdc() -> None:
    print("Loading embedded 40kdc dataset (11th Edition)...")
    ds = Dataset.embedded()

    unit_to_faction: dict[str, str] = {}
    for faction in getattr(ds, "factions", []):
        f_raw = get_raw_dict(faction)
        f_id = getattr(faction, "id", f_raw.get("id", ""))
        for u in getattr(faction, "units", []):
            u_raw = get_raw_dict(u)
            u_id = getattr(u, "id", u_raw.get("id", ""))
            if u_id and f_id:
                unit_to_faction[u_id] = f_id

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.executescript("""
        DROP TABLE IF EXISTS units;
        DROP TABLE IF EXISTS weapons;
        DROP TABLE IF EXISTS abilities;
        DROP TABLE IF EXISTS enhancements;

        CREATE TABLE units (
            id TEXT PRIMARY KEY,
            faction_id TEXT,
            name TEXT,
            keywords TEXT,
            points_json TEXT,
            stats_json TEXT
        );

        CREATE TABLE weapons (
            id TEXT PRIMARY KEY,
            unit_id TEXT,
            name TEXT,
            range TEXT,
            attacks TEXT,
            skill TEXT,
            strength TEXT,
            ap TEXT,
            damage TEXT,
            keywords TEXT,
            FOREIGN KEY(unit_id) REFERENCES units(id)
        );

        CREATE TABLE abilities (
            id TEXT PRIMARY KEY,
            unit_id TEXT,
            name TEXT,
            phases TEXT,
            description TEXT,
            FOREIGN KEY(unit_id) REFERENCES units(id)
        );

        CREATE TABLE enhancements (
            id TEXT PRIMARY KEY,
            faction_id TEXT,
            detachment TEXT,
            name TEXT,
            points INTEGER,
            description TEXT
        );

        CREATE INDEX idx_units_faction ON units(faction_id);
        CREATE INDEX idx_units_name ON units(name);
        CREATE INDEX idx_enh_faction ON enhancements(faction_id);
    """)

    unit_count = 0
    weapon_count = 0

    for unit in ds.units:
        raw = get_raw_dict(unit)
        u_id = getattr(unit, "id", raw.get("id", ""))
        u_name = getattr(unit, "name", raw.get("name", ""))

        faction_obj = getattr(unit, "faction", None)
        faction_id = (
            getattr(faction_obj, "id", None)
            or raw.get("faction_id")
            or unit_to_faction.get(u_id, "")
        )

        kw_list = getattr(unit, "keywords", raw.get("keywords", []))
        keywords = ", ".join(str(k) for k in kw_list)

        points_data = getattr(unit, "points", raw.get("points", raw.get("costs", {})))
        stats_data = getattr(unit, "models", raw.get("models", raw.get("stats", {})))

        points_json = json.dumps(points_data, default=str, ensure_ascii=False)
        stats_json = json.dumps(stats_data, default=str, ensure_ascii=False)

        cur.execute(
            "INSERT OR REPLACE INTO units VALUES (?, ?, ?, ?, ?, ?)",
            (u_id, faction_id, u_name, keywords, points_json, stats_json),
        )
        unit_count += 1

        for idx, w in enumerate(getattr(unit, "weapons", [])):
            w_raw = get_raw_dict(w)
            w_id = getattr(w, "id", w_raw.get("id", f"w_{idx}"))
            w_name = getattr(w, "name", w_raw.get("name", ""))
            w_kw = getattr(w, "keywords", w_raw.get("keywords", []))

            cur.execute(
                "INSERT OR REPLACE INTO weapons VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f"{u_id}__{w_id}",
                    u_id,
                    w_name,
                    str(getattr(w, "range", w_raw.get("range", "-"))),
                    str(getattr(w, "attacks", w_raw.get("attacks", "-"))),
                    str(getattr(w, "skill", w_raw.get("skill", w_raw.get("bs", w_raw.get("ws", "-"))))),
                    str(getattr(w, "strength", w_raw.get("strength", "-"))),
                    str(getattr(w, "ap", w_raw.get("ap", "-"))),
                    str(getattr(w, "damage", w_raw.get("damage", "-"))),
                    ", ".join(str(k) for k in w_kw),
                ),
            )
            weapon_count += 1

        for idx, ab in enumerate(getattr(unit, "abilities", [])):
            ab_raw = get_raw_dict(ab)
            ab_id = getattr(ab, "id", ab_raw.get("id", f"ab_{idx}"))
            ab_name = getattr(ab, "name", ab_raw.get("name", ""))
            desc = (
                ab.describe()
                if hasattr(ab, "describe")
                else str(getattr(ab, "description", ab_raw.get("description", "")))
            )
            phases = ", ".join(str(p) for p in getattr(ab, "phases", []))

            cur.execute(
                "INSERT OR REPLACE INTO abilities VALUES (?, ?, ?, ?, ?)",
                (f"{u_id}__{ab_id}", u_id, ab_name, phases, desc),
            )

    enh_count = 0
    seen_enh_ids = set()

    # Source A: top-level ds.enhancements
    for enh in getattr(ds, "enhancements", []):
        e_raw = get_raw_dict(enh)
        e_id = getattr(enh, "id", e_raw.get("id", f"enh_{enh_count}"))
        e_name = getattr(enh, "name", e_raw.get("name", ""))
        f_obj = getattr(enh, "faction", None)
        f_id = getattr(f_obj, "id", None) or e_raw.get("faction_id", "")
        det = getattr(enh, "detachment", e_raw.get("detachment", ""))
        det_name = getattr(det, "name", str(det)) if det else ""
        pts = int(getattr(enh, "points", e_raw.get("points", e_raw.get("cost", 0))) or 0)
        desc = (
            enh.describe()
            if hasattr(enh, "describe")
            else str(getattr(enh, "description", e_raw.get("description", "")))
        )

        if e_name and pts > 0 and e_id not in seen_enh_ids:
            seen_enh_ids.add(e_id)
            cur.execute(
                "INSERT OR REPLACE INTO enhancements VALUES (?, ?, ?, ?, ?, ?)",
                (e_id, f_id, det_name, e_name, pts, desc),
            )
            enh_count += 1

    # Source B: nested inside ds.detachments
    for det in getattr(ds, "detachments", []):
        d_raw = get_raw_dict(det)
        det_name = getattr(det, "name", d_raw.get("name", ""))
        f_obj = getattr(det, "faction", None)
        f_id = getattr(f_obj, "id", None) or d_raw.get("faction_id", "")
        for idx, enh in enumerate(getattr(det, "enhancements", [])):
            e_raw = get_raw_dict(enh)
            e_id = getattr(enh, "id", e_raw.get("id", f"{det_name}_enh_{idx}"))
            e_name = getattr(enh, "name", e_raw.get("name", ""))
            pts = int(getattr(enh, "points", e_raw.get("points", e_raw.get("cost", 0))) or 0)
            desc = (
                enh.describe()
                if hasattr(enh, "describe")
                else str(getattr(enh, "description", e_raw.get("description", "")))
            )
            if e_name and pts > 0 and e_id not in seen_enh_ids:
                seen_enh_ids.add(e_id)
                cur.execute(
                    "INSERT OR REPLACE INTO enhancements VALUES (?, ?, ?, ?, ?, ?)",
                    (e_id, f_id, det_name, e_name, pts, desc),
                )
                enh_count += 1

    conn.commit()
    f_count = cur.execute(
        "SELECT COUNT(DISTINCT faction_id) FROM units WHERE faction_id != ''"
    ).fetchone()[0]
    conn.close()
    print(
        f"Done! Stored {unit_count} units across {f_count} factions, "
        f"{weapon_count} weapon profiles, and {enh_count} enhancements."
    )


if __name__ == "__main__":
    build_sqlite_from_40kdc()
