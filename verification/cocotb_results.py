"""Read the cocotb xUnit report before admitting an RTL verification result."""

import os
import xml.etree.ElementTree as ET


def require_all_passed(results_xml):
    """Return the pass count for a complete, nonempty suite or exit with a diagnostic."""
    cases = list(ET.parse(results_xml).iter("testcase"))
    if not cases:
        raise SystemExit("cocotb FAILED: no testcases ran")

    problems = []
    for case in cases:
        for outcome in case:
            if outcome.tag in ("skipped", "failure", "error"):
                problems.append(f"{case.get('name', '<unnamed>')} ({outcome.tag})")
    if problems:
        raise SystemExit("cocotb FAILED: " + ", ".join(problems))

    # cocotb 2.1 omits filtered-out cases from XML, so even an all-pass
    # report cannot establish that the full suite ran with a selector set.
    for selector in ("COCOTB_TEST_FILTER", "COCOTB_TESTCASE"):
        if os.environ.get(selector):
            raise SystemExit(
                f"cocotb FAILED: unset {selector} to verify the full suite"
            )
    return len(cases)
