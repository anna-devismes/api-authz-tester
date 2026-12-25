# API Authorisation Tester

I built this Python lab to test ownership and role-based permissions in a
local Flask document API. The runner compares actual responses with 18
configured expectations. For selected rejected updates, it also compares
the stored document before and after the request to catch unintended
changes.

| Example | What the suite checks |
|---|---|
| Owner reads their own document | The API returns `200`. |
| A different user tries to update the document | The API returns `403` and the stored document stays unchanged. |
| An update contains a valid title and an invalid content value | The API returns `400` and the valid title change is discarded along with the rest of the update. |

[See the two regression demonstrations](docs/regression-demonstrations.md)
for examples of what the suite catches. GitHub Actions runs the unit tests
and exercises the cases against the local demo API.

## What it checks

The 18 API cases cover:

- Owners reading and editing their own documents.
- Users being denied access to another user's documents.
- Administrators accessing and editing both users' documents.
- Missing or invalid API keys.
- Requests for missing documents.
- Rejection of ownership changes, empty updates and invalid field values.
- Rejected updates leaving the document unchanged.

The runner checks HTTP status codes and configured response fields.
For cases with `assert_unchanged`, it reads the document before and after
the request using a separate verification identity.

## Requirements

- Python 3.12 or later.
- A virtual environment.
- The dependencies listed in `requirements.txt`.

GitHub Actions runs the project with Python 3.12.

## Installation

From the repository folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Start the demo API

In the first terminal, activate the environment and run:

```bash
source .venv/bin/activate
ENABLE_LAB_RESET=1 python -m flask --app demo_api run --port 5001
```

The API listens at http://127.0.0.1:5001.

Keep this terminal open while running the API cases.

## Run the access-control cases

In a second terminal, from the same repository folder:

```bash
source .venv/bin/activate
LAB_RESET_TOKEN=admin-token python runner.py --reset-lab
```

Expected summary:

```text
Total: 18 | Passed: 18 | Failed: 0 | Errors: 0
```

The reset option restores the demo documents before the suite starts.
Without `--reset-lab`, cases run against the API's current state.

Show command-line options:

```bash
python runner.py --help
```

Choose a different cases file or API address:

```bash
python runner.py --cases cases.json --base-url http://127.0.0.1:5001
```

## JSON reports

Display the report as JSON:

```bash
LAB_RESET_TOKEN=admin-token python runner.py --reset-lab --format json
```

Save it to a file:

```bash
LAB_RESET_TOKEN=admin-token python runner.py --reset-lab --format json > report.json
```

The report contains a summary and each case's name, outcome and message.
Request credentials are not included in the generated result fields.

Errors that prevent the suite from starting are written to standard error.

## Case format

Cases are defined in `cases.json`.

```json
{
  "name": "Bob cannot update Alice's document",
  "method": "PATCH",
  "document_id": 1,
  "token": "bob-token",
  "json": {
    "title": "Changed by Bob"
  },
  "expected_status": 403,
  "assert_unchanged": true,
  "verification_token": "admin-token"
}
```

| Field | Purpose |
|---|---|
| `name` | Description shown in the results. |
| `document_id` | Document targeted by the request. |
| `token` | API key, or `null` to omit the header. |
| `expected_status` | Expected HTTP status code. |
| `method` | `GET` by default, or `PATCH`. |
| `json` | Request body required for PATCH cases. |
| `expected_json` | Optional response fields and expected values. |
| `assert_unchanged` | Optional before/after comparison for PATCH cases. |
| `verification_token` | Required when `assert_unchanged` is enabled. |

The verifier uses separate requests so its cookies do not affect the
identity being tested. The runner also clears session cookies between cases.

## Outcomes and exit codes

| Outcome | Meaning |
|---|---|
| `PASS` | The configured checks passed. |
| `FAIL` | A response or document state differed from the expectation. |
| `ERROR` | A request or verification could not be completed. |

| Exit code | Meaning |
|---|---|
| `0` | All cases passed. |
| `1` | At least one case failed, with no execution errors. |
| `2` | An execution, configuration or setup error occurred. |

## Demo API

The API stores two fictional documents in memory.

| Identity | Token | Permissions |
|---|---|---|
| Alice | `alice-token` | Read and edit Alice's document. |
| Bob | `bob-token` | Read and edit Bob's document. |
| Administrator | `admin-token` | Read and edit both documents, and reset lab data when enabled. |

| Endpoint | Behaviour |
|---|---|
| `GET /documents/<id>` | Read a document after authentication and permission checks. |
| `PATCH /documents/<id>` | Update its title and/or content after validation. |
| `POST /lab/reset` | Restore the original documents. Requires administrator access and `ENABLE_LAB_RESET=1`. |

Updates cannot change `id` or `owner`. All submitted field values must be
strings, and all fields are validated before modifying the document.

Tokens and document contents are fictional lab data. The demo uses fixed
credentials and Flask's local development server.

## Unit tests

Run the 15 runner tests:

```bash
python -m unittest -v
```

These tests simulate HTTP responses and do not require a running API.
They check response handling, state verification, reset behaviour,
configuration validation, JSON summaries and exit codes.

## Continuous integration

GitHub Actions installs the dependencies, runs the unit tests, starts
the demo API, and executes the access-control cases in text and JSON modes.

The workflow is defined in `.github/workflows/tests.yml`.

## Regression demonstrations

I temporarily introduced two bugs and checked that the runner detected them:

1. Removing the ownership check from document reads.
2. Updating a field before the rest of the request had passed validation.

Both bugs were removed, and the suite returned to 18 passing cases.

[Read the demonstrations](docs/regression-demonstrations.md).

## Limitations

- The runner currently targets the demo's document endpoints and API-key header.
- Cases execute sequentially. State comparisons assume no other client is
  modifying the documents during the run.
- The lab reset restores data once before the suite, rather than before
  every individual case.
- Response checks compare configured top-level JSON fields.
- Read cases expecting a denied status do not currently inspect the body
  for leaked document content.
- Passing the configured cases does not prove that an API is free of
  access-control vulnerabilities.
- The demo API is intended for local development and testing on systems
  you own or have permission to test.
