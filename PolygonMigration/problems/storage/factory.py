from django.conf import settings


def get_storage_backend():
    """Build the configured storage adapter without leaking provider SDK details."""
    provider = getattr(settings, "STORAGE_PROVIDER", "azure").strip().lower()
    if provider == "azure":
        from problems.AzureTestcase import AzureBlobManager

        connection_string = settings.AZURE_STORAGE_CONNECTION_STRING
        if not connection_string:
            raise ValueError("AZURE_STORAGE_CONNECTION_STRING is missing from .env.")
        return AzureBlobManager(connection_string)

    raise ValueError(f"Unsupported storage provider: {provider}")
