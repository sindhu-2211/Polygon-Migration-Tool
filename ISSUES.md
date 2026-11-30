# Issues and test notes

This list focuses on problems that can break the migration or change its data. Priorities reflect impact and likelihood: P1/C1 should be addressed first.

## Summary

| Type | Critical | High | Medium | Low | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Product issues | 0 | 2 | 1 | 0 | 3 |
| Code issues | 0 | 2 | 1 | 0 | 3 |

## Product issues

### [P1] Problem statements show HTML tags

**Severity:** High

**Location:** `PolygonMigration/problems/views.py:32-99`; `PolygonMigration/problems/templates/problems/index.html:207-231`

**Priority rationale:** Staff need to read the statement before saving a problem. The current rendering affects every fetched statement that contains markup, so it blocks a normal review step.

The parser extracts statement sections as HTML. The template outputs those values with `linebreaksbr`, so Django escapes the markup and displays tags as text. Images and formatted math are not rendered.

**Suggested fix:** Sanitize the HTML with an allow-list before rendering it. Do not mark Polygon-provided HTML as safe without sanitizing it.

**Tested:** Confirmed by tracing the parser output to the template. No browser rendering test is present.

### [P2] A failed Azure replacement can remove the previous test files

**Severity:** High

**Location:** `PolygonMigration/problems/polygon_api.py:648-683`

**Priority rationale:** This risks losing the currently stored test set on an ordinary upload failure. There is no Azure transaction that can restore deleted blobs.

The migration deletes the old blobs before it uploads the new files. If an upload then fails, cleanup can remove the partial replacement, but it cannot bring back the deleted files.

**Suggested fix:** Upload under a temporary/versioned prefix and switch to it only after the whole set is ready, or retain a backup until the replacement succeeds.

**Tested:** The partial-upload cleanup path is covered by `StorageMigrationTests`. Recovery of the old set is not implemented or tested.

### [P3] The error message can hide whether Azure cleanup worked

**Severity:** Medium

**Location:** `PolygonMigration/problems/views.py:581-601`

**Priority rationale:** This does not cause the original failure, but an unclear message makes it harder for staff to tell whether they need to inspect Azure.

The app rolls back database changes after an exception. Azure writes are separate, so the rollback alone does not say whether storage was changed. The error now says that the database was rolled back and reports a cleanup failure when one occurs, but it does not explicitly confirm successful cleanup.

**Suggested fix:** Include the cleanup result in the migration response, including when cleanup succeeds.

**Tested:** Error handling was reviewed in code. No request-level test checks the displayed message.

## Code issues

### [C1] Storage replacement is not atomic

**Severity:** High

**Location:** `PolygonMigration/problems/polygon_api.py:648-683`; `PolygonMigration/problems/views.py:235-260`

**Priority rationale:** A failure between deleting the old set and completing the new upload can leave no complete test set. This affects the integrity of migrated data.

The storage adapter can delete blobs and upload files, but it has no operation to stage and promote a replacement. The migration therefore deletes the active prefix before all uploads have succeeded. This branch cleans partial new files after an error, but cannot restore the old files.

**Suggested fix:** Add a staged replacement operation to the storage interface and adapter, or use versioned prefixes and update consumers only after a complete upload.

**Tested:** A regression test checks cleanup after an upload error. The old-file preservation behavior is not tested because it is not implemented.

### [C2] Re-migrating test cases leaves removed cases in the database

**Severity:** High

**Location:** `PolygonMigration/problems/views.py:546-579`

**Priority rationale:** The database can report and serve cases that no longer exist in Polygon. This is a persistent data-integrity issue after a problem is updated.

The migration updates existing rows by position and creates rows for new cases. It does not delete extra rows when the new Polygon list is shorter than the saved list.

**Suggested fix:** Replace the rows for the problem inside a database transaction, or delete rows whose original Polygon test-case identifiers are no longer present.

**Tested:** Verified by tracing the update/create loop; no regression test currently covers shrinking a test-case list.

### [C3] Test-case inputs and outputs are silently shortened

**Severity:** Medium

**Location:** `PolygonMigration/problems/views.py:549-560`

**Priority rationale:** The migration can save invalid test data, but the limit only affects the database test-case path and does not prevent Azure uploads.

Before saving a test case, the migration strips trailing whitespace and slices both input and output to 260 characters. Longer values are saved incomplete without a warning.

**Suggested fix:** Store the full text in the `TextField` fields and preserve whitespace. If a size limit is required, validate it and report the skipped or shortened case.

**Tested:** Confirmed by inspecting the save path. No regression test checks long values or trailing whitespace.

## Test run for this review

- `python manage.py test problems.tests`: passed (2 tests). Covers cleanup after an upload failure and reporting when cleanup also fails.
- `python manage.py check`: passed with no issues.
- The project has no live Polygon or Azure integration tests. No external service calls were made for this review.

The storage error path in this branch also replaces the call to the undefined `api.delete_azure_blob()` with the configured storage backend's cleanup method.

## Edge cases checked

1. **No samples, 15 regular cases:** The problem metadata can be saved without sample rows. The separate test-case migration can save the regular cases as non-samples.
2. **20 cases become 12 in Polygon:** The first 12 database rows are updated, but the remaining 8 are not deleted. The database still has stale cases.
3. **Two problems share a title:** The title is not unique. The slug helper appends the Polygon ID, and adds a numeric suffix if that slug is also taken.
4. **What test-case data is changed or lost:** Database migration strips trailing whitespace, truncates input/output at 260 characters, skips cases missing an input or output, and does not save Polygon's original test-case identifier or `manual` flag.

## Severity guide

| Severity | Meaning |
| --- | --- |
| Critical | The system is broken, vulnerable, or at immediate risk of data loss |
| High | A major feature fails or data can become incorrect |
| Medium | A feature is confusing or incomplete, or code is hard to maintain |
| Low | A minor usability or maintenance issue |
