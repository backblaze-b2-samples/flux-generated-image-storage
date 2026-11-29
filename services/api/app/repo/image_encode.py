"""PIL image -> PNG bytes carrying provenance in `tEXt` chunks, and back.

The chunks travel with the file wherever it is copied or downloaded, so an
image found outside the bucket still says it is AI-generated and which model,
revision, quantization and seed produced it. The prompt is not embedded: it
lives only in the manifest and the sidecar, which an erase removes.
"""

import io
from typing import Any

from PIL import Image, PngImagePlugin


def encode_png(image: Any, text: dict[str, str]) -> bytes:
    info = PngImagePlugin.PngInfo()
    for key, value in text.items():
        info.add_text(key, value)
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="PNG", pnginfo=info, optimize=False)
    return buf.getvalue()


def read_png_text(data: bytes) -> dict[str, str]:
    with Image.open(io.BytesIO(data)) as img:
        return {str(k): str(v) for k, v in getattr(img, "text", {}).items()}
