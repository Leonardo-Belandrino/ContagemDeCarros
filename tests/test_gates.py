"""Testes da lógica de travessia (não precisam de GPU nem do vídeo)."""
import numpy as np
import pytest

from contador.gates import Gate, GateCounter


def make(**kw):
    # portal horizontal em y=100, de x=0 a x=100; "dentro" é para baixo (y > 100)
    g = Gate(id="g", name="g", a=(0, 100), b=(100, 100), inside=(50, 200), **kw)
    return GateCounter([g], margin=5, min_frames=2)


def walk(c, tid, ys, x=50):
    out = []
    for f, y in enumerate(ys):
        out += c.update(tid, (x, y), f)
    return out


def test_entrada_simples():
    ev = walk(make(), 1, [60, 70, 80, 90, 110, 120, 130])
    assert [(e.direction, e.allowed) for e in ev] == [("in", True)]


def test_saida_simples():
    ev = walk(make(), 1, [140, 130, 120, 90, 80, 70])
    assert [e.direction for e in ev] == ["out"]


def test_tremida_na_linha_nao_conta_duas_vezes():
    # oscila em volta da linha várias vezes depois de entrar
    ys = [60, 70, 80, 110, 95, 106, 94, 107, 120, 130]
    ev = walk(make(), 1, ys)
    assert [e.direction for e in ev] == ["in"]


def test_passa_fora_do_segmento_nao_conta():
    # cruza a reta y=100, mas em x=300 (longe do portal, que vai de 0 a 100)
    ev = walk(make(), 1, [60, 70, 80, 120, 130], x=300)
    assert ev == []


def test_id_nascendo_em_cima_da_linha_precisa_de_historico():
    # só 1 quadro do lado de fora antes de cruzar: não conta (min_frames=2)
    ev = walk(make(), 1, [90, 120, 130])
    assert ev == []


def test_sentido_proibido_e_marcado():
    ev = walk(make(allow=("in",)), 1, [140, 130, 120, 80, 70])
    assert [(e.direction, e.allowed) for e in ev] == [("out", False)]


def test_veiculos_independentes():
    c = make()
    ev = []
    for f, (ya, yb) in enumerate(zip([60, 70, 80, 120, 130], [140, 130, 120, 80, 70])):
        ev += c.update(1, (30, ya), f)
        ev += c.update(2, (70, yb), f)
    assert sorted((e.track_id, e.direction) for e in ev) == [(1, "in"), (2, "out")]


def test_id_trocado_em_cima_da_linha_herda_o_estado():
    # id 1 vem de fora e some em cima da linha; id 2 nasce ali e segue para dentro
    c = make()
    ev = []
    for f, y in enumerate([60, 70, 80, 90, 97]):
        ev += c.update(1, (50, y), f)
    for f, y in enumerate([103, 110, 120, 130], start=5):
        ev += c.update(2, (52, y), f)
    assert [(e.direction, e.track_id) for e in ev] == [("in", 2)]


def test_fragmento_e_original_juntos_contam_uma_vez():
    # o id antigo reaparece do lado de dentro depois da troca: continua uma passagem só
    c = make()
    ev = []
    for f, y in enumerate([60, 70, 80, 90, 97]):
        ev += c.update(1, (50, y), f)
    ev += c.update(2, (52, 104), 5)
    for f, y in enumerate([110, 120, 130], start=6):
        ev += c.update(1, (50, y), f)
        ev += c.update(2, (52, y + 2), f)
    assert len(ev) == 1


def test_van_com_dois_ids_intercalados():
    # sequência real (distâncias à linha) da van preta em 6,0-6,7 s: o ID antigo
    # fica na traseira, atrasado, enquanto o novo cruza; os dois alternam quadros.
    c = make()
    seq = [(1, -46), (1, -40), (1, -33), (1, -28), (1, -24), (1, -21),
           (2, -8), (2, -7), (2, -5), (1, -18), (2, -3), (2, -1), (1, -15), (2, 1), (2, 4),
           (2, 7), (2, 10), (1, -6), (2, 13), (1, 2), (1, 6), (1, 10), (1, 15), (1, 20), (1, 25)]
    ev = []
    for f, (tid, d) in enumerate(seq):
        ev += c.update(tid, (50, 100 + d), f)
    assert [e.direction for e in ev] == ["in"]


def test_id_novo_longe_do_portal_nao_herda():
    c = make()
    ev = []
    for f, y in enumerate([60, 70, 80, 90, 97]):
        ev += c.update(1, (50, y), f)
    # nasce já dentro, longe da linha (y=160): é outro carro, sem histórico de fora
    for f, y in enumerate([160, 170, 180], start=5):
        ev += c.update(2, (50, y), f)
    assert ev == []


def test_inside_define_orientacao():
    g = Gate(id="g", name="g", a=(0, 0), b=(0, 100), inside=(-10, 50))
    assert g.signed_distance((-5, 50)) > 0
    assert g.signed_distance((5, 50)) < 0
    assert g.along((0, 50)) == pytest.approx(0.5)


def test_segmento_degenerado():
    with pytest.raises(ValueError):
        Gate(id="x", name="x", a=(1, 1), b=(1, 1), inside=(0, 0))
