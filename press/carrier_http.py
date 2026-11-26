from press.carriers import identify_slot, mount_carrier, print_slot
from workshop import BusinessError, fields, identifier, not_found


def _slot(value):
    if value not in ("A", "B"):
        raise BusinessError("invalid_slot", "Slot must be A or B.", 422)
    return value


def handle_carrier_request(db, method, path, payload):
    if method == "POST" and path == ("carriers",):
        fields(payload, "carrier_id", "sheet_ids")
        sheet_ids = payload["sheet_ids"]
        if not isinstance(sheet_ids, list):
            raise BusinessError("invalid_request", "sheet_ids must be an array.")
        ids = [identifier(sheet_id, "sheet_id") for sheet_id in sheet_ids]
        return 201, mount_carrier(db, identifier(payload["carrier_id"], "carrier_id"), ids)
    if method == "POST" and len(path) == 3 and path[0] == "carriers" and path[2] == "back":
        fields(payload, "slot", "request_id", "command")
        slot = _slot(payload["slot"])
        status, receipt = print_slot(
            db, identifier(path[1], "carrier_id"), slot,
            identifier(payload["request_id"], "request_id"), payload["command"],
        )
        return status, receipt
    if method == "POST" and len(path) == 3 and path[0] == "carriers" and path[2] == "identify":
        fields(payload, "slot", "sheet_id")
        slot = _slot(payload["slot"])
        status, mapping = identify_slot(
            db, identifier(path[1], "carrier_id"), slot, identifier(payload["sheet_id"], "sheet_id"),
        )
        return status, mapping
    raise not_found()
