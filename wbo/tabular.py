"""Delimited table reading shared by report checks and action artifacts."""

import csv


def read_delimited_table(path, *, encoding="utf-8-sig", delimiter=",", strict=False):
    if not isinstance(encoding, str) or not isinstance(delimiter, str) or len(delimiter) != 1:
        raise ValueError(f"Invalid CSV encoding or delimiter for {path.name}")

    with path.open("r", encoding=encoding, newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter, strict=strict)
        try:
            headers = next(reader)
        except StopIteration:
            raise ValueError(f"Source file is empty: {path.name}") from None
        if not strict:
            headers = [item.strip() for item in headers]
        if not headers or any(not item.strip() for item in headers) or len(headers) != len(set(headers)):
            raise ValueError(f"Source has empty or duplicate column names: {path.name}")

        rows = []
        for line_number, values in enumerate(reader, start=2):
            if not values or (not strict and all(not item.strip() for item in values)):
                continue
            if len(values) != len(headers):
                raise ValueError(f"Row {line_number} has {len(values)} fields; expected {len(headers)}")
            rows.append(dict(zip(headers, values)))

    return headers, rows
