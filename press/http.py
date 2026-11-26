from press.history import read_print_facts
from press.imprint import imprint_sheet
from workshop import fields, identifier, not_found, transaction


def handle_imprint_request(db, method, path, payload):
    if method == "POST" and path == ("impressions",):
        fields(payload, "sheet_id", "face", "command")
        result = imprint_sheet(db, identifier(payload["sheet_id"], "sheet_id"), payload["face"], payload["command"])
        return 201, result.to_data()
    if method == "GET" and len(path) == 2 and path[0] == "impressions":
        sheet_id = identifier(path[1], "sheet_id")
        with transaction(db):
            facts = read_print_facts(db, sheet_id)
        impressions = facts.impressions
        if facts.carrier is not None and not facts.carrier["identified"]:
            impressions = tuple(item for item in impressions if item.face == "front")
        return 200, {"sheet_id": sheet_id, "impressions": [item.to_data() for item in impressions]}
    raise not_found()
