/* Reads a bank statement or payslip from a PDF or CSV in the browser and looks
   for signs of editing. It mirrors parakh/intake.py. The file never leaves the
   page. PDF text comes from Mozilla's pdf.js, kept in web/pdf/. */
const ParakhIntake = (() => {
  const P = typeof Parakh !== 'undefined' ? Parakh : require('./engine.js');
  const { finding, rs } = P;
  const EDITORS = ['ilovepdf', 'sejda', 'smallpdf', 'pdfescape', 'photoshop', 'illustrator', 'canva', 'foxit', 'pdf-xchange', 'nitro', 'inkscape', 'libreoffice draw',
    'pdffiller', 'wondershare', 'pdfelement', 'master pdf', 'soda pdf', 'pdf24', 'dochub', 'coreldraw', 'acrobat pro', 'pdf editor'];
  const MONTH = Object.fromEntries('jan feb mar apr may jun jul aug sep oct nov dec'.split(' ').map((m, i) => [m, i + 1]));
  const AMOUNT = /^[₹]?-?\d[\d,]*\.\d\d(?:cr|dr)?$/i, isAmount = (w) => AMOUNT.test(w.text);
  const HEADS = [['date', ['date']], ['text', ['particulars', 'narration', 'description', 'details', 'remarks']], ['ref', ['ref', 'reference', 'chq', 'cheque']],
    ['debit', ['debit', 'debits', 'withdrawal', 'withdrawals', 'dr']], ['credit', ['credit', 'credits', 'deposit', 'deposits', 'cr']], ['amount', ['amount']], ['balance', ['balance']]];
  const pad = (n) => String(n).padStart(2, '0');
  class CannotRead extends Error {}

  // ---- words with positions ----
  const WIDE = (c) => (/[0-9]/.test(c) ? 0.556 : /[.,:;'|!il\/ jt()-]/.test(c) ? 0.28 : /[mwMW]/.test(c) ? 0.85 : /[A-Z₹&]/.test(c) ? 0.69 : 0.53);
  async function openPdf(bytes, password = '') {
    const lib = globalThis.pdfjsLib || require('./pdf/pdf.min.js');
    try {
      // isEvalSupported stays off so that a hostile font in a PDF can't run code
      return await lib.getDocument({ data: bytes.slice(), password: password || undefined, isEvalSupported: false, disableFontFace: typeof document === 'undefined', verbosity: 0 }).promise;
    } catch (e) {
      if (e?.name === 'PasswordException') throw new CannotRead('This PDF has a password. Type it in and try again.');
      throw new CannotRead("This file isn't a PDF that can be opened.");
    }
  }
  async function pdfWords(doc) {
    if (doc.numPages > 60) throw new CannotRead('This PDF has more than 60 pages. Send a shorter period.');
    const words = [], sizes = [];
    for (let p = 0; p < doc.numPages; p++) {
      const page = await doc.getPage(p + 1), view = page.getViewport({ scale: 1 }), M = view.transform;
      sizes.push([view.width, view.height]);
      await page.getOperatorList();
      const { items } = await page.getTextContent({ disableCombineTextItems: true });
      let w = null;
      for (const it of items) {
        if (!it.str) { continue; }
        const t = it.transform, x = M[0] * t[4] + M[2] * t[5] + M[4], y = M[1] * t[4] + M[3] * t[5] + M[5], size = Math.round(Math.hypot(t[2], t[3]) * 100) / 100;
        const font = (page.commonObjs.has(it.fontName) ? page.commonObjs.get(it.fontName).name || '' : it.fontName).split('+').pop();
        const chars = [...it.str], total = chars.reduce((a, c) => a + WIDE(c), 0) || 1, unit = it.width / total, single = !/\s/.test(it.str.trim());
        let at = x;
        for (const c of chars) {
          const end = at + WIDE(c) * unit;
          if (/\s/.test(c)) { w = null; at = end; continue; }
          if (!w || Math.abs(w.y - y) > 0.3 || w.font !== font || Math.abs(w.size - size) > 0.05 || at - w.x1 > 0.25 * size || at < w.x1 - 0.5 * size) {
            w = { p, x0: at, x1: end, y, size, font, text: '', exact: single };
            words.push(w);
          }
          w.text += c;
          w.x1 = Math.max(w.x1, end);
          at = end;
        }
      }
    }
    if (words.length < 20) throw new CannotRead("This PDF is a picture, so there's no text to read. Parakh can't read scans yet.");
    return [number(words), sizes];
  }
  async function pdfMeta(doc, bytes) {
    const text = (from, to) => { let s = ''; for (let i = from; i < to; i += 8192) s += String.fromCharCode(...bytes.subarray(i, Math.min(to, i + 8192))); return s; };
    const info = await doc.getMetadata().then((m) => m.info || {}).catch(() => ({}));
    return { producer: info.Producer || '', creator: info.Creator || '', created: info.CreationDate || '', modified: info.ModDate || '', saves: Math.max(1, text(0, bytes.length).split('%%EOF').length - 1), linear: text(0, Math.min(2048, bytes.length)).includes('/Linearized') };
  }

  // ---- small readers ----
  function paise(t) {
    t = t.toLowerCase().replaceAll('₹', '').replaceAll(',', '');
    const sign = t.startsWith('-') || t.endsWith('dr') ? -1 : 1, [a, b] = t.replace(/^-+|-+$/g, '').replace(/(?:cr|dr)$/, '').split('.');
    return sign * (+a * 100 + +b);
  }
  function readDate(texts) {
    for (let k = 1; k <= Math.min(3, texts.length); k++) {
      const t = texts.slice(0, k).join(' ').replace(/^,+|,+$/g, '');
      let m = t.match(/^(\d{4})-(\d\d)-(\d\d)$/), y, mo, d;
      if (m) [y, mo, d] = m.slice(1).map(Number);
      else if ((m = t.match(/^(\d\d?)[/.-](\d\d?)[/.-](\d{4}|\d\d)$/))) [d, mo, y] = m.slice(1).map(Number);
      else {
        m = t.match(/^(\d\d?)[ /-]?([A-Za-z]{3})[a-z]*[ ,/-]*(\d{4}|\d\d)$/);
        if (!m || !MONTH[m[2].toLowerCase()]) continue;
        [d, mo, y] = [+m[1], MONTH[m[2].toLowerCase()], +m[3]];
      }
      if (y < 100) y += 2000;
      if (mo >= 1 && mo <= 12 && d >= 1 && d <= 31 && y >= 1990 && y <= 2100) return [`${y}-${pad(mo)}-${pad(d)}`, k];
    }
    return [null, 0];
  }
  const number = (words) => { words.forEach((w, i) => { w.i = i; }); return words; };
  function linesOf(words) {
    const out = [];
    for (const w of words.slice().sort((a, b) => a.p - b.p || a.y - b.y || a.x0 - b.x0 || a.i - b.i)) {
      const last = out[out.length - 1];
      if (last && last[0].p === w.p && w.y - last[0].y <= 3) last.push(w); else out.push([w]);
    }
    return out.map((ln) => ln.sort((a, b) => a.x0 - b.x0 || a.i - b.i));
  }
  const join = (line) => line.map((b, i) => (i ? (b.x0 - line[i - 1].x1 > 1.5 * b.size ? '  ' : ' ') : '') + b.text).join('');
  const overlap = (v, w) => Math.min(v.x1, w.x1) - Math.max(v.x0, w.x0) > 0.3 * Math.min(v.x1 - v.x0, w.x1 - w.x0);
  const sameLine = (v, w) => v.p === w.p && Math.abs(v.y - w.y) <= 0.5 * Math.min(v.size, w.size);
  function visible(words) {
    const nums = words.filter(isAmount), gone = new Set();
    nums.forEach((w, i) => { for (const v of nums.slice(i + 1)) if (sameLine(v, w) && overlap(v, w)) gone.add(Math.min(v.i, w.i)); });
    return words.filter((w) => !gone.has(w.i));
  }
  function headsOf(line) {
    const cols = {};
    for (const w of line) {
      const parts = w.text.toLowerCase().replace(/[^a-z ]/g, ' ').split(' ').filter(Boolean);
      for (const [key, names] of HEADS) if (!(key in cols) && parts.some((t) => names.includes(t))) { cols[key] = { x0: w.x0, x1: w.x1 }; break; }
    }
    return 'date' in cols && 'balance' in cols && (('debit' in cols && 'credit' in cols) || 'amount' in cols) ? cols : null;
  }
  function summaryLabel(t) {
    t = t.toLowerCase();
    if (t.includes('opening') || t.includes('brought forward') || t.includes('b/f')) return 'opening';
    if (t.includes('closing') || t.includes('carried forward')) return 'closing';
    const some = t.includes('total') || t.includes('money');
    if (some && /debit|withdrawal|out\b/.test(t)) return 'debits';
    if (some && /credit|deposit|in\b/.test(t)) return 'credits';
    return null;
  }
  function readStatement(words) {
    const rows = [], head = {}, names = {};
    let cols = null;
    for (const ln of linesOf(visible(words))) {
      const found = headsOf(ln);
      if (found) { cols = found; continue; }
      const texts = ln.map((w) => w.text);
      if (!cols) for (const part of join(ln).split('  ')) {
        const m = part.match(/^(?:account holder|account name|customer name|name)\s*:?\s+(.+)$/i);
        if (m) names.holder ??= m[1]; else if (/^[A-Z][A-Za-z&. ]*\b(?:Bank|BANK)\b[A-Za-z&. ]*$/.test(part)) names.bank ??= part;
      }
      const amounts = ln.filter(isAmount), [day, used] = cols ? readDate(texts) : [null, 0];
      if (!cols || !day) {
        let label = '', hit = false;
        for (const w of ln) {
          if (isAmount(w)) { const k = summaryLabel(label); if (k) { head[k] = { value: paise(w.text), word: w }; hit = true; } label = ''; } else label += ' ' + w.text;
        }
        const last = rows[rows.length - 1];
        if (!hit && cols && last && !amounts.length && cols.text && ln[0].x0 >= cols.text.x0 - 6 && ln[0].p === last.p && ln[0].y - last.y <= 14) last.text += ' ' + texts.join(' ');
        continue;
      }
      const cells = {}, far = (w, c) => Math.min(Math.abs(w.x1 - c.x1), Math.abs(w.x0 - c.x0), Math.abs(w.x0 + w.x1 - c.x0 - c.x1) / 2);
      for (const w of amounts) {
        const best = ['debit', 'credit', 'amount', 'balance'].filter((k) => cols[k]).reduce((a, b) => (far(w, cols[b]) < far(w, cols[a]) ? b : a));
        if (!cells[best] || w.i > cells[best].i) cells[best] = w;
      }
      const rest = ln.slice(used).filter((w) => !amounts.includes(w) && !['-', '--', 'cr', 'dr'].includes(w.text.toLowerCase()));
      const side = texts.map((t) => t.toLowerCase()).find((t) => t === 'cr' || t === 'dr') || '';
      const refs = rest.filter((w) => cols.ref && cols.text && Math.abs(w.x0 - cols.ref.x0) < Math.abs(w.x0 - cols.text.x0) && /\d/.test(w.text) && w.x0 >= cols.ref.x0 - 12);
      const text = rest.filter((w) => !refs.includes(w)).map((w) => w.text).join(' '), k = summaryLabel(text);
      if (!cells.balance) continue;
      const balance = paise(cells.balance.text);
      if ((k === 'opening' || k === 'closing') && !cells.debit && !cells.credit && !cells.amount) { head[k] = { value: balance, word: cells.balance }; continue; }
      let debit = cells.debit ? Math.abs(paise(cells.debit.text)) : 0, credit = cells.credit ? Math.abs(paise(cells.credit.text)) : 0;
      if (cells.amount) {
        const v = paise(cells.amount.text), down = v < 0 || side === 'dr' || cells.amount.text.toLowerCase().endsWith('dr');
        [debit, credit] = down ? [Math.abs(v), 0] : [0, Math.abs(v)];
      }
      rows.push({ n: 0, date: day, ref: refs[0]?.text || '', text, debit, credit, balance, cells, p: ln[0].p, y: ln[0].y, day_word: ln[0] });
    }
    if (rows.length < 3) throw new CannotRead('No statement table was found. It needs columns for date, balance, and money in and out.');
    if (rows[0].date > rows[rows.length - 1].date) rows.reverse();
    rows.forEach((r, i) => { r.n = i + 1; });
    const a = rows[0], z = rows[rows.length - 1], top = (k) => (head[k] ? head[k].value : null);
    const st = { bank: names.bank || 'Unknown bank', holder: names.holder || '', from: a.date.slice(0, 8) + '01', to: z.date, opening: head.opening ? head.opening.value : a.balance - a.credit + a.debit,
      closing: top('closing'), debits: top('debits'), credits: top('credits'), rows: rows.map(({ n, date, ref, text, debit, credit, balance }) => ({ n, date, ref, text, debit, credit, balance })) };
    return [st, rows, head];
  }
  function readPayslips(words) {
    const want = [['gross', /gross/], ['basic', /basic/], ['pf', /provident|\bpf\b/], ['pt', /professional tax/], ['tds', /income tax|\btds\b/], ['net', /net (?:pay|salary)|take.?home/]], out = [];
    for (const p of [...new Set(words.map((w) => w.p))].sort((a, b) => a - b)) {
      const s = { gross: null, basic: null, pf: 0, pt: 0, tds: 0, net: null, month: null }, extra = { employer: '', name: '' };
      for (const ln of linesOf(visible(words.filter((w) => w.p === p)))) {
        const t = ln.map((w) => w.text).join(' ');
        let m = t.match(/\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ ,-]+(\d{4})/i);
        if (m && !s.month) s.month = `${m[2]}-${pad(MONTH[m[1].toLowerCase()])}`;
        for (const [key, pat] of [['employer', /^(?:employer|company)\s*:?\s+(.+)$/i], ['name', /^(?:employee|name)\s*(?:name)?\s*:?\s+(.+)$/i]]) if ((m = t.match(pat)) && !extra[key]) extra[key] = m[1].trim();
        const amounts = ln.filter(isAmount);
        if (amounts.length) {
          const label = ln.filter((w) => !amounts.includes(w)).map((w) => w.text).join(' ').toLowerCase(), hit = want.find(([key, pat]) => pat.test(label) && !s[key]);
          if (hit) s[hit[0]] = Math.abs(paise(amounts.reduce((a, b) => (b.i > a.i ? b : a)).text));
        }
      }
      if (s.net && s.month) out.push({ ...s, ...extra });
    }
    if (!out.length) throw new CannotRead('No payslip was found. It needs a month and a line for net pay.');
    return out.sort((a, b) => (a.month < b.month ? -1 : 1));
  }

  // ---- signs of editing ----
  const r1 = (x) => Math.round(x * 10) / 10;
  const box = (w) => ({ p: w.p, x0: r1(w.x0), x1: r1(w.x1), y0: r1(w.y - w.size * 0.85), y1: r1(w.y + w.size * 0.25) });
  function when(t) {
    const m = String(t).match(/^D?:?(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)/);
    if (!m) return null;
    const [y, mo, d, h, mi] = m.slice(1).map(Number), z = String(t).slice(14).match(/([+-])(\d\d)'?(\d\d)/);
    return ((y * 372 + mo * 31 + d) * 24 + h) * 60 + mi - (z ? (z[1] === '+' ? 1 : -1) * (+z[2] * 60 + +z[3]) : 0);
  }
  const HEAD_NAME = { opening: 'Opening balance', credits: 'Total credits', debits: 'Total debits', closing: 'Closing balance' };
  const uniq = (xs) => [...new Set(xs)].sort((a, b) => a - b);
  function editSigns(words, meta, rows = null, what = 'statement', head = null) {
    const out = [], by = new Map(), top = new Map(), sign = (kind, title, why, ns, facts, ws) => out.push({ ...finding('pdf', kind, title, why, ns, facts), boxes: ws.map(box) });
    for (const r of rows || []) for (const [k, w] of Object.entries(r.cells)) by.set(w.i, [r, k]);
    for (const [k, h] of Object.entries(head || {})) top.set(h.word.i, HEAD_NAME[k]);

    // 1. a number hidden under another number
    const nums = words.filter(isAmount), hidden = [];
    nums.forEach((w, a) => { for (const v of nums.slice(a + 1)) if (sameLine(v, w) && overlap(v, w) && v.text !== w.text) hidden.push(w.i < v.i ? [w, v] : [v, w]); });
    let main = hidden.filter(([, n]) => by.has(n.i) && by.get(n.i)[1] !== 'balance');
    if (!main.length) main = hidden.slice(0, 1);
    for (const [old, now] of main) {
      const [r, k] = by.get(now.i) || [null, ''], name = r ? `Row ${r.n}: ` : top.has(now.i) ? top.get(now.i) + ': ' : '';
      sign('tamper', name + 'another number is hidden under this one', `The ${what} shows ${rs(paise(now.text))}. Under it, the file still holds ${rs(paise(old.text))}.`, r ? [r.n] : [], { shown: paise(now.text), expected: paise(old.text), ...(r ? { row: r.n, field: k } : {}) }, [now]);
    }
    const more = hidden.filter((h) => !main.includes(h));
    if (more.length) sign('tamper', `${more.length} more figure${more.length > 1 ? 's' : ''} cover${more.length > 1 ? '' : 's'} an older number`, 'The balances or totals were redone to fit. The old ones are still in the file.', uniq(more.filter(([, n]) => by.has(n.i)).map(([, n]) => by.get(n.i)[0].n)), { count: more.length, older: more.map(([o]) => paise(o.text)) }, more.map(([, n]) => n));
    const key = (r, w) => (r ? r.n : '') + '|' + paise(w.text), done = new Set(hidden.map(([, n]) => key(by.get(n.i)?.[0], n)));

    // 2. a different font or size among the amounts
    const cells = rows ? rows.flatMap((r) => Object.entries(r.cells).map(([k, w]) => [r, k, w])) : nums.map((w) => [null, '', w]), groups = new Map();
    for (const c of cells) { const g = c[2].font + '|' + r1(c[2].size); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(c); }
    const ranked = [...groups.values()].sort((a, b) => b.length - a.length || (a[0][2].font < b[0][2].font ? -1 : a[0][2].font > b[0][2].font ? 1 : a[0][2].size - b[0][2].size));
    const odd = (ranked.length && ranked[0].length * 2 >= cells.length ? ranked.slice(1).flat() : []).filter(([r, , w]) => !done.has(key(r, w)));
    if (odd.length && (rows || odd.length <= 2)) {
      const m = ranked[0][0][2], o = odd[0][2], ns = uniq(odd.filter((c) => c[0]).map((c) => c[0].n)), one = odd.length === 1;
      sign('tamper', (ns.length === 1 ? `Row ${ns[0]}: ` : ns.length ? `${ns.length} rows: ` : '') + (one ? 'this amount is' : 'these amounts are') + ' in a different font', `The other amounts use ${m.font} at ${r1(m.size)} points. ${one ? 'This one uses' : 'These use'} ${o.font} at ${r1(o.size)}.`, ns, { ...(ns.length ? { row: ns[0] } : {}), font: o.font, count: odd.length }, odd.map((c) => c[2]));
      for (const c of odd) done.add(key(c[0], c[2]));
    }

    // 3. an amount that sits out of line
    const moved = [], mid = (xs) => xs.slice().sort((a, b) => a - b)[Math.floor(xs.length / 2)];
    if (rows) {
      for (const k of ['debit', 'credit', 'amount', 'balance']) {
        const col = cells.filter((c) => c[1] === k && c[2].exact);
        if (col.length < 8) continue;
        for (const edge of ['x1', 'x0']) {
          const m = mid(col.map((c) => c[2][edge])), off = col.filter((c) => Math.abs(c[2][edge] - m) > 0.8);
          if (off.length <= col.length * 0.15) { moved.push(...off); break; }
        }
      }
      const drop = cells.map(([r, , w]) => w.y - r.day_word.y);
      if (drop.length && Math.abs(mid(drop)) < 0.2) moved.push(...cells.filter(([r, , w]) => Math.abs(w.y - r.day_word.y) > 0.6));
    }
    const seen = new Set(), left = moved.filter(([r, , w]) => { if (seen.has(w.i) || done.has(key(r, w))) return false; seen.add(w.i); return true; });
    if (left.length) {
      const ns = uniq(left.map((c) => c[0].n));
      sign('tamper', (ns.length === 1 ? `Row ${ns[0]}: this amount sits` : `${ns.length} rows: amounts sit`) + ' out of line', "A bank's software prints every amount in a column at the same edge. " + (left.length === 1 ? 'This one has moved.' : 'These have moved.'), ns, { row: ns[0], count: left.length }, left.map((c) => c[2]));
    }

    // 4. the file's own history
    const said = [], tool = EDITORS.find((e) => (meta.producer + ' ' + meta.creator).toLowerCase().includes(e));
    if (tool) said.push(`It was last saved by ${(meta.producer || meta.creator).slice(0, 60)}, which can edit PDFs`);
    const a = when(meta.created), b = when(meta.modified);
    if (a && b && b - a > 60) { const n = b - a, [q, unit] = n >= 1440 ? [Math.floor(n / 1440), 'day'] : [Math.floor(n / 60), 'hour']; said.push(`It was changed ${q} ${unit}${q === 1 ? '' : 's'} after it was made`); }
    if (meta.saves > (meta.linear ? 2 : 1)) said.push(`It was saved ${meta.saves} times`);
    if (said.length) sign('concern', `This ${what} was changed after it was made`, said.join('. ') + '. That can be harmless, so weigh it with the rest.', [], { tool: tool || '', saves: meta.saves }, []);
    return out;
  }

  // ---- a whole file ----
  function fingerprint(signs) {
    const fonts = [...new Set(signs.map((f) => f.facts.font).filter(Boolean))].sort(), tool = signs.map((f) => f.facts.tool).find(Boolean) || '';
    return signs.some((f) => f.kind === 'tamper') && (tool || fonts.length) ? [tool, ...fonts].join('|') : '';
  }
  const build = (st, signs, meta, sizes) => ({ id: 'Upload', kind: st.bank.toLowerCase().startsWith('nagarpur demo bank') ? 'invented' : 'upload', form: {}, slips: [], statement: st, pdf: { signs, meta, pages: sizes, mark: fingerprint(signs) } });
  async function fromPdf(bytes, password = '') {
    const doc = await openPdf(bytes, password), [words, sizes] = await pdfWords(doc), meta = await pdfMeta(doc, bytes), [st, rows, head] = readStatement(words);
    const docs = build(st, editSigns(words, meta, rows, 'statement', head), meta, sizes);
    docs.pdf.places = rows.map((r) => box(r.cells.credit || r.cells.debit || r.cells.amount || r.cells.balance));
    return docs;
  }
  async function addPayslips(docs, bytes, password = '') {
    const doc = await openPdf(bytes, password), [words] = await pdfWords(doc), meta = await pdfMeta(doc, bytes);
    docs.slips = readPayslips(words);
    docs.pdf ||= { signs: [], meta, pages: [], mark: '' };
    docs.pdf.slip_signs = editSigns(words, meta, null, 'payslip');
    return docs;
  }
  function parseCsv(text) {
    const out = [[]];
    let cell = '', q = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (q) { if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') q = false; else cell += c; } else if (c === '"') q = true;
      else if (c === ',') { out[out.length - 1].push(cell); cell = ''; } else if (c === '\n') { out[out.length - 1].push(cell); cell = ''; out.push([]); } else if (c !== '\r') cell += c;
    }
    out[out.length - 1].push(cell);
    return out.filter((r) => r.some((c) => c.trim()));
  }
  function fromCsv(text) {
    const words = [];
    parseCsv(text).forEach((r, j) => r.forEach((c, i) => {
      c = c.trim();
      if (/^[₹]?-?\d[\d,]*(\.\d)?$/.test(c) && i > 0 && r.length > 3) c += c.includes('.') ? '0' : '.00';
      c.split(/\s+/).filter(Boolean).forEach((part, k) => words.push({ p: 0, x0: i * 200 + k, x1: i * 200 + k + 0.5, y: (j + 1) * 10, size: 8, font: 'csv', text: part, exact: false }));
    }));
    return build(readStatement(number(words))[0], [], { producer: '', creator: '', created: '', modified: '', saves: 1, linear: false }, []);
  }
  return { fromPdf, addPayslips, fromCsv, openPdf, CannotRead };
})();
if (typeof module !== 'undefined') module.exports = ParakhIntake;
