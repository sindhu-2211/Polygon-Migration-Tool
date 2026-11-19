from azure.storage.blob import BlobServiceClient
import logging
from problems.storage.base import StorageBackend

logger = logging.getLogger(__name__)

class AzureBlobManager(StorageBackend):
    """
    A manager class to handle read/write operations for Azure Blob Storage using a connection string.

    Provides methods to upload and delete test cases as blobs in Azure Storage.
    """
    def __init__(self, connection_string):
        """
        Initializes the Blob Service Client using an Azure Storage connection string.

        Args:
            connection_string (str): The Azure Storage account connection string.

        Raises:
            Exception: For other unexpected errors during initialization.
        """
        if not isinstance(connection_string, str) or not connection_string.strip():
            raise ValueError("Azure Storage connection string is missing.")
        self.blob_service_client = None
        
        logger.info("Attempting to authenticate...")
        try:
            self.blob_service_client = BlobServiceClient.from_connection_string(connection_string)
            logger.info("Authentication successful. BlobServiceClient created.")
        except Exception as e:
            logger.error(f"An unexpected error occurred during initialization: {e}")
            raise

    def upload_test_case(self, container_name, problem_id, test_number, input_data, output_data):
        """
        Uploads a test case's input and output to Azure Blob Storage as separate blobs.

        Args:
            container_name (str): The name of the container.
            problem_id (str|int): The Polygon problem ID used as the blob folder name.
            test_number (int): The test case number (1-based).
            input_data (str): The input data as a string.
            output_data (str): The output data as a string.

        Returns:
            None
        """
        input_blob_name = f"test_cases/{problem_id}/{test_number:02d}"
        output_blob_name = f"test_cases/{problem_id}/{test_number:02d}.a"
        try:
            # Upload input
            input_blob_client = self.blob_service_client.get_blob_client(container=container_name, blob=input_blob_name)
            input_blob_client.upload_blob(input_data.encode('utf-8'), overwrite=True)
            logger.info(f"Uploaded input for test #{test_number} to {input_blob_name}")
            # Upload output
            output_blob_client = self.blob_service_client.get_blob_client(container=container_name, blob=output_blob_name)
            output_blob_client.upload_blob(output_data.encode('utf-8'), overwrite=True)
            logger.info(f"Uploaded output for test #{test_number} to {output_blob_name}")
        except Exception as e:
            logger.error(f"Error uploading test case #{test_number}: {e}")
            raise

    def delete_problem_files(self, container_name, problem_id):
        """
        Deletes all blobs for a given problem_id from Azure Blob Storage in the specified container.

        Args:
            container_name (str): The name of the container.
            problem_id (str|int): The Polygon problem ID used as the blob folder name.

        Returns:
            None
        """
        prefix = f"test_cases/{problem_id}/"
        try:
            container_client = self.blob_service_client.get_container_client(container_name)
            blobs_to_delete = [blob.name for blob in container_client.list_blobs(name_starts_with=prefix)]
            for blob_name in blobs_to_delete:
                logger.info(f"Deleting blob: {blob_name}")
                container_client.delete_blob(blob_name)
            logger.info(f"Deleted {len(blobs_to_delete)} blobs for problem {problem_id} in container {container_name}.")
        except Exception as e:
            logger.error(f"Error deleting blobs for problem {problem_id}: {e}")
            raise

    def upload_file(self, container_name, blob_name, data):
        """Upload arbitrary data using the Azure SDK behind this adapter."""
        if isinstance(data, str):
            data = data.encode("utf-8")
        blob_client = self.blob_service_client.get_blob_client(
            container=container_name,
            blob=blob_name,
        )
        blob_client.upload_blob(data, overwrite=True)
