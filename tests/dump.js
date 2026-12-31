// Prints what the browser engine says, so the Python test can compare.
const fs = require('fs'), path = require('path'), P = require('../web/engine.js'), I = require('../web/intake.js');
globalThis.pdfjsWorker = require('../web/pdf/pdf.worker.min.js');
const read = (f) => JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'web', f), 'utf8'));
const model = read('model.json'), real = read('real.json'), folder = process.argv[2];
const E = new P.Engine({ rules: model.rules, risk: model.risk, pattern: real.pattern });
(async () => {
  const out = { cases: [], altered: {}, attacks: [], looks: [], reviews: [], real: [], search: {}, pdfs: {}, papers: [], claims: [] };
  for (let s = 0; s < 120; s++) out.cases.push(P.makeCase(s));
  const review = (d, opts = {}, choice = null) => new Promise((ok, no) => {
    const steps = [], checks = [];
    let run;
    E.run(d, { ...opts, onEvent: (e) => { if (e.type === 'start') run = e.run; if (e.type === 'step') steps.push(e.step); if (e.type === 'verify') checks.push(e.problems); if (e.type === 'note') { ok({ steps, checks, note: e.note, evidence: e.evidence }); if (choice) E.decide(run, choice, ''); } } }).catch(no);
  });
  const Challenger = Object.getPrototypeOf(E.challenger).constructor;
  for (const k of P.KEYS) { out.altered[k] = []; for (let s = 0; s < 12; s++) { const c = new Challenger().attack(5000 + s, k)[2]; out.altered[k].push({ docs: c, found: P.runChecks(c), x: P.features(c) }); } }
  for (let i = 0; i < 40; i++) out.attacks.push(E.attack());
  for (const k of P.KEYS) for (const a of out.altered[k]) out.looks.push(E.memory.look(a.docs));
  for (let s = 0; s < 60; s++) out.reviews.push(await review(P.makeCase(s)));
  for (const k of P.KEYS) for (const a of out.altered[k].slice(0, 4)) out.reviews.push(await review(a.docs));
  for (const [i, d] of real.loans.entries()) {
    out.real.push({ docs: d, x: P.Real.featuresReal(d), look: E.look(d), ...(await review(d)) });
    for (const k of P.Real.KEYS) if (P.Real.fitsReal(k, d)) { const a = P.Real.alterReal(d, k, i); out.real.push({ docs: a, x: P.Real.featuresReal(a), look: E.look(a), ...(i < 10 ? await review(a) : {}) }); }
  }
  for (const f of fs.readdirSync(folder).sort()) {
    const bytes = new Uint8Array(fs.readFileSync(path.join(folder, f)));
    out.pdfs[f] = f.endsWith('.csv') ? I.fromCsv(new TextDecoder().decode(bytes)) : f.startsWith('slips') ? (await I.addPayslips({ slips: [] }, bytes)) : await I.fromPdf(bytes);
  }
  // the three demo files, one after another, so that case memory fills up
  const forms = read('samples/forms.json'), get = (n) => new Uint8Array(fs.readFileSync(path.join(__dirname, '..', 'web/samples', n)));
  for (const [n, f, choice] of [['genuine-statement.pdf', 'genuine', 'Decline'], ['clumsy-edit.pdf', 'clumsy', 'Refer'], ['careful-edit.pdf', 'careful', 'Refer'], ['careful-edit.pdf', 'careful', 'Refer']]) {
    const d = await I.addPayslips(await I.fromPdf(get(n)), get('payslips.pdf'));
    d.form = forms[f];
    out.papers.push(await review(d, { spoil: f === 'careful' }, choice));
  }
  const claims = JSON.parse(fs.readFileSync(path.join(__dirname, 'claims.json'))), ev = { genuine: out.papers[0].evidence, careful: out.papers[2].evidence };
  for (const part of ['tuning', 'unseen']) for (const want of ['true', 'false']) for (const [f, text, evidence, rule] of claims[part][want]) {
    const hard = Object.keys(ev[f]).filter((k) => ev[f][k].kind === 'tamper').slice(0, 1);
    out.claims.push(P.verify({ advice: P.adviceFor(ev[f]), headline: 'Note', points: [{ text, evidence, rule }, ...hard.map((k) => ({ text: ev[f][k].title, evidence: [k], rule: 'SP 2.1' }))], steps: [] }, ev[f], E.rules));
  }
  for (const [q] of Object.values(JSON.parse(fs.readFileSync(path.join(__dirname, 'questions.json')))).flat()) out.search[q] = E.rules.search(q, 4).map((r) => r.id);
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
