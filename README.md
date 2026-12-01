# Four Storage Types, One App

A Flask web application demonstrating all four Azure Storage services in a single dashboard:

- **Blob Storage** (`demo-blobs`) — upload and download unstructured binary/text objects.
- **File Storage** (`demo-fileshare`) — edit and persist `shared_notes.txt` on an Azure File Share.
- **Queue Storage** (`demo-queue`) — enqueue, peek, and dequeue FIFO job messages.
- **Table Storage** (`demotable`) — insert and display structured NoSQL key-value entities.

## Local Setup

1. Create and activate a Python 3.11+ virtual environment:

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Configure your Azure Storage connection string:

   ```bash
   cp .env.example .env
   ```

   Edit `.env` and set `AZURE_STORAGE_CONNECTION_STRING` to a valid Azure Storage connection string.

4. Run the development server (or Gunicorn):

   ```bash
   python app.py
   # or:
   gunicorn --bind=0.0.0.0:8000 --workers=1 --threads=4 --timeout 600 app:app
   ```

   Then open `http://localhost:5000` (or `http://localhost:8000` with Gunicorn).

## Running Tests

- **Offline unit and mocked route tests** (no Azure credentials or network required):

  ```bash
  SKIP_STORAGE_INIT=1 python -m unittest discover -v
  ```

- **Full suite including live Azure integration tests** (requires `AZURE_STORAGE_CONNECTION_STRING` in `.env` or environment):

  ```bash
  python -m unittest discover -v
  ```

## CI/CD with GitHub Actions

The workflow at `.github/workflows/ci-cd.yml` runs on pushes and pull requests to `main` (and via `workflow_dispatch`):

1. **`ci` job**: Sets up Python 3.11, installs dependencies from `requirements.txt`, validates syntax with `py_compile`, runs offline unit and mocked route tests (`SKIP_STORAGE_INIT=1`), and uploads the deployable package artifact.
2. **`deploy` job**: Runs on non-PR events after `ci` passes, deploying the package to Azure App Service (`saikiran-four-storage-181`) using the `AZURE_WEBAPP_PUBLISH_PROFILE` repository secret and verifying the live endpoint responds with HTTP 200.
