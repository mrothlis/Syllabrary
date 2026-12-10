"""Schedule upload from the web, for installs without a scheduled SIS export."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from django.db import DataError, IntegrityError

from integrations.sis import columns
from integrations.sis.base import SISDataError
from integrations.sis.csv_adapter import CSVAdapter, delimiter_for

from .sync import SyncResult, sync

REQUIRED = {name: columns.required(name) for name in columns.FILES}

logger = logging.getLogger(__name__)


class ImportError_(ValueError):
    pass


def import_uploaded(terms_file, sections_file, allow_drop: bool = False) -> SyncResult:
    """Save the uploaded files. Only the terms in terms.csv are changed."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, upload in (("terms.csv", terms_file), ("sections.csv", sections_file)):
            data = upload.read()
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError as e:
                raise ImportError_(f"{name} is not UTF-8 text. Save it as 'CSV UTF-8' and try again.") from e
            first = text.splitlines()[0] if text.strip() else ""
            header = {h.strip() for h in first.split(delimiter_for(first))} if first else set()
            missing = [c for c in columns.names(name) if c in REQUIRED[name] and c not in header]
            if missing:
                raise ImportError_(f"{name} is missing column(s): {', '.join(missing)}.")
            Path(tmp, name).write_text(text, encoding="utf-8")
        try:
            return sync(CSVAdapter(directory=tmp), allow_drop=allow_drop)
        except SISDataError as e:
            raise ImportError_(str(e)) from e
        except (IntegrityError, DataError) as e:
            logger.warning("Schedule upload could not be saved: %s", e)
            raise ImportError_(
                "The database refused part of the schedule, so nothing more was saved. This usually means a "
                "value is too long or a CRN appears twice in one term. Check sections.csv and try again."
            ) from e
        except (KeyError, ValueError) as e:
            raise ImportError_(f"Could not read the files: {e}") from e
