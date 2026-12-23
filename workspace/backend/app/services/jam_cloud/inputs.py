"""What a person sent with a request to a cloud copy: pictures and other files attached to the message.

The copy runs at a provider and sees only what the request carries. Each attached file is put in the
bucket for that one run and travels as a signed link; the runner fetches it into the copy's working
folder. A picture is made small enough for the model first: the model reads a few pictures per
request, a large photo costs ten times the tokens of a normal one, and the request to the model has
a size limit.
"""
import io
import logging
import os
import re
from typing import Optional

from app.models import EventRecord, FileRecord
from app.services.jam_cloud import storage

logger = logging.getLogger(__name__)

MAX_FILES = 8                       # per request; the rest are named to the copy as left out
MAX_FILE_BYTES = 20 * 1024 * 1024   # a file larger than this is not sent
PICTURE_SIDE = 1568                 # longest side, in pixels, the model gets
PICTURE_BYTES = 250 * 1024          # four of these fit in one model request with room for the conversation
_PICTURE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}
_PICTURE_EXTENSIONS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
# Tried in order until the picture is small enough: (longest side, JPEG quality).
_STEPS = ((1568, 82), (1568, 68), (1280, 70), (1024, 68), (800, 60), (640, 50))


def prefix(copy_id: str, run_id: str) -> str:
    return f"inputs/{copy_id}/{run_id}/"


def _picture_type(name: str, content_type: str) -> Optional[str]:
    kind = (content_type or "").split(";")[0].strip().lower()
    if kind in _PICTURE_TYPES:
        return kind
    return _PICTURE_EXTENSIONS.get(os.path.splitext(name or "")[1].lower())


def fit_picture(data: bytes, content_type: str) -> Optional[tuple]:
    """(bytes, content type, changed) of the picture at a size the model takes, or None when it can't be read."""
    try:
        from PIL import Image, ImageOps
        image = Image.open(io.BytesIO(data))
        image.load() if not getattr(image, "is_animated", False) else image.seek(0)
        width, height = image.size
        if (max(width, height) <= PICTURE_SIDE and len(data) <= PICTURE_BYTES and content_type in ("image/png", "image/jpeg", "image/webp")
                and not getattr(image, "is_animated", False)):
            return data, content_type, False
        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGBA")
            flat = Image.new("RGB", image.size, (255, 255, 255))
            flat.paste(image, mask=image.split()[-1])
            image = flat
        elif image.mode != "RGB":
            image = image.convert("RGB")
        out = None
        for side, quality in _STEPS:
            scaled = image
            if max(image.size) > side:
                scaled = image.copy()
                scaled.thumbnail((side, side), Image.LANCZOS)
            buffer = io.BytesIO()
            scaled.save(buffer, "JPEG", quality=quality, optimize=True)
            out = buffer.getvalue()
            if len(out) <= PICTURE_BYTES:
                break
        return out, "image/jpeg", True
    except Exception:
        return None


def _name(name: str, index: int) -> str:
    base = re.split(r"[\\/]", name or "")[-1].strip() or f"file-{index + 1}"
    return base[:150]


def attached(event: Optional[EventRecord]) -> list:
    """(file id, the name it was attached under) for a message's attachments, in order."""
    out, seen = [], set()
    for item in ((event.payload or {}).get("attachments") or []) if event is not None else []:
        file_id = (item.get("fileId") or item.get("file_id") or item.get("id")) if isinstance(item, dict) else None
        if file_id and str(file_id) not in seen:
            seen.add(str(file_id))
            out.append((str(file_id), str(item.get("filename") or item.get("name") or "")))
    return out


def for_run(db, copy, run, seconds: int) -> tuple:
    """([{name, url, content_type, bytes, image}], [names left out]) for the files sent with the run's message."""
    from app.storage import get_file_store
    ids = attached(db.get(EventRecord, run.trigger_event_id) if run.trigger_event_id else None)
    if not ids or not storage.configured():
        return [], []
    bucket, store, files, left_out = storage.bucket(), get_file_store(), [], []
    for index, (file_id, given) in enumerate(ids):
        record = db.get(FileRecord, file_id)
        if record is None or str(record.workspace_id) != str(copy.workspace_id) or record.status != "active":
            continue
        name = _name(given or record.filename, index)   # the stored name carries an upload stamp
        if len(files) >= MAX_FILES or (record.size or 0) > MAX_FILE_BYTES:
            left_out.append(name)
            continue
        try:
            data = store.read(record.storage_key)
        except Exception:
            logger.exception("jam cloud: could not read file %s sent with run %s", file_id, run.id)
            left_out.append(name)
            continue
        content_type, image = record.content_type or "application/octet-stream", False
        kind = _picture_type(name, content_type)
        if kind:
            fitted = fit_picture(data, kind)
            if fitted is not None:
                data, content_type, changed = fitted
                image = True
                if changed:
                    name = f"{os.path.splitext(name)[0] or 'picture'}.jpg"
        key = f"{prefix(copy.id, run.id)}{index}"
        try:
            bucket.put(key, data, content_type)
        except Exception:
            logger.exception("jam cloud: could not hand file %s to run %s", file_id, run.id)
            left_out.append(name)
            continue
        files.append({"name": name, "url": bucket.sign_get(key, seconds), "content_type": content_type[:120], "bytes": len(data), "image": image})
    return files, left_out


def forget(copy_id: str, run_id: str) -> None:
    """The run is over: what was sent with it leaves the bucket."""
    if not storage.configured():
        return
    try:
        storage.bucket().delete_prefix(prefix(copy_id, run_id))
    except Exception:
        logger.exception("jam cloud: could not remove what was sent with run %s", run_id)
