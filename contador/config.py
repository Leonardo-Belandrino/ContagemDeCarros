"""Leitura do YAML de configuração de uma cena (vídeo + portais + modelo)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .gates import Gate

# Classes COCO consideradas veículo
VEHICLE_CLASSES = {2: "carro", 3: "moto", 5: "ônibus", 7: "caminhão"}


@dataclass
class SceneConfig:
    name: str
    video: Path
    gates: list[Gate]
    model: str = "yolo11m.pt"
    imgsz: int = 960           # lado da janela ampliada que entra na rede
    window: int = 480          # lado da janela do chão analisada em volta de cada portal (px)
    conf: float = 0.25
    classes: list[int] = field(default_factory=lambda: list(VEHICLE_CLASSES))
    tracker: Path | None = None
    stabilize: bool = True
    stabilize_every: int = 3
    margin: float = 6.0
    min_frames: int = 3
    min_motion: float = 25.0   # px; abaixo disso o veículo é tratado como estacionado (só para desenho)
    link_band: float = 30.0    # ID novo nascido a esta distância do portal pode herdar um ID recente...
    link_radius: float = 40.0  # ...que estava a no máximo esta distância...
    link_gap: int = 15         # ...e foi visto há no máximo estes quadros
    groundtruth: Path | None = None
    source: Path | None = None


def _resolve(base: Path, p: str | None) -> Path | None:
    if p is None:
        return None
    q = Path(p)
    return q if q.is_absolute() else (base / q).resolve()


def load(path: str | Path) -> SceneConfig:
    path = Path(path).resolve()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    base = path.parent
    gates = [
        Gate(
            id=g["id"],
            name=g.get("name", g["id"]),
            a=tuple(g["line"][0]),
            b=tuple(g["line"][1]),
            inside=tuple(g["inside"]),
            allow=tuple(g.get("allow", ["in", "out"])),
            color=tuple(g.get("color", [0, 200, 255])),
        )
        for g in raw["gates"]
    ]
    det = raw.get("detector", {})
    cnt = raw.get("counting", {})
    return SceneConfig(
        name=raw.get("name", path.stem),
        video=_resolve(base, raw["video"]),
        gates=gates,
        model=det.get("model", "yolo11m.pt"),
        imgsz=det.get("imgsz", 960),
        window=det.get("window", 480),
        conf=det.get("conf", 0.25),
        classes=det.get("classes", list(VEHICLE_CLASSES)),
        tracker=_resolve(base, det.get("tracker")),
        stabilize=raw.get("stabilize", True),
        stabilize_every=max(1, int(raw.get("stabilize_every", 3))),
        margin=cnt.get("margin", 6.0),
        min_frames=cnt.get("min_frames", 3),
        min_motion=cnt.get("min_motion", 25.0),
        link_band=cnt.get("link_band", 30.0),
        link_radius=cnt.get("link_radius", 40.0),
        link_gap=cnt.get("link_gap", 15),
        groundtruth=_resolve(base, raw.get("groundtruth")),
        source=path,
    )
