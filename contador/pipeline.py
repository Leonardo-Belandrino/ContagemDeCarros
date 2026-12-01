"""Laço principal: lê o vídeo, estabiliza, detecta/rastreia em cada zona, conta e grava os resultados."""
from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from .config import VEHICLE_CLASSES, SceneConfig
from .gates import GateCounter
from .render import Renderer
from .stabilizer import Stabilizer
from .zone import GateZone

_PALETTE = [(255, 99, 71), (60, 180, 75), (255, 225, 25), (0, 130, 200), (245, 130, 48),
            (145, 30, 180), (70, 240, 240), (240, 50, 230), (210, 245, 60), (250, 190, 190)]
_IDENTITY = np.array([[1, 0, 0], [0, 1, 0]], dtype=np.float64)


def _open_writer(path: Path, w: int, h: int, fps: float):
    """MP4 H.264 (toca no navegador). Usa o ffmpeg embutido do imageio-ffmpeg."""
    import imageio_ffmpeg

    gen = imageio_ffmpeg.write_frames(
        str(path), (w, h), fps=fps, codec="libx264", pix_fmt_in="bgr24", pix_fmt_out="yuv420p",
        output_params=["-crf", "24", "-preset", "veryfast", "-movflags", "+faststart"],
        macro_block_size=8,
    )
    gen.send(None)
    return gen


def run(cfg: SceneConfig, out_dir: Path, write_video: bool = True, show: bool = False,
        max_frames: int | None = None, log=print) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(cfg.video))
    if not cap.isOpened():
        raise FileNotFoundError(cfg.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    N = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    ok, first = cap.read()
    if not ok:
        raise RuntimeError("não consegui ler o primeiro quadro")
    cv2.imwrite(str(out_dir / "reference.jpg"), first)
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    stab = Stabilizer(first) if cfg.stabilize else None
    tracker = str(cfg.tracker or "bytetrack.yaml")
    zones = [GateZone(g, cfg.window, cfg.model, cfg.imgsz, cfg.conf, cfg.classes, tracker) for g in cfg.gates]
    counters = {g.id: GateCounter([g], margin=cfg.margin, min_frames=cfg.min_frames, link_band=cfg.link_band,
                                  link_radius=cfg.link_radius, link_gap=cfg.link_gap) for g in cfg.gates}
    renderer = Renderer(cfg.gates, fps, [z.rect_ref for z in zones])
    writer = _open_writer(out_dir / "annotated.mp4", W, H, fps) if write_video else None

    def to_frame(p):
        return stab.to_frame(p) if stab else np.asarray(p, float).reshape(-1, 2)

    tracks: dict[tuple[str, int], dict] = {}
    counts = {g.id: {"in": 0, "out": 0, "invalid": 0} for g in cfg.gates}
    gate_names = {g.id: g.name for g in cfg.gates}
    events: list[dict] = []
    shifts: list[tuple[float, float]] = []
    timeline: list[dict] = []
    t0 = time.perf_counter()
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok or (max_frames is not None and i >= max_frames):
            break
        if stab is None:
            M = _IDENTITY
        elif i % cfg.stabilize_every == 0:
            M = stab.update(frame)  # deriva do drone é lenta: recalcular a cada N quadros basta
        else:
            M = stab.M
        if stab:
            shifts.append(stab.shift)

        for tr in tracks.values():
            tr["visible"] = False
        moving_now = 0
        for z in zones:
            gid = z.gate.id
            for tid, box, c, cf in z.detect(frame, M):
                p = (box[:2] + box[2:]) / 2  # centro da caixa, já no referencial do chão
                key = (gid, tid)
                tr = tracks.get(key)
                if tr is None:
                    tr = tracks[key] = {"first": p.copy(), "trail": deque(maxlen=45), "moving": False,
                                        "color": _PALETTE[tid % len(_PALETTE)], "cls": c}
                tr.update(box=box, visible=True, conf=cf)
                tr["trail"].append(p)
                if not tr["moving"] and np.hypot(*(p - tr["first"])) > cfg.min_motion:
                    tr["moving"] = True
                moving_now += tr["moving"]
                for cr in counters[gid].update(tid, p, i):
                    counts[gid][cr.direction if cr.allowed else "invalid"] += 1
                    renderer.mark(gid)
                    ev = {"t": round(cr.frame / fps, 3), "frame": cr.frame, "gate": gid,
                          "gate_name": gate_names[gid], "direction": cr.direction, "allowed": cr.allowed,
                          "track_id": tid, "class": VEHICLE_CLASSES.get(c, str(c)), "conf": round(cf, 3)}
                    events.append(ev)
                    log(f"  {ev['t']:6.2f}s  {gate_names[gid]:<30} {cr.direction:<3} #{tid}"
                        + ("" if cr.allowed else "  (sentido não permitido)"))
        timeline.append({"frame": i, "moving": int(moving_now)})

        if writer or show:
            vis = renderer.draw(frame, to_frame, tracks, counts, i, stab.shift if stab else (0, 0))
            if writer:
                writer.send(np.ascontiguousarray(vis))
            if show:
                cv2.imshow("contador", cv2.resize(vis, (W // 2, H // 2)))
                if cv2.waitKey(1) & 0xFF in (27, ord("q")):
                    break
        i += 1
        if i % 90 == 0:
            el = time.perf_counter() - t0
            log(f"[{i}/{N}] {i / el:5.1f} quadros/s")

    cap.release()
    if writer:
        writer.close()
    if show:
        cv2.destroyAllWindows()
    elapsed = time.perf_counter() - t0
    events.sort(key=lambda e: e["t"])

    sh = np.array(shifts) if shifts else np.zeros((1, 2))
    summary = {
        "scene": cfg.name,
        "video": {"path": str(cfg.video), "width": W, "height": H, "fps": fps, "frames": i,
                  "duration_s": round(i / fps, 2)},
        "gates": [{"id": g.id, "name": g.name, "allow": list(g.allow), "line": [list(g.a), list(g.b)],
                   "color_rgb": [g.color[2], g.color[1], g.color[0]], **counts[g.id]} for g in cfg.gates],
        "totals": {"in": sum(c["in"] for c in counts.values()), "out": sum(c["out"] for c in counts.values()),
                   "invalid": sum(c["invalid"] for c in counts.values())},
        "stabilization": {"enabled": bool(stab), "max_shift_px": round(float(np.abs(sh).max()), 1)},
        "processing": {"seconds": round(elapsed, 1), "fps": round(i / max(elapsed, 1e-6), 1),
                       "model": cfg.model, "imgsz": cfg.imgsz, "window": cfg.window, "conf": cfg.conf},
        "has_video": bool(writer),
    }
    (out_dir / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "timeline.json").write_text(json.dumps(timeline), encoding="utf-8")
    return summary
