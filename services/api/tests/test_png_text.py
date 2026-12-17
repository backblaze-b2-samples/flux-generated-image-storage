"""PNG provenance chunks round-trip, and the explorer's metadata panel shows them."""

from PIL import Image

from app.repo.image_encode import encode_png, read_png_text
from app.service.metadata import extract_metadata


def test_png_text_round_trip():
    text = {"ai_generated": "true", "model": "FLUX.1-schnell", "seed": "7", "image_id": "x"}
    data = encode_png(Image.new("RGB", (8, 8), (1, 2, 3)), text)
    assert data.startswith(b"\x89PNG")
    assert read_png_text(data) == text


def test_metadata_extraction_reports_png_text():
    data = encode_png(Image.new("RGB", (8, 4)), {"ai_generated": "true"})
    detail = extract_metadata(data, "x.png", "image/png")
    assert detail.image_width == 8 and detail.image_height == 4
    assert detail.png_text == {"ai_generated": "true"}
