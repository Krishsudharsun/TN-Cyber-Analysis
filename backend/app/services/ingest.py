"""Read XLSX/CSV complaint files and load them (FR-04 to FR-06)."""
import csv
import hashlib
import io
import zipfile
from datetime import date, datetime

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import MAX_UPLOAD_ROWS
from ..models import Complaint, Upload
from . import extract
from .store import link_indicator


class FileError(ValueError):
    """A problem with the file that the officer can fix."""


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_table(filename: str, data: bytes) -> tuple[list[str], list[list[str]]]:
    name = filename.lower()
    if name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
        try:
            rows = [[c.strip() for c in row] for row in csv.reader(io.StringIO(text))]
        except csv.Error as error:
            raise FileError(f"The CSV file could not be read: {error}") from error
    elif name.endswith(".xlsx"):
        try:
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            sheet = book.worksheets[0]
            rows = []
            for row in sheet.iter_rows(values_only=True):
                rows.append([_cell(value) for value in row])
                if len(rows) > MAX_UPLOAD_ROWS + 1:
                    break
            book.close()
        except (zipfile.BadZipFile, KeyError, ValueError, IndexError, OSError) as error:
            raise FileError("This is not a readable XLSX file.") from error
    else:
        raise FileError("Only .xlsx and .csv files are accepted.")

    if not rows or not any(rows[0]):
        raise FileError("The file has no header row.")
    header = rows[0]
    named = [h for h in header if h]
    if len(named) != len(set(named)):
        raise FileError("Two columns have the same name. Rename one and upload again.")
    body = rows[1:]
    if len(body) > MAX_UPLOAD_ROWS:
        raise FileError(f"The file has more than {MAX_UPLOAD_ROWS} rows.")
    if not any(any(row) for row in body):
        raise FileError("The file has a header but no data rows.")
    return header, body


def check_mapping(header: list[str], mapping: dict) -> None:
    if not mapping.get("complaint_id"):
        raise FileError("Choose the Complaint ID column.")
    if not mapping.get("additional_info"):
        raise FileError("Choose the Crime Additional Information column.")
    chosen = [mapping.get("complaint_id"), mapping.get("additional_info"), mapping.get("date")]
    chosen += mapping.get("suspect_details") or []
    if missing := [c for c in chosen if c and c not in header]:
        raise FileError(f"Columns not found in this file: {', '.join(missing)}")


def load(
    db: Session,
    filename: str,
    data: bytes,
    mapping: dict,
    username: str,
    ai_status: str,
) -> Upload:
    header, body = read_table(filename, data)
    check_mapping(header, mapping)
    upload = Upload(
        filename=filename[:255], sha256=hashlib.sha256(data).hexdigest(), user=username
    )
    db.add(upload)
    db.flush()

    existing = set(db.scalars(select(Complaint.complaint_id)))
    errors: list[dict] = []
    loaded = skipped = failed = 0

    for number, row in enumerate(body, start=2):
        if not any(row):
            continue
        record = dict(zip(header, row, strict=False))
        complaint_id = record.get(mapping["complaint_id"], "")
        info = record.get(mapping["additional_info"], "")
        suspect = "\n".join(
            f"{column}: {record[column]}"
            for column in mapping.get("suspect_details") or []
            if record.get(column)
        )
        if not complaint_id:
            reason = "Complaint ID is empty"
        elif len(complaint_id) > 64:
            reason = "Complaint ID is longer than 64 characters"
        elif not info and not suspect:
            reason = "No complaint text or suspect details"
        else:
            reason = ""
        if reason:
            failed += 1
            errors.append({"row": number, "reason": reason})
            continue
        if complaint_id in existing:
            skipped += 1
            continue
        existing.add(complaint_id)

        complaint = Complaint(
            complaint_id=complaint_id,
            date=record.get(mapping.get("date") or "", ""),
            additional_info=info,
            suspect_details=suspect,
            upload_id=upload.id,
            ai_status=ai_status,
        )
        db.add(complaint)
        db.flush()
        for item in extract.extract(f"{info}\n{suspect}"):
            link_indicator(
                db, complaint.id, item.type, item.value, "regex", item.raw, item.context
            )
        loaded += 1

    upload.loaded, upload.skipped, upload.failed = loaded, skipped, failed
    upload.errors = errors[:200]
    return upload
