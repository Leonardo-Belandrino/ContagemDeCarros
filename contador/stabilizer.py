"""Compensa a deriva do drone alinhando cada quadro ao quadro de referência.

ORB + RANSAC com transformação de similaridade (translação, rotação, escala).
Os carros estacionados e as faixas pintadas dão muitos pontos estáveis; os
carros em movimento viram outliers e o RANSAC os descarta.
"""
from __future__ import annotations

import cv2
import numpy as np


class Stabilizer:
    def __init__(self, reference_bgr: np.ndarray, scale: float = 0.5, n_features: int = 3000, min_inliers: int = 40):
        self.scale = scale
        self.min_inliers = min_inliers
        self.orb = cv2.ORB_create(n_features)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self.ref_kp, self.ref_des = self.orb.detectAndCompute(self._prep(reference_bgr), None)
        self.M = np.array([[1, 0, 0], [0, 1, 0]], dtype=np.float64)  # quadro -> referência
        self.inliers = 0

    def _prep(self, bgr: np.ndarray) -> np.ndarray:
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        return cv2.resize(g, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_AREA)

    def update(self, frame_bgr: np.ndarray) -> np.ndarray:
        """Estima a transformação quadro->referência (2x3, pixels cheios). Mantém a anterior se falhar."""
        kp, des = self.orb.detectAndCompute(self._prep(frame_bgr), None)
        if des is None or len(kp) < self.min_inliers:
            return self.M
        pairs = self.matcher.knnMatch(des, self.ref_des, k=2)
        good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
        if len(good) < self.min_inliers:
            return self.M
        src = np.float32([kp[m.queryIdx].pt for m in good])
        dst = np.float32([self.ref_kp[m.trainIdx].pt for m in good])
        M, mask = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=2.0)
        if M is None or int(mask.sum()) < self.min_inliers:
            return self.M
        M = M.astype(np.float64)
        M[:, 2] /= self.scale  # translação volta para a escala cheia
        self.M, self.inliers = M, int(mask.sum())
        return self.M

    @property
    def shift(self) -> tuple[float, float]:
        return float(self.M[0, 2]), float(self.M[1, 2])

    def to_ref(self, pts) -> np.ndarray:
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        return pts @ self.M[:, :2].T + self.M[:, 2]

    def to_frame(self, pts) -> np.ndarray:
        inv = cv2.invertAffineTransform(self.M)
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        return pts @ inv[:, :2].T + inv[:, 2]
