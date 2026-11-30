# Issues Analysis

## Summary

| Type | Critical | High | Medium | Low | Total |
|---|---:|---:|---:|---:|---:|
| Product issues | 0 | 2 | 1 | 0 | 3 |
| Code issues | 0 | 2 | 1 | 0 | 3 |

## Product Issues

### [P1] HTML tags are displayed in problem statements

**Severity:** High
**Location:** `PolygonMigration/problems/views.py:32-99`; `PolygonMigration/problems/templates/problems/index.html:207-231`

**Priority rationale:** Staff need to read the statement before saving a problem. The issue affects every fetched statement that contains markup and makes the review step difficult.

**What I found:**

When a problem is fetched from Polygon, its statement contains HTML, but the page displays the HTML tags as plain text instead of showing the formatted content.

Because of this, images and mathematical expressions are also not displayed properly. Staff may find it difficult to read and review the problem before saving it.

**Suggested fix:**

Clean the HTML using an allow-list of tags before displaying it. Do not directly mark Polygon HTML as safe without checking it.

**Testing:**

I checked the parser output and the template code. The issue is present in the code. I have not tested the actual browser output.

### [P2] Old test files can be lost if a new upload fails

**Severity:** High
**Location:** `PolygonMigration/problems/polygon_api.py:648-683`

**Priority rationale:** This can remove the currently stored test set during a routine replacement. Azure operations cannot restore deleted blobs automatically.

**What I found:**

During migration, the application deletes the existing Azure test files before uploading the new ones.

If the new upload fails in between, the old files are already gone. The application tries to remove the partially uploaded files, but it cannot restore the previous files.

**Suggested fix:**

Upload the new files to a temporary location first. Once all uploads are successful, make them active. Another option is to keep a backup of the old files until the new upload is complete.

**Testing:**

The existing tests cover cleanup when an upload fails. However, there is no test to check whether the old files are preserved after a failed replacement.

### [P3] Error message does not clearly report Azure cleanup status

**Severity:** Medium
**Location:** `PolygonMigration/problems/views.py:581-601`

**Priority rationale:** A confusing error may leave staff unsure whether they need to inspect Azure, although it does not cause the migration failure itself.

**What I found:**

When a migration fails, the database changes are rolled back. However, Azure storage operations are handled separately.

The current error message mentions database rollback and reports cleanup failures, but when cleanup succeeds, it does not clearly tell the user that the Azure files were also cleaned up.

**Suggested fix:**

Update the error message to clearly mention whether Azure cleanup was successful or failed.

**Testing:**

I reviewed the error-handling code. I have not tested the message through an actual migration request.

## Code Issues

### [C1] Replacing Azure files is not a safe operation

**Severity:** High
**Location:** `PolygonMigration/problems/polygon_api.py:648-683`; `PolygonMigration/problems/views.py:235-260`

**Priority rationale:** A failed replacement can leave a problem without a complete test set, making this a significant data-integrity risk.

**What I found:**

The current storage logic deletes the existing files and then uploads the new ones. There is no step to make sure the new files are fully uploaded before replacing the old ones.

If an upload fails, the application removes the partially uploaded files, but the previous files are not available anymore.

This can leave a problem without a complete set of test files.

**Suggested fix:**

Add a way to upload files separately and replace the existing files only after all uploads are successful. Using separate versioned folders would also help.

**Testing:**

A test checks whether partially uploaded files are removed after an upload failure. There is no test for keeping the old files when the replacement fails.

### [C2] Removed test cases are not deleted during re-migration

**Severity:** High
**Location:** `PolygonMigration/problems/views.py:546-579`

**Priority rationale:** Stale test cases remain in the database after a re-migration, so stored data no longer matches Polygon.

**What I found:**

When a problem is migrated again, the application updates existing test cases and adds new ones.

However, it does not remove old test cases that are no longer present in Polygon.

For example, if a problem originally has 20 test cases and later has only 12, the application updates the first 12 but keeps the remaining 8 in the database.

This means the database contains test cases that are no longer part of the original problem.

**Suggested fix:**

Delete the old test cases and save the latest ones inside a database transaction. This will make sure the database matches the current test cases in Polygon.

**Testing:**

I checked the update and create logic and confirmed this issue. There is currently no test for migrating a problem after reducing its test-case count.

### [C3] Long test-case inputs and outputs are getting cut off

**Severity:** Medium
**Location:** `PolygonMigration/problems/views.py:549-560`

**Priority rationale:** Truncated values can make database test cases invalid, but the issue is limited to the database test-case migration path.

**What I found:**

Before saving test cases, the code removes trailing spaces and limits both input and output to 260 characters.

If a test case contains more than 260 characters, the remaining content is lost. The application does not show any warning about this.

**Suggested fix:**

Save the complete input and output without cutting off the text or removing whitespace. If there is a size limit, show a proper validation message instead of silently removing content.

**Testing:**

I checked the database save logic and confirmed the truncation. There is no test for long inputs, outputs, or trailing spaces.

## Test Results

I ran the following commands during the review:

- `python manage.py test problems.tests` — passed (2 tests).
- `python manage.py check` — passed with no issues.

The two tests cover cleanup after an upload failure and the case where cleanup also fails. I did not run tests against a live Polygon or Azure service.

I also updated the storage error-handling code to use the configured storage backend's cleanup method instead of calling `api.delete_azure_blob()`, which was not defined.

## Other Cases I Checked

1. **Problem with no sample test cases:** A problem with 15 regular test cases can still be saved. The regular cases can also be migrated separately without treating them as sample cases.
2. **Test cases reduced from 20 to 12:** The first 12 records are updated, but the remaining 8 are still present in the database. They need to be removed.
3. **Two problems with the same title:** The application handles this by adding the Polygon ID to the slug. If that slug already exists, it adds a number to make it unique.
4. **Test-case data changes during migration:** The database migration removes trailing whitespace, truncates inputs and outputs to 260 characters, and skips cases missing an input or output. The original Polygon test-case identifier and `manual` flag are not saved.

## Severity Guide

| Severity | Meaning |
|---|---|
| Critical | The application is broken or there is a serious risk of data loss. |
| High | An important feature is not working correctly or data may become incorrect. |
| Medium | There are issues that affect usability or leave some functionality incomplete. |
| Low | Minor issues that do not have a major impact. |
