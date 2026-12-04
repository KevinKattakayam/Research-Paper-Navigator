import pytest

from types import SimpleNamespace

from evaluation.pdfium_probe import display_box, source_line_box


@pytest.mark.parametrize(("rotation", "expected"), [
    (0, (30, 48, 244, 64)),
    (90, (156, 30, 172, 244)),
    (180, (86, 156, 300, 172)),
    (270, (48, 86, 64, 300)),
])
def test_display_box_accounts_for_page_rotation_and_crop(rotation, expected):
    assert display_box((30, 45, 360, 265), rotation, (60, 201, 274, 217)) == expected


def test_display_box_declines_partial_citation():
    with pytest.raises(ValueError, match="outside the visible page"):
        display_box((70, 45, 360, 265), 0, (60, 201, 274, 217))


def test_second_source_line_uses_absolute_native_indices():
    native = "Methods\r\nCafé"
    pdfium = SimpleNamespace(raw=SimpleNamespace(
        FPDFText_GetCharIndexFromTextIndex=lambda text, index: index,
        FPDFText_GetUnicode=lambda text, index: ord(native[index]),
    ))
    text = SimpleNamespace(get_charbox=lambda index: (index, 0, index + 1, 1))
    assert source_line_box(pdfium, text, "Café", 9) == (9, 0, 13, 1)
    with pytest.raises(ValueError, match="exact glyph"):
        source_line_box(pdfium, text, "Cafe", 9)


def test_supplementary_math_glyph_requires_both_surrogates_to_match():
    native = "x𝜋y".encode("utf-16-le")
    units = [int.from_bytes(native[pos:pos + 2], "little") for pos in range(0, len(native), 2)]
    pdfium = SimpleNamespace(raw=SimpleNamespace(
        FPDFText_GetCharIndexFromTextIndex=lambda text, index: index,
        FPDFText_GetUnicode=lambda text, index: units[index],
    ))
    text = SimpleNamespace(get_charbox=lambda index: (index, 0, index + 1, 1))
    assert source_line_box(pdfium, text, "𝜋y", 1) == (1, 0, 4, 1)
    units[2] += 1
    with pytest.raises(ValueError, match="exact glyph"):
        source_line_box(pdfium, text, "𝜋y", 1)


def test_pdfium_soft_hyphen_marker_requires_a_verified_hyphen_glyph():
    raw = SimpleNamespace(
        FPDFText_GetCharIndexFromTextIndex=lambda text, index: index,
        FPDFText_GetUnicode=lambda text, index: ord("a\x02b"[index]),
        FPDFText_IsHyphen=lambda text, index: int(index == 1),
    )
    pdfium = SimpleNamespace(raw=raw)
    text = SimpleNamespace(get_charbox=lambda index: (index, 0, index + 1, 1))
    assert source_line_box(pdfium, text, "a\ufffeb", 0) == (0, 0, 3, 1)
    raw.FPDFText_IsHyphen = lambda text, index: 0
    with pytest.raises(ValueError, match="exact glyph"):
        source_line_box(pdfium, text, "a\ufffeb", 0)
