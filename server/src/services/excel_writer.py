"""Standalone workbook writer. Spawned processes only need the spreadsheet library."""

import io
from typing import Any

import openpyxl
from openpyxl.styles import Font, PatternFill


def sanitize_excel_cell(value: Any) -> Any:
    """Formula Injection (CSV/Excel Injection) prevention rule.

    Prepends single quote "'" if any string starts with '=', '+', '-', or '@'.
    """
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def _generate_excel_bytes(norm_type: str, headers: list[str], data_rows: list[list[Any]]) -> bytes:
    """Synchronous CPU-bound Excel workbook generator with cell styling and formula sanitization."""
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = norm_type[:30]

    header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    for row in data_rows:
        sanitized_row = [sanitize_excel_cell(c) for c in row]
        ws.append(sanitized_row)

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream.getvalue()


def _mp_generate_excel_worker(
    conn: Any,
    norm_type: str,
    headers: list[str],
    data_rows: list[list[Any]],
    max_bytes: int | None,
) -> None:
    """Subprocess entrypoint for terminable, bounded Excel workbook generation."""
    try:
        file_bytes = _generate_excel_bytes(norm_type, headers, data_rows)
        if max_bytes is not None and len(file_bytes) > max_bytes:
            conn.send(
                (
                    "err",
                    "REPORT_EXPORT_MAX_BYTES_EXCEEDED",
                    f"Generated XLSX artifact ({len(file_bytes)} bytes) exceeds maximum "
                    f"allowed size ({max_bytes} bytes).",
                )
            )
            return
        conn.send(("ok", file_bytes))
    except Exception as exc:
        conn.send(("err", "REPORT_EXPORT_GENERATION_FAILED", str(exc)))
    finally:
        conn.close()
