import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from flask import Flask, request, redirect, url_for, render_template, Response
from dotenv import load_dotenv
from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobServiceClient
from azure.storage.fileshare import ShareServiceClient
from azure.storage.queue import QueueServiceClient
from azure.data.tables import TableServiceClient

load_dotenv()

app = Flask(__name__)
CONN_STR = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
SKIP_STORAGE_INIT = os.getenv("SKIP_STORAGE_INIT") == "1"

# Initialize Azure Storage Clients when a connection string is configured
if CONN_STR and not SKIP_STORAGE_INIT:
    blob_service = BlobServiceClient.from_connection_string(CONN_STR)
    share_service = ShareServiceClient.from_connection_string(CONN_STR)
    queue_service = QueueServiceClient.from_connection_string(CONN_STR)
    table_service = TableServiceClient.from_connection_string(CONN_STR)
else:
    blob_service = None
    share_service = None
    queue_service = None
    table_service = None

CONTAINER_NAME = "demo-blobs"
SHARE_NAME = "demo-fileshare"
FILE_NAME = "shared_notes.txt"
QUEUE_NAME = "demo-queue"
TABLE_NAME = "demotable"

TOAST_MESSAGES = {
    "blob_uploaded": "Blob uploaded to Azure Blob Storage.",
    "file_saved": "Shared notes saved to Azure Files.",
    "queue_sent": "Job message added to Azure Queue.",
    "queue_dequeued": "Processed and removed the next job from the queue.",
    "queue_empty": "Queue is already empty.",
    "table_added": "Entity inserted into Azure Table Storage.",
}


def _ensure_resource(fn, *args):
    """Run an idempotent resource-creation call, ignoring already-exists errors."""
    try:
        fn(*args)
    except Exception:
        pass


def init_storage():
    """Ensure all 4 storage resources exist concurrently."""
    if not all((blob_service, share_service, queue_service, table_service)):
        return
    tasks = [
        (blob_service.create_container, CONTAINER_NAME),
        (share_service.create_share, SHARE_NAME),
        (queue_service.create_queue, QUEUE_NAME),
        (table_service.create_table, TABLE_NAME),
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_ensure_resource, fn, arg) for fn, arg in tasks]
        for f in futures:
            f.result()


if CONN_STR and not SKIP_STORAGE_INIT:
    init_storage()


def _format_bytes(num):
    """Format a byte count into a human-readable string."""
    size = float(num or 0)
    if size < 1024:
        return f"{int(size)} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


def _format_timestamp(value):
    """Format a datetime or ISO-8601 string into a concise UTC timestamp."""
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")) if isinstance(value, str) else value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%b %d, %H:%M UTC")
    except Exception:
        return ""


def _get_blobs():
    container_client = blob_service.get_container_client(CONTAINER_NAME)
    blobs = list(container_client.list_blobs())
    blobs.sort(
        key=lambda b: (getattr(b, "last_modified", None) or datetime.min.replace(tzinfo=timezone.utc)),
        reverse=True,
    )
    return [
        {
            "name": b.name,
            "size": _format_bytes(getattr(b, "size", 0)),
            "modified": _format_timestamp(getattr(b, "last_modified", None)),
        }
        for b in blobs
    ]


def _get_file():
    try:
        file_client = share_service.get_share_client(SHARE_NAME).get_file_client(FILE_NAME)
        return file_client.download_file().readall().decode("utf-8")
    except Exception:
        return ""


def _get_queue():
    queue_client = queue_service.get_queue_client(QUEUE_NAME)
    msgs = queue_client.peek_messages(max_messages=10)
    return [
        {
            "content": m.content,
            "inserted": _format_timestamp(getattr(m, "inserted_on", None)),
        }
        for m in msgs
    ]


def _get_entities():
    table_client = table_service.get_table_client(TABLE_NAME)
    entities = list(table_client.list_entities())
    entities.sort(key=lambda e: str(e.get("CreatedAt", "")), reverse=True)
    return [
        {
            "Title": e.get("Title", "Untitled"),
            "Status": e.get("Status", "Active"),
            "RowKey": e.get("RowKey", ""),
            "CreatedAt": _format_timestamp(e.get("CreatedAt")),
        }
        for e in entities
    ]


@app.route("/")
def index():
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_blobs = pool.submit(_get_blobs)
        f_file = pool.submit(_get_file)
        f_queue = pool.submit(_get_queue)
        f_entities = pool.submit(_get_entities)

        blobs = f_blobs.result()
        file_content = f_file.result()
        queue_msgs = f_queue.result()
        entities = f_entities.result()

    toast_key = request.args.get("toast", "")
    toast = TOAST_MESSAGES.get(toast_key, "")

    return render_template(
        "index.html",
        blobs=blobs,
        file_content=file_content,
        file_name=FILE_NAME,
        file_char_count=len(file_content),
        file_line_count=len(file_content.splitlines()) if file_content else 0,
        queue_msgs=queue_msgs,
        entities=entities,
        container_name=CONTAINER_NAME,
        share_name=SHARE_NAME,
        queue_name=QUEUE_NAME,
        table_name=TABLE_NAME,
        toast=toast,
    )


@app.route("/blob/upload", methods=["POST"])
def upload_blob():
    f = request.files.get("file")
    if f and f.filename:
        blob_client = blob_service.get_blob_client(container=CONTAINER_NAME, blob=f.filename)
        blob_client.upload_blob(f.read(), overwrite=True)
        return redirect(url_for("index", toast="blob_uploaded"))
    return redirect(url_for("index"))


@app.route("/blob/download/<path:filename>")
def download_blob(filename):
    blob_client = blob_service.get_blob_client(container=CONTAINER_NAME, blob=filename)
    try:
        data = blob_client.download_blob().readall()
    except ResourceNotFoundError:
        return Response("Blob not found", status=404, mimetype="text/plain")
    safe_name = (
        os.path.basename(filename)
        .replace('"', "")
        .replace("\r", "")
        .replace("\n", "")
    )
    return Response(
        data,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
        mimetype="application/octet-stream",
    )


@app.route("/file/save", methods=["POST"])
def save_file():
    content = request.form.get("content", "")
    file_client = share_service.get_share_client(SHARE_NAME).get_file_client(FILE_NAME)
    file_client.upload_file(content.encode("utf-8"))
    return redirect(url_for("index", toast="file_saved"))


@app.route("/queue/send", methods=["POST"])
def send_queue():
    msg = request.form.get("message", "").strip()
    if msg:
        queue_service.get_queue_client(QUEUE_NAME).send_message(msg)
        return redirect(url_for("index", toast="queue_sent"))
    return redirect(url_for("index"))


@app.route("/queue/dequeue", methods=["POST"])
def dequeue_msg():
    queue_client = queue_service.get_queue_client(QUEUE_NAME)
    msgs = queue_client.receive_messages(messages_per_page=1)
    for m in msgs:
        queue_client.delete_message(m)
        return redirect(url_for("index", toast="queue_dequeued"))
    return redirect(url_for("index", toast="queue_empty"))


@app.route("/table/add", methods=["POST"])
def add_table_entity():
    title = request.form.get("title", "").strip()
    status = request.form.get("status", "Active")
    if title:
        table_client = table_service.get_table_client(TABLE_NAME)
        table_client.upsert_entity({
            "PartitionKey": "DemoRecords",
            "RowKey": str(uuid.uuid4())[:8],
            "Title": title,
            "Status": status,
            "CreatedAt": datetime.now(timezone.utc).isoformat(),
        })
        return redirect(url_for("index", toast="table_added"))
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True, port=5000)
