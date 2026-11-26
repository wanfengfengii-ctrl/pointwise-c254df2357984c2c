"""Single verification entry: original regression, then the carrier walkthrough.

Runs ``check_project.py``'s full unittest suite first, then exercises the
two-slot carrier flow over real loopback HTTP. Any failing step makes the whole
command exit non-zero.
"""
import json
import sys

import carrier_walkthrough
import check_project


def _run_carrier_flow():
    result = {
        "a_is_y": carrier_walkthrough.safe_case("Y"),
        "a_is_x_both_already_printed": carrier_walkthrough.safe_case("X", True),
        "unsafe_until_scan": carrier_walkthrough.asymmetric_case(),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


def main():
    if check_project.main() != 0:
        print("REGRESSION FAILED", file=sys.stderr)
        return 1
    try:
        _run_carrier_flow()
    except AssertionError as exc:
        print(f"CARRIER FLOW FAILED: {exc}", file=sys.stderr)
        return 1
    print("CARRIER VERIFY PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
