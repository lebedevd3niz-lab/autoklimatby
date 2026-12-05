"""Persistent public images for the separate Vercel demo."""

from functools import lru_cache
from io import BytesIO

from django.core.files.base import File
from django.core.files.storage import Storage
from vercel.blob import sync as blob


@lru_cache(maxsize=2048)
def _public_url(name):
    return blob.head_blob(name).url


class PublicBlobStorage(Storage):
    def _open(self, name, mode="rb"):
        if mode != "rb":
            raise ValueError("Blob images are read-only after upload.")
        return File(BytesIO(blob.get_blob(name, access="public").body), name=name)

    def _save(self, name, content):
        content.seek(0)
        uploaded = blob.put_blob(
            name,
            content,
            access="public",
            content_length=content.size,
            content_type=getattr(content, "content_type", None),
        )
        _public_url.cache_clear()
        return uploaded.pathname

    def delete(self, name):
        if name:
            blob.delete_blob(name)
            _public_url.cache_clear()

    def exists(self, name):
        try:
            blob.head_blob(name)
        except blob.BlobNotFoundError:
            return False
        return True

    def size(self, name):
        return blob.head_blob(name).size

    def url(self, name):
        return _public_url(name)
