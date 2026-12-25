import requests
import argparse
import json
import sys
from pathlib import Path

import requests
import os


def load_cases(path):
    with path.open(encoding="utf-8") as file:
        cases = json.load(file)

    if not isinstance(cases, list) or not cases:
        raise ValueError("The cases file must contain a non-empty list.")

    required_fields = {
        "name",
        "document_id",
        "token",
        "expected_status",
    }

    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            raise ValueError(f"Case {index} must be an object.")

        if not required_fields.issubset(case):
            raise ValueError(f"Case {index} is missing required fields.")

        if not isinstance(case["name"], str) or not case["name"].strip():
            raise ValueError(f"Case {index} needs a non-empty name.")

        if type(case["document_id"]) is not int or case["document_id"] < 1:
            raise ValueError(f"Case {index} needs a positive document ID.")

        token = case["token"]
        if token is not None and not isinstance(token, str):
            raise ValueError(f"Case {index} has an invalid token type.")

        status = case["expected_status"]
        if type(status) is not int or not 100 <= status <= 599:
            raise ValueError(f"Case {index} has an invalid expected status.")

        method = case.get("method", "GET")
        if method not in ("GET", "PATCH"):
            raise ValueError(f"Case {index} has an unsupported method.")

        if method == "PATCH" and "json" not in case:
            raise ValueError(f"Case {index} needs a JSON request body.")

        if "expected_json" in case:
            if not isinstance(case["expected_json"], dict):
                raise ValueError(
                    f"Case {index} expected_json must be an object."
                )

        if "assert_unchanged" in case:
            if type(case["assert_unchanged"]) is not bool:
                raise ValueError(
                    f"Case {index} assert_unchanged must be a boolean."
                )

        if case.get("assert_unchanged", False):
            if method != "PATCH":
                raise ValueError(
                    f"Case {index} assert_unchanged requires PATCH."
                )

            verification_token = case.get("verification_token")
            if (
                not isinstance(verification_token, str)
                or not verification_token.strip()
            ):
                raise ValueError(
                    f"Case {index} needs a verification_token."
                )

    return cases


def run_request(session, base_url, case):
    url = f"{base_url.rstrip('/')}/documents/{case['document_id']}"
    headers = {}
    method = case.get("method", "GET")

    if case["token"] is not None:
        headers["X-API-Key"] = case["token"]

    request_options = {
        "headers": headers,
        "timeout": 5,
        "allow_redirects": False,
    }

    if method == "PATCH":
        request_options["json"] = case["json"]

    try:
        with session.request(method, url, **request_options) as response:
            actual_status = response.status_code
            expected_status = case["expected_status"]

            if actual_status != expected_status:
                return {
                    "name": case["name"],
                    "outcome": "FAIL",
                    "message": (
                        f"expected {expected_status}, received {actual_status}"
                    ),
                }

            if "expected_json" in case:
                try:
                    body = response.json()
                except ValueError:
                    return {
                        "name": case["name"],
                        "outcome": "FAIL",
                        "message": "Expected a JSON response.",
                    }

                if not isinstance(body, dict):
                    return {
                        "name": case["name"],
                        "outcome": "FAIL",
                        "message": "Expected a JSON object.",
                    }

                for field, expected_value in case["expected_json"].items():
                    if field not in body or body[field] != expected_value:
                        return {
                            "name": case["name"],
                            "outcome": "FAIL",
                            "message": (
                                f"Response field '{field}' did not match."
                            ),
                        }

    except requests.Timeout:
        return {
            "name": case["name"],
            "outcome": "ERROR",
            "message": "Request timed out.",
        }
    except requests.RequestException:
        return {
            "name": case["name"],
            "outcome": "ERROR",
            "message": "Request could not be completed. Check the API server.",
        }

    return {
        "name": case["name"],
        "outcome": "PASS",
        "message": f"received expected status {expected_status}; checks passed",
    }


def read_document(base_url, document_id, token):
    url = f"{base_url.rstrip('/')}/documents/{document_id}"

    # Separate requests keep the verifier's cookies out of the tested session.
    with requests.get(
        url,
        headers={"X-API-Key": token},
        timeout=5,
        allow_redirects=False,
    ) as response:
        if response.status_code != 200:
            raise ValueError(
                f"Verification GET returned {response.status_code}."
            )

        document = response.json()

        if not isinstance(document, dict):
            raise ValueError("Verification GET must return a JSON object.")

        if document.get("id") != document_id:
            raise ValueError("Verification GET returned an unexpected document.")

        return document


def run_case(session, base_url, case):
    if not case.get("assert_unchanged", False):
        return run_request(session, base_url, case)

    try:
        before = read_document(
            base_url,
            case["document_id"],
            case["verification_token"],
        )
    except (requests.RequestException, ValueError):
        return {
            "name": case["name"],
            "outcome": "ERROR",
            "message": "Could not read the document before the request.",
        }

    result = run_request(session, base_url, case)

    try:
        after = read_document(
            base_url,
            case["document_id"],
            case["verification_token"],
        )
    except (requests.RequestException, ValueError):
        return {
            "name": case["name"],
            "outcome": "ERROR",
            "message": "Could not read the document after the request.",
        }

    if before != after:
        return {
            "name": case["name"],
            "outcome": "FAIL",
            "message": (
                "Document changed when it should have stayed unchanged. "
                + result["message"]
            ),
        }

    result["message"] += "; document unchanged"
    return result

def reset_lab(base_url, token):
    url = f"{base_url.rstrip('/')}/lab/reset"

    try:
        with requests.post(
            url,
            headers={"X-API-Key": token},
            timeout=5,
            allow_redirects=False,
        ) as response:
            if response.status_code != 200:
                raise ValueError(
                    f"Lab reset returned HTTP {response.status_code}."
                )

            body = response.json()

            if body != {"message": "Lab data reset"}:
                raise ValueError("Unexpected lab reset response.")

    except requests.RequestException:
        raise ValueError(
            "Could not complete the lab reset request."
        ) from None
    

def main():
    parser = argparse.ArgumentParser(
        description="Test document API access rules."
    )
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path(__file__).parent / "cases.json",
        help="JSON file containing test cases",
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:5001",
        help="base URL of the API under test",
    )
    parser.add_argument(
        "--reset-lab",
        action="store_true",
        help="reset the demo API before running the cases",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="output format (default: text)",
    )
    args = parser.parse_args()

    try:
        cases = load_cases(args.cases)
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(f"Could not load cases: {error}")

    if args.reset_lab:
        reset_token = os.environ.get("LAB_RESET_TOKEN")

        if not reset_token:
            parser.error(
                "--reset-lab requires the LAB_RESET_TOKEN environment variable."
            )

        try:
            reset_lab(args.base_url, reset_token)
        except ValueError as error:
            parser.exit(2, f"ERROR | {error}\n")


    counts = {"PASS": 0, "FAIL": 0, "ERROR": 0}
    results = []

    with requests.Session() as session:
        # Cookies from earlier cases must not change the next identity.
        for case in cases:
            session.cookies.clear()
            result = run_case(session, args.base_url, case)
            counts[result["outcome"]] += 1
            results.append(result)

    report = {
        "summary": {
            "total": len(results),
            "passed": counts["PASS"],
            "failed": counts["FAIL"],
            "errors": counts["ERROR"],
        },
        "results": results,
    }

    if args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for result in results:
            print(
                f"{result['outcome']} | {result['name']} | "
                f"{result['message']}"
            )

        print(
            f"\nTotal: {len(results)} | "
            f"Passed: {counts['PASS']} | "
            f"Failed: {counts['FAIL']} | "
            f"Errors: {counts['ERROR']}"
        )

    if counts["ERROR"]:
        return 2

    if counts["FAIL"]:
        return 1

    return 0




if __name__ == "__main__":
    sys.exit(main())