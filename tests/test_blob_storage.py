from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from vercel.blob import sync as blob

from apps.catalog.admin import validate_image_size
from config.blob_storage import PublicBlobStorage


class BlobStorageTests(SimpleTestCase):
    @override_settings(MAX_IMAGE_UPLOAD_BYTES=1)
    def test_demo_rejects_image_above_configured_limit(self):
        image = SimpleUploadedFile("photo.png", b"ab", content_type="image/png")
        with self.assertRaises(ValidationError):
            validate_image_size(image)

    @patch("config.blob_storage.blob")
    def test_uploaded_image_has_persistent_name_and_public_url(self, service):
        service.BlobNotFoundError = blob.BlobNotFoundError
        service.head_blob.side_effect = [blob.BlobNotFoundError(), None]
        service.put_blob.return_value = SimpleNamespace(pathname="products/photo.png")
        storage = PublicBlobStorage()
        image = SimpleUploadedFile("photo.png", b"image-data", content_type="image/png")

        name = storage.save("products/photo.png", image)

        self.assertEqual(name, "products/photo.png")
        service.put_blob.assert_called_once()
        self.assertEqual(service.put_blob.call_args.kwargs["access"], "public")
        self.assertEqual(service.put_blob.call_args.kwargs["content_length"], 10)
        service.head_blob.side_effect = None
        service.head_blob.return_value = SimpleNamespace(
            url="https://demo.public.blob.vercel-storage.com/products/photo.png", size=10
        )
        self.assertEqual(storage.url(name), service.head_blob.return_value.url)
        self.assertEqual(storage.size(name), 10)

    @patch("config.blob_storage.blob")
    def test_missing_blob_does_not_hide_other_storage_errors(self, service):
        service.BlobNotFoundError = blob.BlobNotFoundError
        storage = PublicBlobStorage()
        service.head_blob.side_effect = blob.BlobNotFoundError()
        self.assertFalse(storage.exists("products/missing.png"))
        service.head_blob.side_effect = PermissionError("denied")
        with self.assertRaises(PermissionError):
            storage.exists("products/denied.png")
