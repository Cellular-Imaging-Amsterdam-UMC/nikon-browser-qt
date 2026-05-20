"""ND2 real pixel readers using the nd2 library."""

from __future__ import annotations

from typing import Any

import numpy as np

from .models import NikonImageContext


def _non_spatial_dims(sizes: dict, *, is_rgb: bool) -> list[str]:
    skip_dims = {"Y", "X"}
    if is_rgb:
        skip_dims.add("S")
    return [k for k in sizes.keys() if k not in skip_dims]


def _index_dims(arr, sizes: dict, *, c: int, z: int, t: int, p: int, is_rgb: bool = False) -> Any:
    """Index a dask/numpy array by named dimensions from nd2 sizes dict.

    nd2 `f.to_dask()` has shape corresponding to `f.sizes` key order,
    followed by Y, X. E.g. sizes={'P':3,'T':5,'Z':10,'C':4} → shape (3,5,10,4,Y,X).
    Returns a dask array of shape (Y, X) — a single 2D plane.
    """
    dim_order = _non_spatial_dims(sizes, is_rgb=is_rgb)
    index: list[Any] = []
    for dim in dim_order:
        if dim == "P":
            index.append(min(p, sizes[dim] - 1))
        elif dim == "T":
            index.append(min(t, sizes[dim] - 1))
        elif dim == "Z":
            index.append(min(z, sizes[dim] - 1))
        elif dim == "C":
            index.append(min(c, sizes[dim] - 1))
        else:
            index.append(0)
    index.extend([slice(None), slice(None)])
    if is_rgb:
        index.append(slice(None))
    return arr[tuple(index)]


def _index_z_stack(arr, sizes: dict, *, c: int, t: int, p: int, is_rgb: bool = False) -> Any:
    """Return a Z×Y×X slice for given c, t, p."""
    dim_order = _non_spatial_dims(sizes, is_rgb=is_rgb)
    index: list[Any] = []
    for dim in dim_order:
        if dim == "P":
            index.append(min(p, sizes[dim] - 1))
        elif dim == "T":
            index.append(min(t, sizes[dim] - 1))
        elif dim == "Z":
            index.append(slice(None))
        elif dim == "C":
            index.append(min(c, sizes[dim] - 1))
        else:
            index.append(0)
    index.extend([slice(None), slice(None)])
    if is_rgb:
        index.append(slice(None))
    return arr[tuple(index)]


def read_nikon_plane(
    context: NikonImageContext,
    *,
    z: int = 0,
    c: int = 0,
    t: int = 0,
    s: int | None = None,
) -> np.ndarray:
    """Read one 2D plane as a Y×X NumPy array."""
    import nd2

    p = s if s is not None else (context.selected_s or 0)
    with nd2.ND2File(str(context.container_path)) as f:
        arr = f.to_dask()
        sizes = dict(f.sizes)
        plane = _index_dims(arr, sizes, c=c, z=z, t=t, p=p, is_rgb=bool(getattr(f, "is_rgb", False)))
        return np.asarray(plane.compute())


def read_nikon_stack(
    context: NikonImageContext,
    *,
    c: int = 0,
    t: int = 0,
    s: int | None = None,
    progress=None,
) -> np.ndarray:
    """Read one channel/timepoint as a Z×Y×X NumPy array."""
    import nd2

    p = s if s is not None else (context.selected_s or 0)
    with nd2.ND2File(str(context.container_path)) as f:
        arr = f.to_dask()
        sizes = dict(f.sizes)
        size_z = sizes.get("Z", 1)
        is_rgb = bool(getattr(f, "is_rgb", False))
        if size_z > 1:
            stack_arr = _index_z_stack(arr, sizes, c=c, t=t, p=p, is_rgb=is_rgb)
            result = np.asarray(stack_arr.compute())
            if result.ndim == 2:
                result = result[np.newaxis]
        else:
            plane = _index_dims(arr, sizes, c=c, z=0, t=t, p=p, is_rgb=is_rgb)
            result = np.asarray(plane.compute())
            if result.ndim in (2, 3):
                result = result[np.newaxis]
        if progress is not None:
            progress(size_z, size_z)
        return result


def read_nikon_array(
    context: NikonImageContext,
    *,
    s: int | None = None,
    progress=None,
) -> np.ndarray:
    """Read a full ND2 image as T×C×Z×Y×X NumPy array."""
    import nd2

    p = s if s is not None else (context.selected_s or 0)
    with nd2.ND2File(str(context.container_path)) as f:
        arr = f.to_dask()
        sizes = dict(f.sizes)
        size_t = sizes.get("T", 1)
        size_c = sizes.get("C", 1)
        total = size_t * size_c
        done = 0
        t_stacks = []
        for ti in range(size_t):
            c_stacks = []
            for ci in range(size_c):
                stack = read_nikon_stack(context, c=ci, t=ti, s=p)
                c_stacks.append(stack)
                done += 1
                if progress is not None:
                    progress(done, total)
            t_stacks.append(np.stack(c_stacks, axis=0))
        return np.stack(t_stacks, axis=0)
