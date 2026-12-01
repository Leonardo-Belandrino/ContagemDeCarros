"""Ferramenta para desenhar portais em um vídeo novo.

Para cada portal: clique na ponta A, na ponta B e depois em um ponto DENTRO do
estacionamento. Teclas: [n] próximo portal, [u] desfaz, [s] salva/imprime o YAML, [q] sai.
"""
from __future__ import annotations

import cv2
import yaml

_COLORS = [(0, 200, 255), (255, 160, 0), (80, 220, 80), (200, 80, 255)]


def draw_gates(video: str) -> None:
    cap = cv2.VideoCapture(video)
    ok, img = cap.read()
    cap.release()
    if not ok:
        raise SystemExit("não consegui ler o vídeo")
    scale = 1280 / img.shape[1]
    base = cv2.resize(img, None, fx=scale, fy=scale)
    gates: list[list[tuple[int, int]]] = [[]]

    def redraw():
        vis = base.copy()
        for k, pts in enumerate(gates):
            col = _COLORS[k % len(_COLORS)]
            sp = [(int(x * scale), int(y * scale)) for x, y in pts]
            if len(sp) >= 2:
                cv2.line(vis, sp[0], sp[1], col, 3)
            for j, q in enumerate(sp):
                cv2.circle(vis, q, 5, col if j < 2 else (255, 255, 255), -1)
        cv2.putText(vis, "A, B, ponto dentro | n=proximo u=desfaz s=salva q=sai", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.imshow("portais", vis)

    def on_mouse(ev, x, y, *_):
        if ev == cv2.EVENT_LBUTTONDOWN and len(gates[-1]) < 3:
            gates[-1].append((round(x / scale), round(y / scale)))
            redraw()

    cv2.namedWindow("portais")
    cv2.setMouseCallback("portais", on_mouse)
    redraw()
    while True:
        k = cv2.waitKey(30) & 0xFF
        if k == ord("n") and len(gates[-1]) == 3:
            gates.append([])
        elif k == ord("u"):
            if gates[-1]:
                gates[-1].pop()
            elif len(gates) > 1:
                gates.pop()
            redraw()
        elif k == ord("s"):
            done = [g for g in gates if len(g) == 3]
            print(yaml.safe_dump({"gates": [
                {"id": f"portal_{i + 1}", "name": f"Portal {i + 1}", "line": [list(g[0]), list(g[1])],
                 "inside": list(g[2]), "allow": ["in", "out"]} for i, g in enumerate(done)]},
                sort_keys=False, allow_unicode=True))
        elif k in (ord("q"), 27):
            break
    cv2.destroyAllWindows()
