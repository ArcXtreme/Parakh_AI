/* The demo page. It talks to the Python server when one is there, and to the
   built-in copy of the engine (engine.js) everywhere else. */
{
  const $ = (id) => document.getElementById(id);
  const P = Parakh, rs = P.rs;
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const plain = (p, d) => (d ? P.inMoney(rs(p), d) : rs(p)).replace(/₹|Kč /, '');
  const monthName = (m) => P.MON[+m.slice(5)][0] + P.MON[+m.slice(5)].slice(1).toLowerCase();
  const MONTHS = ['2026-04', '2026-05', '2026-06', '2026-07', '2026-08', '2026-09'];
  const keep = { get(k) { try { return JSON.parse(localStorage.getItem('parakh-' + k)); } catch { return null; } }, set(k, v) { try { localStorage.setItem('parakh-' + k, JSON.stringify(v)); } catch { /* private window */ } } };
  const TRICK = Object.fromEntries(P.TACTICS.map(([k, name, text]) => [k, { name, text }]));
  const REAL_TRICK = Object.fromEntries(P.Real.TRICKS.map(([k, name, text]) => [k, { name, text }]));
  const YOURS = { 'you:pay': 'a changed salary', 'you:in': 'changed money in', 'you:fixed': 'a changed fixed payment', 'you:out': 'changed spending', 'you:papers': 'changed papers' };
  const trickName = (k) => (TRICK[k] ? TRICK[k].name : YOURS[k] || k);
  const lessonsKey = 'lessons2';
  let api, model, real, sampler = null;

  // ---- two ways to reach the engine ----
  function localApi(engine) {
    return {
      kind: 'browser',
      makeCase: async (s) => P.makeCase(s), examine: async (d) => engine.examine(d),
      learn: async (d, t) => { const r = engine.learn(d, t); saveLessons(engine); return r; },
      attack: async () => { const r = engine.attack(); if (r.lesson) saveLessons(engine); return r; },
      lessons: async () => engine.lessons(), reset: async () => { engine.reset(); saveLessons(engine); },
      run: (d, o) => engine.run(d, o), stop: async () => {},
      decide: async (id, c, r) => { const out = engine.decide(id, c, r); keep.set('cases', { key: engine.cases.key, list: engine.cases.list.slice(-200) }); return out; },
      cases: async () => engine.cases.list, forgetCases: async () => { engine.cases.list = []; keep.set('cases', { key: engine.cases.key, list: [] }); },
      async readFile(bytes, name, slips, password) {
        const docs = /\.csv$/i.test(name) ? ParakhIntake.fromCsv(new TextDecoder().decode(bytes)) : await ParakhIntake.fromPdf(bytes, password);
        return slips ? ParakhIntake.addPayslips(docs, slips) : docs;
      },
    };
  }
  const base64 = (bytes) => { let t = ''; for (let i = 0; i < bytes.length; i += 8192) t += String.fromCharCode(...bytes.subarray(i, i + 8192)); return btoa(t); };
  const saveLessons = (engine) => keep.set(lessonsKey, engine.memory.episodes);
  function serverApi() {
    const post = async (url, body) => { const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) }); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'The server had a problem.'); return r; };
    const json = async (url, body) => (await post(url, body)).json();
    return {
      kind: 'python',
      makeCase: async (s) => (await fetch('api/case/' + s)).json(), examine: (docs) => json('api/examine', { docs }),
      learn: (docs, trick) => json('api/learn', { docs, trick, who: 'you' }), attack: () => json('api/attack'),
      lessons: async () => (await fetch('api/memory')).json(), reset: () => json('api/reset'),
      cases: async () => (await fetch('api/cases')).json(), forgetCases: () => json('api/cases/clear'),
      readFile: (bytes, name, slips, password) => json('api/read', { file: base64(bytes), name, slips: slips ? base64(slips) : '', password: password || '' }),
      async run(docs, { onEvent, live, spoil }) {
        const reader = (await post('api/run', { docs, live, spoil })).body.getReader(), dec = new TextDecoder();
        let buf = '';
        for (;;) {
          const { done, value } = await reader.read();
          buf += dec.decode(value || new Uint8Array(), { stream: !done });
          const lines = buf.split('\n');
          buf = lines.pop();
          for (const l of lines) if (l) onEvent(JSON.parse(l));
          if (done) return;
        }
      },
      stop: (id) => json('api/stop/' + id), decide: (id, choice, reason) => json('api/decide/' + id, { choice, reason }),
    };
  }

  // ---- tabs ----
  const TABS = ['review', 'fool', 'duel', 'how'];
  function show(tab) {
    for (const t of TABS) { $(t).hidden = t !== tab; $('t-' + t).setAttribute('aria-selected', t === tab); $('t-' + t).tabIndex = t === tab ? 0 : -1; }
    if (tab === 'duel') drawChart();
    if (tab === 'fool' && fool.docs) drawFool();
  }
  for (const t of TABS) $('t-' + t).onclick = () => { show(t); try { history.replaceState(null, '', '#' + t); } catch { /* not allowed here */ } scrollTo(0, 0); };
  document.querySelector('nav').addEventListener('keydown', (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    const now = TABS.findIndex((t) => $('t-' + t).getAttribute('aria-selected') === 'true'), next = TABS[(now + step + TABS.length) % TABS.length];
    $('t-' + next).click(); $('t-' + next).focus();
  });
  addEventListener('hashchange', () => { const h = location.hash.slice(1); if (TABS.includes(h)) show(h); });

  // ---- the paper: one month of the statement ----
  function paperRows(docs, month, { marks = {}, edited = new Set(), live = false } = {}) {
    const rows = docs.statement.rows, first = rows.findIndex((r) => r.date.slice(0, 7) === month);
    if (first < 0) return '';
    const before = first ? rows[first - 1].balance : docs.statement.opening;
    const cell = (r, field, text) => {
      const hit = marks[r.n]?.field === field || (field !== 'balance' && ['credit', 'debit'].includes(marks[r.n]?.field)) ? ' hit' : '', mine = edited.has(r.n + field) ? ' mine' : '';
      return live ? `<button class="cell${hit}${mine}" data-row="${r.n}" data-field="${field}" aria-label="Row ${r.n}, ${field}, ${text}. Change it">${text}</button>` : `<span class="cell${hit}${mine}" style="display:grid;align-items:center">${text}</span>`;
    };
    return `<tr><td></td><td class="what mute">Brought forward</td><td></td><td class="r" style="padding-right:10px">${plain(before, docs)}</td></tr>` + rows.filter((r) => r.date.slice(0, 7) === month).map((r) => {
      const field = r.credit || (!r.debit && /FROM|^Transfer in|^Cash deposit|Interest/.test(r.text)) ? 'credit' : 'debit', m = marks[r.n];
      return `<tr id="row-${r.n}" class="${m ? m.mood : ''}"><td>${+r.date.slice(8)} ${monthName(month)}<small>Row ${r.n}</small></td><td class="what">${esc(r.text.replace('/', ' '))}</td><td class="r">${cell(r, field, (field === 'credit' ? '+' : '−') + plain(r[field], docs))}</td><td class="r">${cell(r, 'balance', plain(r.balance, docs))}</td></tr>`;
    }).join('');
  }
  const summary = (d) => [['Opening', d.statement.opening], ['Money in', d.statement.credits], ['Money out', d.statement.debits], ['Closing', d.statement.closing]].map(([k, v]) => `<div><dt>${k}</dt><dd>${P.inMoney(rs(v), d)}</dd></div>`).join('');

  // ---- tab 1: can you fool it ----
  const fool = { seed: 21, base: null, docs: null, edits: [], month: '2026-07', marks: {}, done: null, trick: null };
  const score = keep.get('score') || { caught: 0, past: 0, false: 0 };
  const find = (docs, e) => (e.at === 'row' ? docs.statement.rows[e.n - 1] : e.at === 'slip' ? docs.slips[e.n] : docs.form);
  function apply() {
    fool.docs = P.copy(fool.base);
    for (const e of fool.edits) find(fool.docs, e)[e.field] = e.to;
  }
  function drawFool() {
    const d = fool.docs, live = !fool.done, edited = new Set(fool.edits.filter((e) => e.at === 'row').map((e) => e.n + e.field));
    const old = d.kind === 'real', unit = old ? 'Kč' : '₹', months = P.Real.monthsOf(d.statement);
    $('f-name').textContent = old ? `Account ${d.account}, Czech Republic` : `${d.form.name}, ${d.statement.bank}`;
    $('f-sums').innerHTML = summary(d);
    $('f-h1').textContent = 'Amount ' + unit; $('f-h2').textContent = 'Balance ' + unit;
    const bad = new Set(Object.keys(fool.marks).map((n) => d.statement.rows[n - 1]?.date.slice(0, 7)));
    $('f-months').innerHTML = months.map((m) => `<button data-m="${m}" aria-pressed="${m === fool.month}">${monthName(m)}${old ? ' ' + m.slice(0, 4) : ''}${bad.has(m) ? '<i></i>' : ''}</button>`).join('');
    $('f-rows').innerHTML = paperRows(d, fool.month, { marks: fool.marks, edited, live });
    const papers = new Set(fool.edits.filter((e) => e.at !== 'row').map((e) => e.at + e.n + e.field));
    const box = (at, n, field, v) => (live ? `<button class="cell${papers.has(at + n + field) ? ' mine' : ''}" data-at="${at}" data-n="${n}" data-field="${field}" aria-label="${field}, ${plain(v)}. Change it">${plain(v)}</button>` : `<span class="cell" style="display:grid;align-items:center">${plain(v)}</span>`);
    $('f-more').innerHTML = old ? '' : `<div class="paper"><h3>Payslips</h3><table><thead><tr><th>Month</th><th class="r">Gross ₹</th><th class="r">Take-home ₹</th></tr></thead><tbody>${d.slips.map((s, i) => `<tr><td>${monthName(s.month)}</td><td class="r">${box('slip', i, 'gross', s.gross)}</td><td class="r">${box('slip', i, 'net', s.net)}</td></tr>`).join('')}</tbody></table></div>
      <div class="paper"><h3>Loan form</h3><table><tbody><tr><td>Monthly income ₹</td><td class="r">${box('form', 0, 'income', d.form.income)}</td></tr><tr><td>Loan payments declared ₹</td><td class="r">${box('form', 0, 'emis', d.form.emis)}</td></tr><tr><td>Loan asked for</td><td class="r" style="padding-right:10px">${rs(d.form.amount)}, ${d.form.months} months</td></tr></tbody></table></div>`;
    const n = fool.edits.length;
    $('f-count').innerHTML = n ? `You changed ${n} number${n > 1 ? 's' : ''}. <button id="f-undo" style="border:0;background:none;color:inherit;text-decoration:underline;min-height:44px">Undo</button>` : 'You haven\'t changed anything yet.';
    $('f-dock').hidden = !n || !!fool.done || $('fool').hidden;
    $('f-dockn').textContent = `${n} change${n > 1 ? 's' : ''}`;
    if (n) $('f-undo').onclick = () => { fool.edits.pop(); apply(); drawFool(); };
    $('s-caught').textContent = score.caught; $('s-past').textContent = score.past; $('s-false').textContent = score.false;
  }
  async function lessonLine() {
    const { lessons } = await api.lessons();
    $('f-lessons').textContent = fool.real ? 'For real statements, Parakh uses a model trained on 118,696 genuine and altered ones.' : lessons.length ? `Parakh remembers ${lessons.length} fake${lessons.length > 1 ? 's' : ''} that got past. Latest: ${trickName(lessons[lessons.length - 1].trick).toLowerCase()}.` : 'Parakh has no lessons yet, so it relies on the sums. Run the duel to teach it.';
  }
  function idle() { $('f-panel').className = 'panel'; $('f-idle').hidden = false; $('f-result').hidden = true; }
  async function newFile(seed) {
    fool.seed = seed ?? 1 + Math.floor(Math.random() * 89999);
    if (fool.real) { fool.base = P.copy(real.loans[fool.seed % real.loans.length]); delete fool.base.outcome; } else fool.base = await api.makeCase(fool.seed);
    const months = P.Real.monthsOf(fool.base.statement);
    Object.assign(fool, { edits: [], marks: {}, done: null, trick: null, month: months[Math.min(3, months.length - 1)] });
    $('f-made').setAttribute('aria-pressed', !fool.real); $('f-real').setAttribute('aria-pressed', !!fool.real);
    $('f-about').textContent = fool.real ? "A real customer's statement from a Czech bank, made anonymous before it was released. Amounts are in koruna." : 'The person, employer and bank are invented. Payslips and the loan form are below the statement.';
    apply(); idle(); drawFool(); lessonLine();
  }
  $('f-new').onclick = () => newFile();
  $('f-made').onclick = () => { fool.real = false; newFile(21); };
  $('f-real').onclick = () => { fool.real = true; newFile(); };
  $('f-months').onclick = (e) => { const b = e.target.closest('button'); if (b) { fool.month = b.dataset.m; drawFool(); } };
  $('fool').addEventListener('click', (ev) => {
    const b = ev.target.closest('button.cell');
    if (!b || fool.done) return;
    const at = b.dataset.at || 'row', n = +(b.dataset.row || b.dataset.n), field = b.dataset.field, now = find(fool.docs, { at, n })[field];
    const input = Object.assign(document.createElement('input'), { className: 'cell', value: now / 100, inputMode: 'decimal', id: 'f-edit' });
    input.setAttribute('aria-label', 'New amount in rupees');
    b.replaceWith(input); input.focus(); input.select();
    let over = false;
    const save = (ok) => {
      if (over) return;
      over = true;
      const v = Math.round(parseFloat(input.value.replace(/[₹,\s]/g, '')) * 100);
      if (ok && Number.isFinite(v) && v >= 0 && v < 1e11 && v !== now) {
        const old = fool.edits.findIndex((e) => e.at === at && e.n === n && e.field === field), from = find(fool.base, { at, n })[field];
        if (old >= 0) fool.edits.splice(old, 1);
        if (v !== from) fool.edits.push({ at, n, field, from, to: v });
        apply();
      }
      drawFool();
    };
    input.onblur = () => save(true);
    input.onkeydown = (e) => { if (e.key === 'Enter') save(true); if (e.key === 'Escape') save(false); };
  });
  function kindOf(edits) {
    const e = edits[0];
    if (!e || e.at !== 'row') return 'you:papers';
    const r = fool.base.statement.rows[e.n - 1], t = r.text;
    return t.includes('SALARY') ? 'you:pay' : r.credit ? 'you:in' : /RENT|HOME FAMILY|^ACH/.test(t) ? 'you:fixed' : 'you:out';
  }
  async function check() {
    const level = fool.trick ? 0 : +document.querySelector('input[name=fix]:checked').value;
    if (!fool.trick && fool.edits.length) { if (fool.real) P.Real.repairReal(fool.docs, level, fool.base); else P.repair(fool.docs, level); }
    const same = JSON.stringify(fool.docs) === JSON.stringify(fool.base);
    const { findings, look } = await api.examine(fool.docs), hard = findings.filter((f) => f.kind === 'tamper'), caught = hard.length > 0 || look.flag;
    if (same) { if (caught) score.false++; } else if (caught) score.caught++; else score.past++;
    keep.set('score', score);
    fool.marks = {};
    for (const f of hard) for (const n of f.rows) fool.marks[n] ||= { mood: 'bad', field: f.facts.field || (f.check === 'references' ? '' : 'credit') };
    fool.done = { same, caught };
    const firstRow = Object.keys(fool.marks).map(Number).sort((a, b) => a - b)[0];
    if (firstRow) fool.month = fool.docs.statement.rows[firstRow - 1].date.slice(0, 7);
    drawFool();
    const cash = (v) => P.inMoney(rs(v), fool.docs), done = fool.trick && (TRICK[fool.trick] && !fool.real ? TRICK[fool.trick] : REAL_TRICK[fool.trick]);
    const did = done ? `<li><b>What was done</b>${esc(done.name)}. ${esc(done.text)}</li>`
      : fool.edits.map((e) => `<li><b>What you did</b>${e.at === 'row' ? `Row ${e.n}, ${e.field}` : e.at === 'slip' ? `${monthName(fool.base.slips[e.n].month)} payslip` : 'Loan form'}: ${cash(e.from)} became ${cash(e.to)}${level ? ', then redid the sums' : ''}.</li>`).join('');
    const proof = hard.slice(0, 3).map((f) => `<li><b>${esc(f.title)}</b>${esc(f.why)}</li>`).join('') + (hard.length > 3 ? `<li>And ${hard.length - 3} more mismatches.</li>` : '');
    const pattern = look.flag ? `<li><b>${look.like ? `The pattern looks like lesson ${look.like.id}: ${esc(trickName(look.like.trick).toLowerCase())}` : 'The pattern looks like an altered statement'}</b>${look.reasons.length ? `It stands out because of ${esc(look.reasons.slice(0, 2).map((r) => r.text).join(' and '))}.` : ''}</li>` : '';
    let mood, head, body, extra = '';
    if (same) [mood, head, body] = caught ? ['past', 'False alarm.', `<p style="margin-top:8px">Nothing was changed, but the pattern looked odd to me. That happens to about 3 in 100 genuine files.</p><ul class="why">${proof}${pattern}</ul>`] : ['calm', 'Nothing found.', '<p style="margin-top:8px">You didn\'t change anything, so that\'s right.</p>'];
    else if (caught) [mood, head, body] = ['caught', hard.length ? 'Caught.' : fool.real ? 'Caught, from the pattern.' : 'Caught, from memory.', `<ul class="why">${proof}${pattern}${did}</ul>`];
    else { [mood, head, body] = ['past', 'You got past me.', `<p style="margin-top:8px">${fool.real ? 'Every sum agrees and the pattern looks normal. I miss about 1 in 9 changes like this, so the officer still needs a copy straight from the bank.' : 'Every sum agrees and nothing in my memory looks like this.'}</p><ul class="why">${did}</ul>`]; extra = fool.real ? '' : '<button class="btn main" id="f-teach">Teach Parakh this trick</button>'; }
    $('f-panel').className = 'panel ' + mood;
    $('f-idle').hidden = true;
    $('f-result').hidden = false;
    $('f-result').innerHTML = `<h2>${head}</h2>${body}<div class="row" style="margin-top:18px">${extra}<button class="btn${extra ? '' : ' main'}" id="f-again">Try another file</button><button class="btn" id="f-full">Review it in full</button></div>`;
    $('f-again').onclick = () => newFile();
    $('f-full').onclick = () => { review.mine = P.copy(fool.docs); fillKinds('mine'); $('t-review').click(); };
    if (extra) $('f-teach').onclick = async () => {
      const btn = $('f-teach'); btn.disabled = true; btn.textContent = 'Learning';
      const r = await api.learn(fool.docs, fool.trick || kindOf(fool.edits));
      btn.replaceWith(Object.assign(document.createElement('p'), { textContent: `Saved as lesson ${r.id}. Now try the same trick on another file.`, style: 'font-weight:700;width:100%' }));
      lessonLine(); refreshDuel();
    };
    const target = innerWidth < 861 ? $('f-panel') : firstRow && $('row-' + firstRow);
    target?.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' });
  }
  $('f-check').onclick = $('f-check2').onclick = check;
  $('f-options').onclick = () => { $('f-panel').scrollIntoView({ block: 'end' }); $('f-dock').hidden = true; };
  $('f-surprise').onclick = async () => {
    if (fool.real) {
      const some = P.Real.KEYS.filter((k) => P.Real.fitsReal(k, fool.base));
      fool.edits = []; fool.trick = some[Math.floor(Math.random() * some.length)]; fool.docs = P.Real.alterReal(fool.base, fool.trick, fool.seed);
      return check();
    }
    const usable = P.KEYS.filter((k) => k !== 'hide_loan' || fool.base.form.emis > 0), k = usable[Math.floor(Math.random() * usable.length)];
    fool.edits = []; fool.trick = k; fool.docs = P.alter(fool.base, k, fool.seed);
    await check();
  };

  // ---- tab 2: the duel ----
  const duel = { on: false, history: [], feed: [], n: 0 };
  function drawDuel(exam, now) {
    $('d-now').textContent = exam.caught;
    $('d-false').textContent = `${exam.false_alarms} of ${exam.genuine} genuine files flagged by mistake`;
    $('d-tricks').innerHTML = P.TACTICS.map(([k, name, text], i) => {
      const v = exam.by[k], state = i < 5 ? 'Breaks the sums' : v >= 80 ? 'Learned' : v >= 40 ? 'Partly learned' : 'Gets past';
      return `<div class="trick ${i < 5 ? '' : v >= 40 ? 'learned' : 'past'} ${k === now ? 'now' : ''}"><div><b>${esc(name)}</b><small>${esc(text)}</small></div><div class="bar" title="${v}% caught in the exam"><i style="width:${v}%"></i></div><div><b class="num">${v}%</b> <span class="mute" style="font-size:14px">${state}</span></div></div>`;
    }).join('');
    $('d-feed').innerHTML = duel.feed.length ? duel.feed.slice(0, 7).map((a) => `<li><span class="tag ${a.caught ? (a.by === 'memory' ? 'mem' : '') : 'past'}">${a.caught ? 'Caught' : 'Got past'}</span><div><b>${esc(trickName(a.trick))}</b><br><span class="mute">${esc(a.how)}${a.lesson ? `. Saved as lesson ${a.lesson}` : ''}</span></div></li>`).join('') : '<li class="mute">None yet. Start the duel.</li>';
    $('d-table').innerHTML = duel.history.map((h, i) => `<tr><td>${i ? i : 'Start'}</td><td class="r">${h.caught}</td><td class="r">${h.false_alarms}</td></tr>`).join('');
    drawChart();
  }
  function drawChart(at) {
    const svg = $('chart'), W = svg.clientWidth, H = 230, hs = duel.history;
    if (!W || !hs.length) return;
    const L = 34, R = 54, T = 14, B = 30, n = Math.max(20, hs.length - 1), x = (i) => L + (W - L - R) * i / n, y = (v) => T + (H - T - B) * (1 - v / 100);
    let d = `M${x(0)} ${y(hs[0].caught)}`;
    for (let i = 1; i < hs.length; i++) d += `H${x(i)}V${y(hs[i].caught)}`;
    const last = hs.length - 1, ticks = [0, 5, 10, 15, 20, 30, 40, 60, 80, 100].filter((t) => t <= n && (n <= 20 || t % 20 === 0));
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.innerHTML = [0, 50, 100].map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L - 8}" y="${y(v) + 5}" text-anchor="end" font-size="14" fill="var(--mute)">${v}</text>`).join('')
      + ticks.map((t) => `<text x="${x(t)}" y="${H - 8}" text-anchor="middle" font-size="14" fill="var(--mute)">${t === 0 ? 'Start' : t}</text>`).join('')
      + `<path d="${d}" fill="none" stroke="var(--red)" stroke-width="3" stroke-linejoin="round"/>`
      + (at === undefined ? `<circle cx="${x(last)}" cy="${y(hs[last].caught)}" r="6" fill="var(--red)" stroke="var(--bg)" stroke-width="2"/><text x="${x(last) + 12}" y="${y(hs[last].caught) + 6}" font-size="18" font-weight="700" fill="var(--ink)">${hs[last].caught}</text>`
        : `<line x1="${x(at)}" x2="${x(at)}" y1="${T}" y2="${H - B}" stroke="var(--ink)"/><circle cx="${x(at)}" cy="${y(hs[at].caught)}" r="6" fill="var(--red)" stroke="var(--bg)" stroke-width="2"/>`);
    $('d-tip').textContent = at === undefined ? 'Fakes caught in the exam after each attack' : `${at ? 'After attack ' + at : 'At the start'}: ${hs[at].caught} of 100 fakes caught, ${hs[at].false_alarms} of 200 genuine files flagged`;
    svg.onpointermove = svg.onpointerdown = (e) => { const i = Math.round((e.clientX - svg.getBoundingClientRect().left - L) / (W - L - R) * n); drawChart(Math.max(0, Math.min(last, i))); };
    svg.onpointerleave = () => drawChart();
  }
  const sizes = new ResizeObserver(() => { if (!$('duel').hidden) drawChart(); });
  sizes.observe($('chart'));
  async function refreshDuel() {
    const { exam } = await api.lessons();
    if (!duel.history.length) duel.history = [exam]; else if (!duel.on) duel.history[duel.history.length - 1] = exam;
    drawDuel(exam);
  }
  $('d-go').onclick = async () => {
    if (duel.on) { duel.on = false; return; }
    duel.on = true; $('d-reset').disabled = true; $('d-end').hidden = true;
    for (let i = 0; i < 20 && duel.on; i++) {
      $('d-go').textContent = 'Pause';
      const a = await api.attack();
      duel.feed.unshift(a); duel.history.push(a.exam);
      drawDuel(a.exam, a.trick);
      await wait(a.caught ? 420 : 760);
      const four = duel.feed.slice(0, 4), left = P.KEYS.filter((k) => a.exam.by[k] < 40);
      if (four.length === 4 && left.length && four.every((x) => left.includes(x.trick))) {
        $('d-end').hidden = false;
        $('d-end').innerHTML = `<h2>The challenger is down to ${left.length === 1 ? 'one trick' : left.length + ' tricks'}.</h2><p style="margin-top:8px">${left.map((k) => `“${esc(trickName(k))}”`).join(' and ')} still get past. Every sum agrees, so the papers alone can't prove it. That's when a careful officer asks the bank for the statement directly.</p>`;
        break;
      }
    }
    duel.on = false; $('d-reset').disabled = false; $('d-go').textContent = 'Keep attacking';
    lessonLine();
  };
  $('d-reset').onclick = async () => { await api.reset(); duel.history = []; duel.feed = []; $('d-end').hidden = true; $('d-go').textContent = 'Start the duel'; await refreshDuel(); lessonLine(); };

  // ---- tab 1: check a loan file ----
  const review = { docs: null, id: null, on: false, halt: false, mine: null, rules: [], evidence: {}, bytes: null, loan: null, digging: false };
  const TOOL = { read_documents: 'Read the documents', check_pdf: 'Look inside the PDF', check_balance: 'Recompute the balances', check_totals: 'Compare the summary', check_references: 'Check the references', check_interest: "Recompute the bank's interest", check_payslips: 'Compare the payslips', check_form: 'Compare the form', recall_memory: 'Look for an odd pattern', trace_pattern: 'Trace the odd rows', hold_assessment: 'Put the risk score on hold', rebuild_original: 'Put the likely figures back', recall_cases: 'Look at earlier cases', request_documents: 'Ask for the missing papers', check_affordability: 'Check affordability', score_risk: 'Score the risk', search_rules: 'Search the rules' };
  const DIG = ['hold_assessment', 'rebuild_original', 'trace_pattern', 'request_documents'];
  function fillKinds(pick) {
    $('r-kind').innerHTML = (review.mine ? '<option value="mine">The file you just changed</option>' : '')
      + '<option value="genuine">An invented applicant with honest papers</option><option value="noslips">An application without payslips</option><option value="loan">A real loan, outcome hidden</option>'
      + `<optgroup label="Invented files, altered">${P.TACTICS.map(([k, name]) => `<option value="${k}">${esc(name)}</option>`).join('')}</optgroup>`;
    if (pick) $('r-kind').value = pick;
  }
  function formLine(d) {
    const f = d.form || {}, m = (v) => P.inMoney(rs(v), d);
    $('r-form').innerHTML = [['Applicant', f.name], ['Employer', f.employer], ['Asked for', f.amount && m(f.amount)], ['Monthly payment', f.payment && m(f.payment)], ['Period', f.months && f.months + ' months'], ['For', f.purpose], ['Income on the form', f.income && m(f.income)]].filter(([, v]) => v).map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('');
  }
  const bytesOf = async (url) => new Uint8Array(await (await fetch(url)).arrayBuffer());
  let samples = null;
  async function sampleFile(k) {
    samples ||= Object.fromEntries(Object.entries(await (await fetch('samples/samples.json')).json()).map(([n, v]) => [n, typeof v === 'string' ? Uint8Array.from(atob(v), (c) => c.charCodeAt(0)) : v]));
    review.bytes = samples[k];
    const docs = await api.readFile(samples[k], k + '.pdf', samples.payslips);
    docs.form = P.copy(samples.forms[k]);
    docs.id = { genuine: 'Genuine statement', clumsy: 'Quick edit', careful: 'Careful edit' }[k];
    return docs;
  }
  async function listFile(k) {
    review.bytes = null;
    if (k === 'mine') return review.mine;
    if (k === 'loan') {
      const n = (keep.get('loan') ?? Math.floor(Math.random() * real.loans.length)) % real.loans.length, { outcome, ...d } = P.copy(real.loans[n]);
      keep.set('loan', n + 7);
      review.loan = outcome;
      return d;
    }
    let s = 1 + Math.floor(Math.random() * 89999), c = await api.makeCase(s);
    while (k === 'hide_loan' && !c.form.emis) c = await api.makeCase(++s);
    if (k === 'noslips') c.slips = [];
    return P.TACTICS.some(([t]) => t === k) ? P.alter(c, k, s) : c;
  }

  // the PDF on screen, with a box around each piece of proof
  let library = null;
  const addScript = (src) => new Promise((ok, no) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = () => no(new Error('The PDF reader could not load. Reload the page and try again.')); document.head.append(s); });
  const loadPdf = () => (library ||= addScript('pdf/pdf.min.js').then(() => addScript('pdf/pdf.worker.min.js')).catch((e) => { library = null; throw e; }));
  async function drawPages(bytes, password) {
    const box = $('r-doc');
    $('r-work').classList.toggle('nodoc', !bytes);
    box.innerHTML = '';
    if (!bytes) return;
    box.innerHTML = '<div class="pages" id="r-pages" tabindex="0" role="region" aria-label="The statement"></div>';
    const doc = await ParakhIntake.openPdf(bytes, password), wide = innerWidth <= 860 ? 680 : Math.min(760, $('r-pages').clientWidth - 20 || 340), dense = Math.min(2.5, Math.max(1.5, devicePixelRatio || 1));
    for (let p = 0; p < Math.min(doc.numPages, 12); p++) {
      const page = await doc.getPage(p + 1), one = page.getViewport({ scale: 1 }), view = page.getViewport({ scale: wide / one.width * dense }), c = document.createElement('canvas'), wrap = document.createElement('div');
      c.width = view.width; c.height = view.height; c.setAttribute('aria-label', `Page ${p + 1}`); c.setAttribute('role', 'img');
      Object.assign(wrap, { className: 'page', id: 'pg-' + p }); Object.assign(wrap.dataset, { w: one.width, h: one.height });
      wrap.append(c);
      $('r-pages').append(wrap);
      await page.render({ canvasContext: c.getContext('2d'), viewport: view }).promise;
    }
  }
  function boxesOf(e) {
    if (e.boxes?.length) return e.boxes;
    return e.kind === 'tamper' && review.bytes ? (e.rows || []).map((n) => review.places?.[n - 1]).filter(Boolean) : [];
  }
  function drawMarks(ev, go) {
    if (!$('r-pages')) return;
    for (const m of $('r-pages').querySelectorAll('.mark')) m.remove();
    const taken = new Set();
    for (const [k, e] of Object.entries(ev)) for (const b of boxesOf(e)) {
      const pg = $('pg-' + b.p), at = [b.p, b.x0, b.y0].join();
      if (!pg || taken.has(at)) continue;
      taken.add(at);
      const w = +pg.dataset.w, h = +pg.dataset.h, m = document.createElement('div');
      m.className = 'mark'; m.dataset.k = k; m.title = e.title;
      m.style.cssText = `left:${b.x0 / w * 100}%;top:${b.y0 / h * 100}%;width:${(b.x1 - b.x0) / w * 100}%;height:${(b.y1 - b.y0) / h * 100}%`;
      const line = [...pg.querySelectorAll('.mark')].find((x) => Math.abs(parseFloat(x.style.top) - b.y0 / h * 100) < 0.6), tag = line?.querySelector('b');
      if (!tag) m.innerHTML = `<b>${k}</b>`; else if (!tag.textContent.split(' ').includes(k)) tag.textContent += ' ' + k;
      pg.append(m);
    }
    if (go) jump(go);
  }
  function jump(k) {
    const box = $('r-pages'), b = box && review.evidence[k] && boxesOf(review.evidence[k])[0], pg = b && $('pg-' + b.p);
    if (!pg) return;
    const s = pg.clientWidth / pg.dataset.w;
    box.scrollTo({ top: pg.offsetTop + b.y0 * s - box.clientHeight / 2, left: pg.offsetLeft + b.x1 * s - box.clientWidth + 40, behavior: 'smooth' });
  }
  function route(n, hot) {
    $('r-route').hidden = false;
    const all = [...$('r-route').children], to = all.findIndex((li) => li.dataset.n === n);
    for (const [i, li] of all.entries()) { if (li.classList.contains('now') || (n === 'verify' && li.dataset.n === 'write') || (i < to && li.dataset.n === 'plan')) li.classList.add('was'); li.classList.toggle('now', li.dataset.n === n); li.classList.toggle('hot', li.dataset.n === n && !!hot); if (li.dataset.n === n) li.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }
  }
  function onEvent(e) {
    const add = (cls, dot, head, small, text = '') => $('r-steps').insertAdjacentHTML('beforeend', `<li class="${cls}"><span class="dot">${dot}</span><div><b>${head}</b><span class="mute">${small}</span>${text ? `<br>${text}` : ''}</div></li>`);
    if (e.type === 'start') review.id = e.run;
    if (e.type === 'offline') add('warn', '!', "The AI planner isn't available, so the built-in one took over", '');
    if (e.type === 'step') {
      const s = e.step;
      review.rules = e.rules; review.evidence = e.evidence;
      if (DIG.includes(s.tool)) review.digging = true;
      route(review.digging ? 'dig' : 'act', s.mood === 'alert');
      add(s.mood === 'ok' ? '' : s.mood, s.i, TOOL[s.tool], esc(s.why) + (s.by === 'guard rail' ? ' (guard rail)' : '') + (s.tries > 1 ? ' (second try)' : ''), esc(s.result));
      drawMarks(e.evidence, s.found.find((k) => e.evidence[k]?.kind === 'tamper'));
    }
    if (e.type === 'verify') {
      route('verify', !e.ok);
      add(e.ok ? '' : 'alert', e.ok ? '✓' : '↺', e.ok ? 'The verifier passed the note' : 'The verifier sent the note back', e.ok ? `${e.points} points, each traced to evidence and a rule` : 'It has to be written again.', e.ok ? '' : esc(e.problems.slice(0, 3).join(' ')));
    }
    if (e.type === 'stopped') { $('r-out').innerHTML = '<div class="panel calm"><h2>Stopped.</h2><p style="margin-top:8px">You stopped the agent. No note was written and nothing was decided.</p></div>'; drawLog(e.log); }
    if (e.type === 'note') { route('officer'); drawNote(e); }
  }
  function waterfall(R) {
    let at = R.base;
    const bars = R.reasons.map((x) => { const from = at; at += x.points; return { label: x.label, from, to: at, d: x.points }; }), all = [R.base, ...bars.map((b) => b.to)], lo = Math.min(...all) - 0.15, hi = Math.max(...all) + 0.15, X = (v) => (v - lo) / (hi - lo) * 100;
    const row = (label, l, r, color, text) => `<div><span>${esc(label)}</span><span title="${text}"><i style="left:${l}%;width:${Math.max(r - l, 0.6)}%;background:${color}"></i></span></div>`;
    return `<h3 style="margin-top:20px">Risk band ${R.band} of 5</h3><p class="mute" style="font-size:15px">${R.bad} of ${R.of} real past loans in this band went bad. Each bar starts where the last one ended. Red raises the risk, dark lowers it.</p><div class="fall">${row('Average past loan', X(R.base) - 0.4, X(R.base) + 0.4, 'var(--mute)', 'start')}${bars.map((b) => row(b.label, Math.min(X(b.from), X(b.to)), Math.max(X(b.from), X(b.to)), b.d > 0 ? 'var(--red)' : 'var(--ink)', (b.d > 0 ? '+' : '') + b.d.toFixed(2))).join('')}${row('This loan', X(at) - 0.8, X(at) + 0.8, 'var(--gold)', 'end')}</div>`;
  }
  function drawNote({ note, evidence, rules, log }) {
    const A = evidence.A?.data, R = evidence.R?.data, O = evidence.O?.data, d = review.docs, all = d.statement.rows;
    const rows = review.bytes ? [] : [...new Set(Object.values(evidence).filter((x) => ['tamper', 'pattern rows'].includes(x.kind === 'tamper' ? 'tamper' : x.check)).flatMap((x) => x.rows))].slice(0, 4);
    const cut = rows.map((n) => { const m = {}; m[n] = { mood: evidence.F1?.kind === 'tamper' ? 'bad' : 'odd', field: Object.values(evidence).find((x) => x.rows.includes(n))?.data?.field || 'credit' }; const body = document.createElement('tbody'); body.innerHTML = paperRows(d, all[n - 1].date.slice(0, 7), { marks: m }); const tr = [...body.rows], i = tr.findIndex((t) => t.id === 'row-' + n), near = rows.length > 2 ? [i, i + 1] : [Math.max(0, i - 1), i + 2]; return tr.slice(...near).map((t) => { t.removeAttribute('id'); return t.outerHTML; }).join(''); });
    const bar = (label, v) => `<div class="${v > 50 ? 'over' : ''}"><span>${label}</span><span><i style="width:${Math.min(v, 100)}%"></i><u style="left:50%"></u></span><b class="num">${v}%</b></div>`;
    $('r-out').innerHTML = `<div class="note"><p class="mute">Credit note, waiting for your decision</p><h2 style="margin-top:4px">${esc(note.headline)}</h2>
      <ol>${note.points.map((p, i) => `<li>${esc(p.text)}<br><button class="cite" data-i="${i}" aria-expanded="false">${esc(p.rule)}</button>${p.evidence.map((k) => (boxesOf(evidence[k]).length ? `<button class="cite" data-jump="${k}">Show ${k}</button>` : `<span class="mute" style="font-size:14px;margin-right:8px">Evidence ${esc(k)}</span>`)).join('')}</li>`).join('')}</ol>
      ${O?.percent_likely ? `<h3 style="margin-top:20px">What the change was hiding</h3><p class="mute" style="font-size:15px">Share of take-home pay that all instalments would use. The line is the 50% limit.</p><div class="both">${bar('As handed in', O.percent_shown)}${bar('Likely original', O.percent_likely)}</div>` : ''}
      ${cut.length ? `<h3 style="margin-top:16px">In the statement</h3><div class="paper"><table><tbody>${cut.join('<tr><td colspan="4" style="height:12px;border:0"></td></tr>')}</tbody></table></div>` : ''}
      ${A ? `<h3 style="margin-top:20px">Share of ${d.kind === 'real' ? 'the money coming in' : 'take-home pay'}</h3><p class="mute" style="font-size:15px">For all instalments. The line is the 50% limit.</p><div class="both">${bar('This loan', A.percent)}</div>` : ''}
      ${R ? waterfall(R) : ''}
      <h3 style="margin-top:20px">Next steps</h3><ul style="margin:6px 0 0;padding-left:20px">${note.steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ul>
      <p class="mute" style="margin-top:12px;font-size:14px">${note.by === 'AI model' ? 'Written by an AI model and checked by the verifier.' : 'Written from a template and checked by the verifier.'}</p>
      <div id="r-decide" style="border-top:2px solid var(--ink);margin-top:18px;padding-top:14px"><label for="r-reason"><b>Your decision</b></label><p class="mute" style="font-size:15px">Parakh may suggest but never decides, as in the loan example in RBI's AI guidance (Annex 5).</p><input id="r-reason" placeholder="Reason (optional)" style="margin:8px 0 12px" autocomplete="off"><div class="row">${['Approve', 'Decline', 'Refer', 'Ask for more'].map((c) => `<button class="btn" data-c="${c}">${c}</button>`).join('')}</div></div></div>`;
    for (const b of $('r-out').querySelectorAll('[data-jump]')) b.onclick = () => { jump(b.dataset.jump); $('r-pages').scrollIntoView({ block: 'nearest', behavior: 'smooth' }); };
    for (const b of $('r-out').querySelectorAll('[data-i]')) b.onclick = () => {
      const next = b.parentElement.querySelector('.rule');
      if (next) { next.remove(); b.setAttribute('aria-expanded', 'false'); return; }
      const id = note.points[b.dataset.i].rule, r = model.rules.rules.find((x) => x.id === id), src = model.rules.sources[id.split(' ')[0]];
      b.setAttribute('aria-expanded', 'true');
      b.parentElement.insertAdjacentHTML('beforeend', `<div class="rule"><b>${esc(r.topic)}</b><br>${esc(r.text)}<br><span class="mute">${esc(src.title)}. ${esc(src.status)}.</span></div>`);
    };
    for (const b of $('r-decide').querySelectorAll('button')) b.onclick = async () => {
      const { log: done } = await api.decide(review.id, b.dataset.c, $('r-reason').value.trim());
      let after = '';
      if (review.loan) {
        const bad = review.loan === 'bad', wise = bad ? b.dataset.c !== 'Approve' : b.dataset.c === 'Approve', t = keep.get('truth') || { right: 0, all: 0 };
        t.all++; t.right += wise ? 1 : 0; keep.set('truth', t);
        after = `<div class="truth"><h3>What really happened</h3><p style="margin-top:4px">${bad ? "This loan went bad. The customer didn't pay it back as agreed." : 'This loan went well. The customer paid as agreed.'} ${wise ? 'Your decision fits.' : bad ? 'You would have lent the money.' : 'You would have turned away a good customer.'}</p><p style="margin-top:6px;font-size:15px">So far you were right on ${t.right} of ${t.all} real loans.</p></div>`;
      }
      $('r-decide').innerHTML = `<p style="font-weight:700">You chose: ${esc(b.dataset.c)}. It's in the log and in case memory.</p>${after}`;
      drawLog(done); drawCases();
    };
    drawLog(log);
  }
  function drawLog(log) {
    const entries = P.copy(log);
    const draw = () => {
      const at = P.Log.brokenAt(entries);
      $('r-log').innerHTML = `<details><summary>Action log, ${entries.length} entries</summary><p>${at ? `<b style="color:var(--red)">The seal breaks at entry ${at}.</b> Someone changed it after it was written.` : 'Every seal matches, so nothing has been changed since it was written.'}</p>
        <div style="overflow-x:auto"><table class="paper log"><thead><tr><th>#</th><th>Who</th><th>What</th><th>Detail</th><th>Seal</th></tr></thead><tbody>${entries.map((e) => `<tr class="${at && e.i >= at ? 'bad' : ''}"><td>${e.i}</td><td>${esc(e.who)}</td><td>${esc(TOOL[e.what] || e.what)}</td><td>${esc(e.detail)}</td><td>${esc(e.seal.slice(0, 8))}</td></tr>`).join('')}</tbody></table></div>
        ${at ? '' : '<button class="btn" id="r-forge" style="margin-top:12px">Secretly edit an old entry</button>'}</details>`;
      if (at) $('r-log').firstElementChild.open = true;
      else $('r-forge').onclick = () => { entries[Math.min(2, entries.length - 1)].detail = 'Nothing to see here.'; draw(); };
    };
    draw();
  }
  async function drawCases() {
    const list = await api.cases();
    $('r-cases').innerHTML = list.length ? `<details><summary>Case memory, ${list.length} case${list.length > 1 ? 's' : ''}</summary><p>Names are stored as codes. The papers aren't stored at all.</p><div style="overflow-x:auto"><table class="paper log"><thead><tr><th>Case</th><th>Employer</th><th>Found in</th><th>Suggested</th><th>Decided</th></tr></thead><tbody>${list.slice(-12).reverse().map((c) => `<tr><td>${c.id}</td><td>${esc(c.employer || 'Not given')}</td><td>${esc([...new Set(c.found.map((f) => f.split(':')[0]))].join(', ') || 'Nothing')}</td><td>${esc(P.ADVICE[c.advice] || c.advice)}</td><td>${esc(c.choice)}</td></tr>`).join('')}</tbody></table></div><button class="btn" id="r-forget" style="margin-top:12px">Forget all cases</button></details>` : '';
    if (list.length) $('r-forget').onclick = async () => { await api.forgetCases(); drawCases(); };
  }
  async function check1(get, password = '') {
    if (review.on) return;
    Object.assign(review, { on: true, halt: false, loan: null, digging: false, evidence: {}, bytes: null });
    const buttons = [...$('r-cards').children, $('r-go'), $('o-go')];
    for (const b of buttons) b.disabled = true;
    for (const id of ['r-steps', 'r-out', 'r-log', 'r-form', 'r-doc', 'r-problem']) $(id).innerHTML = '';
    for (const li of $('r-route').children) li.className = '';
    $('r-stop').hidden = false; $('r-stop').disabled = false; $('r-work').hidden = false; route('plan');
    const live = $('r-live').checked && !$('r-livebox').hidden, ctl = new AbortController(), calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
    review.abort = () => ctl.abort();
    $('r-title').textContent = live && sampler ? 'Steps, planned by Claude' : 'Steps';
    try {
      review.docs = await get();
      formLine(review.docs);
      await drawPages(review.bytes, password);
      review.places = review.bytes ? review.docs.pdf?.places : null;
      $('r-route').scrollIntoView({ block: 'start', behavior: calm ? 'auto' : 'smooth' });
      await api.run(P.copy(review.docs), { onEvent, live, spoil: $('r-spoil').checked, halted: () => review.halt, pace: 420, sample: live ? sampler : null, signal: ctl.signal });
    } catch (e) {
      $('r-work').hidden = !$('r-steps').children.length; $('r-route').hidden = $('r-work').hidden;
      $('r-problem').textContent = e.message || 'Something went wrong. Start it again.';
    }
    review.on = false; $('r-stop').hidden = true;
    for (const b of buttons) b.disabled = false;
  }
  const press = (k) => { for (const b of $('r-cards').children) b.setAttribute('aria-pressed', b.dataset.file === k); $('r-own').hidden = k !== 'own'; $('r-cards').lastElementChild.setAttribute('aria-expanded', k === 'own'); };
  $('r-cards').onclick = (ev) => {
    const b = ev.target.closest('button');
    if (!b || review.on) return;
    press(b.dataset.file);
    if (b.dataset.file !== 'own') check1(async () => { await loadPdf(); return sampleFile(b.dataset.file); });
  };
  $('r-own').onsubmit = (ev) => {
    ev.preventDefault();
    const file = $('o-file').files[0], slips = $('o-slips').files[0], pass = $('o-pass').value, n = (id) => Math.round(parseFloat($(id).value.replace(/[₹,\s]/g, '')) || 0);
    if (!file) return;
    check1(async () => {
      if (file.size > 12e6) throw new Error('That file is larger than 12 MB.');
      await loadPdf();
      const bytes = new Uint8Array(await file.arrayBuffer()), docs = await api.readFile(bytes, file.name, slips ? new Uint8Array(await slips.arrayBuffer()) : null, pass);
      review.bytes = /\.csv$/i.test(file.name) ? null : bytes;
      const f = { name: $('o-name').value.trim(), income: n('o-income') * 100, amount: n('o-amount') * 100, months: n('o-months'), emis: 0 };
      docs.form = Object.fromEntries(Object.entries(f).filter(([k, v]) => v || k === 'emis'));
      if (Object.keys(docs.form).length === 1) docs.form = {};
      return docs;
    }, pass);
  };
  $('r-go').onclick = () => { press(null); check1(() => listFile($('r-kind').value)); };
  $('r-stop').onclick = () => { review.halt = true; $('r-stop').disabled = true; review.abort?.(); if (review.id) api.stop(review.id).catch(() => {}); };

  // ---- tab 4 ----
  function drawHow() {
    const r = model.results, q = model.real_results, x = model.pdf_results, pct = (v) => Math.round(v * 100) + '%', n = (v) => v.toLocaleString('en-IN');
    $('h-facts').innerHTML = [[n(q.sums.caught), `of ${n(q.sums.edits)} single changed numbers found, each at the right row`], [q.sums.genuine_flagged, `of ${n(q.statements)} genuine statements flagged by the sums`], [pct(q.pattern.caught), 'caught when the balances were redone too'], [pct(q.pattern.false_alarms), 'of genuine statements look odd to the pattern model']].map(([a, b]) => `<div><div class="big">${a}</div><p>${b}</p></div>`).join('');
    $('h-note').textContent = `Six months each, ${n(q.rows)} rows, 4,394 accounts. The bank rounded some rows, so differences up to 1 koruna are allowed. The pattern model was tested on ${n(q.pattern.test_genuine)} genuine and ${n(q.pattern.test_altered)} altered statements.`;
    $('h-tricks').innerHTML = P.Real.TRICKS.filter(([k]) => k in q.pattern.by_trick).map(([k, name]) => `<div style="grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) 3em"><span>${esc(name)}</span><span style="background:var(--line);border-radius:3px"><i style="left:0;width:${q.pattern.by_trick[k] * 100}%;background:var(--ink)"></i></span><b class="num">${pct(q.pattern.by_trick[k])}</b></div>`).join('');
    const seen = ['cover', 'font', 'size', 'moved'], hit = seen.reduce((a, k) => a + x.edited[k][0], 0), of = seen.reduce((a, k) => a + x.edited[k][1], 0);
    $('h-tests').innerHTML = [`PDF edits: ${hit} of ${of} found when they left a trace (a covered number, another font or size, a moved amount). None of ${x.edited.clean[1]} were found when the PDF was redrawn cleanly, so then the payslips have to give it away.`,
      `Reading: ${n(x.genuine.rows_right)} of ${n(x.genuine.rows)} rows read correctly in four invented layouts.`,
      `Risk: ${q.risk.auc} AUC on ${q.risk.loans} real loans in cross-validation, where 0.5 is guessing and 1 is perfect. In the riskiest fifth, ${q.risk.bad_by_band[4][0]} of ${q.risk.bad_by_band[4][1]} loans went bad. In the safest, ${q.risk.bad_by_band[0][0]} of ${q.risk.bad_by_band[0][1]}.`,
      `Duel: from ${pct(r.before)} to ${pct(r.after)} of fakes caught after ${r.attacks} attacks, with ${(r.false_alarms * 100).toFixed(1)}% false alarms.`,
      'Verifier: it stopped all 16 false sentences in a small test written after tuning. It also sent back 3 of 16 true ones, which costs a rewrite.'].map((t) => `<li>${t}</li>`).join('');
    $('h-engine').textContent = api.kind === 'python' ? 'Running now: the Python server on this computer.' : 'Running now: the browser copy of the engine. A test checks that it gives the same answers as the Python one.';
  }

  // ---- start ----
  (async () => {
    [model, real] = await Promise.all(['model.json', 'real.json'].map(async (f) => (await fetch(f)).json()));
    const here = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(location.hostname);
    const health = here ? await fetch('api/health').then((r) => (r.ok ? r.json() : null)).catch(() => null) : null;
    await wait(20);
    if (health) {
      api = serverApi();
      $('r-livebox').hidden = !health.llm; $('r-livetext').textContent = 'Let the connected AI model plan and write';
      $('r-where').textContent = 'Your file goes to the Parakh server on this computer. It is read in memory and never saved.';
    } else {
      const engine = new P.Engine({ ...model, pattern: real.pattern, cases: keep.get('cases') || {} }), old = keep.get('lessons2');
      if (Array.isArray(old) && old.length && old.every((e) => Array.isArray(e.z) && e.z.length === P.features(P.makeCase(1)).length)) engine.restore(old);
      api = localApi(engine);
      $('r-where').textContent = 'Your file stays in this browser. Nothing is uploaded or saved.';
      window.claude?.use?.('sample').then((s) => { if (s) { sampler = s; $('r-livebox').hidden = false; $('r-livetext').textContent = 'Let Claude plan and write the review (uses your Claude account, and sends it what the checks found)'; } }).catch(() => {});
    }
    fillKinds('genuine');
    await newFile(fool.seed);
    await refreshDuel();
    drawHow(); drawCases();
    const h = location.hash.slice(1);
    if (TABS.includes(h)) show(h);
  })().catch((e) => { $('r-problem').textContent = 'The page could not load its data. Reload to try again.'; console.error(e); });
}
