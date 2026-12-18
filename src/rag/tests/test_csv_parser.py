
import pytest

from rag.ingestion.parsers.csv_parser import (
    CSVParseError,
    parse_csv,
)


def test_parse_valid_csv():
    content = (
        b"date,symbol,price,volume\n"
        b"2026-12-01,AAPL,280,12000\n"
        b"2026-12-02,AAPL,285,15000\n"
    )

    result = parse_csv(content)

    assert result.headers == (
        "date",
        "symbol",
        "price",
        "volume",
    )
    assert result.row_count == 2
    assert result.rows[0]["symbol"] == "AAPL"
    assert result.rows[0]["price"] == "280"
    assert result.metadata["column_count"] == 4


def test_parse_utf8_bom():
    content = (
        "\ufeffname,price\nAAPL,280\n"
    ).encode("utf-8")

    result = parse_csv(content)

    assert result.headers == ("name", "price")
    assert result.rows[0]["name"] == "AAPL"


def test_parse_semicolon_delimiter():
    content = b"name;price\nAAPL;280\n"

    result = parse_csv(content, delimiter=";")

    assert result.headers == ("name", "price")
    assert result.rows[0]["price"] == "280"
    assert result.metadata["delimiter"] == ";"


def test_skip_empty_rows():
    content = (
        b"name,price\n"
        b"AAPL,280\n"
        b"\n"
        b"   ,   \n"
        b"MSFT,400\n"
    )

    result = parse_csv(content)

    assert result.row_count == 2
    assert result.metadata["empty_rows_skipped"] == 2


def test_preserve_values_as_strings():
    content = b"code,price\n00123,280.50\n"

    result = parse_csv(content)

    assert result.rows[0]["code"] == "00123"
    assert result.rows[0]["price"] == "280.50"
    assert isinstance(result.rows[0]["price"], str)


def test_reject_empty_file():
    with pytest.raises(CSVParseError) as exc:
        parse_csv(b"")

    assert exc.value.code == "EMPTY_FILE"


def test_reject_invalid_encoding():
    with pytest.raises(CSVParseError) as exc:
        parse_csv(b"name,price\nAAPL,\xff")

    assert exc.value.code == "INVALID_ENCODING"


def test_reject_empty_header():
    with pytest.raises(CSVParseError) as exc:
        parse_csv(b"name,,price\nAAPL,123,280\n")

    assert exc.value.code == "EMPTY_HEADER"


def test_reject_duplicate_header():
    with pytest.raises(CSVParseError) as exc:
        parse_csv(b"name,price,price\nAAPL,280,281\n")

    assert exc.value.code == "DUPLICATE_HEADER"


def test_reject_inconsistent_column_count():
    content = (
        b"name,price\n"
        b"AAPL,280\n"
        b"MSFT,400,extra\n"
    )

    with pytest.raises(CSVParseError) as exc:
        parse_csv(content)

    assert exc.value.code == "INVALID_ROW"
    assert exc.value.line_number == 3


def test_accept_header_only_csv():
    result = parse_csv(b"name,price\n")

    assert result.headers == ("name", "price")
    assert result.rows == []
    assert result.row_count == 0


def test_reject_invalid_delimiter():
    with pytest.raises(CSVParseError) as exc:
        parse_csv(b"name,price\nAAPL,280\n", delimiter="::")

    assert exc.value.code == "INVALID_DELIMITER"
