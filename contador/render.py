"""Desenho do vídeo anotado (caixas, rastros, portais e placar)."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .gates import Gate


def _font(size: int):
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


class Renderer:
    def __init__(self, gates: list[Gate], fps: float, windows: list[np.ndarray] | None = None):
        self.gates = gates
        self.fps = fps
        self.windows = windows or []
        self.f_big = _font(26)
        self.f_mid = _font(20)
        self.f_small = _font(16)
        self.flash: dict[str, int] = {}  # gate id -> quadros restantes de destaque

    def mark(self, gate_id: str, frames: int = 18) -> None:
        self.flash[gate_id] = frames

    def draw(self, frame, to_frame, tracks, counts, frame_idx: int, shift) -> np.ndarray:
        img = frame
        # --- janelas analisadas (tracejado discreto)
        for rect in self.windows:
            pts = to_frame(rect).astype(int)
            for k in range(4):
                p, q = pts[k], pts[(k + 1) % 4]
                n = max(1, int(np.hypot(*(q - p)) // 14))
                for j in range(0, n, 2):
                    a = p + (q - p) * j / n
                    b = p + (q - p) * min(j + 1, n) / n
                    cv2.line(img, tuple(a.astype(int)), tuple(b.astype(int)), (30, 30, 30), 5, cv2.LINE_AA)
                    cv2.line(img, tuple(a.astype(int)), tuple(b.astype(int)), (245, 245, 245), 2, cv2.LINE_AA)
            cv2.putText(img, "area analisada", tuple((pts[3] + [6, -8]).astype(int)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(img, "area analisada", tuple((pts[3] + [6, -8]).astype(int)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (235, 235, 235), 1, cv2.LINE_AA)
        # --- portais
        for g in self.gates:
            a, b = to_frame([g.a, g.b]).astype(int)
            hot = self.flash.get(g.id, 0) > 0
            col = (255, 255, 255) if hot else g.color
            cv2.line(img, tuple(a), tuple(b), (0, 0, 0), 9 if hot else 7, cv2.LINE_AA)
            cv2.line(img, tuple(a), tuple(b), col, 5 if hot else 3, cv2.LINE_AA)
            # seta indicando o sentido "entrada"
            mid = (a + b) / 2
            # normal no referencial; a rotação do drone é desprezível para desenhar a seta
            tip = (mid + g._n * 28).astype(int)
            cv2.arrowedLine(img, tuple(mid.astype(int)), tuple(tip), col, 2, cv2.LINE_AA, tipLength=0.4)
        for k in list(self.flash):
            self.flash[k] -= 1
            if self.flash[k] <= 0:
                del self.flash[k]

        # --- veículos em movimento
        for (_, tid), tr in tracks.items():
            if not tr["visible"] or not tr["moving"]:
                continue
            bx = to_frame(tr["box"].reshape(2, 2))  # caixa está no referencial do chão
            x1, y1, x2, y2 = bx.reshape(-1).astype(int)
            col = tr["color"]
            if len(tr["trail"]) > 1:
                pts = to_frame(np.array(tr["trail"])).astype(np.int32)
                cv2.polylines(img, [pts], False, col, 2, cv2.LINE_AA)
            cv2.rectangle(img, (x1, y1), (x2, y2), col, 2, cv2.LINE_AA)
            cv2.putText(img, f"#{tid}", (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(img, f"#{tid}", (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 1, cv2.LINE_AA)

        # --- placar (PIL para ter acentos)
        h_panel = 70 + 62 * len(self.gates)
        overlay = img.copy()
        cv2.rectangle(overlay, (16, 16), (470, 16 + h_panel), (20, 20, 20), -1)
        cv2.addWeighted(overlay, 0.72, img, 0.28, 0, img)
        pil = Image.fromarray(cv2.cvtColor(img[16:16 + h_panel, 16:470], cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(pil)
        t = frame_idx / self.fps
        d.text((16, 10), "Contagem de veículos", font=self.f_big, fill=(255, 255, 255))
        d.text((300, 16), f"{t:5.1f}s  quadro {frame_idx}", font=self.f_small, fill=(170, 170, 170))
        y = 52
        for g in self.gates:
            c = counts[g.id]
            r, gg, bb = g.color[2], g.color[1], g.color[0]
            d.rectangle((16, y + 4, 26, y + 46), fill=(r, gg, bb))
            d.text((36, y), g.name, font=self.f_mid, fill=(230, 230, 230))
            line = f"entradas {c['in']}"
            if "out" in g.allow:
                line += f"    saídas {c['out']}"
            if c["invalid"]:
                line += f"    contramão {c['invalid']}"
            d.text((36, y + 24), line, font=self.f_mid, fill=(r, gg, bb))
            y += 62
        d.text((16, h_panel - 22), f"deriva da câmera compensada: {shift[0]:+.0f}, {shift[1]:+.0f} px",
               font=self.f_small, fill=(150, 150, 150))
        img[16:16 + h_panel, 16:470] = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)
        return img
