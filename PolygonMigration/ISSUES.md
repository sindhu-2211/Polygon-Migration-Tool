# Issues Analysis

## Summary

| Type | Critical | High | Medium | Low | Total |
|------|----------|------|--------|-----|-------|
| Product Issues | 0 | 2 | 1 | 0 | 3 |
| Code Issues | 1 | 2 | 0 | 0 | 3 |

---

## Product Issues

### [P1] Problem statements render as raw, escaped HTML instead of actual formatted text

**Severity**: High

**Location**: `problems/templates/problems/index.html` lines 203-231 (where the statement/input/output/notes get printed); the data itself comes from `parse_problem_html()` in `problems/views.py` lines 32-99

**Description**:
When the app pulls a problem.html from Polygon, `parse_problem_html()` grabs the inner HTML of the legend, input-specification, output-specification and note divs — so what you get back is a chunk of real HTML (`<p>`, `<img>`, math markup, the works). The template then prints that chunk through `{{ fetched_problem.problem_statement|linebreaksbr }}`, and `linebreaksbr` doesn't turn off Django's autoescaping. Nothing in these lines is marked `|safe`. So every tag just gets escaped and dumped on the page as literal text like `&lt;p&gt;`. Images don't show up at all.

**Impact**:
- The whole point of this screen is to let someone look at the problem before migrating it, and right now that review step is basically broken — you can't actually read the formatted statement.
- This isn't some rare case either, it happens on literally every fetch.
- Anything with an image or a formula in the statement is unreadable on this page.

**Suggested Fix**:
Mark these fields `safe` (or do it in the view with `mark_safe`) since this HTML is coming from Polygon's problem package, not a random user typing into a box. I'd still run it through something like `bleach` first just to be safe, since it's still third-party content even if it's "trusted."

---

### [P2] You can delete and overwrite a problem's data with a single click, no confirmation

**Severity**: High

**Location**: `problems/templates/problems/index.html` lines 237-254 and 310-314 (the three migration buttons); `problems/polygon_api.py` lines 646-648 and `AzureTestcase.py` lines 64-85 for the actual delete

**Description**:
None of the three migration buttons — DB migrate, test case migrate, Azure migrate — ask "are you sure?" before doing anything. They're just forms that POST straight away. The Azure one is the scary one: `migrate_test_cases_to_storage()` calls `delete_problem_files()` first, which wipes every blob already sitting under that problem's folder, and only then uploads the new set. So if you already migrated a problem and you click that button again by accident, whatever was in Azure before is just gone.

**Impact**:
- One misclick and you've nuked previously migrated test case files with zero way to get them back.
- There's also nothing in the UI that tells you "hey, this problem is already migrated, clicking this will overwrite it" — a first-time migrate and a re-migrate look exactly the same button.

**Suggested Fix**:
Throw a confirm() or a proper modal in front of all three buttons, and for the Azure one specifically, say out loud what's about to get deleted.

---

### [P3] The "everything was rolled back" message isn't actually true

**Severity**: Medium

**Location**: `problems/views.py` lines 583-590

**Description**:
Whenever something throws inside the big try block, the user just sees "Migration failed and all changes have been rolled back." But `transaction.atomic()` only covers the Postgres side. If the Azure upload already went through and something after it fails, those blobs are staying uploaded — nobody's rolling that back. There's literally a comment in the code admitting this isn't handled (`# Compensate: attempt to delete any uploaded blobs if possible (pseudo-code, implement as needed)`), and the one line that tries to actually compensate for it calls a method that doesn't even exist (see C1 below).

**Impact**:
- People trust that "rolled back" message and move on, not realizing Azure (and possibly Redis) might be out of sync with what's in Postgres now.
- This kind of silent drift is hard to catch later because the app told you everything was fine.

**Suggested Fix**:
Either be honest in the message ("database changes were undone, but you should double check Azure") or actually build the Azure cleanup and test that it works before claiming rollback happened.

---

## Code Issues

### [C1] The rollback code calls a method that doesn't exist, so it crashes instead of recovering

**Severity**: Critical

**Location**: `problems/views.py` line 588 — `api.delete_azure_blob(azure_blob_problem_id)`. Go look for `delete_azure_blob` anywhere in `problems/polygon_api.py` and you won't find it.

**Description**:
This is the one that surprised me most. The except block tries to clean up Azure by calling `api.delete_azure_blob(...)`, but `PolygonAPI` never defines that method anywhere. The actual delete logic lives on the storage backend as `delete_problem_files()`, a completely different name on a different object. So if Azure migration succeeds and then anything afterward in the same request fails, this line throws a plain `AttributeError` — inside the except block that was supposed to be handling the first error.

**Impact**:
- That AttributeError isn't caught by anything, so it just blows up the whole request — the nice "migration failed" message the code just built on the line above never even reaches the user, they just get a server error.
- It also buries the original exception in the logs under this new one, so whoever's debugging this has to dig to find out what actually went wrong first.
- Basically the one safety net this code has for a half-finished migration doesn't work.

**Suggested Fix**:
Swap that line for an actual call to the storage backend, `storage_backend.delete_problem_files(container_name, azure_blob_problem_id)`, and wrap it in its own try/except so a cleanup failure can't mask the real error.

---

### [C2] `index()` is doing way too much — one view, five jobs, and copy-pasted logic everywhere

**Severity**: High

**Location**: `problems/views.py`, the whole `index()` function (lines 102-599); same "check Redis, fall back to Polygon" block repeated at lines 276-288, 455-462, 534-541, and again inside `migrate_test_cases_to_storage` in `polygon_api.py`; the "find the MA-tagged solution, else first one" block copied at lines 169-197 and again at 499-525

**Description**:
This single function handles the page render, fetching from Polygon, DB migration, test case migration, and Azure migration, all inside one giant try/with block that's close to 500 lines long. On top of that, a couple of chunks of logic got copy-pasted instead of pulled into a shared function — the Redis-fallback pattern shows up four separate times, and the "pick the main solution" logic is duplicated word for word.

**Impact**:
- If you need to change how the Redis cache works, or how the main solution gets picked, you have to remember to change it in every copy, and it's really easy to miss one.
- New engineer coming into this file is going to have a rough time figuring out what a given POST request actually does, since it's all branching off a handful of hidden boolean flags.
- Can't really unit test any of this logic in isolation — it's all tangled up with the HTTP request/response. (Not surprising that `problems/tests.py` is still just the empty stub Django generates.)

**Suggested Fix**:
Pull the migration logic out into its own module, one function per action (fetch, migrate-to-db, migrate-test-cases, migrate-to-storage), plus one shared helper for "get test cases, Redis first." Let `index()` just parse the POST and call the right function.

---

### [C3] Re-migrating test cases never deletes the old ones, it just updates by position

**Severity**: High

**Location**: `problems/views.py` lines 546-579 for `ProblemTestCase`, and the same pattern again at lines 468-493 for `SampleTestCase`

**Description**:
Both of these loops grab the existing rows ordered by `order`, then walk through the fresh test cases from Polygon one by one: if there's an existing row at that position, update it, otherwise create a new one. What's missing is any step that deletes rows past the end of the new list. So if Polygon now has fewer test cases than last time, nothing removes the leftover ones.

**Impact**:
- This is exactly what happens in the Q2 edge case below — migrate 20, Polygon drops to 12, re-migrate, and you end up with 20 rows in the DB, 8 of which are stale leftovers from before.
- Those 8 stale rows don't look any different from the real ones anywhere they show up (admin, counts, grading) — there's nothing flagging them as outdated.

**Suggested Fix**:
Before or while writing the new set, delete anything tied to this problem past the new count (or better, key the match off Polygon's own test index instead of row position, so it's not relying on ordering lining up at all).

---

## Edge Case Analysis

### Q1 — A Polygon problem has 0 sample test cases and 15 regular test cases. What happens when you migrate it?

I checked this by reading through the code rather than running it live, so take this as "what the code does," not a confirmed test run.

Migrating the problem record itself works fine — `test_case_count` just gets set to 15 (`views.py` line 338, counts all tests, sample or not), nothing checks whether any of them are samples. On the sample side though, `sample_tests = [test for test in test_cases if test.get('is_sample', False)]` (line 469) comes back empty, so the loop that writes `SampleTestCase` rows simply never runs — zero iterations, nothing created, nothing touched. Nothing crashes, nothing blocks the migration.

Separately, clicking "Migrate Test Description to Database" saves all 15 as `ProblemTestCase` with `is_sample=False`, since that part doesn't care about samples at all.

So end result: no error, 15 regular test cases land in the DB, zero sample test cases, and the migration doesn't try to "promote" any of the regular ones into samples to compensate. The only slightly odd part is that the sample section of the problem page/admin will just be empty, which could look like something went wrong to someone who doesn't already know this problem has no samples.

### Q2 — A problem is migrated with 20 test cases, the setter removes 8 on Polygon (12 remain), and it's migrated again. What happens?

This is the bug described in C3 above, so I'll keep this short and point back there for the "why."

Second migration fetches 12 test cases from Polygon. The code grabs the 20 existing `ProblemTestCase` rows and loops over the 12 new ones — since 12 is less than 20, every one of those 12 iterations finds an existing row to update, so rows 1 through 12 get overwritten with current data. Rows 13 through 20 (the ones that used to represent the 8 cases Polygon no longer has) never get touched by this loop at all — not updated, not deleted.

So you end up with 20 rows total in the database after the "successful" re-migration, and the success message doesn't mention any of this. 12 are correct, 8 are stale leftovers from before the problem setter removed them.

### Q3 — Two different Polygon problems both titled "Two Sum." Migrate the first, then the second. What happens?

Read through `get_available_problem_slug()` in `views.py` (lines 19-30) for this one.

`Problem.title` isn't a unique field — only `polygon_id` and `slug` are. So there's nothing stopping two rows with the same title from existing. First migration: `slugify("Two Sum")` gives `two-sum`, nothing's using that slug yet, so it goes through as-is. Second migration, same title, same starting slug `two-sum` — but now `get_available_problem_slug` checks `Problem.objects.all().filter(slug="two-sum").exists()`, finds it's taken, and falls back to `two-sum-{slugify(str(polygon_id))}`. Since the two problems have different Polygon IDs, that fallback slug is basically guaranteed to be free, so it's accepted right away.

Net result: no error, both problems get created as separate rows — same title "Two Sum," different `polygon_id`, and different slugs (`two-sum` and something like `two-sum-54321`). There's no page in this app that lists problems by title, so in practice the only place you'd even notice the duplicate titles is the Django admin list, where you'd have to glance at the polygon_id/slug column to tell them apart.

### Q4 — When you click "Migrate Test Cases to DB," what data gets intentionally thrown away, and why could that cause problems?

More than I expected, honestly. Walking through `views.py` lines 548-579:

- **Anything longer than 260 characters gets cut off.** `truncated_input = input_data[:260]` and the same for output — no warning, no log line saying "hey, this got truncated," just silently cut. For competitive programming test cases with big inputs this is the one that actually worries me, because it can corrupt a perfectly valid test case without leaving any trace.
- **Test cases with an empty input or empty output are skipped completely.** Not saved as blank, just not saved at all — `if input_data and output_data:` gates the whole thing.
- **Trailing whitespace gets stripped** off both input and output via `.rstrip()` before saving, which could matter for problems where trailing newlines in the expected output are actually part of the answer.
- **The original Polygon test index is gone.** What gets saved is a locally-generated `order` counter (1, 2, 3…) that only increments for cases that weren't skipped — so after even one skip, there's no way to tell which saved row corresponds to which Polygon test number anymore.
- **The `manual` flag never makes it into the database**, even though Polygon sends it along (`polygon_api.py` line 375) — it's read but just never saved anywhere.

The truncation is the one I'd call out as actually dangerous, since it can silently produce a wrong/incomplete test case that still "looks" fine — no error anywhere tells you it happened. The missing index makes it worse, because once you notice something's off, there's no clean way to trace a bad row back to the exact Polygon test it came from.

---

## Severity Guidelines

| Severity | Definition | Examples |
|----------|------------|----------|
| **Critical** | System broken, security vulnerability, data loss | SQL injection, authentication bypass, data corruption |
| **High** | Major functionality broken, significant data integrity risk | Feature doesn't work, orphaned records, race conditions |
| **Medium** | Feature partially broken, poor UX, code maintainability | Missing validation, confusing errors, code duplication |
| **Low** | Minor issues, cosmetic, best practice violations | Unused imports, inconsistent formatting, missing logs |

---

## Notes

A few other things I ran into while going through this that didn't quite make the top 3 cut but are worth flagging:

- There's no test coverage at all — `problems/tests.py` and `users/tests.py` are both still the default Django stub (`# Create your tests here.`). Honestly a single test around the exception path in `index()` would've caught the `delete_azure_blob` bug in C1 right away.
- In `index.html` lines 365-366, the tag lists get dumped into a `<script>` block with `{{ all_tags_json|safe }}`. Since tag names are free text (the "new tag" field only gets `.strip()`'d, nothing else), and `json.dumps()` doesn't escape `</script>`, a tag name containing something like `</script><script>...` could theoretically break out of that block. Pretty low-likelihood since you'd need someone to actually create a malicious tag name, but worth hardening with `json_script` or at least escaping `<`.
- All of the Azure/Redis/Polygon network calls happen inside the `transaction.atomic()` block in `index()`. That means a DB transaction stays open for the whole time Polygon is being hit, Azure is uploading, and the custom checker is compiling via `subprocess`. Under any real load that's a lot of time holding a DB connection open for stuff that has nothing to do with the database.
