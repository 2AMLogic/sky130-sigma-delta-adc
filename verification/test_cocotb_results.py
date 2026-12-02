"""Checks for admitting cocotb results to the RTL verification records."""

import os
import unittest
from io import StringIO
from unittest.mock import patch

from cocotb_results import require_all_passed


def report(cases):
    return StringIO(f"<testsuites><testsuite>{cases}</testsuite></testsuites>")


class CocotbResultsTest(unittest.TestCase):
    @patch.dict(os.environ, {"COCOTB_TEST_FILTER": "", "COCOTB_TESTCASE": ""})
    def test_counts_passed_cases(self):
        xml = report('<testcase name="first"/><testcase name="second"/>')
        self.assertEqual(require_all_passed(xml), 2)

    def test_rejects_filtered_report_omitting_unselected_cases(self):
        for selector in ("COCOTB_TEST_FILTER", "COCOTB_TESTCASE"):
            with (
                self.subTest(selector=selector),
                patch.dict(os.environ, {selector: "first"}, clear=True),
                self.assertRaisesRegex(SystemExit, selector),
            ):
                require_all_passed(report('<testcase name="first"/>'))

    def test_rejects_empty_suite(self):
        with self.assertRaisesRegex(SystemExit, "no testcases"):
            require_all_passed(report(""))

    def test_rejects_each_nonpassing_outcome(self):
        for outcome in ("skipped", "failure", "error"):
            with self.subTest(outcome=outcome):
                xml = report(
                    f'<testcase name="accumulates_ones"><{outcome}/></testcase>'
                )
                with self.assertRaisesRegex(SystemExit, "accumulates_ones"):
                    require_all_passed(xml)

    def test_names_every_nonpassing_case_in_mixed_suite(self):
        xml = report("""
            <testcase name="ran_ok"/>
            <testcase name="excluded"><skipped/></testcase>
            <testcase name="mismatch"><failure/></testcase>
            <testcase name="crash"><error/></testcase>
        """)
        with self.assertRaises(SystemExit) as rejected:
            require_all_passed(xml)
        message = str(rejected.exception)
        for name in ("excluded", "mismatch", "crash"):
            self.assertIn(name, message)
        self.assertNotIn("ran_ok", message)
