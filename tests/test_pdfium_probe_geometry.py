import pytest

from evaluation.pdfium_probe import display_box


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
