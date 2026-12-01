"""Portais de contagem: um segmento de reta + qual lado é "dentro" do estacionamento.

Toda a geometria aqui está no sistema de coordenadas do quadro de referência
(o primeiro quadro, depois da estabilização), então a câmera pode derivar sem
que os portais "andem" em relação ao chão.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Gate:
    id: str
    name: str
    a: tuple[float, float]
    b: tuple[float, float]
    inside: tuple[float, float]          # um ponto qualquer dentro do estacionamento
    allow: tuple[str, ...] = ("in", "out")
    color: tuple[int, int, int] = (0, 200, 255)  # BGR

    def __post_init__(self) -> None:
        a, b = np.asarray(self.a, float), np.asarray(self.b, float)
        d = b - a
        self._a = a
        self._len = float(np.hypot(*d))
        if self._len < 1:
            raise ValueError(f"portal {self.id!r}: segmento degenerado")
        self._u = d / self._len                     # direção ao longo do portal
        self._n = np.array([-self._u[1], self._u[0]])  # normal unitária
        # orienta a normal para apontar para dentro
        if np.dot(np.asarray(self.inside, float) - a, self._n) < 0:
            self._n = -self._n

    def signed_distance(self, p) -> float:
        """> 0 do lado de dentro, < 0 do lado de fora (em pixels)."""
        return float(np.dot(np.asarray(p, float) - self._a, self._n))

    def along(self, p) -> float:
        """Posição ao longo do portal: 0 em `a`, 1 em `b`."""
        return float(np.dot(np.asarray(p, float) - self._a, self._u)) / self._len


@dataclass
class Crossing:
    gate: str
    direction: str      # "in" | "out"
    track_id: int
    frame: int
    allowed: bool       # False = sentido proibido (ex.: "saída" pela entrada só-de-entrada)


@dataclass
class _TrackState:
    side: int = 0                    # -1 fora, +1 dentro, 0 desconhecido
    side_since: int = 0              # quadros consecutivos do lado atual
    last_point: np.ndarray | None = None
    pending: tuple[str, int] | None = None   # travessia aguardando confirmação: (sentido, quadro)
    counted: set = field(default_factory=set)


class GateCounter:
    """Detecta travessias com histerese.

    - `margin`: zona morta em volta da linha (px). Dentro dela o lado não muda,
      então tremida da caixa/estabilização não gera contagem dupla.
    - `min_frames`: o carro precisa ter ficado esse número de quadros do lado
      de origem antes de cruzar (descarta IDs que nascem em cima da linha) E
      esse mesmo número do lado de destino depois (descarta tremida que vai e
      volta). A travessia é registrada com o quadro em que cruzou de fato.
    - `pad`: tolerância nas pontas do segmento (fração do comprimento).
    - Cada (veículo, portal, sentido) conta no máximo uma vez.
    - Trilha fragmentada: se um ID NOVO nasce a menos de `link_band` px do
      portal, e existe um ID visto nos últimos `link_gap` quadros a menos de
      `link_radius` px dali, o novo herda o histórico do antigo e os dois
      passam a dividir o registro de contagem. Acontece quando o rastreador
      perde o carro justo na linha (sombra, placa, árvore) e o detector o
      "reencontra" com outro ID.
    """

    def __init__(self, gates: list[Gate], margin: float = 6.0, min_frames: int = 3, pad: float = 0.15,
                 link_band: float = 30.0, link_radius: float = 40.0, link_gap: int = 15):
        self.gates = gates
        self.margin = margin
        self.min_frames = min_frames
        self.pad = pad
        self.link_band = link_band
        self.link_radius = link_radius
        self.link_gap = link_gap
        self._state: dict[tuple[int, str], _TrackState] = {}
        self._last: dict[int, tuple[int, np.ndarray]] = {}   # id -> (quadro, ponto) da última aparição
        self.links: list[tuple[int, int, int]] = []           # (novo, antigo, quadro), para depuração

    def _maybe_link(self, tid: int, p: np.ndarray, frame: int) -> None:
        """ID novo nascido em cima do portal: copia o histórico do ID recente mais próximo.

        Copia (não compartilha) lado/contagem de quadros/último ponto, porque os
        dois IDs podem continuar vivos por alguns quadros com caixas diferentes
        no mesmo carro (ex.: um na traseira, outro no carro inteiro) e, se
        dividissem o mesmo estado, um desfaria a travessia do outro. O conjunto
        do que já foi contado é COMPARTILHADO: o carro conta uma vez só.
        """
        near_gate = any(abs(g.signed_distance(p)) <= self.link_band
                        and -self.pad <= g.along(p) <= 1 + self.pad for g in self.gates)
        if not near_gate:
            return
        best, best_d = None, self.link_radius
        for other, (f, q) in self._last.items():
            if other == tid or frame - f > self.link_gap:
                continue
            d = float(np.hypot(*(q - p)))
            if d <= best_d:
                best, best_d = other, d
        if best is None:
            return
        self.links.append((tid, best, frame))
        for g in self.gates:
            src = self._state.setdefault((best, g.id), _TrackState())
            self._state[(tid, g.id)] = _TrackState(
                side=src.side, side_since=src.side_since,
                last_point=None if src.last_point is None else src.last_point.copy(),
                pending=src.pending, counted=src.counted)

    def update(self, track_id: int, point, frame: int) -> list[Crossing]:
        p = np.asarray(point, float)
        if track_id not in self._last:
            self._maybe_link(track_id, p, frame)
        self._last[track_id] = (frame, p)
        if frame % 300 == 0:  # vídeo longo: esquece IDs que sumiram há muito tempo
            self._last = {k: v for k, v in self._last.items() if frame - v[0] <= 10 * self.link_gap}
        out: list[Crossing] = []
        for g in self.gates:
            st = self._state.setdefault((track_id, g.id), _TrackState())
            d = g.signed_distance(p)
            side = 1 if d > self.margin else -1 if d < -self.margin else 0
            if side == 0:
                continue  # na zona morta: não decide nada, só espera
            if st.side == 0:
                st.side, st.side_since, st.last_point = side, 1, p
                continue
            if side == st.side:
                st.side_since += 1
                st.last_point = p
            else:
                # mudou de lado: uma travessia pendente na direção oposta é tremida, cancela
                st.pending = None
                prev = st.last_point
                d0 = g.signed_distance(prev)
                hit = prev + d0 / (d0 - d) * (p - prev)
                crossed_segment = -self.pad <= g.along(hit) <= 1 + self.pad
                direction = "in" if side > 0 else "out"
                if crossed_segment and st.side_since >= self.min_frames and direction not in st.counted:
                    st.pending = (direction, frame)
                st.side, st.side_since, st.last_point = side, 1, p
            if st.pending and st.side_since >= self.min_frames:
                direction, f0 = st.pending
                st.pending = None
                if direction not in st.counted:  # outro fragmento do mesmo carro pode ter contado antes
                    st.counted.add(direction)
                    out.append(Crossing(g.id, direction, track_id, f0, direction in g.allow))
        return out
