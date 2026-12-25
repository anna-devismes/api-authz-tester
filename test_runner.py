import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import requests

from runner import (
    load_cases,
    main,
    reset_lab,
    run_case,
    run_request,
)


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.base_url = "http://127.0.0.1:5001"
        self.case = {
            "name": "Alice reads her document",
            "document_id": 1,
            "token": "alice-token",
            "expected_status": 200,
        }
        self.session = MagicMock()

    def set_response(self, status, body=None):
        response = Mock()
        response.status_code = status
        response.json.return_value = body

        context = self.session.request.return_value
        context.__enter__.return_value = response
        context.__exit__.return_value = False

        return response

    def test_expected_status_passes(self):
        self.set_response(200)

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "PASS")
        self.session.request.assert_called_once_with(
            "GET",
            self.base_url + "/documents/1",
            headers={"X-API-Key": "alice-token"},
            timeout=5,
            allow_redirects=False,
        )

    def test_unexpected_status_fails(self):
        self.set_response(200)
        self.case["expected_status"] = 403

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "FAIL")

    def test_wrong_response_content_fails(self):
        self.case["expected_json"] = {"owner": "alice"}
        self.set_response(200, {"owner": "bob"})

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "FAIL")

    def test_non_json_response_fails_when_json_expected(self):
        self.case["expected_json"] = {"owner": "alice"}
        response = self.set_response(200)
        response.json.side_effect = ValueError("Invalid JSON")

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "FAIL")

    def test_timeout_is_error(self):
        self.session.request.side_effect = requests.Timeout()

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "ERROR")

    def test_connection_failure_is_error(self):
        self.session.request.side_effect = requests.ConnectionError()

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "ERROR")

    def test_missing_token_omits_authentication_header(self):
        self.case["token"] = None
        self.case["expected_status"] = 401
        self.set_response(401)

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "PASS")
        self.assertEqual(
            self.session.request.call_args.kwargs["headers"],
            {},
        )

    def test_patch_sends_json_body(self):
        self.case["method"] = "PATCH"
        self.case["json"] = {"title": "Updated"}
        self.set_response(200)

        result = run_request(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "PASS")
        self.assertEqual(
            self.session.request.call_args.args[0],
            "PATCH",
        )
        self.assertEqual(
            self.session.request.call_args.kwargs["json"],
            {"title": "Updated"},
        )

    def test_changed_document_fails_even_with_expected_status(self):
        self.case.update({
            "method": "PATCH",
            "json": {"title": "Unauthorised change"},
            "expected_status": 403,
            "assert_unchanged": True,
            "verification_token": "admin-token",
        })
        self.set_response(403)

        with patch(
            "runner.read_document",
            side_effect=[
                {"id": 1, "title": "Original"},
                {"id": 1, "title": "Unauthorised change"},
            ],
        ):
            result = run_case(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "FAIL")
        self.assertIn("Document changed", result["message"])

    def test_unchanged_document_preserves_pass(self):
        self.case.update({
            "method": "PATCH",
            "json": {"owner": "bob"},
            "expected_status": 400,
            "assert_unchanged": True,
            "verification_token": "admin-token",
        })
        self.set_response(400)
        document = {"id": 1, "owner": "alice"}

        with patch("runner.read_document", return_value=document):
            result = run_case(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "PASS")
        self.assertIn("document unchanged", result["message"])

    def test_verification_failure_is_error(self):
        self.case.update({
            "assert_unchanged": True,
            "verification_token": "admin-token",
        })

        with patch(
            "runner.read_document",
            side_effect=requests.ConnectionError(),
        ):
            result = run_case(self.session, self.base_url, self.case)

        self.assertEqual(result["outcome"], "ERROR")
        self.session.request.assert_not_called()

    def test_reset_rejects_forbidden_response(self):
        with patch("runner.requests.post") as post:
            response = post.return_value.__enter__.return_value
            response.status_code = 403

            with self.assertRaisesRegex(ValueError, "403"):
                reset_lab(self.base_url, "alice-token")

    def test_reset_accepts_expected_response(self):
        with patch("runner.requests.post") as post:
            response = post.return_value.__enter__.return_value
            response.status_code = 200
            response.json.return_value = {"message": "Lab data reset"}

            reset_lab(self.base_url, "admin-token")

    def test_invalid_configuration_is_rejected(self):
        invalid_case = dict(self.case, expected_status="200")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.json"
            path.write_text(
                json.dumps([invalid_case]),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_cases(path)

    def test_json_report_counts_each_case_once_and_sets_exit_code(self):
        scenarios = [
            ("PASS", 0, {"passed": 2, "failed": 0, "errors": 0}),
            ("FAIL", 1, {"passed": 0, "failed": 2, "errors": 0}),
            ("ERROR", 2, {"passed": 0, "failed": 0, "errors": 2}),
        ]
        cases = [
            dict(self.case, name="First case"),
            dict(self.case, name="Second case"),
        ]

        for outcome, expected_exit, expected_counts in scenarios:
            with self.subTest(outcome=outcome):
                output = io.StringIO()
                results = [
                    {
                        "name": case["name"],
                        "outcome": outcome,
                        "message": "Simulated result",
                    }
                    for case in cases
                ]

                with (
                    patch(
                        "sys.argv",
                        ["runner.py", "--format", "json"],
                    ),
                    patch("runner.load_cases", return_value=cases),
                    patch("runner.requests.Session"),
                    patch(
                        "runner.run_case",
                        side_effect=results,
                    ) as execute_case,
                    redirect_stdout(output),
                ):
                    exit_code = main()

                report = json.loads(output.getvalue())

                self.assertEqual(exit_code, expected_exit)
                self.assertEqual(execute_case.call_count, 2)
                self.assertEqual(
                    report["summary"],
                    {"total": 2, **expected_counts},
                )
                self.assertEqual(report["results"], results)


if __name__ == "__main__":
    unittest.main()