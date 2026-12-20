"""Local OCR for on-screen announcements. No screen data is sent to a service."""

import asyncio
import sys

from PIL import Image, ImageOps

from .processes import run_tool


def banner(rgb):
    image = Image.fromarray(rgb).convert("L")
    # Central 80% excludes most chat and minimaps. Include low-center elimination notices.
    w, h = image.size
    image = image.crop((w // 10, 0, w - w // 10, h * 9 // 10))
    if image.width > 1440:
        image.thumbnail((1440, 1200))
    return ImageOps.autocontrast(image)


async def _windows(image):
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_language(Language("en-US"))
    if not engine:
        engine = OcrEngine.try_create_from_user_profile_languages()
    if not engine:
        raise RuntimeError("Install a Windows OCR language or choose another detector.")
    writer = DataWriter()
    try:
        writer.write_bytes(image.tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.GRAY8, image.width, image.height
        )
        try:
            result = await engine.recognize_async(bitmap)
            return "\n".join(line.text for line in result.lines)
        finally:
            bitmap.close()
    finally:
        writer.close()


def read(rgb):
    image = banner(rgb)
    if sys.platform == "win32":
        from winrt.runtime import ApartmentType, init_apartment, uninit_apartment

        init_apartment(ApartmentType.MULTI_THREADED)
        try:
            return asyncio.run(_windows(image))
        finally:
            uninit_apartment()
    # Optional for testing and offline scans on non-Windows systems.
    from io import BytesIO

    stream = BytesIO()
    image.save(stream, "PNG")
    result = run_tool(
        ["tesseract", "stdin", "stdout", "--psm", "11"],
        input=stream.getvalue(),
        capture_output=True,
        timeout=5,
        check=True,
    )
    return result.stdout.decode("utf-8", errors="replace")
