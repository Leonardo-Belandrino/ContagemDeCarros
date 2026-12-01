"""CLI.

    python -m contador run   configs/estacionamento.yaml        # processa e grava em output/<cena>/
    python -m contador frame VIDEO --t 0 --out quadro.jpg       # exporta um quadro
    python -m contador draw  VIDEO                              # desenha portais clicando (gera YAML)
    python -m contador serve                                    # painel web em http://localhost:8000/dashboard/
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _cmd_run(a) -> None:
    from . import config, pipeline

    cfg = config.load(a.config)
    out = Path(a.out) if a.out else ROOT / "output" / cfg.name
    print(f"cena: {cfg.name}\nvídeo: {cfg.video}\nsaída: {out}")
    s = pipeline.run(cfg, out, write_video=not a.no_video, show=a.show, max_frames=a.max_frames)
    print("\n=== resultado ===")
    for g in s["gates"]:
        extra = f"  sentido errado: {g['invalid']}" if g["invalid"] else ""
        print(f"{g['name']:<34} entradas {g['in']:>3}   saídas {g['out']:>3}{extra}")
    print(f"{'TOTAL':<34} entradas {s['totals']['in']:>3}   saídas {s['totals']['out']:>3}")
    print(f"deriva máx. compensada: {s['stabilization']['max_shift_px']} px | "
          f"{s['processing']['fps']} quadros/s")

    if cfg.groundtruth and cfg.groundtruth.exists():
        from .evaluate import evaluate_files

        e = evaluate_files(out / "events.json", cfg.groundtruth, out / "evaluation.json")
        print(f"\n=== contra a contagem manual ({cfg.groundtruth.name}) ===")
        print(f"acertos {e['true_positives']}   falsos positivos {e['false_positives']}   perdidos {e['missed']}")
        print(f"precisão {e['precision']}   revocação {e['recall']}")
        for ev in e["false_positive_events"]:
            print(f"  FP  {ev['t']:6.2f}s {ev['gate']} {ev['direction']} #{ev['track_id']}")
        for ev in e["missed_events"]:
            print(f"  FN  {ev['t']:6.2f}s {ev['gate']} {ev['direction']}  {ev.get('note', '')}")

    _update_index(out.parent)


def _update_index(output_root: Path) -> None:
    """output/index.json lista as execuções para o painel."""
    import json

    runs = sorted(p.parent.name for p in output_root.glob("*/summary.json"))
    (output_root / "index.json").write_text(json.dumps(runs), encoding="utf-8")


def _cmd_frame(a) -> None:
    import cv2

    cap = cv2.VideoCapture(a.video)
    cap.set(cv2.CAP_PROP_POS_MSEC, a.t * 1000)
    ok, img = cap.read()
    if not ok:
        sys.exit("não consegui ler o quadro")
    cv2.imwrite(a.out, img)
    print(a.out)


def _range_handler():
    """SimpleHTTPRequestHandler + Range (sem isso o navegador não consegue pular no MP4)."""
    import http.server
    import os
    import re

    class RangeHandler(http.server.SimpleHTTPRequestHandler):
        def send_head(self):
            m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
            path = self.translate_path(self.path)
            if not m or not os.path.isfile(path):
                return super().send_head()
            size = os.path.getsize(path)
            start = int(m[1]) if m[1] else max(0, size - int(m[2] or 0))
            end = min(int(m[2]), size - 1) if (m[1] and m[2]) else size - 1
            if start >= size:
                self.send_error(416)
                return None
            f = open(path, "rb")
            f.seek(start)
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            self._remaining = end - start + 1
            return f

        def copyfile(self, source, outputfile):
            # O navegador cancela pedaços do vídeo ao pular/abrir o player: é normal, não é erro.
            try:
                n = getattr(self, "_remaining", None)
                if n is None:
                    return super().copyfile(source, outputfile)
                while n > 0:
                    chunk = source.read(min(65536, n))
                    if not chunk:
                        break
                    outputfile.write(chunk)
                    n -= len(chunk)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                self.close_connection = True
            finally:
                self._remaining = None

        def end_headers(self):
            self.send_header("Accept-Ranges", "bytes")
            super().end_headers()

        def log_message(self, *args):  # silencioso
            pass

    return RangeHandler


def _cmd_serve(a) -> None:
    import functools
    import http.server
    import webbrowser

    handler = functools.partial(_range_handler(), directory=str(ROOT))
    url = f"http://localhost:{a.port}/dashboard/"
    with http.server.ThreadingHTTPServer(("127.0.0.1", a.port), handler) as httpd:
        print(f"painel em {url}  (Ctrl+C para parar)")
        if not a.no_browser:
            webbrowser.open(url)
        httpd.serve_forever()


def _cmd_draw(a) -> None:
    from .draw import draw_gates

    draw_gates(a.video)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="contador", description="Contagem de veículos em entradas de estacionamento")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="processa um vídeo")
    r.add_argument("config")
    r.add_argument("--out", help="pasta de saída (padrão: output/<cena>)")
    r.add_argument("--no-video", action="store_true", help="não grava o vídeo anotado (mais rápido)")
    r.add_argument("--show", action="store_true", help="mostra uma janela durante o processamento")
    r.add_argument("--max-frames", type=int)
    r.set_defaults(func=_cmd_run)

    f = sub.add_parser("frame", help="exporta um quadro do vídeo")
    f.add_argument("video")
    f.add_argument("--t", type=float, default=0.0, help="instante em segundos")
    f.add_argument("--out", default="quadro.jpg")
    f.set_defaults(func=_cmd_frame)

    d = sub.add_parser("draw", help="desenha os portais clicando no primeiro quadro")
    d.add_argument("video")
    d.set_defaults(func=_cmd_draw)

    s = sub.add_parser("serve", help="abre o painel web com os resultados")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--no-browser", action="store_true")
    s.set_defaults(func=_cmd_serve)

    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
