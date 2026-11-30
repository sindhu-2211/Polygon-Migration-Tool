from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from .polygon_api import PolygonAPI


class StorageMigrationTests(SimpleTestCase):
    def test_partial_upload_is_cleaned_up_and_original_error_is_raised(self):
        api = PolygonAPI.__new__(PolygonAPI)
        storage = Mock()
        storage.upload_test_case.side_effect = RuntimeError("upload failed")

        with patch.object(api, "get_test_cases_from_redis", return_value=[
            {"input": "1", "output": "1"},
        ]), patch.object(api, "upload_custom_checker_to_storage") as upload_checker:
            with self.assertRaisesRegex(RuntimeError, "upload failed"):
                api.migrate_test_cases_to_storage("problem-1", storage, "container")

        self.assertEqual(storage.delete_problem_files.call_count, 2)
        upload_checker.assert_not_called()

    def test_cleanup_failure_is_reported_with_migration_failure(self):
        api = PolygonAPI.__new__(PolygonAPI)
        storage = Mock()
        storage.upload_test_case.side_effect = RuntimeError("upload failed")
        storage.delete_problem_files.side_effect = [None, RuntimeError("delete failed")]

        with patch.object(api, "get_test_cases_from_redis", return_value=[
            {"input": "1", "output": "1"},
        ]), patch.object(api, "upload_custom_checker_to_storage"):
            with self.assertRaisesRegex(RuntimeError, "Cleanup also failed: delete failed"):
                api.migrate_test_cases_to_storage("problem-1", storage, "container")
