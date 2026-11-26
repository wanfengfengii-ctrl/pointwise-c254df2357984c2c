import argparse
import json

from tests.support import Rig


CARRIER = "TRAY"
SHEETS = ("X", "Y")


def expect(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def prepare(rig, y_command):
    proof = rig.install({"draft_id": "community-split"})["body"]["proof_id"]
    rig.stop_author()
    fronts = {}
    for sheet, command, edge, direction in (("X", "P", 0, "left"), ("Y", y_command, 4, "right")):
        rig.register(sheet, proof)
        rig.imprint(sheet, "front", command)
        reading = rig.observe(sheet, [edge, 0])
        expect(f"{sheet} direction", reading["directions"], [direction])
        fronts[sheet], = rig.impressions(sheet)
    expect("front positions", [fronts[s]["position"] for s in SHEETS],
           [[[1, 1]], [[3 if y_command == "Q" else 1, 1]]])
    return fronts


def mount(rig):
    payload = {"carrier_id": CARRIER, "sheet_ids": ["Y", "X"]}
    return rig.station.call("POST", "/carriers", payload, status=201)


def print_back(rig, slot, request_id, command="P", status=201):
    request = {"slot": slot, "request_id": request_id, "command": command}
    response = rig.station.call("POST", f"/carriers/{CARRIER}/back", request, status=status)
    if status in (200, 201):
        expect("slot receipt", response, {"carrier_id": CARRIER, **request})
    return response


def scan(rig, slot, sheet, status=201):
    payload = {"slot": slot, "sheet_id": sheet}
    return rig.station.call("POST", f"/carriers/{CARRIER}/identify", payload, status=status)


def report(rig, fronts, assigned, pending=False):
    histories = {}
    for sheet, front in fronts.items():
        rows = rig.impressions(sheet)
        expect(f"{sheet} face order", [row["face"] for row in rows],
               ["front", "back"] if sheet in assigned else ["front"])
        expect(f"{sheet} original front", rows[0], front)
        if sheet in assigned:
            receipt, position = assigned[sheet]
            back = rows[1]
            expect(f"{sheet} attributed back", (back["sheet_id"], back["proof_id"], back["position"],
                   back["front_impression_id"], back["command"], back["slot_receipt"]),
                   (sheet, front["proof_id"], position, front["impression_id"], receipt["command"], receipt))
        histories[sheet] = rows
    result = rig.inspect(list(reversed(SHEETS)))
    expect("completed papers", [row["sheet_id"] for row in result["completed"]], sorted(assigned))
    reason = "pending_identity" if pending else "missing_impression"
    expect("unfinished papers", [(row["sheet_id"], row["reason"]) for row in result["unfinished"]],
           [(sheet, reason) for sheet in SHEETS if sheet not in assigned])
    for row in result["completed"]:
        expect("acceptance attribution", row["impressions"], histories[row["sheet_id"]])
    return result


def baseline():
    with Rig() as rig:
        fronts = prepare(rig, "Q")
        first = report(rig, fronts, {})
        backs = {sheet: rig.imprint(sheet, "back", "P") for sheet in SHEETS}
        for sheet, back in backs.items():
            expect(f"{sheet} V1 back", (back["position"], back["front_impression_id"]),
                   (fronts[sheet]["position"], fronts[sheet]["impression_id"]))
        result = rig.inspect(list(SHEETS))
        expect("ordinary completions", [row["sheet_id"] for row in result["completed"]], list(SHEETS))
        expect("old acceptance", rig.receipt(first["acceptance_id"]), first)
        return {"ordinary_backs": backs, "ordinary_acceptance": result}


def safe_case(a_paper, both_before_scan=False):
    b_paper = "X" if a_paper == "Y" else "Y"
    with Rig() as rig:
        fronts = prepare(rig, "Q")
        ordinary = report(rig, fronts, {})
        mount(rig)
        a_receipt = print_back(rig, "A", "stroke-a")
        b_receipt = print_back(rig, "B", "stroke-b") if both_before_scan else None
        pending = report(rig, fronts, {}, pending=True)
        rig.stop_station()
        rig.start_station()
        expect("replay before scan", print_back(rig, "A", "stroke-a", status=200), a_receipt)
        mapping = {"A": a_paper, "B": b_paper}
        expect("whole carrier mapping", scan(rig, "A", a_paper), mapping)
        expect("matching scan replay", scan(rig, "B", b_paper, status=200), mapping)
        assigned = {a_paper: (a_receipt, fronts[a_paper]["position"])}
        if b_receipt is not None:
            assigned[b_paper] = (b_receipt, fronts[b_paper]["position"])
        first = report(rig, fronts, assigned)
        expect("replay after scan", print_back(rig, "A", "stroke-a", status=200), a_receipt)
        print_back(rig, "B", "stroke-a", status=409)
        print_back(rig, "A", "stroke-a", "Q", status=409)
        print_back(rig, "A", "other-number", status=409)
        scan(rig, "A", b_paper, status=409)
        scan(rig, "A", "other-sheet", status=409)
        if b_receipt is None:
            b_receipt = print_back(rig, "B", "stroke-b")
            assigned[b_paper] = (b_receipt, fronts[b_paper]["position"])
        rig.stop_station()
        rig.start_station()
        expect("mapping after reopening", scan(rig, "A", a_paper, status=200), mapping)
        expect("receipt after reopening", print_back(rig, "B", "stroke-b", status=200), b_receipt)
        final = report(rig, fronts, assigned)
        for saved in (ordinary, pending, first):
            expect("frozen acceptance", rig.receipt(saved["acceptance_id"]), saved)
        return {"slot_a_receipt": a_receipt, "before_identity": pending, "scan": mapping,
                "first_attributed_acceptance": first, "final_acceptance": final}


def asymmetric_case():
    with Rig() as rig:
        fronts = prepare(rig, "P")
        mount(rig)
        print_back(rig, "A", "unsafe", status=409)
        rig.imprint("X", "back", status=409)
        paper = rig.paper("X")
        rig.observe("X", [0, 0], status=409)
        expect("rejected reading leaves paper unchanged", rig.paper("X"), paper)
        report(rig, fronts, {}, pending=True)
        expect("scan", scan(rig, "A", "X"), {"A": "X", "B": "Y"})
        report(rig, fronts, {})
        a = print_back(rig, "A", "confirmed-a")
        b = print_back(rig, "B", "confirmed-b", "Q")
        return report(rig, fronts, {"X": (a, [[1, 1]]), "Y": (b, [[1, 1]])})


def main():
    parser = argparse.ArgumentParser(description="Verify or display the carrier examples over local HTTP")
    parser.add_argument("mode", choices=("baseline", "verify", "demo"))
    mode = parser.parse_args().mode
    if mode == "baseline":
        result = baseline()
    elif mode == "demo":
        result = safe_case("Y")
    else:
        result = {"a_is_y": safe_case("Y"), "a_is_x_both_already_printed": safe_case("X", True),
                  "unsafe_until_scan": asymmetric_case()}
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
