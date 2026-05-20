from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from .models import NikonImageContext


def pick(metadata: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = metadata.get(key)
        if value is not None:
            return value
    return default


def as_int(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(float(value))
    except (TypeError, ValueError):
        return None


def as_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def context_from_nikon_metadata(
    *,
    name: str,
    container_path: Path,
    internal_path: str,
    image_id: str | None,
    kind: str,
    metadata: dict[str, Any],
) -> NikonImageContext:
    sizes = metadata.get("sizes") or {}
    return NikonImageContext(
        name=name,
        container_path=container_path,
        internal_path=internal_path,
        image_id=image_id,
        kind=kind,
        size_x=as_int(sizes.get("X") or metadata.get("size_x")),
        size_y=as_int(sizes.get("Y") or metadata.get("size_y")),
        size_z=as_int(sizes.get("Z") or metadata.get("size_z") or 1),
        size_c=as_int(sizes.get("C") or metadata.get("size_c") or 1),
        size_t=as_int(sizes.get("T") or metadata.get("size_t") or 1),
        size_s=as_int(sizes.get("P") or metadata.get("size_s") or 1),
        pixel_size_x_um=as_float(metadata.get("pixel_size_x_um")),
        pixel_size_y_um=as_float(metadata.get("pixel_size_y_um")),
        pixel_size_z_um=as_float(metadata.get("pixel_size_z_um")),
        channel_names=[ch.get("name", f"Ch{i+1}") for i, ch in enumerate(metadata.get("channels") or [])],
        metadata=metadata,
    )


def metadata_rows(metadata: dict[str, Any]) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for key in sorted(metadata):
        value = metadata[key]
        if isinstance(value, (dict, list)):
            text = repr(value)
        else:
            text = "" if value is None else str(value)
        rows.append((str(key), text))
    return rows


def format_metadata_summary(metadata: dict[str, Any]) -> str:
    """Return a compact metadata summary for the browser dialog text box."""

    name = metadata.get("name") or metadata.get("experiment_name") or "(unnamed)"
    sizes = metadata.get("sizes") or {}

    xs = sizes.get("X") or metadata.get("size_x")
    ys = sizes.get("Y") or metadata.get("size_y")
    zs = sizes.get("Z") or metadata.get("size_z")
    ts = sizes.get("T") or metadata.get("size_t")
    cs = sizes.get("C") or metadata.get("size_c")
    ss = sizes.get("P") or metadata.get("size_s")

    dims_parts = []
    if xs and ys:
        dims_parts.append(f"{xs} x {ys}")
    if zs and as_int(zs) and as_int(zs) > 1:
        dims_parts.append(f"Z={zs}")
    if ts and as_int(ts) and as_int(ts) > 1:
        dims_parts.append(f"T={ts}")
    if cs:
        dims_parts.append(f"C={cs}")
    if ss and as_int(ss) and as_int(ss) > 1:
        dims_parts.append(f"S={ss}")

    vx = as_float(metadata.get("pixel_size_x_um"))
    vy = as_float(metadata.get("pixel_size_y_um"))
    vz = as_float(metadata.get("pixel_size_z_um"))

    def fmt2(value: Any) -> str:
        try:
            return f"{float(value):.2f}"
        except (TypeError, ValueError):
            return str(value)

    scale_parts = []
    if vx:
        scale_parts.append(f"X={fmt2(vx)} um")
    if vy:
        scale_parts.append(f"Y={fmt2(vy)} um")
    if vz:
        scale_parts.append(f"Z={fmt2(vz)} um")

    bits = metadata.get("bits")
    pixel_type = f"{bits}-bit" if bits else None

    lines = [f"Name: {name}"]

    date_text = _format_datetime(metadata.get("experiment_datetime"))
    if date_text:
        lines.append(f"Date: {date_text}")

    fov_size = _format_fov_size_um2(xs, ys, vx, vy)
    image_size = _format_image_size(xs, ys, zs, ts, cs, bits)

    lines.extend(
        [
            f"Dimensions: {'  '.join(dims_parts)}" if dims_parts else "Dimensions: (n/a)",
            f"Pixel size: {', '.join(scale_parts)}" if scale_parts else "Pixel size: (n/a)",
            f"FOV size: {fov_size}" if fov_size else "FOV size: (n/a)",
            f"Image size: {image_size}" if image_size else "Image size: (n/a)",
            f"Pixel type: {pixel_type}" if pixel_type else "Pixel type: (n/a)",
        ]
    )

    experiment = metadata.get("experiment_name")
    if experiment:
        # Show only the first line of the experiment description (nd2 text_info can be verbose)
        first_line = str(experiment).splitlines()[0].strip()
        if first_line:
            lines.append(f"Experiment: {first_line}")
    return "\n".join(lines)


def _format_fov_size_um2(xs: Any, ys: Any, vx: Any, vy: Any) -> str | None:
    size_x = as_int(xs)
    size_y = as_int(ys)
    pixel_x = as_float(vx)
    pixel_y = as_float(vy)
    if not size_x or not size_y or not pixel_x or not pixel_y:
        return None
    return f"{_format_decimal(size_x * pixel_x * size_y * pixel_y)} um^2"


def _format_image_size(xs: Any, ys: Any, zs: Any, ts: Any, cs: Any, bits: Any) -> str | None:
    size_x = as_int(xs)
    size_y = as_int(ys)
    size_z = as_int(zs) or 1
    size_t = as_int(ts) or 1
    size_c = as_int(cs) or 1
    bit_depth = as_int(bits) or 8
    if not size_x or not size_y:
        return None
    bytes_per_plane = (bit_depth + 7) // 8
    byte_count = size_x * size_y * size_z * size_t * size_c * bytes_per_plane
    return _format_byte_size(byte_count)


def _format_byte_size(byte_count: int) -> str:
    if byte_count >= 1_000_000_000:
        return f"{byte_count / 1_000_000_000:.2f} GB"
    return f"{byte_count / 1_000_000:.1f} MB"


def _format_decimal(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _format_datetime(value: Any) -> str | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        pretty = raw.replace("T", " ")
        if "." in pretty:
            pretty = pretty.split(".", 1)[0]
        for sep in ("+", "-"):
            pos = pretty.find(sep, 10)
            if pos != -1:
                pretty = pretty[:pos]
                break
        return pretty
