"""Export converted Zeta plots to RisuAI-compatible files (.charx, .png, .json, lorebook_v3)."""

from __future__ import annotations

import base64
import io
import json
import re
import struct
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .converter import (
    ConvertOptions,
    build_character_card_v2_backfill,
    build_character_card_v3,
    build_risu_native_lorebook,
    build_standalone_lorebook_v3,
)
from .parser import DEFAULT_USER_AGENT, ZetaPlot

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ALLOWED_IMAGE_HOST_SUFFIXES = ("zeta-ai.io",)
UNSAFE_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


@dataclass
class ExportOptions:
    convert: ConvertOptions
    include_image: bool = True
    include_extra_images: bool = False
    image_timeout: int = 15


def sanitize_filename(name: str, fallback: str = "zeta_character") -> str:
    cleaned = UNSAFE_FILENAME_RE.sub("_", (name or "").strip()).strip(". ")
    if not cleaned:
        return fallback
    return cleaned[:100]


def detect_image_ext(data: bytes) -> str | None:
    if data.startswith(PNG_SIGNATURE):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(data) >= 12 and data[4:8] == b"ftyp" and b"avif" in data[8:16]:
        return "avif"
    return None


def download_public_image(url: str, timeout: int = 15, max_bytes: int = 15 * 1024 * 1024) -> tuple[bytes, str] | None:
    """Download a publicly served Zeta CDN image safely (HTTPS + host allowlist)."""
    if not url:
        return None
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(
        host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_IMAGE_HOST_SUFFIXES
    ):
        return None

    req = urllib.request.Request(
        url,
        headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "image/*,*/*;q=0.8"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                return None
    except (urllib.error.URLError, TimeoutError, OSError):
        return None

    ext = detect_image_ext(data)
    if not ext:
        return None
    return data, ext


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    length = struct.pack(">I", len(data))
    crc = struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    return length + chunk_type + data + crc


def make_placeholder_png(width: int = 384, height: int = 384) -> bytes:
    """Generate a valid pure-Python gradient PNG placeholder (zero external dependencies)."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # filter type 0 (None)
        r = 34 + (y * 28) // max(height, 1)
        g = 38 + (y * 32) // max(height, 1)
        b = 62 + (y * 56) // max(height, 1)
        rows.extend(bytes((r, g, b)) * width)
    idat = zlib.compress(bytes(rows), level=6)
    return (
        PNG_SIGNATURE
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def inject_png_text_chunks(png_bytes: bytes, text_chunks: dict[str, str]) -> bytes:
    """Embed UTF-8/Latin-1 PNG `tEXt` chunks (e.g. `ccv3`, `chara`) cleanly before IEND."""
    if not png_bytes.startswith(PNG_SIGNATURE):
        raise ValueError("유효한 PNG 파일이 아닙니다.")

    out = bytearray(PNG_SIGNATURE)
    pos = len(PNG_SIGNATURE)
    n = len(png_bytes)
    keys_to_replace = {k.encode("latin-1") for k in text_chunks}
    inserted = False

    while pos + 8 <= n:
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        chunk_type = png_bytes[pos + 4 : pos + 8]
        data_start = pos + 8
        data_end = data_start + length
        crc_end = data_end + 4
        if crc_end > n:
            raise ValueError("손상된 PNG 청크 구조입니다.")

        chunk_data = png_bytes[data_start:data_end]
        pos = crc_end

        # Skip pre-existing ccv3/chara tEXt chunks to avoid duplicates
        if chunk_type == b"tEXt":
            nul = chunk_data.find(b"\x00")
            if nul != -1 and chunk_data[:nul] in keys_to_replace:
                continue

        if chunk_type == b"IEND" and not inserted:
            for key, val in text_chunks.items():
                payload = key.encode("latin-1") + b"\x00" + val.encode("latin-1")
                out.extend(_png_chunk(b"tEXt", payload))
            inserted = True

        out.extend(png_bytes[data_start - 8 : crc_end])

    if not inserted:
        raise ValueError("PNG에 IEND 청크가 없습니다.")
    return bytes(out)


def read_png_text_chunks(png_bytes: bytes) -> dict[str, str]:
    """Read PNG `tEXt` chunks (helper used for validation and tests)."""
    if not png_bytes.startswith(PNG_SIGNATURE):
        raise ValueError("유효한 PNG 파일이 아닙니다.")
    pos = len(PNG_SIGNATURE)
    n = len(png_bytes)
    found: dict[str, str] = {}
    while pos + 8 <= n:
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        chunk_type = png_bytes[pos + 4 : pos + 8]
        data_start = pos + 8
        data_end = data_start + length
        pos = data_end + 4
        if chunk_type == b"tEXt":
            raw = png_bytes[data_start:data_end]
            nul = raw.find(b"\x00")
            if nul != -1:
                k = raw[:nul].decode("latin-1", errors="replace")
                v = raw[nul + 1 :].decode("latin-1", errors="replace")
                found[k] = v
    return found


def export_json_bytes(plot: ZetaPlot, options: ExportOptions) -> bytes:
    """Export Character Card V3 JSON bytes."""
    card = build_character_card_v3(plot, options.convert)
    return (json.dumps(card, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def export_lorebook_bytes(plot: ZetaPlot, options: ExportOptions) -> bytes:
    """Export native RisuAI & RisuNest standalone lorebook JSON (`type: "risu"`)."""
    lb = build_risu_native_lorebook(plot, options.convert)
    return (json.dumps(lb, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def export_lorebook_v3_bytes(plot: ZetaPlot, options: ExportOptions) -> bytes:
    """Export CCv3 spec `lorebook_v3` JSON bytes (for third-party CCv3 tools)."""
    lb = build_standalone_lorebook_v3(plot, options.convert)
    return (json.dumps(lb, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def export_charx_bytes(plot: ZetaPlot, options: ExportOptions) -> bytes:
    """Export RisuAI & RisuNest native `.charx` (ZIP with `card.json` + embedded public image assets).

    Uses ASCII collision-safe archive paths matching RisuNest `charx.rs` validation
    and registers extra character portraits as `x-risu-asset` so they appear in
    RisuAI / RisuNest's Asset Gallery (`additionalAssets`).
    """
    assets: list[dict[str, str]] = []
    files_to_zip: list[tuple[str, bytes]] = []

    if options.include_image and plot.cover_image_url:
        downloaded = download_public_image(plot.cover_image_url, timeout=options.image_timeout)
        if downloaded is not None:
            img_bytes, ext = downloaded
            rel_path = f"assets/icon/images/main.{ext}"
            files_to_zip.append((rel_path, img_bytes))
            assets.append(
                {
                    "type": "icon",
                    # CCv3 SPEC_V3.md & RisuNest charx.rs literally specify `embeded://` (single 'd')
                    "uri": f"embeded://{rel_path}",
                    "name": "main",
                    "ext": ext,
                }
            )

    if options.include_image and options.include_extra_images:
        seen_urls = {plot.cover_image_url}
        asset_idx = 0
        for ch in plot.characters:
            if not ch.image_url or ch.image_url in seen_urls:
                continue
            seen_urls.add(ch.image_url)
            downloaded = download_public_image(ch.image_url, timeout=options.image_timeout)
            if downloaded is not None:
                img_bytes, ext = downloaded
                asset_idx += 1
                # Pure ASCII indexed path prevents SanitizedPathCollision in RisuNest charx.rs
                rel_path = f"assets/other/asset_{asset_idx}.{ext}"
                files_to_zip.append((rel_path, img_bytes))
                assets.append(
                    {
                        "type": "x-risu-asset",
                        "uri": f"embeded://{rel_path}",
                        "name": ch.name or f"character_{asset_idx}",
                        "ext": ext,
                    }
                )

    if not assets:
        assets.append({"type": "icon", "uri": "ccdefault:", "name": "main", "ext": "png"})

    card = build_character_card_v3(plot, options.convert, assets=assets)
    card_bytes = json.dumps(card, ensure_ascii=False, indent=2).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("card.json", card_bytes)
        for rel_path, blob in files_to_zip:
            zf.writestr(rel_path, blob)
    return buf.getvalue()


def export_png_bytes(plot: ZetaPlot, options: ExportOptions) -> tuple[bytes, bool]:
    """Export Character Card V3 + V2 backfill embedded PNG card.

    Returns ``(png_bytes, used_real_cover_image)``.
    If the remote cover image is absent or non-PNG, falls back to a clean placeholder PNG.
    """
    base_png: bytes | None = None
    used_real = False

    if options.include_image and plot.cover_image_url:
        downloaded = download_public_image(plot.cover_image_url, timeout=options.image_timeout)
        if downloaded is not None:
            img_bytes, ext = downloaded
            if ext == "png":
                base_png = img_bytes
                used_real = True
            else:
                # If Pillow is available (bundled in .exe), convert JPEG/WebP/etc. to PNG cleanly
                try:
                    from PIL import Image  # type: ignore

                    with Image.open(io.BytesIO(img_bytes)) as im:
                        buf = io.BytesIO()
                        im.convert("RGBA").save(buf, format="PNG")
                        base_png = buf.getvalue()
                        used_real = True
                except Exception:
                    pass

    if base_png is None:
        base_png = make_placeholder_png()

    card_v3 = build_character_card_v3(plot, options.convert)
    card_v2 = build_character_card_v2_backfill(card_v3)

    ccv3_b64 = base64.b64encode(
        json.dumps(card_v3, ensure_ascii=False).encode("utf-8")
    ).decode("ascii")
    chara_b64 = base64.b64encode(
        json.dumps(card_v2, ensure_ascii=False).encode("utf-8")
    ).decode("ascii")

    embedded = inject_png_text_chunks(base_png, {"ccv3": ccv3_b64, "chara": chara_b64})
    return embedded, used_real


def write_exports(
    plot: ZetaPlot,
    output_dir: str | Path,
    fmt: str,
    options: ExportOptions,
) -> list[Path]:
    """Export one or all requested formats to `output_dir` and return created file paths."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = sanitize_filename(plot.name, fallback=plot.plot_id or "zeta_character")
    written: list[Path] = []

    formats = ["charx", "png", "json", "lorebook"] if fmt == "all" else [fmt]
    for target in formats:
        if target == "charx":
            path = out_dir / f"{stem}.charx"
            path.write_bytes(export_charx_bytes(plot, options))
            written.append(path)
        elif target == "png":
            path = out_dir / f"{stem}.png"
            png_bytes, _ = export_png_bytes(plot, options)
            path.write_bytes(png_bytes)
            written.append(path)
        elif target == "json":
            path = out_dir / f"{stem}.card.v3.json"
            path.write_bytes(export_json_bytes(plot, options))
            written.append(path)
        elif target == "lorebook":
            path = out_dir / f"{stem}.lorebook.json"
            path.write_bytes(export_lorebook_bytes(plot, options))
            written.append(path)
        elif target == "lorebook-v3":
            path = out_dir / f"{stem}.lorebook.v3.json"
            path.write_bytes(export_lorebook_v3_bytes(plot, options))
            written.append(path)
        else:
            raise ValueError(f"지원하지 않는 출력 포맷입니다: {target}")

    return written
