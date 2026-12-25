import io
import zipfile

import pytest
from docx import Document

from bankforms import core, forms_zip, sql_box


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "STORE", tmp_path / "templates")
    monkeypatch.setattr(forms_zip, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(forms_zip, "GROUPS", tmp_path / "groups.json")
    monkeypatch.setattr(sql_box, "DB", tmp_path / "data.db")
    monkeypatch.delenv("SQL_DATABASE_URL", raising=False)


def archive(*members):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as z:
        for name, content in members:
            z.writestr(name, content)
    return output.getvalue()


def large_rtf():
    # A large embedded image is skipped by the RTF parser, but counts towards file size.
    return b"{\\rtf1\\ansi Sample text {\\pict " + b"0" * 5_100_000 + b"}\\par}"


@pytest.mark.parametrize("zipped", [False, True])
def test_large_rtf_import(zipped):
    data = large_rtf()
    name = "large.rtf"
    if zipped:
        data, name = archive((name, data)), "large.zip"
    count, errors = forms_zip.load(data, name)
    assert count == 1
    assert errors == []
    assert "Sample text" in (forms_zip.INBOX / "large.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("zipped", [False, True])
def test_large_rtf_ingest(zipped):
    data, name = large_rtf(), "large.rtf"
    if zipped:
        data, name = archive((name, data)), "large.zip"
    tables, count, _, errors = forms_zip.ingest([(name, data)])
    assert count == 1
    assert tables == ["form_data"]
    assert errors == []
    assert sql_box.read_all("form_data")[0]["file"] == "large"
    # The Data / SQL screen must be able to query every returned table.
    for table in tables:
        sql_box.run(f"SELECT * FROM {sql_box.quote(table)}")


@pytest.mark.parametrize("as_data", [False, True])
def test_bad_docx_does_not_stop_archive(as_data):
    data = archive(("bad.docx", b"invalid"), ("valid.txt", b"Sample text"))
    if as_data:
        _, count, _, errors = forms_zip.ingest([("forms.zip", data)])
    else:
        count, errors = forms_zip.load(data, "forms.zip")
    assert count == 1
    assert len(errors) == 1
    assert "forms.zip / bad.docx" in errors[0]
    assert "BadZipFile" in errors[0] or "PackageNotFoundError" in errors[0]
    assert (forms_zip.INBOX / "valid.html").exists()


def test_actual_docx_import():
    doc = Document()
    doc.add_paragraph("Sample form")
    stream = io.BytesIO()
    doc.save(stream)
    assert forms_zip.load(stream.getvalue(), "sample.docx") == (1, [])
    assert "Sample form" in (forms_zip.INBOX / "sample.html").read_text(encoding="utf-8")


def test_csv_ingest():
    tables, _, fields, errors = forms_zip.ingest([("sample.csv", b"id,name\n1,Example\n")])
    assert "sample" in tables
    assert "name" in fields
    assert errors == []
    assert sql_box.read_all("sample") == [{"id": "1", "name": "Example"}]


def test_oversized_file_has_clear_error(monkeypatch):
    monkeypatch.setattr(forms_zip, "MAX_DOCUMENT_BYTES", forms_zip.MIB)
    data = b" " * (forms_zip.MIB + 1)
    count, errors = forms_zip.load(data, "big.rtf")
    assert count == 0 and len(errors) == 1
    assert "big.rtf" in errors[0] and "1 MiB limit" in errors[0]
    _, count, _, errors = forms_zip.ingest([("big.rtf", data)])
    assert count == 0 and "1 MiB limit" in errors[0]


def test_oversized_member_is_reported_and_valid_member_survives(monkeypatch):
    monkeypatch.setattr(forms_zip, "MAX_DOCUMENT_BYTES", forms_zip.MIB)
    data = archive(("big.txt", b" " * (forms_zip.MIB + 1)), ("valid.txt", b"Sample"))
    count, errors = forms_zip.load(data, "forms.zip")
    assert count == 1 and len(errors) == 1
    assert "big.txt" in errors[0] and "1 MiB limit" in errors[0]


def test_zip_expanded_size_limit(monkeypatch):
    monkeypatch.setattr(forms_zip, "MAX_ARCHIVE_EXPANDED_BYTES", forms_zip.MIB)
    data = archive(("first.txt", b"One" + b" " * (forms_zip.MIB - 3)), ("second.txt", b"Two"))
    count, errors = forms_zip.load(data, "forms.zip")
    assert count == 1 and len(errors) == 1
    assert "second.txt" in errors[0] and "ZIP expanded size" in errors[0]


def test_zip_upload_limit(monkeypatch):
    monkeypatch.setattr(forms_zip, "MAX_ARCHIVE_BYTES", forms_zip.MIB)
    data = archive(("big.txt", b" " * forms_zip.MIB))
    count, errors = forms_zip.load(data, "forms.zip")
    assert count == 0 and len(errors) == 1
    assert "1 MiB limit" in errors[0]


def test_invalid_zip_error():
    count, errors = forms_zip.load(b"invalid archive", "invalid.zip")
    assert count == 0 and len(errors) == 1
    assert "invalid.zip" in errors[0] and "BadZipFile" in errors[0]



@pytest.mark.parametrize("filename,content,expected", [
    ("phone_only.txt", b"Phone: 0123456789", "form_data"),
    ("phone_only.csv", b"phone,address\n0123456789,Example street\n", "phone_only"),
])
def test_ingest_without_customer_does_not_return_missing_persons_table(filename, content, expected):
    tables, _, _, errors = forms_zip.ingest([(filename, content)])
    assert errors == []
    assert tables == [expected]
    assert "persons" not in sql_box.tables()
    for table in tables:
        _, rows = sql_box.run(f"SELECT * FROM {sql_box.quote(table)}")
        assert rows


def test_ingest_with_customer_keeps_person_preview():
    tables, _, _, errors = forms_zip.ingest([("client.csv", b"id,name\n1,Example\n")])
    assert errors == []
    assert "persons" in tables
    _, rows = sql_box.run('SELECT * FROM "persons"')
    assert rows

    # A later form without customer fields must not remove existing people.
    tables, _, _, errors = forms_zip.ingest([("phone_only.txt", b"Phone: 0123456789")])
    assert errors == []
    assert sql_box.run('SELECT * FROM "persons"')[1] == rows
    for table in tables:
        sql_box.run(f"SELECT * FROM {sql_box.quote(table)}")
