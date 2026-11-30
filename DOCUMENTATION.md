# How the migration app works

This app fetches programming problems from Polygon. Staff users can save problem details and test cases in the app's database, or upload test cases to Azure Blob Storage.

The Django project is in `PolygonMigration/`. Run Django commands from that folder; the dependency file is one level above it.

## Sign in

Open `/users/login/` and sign in with a staff account. The login form takes an email address and password. The email authentication backend checks the account, and the login view rejects users who are not staff.

The home page is `/`. It is handled by `problems.views.index`. All of the fetch and migration forms submit to that view.

## Fetch a problem

Enter a Polygon problem ID and submit the fetch form. The app asks Polygon for problem details, downloads the latest standard package, and reads `problem.html` to get the statement, input and output descriptions, and notes. It also fetches the test cases and checker details.

Test cases are cached in Redis for 30 minutes. When the cache is empty, the app requests them from Polygon and saves the result in Redis. If the problem is already in the database, the page also asks Polygon for its solutions and displays the solution tagged `MA`, or the first available solution.

Fetching a problem does not save it to the database. It only reads data from Polygon and may update the Redis cache.

## Save problem details

Choose a difficulty, select or add tags, and submit the database migration form. The app creates or updates the `Problem` row, updates its tags, and saves sample cases as `SampleTestCase` rows.

The full test-case list is saved separately using the test-case migration button. That action requires the problem to have been saved first. It writes `ProblemTestCase` rows.

## Upload test cases to Azure

The Azure migration button also requires a saved problem. The storage provider is selected with `STORAGE_PROVIDER`; Azure is the only provider currently supported. The app fetches test cases from Redis or Polygon, removes existing blobs under the problem's storage path, and uploads each non-empty input and answer pair.

Blob names use the Polygon problem ID, for example:

```text
test_cases/69927/01
test_cases/69927/01.a
```

The `.a` file contains the expected answer. A custom checker, if present, is compiled and uploaded; if compilation fails, the source file is uploaded instead. The Azure container must already exist.

Azure operations are not part of the database transaction. If an upload fails, the app attempts to remove the partial set. The current replacement process deletes the old set before uploading the new one, so a failed replacement cannot restore the old files.

## Configuration

Create a `.env` file next to `manage.py` in `PolygonMigration/`. Do not commit credentials.

Required settings:

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Django secret key |
| `DEBUG` | Set to `True` only for local development |
| `ALLOWED_HOSTS` | Comma-separated host names |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection |
| `POLYGON_API_KEY`, `POLYGON_API_SECRET` | Polygon API credentials |

Azure migration also needs `AZURE_STORAGE_CONNECTION_STRING` and `AZURE_STORAGE_CONTAINER`. If the latter is not set, the app checks `AZURE_CONTAINER_NAME`. `STORAGE_PROVIDER` defaults to `azure`. Redis settings are `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`, and `REDIS_SSL`.

## Run locally

From the repository root:

```powershell
cd PolygonMigration
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r ..\requirement.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Create a staff account, then open `http://localhost:8000/users/login/`. To run the Django tests, use:

```powershell
python manage.py test
```

## Main code locations

| Path | Purpose |
| --- | --- |
| `PolygonMigration/problems/views.py` | Home page and migration actions |
| `PolygonMigration/problems/polygon_api.py` | Polygon requests and test-case storage migration |
| `PolygonMigration/problems/storage/base.py` | Provider-neutral storage interface |
| `PolygonMigration/problems/storage/factory.py` | Chooses the configured storage provider |
| `PolygonMigration/problems/AzureTestcase.py` | Azure Blob Storage adapter |
| `PolygonMigration/problems/models.py` | Problem, tag, and test-case records |
| `PolygonMigration/users/views.py` | Login view |
| `PolygonMigration/users/backends.py` | Email-based authentication |
| `PolygonMigration/PolygonMigration/settings.py` | Django and integration settings |
