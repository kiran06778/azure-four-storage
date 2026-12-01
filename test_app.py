import io
import os
import unittest
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from azure.core.exceptions import ResourceNotFoundError

import app as app_module


class HelperUnitTests(unittest.TestCase):
    def test_format_bytes(self):
        self.assertEqual(app_module._format_bytes(None), "0 B")
        self.assertEqual(app_module._format_bytes(0), "0 B")
        self.assertEqual(app_module._format_bytes(512), "512 B")
        self.assertEqual(app_module._format_bytes(1024), "1.0 KB")
        self.assertEqual(app_module._format_bytes(1536), "1.5 KB")
        self.assertEqual(app_module._format_bytes(2 * 1024 * 1024), "2.00 MB")

    def test_format_timestamp(self):
        self.assertEqual(app_module._format_timestamp(None), "")
        self.assertEqual(app_module._format_timestamp(""), "")
        self.assertEqual(app_module._format_timestamp("not-a-timestamp"), "")

        dt_utc = datetime(2026, 12, 1, 7, 1, 0, tzinfo=timezone.utc)
        self.assertEqual(app_module._format_timestamp(dt_utc), "Dec 01, 07:01 UTC")

        dt_naive = datetime(2026, 12, 1, 7, 2, 0)
        self.assertEqual(app_module._format_timestamp(dt_naive), "Dec 01, 07:02 UTC")

        self.assertEqual(
            app_module._format_timestamp("2026-12-01T07:03:00Z"),
            "Dec 01, 07:03 UTC",
        )


class MockedFlaskRouteTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

        self.blob_service = MagicMock()
        self.share_service = MagicMock()
        self.queue_service = MagicMock()
        self.table_service = MagicMock()

        for attr, mock_obj in (
            ("blob_service", self.blob_service),
            ("share_service", self.share_service),
            ("queue_service", self.queue_service),
            ("table_service", self.table_service),
        ):
            patcher = patch.object(app_module, attr, mock_obj)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_index_and_static_assets(self):
        container_client = self.blob_service.get_container_client.return_value
        container_client.list_blobs.return_value = [
            SimpleNamespace(
                name="sample.txt",
                size=2048,
                last_modified=datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc),
            )
        ]

        file_client = self.share_service.get_share_client.return_value.get_file_client.return_value
        file_client.download_file.return_value.readall.return_value = b"hello\nworld"

        queue_client = self.queue_service.get_queue_client.return_value
        queue_client.peek_messages.return_value = [
            SimpleNamespace(
                content="job-1",
                inserted_on=datetime(2026, 12, 1, 8, 5, tzinfo=timezone.utc),
            )
        ]

        table_client = self.table_service.get_table_client.return_value
        table_client.list_entities.return_value = [
            {
                "Title": "Task A",
                "Status": "Active",
                "RowKey": "abcd1234",
                "CreatedAt": "2026-12-01T08:10:00Z",
            }
        ]

        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Four Storage Types, One App", html)
        self.assertIn("sample.txt", html)
        self.assertIn("2.0 KB", html)
        self.assertIn("hello\nworld", html)
        self.assertIn("job-1", html)
        self.assertIn("Task A", html)
        self.assertIn("abcd1234", html)

        css_resp = self.client.get("/static/styles.css")
        self.assertEqual(css_resp.status_code, 200)
        css_resp.close()

        js_resp = self.client.get("/static/app.js")
        self.assertEqual(js_resp.status_code, 200)
        js_resp.close()

    def test_blob_upload(self):
        blob_client = self.blob_service.get_blob_client.return_value
        resp = self.client.post(
            "/blob/upload",
            data={"file": (io.BytesIO(b"payload"), "report.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("toast=blob_uploaded", resp.headers.get("Location", ""))
        self.blob_service.get_blob_client.assert_called_with(
            container=app_module.CONTAINER_NAME, blob="report.txt"
        )
        blob_client.upload_blob.assert_called_once_with(b"payload", overwrite=True)

        empty_resp = self.client.post("/blob/upload", data={})
        self.assertEqual(empty_resp.status_code, 302)
        self.assertNotIn("toast=blob_uploaded", empty_resp.headers.get("Location", ""))

    def test_blob_download_success_and_not_found(self):
        blob_client = self.blob_service.get_blob_client.return_value
        blob_client.download_blob.return_value.readall.return_value = b"file-bytes"

        resp = self.client.get("/blob/download/doc.txt")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, b"file-bytes")
        self.assertIn(
            'attachment; filename="doc.txt"',
            resp.headers.get("Content-Disposition", ""),
        )

        blob_client.download_blob.side_effect = ResourceNotFoundError("not found")
        missing_resp = self.client.get("/blob/download/missing.txt")
        self.assertEqual(missing_resp.status_code, 404)

    def test_file_save(self):
        file_client = self.share_service.get_share_client.return_value.get_file_client.return_value
        resp = self.client.post("/file/save", data={"content": "updated notes"})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("toast=file_saved", resp.headers.get("Location", ""))
        file_client.upload_file.assert_called_once_with(b"updated notes")

    def test_queue_send_and_whitespace(self):
        queue_client = self.queue_service.get_queue_client.return_value
        resp = self.client.post("/queue/send", data={"message": "process-1"})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("toast=queue_sent", resp.headers.get("Location", ""))
        queue_client.send_message.assert_called_once_with("process-1")

        queue_client.send_message.reset_mock()
        ws_resp = self.client.post("/queue/send", data={"message": "   "})
        self.assertEqual(ws_resp.status_code, 302)
        self.assertNotIn("toast=queue_sent", ws_resp.headers.get("Location", ""))
        queue_client.send_message.assert_not_called()

    def test_queue_dequeue_nonempty_and_empty(self):
        queue_client = self.queue_service.get_queue_client.return_value
        msg = SimpleNamespace(id="m1", content="job-1")
        queue_client.receive_messages.return_value = [msg]

        resp = self.client.post("/queue/dequeue")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("toast=queue_dequeued", resp.headers.get("Location", ""))
        queue_client.delete_message.assert_called_once_with(msg)

        queue_client.receive_messages.return_value = []
        empty_resp = self.client.post("/queue/dequeue")
        self.assertEqual(empty_resp.status_code, 302)
        self.assertIn("toast=queue_empty", empty_resp.headers.get("Location", ""))

    def test_table_add_and_whitespace(self):
        table_client = self.table_service.get_table_client.return_value
        resp = self.client.post(
            "/table/add", data={"title": "Backup", "status": "Completed"}
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("toast=table_added", resp.headers.get("Location", ""))
        table_client.upsert_entity.assert_called_once()
        entity = table_client.upsert_entity.call_args[0][0]
        self.assertEqual(entity["PartitionKey"], "DemoRecords")
        self.assertEqual(entity["Title"], "Backup")
        self.assertEqual(entity["Status"], "Completed")

        table_client.upsert_entity.reset_mock()
        ws_resp = self.client.post(
            "/table/add", data={"title": "   ", "status": "Active"}
        )
        self.assertEqual(ws_resp.status_code, 302)
        self.assertNotIn("toast=table_added", ws_resp.headers.get("Location", ""))
        table_client.upsert_entity.assert_not_called()


@unittest.skipUnless(
    bool(app_module.CONN_STR) and not app_module.SKIP_STORAGE_INIT,
    "Requires AZURE_STORAGE_CONNECTION_STRING without SKIP_STORAGE_INIT=1 for live Azure integration tests.",
)
class FlaskRouteAndStorageIntegrationTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def test_index_and_static_assets(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Four Storage Types, One App", html)
        self.assertIn("1NH24CS181", html)
        self.assertIn("Blob Storage", html)
        self.assertIn("File Storage", html)
        self.assertIn("Queue Storage", html)
        self.assertIn("Table Storage", html)
        self.assertIn("/static/styles.css", html)
        self.assertIn("/static/app.js", html)

        css_resp = self.client.get("/static/styles.css")
        self.assertEqual(css_resp.status_code, 200)
        self.assertIn("--bg-page", css_resp.get_data(as_text=True))
        css_resp.close()

        js_resp = self.client.get("/static/app.js")
        self.assertEqual(js_resp.status_code, 200)
        self.assertIn("theme-toggle", js_resp.get_data(as_text=True))
        js_resp.close()

    def test_download_missing_blob_returns_404(self):
        resp = self.client.get(f"/blob/download/__missing_{uuid.uuid4().hex}.txt")
        self.assertEqual(resp.status_code, 404)

    def test_whitespace_submissions_do_not_enqueue_or_insert(self):
        q_resp = self.client.post("/queue/send", data={"message": "   "})
        self.assertEqual(q_resp.status_code, 302)
        self.assertNotIn("toast=queue_sent", q_resp.headers.get("Location", ""))

        t_resp = self.client.post("/table/add", data={"title": "   ", "status": "Active"})
        self.assertEqual(t_resp.status_code, 302)
        self.assertNotIn("toast=table_added", t_resp.headers.get("Location", ""))

    def test_blob_upload_and_download_roundtrip(self):
        blob_name = f"__unittest_blob_{uuid.uuid4().hex[:8]}.txt"
        payload = b"Unit test blob payload\nLine 2\n"
        blob_client = app_module.blob_service.get_blob_client(
            container=app_module.CONTAINER_NAME, blob=blob_name
        )

        try:
            upload_resp = self.client.post(
                "/blob/upload",
                data={"file": (io.BytesIO(payload), blob_name)},
                content_type="multipart/form-data",
            )
            self.assertEqual(upload_resp.status_code, 302)
            self.assertIn("toast=blob_uploaded", upload_resp.headers.get("Location", ""))

            index_html = self.client.get("/").get_data(as_text=True)
            self.assertIn(blob_name, index_html)

            dl_resp = self.client.get(f"/blob/download/{blob_name}")
            self.assertEqual(dl_resp.status_code, 200)
            self.assertEqual(dl_resp.data, payload)
            self.assertIn(
                f'filename="{blob_name}"',
                dl_resp.headers.get("Content-Disposition", ""),
            )
        finally:
            try:
                blob_client.delete_blob()
            except Exception:
                pass

    def test_file_storage_save_and_restore_roundtrip(self):
        file_client = app_module.share_service.get_share_client(
            app_module.SHARE_NAME
        ).get_file_client(app_module.FILE_NAME)
        original_content = app_module._get_file()
        test_content = f"Automated file check {uuid.uuid4().hex[:8]}\nSecond line"

        try:
            save_resp = self.client.post("/file/save", data={"content": test_content})
            self.assertEqual(save_resp.status_code, 302)
            self.assertIn("toast=file_saved", save_resp.headers.get("Location", ""))

            index_html = self.client.get("/").get_data(as_text=True)
            self.assertIn(test_content, index_html)
            self.assertIn(f"{len(test_content)} chars", index_html)
        finally:
            file_client.upload_file(original_content.encode("utf-8"))

    def test_queue_send_and_dequeue_roundtrip(self):
        queue_client = app_module.queue_service.get_queue_client(app_module.QUEUE_NAME)
        saved_messages = []

        def drain_all():
            drained = []
            while True:
                batch = list(queue_client.receive_messages(messages_per_page=32))
                if not batch:
                    break
                for m in batch:
                    drained.append(m.content)
                    queue_client.delete_message(m)
            return drained

        try:
            saved_messages = drain_all()

            empty_resp = self.client.post("/queue/dequeue")
            self.assertEqual(empty_resp.status_code, 302)
            self.assertIn("toast=queue_empty", empty_resp.headers.get("Location", ""))

            msg_text = f"__unittest_job_{uuid.uuid4().hex[:8]}"
            send_resp = self.client.post("/queue/send", data={"message": msg_text})
            self.assertEqual(send_resp.status_code, 302)
            self.assertIn("toast=queue_sent", send_resp.headers.get("Location", ""))

            index_html = self.client.get("/").get_data(as_text=True)
            self.assertIn(msg_text, index_html)

            deq_resp = self.client.post("/queue/dequeue")
            self.assertEqual(deq_resp.status_code, 302)
            self.assertIn("toast=queue_dequeued", deq_resp.headers.get("Location", ""))

            after_html = self.client.get("/").get_data(as_text=True)
            self.assertNotIn(msg_text, after_html)
        finally:
            drain_all()
            for original in saved_messages:
                queue_client.send_message(original)

    def test_table_insert_active_and_completed_entities(self):
        table_client = app_module.table_service.get_table_client(app_module.TABLE_NAME)
        active_title = f"__unittest_active_{uuid.uuid4().hex[:8]}"
        completed_title = f"__unittest_done_{uuid.uuid4().hex[:8]}"

        try:
            r1 = self.client.post(
                "/table/add", data={"title": active_title, "status": "Active"}
            )
            self.assertEqual(r1.status_code, 302)
            self.assertIn("toast=table_added", r1.headers.get("Location", ""))

            r2 = self.client.post(
                "/table/add", data={"title": completed_title, "status": "Completed"}
            )
            self.assertEqual(r2.status_code, 302)
            self.assertIn("toast=table_added", r2.headers.get("Location", ""))

            index_html = self.client.get("/").get_data(as_text=True)
            self.assertIn(active_title, index_html)
            self.assertIn(completed_title, index_html)
        finally:
            for entity in table_client.list_entities():
                if entity.get("Title") in (active_title, completed_title):
                    table_client.delete_entity(
                        partition_key=entity["PartitionKey"],
                        row_key=entity["RowKey"],
                    )


if __name__ == "__main__":
    unittest.main()
