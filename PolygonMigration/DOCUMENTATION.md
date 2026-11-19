# Functionality Documentation

## 1. Overview

This doc walks through how the main actions in the Problem Migrator app actually move through the system — browser, Django views, Postgres, Redis, Polygon, and Azure Blob Storage. I wrote it assuming a new engineer is reading this cold and needs to find the actual code, not just get a high-level gist.

Quick orientation before the flows: the login page lives at `/users/login/`. Once a staff user's logged in, the main page is just `/`, handled by `problems.views.index`. Every form on that main page — fetch, DB migrate, test case migrate, Azure migrate — posts back to that same `/` URL. The fetch form only sends the Polygon problem ID plus the CSRF token; there's no separate "this is a fetch" flag. The view just runs its normal fetch/parse logic whenever a problem ID comes in on a POST. The three migration forms are the ones that carry their own action field (`migrate_to_db`, `migrate_test_cases_to_db`, `migrate_to_azure`) to tell the view which extra thing to do on top of the fetch.

## 2. User Flows

### 2.1 User Login

1. **What the user does**: Opens `/users/login/`, types in their email and password, hits submit.
2. **What the frontend sends**: The form in `users/templates/users/login.html` POSTs `email`, `password`, and the CSRF token to the login route.
3. **What the backend does**: `users.views.login_view` picks this up and calls Django's `authenticate()`. Because of the custom `EmailBackend` in `users/backends.py`, this looks the user up by email instead of username, then checks the password hash. Even if the password's right, the view only lets the login go through if `user.is_staff` is true — otherwise it bounces them back with an error.
4. **External calls**: None. This is purely local auth.
5. **DB / session**: Reads the user row from Postgres through the auth backend. On success, Django's session middleware sets up the authenticated session as usual.
6. **What the user sees**: Success → redirected to the main problem page. Wrong credentials, or a non-staff account → an error message back on the login page, no redirect.

**Where to look in the code:**
- `users/urls.py` — the login route
- `users/views.py`, `login_view` — handles the POST and the staff check
- `users/backends.py`, `EmailBackend.authenticate()` — the email-based lookup
- `users/templates/users/login.html` — the actual form

### 2.2 Fetching a Problem from Polygon

1. **What the user does**: On the main page, types a Polygon problem ID into the fetch form and submits.
2. **What the frontend sends**: POST to `/` with `problem_id` and the CSRF token. Nothing else — no hidden action flag for this one.
3. **What the backend does**: `problems.views.index` handles it. First thing it does is check whether this `polygon_id` already has a row in Postgres (so it knows whether to show "already migrated" state). Then it calls into the Polygon API wrapper to grab the problem metadata, download and unzip the problem package, and pull the actual statement text out of `problem.html`. It also goes and gets the test case list and checker info, and all of that gets handed to `problems/templates/problems/index.html` to render. One thing worth knowing: test case data gets cached in Redis for 30 minutes, so a second fetch within that window skips hitting Polygon again for the test cases.
4. **Polygon calls made during a normal fetch**:
   - `problem.info` — basic metadata
   - `problem.packages` then `problem.package` — find and download the package
   - `problem.tests`, `problem.testInput`, `problem.testAnswer` — the test case list and each one's input/output
   - `problem.checker` — which checker this problem uses

   `problem.viewFile` is *not* part of this normal fetch path — that one only gets called later, during the Azure migration step, to grab custom checker source. If the problem already exists in the DB, the view also calls `problem.updateWorkingCopy`, `problem.solutions`, and `problem.viewSolution` to try to surface the main solution — it looks for a solution tagged `MA` first, and falls back to whatever solution comes first if there's no `MA` one. This same solution lookup happens again later if you migrate the problem, so yes, it can run twice in one session.
5. **DB / cache**: Reads the existing `Problem` row (and its tags) if there is one, just to know what to show. Doesn't write anything to the DB on a plain fetch — only Redis gets written to, with the 30-minute test case cache.
6. **What the user sees**: The statement, limits, checker info, and test case previews show up on the page. If there's a usable solution available, that shows too — though for a brand-new (not-yet-migrated) problem it might not show up at this stage.

**Where to look in the code:**
- `problems/views.py`, `index` — the fetch/display logic
- `problems/polygon_api.py` — `get_problem_info()`, `download_and_extract_package()`, `get_all_test_cases()`, `get_test_cases()`
- `problems/templates/problems/index.html` — renders all of this

### 2.3 Migrating the Problem to the Database

1. **What the user does**: After fetching, picks a difficulty, adds/selects tags, and clicks "Create/Update problem in Database."
2. **What the frontend sends**: POST to `/` with `problem_id`, the `migrate_to_db` flag, the chosen `difficulty`, the `tags` list, an optional `new_tag` string, and the CSRF token.
3. **What the backend does**: Same `index` view, different branch. It re-runs the fetch/parse step to get fresh data, then checks if a `Problem` row already exists for this `polygon_id` — if yes, updates it, if no, creates a new one. Tags get handled by clearing whatever's currently attached and re-adding whatever was just selected/typed (using `get_or_create` so a brand-new tag name just gets created on the spot). Sample test cases get saved separately here too, as `SampleTestCase` rows — that's a different table from the full test case descriptions, which only get written when you click the *other* migrate button (2.4). After saving, it goes and fetches solution info from Polygon again.
4. **Polygon calls**: Reuses whatever's needed to re-fetch/parse the problem (can pull test cases from Redis instead of hitting Polygon again), plus the same solution lookup described in 2.2.
5. **DB writes**: Creates or updates one `Problem` row, gets-or-creates `ProblemTag` rows and links them, and writes `SampleTestCase` rows for whichever test cases Polygon marks as samples.
6. **What the user sees**: A success message with the DB problem ID and a link to it, if everything went through. If difficulty wasn't picked, or something else failed, an error shows instead.

**Where to look in the code:**
- `problems/views.py` — the DB-migration branch inside `index()`
- `problems/models.py` — `Problem`, `ProblemTag`, `SampleTestCase`
- `problems/templates/problems/index.html` — the migrate button and result banners

### 2.4 Migrating Test Case Descriptions to the Database

1. **What the user does**: Clicks "Migrate Test Description to Database" — this button's disabled until the problem's already been created in the DB (step 2.3 has to happen first).
2. **What the frontend sends**: POST to `/` with `problem_id`, the `migrate_test_cases_to_db` flag, and the CSRF token.
3. **What the backend does**: Confirms the `Problem` row exists, then pulls test cases from Redis if they're cached, otherwise calls `PolygonAPI.get_all_test_cases()`. Each test case gets a few things done to it before it's saved: trailing whitespace is stripped off, `is_sample` defaults to `False` if missing, description defaults to an empty string if missing, anything with an empty input or output gets skipped outright, and input/output both get cut down to 260 characters. Each saved row gets a 1-based `order` value assigned as it's written.
4. **Polygon calls**: Only hits Polygon if the test case data isn't already sitting in Redis.
5. **DB writes**: Creates or updates `ProblemTestCase` rows — problem, input, output, is_sample, description, order. These are separate rows from the `SampleTestCase` ones written in 2.3.
6. **What the user sees**: "Test cases description migrated to database Successfully" as a success banner, or an error banner if it failed.

**Where to look in the code:**
- `problems/views.py` — the test-case DB migration branch and its processing loop
- `problems/polygon_api.py` — `get_test_cases_from_redis()`, `get_all_test_cases()`
- `problems/models.py` — `ProblemTestCase`
- `problems/templates/problems/index.html` — button and status messages

### 2.5 Uploading Test Cases to Azure Blob Storage

1. **What the user does**: Clicks "Migrate Test Cases to Azure." Same as 2.4, this is disabled until the problem exists in the DB.
2. **What the frontend sends**: POST to `/` with `problem_id`, the `migrate_to_azure` flag, and the CSRF token.
3. **What the backend does**: Checks the problem exists in the DB, then calls `get_storage_backend()` which currently always hands back an `AzureBlobManager` (that's the only provider wired up right now). From there, `PolygonAPI.migrate_test_cases_to_storage()` takes over: grabs test cases (Redis first, Polygon as fallback), **deletes everything already uploaded under this problem's folder**, then re-uploads the current set — only uploading a pair if both input and output are non-empty. If there's a custom checker, it fetches the source via `get_custom_checker_info()`/`fetch_custom_checker_file()`, tries compiling it with `compile_custom_checker()`, and uploads whatever came out of that (the compiled binary if it worked, the raw source if it didn't).
4. **External calls**: Polygon, if the test case/checker data isn't already cached. Azure Blob Storage for the actual uploads and the pre-upload delete.
5. **How files get named**: Everything lives under the Polygon problem ID, not the DB row ID — e.g. problem 69927 lands in `test_cases/69927/`. Each test case is two blobs:
   - Input → `test_cases/{polygon_problem_id}/{test_number:02d}`
   - Output → `test_cases/{polygon_problem_id}/{test_number:02d}.a`

   Test numbers are zero-padded to two digits, so the first pair is `01` / `01.a`. Content gets UTF-8 encoded and uploaded with overwrite on. The container itself has to already exist in Azure — this code won't create it for you.

   One honest caveat here: this is what the code says it does, I haven't personally re-run a fresh migration and gone and checked the blob names in Azure to confirm it matches byte-for-byte. An earlier version of this app apparently used the database row ID instead of the Polygon ID (there's an old upload sitting under `test_cases/2/` from that era), so if you're debugging naming weirdness, that's worth knowing.
6. **Config involved**: `STORAGE_PROVIDER`, `AZURE_STORAGE_CONNECTION_STRING`, `AZURE_STORAGE_CONTAINER` (falls back to `AZURE_CONTAINER_NAME` if that's not set). Don't put the actual connection string anywhere in docs or commits — it's a secret, pull it from env.
7. **What the user sees**: "Test cases migrated to Azure Blob Storage successfully," plus a note about the checker being compiled/uploaded if there was one. If the whole thing blows up, the user sees "Migration failed and all changes have been rolled back" — worth flagging that this message isn't fully accurate, since Azure writes aren't wrapped in anything transactional, only the Postgres side is (see `ISSUES.md` for more on this). Missing container config and missing connection string are both caught and shown as their own specific errors rather than falling into that generic rollback message.

**Where to look in the code:**
- `problems/views.py` — validates the problem and kicks off the storage migration
- `problems/polygon_api.py` — `migrate_test_cases_to_storage()`, `get_custom_checker_info()`, `fetch_custom_checker_file()`, `compile_custom_checker()`, `upload_custom_checker_to_storage()`
- `problems/storage/base.py` — the provider-neutral interface
- `problems/storage/factory.py` — picks which storage provider to use
- `problems/AzureTestcase.py` — `AzureBlobManager.upload_test_case()`, `delete_problem_files()`, `upload_file()`
- `problems/templates/problems/index.html` — the upload button and messages
- `PolygonMigration/settings.py` — storage-related settings

## 3. External Integrations

### 3.1 Polygon API

Base URL the app talks to: `https://polygon.codeforces.com/api/`

Methods actually used on the main page:

| Polygon method | What it's used for |
| --- | --- |
| `problem.info` | Problem metadata |
| `problem.packages` | List available packages |
| `problem.package` | Download the chosen package |
| `problem.tests` | Test case list/metadata |
| `problem.testInput` | One test's input |
| `problem.testAnswer` | That same test's expected output |
| `problem.checker` | Checker info |
| `problem.viewFile` | Fetches a file — used specifically for custom checker source, not in the regular fetch path |
| `problem.solutions` | List of available solutions |
| `problem.viewSolution` | Pulls the selected solution's content |
| `problem.updateWorkingCopy` | Refreshes the working copy for a problem that's already in the DB (only hit on that branch) |

There are a few more helper methods in the wrapper (`problem.statements`, `problem.script`, `problem.files`) that exist in the code but aren't actually part of this main flow — they're there if someone needs them later.

**How requests get signed**: all of this happens in `problems/polygon_api.py`. The request builder adds the API key and the current timestamp into the params, sorts them, URL-encodes them, then generates a random 6-character prefix and computes a SHA-512 hash over `random_prefix/method?sorted_encoded_params#secret`. The final `apiSig` sent with the request is just that random prefix stuck on the front of the hash. Everything goes out as a POST — `_make_request()` handles the normal JSON responses, and `_make_plain_request()` does the same signing but just hands back the raw text (used for things like test input/output where you don't want it parsed as JSON). Obviously, keep the actual key and secret in env vars — not writing them here.

### 3.2 Azure Blob Storage

The storage code is split so the rest of the app doesn't need to know it's talking to Azure specifically — `StorageBackend` (in `storage/base.py`) defines what any provider needs to support, and `get_storage_backend()` (in `storage/factory.py`) decides which one to actually instantiate. Right now Azure is the only one that's implemented. `AzureBlobManager` builds its client with `BlobServiceClient.from_connection_string()`.

Container name comes from `AZURE_STORAGE_CONTAINER`, falling back to `AZURE_CONTAINER_NAME` if that's unset — but either way, the container itself needs to already exist in Azure before you try migrating anything; this code doesn't create it. Connection string lives in env config, not in this doc.

File layout, one input/answer pair per test case:

```text
test_cases/
`-- <polygon_problem_id>/
    +-- 01
    +-- 01.a
    +-- 02
    +-- 02.a
    +-- ...
```

`.a` = the expected-answer file. Before uploading a fresh set, the app deletes everything already sitting under that problem's prefix first — so re-running this migration replaces the whole set, it doesn't merge with what's there. A pair only gets uploaded if both the input and the output are non-empty.

## 4. Database Models, Quick Reference

| Model | What it holds |
| --- | --- |
| `Problem` | The main problem record, tied to a Polygon ID |
| `ProblemTag` | Tags that can be attached to problems |
| `SampleTestCase` | Sample cases, written during the problem-metadata migration (2.3) |
| `ProblemTestCase` | The full test case set, written during the separate test-case migration (2.4) |

Redis is just a 30-minute cache sitting in front of the Polygon test case calls — nothing permanent lives there. Postgres is the actual source of truth for everything above.

## 5. Where Things Live (Cheat Sheet)

| File | What's in it |
| --- | --- |
| `users/urls.py` | Login route |
| `users/views.py` | Login view, staff-only check |
| `users/backends.py` | Email-based auth backend |
| `users/templates/users/login.html` | Login form |
| `problems/views.py` | The main page view and all three migration branches |
| `problems/polygon_api.py` | Everything Polygon-related — requests, package handling, test case fetching, storage migration |
| `problems/models.py` | Problem / tag / sample test case / full test case models |
| `problems/storage/base.py` | The storage interface |
| `problems/storage/factory.py` | Picks the configured storage provider |
| `problems/AzureTestcase.py` | The actual Azure adapter |
| `PolygonMigration/settings.py` | App + storage config |
| `problems/templates/problems/index.html` | The main page and its buttons |
