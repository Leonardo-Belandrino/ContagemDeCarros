# Contador de veículos em entradas de estacionamento

Demo de visão computacional: a partir de um vídeo de drone, conta os veículos que **entram e saem** por duas entradas
de um estacionamento:

- **Entrada esquerda**: duas pistas, entrada e saída.
- **Entrada direita**: só entrada. A pista tem "NO EXIT" pintado no chão, e um carro que saísse por ela seria
  registrado como *contramão*.

![quadro do vídeo anotado](docs/quadro_anotado.jpg)

## Resultado neste vídeo

| | Contagem manual | Sistema |
|---|---|---|
| Entrada esquerda: entradas | 2 | 2 |
| Entrada esquerda: saídas | 18 | 18 |
| Entrada direita: entradas | 10 | 10 |
| **Passagens corretas** | | **30 de 30**, 0 falsos positivos |

Para validar, as passagens foram contadas à mão nos 23,9 s de vídeo, olhando as entradas a cada 0,5 s. Os dois casos
duvidosos foram conferidos a cada 0,1 s. O gabarito está em [groundtruth/estacionamento.json](groundtruth/estacionamento.json). Cada
passagem do sistema é casada com uma do gabarito do mesmo portal, no mesmo sentido, com até 2 s de diferença; o código
está em [contador/evaluate.py](contador/evaluate.py).

> **Ressalva:** os parâmetros foram ajustados neste mesmo vídeo. O próximo passo natural é rodar sem mudar nada nos
> outros vídeos do mesmo autor e medir de novo. A ferramenta `draw` existe exatamente para isso.

## Ver o resultado sem instalar nada

O vídeo anotado e os resultados já estão no repositório. Com qualquer Python 3 instalado, sem dependências:

```powershell
python -m contador serve
```

O painel abre em http://localhost:8000/dashboard/.

## Como rodar

Requisitos: Python 3.12 e, de preferência, uma GPU NVIDIA. Sem GPU também roda, só que bem mais devagar.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

1. Processar o vídeo (coloque-o em `data/estacionamento_drone.mp4`):
   ```powershell
   .\.venv\Scripts\python.exe -m contador run configs\estacionamento.yaml
   ```
2. Abrir o painel:
   ```powershell
   .\.venv\Scripts\python.exe -m contador serve
   ```
3. Rodar os testes:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q
   ```

A execução grava em `output/estacionamento/`:

| Arquivo | Conteúdo |
|---|---|
| `annotated.mp4` | vídeo anotado: portais, áreas analisadas, caixas, rastros e placar |
| `events.json` | uma linha por passagem: instante, portal, sentido, ID do veículo, classe, confiança |
| `summary.json` | totais, metadados do vídeo, deriva compensada, velocidade de processamento |
| `evaluation.json` | comparação com o gabarito, quando existe |
| `timeline.json` | veículos em movimento por quadro, usado no gráfico do painel |

### Outro vídeo

```powershell
.\.venv\Scripts\python.exe -m contador draw caminho\do\video.mp4
```

Para cada portal, clique nas duas pontas da linha e depois num ponto **dentro** do estacionamento; tecle `n` para o
próximo e `s` para imprimir o bloco `gates:` em YAML. Copie `configs/estacionamento.yaml`, troque `video` e `gates`, e
rode.

## Como funciona

```
quadro ──► estabilização ──► para cada portal ───────────────────────────────────────► eventos
           (ORB + RANSAC         │                                                        │
            contra o 1º quadro)  ├─ recorta a janela do chão em volta do portal,          ├─► events.json / summary.json
                                 │  já alinhada ao 1º quadro, e amplia 2x                  ├─► vídeo anotado
                                 ├─ YOLO11m (COCO: carro/moto/ônibus/caminhão)             └─► painel web
                                 ├─ ByteTrack (um rastreador por portal)
                                 └─ travessia da linha com histerese
```

| Arquivo | Papel |
|---|---|
| [contador/stabilizer.py](contador/stabilizer.py) | transformação de similaridade de cada quadro para o 1º quadro |
| [contador/zone.py](contador/zone.py) | recorta e amplia a janela de cada portal e roda detecção + rastreio nela |
| [contador/gates.py](contador/gates.py) | lógica de travessia; é pura, sem OpenCV nem GPU, e é o que os testes cobrem |
| [contador/pipeline.py](contador/pipeline.py) | laço principal e saídas |
| [contador/render.py](contador/render.py) | desenho do vídeo anotado |
| [dashboard/](dashboard/) | painel em HTML/JS sem build: vídeo sincronizado com placar, linha do tempo, gráfico e validação |

## Decisões e o que as motivou

**1. Detector + rastreador, e não subtração de fundo.** No vídeo, o drone deriva até ~14 px, as sombras são longas e
escuras, e há carros manobrando perto das entradas. Subtração de fundo com contornos ("OpenCV puro") confunde tudo
isso com movimento.

**2. Analisar só uma janela em volta de cada portal, ampliada.** Foi a decisão que mais pesou. Vistos de cima, os
carros têm ~40×80 px num quadro 1920×1080, e o YOLO pré-treinado em fotos de rua (COCO) perde confiança justamente
nas curvas das entradas. Medi a confiança da detecção nos 145 quadros em volta das passagens do gabarito:

| Configuração | Confiança média | Tempo por imagem |
|---|---|---|
| quadro inteiro, YOLO11s, 1280 px | 0,38 | 167 ms |
| quadro inteiro, YOLO11s, 1920 px | 0,63 | 35 ms |
| janela 480 px ampliada para 960 px, YOLO11s | 0,74 | 20 ms |
| **janela 480 px ampliada para 960 px, YOLO11m** | **0,84** | 36 ms |
| janela 480 px ampliada para 960 px, YOLO11x | 0,88 | 79 ms |

Na primeira versão, com o quadro inteiro, o sistema acertava **10 de 29**. Com as janelas, passou para 28 de 29.

**3. Recortar no referencial do chão.** O recorte é um `warpAffine` com a transformação da estabilização. Com isso, o
rastreador vê uma imagem parada mesmo com o drone se mexendo, e as coordenadas já saem no sistema dos portais.

**4. Histerese na travessia** ([gates.py](contador/gates.py)):
- Há uma zona morta de ±6 px em volta da linha.
- O veículo precisa ficar 3 quadros firme do lado de origem **e** 3 quadros do lado de destino.
- Cada veículo conta no máximo uma vez por sentido.

Os testes reproduzem os casos de tremida, de ID que nasce em cima da linha e de passagem fora do segmento.

**5. Trilha fragmentada.** A van preta da entrada direita (6,3 s) passa sob a sombra da placa. O rastreador perde a
van exatamente na linha e o detector a "reencontra" com outro ID, sem histórico do lado de fora. Regra adotada: um ID
novo que **nasce a até 30 px do portal** copia o histórico do ID visto há menos de 0,5 s a até 40 px dali, e os dois
passam a dividir o registro do que já foi contado. Ele copia o histórico em vez de dividir: os dois IDs continuam
vivos por alguns quadros com caixas diferentes no mesmo carro e, se dividissem o estado, um desfaria a travessia do
outro. Esse caso real virou teste de regressão.

**6. Robustez.** Rodei duas variações sem mexer em mais nada, e as duas também dão 30 de 30:
- estabilização a cada quadro, em vez de a cada 3;
- YOLO11s, em vez de YOLO11m, que roda a 12 quadros/s.

## Desempenho

8–9 quadros/s numa RTX 3060 Ti, com o vídeo anotado sendo gravado. O vídeo original tem 30 fps, então isto é
processamento offline. Para tempo real:
- YOLO11s já dá 12 quadros/s com o mesmo resultado;
- exportar para TensorRT;
- detectar em quadros alternados, deixando o rastreador interpolar.

## Limitações conhecidas

- **Ajuste e validação no mesmo vídeo**, de só 24 s. Ver a ressalva no início.
- **Os portais são definidos à mão para cada cena.** A estabilização segura a deriva do drone, mas não um
  reenquadramento grande.
- **Dois carros colados**, a menos de 40 px, nascendo em cima do portal podem ser tomados pelo mesmo veículo, por causa
  da regra da trilha fragmentada.
- **Modelo genérico.** O detector foi treinado em fotos de rua (COCO), não em imagens aéreas. Um modelo treinado em
  imagens de drone (VisDrone, por exemplo) deve dispensar as janelas ampliadas.

## Licenças

O Ultralytics (YOLO) é **AGPL-3.0**. Para uso comercial fechado, as alternativas são a licença comercial da Ultralytics
ou detectores com licença Apache, como RT-DETR e YOLOX. O vídeo de entrada não faz parte do repositório.
