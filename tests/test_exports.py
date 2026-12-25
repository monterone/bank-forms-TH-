from bankforms import exports

def test_exports_keep_armenian():
    doc = '<h1>Վերնագիր</h1><p style="text-align: center;"><b>Բարև</b> <i>Client</i></p><ul><li>մեկ</li></ul><table><tbody><tr><td>ա</td><td>բ</td></tr></tbody></table>'
    assert exports.docx(doc)[:2] == b"PK"
    assert exports.rtf(doc).startswith(b"{\\rtf1")
    assert exports.pdf(doc).startswith(b"%PDF")

def test_rtf_unicode_round_trip_and_old_font():
    from bankforms import legacy_rtf
    assert "Բարև" in legacy_rtf.to_html(exports.rtf("<p>Բարև</p>"))
    old = "".join(f"\\'{0xB2 + 2 * i + 1:02x}" for i in (0, 1, 2))
    assert "աբգ" in legacy_rtf.to_html(("{\\rtf1\\ansi " + old + "\\par}").encode("ascii"))
