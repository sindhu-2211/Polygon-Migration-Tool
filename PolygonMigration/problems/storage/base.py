from abc import ABC, abstractmethod


class StorageBackend(ABC):
    """Provider-neutral operations required by the migration workflow."""

    @abstractmethod
    def upload_test_case(self, container_name, problem_id, test_number, input_data, output_data):
        """Upload a testcase's input and answer files."""

    @abstractmethod
    def delete_problem_files(self, container_name, problem_id):
        """Delete files previously stored for a problem."""

    @abstractmethod
    def upload_file(self, container_name, blob_name, data):
        """Upload arbitrary bytes or text to a provider-specific object name."""
