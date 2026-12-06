
import csv
import io

from dataclasses import dataclass, field


class CSVParseError(ValueError):
    """Raised when CSV content cannot be parsed safely."""

    def __init__(
        self,
        code: str,
        message: str,
        line_number: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.line_number = line_number


@dataclass(frozen=True)
class CSVParseResult:
    headers: tuple[str, ...]
    rows: list[dict[str, str]]
    row_count: int
    metadata: dict = field(default_factory=dict)


def parse_csv(
    content: bytes,
    delimiter: str = ",",
) -> CSVParseResult:
    """
    Parse CSV bytes into headers and string-valued records.

    This module is independent of backend, database and storage.
    """

    if not content:
        raise CSVParseError(
            code="EMPTY_FILE",
            message="CSV file is empty.",
        )

    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise CSVParseError(
            code="INVALID_DELIMITER",
            message="Delimiter must be exactly one character.",
        )

    if delimiter in ("\r", "\n", '"'):
        raise CSVParseError(
            code="INVALID_DELIMITER",
            message="Delimiter cannot be a newline or quote character.",
        )

    try:
        # utf-8-sig supports both UTF-8 and UTF-8 with BOM.
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVParseError(
            code="INVALID_ENCODING",
            message="CSV file must use UTF-8 encoding.",
        ) from exc

    stream = io.StringIO(text, newline="")
    reader = csv.reader(
        stream,
        delimiter=delimiter,
        strict=True,
    )

    try:
        raw_headers = next(reader, None)

        if raw_headers is None:
            raise CSVParseError(
                code="MISSING_HEADER",
                message="CSV file does not contain a header row.",
            )

        headers = tuple(header.strip() for header in raw_headers)

        if not headers or any(not header for header in headers):
            raise CSVParseError(
                code="EMPTY_HEADER",
                message="CSV headers cannot be empty.",
                line_number=reader.line_num,
            )

        if len(set(headers)) != len(headers):
            raise CSVParseError(
                code="DUPLICATE_HEADER",
                message="CSV contains duplicate column names.",
                line_number=reader.line_num,
            )

        rows: list[dict[str, str]] = []
        empty_rows_skipped = 0

        for raw_row in reader:
            # Ignore completely blank rows.
            if not raw_row or all(not value.strip() for value in raw_row):
                empty_rows_skipped += 1
                continue

            if len(raw_row) != len(headers):
                raise CSVParseError(
                    code="INVALID_ROW",
                    message=(
                        f"Expected {len(headers)} columns, "
                        f"received {len(raw_row)}."
                    ),
                    line_number=reader.line_num,
                )

            rows.append(dict(zip(headers, raw_row)))

    except csv.Error as exc:
        raise CSVParseError(
            code="CSV_SYNTAX_ERROR",
            message=f"Invalid CSV syntax: {exc}",
            line_number=reader.line_num,
        ) from exc

    return CSVParseResult(
        headers=headers,
        rows=rows,
        row_count=len(rows),
        metadata={
            "delimiter": delimiter,
            "column_count": len(headers),
            "empty_rows_skipped": empty_rows_skipped,
        },
    )
