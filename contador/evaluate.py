"""Compara os eventos do sistema com uma contagem manual (gabarito).

Gabarito (JSON): lista de {"t": segundos, "gate": id, "direction": "in"|"out", "note": "..."}.
Um evento do sistema casa com um do gabarito se for no mesmo portal, mesmo
sentido e a diferença de tempo for <= `tol` segundos (casamento guloso pelo
mais próximo). Sobras do sistema = falsos positivos; sobras do gabarito = perdidos.
"""
from __future__ import annotations

import json
from pathlib import Path


def evaluate(events: list[dict], truth: list[dict], tol: float = 2.0) -> dict:
    pairs = sorted(
        ((abs(e["t"] - g["t"]), i, j) for i, e in enumerate(events) for j, g in enumerate(truth)
         if e["gate"] == g["gate"] and e["direction"] == g["direction"] and abs(e["t"] - g["t"]) <= tol),
    )
    used_e, used_g, matches = set(), set(), []
    for dt, i, j in pairs:
        if i in used_e or j in used_g:
            continue
        used_e.add(i)
        used_g.add(j)
        matches.append({"system_t": events[i]["t"], "truth_t": truth[j]["t"], "gate": truth[j]["gate"],
                        "direction": truth[j]["direction"], "track_id": events[i]["track_id"], "dt": round(dt, 2)})
    fp = [events[i] for i in range(len(events)) if i not in used_e]
    fn = [truth[j] for j in range(len(truth)) if j not in used_g]
    tp = len(matches)
    per = {}
    for g in sorted({x["gate"] for x in truth} | {x["gate"] for x in events}):
        for d in ("in", "out"):
            per[f"{g}:{d}"] = {
                "truth": sum(1 for x in truth if x["gate"] == g and x["direction"] == d),
                "system": sum(1 for x in events if x["gate"] == g and x["direction"] == d),
            }
    return {
        "tolerance_s": tol,
        "true_positives": tp,
        "false_positives": len(fp),
        "missed": len(fn),
        "precision": round(tp / len(events), 3) if events else None,
        "recall": round(tp / len(truth), 3) if truth else None,
        "per_gate": per,
        "matches": matches,
        "false_positive_events": fp,
        "missed_events": fn,
    }


def evaluate_files(events_path: Path, truth_path: Path, out_path: Path, tol: float = 2.0) -> dict:
    events = json.loads(Path(events_path).read_text(encoding="utf-8"))
    truth = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    res = evaluate(events, truth, tol)
    Path(out_path).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res
