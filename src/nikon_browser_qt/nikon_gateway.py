"""ND2 path scanning and backend adapter using the nd2 library."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .metadata import context_from_nikon_metadata
from .models import NikonImageContext

ND2_EXTENSIONS = {".nd2"}


def _as_uint8_rgb(arr: np.ndarray) -> np.ndarray:
    rgb = np.asarray(arr)
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        raise ValueError(f"Expected an RGB image, got shape {rgb.shape}")
    rgb = rgb[..., :3]
    if rgb.dtype == np.uint8:
        return np.ascontiguousarray(rgb)

    rgb_float = rgb.astype(np.float64, copy=False)
    lo = np.percentile(rgb_float, 0.1, axis=(0, 1), keepdims=True)
    hi = np.percentile(rgb_float, 99.9, axis=(0, 1), keepdims=True)
    hi = np.where(hi <= lo, lo + 1.0, hi)
    rgb_float = np.clip((rgb_float - lo) / (hi - lo), 0.0, 1.0)
    return np.ascontiguousarray((rgb_float * 255).astype(np.uint8))


@dataclass
class NikonTreeNode:
    name: str
    kind: str
    path: Path | None = None
    internal_path: str = ""
    image_id: str | None = None
    context: NikonImageContext | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    metadata_loaded: bool = False
    warning: str | None = None
    children: list["NikonTreeNode"] = field(default_factory=list)

    @property
    def is_image(self) -> bool:
        return self.context is not None


class NikonGateway:
    """Scan directories for .nd2 files and provide metadata/pixel access."""

    def scan_roots(self, roots: Iterable[str | Path] | None = None) -> list[NikonTreeNode]:
        paths = [Path(p).expanduser() for p in roots] if roots else [Path.cwd()]
        nodes: list[NikonTreeNode] = []
        for path in paths:
            nodes.extend(self.scan_path(path))
        return nodes

    def scan_path(self, path: str | Path) -> list[NikonTreeNode]:
        root = Path(path).expanduser()
        if root.is_dir():
            return [self._scan_directory(root)]
        if root.is_file() and root.suffix.lower() in ND2_EXTENSIONS:
            return [self.container_node(root)]
        if not root.exists():
            return [
                NikonTreeNode(
                    name=root.name or str(root),
                    kind="warning",
                    path=root,
                    warning=f"Path does not exist: {root}",
                )
            ]
        return []

    def _scan_directory(self, path: Path) -> NikonTreeNode:
        node = NikonTreeNode(name=path.name or str(path), kind="folder", path=path)
        try:
            entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError as exc:
            node.warning = str(exc)
            return node

        for child in entries:
            if child.is_dir():
                node.children.append(self._scan_directory(child))
            elif child.suffix.lower() in ND2_EXTENSIONS:
                node.children.append(self.container_node(child))
        return node

    def container_node(self, path: str | Path) -> NikonTreeNode:
        container = Path(path)
        node = NikonTreeNode(
            name=container.name,
            kind="container",
            path=container,
            internal_path=container.name,
        )
        metadata = self._read_nikon_metadata_lightweight(container)
        image_name = metadata.get("name") or container.stem
        child = NikonTreeNode(
            name=image_name,
            kind="nd2-image",
            path=container,
            internal_path=f"{container.name}/{image_name}",
            image_id=container.stem,
            context=context_from_nikon_metadata(
                name=image_name,
                container_path=container,
                internal_path=f"{container.name}/{image_name}",
                image_id=container.stem,
                kind="nd2-image",
                metadata=metadata,
            ),
            metadata=metadata,
            metadata_loaded=False,
        )
        node.children = [child]
        return node

    def hydrate_image_node(self, node: NikonTreeNode) -> NikonImageContext | None:
        if node.context is None:
            return None
        if node.metadata_loaded:
            return node.context
        if node.path is None:
            node.metadata_loaded = True
            return node.context

        metadata = self._read_nikon_metadata_full(node.path)
        node.metadata = metadata
        node.metadata_loaded = True
        node.context = context_from_nikon_metadata(
            name=node.name,
            container_path=node.context.container_path,
            internal_path=node.internal_path,
            image_id=node.image_id,
            kind=node.kind,
            metadata=metadata,
        )
        return node.context

    def _read_nikon_metadata_lightweight(self, path: Path) -> dict[str, Any]:
        """Read minimal metadata needed to populate the tree quickly."""
        try:
            import nd2

            with nd2.ND2File(str(path)) as f:
                sizes = dict(f.sizes)
                try:
                    voxel = f.voxel_size()
                    px_x = float(voxel.x) if voxel else None
                    px_y = float(voxel.y) if voxel else None
                    px_z = float(voxel.z) if voxel else None
                except Exception:
                    px_x = px_y = px_z = None

                channels: list[dict[str, Any]] = []
                try:
                    meta = f.metadata
                    if meta and meta.channels:
                        for ch in meta.channels:
                            rgb = getattr(ch.channel, "colorRGB", None)
                            if rgb is not None:
                                r = (int(rgb) >> 16) & 0xFF
                                g = (int(rgb) >> 8) & 0xFF
                                b = int(rgb) & 0xFF
                                color: tuple[int, int, int] | None = (r, g, b)
                            else:
                                em = getattr(ch.channel, "emissionLambdaNm", None)
                                color = _wavelength_to_rgb(em) if em else None
                            channels.append({"name": ch.channel.name, "color": color, "active": True})
                except Exception:
                    pass

                try:
                    attrs = f.attributes
                    bits = getattr(attrs, "bitsPerComponentSignificant", None) or getattr(
                        attrs, "bitsPerComponentInMemory", None
                    )
                except Exception:
                    bits = None

                return {
                    "name": path.stem,
                    "sizes": sizes,
                    "size_x": sizes.get("X"),
                    "size_y": sizes.get("Y"),
                    "size_z": sizes.get("Z", 1),
                    "size_c": sizes.get("C", 1),
                    "size_t": sizes.get("T", 1),
                    "size_s": sizes.get("P", 1),
                    "pixel_size_x_um": px_x,
                    "pixel_size_y_um": px_y,
                    "pixel_size_z_um": px_z,
                    "is_rgb": bool(getattr(f, "is_rgb", False)),
                    "channels": channels,
                    "bits": bits,
                    "filetype": ".nd2",
                }
        except Exception as exc:
            return {"name": path.stem, "warning": str(exc), "filetype": ".nd2"}

    def _read_nikon_metadata_full(self, path: Path) -> dict[str, Any]:
        """Read complete metadata including channel colors and text info."""
        try:
            import nd2

            with nd2.ND2File(str(path)) as f:
                sizes = dict(f.sizes)
                try:
                    voxel = f.voxel_size()
                    px_x = float(voxel.x) if voxel else None
                    px_y = float(voxel.y) if voxel else None
                    px_z = float(voxel.z) if voxel else None
                except Exception:
                    px_x = px_y = px_z = None

                channels: list[dict[str, Any]] = []
                try:
                    meta = f.metadata
                    if meta and meta.channels:
                        for ch in meta.channels:
                            rgb = getattr(ch.channel, "colorRGB", None)
                            if rgb is not None:
                                r = (int(rgb) >> 16) & 0xFF
                                g = (int(rgb) >> 8) & 0xFF
                                b = int(rgb) & 0xFF
                                color: tuple[int, int, int] | None = (r, g, b)
                            else:
                                em = getattr(ch.channel, "emissionLambdaNm", None)
                                color = _wavelength_to_rgb(em) if em else None
                            channels.append(
                                {
                                    "name": ch.channel.name,
                                    "color": color,
                                    "active": True,
                                }
                            )
                except Exception:
                    pass

                try:
                    attrs = f.attributes
                    bits = getattr(attrs, "bitsPerComponentSignificant", None) or getattr(
                        attrs, "bitsPerComponentInMemory", None
                    )
                except Exception:
                    bits = None

                text_info: dict[str, Any] = {}
                try:
                    text_info = dict(f.text_info or {})
                except Exception:
                    pass

                experiment_datetime = text_info.get("date") or text_info.get("captureDate")

                return {
                    "name": path.stem,
                    "experiment_name": text_info.get("description") or text_info.get("experimenterName"),
                    "experiment_datetime": experiment_datetime,
                    "sizes": sizes,
                    "size_x": sizes.get("X"),
                    "size_y": sizes.get("Y"),
                    "size_z": sizes.get("Z", 1),
                    "size_c": sizes.get("C", 1),
                    "size_t": sizes.get("T", 1),
                    "size_s": sizes.get("P", 1),
                    "pixel_size_x_um": px_x,
                    "pixel_size_y_um": px_y,
                    "pixel_size_z_um": px_z,
                    "is_rgb": bool(getattr(f, "is_rgb", False)),
                    "channels": channels,
                    "bits": bits,
                    "text_info": text_info,
                    "filetype": ".nd2",
                }
        except Exception as exc:
            return {"name": path.stem, "warning": str(exc), "filetype": ".nd2"}

    def read_thumbnail(self, context: NikonImageContext, max_size: int = 512) -> np.ndarray:
        """Read a preview thumbnail as an RGB numpy array (H×W×3)."""
        try:
            import nd2
            from .nikon_pixels import _index_dims

            with nd2.ND2File(str(context.container_path)) as f:
                arr = f.to_dask()
                sizes = dict(f.sizes)
                size_c = sizes.get("C", 1)
                is_rgb = bool(getattr(f, "is_rgb", False))
                p = context.selected_s or 0
                t = 0
                z_mid = max((sizes.get("Z", 1) - 1) // 2, 0)

                if is_rgb:
                    rgb_plane = _index_dims(arr, sizes, c=0, z=z_mid, t=t, p=p, is_rgb=True).compute()
                    rgb = _as_uint8_rgb(rgb_plane)
                else:
                    planes = []
                    _DEFAULT_COLORS = [
                        (0, 255, 0), (255, 0, 255), (0, 255, 255),
                        (255, 0, 0), (0, 0, 255), (255, 255, 0),
                    ]
                    channels = context.metadata.get("channels") or []
                    for c in range(max(size_c, 1)):
                        plane = _index_dims(arr, sizes, c=c, z=z_mid, t=t, p=p).compute()
                        plane = np.asarray(plane, dtype=np.float64)
                        lo, hi = np.percentile(plane, [0.1, 99.9])
                        if hi <= lo:
                            hi = lo + 1.0
                        norm = np.clip((plane - lo) / (hi - lo), 0.0, 1.0)
                        ch_meta = channels[c] if c < len(channels) else {}
                        color = ch_meta.get("color") or _DEFAULT_COLORS[c % len(_DEFAULT_COLORS)]
                        if color is None:
                            color = _DEFAULT_COLORS[c % len(_DEFAULT_COLORS)]
                        planes.append((norm, color))

                    if not planes:
                        return np.zeros((64, 64, 3), dtype=np.uint8)

                    h, w = planes[0][0].shape[:2]
                    canvas = np.zeros((h, w, 3), dtype=np.float64)
                    for norm, (cr, cg, cb) in planes:
                        canvas[..., 0] += norm * (cr / 255.0)
                        canvas[..., 1] += norm * (cg / 255.0)
                        canvas[..., 2] += norm * (cb / 255.0)
                    np.clip(canvas, 0.0, 1.0, out=canvas)
                    rgb = (canvas * 255).astype(np.uint8)

                # Downscale if needed
                h, w = rgb.shape[:2]
                if max(h, w) > max_size:
                    scale = max_size / max(h, w)
                    new_h = max(1, int(h * scale))
                    new_w = max(1, int(w * scale))
                    try:
                        import cv2
                        rgb = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_AREA)
                    except ImportError:
                        pass
                return np.ascontiguousarray(rgb)
        except Exception:
            return np.zeros((64, 64, 3), dtype=np.uint8)

    def read_plane(
        self,
        context: NikonImageContext,
        z: int = 0,
        c: int = 0,
        t: int = 0,
        s: int | None = None,
    ) -> np.ndarray:
        from .nikon_pixels import read_nikon_plane

        return read_nikon_plane(context, z=z, c=c, t=t, s=s)

    def read_array(self, context: NikonImageContext, s: int | None = None) -> np.ndarray:
        from .nikon_pixels import read_nikon_array

        return read_nikon_array(context, s=s)

    @staticmethod
    def _ignore_name(name: str) -> bool:
        low = name.lower()
        return low.startswith(".") or low.endswith(".tmp")


def _wavelength_to_rgb(nm: float) -> tuple[int, int, int]:
    """Convert emission wavelength to an approximate RGB color."""
    nm = float(nm)
    if nm < 380:
        return (120, 0, 180)
    if nm < 450:
        r = int(((450 - nm) / 70) * 120)
        return (r, 0, 180)
    if nm < 490:
        g = int(((nm - 450) / 40) * 200)
        return (0, g, 255)
    if nm < 510:
        b = int(((510 - nm) / 20) * 255)
        return (0, 220, b)
    if nm < 580:
        r = int(((nm - 510) / 70) * 255)
        return (r, 220, 0)
    if nm < 645:
        g = int(((645 - nm) / 65) * 220)
        return (255, g, 0)
    if nm <= 750:
        return (200, 0, 0)
    return (100, 0, 0)
