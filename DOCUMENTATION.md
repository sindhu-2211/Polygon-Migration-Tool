# Functionality Documentation

## 1. Overview

The Problem Migrator app fetches programming problems from Polygon. Staff can review a problem, save its details and sample cases in the database, save the full test-case list separately, or upload test cases to Azure Blob Storage.

The login page is `/users/login/`. After a staff user signs in, the main page is `/`, handled by `problems.views.index`. The fetch form and all three migration forms submit to that same page. A normal fetch sends the problem ID and CSRF token. The migration forms also send an action field: `migrate_to_db`, `migrate_test_cases_to_db`, or `migrate_to_azure`.

## 2. User Flows

### 2.1 Sign in

1. Open `/users/login/` and enter an email address and password.
2. The form in `PolygonMigration/users/templates/users/login.html` sends those values and the CSRF token to the login view.
3. `users.views.login_view` calls Django's `authenticate()`. The custom `EmailBackend` looks up the user by email and checks the password.
4. The view allows sign-in only for staff users. On success, Django starts a session and redirects to the main page. Invalid credentials or a non-staff account returns the user to the login page with an error.

This flow uses the app's database and Django sessions. It does not call Polygon or Azure.

**Code:** `PolygonMigration/users/urls.py`, `PolygonMigration/users/views.py`, `PolygonMigration/users/backends.py`, and `PolygonMigration/users/templates/users/login.html`.

### 2.2 Fetch a problem from Polygon

1. Enter a Polygon problem ID and submit the fetch form.
2. `problems.views.index` checks whether a `Problem` row already exists for that Polygon ID.
3. The app asks Polygon for problem information, downloads the latest standard package, unzips it, and reads `problem.html`. It parses the statement, input and output sections, and notes. It also gets the test cases and checker details.
4. Test cases are cached in Redis for 30 minutes. If a valid cached list exists, the app reuses it; otherwise it fetches the cases from Polygon and caches them.
5. If the problem is already in the database, the app also refreshes its working copy, lists its solutions, and fetches the solution tagged `MA`. If there is no `MA` solution, it uses the first available solution.
6. The page shows the fetched problem details and test-case previews. A plain fetch does not save a `Problem` or test-case row to the database; it may write the test-case cache to Redis.

Polygon methods used for a normal fetch:

| Method | Purpose |
| --- | --- |
| `problem.info` | Get problem details |
| `problem.packages` | List available packages |
| `problem.package` | Download the selected package |
| `problem.tests` | List test cases |
| `problem.testInput` | Get one test's input |
| `problem.testAnswer` | Get that test's expected output |
| `problem.checker` | Get the checker details |

`problem.viewFile` is used later to fetch custom checker source; it is not part of an ordinary fetch. For problems already in the database, the solution lookup also uses `problem.updateWorkingCopy`, `problem.solutions`, and `problem.viewSolution`. The solution lookup may run again during database migration.

**Code:** `PolygonMigration/problems/views.py`, `PolygonMigration/problems/polygon_api.py`, and `PolygonMigration/problems/templates/problems/index.html`.

### 2.3 Save problem details to the database

1. After fetching a problem, choose its difficulty, select tags or enter a new tag, and submit the database migration form.
2. The form sends the problem ID, the `migrate_to_db` action, difficulty, selected tags, an optional `new_tag`, and the CSRF token.
3. The view fetches the problem data again. It creates a `Problem` row if one does not exist, or updates the existing row. It replaces the problem's selected tags and creates any new tag names as needed.
4. Sample cases are stored as `SampleTestCase` rows. The full test-case set is handled separately in the next flow.
5. The view fetches the solution information again and shows either a success message with the problem's database ID or an error.

**Code:** The database branch in `PolygonMigration/problems/views.py`, the models in `PolygonMigration/problems/models.py`, and the migration form in `PolygonMigration/problems/templates/problems/index.html`.

### 2.4 Save test cases to the database

1. Click **Migrate Test Description to Database**. The problem must already exist in the database.
2. The form sends the problem ID, the `migrate_test_cases_to_db` action, and the CSRF token.
3. The view gets the test cases from Redis, or fetches them from Polygon if the cache is empty.
4. Before saving, it removes trailing whitespace, defaults `is_sample` to `False` and a missing description to an empty string, skips cases with an empty input or output, and truncates each input and output to 260 characters.
5. It updates existing `ProblemTestCase` rows or creates new ones and assigns an order starting at 1. It does not delete extra rows if Polygon now has fewer test cases than before.
6. The page shows a success or error message.

These are separate rows from the sample cases saved during problem migration.

**Code:** The test-case migration branch in `PolygonMigration/problems/views.py`, the cache and Polygon helpers in `PolygonMigration/problems/polygon_api.py`, and `ProblemTestCase` in `PolygonMigration/problems/models.py`.

### 2.5 Upload test cases to Azure Blob Storage

1. Click **Migrate Test Cases to Azure**. The problem must already exist in the database.
2. The view checks the storage configuration and calls `get_storage_backend()`. `STORAGE_PROVIDER` selects the backend; Azure is the only provider currently implemented.
3. The storage migration reads test cases from Redis or fetches them from Polygon. It deletes the existing blobs under the problem's storage path, then uploads each case that has both input and output.
4. If the problem has a custom checker, the app fetches its source, tries to compile it, and uploads the compiled file. If compilation fails, it uploads the source instead.
5. The page shows a success or error message. The database transaction does not include Azure operations. If an upload fails, the app attempts to remove the partial set and reports a cleanup failure if that removal also fails. Because the old blobs are deleted before uploading, a failed replacement cannot restore the old set.

Blob names use the Polygon problem ID, not the database row ID. For problem `69927`, the first test's blobs are:

```text
test_cases/69927/01
test_cases/69927/01.a
```

The `.a` file contains the expected answer. Test numbers are padded to two digits. The Azure container must already exist; the app does not create it.

**Code:** `PolygonMigration/problems/views.py`, `PolygonMigration/problems/polygon_api.py`, `PolygonMigration/problems/storage/base.py`, `PolygonMigration/problems/storage/factory.py`, and `PolygonMigration/problems/AzureTestcase.py`.

## 3. External Integrations

### 3.1 Polygon API

The app sends requests to `https://polygon.codeforces.com/api/`. Request signing is implemented in `PolygonMigration/problems/polygon_api.py`. The request builder adds the API key and current time, sorts and URL-encodes the parameters, creates a random six-character prefix, and computes a SHA-512 signature using the method, parameters, and API secret. Requests are sent as POSTs. `_make_request()` handles JSON responses, while `_make_plain_request()` returns plain text for methods such as test input and answer retrieval.

Keep the Polygon API key and secret in environment configuration. Do not put credentials in this document or in source control.

### 3.2 Azure Blob Storage

`StorageBackend` in `PolygonMigration/problems/storage/base.py` defines the operations the migration needs. `get_storage_backend()` in `PolygonMigration/problems/storage/factory.py` selects the configured provider. `AzureBlobManager` in `PolygonMigration/problems/AzureTestcase.py` implements the operations with `BlobServiceClient.from_connection_string()`.

The container name comes from `AZURE_STORAGE_CONTAINER`, or from `AZURE_CONTAINER_NAME` if the first variable is not set. The container must already exist.

Each test case is stored as an input blob and an answer blob under `test_cases/<polygon_problem_id>/`. A new migration replaces the blobs under that problem's path. Only cases with both input and output are uploaded.

## 4. Database and Cache

| Model or service | Purpose |
| --- | --- |
| `Problem` | Problem details and Polygon ID |
| `ProblemTag` | Tags attached to problems |
| `SampleTestCase` | Sample cases saved with problem details |
| `ProblemTestCase` | Full test-case list saved by the separate database migration |
| Redis | Temporary test-case cache with a 30-minute expiry |
| PostgreSQL | Long-term storage for the app's database records |

## 5. Configuration and Local Setup

Create a `.env` file next to `manage.py` in `PolygonMigration/`. Do not commit credentials.

The app needs `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `POLYGON_API_KEY`, and `POLYGON_API_SECRET`. Azure migration also needs `AZURE_STORAGE_CONNECTION_STRING` and `AZURE_STORAGE_CONTAINER` (or `AZURE_CONTAINER_NAME`). `STORAGE_PROVIDER` defaults to `azure`. Redis uses `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`, and `REDIS_SSL`.

From the repository root, install the dependencies and run the app:

```powershell
cd PolygonMigration
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r ..\requirement.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Sign in at `http://localhost:8000/users/login/` with a staff account. Run the tests with `python manage.py test`.

## 6. Main Code Locations

| File | Purpose |
| --- | --- |
| `PolygonMigration/users/urls.py` | Login URL |
| `PolygonMigration/users/views.py` | Login and staff-only check |
| `PolygonMigration/users/backends.py` | Email-based authentication |
| `PolygonMigration/problems/views.py` | Main page and migration actions |
| `PolygonMigration/problems/polygon_api.py` | Polygon requests, test-case fetching, and storage migration |
| `PolygonMigration/problems/models.py` | Problem, tag, and test-case models |
| `PolygonMigration/problems/storage/base.py` | Storage interface |
| `PolygonMigration/problems/storage/factory.py` | Storage provider selection |
| `PolygonMigration/problems/AzureTestcase.py` | Azure Blob Storage adapter |
| `PolygonMigration/PolygonMigration/settings.py` | Django and integration settings |
| `PolygonMigration/problems/templates/problems/index.html` | Main page and migration forms |
| `PolygonMigration/users/templates/users/login.html` | Login form |
