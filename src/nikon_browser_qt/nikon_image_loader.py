"""ND2 image provider helpers for the Qt viewer."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

import numpy as np
from PyQt6.QtGui import QImage

from .models import NikonImageContext

_DEFAULT_COLORS = [
    (0, 255, 0),
    (255, 0, 255),
    (0, 255, 255),
    (255, 0, 0),
    (0, 0, 255),
    (255, 255, 0),
]


def get_context_metadata(context: NikonImageContext) -> dict[str, Any]:
    size_c = context.size_c or len(context.channel_names) or 1
    channels_meta = context.metadata.get("channels") or []
    channels = []
    for idx in range(max(size_c, 1)):
        name = context.channel_names[idx] if idx < len(context.channel_names) else f"Ch{idx + 1}"
        ch_data = channels_meta[idx] if idx < len(channels_meta) else {}
        color = ch_data.get("color")
        channels.append(
            {
                "name": name,
                "index": idx,
                "color": color or _DEFAULT_COLORS[idx % len(_DEFAULT_COLORS)],
                "active": True,
                "window_start": None,
                "window_end": None,
            }
        )
    return {
        "name": context.name,
        "id": context.image_id,
        "container_path": str(context.container_path),
        "internal_path": context.internal_path,
        "size_x": context.size_x,
        "size_y": context.size_y,
        "size_z": context.size_z or 1,
        "size_c": max(size_c, 1),
        "size_t": context.size_t or 1,
        "size_s": context.size_s or 1,
        "selected_s": context.selected_s,
        "is_rgb": bool(context.metadata.get("is_rgb")),
        "pixel_type": f"{context.metadata.get('bits', 16)}-bit",
        "pixel_size_x": context.pixel_size_x_um,
        "pixel_size_y": context.pixel_size_y_um,
        "pixel_size_z": context.pixel_size_z_um,
        "channels": channels,
        "source_metadata": context.metadata,
    }


class NikonPreviewPlaneProvider:
    """Plane provider for the ND2 viewer.

    Keeps an nd2.ND2File open for the lifetime of the provider and uses
    its dask array for lazy plane access.
    """

    def __init__(self, context: NikonImageContext, max_cache_items: int = 64) -> None:
        import nd2

        self.context = context
        self._meta = get_context_metadata(context)
        self._cache: OrderedDict[tuple[int, int, int, int], np.ndarray] = OrderedDict()
        self._max_cache_items = max_cache_items
        self._f = nd2.ND2File(str(context.container_path))
        self._dask = self._f.to_dask()
        self._sizes = dict(self._f.sizes)
        self._is_rgb = bool(getattr(self._f, "is_rgb", False) or self._meta.get("is_rgb"))

    @property
    def metadata(self) -> dict[str, Any]:
        return self._meta

    def get_plane(self, c: int, z: int, t: int = 0, s: int | None = None) -> np.ndarray:
        from .nikon_pixels import _index_dims

        resolved_s = self.context.selected_s if s is None else s
        p = int(resolved_s or 0)
        key = (c, z, t, p)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]

        try:
            plane = _index_dims(self._dask, self._sizes, c=c, z=z, t=t, p=p, is_rgb=self._is_rgb)
            arr = np.asarray(plane.compute())
        except Exception:
            arr = self._placeholder_plane()
        return self._remember(key, arr)

    def get_stack(self, c: int, t: int = 0, s: int | None = None, progress=None) -> np.ndarray:
        from .nikon_pixels import _index_z_stack

        resolved_s = self.context.selected_s if s is None else s
        p = int(resolved_s or 0)
        size_z = max(int(self._meta.get("size_z") or 1), 1)

        if size_z > 1:
            try:
                stack_arr = _index_z_stack(self._dask, self._sizes, c=c, t=t, p=p, is_rgb=self._is_rgb)
                result = np.asarray(stack_arr.compute())
                if result.ndim == 2:
                    result = result[np.newaxis]
                return result
            except Exception:
                pass

        # Fallback: fetch planes one by one
        planes = []
        for z in range(size_z):
            planes.append(self.get_plane(c, z, t, s=s))
            if progress is not None:
                progress(z + 1, size_z)
        return np.stack(planes, axis=0)

    def close(self) -> None:
        try:
            self._f.close()
        except Exception:
            pass

    def _placeholder_plane(self) -> np.ndarray:
        width = int(self._meta.get("size_x") or 512)
        height = int(self._meta.get("size_y") or 384)
        width = max(64, min(width, 1024))
        height = max(64, min(height, 768))
        y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
        x = np.linspace(0, 1, width, dtype=np.float32)[None, :]
        return np.broadcast_to(y * 120 + x * 60, (height, width)).astype(np.uint16)

    def _remember(self, key: tuple[int, int, int, int], arr: np.ndarray) -> np.ndarray:
        self._cache[key] = arr
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_cache_items:
            self._cache.popitem(last=False)
        return arr
