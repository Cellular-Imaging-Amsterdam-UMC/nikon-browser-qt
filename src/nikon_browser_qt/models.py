from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@dataclass
class NikonImageContext:
    """Stable description of one selected ND2 image.

    Serializable and backend-neutral. Contains enough file path and
    internal identity to reopen the image later.
    """

    name: str
    container_path: Path
    internal_path: str
    image_id: str | None
    kind: str
    size_x: int | None = None
    size_y: int | None = None
    size_z: int | None = None
    size_c: int | None = None
    size_t: int | None = None
    size_s: int | None = None
    pixel_size_x_um: float | None = None
    pixel_size_y_um: float | None = None
    pixel_size_z_um: float | None = None
    selected_s: int | None = None
    channel_names: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.container_path = Path(self.container_path)

    def open(self) -> "NikonImageHandle":
        return NikonImageHandle(self)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["container_path"] = str(self.container_path)
        return _json_safe(data)


class NikonImageHandle:
    """Thin image handle that delegates pixel work to the nd2 pixel backend."""

    def __init__(self, context: NikonImageContext) -> None:
        self.context = context

    def read_thumbnail(self, max_size: int = 512):
        from .nikon_gateway import NikonGateway

        return NikonGateway().read_thumbnail(self.context, max_size=max_size)

    def read_plane(self, z: int = 0, c: int = 0, t: int = 0, s: int | None = None):
        from .nikon_gateway import NikonGateway

        return NikonGateway().read_plane(self.context, z=z, c=c, t=t, s=s)

    def read_stack(self, c: int = 0, t: int = 0, s: int | None = None, progress=None):
        from .nikon_pixels import read_nikon_stack

        return read_nikon_stack(self.context, c=c, t=t, s=s, progress=progress)

    def read_array(self, s: int | None = None):
        from .nikon_gateway import NikonGateway

        return NikonGateway().read_array(self.context, s=s)
