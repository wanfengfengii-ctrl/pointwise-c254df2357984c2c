"""Two-slot carriers: mounting, unidentified back printing, and identification.

A carrier holds one double-sided paper per slot, both from the same proof. At
mount time the pair is known but the letter-to-sheet assignment is not; a scan
of either slot's original paper number later pins the whole carrier down.
"""
from dataclasses import dataclass

from paper.intake import read_sheet
from paper.observations import read_sheet_directions
from press.candidates import evaluate_back_request
from press.history import append_impression, read_sheet_impressions
from proof.layout import BACK_OFFSETS
from proof.loading import read_loaded_proof
from workshop import BusinessError, transaction


SLOTS = ("A", "B")


def _other_slot(slot):
    return "B" if slot == "A" else "A"


@dataclass(frozen=True)
class Carrier:
    carrier_id: str
    identified: bool


def read_carrier(db, carrier_id):
    row = db.execute("SELECT identified FROM carriers WHERE carrier_id = ?", (carrier_id,)).fetchone()
    if row is None:
        raise BusinessError("carrier_not_found", "Carrier does not exist.", 404)
    return Carrier(carrier_id, bool(row["identified"]))


def read_members(db, carrier_id):
    rows = db.execute(
        "SELECT sheet_id FROM carrier_members WHERE carrier_id = ? ORDER BY sheet_id", (carrier_id,)
    )
    return tuple(row["sheet_id"] for row in rows)


def read_slots(db, carrier_id):
    rows = db.execute(
        "SELECT slot, sheet_id FROM carrier_slots WHERE carrier_id = ?", (carrier_id,)
    )
    return {row["slot"]: row["sheet_id"] for row in rows}


def _front_impression(db, sheet_id):
    for item in read_sheet_impressions(db, sheet_id):
        if item.face == "front":
            return item
    return None


def _back_impression(db, sheet_id):
    for item in read_sheet_impressions(db, sheet_id):
        if item.face == "back":
            return item
    return None


def _evaluate(db, sheet_id, command):
    sheet = read_sheet(db, sheet_id)
    layout = read_loaded_proof(db, sheet.proof_id).layout
    front = _front_impression(db, sheet_id)
    directions = read_sheet_directions(db, sheet_id, layout)
    return evaluate_back_request(layout, front.position, directions, command)


def mount_carrier(db, carrier_id, sheet_ids):
    if len(sheet_ids) != 2 or len(set(sheet_ids)) != 2:
        raise BusinessError("invalid_request", "A carrier needs exactly two distinct paper numbers.")
    with transaction(db, write=True):
        if db.execute("SELECT 1 FROM carriers WHERE carrier_id = ?", (carrier_id,)).fetchone():
            raise BusinessError("carrier_exists", "This carrier number already exists.", 409)
        proofs = {}
        for sheet_id in sheet_ids:
            proofs[sheet_id] = read_sheet(db, sheet_id)
        if len({sheet.proof_id for sheet in proofs.values()}) != 1:
            raise BusinessError("carrier_ineligible", "Both papers must come from the same proof.", 409)
        for sheet_id in sorted(sheet_ids):
            sheet = proofs[sheet_id]
            layout = read_loaded_proof(db, sheet.proof_id).layout
            if layout.sides != "double":
                raise BusinessError("carrier_ineligible", "Only double-sided papers can be mounted.", 409)
            if db.execute("SELECT 1 FROM carrier_members WHERE sheet_id = ?", (sheet_id,)).fetchone():
                raise BusinessError("carrier_ineligible", "This paper has already been mounted.", 409)
            if _front_impression(db, sheet_id) is None or _back_impression(db, sheet_id) is not None:
                raise BusinessError("carrier_ineligible", "The paper needs a front and no back impression.", 409)
            if len(read_sheet_directions(db, sheet_id, layout)) != 1:
                raise BusinessError("carrier_ineligible", "The paper orientation is not yet unique.", 409)
        db.execute("INSERT INTO carriers(carrier_id, identified) VALUES (?, 0)", (carrier_id,))
        for sheet_id in sorted(sheet_ids):
            db.execute(
                "INSERT INTO carrier_members(carrier_id, sheet_id) VALUES (?, ?)",
                (carrier_id, sheet_id),
            )
    return {"carrier_id": carrier_id, "sheet_ids": sorted(sheet_ids)}


def _receipt(carrier_id, slot, request_id, command):
    return {"carrier_id": carrier_id, "slot": slot, "request_id": request_id, "command": command}


def _materialize(db, carrier_id, slot):
    row = db.execute(
        """SELECT request_id, command, impression_id FROM carrier_prints
           WHERE carrier_id = ? AND slot = ?""",
        (carrier_id, slot),
    ).fetchone()
    if row is None or row["impression_id"] is not None:
        return
    sheet_id = read_slots(db, carrier_id)[slot]
    receipt = _receipt(carrier_id, slot, row["request_id"], row["command"])
    eligibility = _evaluate(db, sheet_id, row["command"])
    if eligibility.status != "printed":
        raise BusinessError("incompatible", "The stored slot command cannot be used on this paper.", 409)
    front = _front_impression(db, sheet_id)
    impression = append_impression(db, read_sheet(db, sheet_id), "back", row["command"],
                                   eligibility.position, front.impression_id, receipt)
    db.execute(
        "UPDATE carrier_prints SET impression_id = ? WHERE carrier_id = ? AND slot = ?",
        (impression.impression_id, carrier_id, slot),
    )


def print_slot(db, carrier_id, slot, request_id, command):
    if not isinstance(command, str) or command not in BACK_OFFSETS:
        raise BusinessError("invalid_command", "Unknown command for the back face.", 422)
    with transaction(db, write=True):
        carrier = read_carrier(db, carrier_id)
        existing = db.execute(
            """SELECT slot, command FROM carrier_prints
               WHERE carrier_id = ? AND request_id = ?""",
            (carrier_id, request_id),
        ).fetchone()
        if existing is not None:
            if existing["slot"] == slot and existing["command"] == command:
                return 200, _receipt(carrier_id, slot, request_id, command)
            raise BusinessError("carrier_request_conflict",
                                "This request number was used with other parameters.", 409)
        if db.execute(
            "SELECT 1 FROM carrier_prints WHERE carrier_id = ? AND slot = ?", (carrier_id, slot)
        ).fetchone():
            raise BusinessError("slot_already_printed", "This slot already has an impression.", 409)
        if carrier.identified:
            sheet_id = read_slots(db, carrier_id)[slot]
            candidates = (sheet_id,)
        else:
            candidates = read_members(db, carrier_id)
        for candidate in candidates:
            if _evaluate(db, candidate, command).status != "printed":
                raise BusinessError("incompatible", "The requested placement cannot be used on this paper.", 409)
        db.execute(
            """INSERT INTO carrier_prints(carrier_id, request_id, slot, command, impression_id)
               VALUES (?, ?, ?, ?, NULL)""",
            (carrier_id, request_id, slot, command),
        )
        if carrier.identified:
            _materialize(db, carrier_id, slot)
    return 201, _receipt(carrier_id, slot, request_id, command)


def identify_slot(db, carrier_id, slot, sheet_id):
    with transaction(db, write=True):
        carrier = read_carrier(db, carrier_id)
        members = read_members(db, carrier_id)
        if sheet_id not in members:
            raise BusinessError("carrier_scan_conflict", "This paper is not mounted on the carrier.", 409)
        mapping = read_slots(db, carrier_id)
        if carrier.identified:
            if mapping.get(slot) == sheet_id:
                return 200, mapping
            raise BusinessError("carrier_scan_conflict", "The scan contradicts the established assignment.", 409)
        mapping = {slot: sheet_id, _other_slot(slot): (set(members) - {sheet_id}).pop()}
        db.execute("UPDATE carriers SET identified = 1 WHERE carrier_id = ?", (carrier_id,))
        for position_slot in SLOTS:
            db.execute(
                "INSERT INTO carrier_slots(carrier_id, slot, sheet_id) VALUES (?, ?, ?)",
                (carrier_id, position_slot, mapping[position_slot]),
            )
        for printed_slot in SLOTS:
            _materialize(db, carrier_id, printed_slot)
    return 201, mapping
