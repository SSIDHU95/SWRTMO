// SAMARTH Assistant: analysis and presentation layer (30-Dec-2026)
//
// Works beside the existing Assistant (index.html), which stays complete without this file.
//   1. read()      understands analytical questions with fixed rules, and follow-up questions.
//   2. ask()       for the rest: sends a masked question to the server function `assistant-ai`,
//                  which returns a plan. Names, codes and figures are replaced by
//                  tokens first, and any word outside the ordinary word list is hidden. No
//                  railway figure, record or name leaves the site.
//   3. run()       works out the answer here, with the same functions and figures as the tabs
//                  (PMX, SFRAW, EXC_KPI_TYPES, SAMDECK ...), only from tabs this login may see.
//   4. show()      draws it with the dashboard's own charts, tables and drawers.
//
// SWITCHES
//   quick: true    no steps and no writing effect: the answer comes at once
//   on: false      the Assistant is exactly as it was before this file
//   gemini: false  the new analysis stays, no question leaves the site
window.SAMARTH_AI = { on: true, gemini: true };

window.SAM_AI = (function () {
  'use strict';
  const SET = window.SAMARTH_AI;
  // The functions Gemini may choose from, and the only values each field may take. Used by the page
  // and by the server function: anything else in a reply is thrown away.
  const PLAN = {
    fn: ['attention', 'compare', 'rank', 'reasons', 'rootcause', 'trend', 'yoy', 'failures', 'anomalies', 'machine', 'summary', 'recommend', 'review', 'explain', 'topic', 'unclear'],
    metric: ['progress', 'availability', 'utilisation', 'downdays', 'exceptions', 'failures', 'overhaul', 'unitcost', 'all'],
    by: ['machine', 'type', 'division', 'srden', 'none'],
    order: ['worst', 'best', 'none'],
    cat: ['tamping', 'nontamping', 'all'],
    period: ['latest', 'thismonth', 'lastmonth', 'monthly', 'year', 'lastyear', 'none'],
    show: ['auto', 'table', 'chart', 'number'],
    purpose: ['cetmc', 'pce', 'division', 'monthly', 'exceptions', 'utilisation', 'board', 'none'],
    detail: ['brief', 'detailed', 'none'],
    topic: ['progress', 'shortfall', 'exceptions', 'fleet', 'doubleshift', 'actionplan53', 'unitcost', 'infra', 'tenders', 'indent', 'camping', 'history', 'overview', 'none'],
  };
  const TOKEN = /^\[(?:[DSTMP][1-6]|[NXY])\]$/;
  function cleanPlan(p) {
    if (!p || typeof p !== 'object' || !PLAN.fn.includes(p.fn)) return null;
    const out = { fn: p.fn };
    Object.keys(PLAN).forEach(k => { if (k !== 'fn') out[k] = PLAN[k].includes(p[k]) ? p[k] : (k === 'show' ? 'auto' : k === 'metric' || k === 'cat' ? 'all' : 'none'); });
    out.top = Number.isInteger(p.top) && p.top > 0 && p.top <= 25 ? p.top : null;
    out.scope = (Array.isArray(p.scope) ? p.scope : []).filter(t => typeof t === 'string' && /^\[[DSTMP][1-6]\]$/.test(t)).slice(0, 6);
    out.follow = p.follow === true;
    return out;
  }
  // A word may leave the site only if it is an ordinary word of this list, in any of its usual endings.
  function knownWord(w, V) {
    if (V.has(w)) return true;
    const cut = [[/'s$/, ''], [/s$/, ''], [/es$/, ''], [/ies$/, 'y'], [/ed$/, ''], [/ed$/, 'e'], [/ied$/, 'y'], [/ing$/, ''], [/ing$/, 'e'], [/(.)\1(ed|ing)$/, '$1'], [/ly$/, ''], [/er$/, ''], [/er$/, 'e'], [/est$/, ''], [/est$/, 'e']];
    return cut.some(([re, to]) => re.test(w) && V.has(w.replace(re, to)));
  }
  // '' if the masked question may be sent, otherwise the reason.
  function whyNotSafe(text, V) {
    if (typeof text !== 'string' || !text.trim() || text.length > 320) return 'length';
    const parts = text.trim().split(/\s+/);
    let hidden = 0;
    for (const p of parts) {
      const w = p.replace(/^[("']+|[)"',.?!;:]+$/g, '');
      if (!w || TOKEN.test(w)) { if (w === '[X]') hidden++; continue; }
      if (/^\d{1,2}$/.test(w)) continue;
      if (!/^[a-z]+(?:'[a-z]+)?$/.test(w) || !knownWord(w, V)) return 'word';
    }
    return hidden > 2 || hidden > parts.length / 3 ? 'unknown' : '';
  }

  // Ordinary words that may leave the site. Same list on the page and in the server function.
  const WORDS = new Set(`a abnormal about above absolute accept accepted according account achieve achievement across action action's active activity actual add adequate
adjust advance advice affect after again against age ago agree ahead alarm all allot allotment allow almost alone along already also although always
am among amount an analyse analysis analyst analytical analyze and annual anomaly another answer any anything apart appear apply approve april are
area aren't around arrange arrive as ask assess assessment at attend attention august automatic avail availability available average avoid aware away
back bad badly balance bar bars based basis be bear became because become been before begin behind being below best better between big block board
both bottom break breakdown brief bring broad build bullet burst but by calculate calendar call came camping can can't cannot card case category cause
ce central ceo certain chance change chart charts check chief choose clear clearly close cn coach coaches collect column combine come comment
commission commissioning committee common company compare comparison complete completion component concentrate concern concise conclude conclusion
condition consider consistent constant construction contain continue contract contractor contribute contribution control correct cost costliest costly
could count course cover cpoh create crew critical crore cross csv cumulative current daily damage dashboard data date day dead deal december decide
decision deck decline decrease defect deficiency deficit define degree delay deliver demand den depend deploy deployed deployment depot depute deputy
describe detail detailed deteriorate develop deviate deviation did didn't differ difference different difficult direct direction director discuss
discussion display distribute distribution divide division divisional divisionwise do does doesn't doing don't done donut double doubt down downtime
draft draw drawer drill driver drop due duration during dy each earlier early easily east easy effect effective efficiency efficient effort either
electrical else emerge emphasis enable end engine engineer engineering enough ensure entire equal error especially estimate even event ever every
everything evidence evident exact examine example exceed excellent except exception executive exist expect expensive experience expiring explain
explanation extend extent extra extreme face fact factor fail failure fair fall far fast fatigue fault february few figure fill final finance
financial find finding fine finish first fiscal five fix fleet focus follow for force forecast form former forward found four frequent frequently from
front full further future fy gain gap general get give given gm go goal going good grade gradual graph great group grow growth had half halt hand
handle happen hard has have having he head health heavy hello help her here hi high highest highlight him his history hold home hour house how how's
however hydraulic i idea identify idle if image immediate immediately impact implement important improve improvement in include incomplete increase
indent independent indicate indicator individual inefficient information infrastructure initial inspect inspection instead insufficient intend
interest into investigate involve ioh iohpoh iohs irpsm is isn't issue it it's item its january job join july june jurisdiction just keep key
kilometer kilometre kind kindly km know known kpi kpis lack lag lagging lakh large last late later latest lead leading learn least leave left length
less let level lie life light like likely limit line list little loa local locate location long longer look lose losing loss lost lot low lower lowest
machine machine's machinery machinewise made main mainly maintain maintenance major majority make making man manage management manager manner manpower
many map march mark matter maximum may maybe me mean measure mechanical median meet meeting member mention message method middle might minimum minor
minus minute miss missing mode moderate monitor month monthly monthwise more morning most mostly move movement mtd much must my name narrow near
nearly necessary need negative neither never new next night nine no non none nor norm normal north not note nothing notice november now number
observation observe occur october of off offer office officer official often ok okay old on once one ongoing only open operate operation operational
opinion opportunity or order organisation organization other otherwise our out outlier outliers output outside outstanding over overall overdue
overhaul overview own page part particular particularly past pattern pce pending people per percent percentage perform performance performer period
permit persist person pick picture pie place plan planning please pls plus plz pneumatic poh pohs point points poor poorest poorly portion position
positive possible power powerpoint ppt pptx present presentation preserve prevent previous primary principal prior prioritise prioritize priority
probable probably problem procedure process procure produce productive productivity profile progress project proper properly proportion proposal
propose prove provide pull purchase purpose put quality quantity quarter quarterly question quick quickly quite railway raise range rank ranking rapid
rate ratio reach reached read ready real really reason receive recent recently recommend recommendation record recover recovery recur recurrence
recurring reduce reduction refer reflect regard regarding region regular regularly related relative release relevant reliable remain remaining remark
remember remind remove repair repeat repeated repeatedly replace report representation request require requirement resolve resource respect respective
respond responsibility responsible rest result resume return review right rise risk role root roster round run running rupees rvnl ryp safe safety
same sanction satisfactory say scale schedule scope score second section see seem select send senior separate september serious serve service set
seven several severe shall share sharp sharply she shift short shortage shortcoming shortfall should show side siding sign significant significantly
similar simple since single site situation six size slide slight slightly slip slow small smooth so software some something soon sort source south
spare speak special specific specify spend split sr staff stage stalled stand standard start state statement status stay steady step still stock stop
store straight strategy strength stress strong structure study sudden suddenly suffer sufficient suggest suggestion suitable sum summarise summarize
summary supervise supervisor supply support sure surprise swr system tab table take taking talk tamping target task team technical tell ten tend
tender than thank thanks that the their them themselves then there therefore these they thing think third this those though three through throughout
time timeline tip tmc tmo to today together tomorrow too took top topic total touch toward track train transit travel treat trend trouble true try
turn turnout turnover twice two txr type typewise typical under underlying underperform underperforming understand undertake unit until unusual
unusually up upcoming update upon upper urgent urgently us use used useful usual utilisation utilise utilization utilize value variance variation
various vary verify versus very via view visible visit volume vs wait want warning was waste way we weak weakness weather week weekly weekwise well
went were west what what's whatever when where whether which while who who's whole whom whose why wide will wise wish with within without won won't
wonder word work worker working workload workshop worse worsen worst worth would write wrong wrt year yearly yes yesterday yet you your yoy ytd zero
zone`.split(/\s+/));
  let C = null;                       // tools of the existing Assistant (window.SAM_CORE)
  let last = null;                    // last plan and answer, for follow-up questions
  let quietUntil = 0;                 // no request until then (limit reached or not reachable)
  const seen = new Map();             // plans of this visit

  // ------------------------------------------------------------ small tools
  const DIV = { UBL: 'Hubballi', SBC: 'Bengaluru', MYS: 'Mysuru' }, DIVS = ['UBL', 'SBC', 'MYS'];
  const MON = ['apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec', 'jan', 'feb', 'mar'];
  const MONL = { apr: 'Apr', may: 'May', jun: 'Jun', jul: 'Jul', aug: 'Aug', sep: 'Sep', oct: 'Oct', nov: 'Nov', dec: 'Dec', jan: 'Jan', feb: 'Feb', mar: 'Mar' };
  const h = s => esc(s == null ? '' : String(s));
  const n = (v, d) => v == null || !isFinite(v) ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d == null ? (Math.abs(v) >= 100 ? 0 : 1) : d });
  const pc = p => p == null || !isFinite(p) ? '—' : (Math.round(p * 1000) / 10).toFixed(1) + '%';
  const sg = v => v == null || !isFinite(v) ? '—' : (v >= 0 ? '+' : '−') + Math.abs(Math.round(v * 10) / 10).toFixed(1) + '%';
  const sum = (a, f) => a.reduce((t, x) => t + (Number(f(x)) || 0), 0);
  const can = t => C.allowed(t);
  const X = () => (typeof PMX === 'function' ? PMX() : null);
  const S = () => C.shortfall();
  const plural = (k, w) => `${k} ${w}${k === 1 ? '' : 's'}`;
  const isare = k => k === 1 ? 'is' : 'are';
  const mkey = s => (typeof machineKeyJs === 'function' ? machineKeyJs(s) : C.packKey(s));
  const machines = () => (DATA.progress || {}).machines || [];
  const units = u => u === 'T/O' ? 'turnouts' : u === 'Km' ? 'km' : (u || '');

  // Where a machine works now, as in Progress vs Target.
  function place(name) { const x = X(), m = x && x.machines[name]; return (m && m.placement) || {}; }
  function within(sc, name, div, srden, type) {
    const m = typeof findMachineByName === 'function' ? findMachineByName(name) : name, r = m && machines().find(q => q.machine === m), p = m ? place(m) : {};
    return (!sc.div || (p.div || div || (r || {}).div) === sc.div) && (!sc.srden || (p.key || srden) === sc.srden) &&
      (!sc.type || (r ? r.type : String(type || '').toUpperCase()) === sc.type) && (!sc.cat || sc.cat === 'all' || (r ? r.tamping === (sc.cat === 'tamping' ? 'Tamping' : 'Non-Tamping') : true)) &&
      (!sc.names || sc.names.includes(m));
  }
  const inScope = sc => machines().filter(m => within(sc, m.machine, m.div, m.srden, m.type));
  function label(sc) {
    if (sc.names && sc.names.length) return sc.names.join(', ');
    const a = sc.srden || (sc.div ? DIV[sc.div] + ' Division' : 'SWR');
    return a + (sc.type ? ', ' + sc.type : '') + (sc.cat && sc.cat !== 'all' && !sc.type ? (sc.cat === 'tamping' ? ', tamping' : ', non-tamping') : '');
  }
  // The machine's main measure against its target to date, as in Progress vs Target.
  function achieved(sc) {
    const x = X(); if (!x) return [];
    return inScope(sc).map(m => {
      const e = x.machines[m.machine] || {}, ms = (e.measures || []).find(q => q.main) || (e.measures || [])[0];
      return ms && ms.p != null && ms.t ? { name: m.machine, type: m.type, div: (e.placement || {}).div || m.div, srden: (e.placement || {}).key || '', p: ms.p, a: ms.a, t: ms.t, unit: ms.unit, status: m.status } : null;
    }).filter(Boolean);
  }
  const working = r => /active/i.test(r.status || '');
  const lostRows = sc => { const s = S(); return s ? s.machineShortfall.filter(m => !m.noType && within(sc, m.matchedMachine || m.name, m.div, m.srden, m.type)) : []; };
  // Availability and utilisation as the Reason for Shortfall tab gives them: the sheet's own figure for a
  // division, for SWR and for a machine type; the sheet's formula on summed days for any other selection.
  function sheetRow(sc, l) {
    const s = S(), only = !sc.names && (!sc.cat || sc.cat === 'all'); if (!s || !only) return null;
    if (sc.srden && !sc.type) return s.srdenRollup.find(q => q.srden === sc.srden) || null;
    if (sc.type && !sc.div && !sc.srden) { const t = [...new Set(l.map(m => m.type))], q = t.length === 1 && s.typeRollup.find(z => z.type === t[0]); return q && q.machineCount === l.length ? q : null; }
    return null;
  }
  function util(sc) { const l = lostRows(sc), q = sheetRow(sc, l); if (q) return q.pctUtilisation == null ? null : q.pctUtilisation / 100; const d = sum(l, m => m.mcAvailableDays); return d ? sum(l, m => m.blockGranted) / d : null; }
  function avail(sc) {
    const l = lostRows(sc), q = sheetRow(sc, l), s = S(); if (q) return q.pctMachineAvailability == null ? null : q.pctMachineAvailability / 100;
    if (s && !sc.srden && !sc.type && !sc.names && (!sc.cat || sc.cat === 'all')) { const v = ((s.availability.rows.find(z => new RegExp('^' + (sc.div || 'total'), 'i').test(z.division || '')) || {}).pctAvailability); if (v != null) return v <= 1.5 ? v : v / 100; }
    const d = sum(l, m => m.totalDays); return d ? sum(l, m => m.mcAvailableDays) / d : null;
  }
  // The dashboard's own total for a selection (km for tamping, or one machine type), if it has one.
  function official(sc) {
    const x = X(), s = x && !sc.names && x.scopes[sc.srden || (sc.div ? 'W:' + sc.div : 'fleet')]; if (!s) return null;
    if (sc.type) return s.tamping.types.concat((s.nonTamping || {}).types || []).find(q => q.type === sc.type && q.main && q.p != null) || null;
    return sc.cat === 'nontamping' ? null : s.tamping.km || null;
  }
  const period = () => String((S() || {}).asOf || 'its whole period').replace(/^\s*period\s*:?\s*/i, '').replace(/\bDAYS\b/, 'days');
  function reasons(list) {
    const div = new Set(SFRAW_DIV_CATS.map(c => c[0]));
    const r = SFRAW_CATS_ALL.map(c => ({ key: c[0], label: c[1], side: div.has(c[0]) ? 'Division' : 'Machine', days: sum(list, m => m[c[0]]) })).filter(q => q.days > 0).sort((a, b) => b.days - a.days);
    const t = sum(r, q => q.days); r.forEach(q => q.share = q.days / t); return { rows: r, total: t };
  }
  // Exceptions and overhaul by the division written in their own sheet, as on their tabs.
  const own = (sc, l, name, div) => sc.srden || !sc.div ? null : l.filter(e => div(e) === sc.div && within(Object.assign({}, sc, { div: null }), name(e), null, null, null));
  const openExc = sc => { const l = (DATA.exceptions || {}).latest || []; if (sc.srden && !sc.names && !sc.type) return exceptionsForSrden(sc.srden); return own(sc, l, e => e.Machine, e => e.Division) || l.filter(e => within(sc, e.Machine, e.Division, e.SrDEN, null)); };
  const excDay = () => (DATA.exceptions || {}).latestDayLabel || 'the latest day';
  const overhaul = sc => { const c = ((DATA.fleet || {}).iohPohSchedule || {}).currentYear; const l = c ? c.events || [] : []; return own(sc, l, e => e.machine, e => e.division) || l.filter(e => within(sc, e.machine, e.division, e.srden, null)); };
  // Failure register (TMC), this year and the same dates of last year.
  function failRows(sc, back) {
    const d = DATA.failureHistory; if (!d) return [];
    const y = d.years.slice(-1 - (back || 0))[0], cut = fhCutoff(), ix = fhIndex();
    return fhTmc(y).filter(r => { const q = fhDay(r); return !back || !q || q[1] <= cut; }).filter(r => { const m = ix.get(r); return within(sc, (m && m.machine) || r.machine, m && m.div, null, m && m.type); })
      .map(r => { const m = ix.get(r); return { machine: (m && m.machine) || r.machine, cat: r.cat || 'Not stated', days: Number(r.days) || 0, date: r.date }; });
  }
  // Months of the year with progress; the current, incomplete month is marked.
  function months(sc, unit) {
    const rows = inScope(sc).filter(m => (m.unit || '') === unit), o = typeMonthOpts(rows, unit), out = [];
    MON.forEach(k => { const i = o.keys.indexOf(k), v = o.actuals[i], st = chMonthState(k); if (v != null && st !== 'future') out.push({ k, label: MONL[k], v, open: st === 'open', target: o.targets[i], ro