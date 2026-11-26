"""Low-level lookups for papers that are mounted on a two-slot carrier.

Kept free of the printing/observation imports so both the press and the
paper layers can ask whether a paper is currently held by a carrier.
"""


def carrier_context(db, sheet_id):
    """Return the carrier facts that affect visibility, or None if unmounted."""
    row = db.execute(
        """SELECT c.carrier_id, c.identified, s.slot
           FROM carrier_members AS m
           JOIN carriers AS c ON c.carrier_id = m.carrier_id
           LEFT JOIN carrier_slots AS s ON s.carrier_id = m.carrier_id AND s.sheet_id = m.sheet_id
           WHERE m.sheet_id = ?""",
        (sheet_id,),
    ).fetchone()
    if row is None:
        return None
    return {"carrier_id": row["carrier_id"], "identified": bool(row["identified"]), "slot": row["slot"]}


def is_mounted(db, sheet_id):
    return carrier_context(db, sheet_id) is not None
