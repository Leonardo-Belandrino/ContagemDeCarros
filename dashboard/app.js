// Painel: lê os JSON gerados por `python -m contador run` e sincroniza tudo com o vídeo anotado.
const $ = (s) => document.querySelector(s);
const DIR = { in: "entrada", out: "saída" };
const fmtT = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;
const rgb = (c) => `rgb(${c.join(",")})`;

let S, EV, TL, DUR, gateById;

async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(url);
  return r.json();
}

async function boot() {
  const runs = await getJSON("../output/index.json").catch(() => []);
  const sel = $("#run");
  if (!runs.length) {
    document.body.insertAdjacentHTML("beforeend",
      `<p class="empty">Nenhuma execução em <code>output/</code>. Rode <code>python -m contador run configs/estacionamento.yaml</code>.</p>`);
    return;
  }
  const want = new URLSearchParams(location.search).get("run") || runs[0];
  sel.innerHTML = runs.map((r) => `<option ${r === want ? "selected" : ""}>${r}</option>`).join("");
  sel.onchange = () => (location.search = `?run=${encodeURIComponent(sel.value)}`);
  await load(want);
}

async function load(run) {
  const base = `../output/${encodeURIComponent(run)}/`;
  [S, EV, TL] = await Promise.all([getJSON(base + "summary.json"), getJSON(base + "events.json"),
    getJSON(base + "timeline.json").catch(() => [])]);
  const evaluation = await getJSON(base + "evaluation.json").catch(() => null);
  DUR = S.video.duration_s;
  gateById = Object.fromEntries(S.gates.map((g) => [g.id, g]));

  renderMeta();
  renderKpis();
  renderTimeline();
  renderChart();
  renderEvents();
  if (evaluation) renderEval(evaluation);

  const v = $("#video");
  if (S.has_video) {
    v.src = base + "annotated.mp4";
  } else {
    v.hidden = true;
    $("#novideo").hidden = false;
  }
  $("#timeline").onclick = (e) => {
    const tr = $(".lane .track").getBoundingClientRect();
    seek(Math.max(0, Math.min(1, (e.clientX - tr.left) / tr.width)) * DUR);
  };
  const loop = () => { update(v.currentTime || 0); requestAnimationFrame(loop); };
  loop();
}

function seek(t) {
  const v = $("#video");
  v.currentTime = Math.max(0, t);
  if (v.paused) update(v.currentTime);
}

function renderMeta() {
  const v = S.video, p = S.processing;
  const chips = [
    ["Vídeo", `${v.width}×${v.height} · ${v.fps.toFixed(0)} fps · ${v.duration_s}s`],
    ["Modelo", `${p.model} @ ${p.imgsz}px`],
    ["Processamento", `${p.fps} quadros/s`],
    ["Deriva do drone compensada", `até ${S.stabilization.max_shift_px}px`],
    ["Total", `${S.totals.in} entradas · ${S.totals.out} saídas`],
  ];
  $("#meta").innerHTML = chips.map(([k, val]) => `<span class="chip">${k}: <b>${val}</b></span>`).join("");
}

function renderKpis() {
  const net = S.totals.in - S.totals.out;
  $("#kpis").innerHTML = S.gates.map((g) => `
    <div class="kpi" id="kpi-${g.id}" style="--c:${rgb(g.color_rgb)}">
      <div class="name">${g.name}</div>
      <div class="row">
        <div><div class="num in" data-g="${g.id}" data-d="in">0<small>/ ${g.in}</small></div><div class="cap">entradas</div></div>
        ${g.allow.includes("out") ? `<div><div class="num out" data-g="${g.id}" data-d="out">0<small>/ ${g.out}</small></div><div class="cap">saídas</div></div>` : ""}
        ${g.invalid ? `<div><div class="num" style="color:var(--bad)">${g.invalid}</div><div class="cap">contramão</div></div>` : ""}
      </div>
    </div>`).join("") + `
    <div class="kpi" style="--c:var(--accent)">
      <div class="name">Saldo no estacionamento (entradas − saídas)</div>
      <div class="row"><div><div class="num" id="net">0<small>/ ${net >= 0 ? "+" : ""}${net}</small></div><div class="cap">veículos</div></div></div>
    </div>`;
}

function renderTimeline() {
  $("#lanes").innerHTML = S.gates.map((g) => `
    <div class="lane"><span class="lbl" style="color:${rgb(g.color_rgb)}">${g.name}</span>
      <div class="track">${EV.filter((e) => e.gate === g.id).map((e) =>
        `<span class="mark ${e.direction} ${e.allowed ? "" : "bad"}" style="left:${(e.t / DUR) * 100}%"
           title="${fmtT(e.t)} · ${DIR[e.direction]} · #${e.track_id}"></span>`).join("")}</div>
    </div>`).join("");
}

function renderChart() {
  const W = 800, H = 160, L = 34, B = 20, T = 8;
  const series = { in: [], out: [] };
  for (const d of ["in", "out"]) {
    let n = 0;
    series[d].push([0, 0]);
    for (const e of EV.filter((x) => x.direction === d && x.allowed)) {
      series[d].push([e.t, n]); series[d].push([e.t, ++n]);
    }
    series[d].push([DUR, n]);
  }
  const ymax = Math.max(1, S.totals.in, S.totals.out);
  const x = (t) => L + (t / DUR) * (W - L - 4);
  const y = (n) => H - B - (n / ymax) * (H - B - T);
  const path = (pts) => pts.map(([t, n], i) => `${i ? "L" : "M"}${x(t).toFixed(1)},${y(n).toFixed(1)}`).join("");
  const ticks = [...new Set([0, Math.round(ymax / 2), ymax])];
  const xt = [];
  for (let t = 0; t <= DUR; t += 5) xt.push(t);
  // linha de veículos em movimento (contexto), escala própria
  const mvMax = Math.max(1, ...TL.map((r) => r.moving));
  const fps = S.video.fps;
  const mv = TL.length ? TL.filter((_, i) => i % 3 === 0).map((r, i) =>
    `${i ? "L" : "M"}${x(r.frame / fps).toFixed(1)},${(H - B - (r.moving / mvMax) * (H - B - T) * 0.35).toFixed(1)}`).join("") : "";
  $("#chart").innerHTML = `
    ${ticks.map((n) => `<line class="grid" x1="${L}" x2="${W}" y1="${y(n)}" y2="${y(n)}"/><text x="${L - 6}" y="${y(n) + 4}" text-anchor="end">${n}</text>`).join("")}
    ${xt.map((t) => `<text x="${x(t)}" y="${H - 4}" text-anchor="middle">${t}s</text>`).join("")}
    ${mv ? `<path d="${mv}" fill="none" stroke="#3a4152" stroke-width="1.5"/>` : ""}
    <path d="${path(series.in)}" fill="none" stroke="var(--in)" stroke-width="2.5"/>
    <path d="${path(series.out)}" fill="none" stroke="var(--out)" stroke-width="2.5"/>
    <line id="chartHead" y1="${T}" y2="${H - B}" stroke="var(--accent)" stroke-width="1.5"/>`;
  $("#legend").innerHTML = `<span><i style="background:var(--in)"></i>entradas acumuladas</span>
    <span><i style="background:var(--out)"></i>saídas acumuladas</span>
    <span><i style="background:#3a4152"></i>veículos em movimento na cena</span>`;
  $("#chart")._x = x;
}

function renderEvents() {
  $("#evcount").textContent = `(${EV.length})`;
  $("#events").innerHTML = EV.map((e, i) => {
    const g = gateById[e.gate];
    const cls = e.allowed ? e.direction : "bad";
    return `<li data-i="${i}" data-t="${e.t}"><span class="t">${fmtT(e.t)}</span>
      <span><span class="dot" style="background:${rgb(g.color_rgb)}"></span>${g.name}</span>
      <span class="dir ${cls}">${e.allowed ? DIR[e.direction] : "contramão"} · #${e.track_id}</span></li>`;
  }).join("");
  $("#events").onclick = (ev) => {
    const li = ev.target.closest("li");
    if (li) seek(+li.dataset.t - 1.5);
  };
}

let lastShown = -1;
function update(t) {
  const pct = Math.min(1, t / DUR);
  const tr = $(".lane .track");
  if (tr) {
    const box = $("#timeline").getBoundingClientRect(), r = tr.getBoundingClientRect();
    $("#playhead").style.left = `${r.left - box.left + pct * r.width}px`;
  }
  const head = $("#chartHead");
  if (head) { const xx = $("#chart")._x(Math.min(t, DUR)); head.setAttribute("x1", xx); head.setAttribute("x2", xx); }

  const past = EV.filter((e) => e.t <= t);
  if (past.length === lastShown) return;
  const newly = past.length > lastShown ? past.slice(Math.max(0, lastShown)) : [];
  lastShown = past.length;
  for (const el of document.querySelectorAll(".num[data-g]")) {
    const n = past.filter((e) => e.gate === el.dataset.g && e.direction === el.dataset.d && e.allowed).length;
    el.firstChild.nodeValue = n;
  }
  const net = past.filter((e) => e.allowed && e.direction === "in").length - past.filter((e) => e.allowed && e.direction === "out").length;
  $("#net").firstChild.nodeValue = (net > 0 ? "+" : "") + net;
  document.querySelectorAll("#events li").forEach((li) => li.classList.toggle("past", +li.dataset.t <= t));
  for (const e of newly) {
    const k = $(`#kpi-${e.gate}`);
    if (k) { k.classList.remove("flash"); void k.offsetWidth; k.classList.add("flash"); }
  }
}

function renderEval(e) {
  $("#evalcard").hidden = false;
  const pct = (x) => (x == null ? "—" : `${Math.round(x * 100)}%`);
  const rows = Object.entries(e.per_gate).filter(([, v]) => v.truth || v.system).map(([k, v]) => {
    const [g, d] = k.split(":");
    return `<tr><td>${gateById[g]?.name ?? g}</td><td>${DIR[d]}</td><td>${v.truth}</td>
      <td class="${v.truth === v.system ? "ok" : "diff"}">${v.system}</td></tr>`;
  }).join("");
  const issues = [
    ...e.false_positive_events.map((x) => `<li>Falso positivo em ${fmtT(x.t)} — ${gateById[x.gate]?.name}, ${DIR[x.direction]} (#${x.track_id})</li>`),
    ...e.missed_events.map((x) => `<li>Perdido em ${fmtT(x.t)} — ${gateById[x.gate]?.name}, ${DIR[x.direction]}${x.note ? ` · ${x.note}` : ""}</li>`),
  ].join("");
  $("#eval").innerHTML = `
    <div class="evalgrid">
      <div class="stat"><div class="v">${e.true_positives}</div><div class="l">passagens corretas</div></div>
      <div class="stat"><div class="v">${e.false_positives}</div><div class="l">falsos positivos</div></div>
      <div class="stat"><div class="v">${e.missed}</div><div class="l">não detectadas</div></div>
      <div class="stat"><div class="v">${pct(e.precision)}</div><div class="l">precisão</div></div>
      <div class="stat"><div class="v">${pct(e.recall)}</div><div class="l">revocação</div></div>
    </div>
    <table><thead><tr><th>Portal</th><th>Sentido</th><th>Contagem manual</th><th>Sistema</th></tr></thead><tbody>${rows}</tbody></table>
    ${issues ? `<ul class="notes">${issues}</ul>` : `<p class="notes">Todas as passagens batem com a contagem manual (tolerância de ${e.tolerance_s}s).</p>`}`;
}

boot();
