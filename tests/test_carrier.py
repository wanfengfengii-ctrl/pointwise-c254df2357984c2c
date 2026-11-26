from tests.support import WorkshopCase, scenario

CARRIER = "TRAY"


class CarrierTests(WorkshopCase):
    def prepare(self, y_command="P"):
        rig = self.rig
        proof = rig.install({"draft_id": "community-split"})["body"]["proof_id"]
        fronts = {}
        for sheet, command, edge in (("X", "P", 0), ("Y", y_command, 4)):
            rig.register(sheet, proof)
            fronts[sheet] = rig.imprint(sheet, "front", command)
            rig.observe(sheet, [edge, 0])
        return proof, fronts

    def mount(self, status=201):
        return self.rig.station.call(
            "POST", "/carriers", {"carrier_id": CARRIER, "sheet_ids": ["Y", "X"]}, status)

    def back(self, slot, request_id=None, command="P", status=201):
        request_id = request_id or f"stroke-{slot.lower()}"
        return self.rig.station.call(
            "POST", f"/carriers/{CARRIER}/back",
            {"slot": slot, "request_id": request_id, "command": command}, status)

    def scan(self, slot, sheet, status=201):
        return self.rig.station.call(
            "POST", f"/carriers/{CARRIER}/identify", {"slot": slot, "sheet_id": sheet}, status)

    def test_mount_eligibility_and_errors(self):
        rig = self.rig
        self.prepare()
        self.mount()
        self.assert_error(self.mount(status=409), "carrier_exists")
        # a mounted paper cannot be re-mounted on another carrier
        self.assert_error(
            rig.station.call("POST", "/carriers",
                             {"carrier_id": "OTHER", "sheet_ids": ["X", "Y"]}, status=409),
            "carrier_ineligible")
        self.assert_error(
            rig.station.call("POST", "/carriers", {"carrier_id": "NEW", "sheet_ids": ["X"]}, status=400),
            "invalid_request")
        self.assert_error(
            rig.station.call("POST", "/carriers", {"carrier_id": "NEW", "sheet_ids": ["X", "X"]}, status=400),
            "invalid_request")
        self.assert_error(
            rig.station.call("POST", "/carriers", {"carrier_id": "NEW", "sheet_ids": ["X", "NOPE"]}, status=404),
            "sheet_not_found")

    def test_ineligible_sheets(self):
        rig = self.rig
        single = rig.install({"spec": {"width": 5, "height": 3, "sides": "single",
                                       "faces": {"front": [[1, 1]]}}})["body"]["proof_id"]
        rig.register("ONE", single)
        rig.imprint("ONE", "front")
        double = rig.install({"draft_id": "community-split"})["body"]["proof_id"]
        rig.register("OPEN", double)
        rig.imprint("OPEN", "front")
        # different proofs
        self.assert_error(
            rig.station.call("POST", "/carriers", {"carrier_id": "C1", "sheet_ids": ["ONE", "OPEN"]}, status=409),
            "carrier_ineligible")
        # no unique orientation yet
        rig.register("TWIN", double)
        rig.imprint("TWIN", "front")
        rig.observe("TWIN", [0, 0])
        self.assert_error(
            rig.station.call("POST", "/carriers", {"carrier_id": "C2", "sheet_ids": ["OPEN", "TWIN"]}, status=409),
            "carrier_ineligible")
        rig.observe("OPEN", [0, 0])
        self.assertEqual(
            rig.station.call("POST", "/carriers", {"carrier_id": "C3", "sheet_ids": ["OPEN", "TWIN"]},
                             status=201)["sheet_ids"], ["OPEN", "TWIN"])
        # a paper that already took a back impression cannot be mounted
        back_proof = self.direct_proof([(1, 1)], [(3, 1)])
        rig.register("FIN", back_proof)
        rig.imprint("FIN", "front")
        rig.observe("FIN", [4, 0])
        rig.imprint("FIN", "back")
        rig.register("FIN2", back_proof)
        rig.imprint("FIN2", "front")
        rig.observe("FIN2", [4, 0])
        self.assert_error(
            rig.station.call("POST", "/carriers", {"carrier_id": "C4", "sheet_ids": ["FIN", "FIN2"]}, status=409),
            "carrier_ineligible")

    def test_unidentified_hides_backs_and_scan_reveals(self):
        rig = self.rig
        _, fronts = self.prepare("Q")
        self.mount()
        receipt = self.back("A")
        self.assertEqual(receipt, {"carrier_id": CARRIER, "slot": "A", "request_id": "stroke-a", "command": "P"})
        for sheet in ("X", "Y"):
            self.assertEqual([row["face"] for row in rig.impressions(sheet)], ["front"])
        pending = rig.inspect(["X", "Y"])
        self.assertEqual([(row["sheet_id"], row["reason"]) for row in pending["unfinished"]],
                         [("X", "pending_identity"), ("Y", "pending_identity")])
        # mounted papers take no readings and no per-paper back printing
        self.assert_error(rig.observe("X", [0, 0], status=409), "carrier_managed")
        self.assert_error(rig.imprint("Y", "back", status=409), "carrier_managed")
        mapping = self.scan("A", "Y")
        self.assertEqual(mapping, {"A": "Y", "B": "X"})
        self.assertEqual(self.scan("B", "X", status=200), mapping)
        y = rig.impressions("Y")
        self.assertEqual([row["face"] for row in y], ["front", "back"])
        self.assertEqual(y[1]["position"], [[3, 1]])
        self.assertEqual(y[1]["front_impression_id"], fronts["Y"]["impression_id"])
        self.assertEqual(y[1]["slot_receipt"], receipt)
        self.assertEqual([row["face"] for row in rig.impressions("X")], ["front"])
        result = rig.inspect(["Y", "X"])
        self.assertEqual([row["sheet_id"] for row in result["completed"]], ["Y"])
        self.assertEqual([(row["sheet_id"], row["reason"]) for row in result["unfinished"]],
                         [("X", "missing_impression")])
        scenario(
            "carrier_identify", {"slot_a": "Y", "front": fronts["Y"]},
            {"position": [[3, 1]], "completed": ["Y"]},
            {"position": y[1]["position"], "completed": [row["sheet_id"] for row in result["completed"]]},
            receipt, y[1]["slot_receipt"],
            ["press/carriers.py", "press/history.py", "finish/inspection.py"],
            "Once A is identified as Y, only Y's back becomes visible at its actual landing point.",
        )

    def test_unknown_assignment_requires_both_fits(self):
        rig = self.rig
        self.prepare("P")
        self.mount()
        # Y's front is at (1,1) and right-loaded, so P lands at (3,1): no fit for both papers.
        self.assert_error(self.back("A", status=409), "incompatible")
        self.assert_error(self.back("A", "x", "Z", status=422), "invalid_command")
        self.assertEqual([row["face"] for row in rig.impressions("X")], ["front"])
        self.scan("A", "X")
        a = self.back("A")
        b = self.back("B", "stroke-b", "Q")
        self.assertEqual(a["command"], "P")
        self.assertEqual(b["command"], "Q")
        self.assertEqual(rig.impressions("X")[1]["position"], [[1, 1]])
        self.assertEqual(rig.impressions("Y")[1]["position"], [[1, 1]])

    def test_request_replay_and_conflicts(self):
        rig = self.rig
        self.prepare("Q")
        self.mount()
        receipt = self.back("A", "stroke-a")
        self.assertEqual(self.back("A", "stroke-a", status=200), receipt)
        self.assert_error(self.back("A", "stroke-a", "Q", status=409), "carrier_request_conflict")
        self.assert_error(self.back("B", "stroke-a", status=409), "carrier_request_conflict")
        self.assert_error(self.back("A", "other", status=409), "slot_already_printed")
        self.assert_error(self.scan("A", "NOPE", status=409), "carrier_scan_conflict")
        self.scan("A", "Y")
        self.assertEqual(self.back("A", "stroke-a", status=200), receipt)
        self.assert_error(self.scan("A", "X", status=409), "carrier_scan_conflict")
        self.assert_error(rig.station.call("POST", f"/carriers/{CARRIER}/identify",
                                           {"slot": "C", "sheet_id": "Y"}, status=422), "invalid_slot")

    def test_both_slots_before_scan_and_reopen(self):
        rig = self.rig
        _, fronts = self.prepare("Q")
        self.mount()
        a = self.back("A", "stroke-a")
        b = self.back("B", "stroke-b")
        rig.stop_station()
        rig.start_station()
        self.assertEqual(self.back("A", "stroke-a", status=200), a)
        self.assertEqual(self.back("B", "stroke-b", status=200), b)
        self.assertEqual(self.scan("A", "X"), {"A": "X", "B": "Y"})
        result = rig.inspect(["X", "Y"])
        self.assertEqual([row["sheet_id"] for row in result["completed"]], ["X", "Y"])
        self.assertEqual(result["completed"][0]["impressions"][1]["slot_receipt"], a)
        self.assertEqual(result["completed"][1]["impressions"][1]["slot_receipt"], b)
        self.assertEqual(result["completed"][0]["impressions"][1]["front_impression_id"],
                         fronts["X"]["impression_id"])
        self.assertEqual(self.scan("A", "X", status=200), {"A": "X", "B": "Y"})
