# Issues Analysis

## Summary

| Type | Critical | High | Medium | Low | Total |
|---|---:|---:|---:|---:|---:|
| Product Issues | 0 | 2 | 1 | 0 | 3 |
| Code Issues | 1 | 2 | 0 | 0 | 3 |

---

## Product Issues

### [P1] Problem statements are displayed as HTML instead of formatted content

**Severity:** High

**Location:** `problems/templates/problems/index.html` and `problems/views.py`

**Description:**

When a problem is fetched from Polygon, its statement contains HTML elements such as paragraphs, images and mathematical expressions. The application extracts this content correctly, but when displaying it in the template, Django escapes the HTML instead of rendering it.

As a result, the page displays HTML tags as text rather than showing the actual problem statement.

**Impact:**
- Users cannot properly read the problem statement before migrating it.
- Images and mathematical expressions are not displayed.
- The problem review process becomes difficult.

**Suggested Fix:**

Render the problem statement as HTML after sanitizing the content. A library such as Bleach can be used to remove potentially unsafe elements before displaying it.

### [P2] Migration buttons do not ask for confirmation before overwriting data

**Severity:** High

**Location:** `problems/templates/problems/index.html` and the Azure storage migration logic

**Description:**

The DB migration, test case migration and Azure migration buttons execute directly when clicked. There is no confirmation step before starting these operations.

This is particularly important for Azure migration because the existing files for a problem are deleted before the new files are uploaded. If a user clicks the button again, the previously uploaded files are removed and replaced.

**Impact:**
- Users can accidentally overwrite existing migrated data.
- Existing Azure files can be deleted without warning.
- There is no opportunity to cancel the operation before it starts.

**Suggested Fix:**

Add a confirmation dialog before starting migration. For Azure migration, the message should clearly mention that existing files will be deleted and replaced.

### [P3] Migration failure message does not reflect what happens to Azure files

**Severity:** Medium

**Location:** `problems/views.py`

**Description:**

The application displays a message saying that all changes have been rolled back whenever migration fails.

However, the database transaction only handles database changes. It does not automatically undo operations performed on Azure Storage or Redis.

For example, if files are uploaded to Azure successfully and a later operation fails, the database changes may be rolled back while the uploaded files remain in storage. The current error handling also has a problem with the Azure cleanup method, which is discussed in C1.

**Impact:**
- Users may assume that all changes were undone when some files are still present in Azure.
- Database and storage contents can become inconsistent.
- It becomes difficult to identify which parts of the migration actually succeeded.

**Suggested Fix:**

Handle Azure cleanup separately when a migration fails. If cleanup cannot be completed, display a message explaining that the database changes were rolled back but the storage files may need to be checked.

---

## Code Issues

### [C1] Azure cleanup calls a method that is not defined

**Severity:** Critical

**Location:** `problems/views.py` and `problems/polygon_api.py`

**Description:**

While checking the exception handling in the migration process, I found that the code calls `api.delete_azure_blob()` to remove uploaded files if something goes wrong.

However, this method is not defined in the `PolygonAPI` class. The existing file deletion functionality is implemented through `delete_problem_files()` in the storage backend.

Because of this, if an Azure upload succeeds and a later operation fails, the cleanup code will raise an `AttributeError` instead of handling the original exception.

**Impact:**
- The request can fail with a server error.
- The original migration error may be hidden by the cleanup error.
- Uploaded Azure files may remain even though the database transaction is rolled back.

**Suggested Fix:**

Use the existing storage backend method to delete the uploaded files. The cleanup operation should also have its own exception handling so that a cleanup failure does not hide the original migration error.

### [C2] The index view handles too many operations in one place

**Severity:** High

**Location:** `problems/views.py` and `problems/polygon_api.py`

**Description:**

The `index()` view handles several different operations, including fetching problems from Polygon, migrating problem details, saving test cases and uploading files to Azure.

There is also repeated logic for retrieving test cases from Redis and falling back to Polygon when the cache is unavailable. The logic used to identify the main solution is repeated in multiple places as well.

Keeping all these operations inside one view makes the code difficult to follow and maintain.

**Impact:**
- Changes to shared logic may need to be made in multiple places.
- Debugging migration failures becomes more difficult.
- Testing individual operations separately is difficult.
- Adding new migration features could make the view harder to maintain.

**Suggested Fix:**

Move the different migration operations into separate functions or a service module. Common logic for retrieving test cases and selecting the main solution can also be shared instead of repeating it.

### [C3] Old test cases are not removed when migrating an updated problem

**Severity:** High

**Location:** `problems/views.py`

**Description:**

When test cases are migrated, the application checks existing database records by their order and updates them with the newly fetched data. If there are more new test cases than existing records, additional records are created.

However, there is no logic to remove existing records that are no longer present in Polygon.

For example, if a problem originally has 20 test cases and the setter removes 8 of them, migrating the problem again updates the first 12 records but leaves the remaining 8 unchanged.

**Impact:**
- Old test cases remain in the database.
- The database contains more test cases than the current Polygon problem.
- Stale test cases may cause incorrect results wherever these records are used.

**Suggested Fix:**

Before saving the updated test cases, remove the existing records for that problem and save the current set within a database transaction. Alternatively, match records using Polygon's original test case identifiers.

---

## Edge Case Analysis

### Q1

**A Polygon problem has 0 sample test cases but 15 regular test cases. What happens when you migrate this problem?**

The problem itself can be migrated successfully. The application calculates the total test case count from all 15 test cases, so the problem's test case count will be 15.

For sample test cases, the application filters the list using the `is_sample` flag. Since none of the 15 test cases are marked as samples, no `SampleTestCase` records are created.

When using the separate test case migration option, all 15 regular test cases can still be saved as `ProblemTestCase` records with `is_sample=False`.

So the migration does not fail. The database will contain 15 regular test cases and no sample test cases.

### Q2

**A problem is migrated with 20 test cases. Later, the problem setter removes 8 test cases on Polygon (now 12 remain). The problem is re-migrated. What happens?**

During the second migration, the application fetches the 12 available test cases and checks the existing database records in order.

The first 12 records are updated with the latest test case data. However, the application does not delete the remaining 8 records.

As a result, the database still contains 20 test cases even though Polygon now has only 12.

The extra 8 records contain outdated data from the previous migration. This can cause problems if other parts of the application use these records for test execution or grading.

### Q3

**Two different Polygon problems have the exact same title: "Two Sum". You migrate the first one successfully. Then you try to migrate the second one. What happens?**

The application allows two problems to have the same title because the title field is not unique. However, the slug and Polygon ID are unique.

When the first problem is migrated, its slug will be `two-sum`.

When the second problem is migrated, the application checks whether that slug already exists. Since it is already being used, it generates another slug using the Polygon ID.

For example, the second problem could get a slug such as `two-sum-54321`.

Both problems can be saved successfully with the same title but different Polygon IDs and slugs.

### Q4

**When test cases are saved to the database via "Migrate Test Cases to DB", some data is intentionally discarded. What data is lost? Why might this cause problems?**

While checking the test case migration logic, I found a few places where the original data is modified or skipped before saving it.

- **Input and output length:** Both are limited to 260 characters. Anything beyond that is removed, which can result in incomplete test cases.
- **Empty values:** Test cases with an empty input or output are skipped instead of being saved.
- **Trailing whitespace:** The application uses `rstrip()` before saving, so trailing spaces and newline characters are removed.
- **Original test case index:** The original Polygon test case index is not stored. The application generates its own order value for the saved records.
- **Manual flag:** The `manual` flag received from Polygon is not saved in the database.

The main concern is the 260-character limit because larger test cases can be cut off without any warning. This can make the saved test data different from what is available in Polygon.

Also, without the original test case index, it becomes harder to identify which Polygon test case a particular database record came from. Losing the `manual` flag also means that information about the original test case is unavailable after migration.

---

## Severity Guidelines

| Severity | Definition | Examples |
|---|---|---|
| **Critical** | System broken, security vulnerability, data loss | SQL injection, authentication bypass, data corruption |
| **High** | Major functionality broken, significant data integrity risk | Feature doesn't work, orphaned records, race conditions |
| **Medium** | Feature partially broken, poor UX, code maintainability | Missing validation, confusing errors, code duplication |
| **Low** | Minor issues, cosmetic, best practice violations | Unused imports, inconsistent formatting, missing logs |
