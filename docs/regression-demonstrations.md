# Regression demonstrations

I introduced two temporary bugs in the local demo API to check that the
runner detects broken behaviour. Both changes were removed afterward.

## Baseline

With the correct implementation, all 18 API cases pass.

The runner returns exit code 0.

## 1. Missing ownership check on document reads

### Change

I temporarily disabled the owner/admin permission check in `get_docs()`.
Authentication and document existence checks remained enabled.

### Result

Alice could read Bob's document, and Bob could read Alice's document.

Both requests returned 200 instead of the expected 403.

The suite reported 16 passing cases and 2 failures, with exit code 1.

### Correction

I restored the permission check. All 18 cases passed again.

## 2. Partial update before validation finishes

### Change

I temporarily assigned each field to the document inside the validation
loop, before all fields had been checked.

### Result

A PATCH request supplied a valid title followed by an invalid numeric
content value.

The API saved the title and then returned 400 when it reached the invalid
content. The HTTP status matched the test expectation, but the document
had changed.

The runner compared the document before and after the request and detected
the change. The suite reported 17 passing cases and 1 failure, with exit
code 1.

### Correction

I removed the assignment inside the loop. The document is updated only
after all fields pass validation.

All 18 cases passed again.

## What these checks demonstrate

The suite detects both unexpected access and a rejected operation that
still changes application state.

These demonstrations cover specific behaviours in the demo API. Passing
them does not establish that every possible access-control flaw is absent.