# Polygon Migration Tool

A Django app for staff to fetch programming problems from Polygon, save problem details and test cases in PostgreSQL, and upload test cases to Azure Blob Storage.

## What it does

- Fetches problem statements, metadata, solutions, and test cases from Polygon.
- Saves problems, tags, samples, and full test cases in the app database.
- Uploads test cases and optional custom checkers to Azure Blob Storage.
- Provides a staff-only web interface and Django admin.

## Run locally

Requirements: Python 3.10+, PostgreSQL, and Polygon API credentials. Azure credentials are needed to run storage migrations.

From the repository root, create a virtual environment and install dependencies:

```powershell
cd PolygonMigration
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r ..\requirement.txt
```

Create a `.env` file beside `manage.py` and set `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, PostgreSQL connection values (`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`), and `POLYGON_API_KEY` / `POLYGON_API_SECRET`.

For Azure migrations, also set `AZURE_STORAGE_CONNECTION_STRING` and `AZURE_STORAGE_CONTAINER`. The Azure container must already exist. `STORAGE_PROVIDER` defaults to `azure`.

Then run:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open [http://localhost:8000/users/login/](http://localhost:8000/users/login/) and sign in with a staff account. Run tests with `python manage.py test`.

## Project layout

- `PolygonMigration/` — Django project and apps.
- `PolygonMigration/problems/` — Polygon integration, storage, and migration UI.
- `PolygonMigration/users/` — authentication.
- `requirement.txt` — Python dependencies.

For setup details and the migration flow, see [DOCUMENTATION.md](./DOCUMENTATION.md). Known issues and test notes are in [ISSUES.md](./ISSUES.md).
