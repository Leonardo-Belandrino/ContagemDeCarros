from contador.evaluate import evaluate


def ev(t, gate="a", d="in", tid=1):
    return {"t": t, "gate": gate, "direction": d, "track_id": tid}


def test_casamento_por_portal_sentido_e_tempo():
    truth = [ev(1.0), ev(5.0, d="out"), ev(9.0, gate="b")]
    system = [ev(1.4), ev(5.2, d="in"), ev(9.5, gate="b"), ev(20.0)]
    r = evaluate(system, truth, tol=1.0)
    assert r["true_positives"] == 2          # 1.0 e 9.0
    assert r["false_positives"] == 2         # 5.2 (sentido errado) e 20.0
    assert r["missed"] == 1                  # 5.0 out
    assert r["precision"] == 0.5
    assert r["recall"] == round(2 / 3, 3)


def test_cada_evento_casa_uma_vez():
    r = evaluate([ev(1.0), ev(1.1)], [ev(1.05)], tol=1.0)
    assert r["true_positives"] == 1 and r["false_positives"] == 1
