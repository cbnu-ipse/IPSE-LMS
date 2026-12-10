"""Encrypted storage for officers-board attachments (Fernet, key from OFFICER_FILE_KEY or derived from SECRET_KEY)."""
import base64
import hashlib
import os
import uuid

from cryptography.fernet import Fernet
from decouple import config
from django.conf import settings

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES_PER_POST = 10


def _fernet():
    raw = config("OFFICER_FILE_KEY", default="")
    if raw:
        try:
            return Fernet(raw.encode())
        except ValueError:
            pass
        key = hashlib.sha256(raw.encode()).digest()
    else:
        key = hashlib.sha256(("officer-files:" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _dir():
    path = os.path.join(settings.MEDIA_ROOT, "officer_private")
    os.makedirs(path, exist_ok=True)
    return path


def _path(stored):
    return os.path.join(_dir(), stored)


def save_encrypted(uploaded):
    stored = uuid.uuid4().hex
    data = b"".join(uploaded.chunks())
    with open(_path(stored), "wb") as fh:
        fh.write(_fernet().encrypt(data))
    return stored


def read_decrypted(stored):
    with open(_path(stored), "rb") as fh:
        return _fernet().decrypt(fh.read())


def remove(stored):
    try:
        os.remove(_path(stored))
    except OSError:
        pass


def clean_name(name):
    name = os.path.basename((name or "").replace("\\", "/")).strip().replace("\x00", "")
    return (name or "file")[-200:]
