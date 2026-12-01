"""Zona de análise de um portal: janela do chão em volta da linha, ampliada.

Por que não detectar no quadro inteiro? Vistos de cima, os carros têm ~40x80 px
num quadro 1920x1080; reduzido para a entrada da rede eles viram borrões e o
YOLO (treinado em fotos de rua, COCO) perde confiança justamente nas curvas
das entradas. Recortando só a região do portal e ampliando 2x, a confiança
média nos instantes de travessia sobe de 0,38 para 0,84 (ver README).

O recorte é feito NO REFERENCIAL DO CHÃO (warpAffine com a transformação da
estabilização), então o rastreador vê uma imagem parada mesmo com o drone
derivando, e as coordenadas que saem já estão no sistema dos portais.
"""
from __future__ import annotations

import cv2
import numpy as np

from .gates import Gate


class GateZone:
    def __init__(self, gate: Gate, window: int, model_path: str, imgsz: int, conf: float,
                 classes: list[int], tracker: str):
        from ultralytics import YOLO

        self.gate = gate
        self.window = window
        self.imgsz = imgsz
        self.conf = conf
        self.classes = classes
        self.tracker = tracker
        self.model = YOLO(model_path)  # um modelo por zona = um rastreador independente por zona
        cx = (gate.a[0] + gate.b[0]) / 2
        cy = (gate.a[1] + gate.b[1]) / 2
        self.x0, self.y0 = cx - window / 2, cy - window / 2
        self.s = imgsz / window

    @property
    def rect_ref(self) -> np.ndarray:
        x0, y0, w = self.x0, self.y0, self.window
        return np.array([[x0, y0], [x0 + w, y0], [x0 + w, y0 + w], [x0, y0 + w]], float)

    def crop(self, frame: np.ndarray, M: np.ndarray) -> np.ndarray:
        """Janela do chão (referencial) já ampliada, a partir do quadro atual."""
        S = np.array([[self.s, 0, -self.s * self.x0], [0, self.s, -self.s * self.y0], [0, 0, 1]])
        A = (S @ np.vstack([M, [0, 0, 1]]))[:2]
        return cv2.warpAffine(frame, A, (self.imgsz, self.imgsz), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT)

    def detect(self, frame: np.ndarray, M: np.ndarray):
        """Retorna [(track_id, caixa_xyxy_no_referencial, classe, confiança)]."""
        win = self.crop(frame, M)
        r = self.model.track(win, persist=True, tracker=self.tracker, imgsz=self.imgsz, conf=self.conf,
                             classes=self.classes, verbose=False)[0]
        if r.boxes is None or r.boxes.id is None:
            return []
        xyxy = r.boxes.xyxy.cpu().numpy() / self.s + np.array([self.x0, self.y0, self.x0, self.y0])
        ids = r.boxes.id.int().cpu().numpy()
        cls = r.boxes.cls.int().cpu().numpy()
        cf = r.boxes.conf.cpu().numpy()
        return [(int(i), b, int(c), float(q)) for i, b, c, q in zip(ids, xyxy, cls, cf)]
