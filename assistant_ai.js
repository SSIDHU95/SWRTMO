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
    MON.forEach(k => { const i = o.keys.indexOf(k), v = o.actuals[i], st = chMonthState(k); if (v != null && st !== 'future') out.push({ k, label: MONL[k], v, open: st === 'open', target: o.targets[i], rows }); });
    return out;
  }
  // The unit in which a scope can be added up: km for tamping, otherwise only within one type.
  function unitOf(sc) {
    if (!sc.type) return { sc: Object.assign({}, sc, { cat: 'tamping' }), unit: 'Km', what: 'tamping km' };
    const m = inScope(sc).find(q => q.unit); return { sc, unit: m ? m.unit : '', what: `${sc.type} progress in ${units(m && m.unit)}` };
  }

  // ------------------------------------------------------------ answer parts
  const rec = t => ({ k: 'Recorded', t }), cal = t => ({ k: 'Calculated', t }), inf = t => ({ k: 'Inference', t }), sug = t => ({ k: 'Suggestion', t }), gap = t => ({ k: 'Not enough data', t });
  const mlink = name => ({ m: name });
  const needs = tab => ({ none: true, title: 'Not available for your login', notes: [gap(`This is on the ${C.tabName(tab)} tab, which is not switched on for your login.`)], tabs: [] });
  const lowest = (l, f) => l.slice().sort((a, b) => f(a) - f(b));

  // ------------------------------------------------------------ analysis
  const F = {};

  F.attention = function (p) {
    const sc = p.sc, hit = {}, used = [];
    const add = (name, why, w, days) => { const k = (typeof findMachineByName === 'function' && findMachineByName(name)) || name; const o = hit[k] = hit[k] || { name: k, why: [], days: 0 }; if (!o.why.includes(why)) { o.why.push(why); } o.days = Math.max(o.days, days || 0); };
    if (can('exceptions')) {
      used.push('an exception open for more than 7 days');
      openExc(sc).forEach(e => { if (e.Type !== 'commissioning' && (e.DaysUnder || 0) > 7) add(e.Machine, `${e.CategoryLabel || e.Category}, ${e.DaysUnder} days`, 1, e.DaysUnder); });
    }
    if (can('fleet')) { used.push('overdue for release from IOH/POH'); overhaul(sc).filter(e => e.status === 'Overdue for Release').forEach(e => add(e.machine, `Overdue for release for ${e.type}${e.overdueMonths ? `, ${plural(e.overdueMonths, 'month')}` : ''}`, 1)); }
    if (can('progress')) { used.push('among the lowest quarter against target'); const a = achieved(sc).filter(working); lowest(a, r => r.p).slice(0, Math.ceil(a.length / 4)).filter(r => r.p < 1).forEach(r => add(r.name, `${pc(r.p)} of target`, 1)); }
    if (can('shortfall')) { used.push('among the lowest quarter in block utilisation'); const u = lostRows(sc).filter(m => m.pctUtilisation != null); lowest(u, m => m.pctUtilisation).slice(0, Math.ceil(u.length / 4)).forEach(m => add(m.matchedMachine || m.name, `Utilisation ${n(m.pctUtilisation, 1)}%`, 1)); }
    if (can('history') && DATA.failureHistory) {
      used.push('among the ten machines with most days lost in failures this year'); const b = {}; failRows(sc).forEach(r => { b[r.machine] = b[r.machine] || { d: 0, c: 0 }; b[r.machine].d += r.days; b[r.machine].c++; });
      Object.entries(b).sort((x, y) => y[1].d - x[1].d).slice(0, 10).filter(q => q[1].d > 0).forEach(([m, q]) => add(m, `${plural(q.c, 'failure')}, ${n(q.d)} days lost this year`, 1));
    }
    if (!used.length) return needs('exceptions');
    const all = Object.values(hit).sort((a, b) => b.why.length - a.why.length || b.days - a.days), list = all.slice(0, p.top || 8), many = all.filter(q => q.why.length > 1);
    if (!all.length) return { title: `Machines needing attention: ${label(sc)}`, notes: [cal('No machine meets any of the conditions checked.')], tabs: ['exceptions', 'progress'] };
    return {
      title: `Machines needing attention first: ${label(sc)}`, lead: `${many.length} of ${all.length} flagged machines have more than one concern.`,
      table: { head: ['Machine', 'Concerns', 'What is recorded'], rows: list.map(q => [mlink(q.name), q.why.length, q.why.join('; ')]), num: [1] },
      notes: [cal(`Order: number of concerns, then days. Conditions: ${used.join('; ')}.`)].concat(p.brief ? [] : advice(sc, ['exceptions', 'fleet'], 1)), tabs: ['exceptions', 'fleet', 'progress'], more: all.length - list.length,
      lines: list.slice(0, 6).map(q => `${q.name}: ${q.why.join('; ')}`), ask: [['Reasons for the first one', { fn: 'machine', sc: { names: [list[0].name] } }]],
    };
  };

  F.compare = function (p) {
    const groups = (p.groups && p.groups.length > 1 ? p.groups : p.by === 'srden' ? C.jurKeys().filter(k => /Sr\.DEN/.test(k)).map(k => ({ label: k, sc: { srden: k, cat: p.sc.cat } })) : p.by === 'type' ? null : DIVS.map(d => ({ label: DIV[d], sc: Object.assign({}, p.sc, { div: d, srden: null }) })));
    if (!groups) return F.rank(Object.assign({}, p, { by: 'type' }));
    const M = [], x = X(), same = groups.every(g => g.sc.type), one = groups.every(g => g.sc.names);
    if (can('progress') && x) {
      if (same || one || p.sc.type) M.push(['Progress', g => { const q = official(g.sc); if (q && g.sc.type) return q.p; const l = achieved(g.sc), u = new Set(l.map(r => r.unit)); return u.size === 1 && sum(l, r => r.t) ? sum(l, r => r.a) / sum(l, r => r.t) : null; }, pc, 1]);
      else M.push(['Tamping progress', g => { const s = x.scopes[g.sc.srden || 'W:' + g.sc.div]; return s && s.tamping.km ? s.tamping.km.p : null; }, pc, 1]);
      // Machines assessed and on target as counted on the Progress tab; for a type, its working machines.
      const count = g => { const q = !g.sc.type && !g.sc.cat && x.scopes[g.sc.srden || 'W:' + g.sc.div]; if (q) { const N = (q.tamping.machinesN || 0) + ((q.nonTamping || {}).machinesN || 0); return [N - (q.tamping.machinesOn || 0) - ((q.nonTamping || {}).machinesOn || 0), N]; } const l = achieved(g.sc).filter(working); return [l.filter(r => r.p < 1).length, l.length]; };
      if (!one) M.push(['Behind target', g => { const c = count(g); return c[1] ? c[0] / c[1] : null; }, (v, g) => count(g).join(' of '), -1]);
    }
    if (can('shortfall') && S()) { M.push(['Availability', g => avail(g.sc), pc, 1]); M.push(['Utilisation', g => util(g.sc), pc, 1]); }
    if (can('exceptions')) M.push(['Open exceptions', g => openExc(g.sc).length, v => n(v, 0), 0]);
    if (can('fleet') && !one) M.push(['Overdue for release', g => overhaul(g.sc).filter(e => e.status === 'Overdue for Release').length, v => n(v, 0), 0]);
    if (can('history') && DATA.failureHistory) M.push(['Failure days this year', g => sum(failRows(g.sc), r => r.days), v => n(v, 0), 0]);
    if (!M.length) return needs('progress');
    const val = groups.map(g => M.map(m => m[1](g))), notes = [];
    M.forEach((m, i) => {
      if (!m[3]) return; const o = groups.map((g, j) => ({ g, v: val[j][i] })).filter(q => q.v != null).sort((a, b) => (b.v - a.v) * m[3]); if (o.length < 2) return;
      const d = Math.abs(o[0].v - o[o.length - 1].v) * 100; if (d < 1) return;
      if (notes.length < 4) notes.push(cal(m[0] === 'Behind target' ? `Share of machines behind target: lowest in ${o[0].g.label} (${pc(o[0].v)}), highest in ${o[o.length - 1].g.label} (${pc(o[o.length - 1].v)}).` : `${m[0]}: highest ${o[0].g.label} (${pc(o[0].v)}), lowest ${o[o.length - 1].g.label} (${pc(o[o.length - 1].v)}), a gap of ${n(d, 1)} percentage point${n(d, 1) === '1' ? '' : 's'}.`));
    });
    const c = groups.map((g, j) => ({ l: g.label, v: val[j][0] })).filter(q => q.v != null && ['Progress', 'Tamping progress'].includes(M[0][0]));
    const weak = c.length > 1 ? lowest(c, q => q.v)[0] : null, wg = weak && groups.find(g => g.label === weak.l);
    if (wg && can('shortfall')) { const r = reasons(lostRows(wg.sc)).rows[0]; if (r) notes.push(rec(`${weak.l}: the largest recorded reason for lost days is ${r.label} (${n(r.days, 0)} days, ${pc(r.share)} of its lost days).`)); }
    return {
      title: `Comparison: ${groups.length > 4 ? 'Sr.DEN jurisdictions' : groups.map(g => g.label).join(', ')}`, lead: can('progress') && x ? `${x.periodLabel}. By where each machine works now.` : '',
      chart: c.length > 1 && p.show !== 'table' ? { type: 'bar', labels: c.map(q => q.l), data: c.map(q => q.v * 100), unit: '%', name: M[0][0] } : null,
      table: { head: [''].concat(M.map(m => m[0])), rows: groups.map((g, j) => [g.sc.names ? mlink(g.label) : g.label].concat(M.map((m, i) => val[j][i] == null ? '—' : m[2](val[j][i], g)))), num: M.map((_, i) => i + 1) },
      notes, tabs: ['progress', 'shortfall', 'exceptions'], ask: wg ? [[`Why is ${weak.l} lowest?`, { fn: 'rootcause', sc: wg.sc }]] : [],
      lines: notes.map(q => q.t),
    };
  };

  F.rank = function (p) {
    const sc = p.sc, best = p.order === 'best', by = p.by === 'none' ? 'machine' : p.by, top = p.top || (by === 'machine' ? 5 : 20), what = { availability: 'Availability', utilisation: 'Block utilisation', downdays: 'Lost days', failures: 'Failure days', exceptions: 'Days under exception', progress: 'Achievement against target' };
    const metric = what[p.metric] ? p.metric : 'progress', tab = { progress: 'progress', availability: 'shortfall', utilisation: 'shortfall', downdays: 'shortfall', failures: 'history', exceptions: 'exceptions' }[metric];
    if (!can(tab)) return needs(tab);
    const more = metric === 'downdays' || metric === 'failures' || metric === 'exceptions';     // here a high value is the poor one
    let rows = [], head, unitNote = '';
    if (by === 'machine') {
      if (metric === 'progress') { rows = achieved(sc).filter(r => working(r) || p.all).map(r => ({ l: mlink(r.name), v: r.p, s: pc(r.p), x: [`${n(r.a)} of ${n(r.t)} ${units(r.unit)}`, r.type, r.srden || DIV[r.div] || ''] })); head = ['Machine', 'Achieved', 'Output', 'Type', 'Works in']; }
      else if (tab === 'shortfall') { rows = lostRows(sc).map(m => ({ l: mlink(m.matchedMachine || m.name), v: metric === 'downdays' ? m.totalDownDays : metric === 'availability' ? m.pctMachineAvailability : m.pctUtilisation, x: [n(m.pctMachineAvailability, 1) + '%', n(m.pctUtilisation, 1) + '%', n(m.totalDownDays, 0), (reasons([m]).rows[0] || {}).label || '—'] })).filter(r => r.v != null); head = ['Machine', 'Availability', 'Utilisation', 'Lost days', 'Largest reason']; }
      else if (metric === 'failures') { const b = {}; failRows(sc).forEach(r => { const o = b[r.machine] = b[r.machine] || { d: 0, c: 0, k: {} }; o.d += r.days; o.c++; o.k[r.cat] = (o.k[r.cat] || 0) + 1; }); rows = Object.entries(b).map(([m, o]) => ({ l: mlink(m), v: o.d, x: [o.c, n(o.d), Object.entries(o.k).sort((q, w) => w[1] - q[1])[0][0]] })); head = ['Machine', 'Failures', 'Days lost', 'Most often']; }
      else { rows = openExc(sc).filter(e => e.DaysUnder != null).map(e => ({ l: mlink(e.Machine), v: e.DaysUnder, x: [e.DaysUnder, e.CategoryLabel || e.Category, e.Location || '—'] })); head = ['Machine', 'Days', 'Exception', 'Place']; }
    } else {
      const gs = by === 'type' ? [...new Set(inScope(sc).map(m => m.type))].map(t => ({ l: t, sc: Object.assign({}, sc, { type: t }) })) : by === 'division' ? DIVS.map(d => ({ l: DIV[d], sc: Object.assign({}, sc, { div: d }) })) : C.jurKeys().filter(k => /Sr\.DEN/.test(k) && (!sc.div || k.startsWith(sc.div))).map(k => ({ l: k, sc: Object.assign({}, sc, { srden: k }) }));
      const x = X();
      gs.forEach(g => {
        let v = null, s = '', q = [];
        if (metric === 'progress') {
          const st = x && x.scopes[by === 'type' ? (sc.srden || (sc.div ? 'W:' + sc.div : 'fleet')) : g.sc.srden || 'W:' + g.sc.div]; if (!st) return;
          const t = by === 'type' ? st.tamping.types.concat((st.nonTamping || {}).types || []).filter(z => z.type === g.l && z.main)[0] : st.tamping.km; if (!t || t.p == null) return;
          v = t.p; q = [t.pText, `${n(t.a)} of ${n(t.t)} ${units(t.unit || 'Km')}`]; if (by !== 'type') unitNote = 'Tamping progress in km, as different units cannot be added.';
        } else if (tab === 'shortfall') { const l = lostRows(g.sc); if (!l.length) return; v = metric === 'downdays' ? sum(l, m => m.totalDownDays) : metric === 'availability' ? avail(g.sc) : util(g.sc); q = [pc(avail(g.sc)), pc(util(g.sc)), n(sum(l, m => m.totalDownDays), 0)]; }
        else if (metric === 'failures') { const l = failRows(g.sc); v = sum(l, r => r.days); q = [l.length, n(v)]; }
        else { const l = openExc(g.sc); v = l.length; q = [l.length]; }
        if (v != null) rows.push({ l: g.l, v, x: q });
      });
      const h0 = { type: 'Type', division: 'Division', srden: 'Sr.DEN' }[by]; head = [h0].concat(metric === 'progress' ? ['Achieved', 'Output'] : tab === 'shortfall' ? ['Availability', 'Utilisation', 'Lost days'] : metric === 'failures' ? ['Failures', 'Days lost'] : ['Open exceptions']);
    }
    rows.sort((a, b) => (best !== more ? b.v - a.v : a.v - b.v)); const t = rows.slice(0, top);
    if (!t.length) return { title: `${what[metric]}: ${label(sc)}`, notes: [gap('No machine with this figure in the present selection.')], tabs: [tab] };
    if (metric === 'progress' && by === 'machine') t.forEach(r => r.x.unshift(r.s));
    const nm = r => r.l.m || r.l, isPct = ['progress'].includes(metric), k = isPct || (by !== 'machine' && (metric === 'availability' || metric === 'utilisation')) ? 100 : 1, u = ['progress', 'availability', 'utilisation'].includes(metric) ? '%' : metric === 'exceptions' && by !== 'machine' ? '' : ' days';
    const notes = []; if (unitNote) notes.push(cal(unitNote));
    if (rows.length > 4 && u === '%') { const m = lowest(rows, r => r.v)[Math.floor(rows.length / 2)].v; notes.push(cal(`${rows.length} compared; the middle value is ${n(m * k, 1)}%.`)); }
    if (metric === 'progress' && by === 'machine' && !best && can('shortfall')) { const r = reasons(lostRows(Object.assign({}, sc, { names: t.map(q => nm(q)) }))).rows; if (r[0]) notes.push(rec(`For these machines the largest recorded reasons for lost days are ${r.slice(0, 3).map(q => `${q.label} (${n(q.days, 0)} days)`).join(', ')}.`)); }
    if (tab === 'shortfall') notes.push(rec(`Period of the sheet: ${period() || 'not stated'}.`));
    return {
      title: `${what[metric]}, ${best ? 'best' : more ? 'highest' : 'lowest'} ${t.length}: ${label(sc)}`, lead: metric === 'progress' ? `${X().periodLabel}, against target to date.` : metric === 'exceptions' ? `As on ${excDay()}.` : '',
      chart: p.show !== 'table' && t.length > 1 ? { type: 'bar', labels: t.map(nm), data: t.map(r => r.v * k), unit: u.trim() === '%' ? '%' : '', name: what[metric] } : null,
      table: { head, rows: t.map(r => [r.l].concat(r.x)), num: [1, 2] }, notes, tabs: [tab], more: rows.length - t.length, lines: t.slice(0, 6).map(r => `${nm(r)}: ${r.x[0]}${typeof r.x[1] === 'string' ? ` (${r.x[1]})` : ''}`),
      ask: by === 'machine' ? [[`Why ${nm(t[0])}?`, { fn: 'machine', sc: { names: [nm(t[0])] } }]] : [],
    };
  };

  F.reasons = function (p) {
    if (!can('shortfall')) return needs('shortfall');
    const l = lostRows(p.sc), r = reasons(l), s = S(); if (!r.rows.length) return { title: `Reasons for lost days: ${label(p.sc)}`, notes: [gap('No reason is recorded in the sheet for this selection.')], tabs: ['shortfall'] };
    const side = k => sum(r.rows.filter(q => q.side === k), q => q.days), top = r.rows.slice(0, 2), notes = [cal(`${top.map(q => q.label).join(' and ')} make up ${pc(sum(top, q => q.share))} of ${n(r.total, 0)} lost machine-days.`), cal(`Division side ${n(side('Division'), 0)} days (${pc(side('Division') / r.total)}), machine side ${n(side('Machine'), 0)} days (${pc(side('Machine') / r.total)}).`)];
    const key = r.rows[0].key, w = l.slice().sort((a, b) => (b[key] || 0) - (a[key] || 0)).slice(0, 3).filter(m => m[key] > 0); if (w.length > 1) notes.push(rec(`${r.rows[0].label} is highest for ${w.map(m => `${m.matchedMachine || m.name} (${n(m[key], 0)} days)`).join(', ')}.`));
    if (['thismonth', 'lastmonth'].includes(p.period)) notes.push(gap(`The sheet gives totals for ${period()}, not month by month, so one month cannot be separated.`));
    return { say: [`${label(p.sc)} lost ${n(r.total, 0)} machine-days. Main reasons: ${r.rows.slice(0, 3).map(q => `${q.label} ${n(q.days, 0)} (${pc(q.share)})`).join(', ')}.`].concat(notes.filter(q => /month by month/.test(q.t)).map(q => q.t)), title: `Reasons for lost days: ${label(p.sc)}`, lead: s.asOf ? `Period of the sheet: ${period()}. ${plural(l.length, 'machine')}.` : '', chart: { type: 'bar', labels: r.rows.slice(0, 8).map(q => q.label), data: r.rows.slice(0, 8).map(q => q.days), unit: ' days', name: 'Lost machine-days' }, table: p.show === 'table' ? { head: ['Reason', 'Days', 'Share', 'Side'], rows: r.rows.map(q => [q.label, n(q.days, 0), pc(q.share), q.side]), num: [1, 2] } : null, notes: notes.concat(p.brief ? [] : advice(p.sc, ['shortfall'], 2)), tabs: ['shortfall'], lines: notes.map(q => q.t), ask: p.sc.div ? [] : [['Compare the divisions', { fn: 'compare', sc: {} }]] };
  };

  // What contributes most to the gap against target, and what is recorded for those machines.
  F.rootcause = function (p) {
    if (!can('progress')) return can('shortfall') ? F.reasons(p) : needs('progress');
    const u = unitOf(p.sc), a = achieved(u.sc).filter(r => r.unit === u.unit), behind = a.filter(r => r.a < r.t).map(r => Object.assign({ gap: r.t - r.a }, r)).sort((x, y) => y.gap - x.gap), T = sum(behind, r => r.gap), t = sum(a, r => r.t), d = sum(a, r => r.a), notes = [];
    if (!a.length) return { title: `Causes: ${label(p.sc)}`, notes: [gap('No machine with a target to date in this selection.')], tabs: ['progress'] };
    notes.push(cal(`${label(u.sc)}: ${n(d)} of ${n(t)} ${units(u.unit)} (${pc(d / t)}).${T ? ` ${plural(behind.length, 'machine')} ${isare(behind.length)} behind, short by ${n(T)} ${units(u.unit)} together.` : ' No machine is behind target.'}`));
    const top = behind.slice(0, p.top || 5); if (top.length > 1 && T && top.length < behind.length) notes.push(cal(`${top.length} machines make up ${pc(sum(top, r => r.gap) / T)} of this gap.`));
    const of = official(u.sc); if (of) notes[0] = cal(notes[0].t.replace(/: [\d,.]+ of .*?\)\./, `: ${n(of.a)} of ${n(of.t)} ${units(u.unit)} (${of.pText}).`));
    const L = can('shortfall') ? lostRows({ names: behind.map(r => r.name) }) : [], r = reasons(L).rows, why = m => { const o = []; if (can('shortfall')) { const q = reasons(lostRows({ names: [m] })).rows.slice(0, 2); if (q.length) o.push(q.map(z => `${z.label} ${n(z.days, 0)} days`).join(', ')); } if (can('exceptions')) { const e = openExc({ names: [m] })[0]; if (e) o.push(`now: ${e.CategoryLabel || e.Category}`); } return o.join('; ') || 'No reason recorded'; };
    if (r.length) { notes.push(rec(`For the machines behind target, the largest recorded reasons for lost days are ${r.slice(0, 3).map(q => `${q.label} (${n(q.days, 0)} days, ${pc(q.share)})`).join(', ')}.`)); notes.push(inf(`${r[0].label} is the likely main cause. The sheets record lost days, not the output lost for each reason, so its exact effect on progress cannot be worked out.`)); }
    else if (behind.length) notes.push(gap(can('shortfall') ? 'No reason is recorded for these machines, so the cause cannot be stated.' : 'The recorded reasons are on a tab that is not switched on for your login.'));
    return { title: `What is behind the shortfall: ${label(p.sc)}`, lead: X().periodLabel, table: top.length ? { head: ['Machine', 'Achieved', `Short by (${units(u.unit)})`, 'Recorded reasons'], rows: top.map(q => [mlink(q.name), pc(q.p), n(q.gap), why(q.name)]), num: [1, 2] } : null, chart: top.length > 2 && p.show === 'chart' ? { type: 'bar', labels: top.map(q => q.name), data: top.map(q => q.gap), unit: '', name: 'Short by' } : null, notes: notes.concat(p.brief ? [] : advice(p.sc, ['shortfall', 'progress'], 2)), tabs: ['progress', 'shortfall'], more: behind.length - top.length, lines: notes.map(q => q.t), ask: [['Show the reasons as a chart', { fn: 'reasons', sc: p.sc }]] };
  };

  F.trend = function (p) {
    if (!can('progress')) return needs('progress');
    const split = p.by === 'division' || (p.groups && p.groups.length > 1), u = unitOf(p.sc), full = l => l.filter(q => !q.open);
    if (split) {
      const g = (p.groups && p.groups.length > 1 ? p.groups : DIVS.map(d => ({ label: DIV[d], sc: Object.assign({}, p.sc, { div: d }) }))).map(q => { const w = unitOf(q.sc); return { label: q.label, m: months(w.sc, w.unit), unit: w.unit, sc: q.sc }; }), done = full(g[0].m), A = done[done.length - 2], B = done[done.length - 1];
      if (!B || !A) return { title: 'Month by month', notes: [gap('At least two complete months are needed.')], tabs: ['progress'] };
      const v = (q, k) => (q.m.find(z => z.k === k) || {}).v || 0, r = g.map(q => ({ label: q.label, sc: q.sc, a: v(q, A.k), b: v(q, B.k) })).map(q => Object.assign(q, { c: q.a ? 100 * (q.b - q.a) / q.a : null })).sort((x, y) => (y.c == null ? -1e9 : y.c) - (x.c == null ? -1e9 : x.c)), up = r.filter(q => q.c > 0);
      const w = r[r.length - 1], dr = w.c < 0 ? drivers(unitOf(w.sc), A.k, B.k) : null;
      return { title: `${MONL[B.k]} compared with ${MONL[A.k]}: ${u.what}`, lead: up.length ? `Improved: ${up.map(q => q.label).join(', ')}.` : 'None improved.', chart: { type: 'line', labels: done.map(q => q.label), series: g.map(q => ({ name: q.label, data: done.map(z => v(q, z.k)) })) }, table: { head: ['', MONL[A.k], MONL[B.k], 'Change'], rows: r.map(q => [q.label, n(q.a), n(q.b), sg(q.c)]), num: [1, 2, 3] },
        notes: [cal(`Complete months only${g[0].m.some(q => q.open) ? `; ${g[0].m.find(q => q.open).label} is still running and is left out` : ''}. ${split && !p.groups ? 'Each machine is counted where it works now, also for earlier months.' : ''}`)].concat(dr ? [cal(`${w.label}: the largest falls are ${dr}.`)] : [], [gap('The reasons sheet is not split by month, so the cause of a monthly change is not recorded.')]), tabs: ['progress'], lines: r.map(q => `${q.label}: ${MONL[A.k]} ${n(q.a)}, ${MONL[B.k]} ${n(q.b)} (${sg(q.c)})`) };
    }
    const m = months(u.sc, u.unit), done = full(m); if (!done.length) return { title: 'Month by month', notes: [gap('No complete month in this selection.')], tabs: ['progress'] };
    const B = done[done.length - 1], A = done[done.length - 2], hi = done.slice().sort((x, y) => y.v - x.v)[0], lo = lowest(done, q => q.v)[0], notes = [cal(`Highest ${hi.label} (${n(hi.v)}), lowest ${lo.label} (${n(lo.v)}) among complete months.`)];
    if (A && A.v) { const c = 100 * (B.v - A.v) / A.v, dr = drivers(u, A.k, B.k, c >= 0); notes.unshift(cal(`${B.label} ${n(B.v)} against ${A.label} ${n(A.v)} ${units(u.unit)}: ${sg(c)}.${dr ? ` Largest ${c >= 0 ? 'rises' : 'falls'}: ${dr}.` : ''}`)); }
    let run = 0; for (let i = done.length - 1; i > 0 && done[i].v < done[i - 1].v; i--) run++; if (run > 1) notes.push(cal(`Output has fallen for ${run} months in a row.`));
    const op = m.find(q => q.open); if (op) notes.push(rec(`${op.label} is still running: ${n(op.v)} ${units(u.unit)} so far.`));
    return { title: `Month by month: ${label(u.sc)}`, lead: `${u.what[0].toUpperCase() + u.what.slice(1)}.`, chart: { type: 'month', o: Object.assign(typeMonthOpts(m[0].rows, u.unit)) }, notes, tabs: ['progress'], lines: notes.map(q => q.t), ask: [['Compare the divisions by month', { fn: 'trend', by: 'division', sc: { type: p.sc.type } }]] };
  };
  function drivers(u, a, b, up) { const r = inScope(u.sc).filter(m => m.unit === u.unit).map(m => ({ m: m.machine, d: (Number(m[b]) || 0) - (Number(m[a]) || 0) })).sort((x, y) => up ? y.d - x.d : x.d - y.d).slice(0, 3).filter(q => up ? q.d > 0 : q.d < 0); return r.map(q => `${q.m} (${q.d > 0 ? '+' : '−'}${n(Math.abs(q.d))})`).join(', '); }

  F.yoy = function (p) {
    if (!can('progress')) return needs('progress');
    const x = X(), s = x && x.scopes[p.sc.srden || (p.sc.div ? 'W:' + p.sc.div : 'fleet')], y = s && s.yoy; if (!y) return { title: 'Year on year', notes: [gap('No year-on-year figure for this selection.')], tabs: ['progress'] };
    const t = ((DATA.progress.yoy || {}).byType || []).filter(r => r.pctChange != null && (!p.sc.type || r.type === p.sc.type)).sort((a, b) => a.pctChange - b.pctChange), whole = !p.sc.div && !p.sc.srden;
    const notes = p.sc.type ? [] : (y.lines || []).map(l => cal(`${l.label}: ${n(l.cur)} against ${n(l.prior)} (${sg(l.pct)})${l.lfl ? `; for the same ${l.lfl.n} machines in both years ${sg(l.lfl.pct)}` : ''}.`));
    if (p.sc.type && !whole) notes.push(gap('Year on year by type is available for SWR as a whole only.'));
    if (!whole && (y.ntDown || []).length) notes.push(cal(`Non-tamping types lower than last year: ${y.ntDown.map(q => `${q[0]} ${sg(q[1])}`).join(', ')}.`));
    return { title: `Year on year, ${y.window}: ${whole ? label(p.sc) : label({ div: p.sc.div, srden: p.sc.srden })}`, lead: 'Same months of both years.', chart: (whole || p.sc.type) && t.length > 1 ? { type: 'pct', rows: t } : null, table: p.sc.type && t[0] ? { head: ['Type', 'This year', 'Last year', 'Change'], rows: t.map(r => [r.type, n(r.currentYear), n(r.priorYear), sg(r.pctChange)]), num: [1, 2, 3] } : null, notes, tabs: ['progress'], lines: notes.map(q => q.t) };
  };

  F.failures = function (p) {
    if (!can('history') || !DATA.failureHistory) return can('exceptions') ? F.rank(Object.assign({}, p, { metric: 'exceptions', by: 'machine', order: 'worst' })) : needs('history');
    const now = failRows(p.sc), old = failRows(p.sc, 1), y = DATA.failureHistory.years.slice(-2), by = {}, cat = {}; if (!now.length) return { title: `Failures: ${label(p.sc)}`, notes: [rec(`No failure is recorded in ${y[1]} for this selection.`)], tabs: ['history'] };
    now.forEach(r => { cat[r.cat] = (cat[r.cat] || 0) + 1; const o = by[r.machine] = by[r.machine] || { c: 0, d: 0, k: {} }; o.c++; o.d += r.days; o.k[r.cat] = (o.k[r.cat] || 0) + 1; });
    const rows = Object.entries(by).map(([m, o]) => ({ m, c: o.c, d: o.d, k: Object.entries(o.k).sort((a, b) => b[1] - a[1])[0] })), again = rows.filter(r => r.k[1] > 1 && r.k[0] !== 'Not stated').sort((a, b) => b.k[1] - a.k[1] || b.d - a.d), list = again.slice(0, p.top || 7), D = sum(now, r => r.days), D0 = sum(old, r => r.days), cs = Object.entries(cat).sort((a, b) => b[1] - a[1]), t3 = rows.slice().sort((a, b) => b.d - a.d).slice(0, 3);
    const notes = [cal(`${y[1]} to date: ${plural(now.length, 'failure')}, ${n(D)} days lost. Same dates of ${y[0]}: ${old.length} and ${n(D0)}.`)]; if (D && rows.length > 3) notes.push(cal(`${t3.map(r => r.m).join(', ')} account for ${pc(sum(t3, r => r.d) / D)} of the days lost.`));
    if (again.length) notes.push(cal(`${plural(again.length, 'machine')} had the same category of failure more than once this year.`), inf('A repeated category suggests an underlying defect or incomplete repair. The register does not confirm this; the failure entries of the machine should be read together.')); else notes.push(cal('No machine had the same category of failure twice this year.'));
    return { title: `Failure pattern: ${label(p.sc)}`, chart: { type: 'bar', labels: cs.slice(0, 6).map(q => q[0]), data: cs.slice(0, 6).map(q => q[1]), unit: '', name: 'Failures by category' }, table: list.length ? { head: ['Machine', 'Repeated category', 'Times', 'All failures', 'Days lost'], rows: list.map(r => [mlink(r.m), r.k[0], r.k[1], r.c, n(r.d)]), num: [2, 3, 4] } : null, notes, tabs: ['history'], more: again.length - list.length, lines: notes.map(q => q.t) };
  };

  F.anomalies = function (p) {
    if (!can('progress')) return needs('progress');
    const out = [], ms = inScope(p.sc).filter(m => working(m) && m.unit);
    ms.forEach(m => { const v = MON.filter(k => typeof m[k] === 'number' && chMonthState(k) === 'done').map(k => ({ k, v: m[k] })); if (v.length < 4) return; const L = v[v.length - 1], b = v.slice(0, -1), avg = sum(b, q => q.v) / b.length; if (avg > 0 && L.v < avg / 3) out.push({ m: m.machine, w: L.v === 0 ? `No output in ${MONL[L.k]}` : `Sudden fall in ${MONL[L.k]}`, t: `${n(L.v)} against an average of ${n(avg)} ${units(m.unit)} in earlier months`, s: 1 - L.v / avg }); else if (avg > 0 && L.v > avg * 3) out.push({ m: m.machine, w: `Sudden rise in ${MONL[L.k]}`, t: `${n(L.v)} against an average of ${n(avg)} ${units(m.unit)}`, s: .4 }); });
    if (can('shortfall')) { const l = lostRows(p.sc).filter(m => m.pctUtilisation != null && m.pctMachineAvailability != null), q = (f, t) => { const a = l.map(f).sort((x, y) => x - y); return a[Math.floor(a.length * t)]; }, hi = q(m => m.pctMachineAvailability, .75), lo = q(m => m.pctUtilisation, .25); l.filter(m => m.pctMachineAvailability >= hi && m.pctUtilisation <= lo).forEach(m => out.push({ m: m.matchedMachine || m.name, w: 'Available but little used', t: `Availability ${n(m.pctMachineAvailability, 1)}%, utilisation ${n(m.pctUtilisation, 1)}%`, s: .6 })); }
    out.sort((a, b) => b.s - a.s); const t = out.slice(0, p.top || 8);
    return { title: `Unusual values: ${label(p.sc)}`, table: t.length ? { head: ['Machine', 'What is unusual', 'Figures'], rows: t.map(r => [mlink(r.m), r.w, r.t]) } : null, notes: [cal(`${plural(out.length, 'case')} found. Checks: last complete month below one third or above three times the machine's earlier average${can('shortfall') ? '; availability in the highest quarter with utilisation in the lowest quarter' : ''}.`)].concat(out.length ? [inf('An unusual value may be real or a sheet entry to be checked. The cause is not recorded with it.')] : []), tabs: ['progress', 'shortfall'], more: out.length - t.length, lines: t.map(r => `${r.m}: ${r.w}, ${r.t}`) };
  };

  F.machine = function (p) {
    const name = (p.sc.names || [])[0], m = machines().find(q => q.machine === name); if (!m) return null;
    const sc = { names: [name] }, a = achieved(sc)[0], k = [], notes = [], L = can('shortfall') ? lostRows(sc)[0] : null, x = X(), mode = months(sc, m.unit || '');
    if (can('progress') && a) k.push(['Achieved', pc(a.p), `${n(a.a)} of ${n(a.t)} ${units(a.unit)}`]);
    if (L) k.push(['Availability', n(L.pctMachineAvailability, 1) + '%', `${n(L.totalDownDays, 0)} days lost`], ['Utilisation', n(L.pctUtilisation, 1) + '%', 'of available days']);
    const fr = can('history') && DATA.failureHistory ? failRows(sc) : null; if (fr) k.push(['Failures this year', fr.length, `${n(sum(fr, r => r.days))} days lost`]);
    if (can('exceptions')) { const e = openExc(sc)[0]; if (e) notes.push(rec(`Open exception: ${e.CategoryLabel || e.Category}${e.DaysUnder != null ? `, ${e.DaysUnder} days` : ''}${e.Location ? `, at ${String(e.Location).replace(/^at\s+/i, '')}` : ''}.`)); }
    if (L) { const r = reasons([L]).rows.slice(0, 3); if (r.length) notes.push(rec(`Lost days: ${r.map(q => `${q.label} ${n(q.days, 0)}`).join(', ')}.`)); }
    if (can('fleet')) overhaul(sc).slice(0, 2).forEach(e => notes.push(rec(`${e.type} ${e.month || ''}: ${e.status}${e.completionDate ? `, done ${e.completionDate}` : ''}.`)));
    if (can('progress') && a) { const o = achieved({ type: m.type }).filter(working), i = o.slice().sort((q, w) => w.p - q.p).findIndex(q => q.name === name); if (i >= 0 && o.length > 2) notes.push(cal(`Position among ${o.length} working ${m.type} machines: ${i + 1}.`)); const y = (x.machines[name] || {}).yoy; if (y && y.status === 'comparable' && y.prior) notes.push(cal(`Year on year (${x.yoyWindow}): ${n(y.cur)} against ${n(y.prior)} ${units(y.unit)} (${sg(100 * (y.cur - y.prior) / y.prior)}).`)); }
    const pl = place(name); if (!k.length && !notes.length) return needs('progress');
    const say = [], has = re => notes.filter(q => re.test(q.t)).map(q => q.t), M = p.metric, lostT = L ? `${n(L.totalDownDays, 0)} days lost this year${reasons([L]).rows.length ? `: ${reasons([L]).rows.slice(0, 3).map(q => `${q.label} ${n(q.days, 0)}`).join(', ')}` : ''}.` : '';
    if (p.ioh) say.push(...(has(/^(IOH|POH)/).length ? has(/^(IOH|POH)/) : [`No IOH or POH is planned for ${name} this year.`]));
    else if (M === 'availability' && L) say.push(`${name} was available for ${n(L.pctMachineAvailability, 1)}% of its days.`, lostT);
    else if (M === 'utilisation' && L) say.push(`${name} was used on ${n(L.pctUtilisation, 1)}% of its available days.`, lostT);
    else if (M === 'downdays' && L) say.push(lostT);
    else if (M === 'failures' && fr) say.push(fr.length ? `${name} had ${plural(fr.length, 'failure')} this year, with ${plural(Math.round(sum(fr, r => r.days)), 'day')} lost.` : `No failure is recorded for ${name} this year.`);
    else { if (p.why && lostT) say.push(lostT); if (a) say.push(`${name} is at ${pc(a.p)} of its target to date: ${n(a.a)} of ${n(a.t)} ${units(a.unit)}.${has(/^Position/).length ? ' ' + has(/^Position/)[0] : ''}`); if (lostT && !p.why) say.push(lostT); say.push(...has(/^Open exception/)); }
    return { say, links: machineLinks(name), title: name, lead: [m.typeFullName || m.type, pl.key || DIV[pl.div || m.div], m.status].filter(Boolean).join(', '), kpis: k, chart: can('progress') && mode.length > 1 ? { type: 'month', o: typeMonthOpts([m], m.unit) } : null, notes, tabs: ['progress'], drawer: can('progress') ? name : null, lines: k.map(q => `${q[0]}: ${q[1]} (${q[2]})`).concat(notes.map(q => q.t)) };
  };

  // ------------------------------------------------------------ a period of days, from the Monthly Progress sheet
  const DAY = 86400000, dt = s => new Date(s + 'T00:00:00'), iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`, MNAME = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], dl = s => `${Number(s.slice(8))} ${MNAME[Number(s.slice(5, 7)) - 1]}`;
  const lastDay = () => machines().reduce((a, m) => { const L = m.dailyLog || [], d = L.length ? L[L.length - 1].date : ''; return d > a ? d : a; }, '');
  // Period named in the question -> {from, to, text}, else null.
  function windowOf(l) {
    const end = lastDay(); if (!end) return null;
    const W = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, ten: 10, fifteen: 15, thirty: 30 }, E = dt(end), span = k => { k = Math.min(Math.max(k, 1), 260); return { from: iso(new Date(E.getTime() - (k - 1) * DAY + 3600000)), to: end, text: k === 1 ? 'latest day' : `last ${k} days` }; };
    let m = l.match(/(?:last|past|previous|recent)\s+(\d{1,3}|one|two|three|four|five|six|seven|ten|fifteen|thirty)\s*(day|week|month)s?/);
    if (m) { const k = W[m[1]] || Number(m[1]); return span(k * (m[2] === 'week' ? 7 : m[2] === 'month' ? 30 : 1)); }
    if (/(last|past|this) week/.test(l)) return span(7); if (/fortnight/.test(l)) return span(15); if (/\b(yesterday|today|latest day)\b/.test(l)) return span(1); if (/\b(recently|lately|recent days)\b/.test(l)) return span(30);
    const month = (y, k) => { const a = new Date(y, k, 1), b = new Date(y, k + 1, 0); return a > E ? null : { from: iso(a), to: b > E ? end : iso(b), text: `${MNAME[a.getMonth()]} ${a.getFullYear()}`, month: true }; };
    if (/(last|previous) month/.test(l)) return month(E.getFullYear(), E.getMonth() - 1); if (/(this|current) month/.test(l)) return month(E.getFullYear(), E.getMonth());
    m = l.match(/\b(?:in|during|for|of) (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b/);
    if (m) { const k = MNAME.findIndex(q => q.toLowerCase() === m[1]); return month(E.getFullYear() - (k > E.getMonth() ? 1 : 0), k); }
    return null;
  }
  // Why a day has no output: the remark of the sheet, put in a group.
  const CAUSE = [
    ['IOH/POH', /\b(ioh|poh)\b/], ['Block not planned', /not planned|no sanctioned|not (been )?utili|not utile|site not ready|waiting for (prc|20rp|sleeper|new bfr)/], ['Waiting for programme', /program/],
    ['Heavy traffic or block not given', /traffic|not permitted|not given|not granted|refus|controller|cancel+ed by/], ['Bad weather or wet muck', /rain|weather|\bwet\b|muck|cyclone|flood/], ['Shifting', /shift(?!ed to night)|shifing|movement|transit|on run|planned to move|direction change|reached/],
    ['Repair or schedule', /repair|sch?e[cd]h?[ud]*le|attention|txr|bpc|depot|prepar|fail|break ?down|defect|commission/], ['Staff or holiday', /\bnh\b|\bcl\b|holiday|festival|fesitival|staff|crew|sunday|\brest\b/], ['Moved to night block', /night/],
  ];
  const causeOf = t => { const l = String(t).toLowerCase(); return (CAUSE.find(c => c[1].test(l)) || ['Other'])[0]; };
  const DO = {
    'IOH/POH': 'Agree the release date with the workshop, so that the machine returns on time.', 'Block not planned': 'Give P.Way and Traffic a weekly block programme and confirm each block the day before.', 'Waiting for programme': 'Fix the next site before the present work ends.',
    'Heavy traffic or block not given': 'Ask Operating for a fixed block time for this section, or a night block.', 'Bad weather or wet muck': 'Keep a dry section ready for wet days.', Shifting: 'Finish the nearby work before moving, and fix the path and loco in advance.',
    'Repair or schedule': 'Do schedule attention on days without a block.', 'Staff or holiday': 'Arrange relief staff before holidays.', 'Moved to night block': 'Confirm the night block and crew in advance.',
  };
  // One machine in one period.
  function dayRows(m, w) {
    const k = m.dailyLogUnit === 'm' && m.unit === 'Km' ? 0.001 : 1, turn = /T\/O|unit/i.test(m.unit || ''), L = (m.dailyLog || []).filter(e => e.date >= w.from && e.date <= w.to);
    return L.map(e => {
      if (typeof e.value === 'number') return { d: e.date, v: e.value * k, on: e.value > 0, cause: e.value > 0 ? null : 'Other', t: '' };
      const q = String(e.value).replace(/\s+/g, ' ').trim(), a = q.match(/^(\d+(?:\.\d+)?)\s*(\+|t\s*\/|u\b|units?\b)/i);      // "1.0+100", "1 T/O": turnouts done
      return a ? { d: e.date, v: turn ? Number(a[1]) : 0, on: true, cause: null, t: q } : { d: e.date, v: 0, on: false, cause: causeOf(q), t: q };
    });
  }
  function causes(rows) { const o = {}; rows.filter(r => !r.on).forEach(r => { (o[r.cause] = o[r.cause] || []).push(r); }); return Object.entries(o).map(([label, l]) => ({ label, l, days: l.length })).sort((a, b) => b.days - a.days); }
  const before = w => { const a = dt(w.from), b = dt(w.to), k = Math.round((b - a) / DAY) + 1; if (w.month) { const p = new Date(a.getFullYear(), a.getMonth() - 1, 1); return { from: iso(p), to: iso(new Date(a.getFullYear(), a.getMonth() - 1, k >= 28 ? new Date(a.getFullYear(), a.getMonth(), 0).getDate() : k)) }; } return { from: iso(new Date(a.getTime() - k * DAY + 3600000)), to: iso(new Date(a.getTime() - DAY + 3600000)) }; };
  const tell = c => c.slice(0, 3).map(q => `${q.label.replace(/^[A-Z](?=[a-z])/, z => z.toLowerCase())} ${q.days}`).join(', ');
  const advise = c => c.filter(q => DO[q.label]).slice(0, 3).map(q => `${q.label}, ${plural(q.days, 'day')}: ${DO[q.label]}`);

  F.recent = function (p) {
    if (!can('progress')) return needs('progress');
    const w = p.win, name = (p.sc.names || [])[0]; if (!w) return null;
    if (name) {
      const m = machines().find(q => q.machine === name); if (!m) return null;
      const R = dayRows(m, w); if (!R.length) { const r = F.machine(p); if (r && !r.none) { const g = `There is no day-by-day entry for ${name} in ${w.month ? '' : 'the '}${w.text}, so the year's figures are given.`; r.notes = [gap(g)].concat(r.notes || []); r.say = [g].concat(r.say || []); } return r; }
      const u = units(m.unit), dg = 2, out = sum(R, r => r.v), on = R.filter(r => r.on), off = R.length - on.length, c = causes(R), rate = m.targetMonth > 0 ? m.targetMonth * R.length / 30 : null, B = dayRows(m, before(w)), was = sum(B, r => r.v), notes = [], say = [], avg = on.length ? out / on.length : 0;
      const partial = R.length < Math.round((dt(w.to) - dt(w.from)) / DAY) + 1, some = on.some(r => r.t && !/T\/O|unit/i.test(m.unit || ''));
      say.push(out > 0 || !on.length ? `${name} gave ${n(out, dg)} ${u} in ${w.month ? '' : 'the '}${w.text} (${dl(w.from)} to ${dl(w.to)})${rate ? `, ${pc(out / rate)} of its target for ${plural(R.length, 'day')}` : ''}. It had output on ${on.length} of ${plural(R.length, 'day')}.` : `${name} had output on ${on.length} of ${plural(R.length, 'day')} (${dl(w.from)} to ${dl(w.to)}).`);
      if (off) say.push(`No output on ${plural(off, 'day')}: ${tell(c)}.`);
      const adv = advise(c); if (rate && out < rate && avg > 0 && avg < m.targetMonth / 30) adv.unshift(`Output per day: ${n(avg, dg)} ${u} on a day with output, ${n(m.targetMonth / 30, dg)} ${u} needed every day. Ask for longer blocks.`);
      if (p.improve && adv.length) say.push('To improve:\n' + adv.map((q, i) => `${i + 1}. ${q}`).join('\n'));
      if (B.length >= R.length * 0.8 && was > 0) notes.push(cal(`${w.month ? 'The month before' : `The ${plural(B.length, 'day')} before`}: ${n(was, dg)} ${u}, so the change is ${sg(100 * (out - was) / was)}.`));
      if (R.length >= 14 && out > 0) { const h = Math.floor(R.length / 2), a = sum(R.slice(0, h), r => r.v), b = out - a; if (a > 2 * b || b > 2 * a) notes.push(cal(`${pc(Math.max(a, b) / out)} of the output came ${a > b ? `up to ${dl(R[h - 1].d)}` : `after ${dl(R[h - 1].d)}`}.`)); }
      if (off && avg > 0) notes.push(cal(`On a day with output it gives ${n(avg, dg)} ${u} on average. Five more such days would add about ${n(5 * avg, dg)} ${u}.`));
      if (m.annualTarget > 0 && m.actualToDate != null) { const E = dt(lastDay()), left = (new Date(E.getMonth() > 2 ? E.getFullYear() + 1 : E.getFullYear(), 2, 31) - E) / DAY / 30.4; if (left > 0.3) { const need = (m.annualTarget - m.actualToDate) / left; notes.push(cal(need > 0 ? `To reach the annual target of ${n(m.annualTarget)} ${u} it needs ${n(need, dg)} ${u} a month from now.` : 'It has already reached its annual target.')); } }
      const bp = ((DATA.blockPlan || {}).machines || {})[name], nx = bp ? (bp.days || []).filter(q => q.d > lastDay() && q.plan && !q.done).slice(0, 2) : []; if (nx.length) notes.push(rec(`Block plan: ${nx.map(q => `${dl(q.d)}, ${String(q.plan).replace(/\s+/g, ' ').trim()}`).join('; ')}.`));
      if (partial) notes.push(gap(`Entries are there for ${R.length} of the ${Math.round((dt(w.to) - dt(w.from)) / DAY) + 1} days.`)); if (some) notes.push(gap('Turnouts done on some days are written as text and are not in the total.'));
      const k = [['Output', `${n(out, dg)} ${u}`, rate ? `${pc(out / rate)} of target` : ''], ['Days with output', `${on.length} of ${R.length}`, off ? `${off} without` : ''], ['Average a working day', `${n(avg, dg)} ${u}`, '']]; if (B.length) k.push([w.month ? 'Month before' : 'Period before', `${n(was, dg)} ${u}`, was > 0 ? sg(100 * (out - was) / was) : '']);
      return { title: `${name}: ${w.text}`, lead: `${dl(w.from)} to ${dl(w.to)}, ${m.typeFullName || m.type}`, kpis: k, chart: R.length > 1 && out > 0 ? { type: 'days', labels: R.map(r => dl(r.d)), data: R.map(r => r.v), name: `Output each day, ${u}` } : null,
        table: c.length ? { head: ['Days without output', 'Days', 'As written in the sheet'], rows: c.map(q => [q.label, String(q.days), [...new Set(q.l.map(r => r.t.replace(/[.\s]+$/, '')).filter(Boolean))].slice(0, 3).join('; ') || 'Zero entered']), num: [1] } : null,
        notes: (p.improve ? adv.map(sug).concat(notes) : notes.concat(adv.map(sug))), say, drawer: name, links: machineLinks(name), tabs: ['progress'], lines: say.concat(notes.map(q => q.t)), ask: [[`Year so far of ${name}`, { fn: 'machine', sc: p.sc }]].concat(p.improve ? [] : [['How can it improve?', { fn: 'recent', sc: p.sc, win: w, improve: true }]]) };
    }
    // Several machines: only one unit can be added, so tamping km unless a type is named.
    let sc = Object.assign({}, p.sc); if (!sc.type && (!sc.cat || sc.cat === 'all')) sc.cat = 'tamping';
    let l = inScope(sc).filter(m => (m.dailyLog || []).length && (sc.type || m.unit === 'Km')); const u0 = (l[0] || {}).unit; l = l.filter(m => m.unit === u0); if (!l.length) return { title: `${label(sc)}: ${w.text}`, notes: [gap(`There is no day-by-day entry for ${label(sc)}.`)], say: [`There is no day-by-day entry for ${label(sc)}.`] };
    const u = units(u0), P = before(w), T = l.map(m => { const R = dayRows(m, w), on = R.filter(r => r.on).length; return { m, R, on, out: sum(R, r => r.v), c: causes(R), was: sum(dayRows(m, P), r => r.v), rate: m.targetMonth > 0 ? m.targetMonth * R.length / 30 : 0 }; }).filter(t => t.R.length), out = sum(T, t => t.out), was = sum(T, t => t.was), rate = sum(T, t => t.rate), c = causes([].concat(...T.map(t => t.R))), off = sum(c, q => q.days), all = sum(T, t => t.R.length), days = [...new Set([].concat(...T.map(t => t.R.map(r => r.d))))].sort(), S1 = T.filter(t => t.rate > 0).sort((a, b) => (a.out / a.rate - b.out / b.rate) * (p.order === 'best' ? -1 : 1)), adv = advise(c); { const on = all - off, a = on ? out / on : 0, need = all ? rate / all : 0; if (rate && a > 0 && a < need) adv.unshift(`Output per day: ${n(a, 2)} ${u} for a machine on a day with output, ${n(need, 2)} ${u} needed every day. Ask for longer blocks.`); }
    const say = [`${label(sc).replace(/, (non-)?tamping$/, ' $1tamping machines')} gave ${n(out)} ${u} in ${w.month ? '' : 'the '}${w.text} (${dl(w.from)} to ${dl(w.to)})${rate ? `, ${pc(out / rate)} of the target for these days` : ''}${was > 0 ? `. The period before gave ${n(was)} ${u} (${sg(100 * (out - was) / was)})` : ''}.`]; if (off) say.push(`Machine-days without output: ${n(off, 0)} of ${n(all, 0)}; ${tell(c)}.`); if (p.improve && adv.length) say.push('To improve:\n' + adv.map((q, i) => `${i + 1}. ${q}`).join('\n'));
    else if (S1.length > 2) say.push(`${p.order === 'best' ? 'Highest' : 'Lowest'}: ${S1.slice(0, 3).map(t => `${t.m.machine} ${pc(t.out / t.rate)}`).join(', ')}.`);
    return { title: `${label(sc)}: ${w.text}`, lead: `${dl(w.from)} to ${dl(w.to)}, ${plural(T.length, 'machine')}`, kpis: [['Output', `${n(out)} ${u}`, rate ? `${pc(out / rate)} of target` : ''], ['Period before', `${n(was)} ${u}`, was > 0 ? sg(100 * (out - was) / was) : ''], ['Days with output', pc((all - off) / all), `${n(all - off, 0)} of ${n(all, 0)} machine-days`]],
      chart: days.length > 1 ? { type: 'days', labels: days.map(dl), data: days.map(d => sum(T, t => sum(t.R.filter(r => r.d === d), r => r.v))), name: `Output each day, ${u}` } : null, table: { head: ['Machine', `Output, ${u}`, 'Of target', 'Days with output', 'Main reason for the other days'], rows: S1.slice(0, p.top || 10).map(t => [mlink(t.m.machine), n(t.out), pc(t.out / t.rate), `${t.on} of ${t.R.length}`, t.c[0] ? `${t.c[0].label}, ${plural(t.c[0].days, 'day')}` : '']), num: [1, 2, 3] }, more: S1.length - Math.min(S1.length, p.top || 10),
      notes: adv.map(sug).concat(c.length ? [cal(`Days without output: ${c.map(q => `${q.label} ${q.days}`).join(', ')}.`)] : [], sc.cat === 'tamping' && !p.sc.type && !p.sc.cat ? [gap('Tamping machines measured in km only, as other units cannot be added.')] : []), say, tabs: ['progress', 'shortfall'], lines: say };
  };
  // Drawers and places that show more on one machine.
  function openAt(name, id) { openMachineDetailDrawer(name); if (id) setTimeout(() => { const s = el('mdsec-' + id); if (s) { s.open = true; s.scrollIntoView({ block: 'start', behavior: calm() ? 'auto' : 'smooth' }); } }, 260); }
  function machineLinks(name) {
    const m = machines().find(q => q.machine === name), o = []; if (!m || !can('progress')) return o;
    o.push(['Machine details', () => openAt(name)]); if ((m.dailyLog || []).length) o.push(['Daily entries', () => openAt(name, 'last15')]); if (((DATA.blockPlan || {}).machines || {})[name]) o.push(['Block plan', () => openAt(name, 'plan')]);
    if (can('history') && DATA.failureHistory && failRows({ names: [name] }).length) o.push(['Failures', () => openAt(name, 'fail')]);
    const pk = C.pack(), e = pk && Object.values(pk.machines || {}).find(q => findMachineByName(q.name) === name), st = e && ((e.parts || {}).loc || {}).station; if (st && can('overview') && window.NM && window.NM.focusStation) o.push(['Show on map', () => window.NM.focusStation(st)]);
    return o;
  }

  // Main findings, most significant first: what is short or worsening goes before what is in order.
  function findings(sc) {
    const o = [], x = X(), s = x && x.scopes[sc.srden || (sc.div ? 'W:' + sc.div : 'fleet')], add = (w, part) => part && o.push(Object.assign({ w }, part));
    if (can('progress') && s && !sc.type) {
      const k = s.tamping.km; if (k) add(k.p < 1 ? 9 : 3, cal(`Tamping progress is ${k.pText} of target to date: ${n(k.a)} of ${n(k.t)} km${k.p < 1 ? `, short by ${n(k.t - k.a)} km` : ''}.`));
      const t = s.tamping.types.concat((s.nonTamping || {}).types || []).filter(q => q.main && q.p != null), low = lowest(t.filter(q => !q.on), q => q.p); if (low.length) add(7, cal(`${low.length} of ${t.length} machine types are below target; lowest ${low.slice(0, 3).map(q => `${q.type} ${q.pText}`).join(', ')}.`));
      const y = ((s.yoy || {}).lines || [])[0]; if (y) add(y.pct < 0 ? 6 : 3, cal(`${y.label} ${y.pct < 0 ? 'is lower than' : 'is higher than'} last year (${s.yoy.window}): ${sg(y.pct)}${y.lfl ? `, same machines ${sg(y.lfl.pct)}` : ''}.`));
      const m = months(Object.assign({}, sc, { cat: 'tamping' }), 'Km').filter(q => !q.open), B = m[m.length - 1], A = m[m.length - 2]; if (A && A.v) { const c = 100 * (B.v - A.v) / A.v; add(c < 0 ? 5 : 2, cal(`${B.label} tamping output was ${n(B.v)} km against ${n(A.v)} km in ${A.label} (${sg(c)}).`)); }
    } else if (can('progress') && sc.type) { const a = achieved(sc), t = sum(a, r => r.t); if (t && new Set(a.map(r => r.unit)).size === 1) add(8, cal(`${sc.type}: ${pc(sum(a, r => r.a) / t)} of target to date, ${a.filter(r => working(r) && r.p < 1).length} of ${a.filter(working).length} working machines behind.`)); }
    if (can('shortfall')) { const l = lostRows(sc), r = reasons(l).rows; if (r.length > 1) add(8, rec(`Largest reasons for lost days: ${r.slice(0, 3).map(q => `${q.label} ${n(q.days, 0)} days (${pc(q.share)})`).join(', ')}.`)); if (l.length > 2) add(4, cal(`Availability ${pc(avail(sc))}, block utilisation ${pc(util(sc))}.`)); }
    if (can('exceptions')) { const e = openExc(sc), g = e.filter(q => q.Type !== 'commissioning' && q.DaysUnder != null).sort((a, b) => b.DaysUnder - a.DaysUnder)[0], cm = e.filter(q => q.Type === 'commissioning' && q.DaysUnder != null)[0]; add(e.length ? 6 : 1, rec(`${plural(e.length, 'open exception')} on ${excDay()}${g ? `; longest ${g.Machine}, ${g.CategoryLabel || g.Category}, ${g.DaysUnder} days` : ''}${cm ? ` (${cm.Machine} is under commissioning, ${n(cm.DaysUnder)} days)` : ''}.`)); }
    if (can('fleet')) { const q = overhaul(sc).filter(e => e.status === 'Overdue for Release'); if (q.length) add(7, rec(`${plural(q.length, 'machine')} overdue for release for IOH/POH: ${q.slice(0, 5).map(e => e.machine).join(', ')}${q.length > 5 ? ' and others' : ''}.`)); }
    if (can('history') && DATA.failureHistory) { const a = failRows(sc), b = failRows(sc, 1), da = sum(a, r => r.days), d0 = sum(b, r => r.days); if (a.length) add(da > d0 ? 6 : 3, cal(`Failures this year: ${a.length} with ${n(da)} days lost, against ${b.length} and ${n(d0)} on the same dates last year.`)); }
    return o.sort((a, b) => b.w - a.w);
  }
  // Suggestions of the existing Presentation Builder, worked out from the figures.
  function advice(sc, keys, k) { if ((sc.names || []).length || !window.SAMDECK || !window.SAMDECK.improve) return []; const o = []; keys.forEach(q => { try { (window.SAMDECK.improve(q, { div: sc.div || null, srden: sc.srden || null, type: sc.type || null, strict: true }) || []).forEach(t => o.push(sug(t))); } catch (e) { /* none */ } }); return o.slice(0, k || 3); }

  F.summary = function (p) {
    const f = findings(p.sc); if (!f.length) return needs('progress');
    const x = X(), s = x && x.scopes[p.sc.srden || (p.sc.div ? 'W:' + p.sc.div : 'fleet')], k = [];
    if (can('progress') && s && s.tamping.km && !p.sc.type) k.push(['Tamping progress', s.tamping.km.pText, 'of target to date']);
    if (can('shortfall')) { const l = lostRows(p.sc); if (l.length) k.push(['Availability', pc(avail(p.sc)), 'of machine-days'], ['Utilisation', pc(util(p.sc)), 'of available days']); }
    if (can('exceptions')) k.push(['Open exceptions', openExc(p.sc).length, excDay()]);
    return { title: `Position of ${label(p.sc)}`, lead: x ? x.periodLabel : '', kpis: k, notes: f.slice(0, p.detail === 'detailed' ? 10 : 6).concat(advice(p.sc, ['shortfall', 'exceptions', 'fleet'], p.detail === 'detailed' ? 4 : 2)), tabs: ['progress', 'shortfall', 'exceptions'], lines: f.map(q => q.t), ask: [['Machines needing attention', { fn: 'attention', sc: p.sc }], ['Make slides of this', { fn: 'review', purpose: p.sc.div || p.sc.srden ? 'division' : 'cetmc', sc: p.sc, detail: 'brief' }]] };
  };
  F.recommend = function (p) {
    const a = advice(p.sc, ['progress', 'shortfall', 'exceptions', 'fleet', 'doubleshift', 'livesources'], 7), seen1 = new Set(), l = a.filter(q => !seen1.has(q.t) && seen1.add(q.t)), f = findings(p.sc).slice(0, 3);
    if (!l.length) return { title: `What can be done: ${label(p.sc)}`, notes: [gap('The recorded figures do not point to a specific action.')], tabs: ['progress'] };
    return { say: l.slice(0, 3).map((q, i) => `${i + 1}. ${q.t}`), title: `What can be done: ${label(p.sc)}`, lead: 'Suggestions worked out from the recorded figures, for discussion.', notes: l.concat(f), tabs: ['shortfall', 'progress'], lines: l.map(q => q.t), ask: [['Machines needing attention', { fn: 'attention', sc: p.sc }]] };
  };
  // "Explain this": what stands behind the last answer, or behind the open tab.
  F.explain = function (p) {
    const l = p.empty && last ? last.plan : null, sc = l ? l.sc : p.sc, m = l ? null : (typeof currentModule !== 'undefined' ? currentModule : ''), fn = l ? l.fn : { progress: 'compare', shortfall: 'reasons', exceptions: 'attention', history: 'failures' }[m] || 'summary';
    const to = { compare: 'rootcause', rank: 'rootcause', yoy: 'rootcause', trend: 'rootcause', summary: 'rootcause', rootcause: 'reasons', reasons: 'compare', failures: 'attention', attention: 'reasons', anomalies: 'reasons', machine: 'reasons', recommend: 'rootcause' }[fn] || 'summary';
    const names = l && l.fn === 'rank' && l.by === 'machine' && last.out && last.out.table ? last.out.table.rows.map(r => (r[0] || {}).m).filter(Boolean) : null;
    if (names && names.length && can('shortfall')) return F.reasons(Object.assign({}, p, { sc: { names } , title: 1 }));
    const r = F[to](Object.assign({}, p, { sc: sc.names && to !== 'reasons' ? {} : sc })); if (r && !r.none) r.lead = `${l ? 'Behind the last answer' : `Behind the ${C.tabName(m) || 'present'} tab`}. ${r.lead || ''}`; return r;
  };

  // ------------------------------------------------------------ presentations (existing builder)
  const REVIEW = {
    cetmc: ['gm', 'Track Machines: Review for CE/TMC', ['overview', 'progress', 'shortfall', 'exceptions', 'fleet', 'discussion']],
    pce: ['gm', 'Track Machines: Review for PCE', ['overview', 'progress', 'shortfall', 'exceptions', 'fleet', 'discussion']],
    division: ['division', 'Track Machines: Divisional Performance Review', ['overview', 'progress', 'shortfall', 'exceptions', 'fleet', 'doubleshift', 'infra', 'discussion']],
    monthly: ['monthly', 'Track Machines: Monthly Progress', ['progress', 'shortfall', 'fleet', 'doubleshift', 'discussion']],
    exceptions: ['custom', 'Track Machines: Exceptions and Failures', ['exceptions', 'livesources', 'fleet', 'discussion']],
    utilisation: ['custom', 'Track Machines: Machine Utilisation', ['shortfall', 'progress', 'doubleshift', 'discussion']],
    board: ['custom', 'Track Machines: Position for Railway Board', ['overview', 'progress', 'shortfall', 'fleet', 'infra', 'unitcost', 'discussion']],
  };
  function review(p) {
    const D = window.SAMDECK, r = REVIEW[p.purpose] || REVIEW.cetmc; if (!D || !C.openPlan) return false;
    const have = D.sections(), ids = r[2].filter(id => have.some(s => s.id === id)); if (!ids.length) { C.botSay('None of the tabs needed for this review are switched on for your login.'); return true; }
    const brief = p.detail !== 'detailed', opt = {};
    if (!brief && have.some(s => s.id === 'machines') && (p.sc.div || p.sc.srden || p.sc.type)) ids.splice(-1, 0, 'machines');
    have.forEach(s => { let k = 0; opt[s.id] = Object.fromEntries((s.options || []).map(o => [o[0], !!o[2] && (!brief || s.id === 'discussion' || (o[0] !== 'improve' && k++ < 2))])); });
    if (brief && opt.overview) opt.overview.where = false;
    const f = findings(p.sc), at = F.attention({ sc: p.sc, top: 10, brief: true }), sc = p.sc;
    const c = { sections: ids, options: opt, notes: true, div: sc.div || (sc.srden || '').slice(0, 3) || null, srden: sc.srden || null, type: sc.type || null, group: p.purpose === 'division' && !sc.div && !sc.srden ? 'div' : null, strict: true, extras: { agenda: !brief, dividers: !brief, takeaways: !brief, closing: true, morph: true, builds: false },
      deckTitle: r[1], subtitle: label({ div: sc.div, srden: sc.srden, type: sc.type }).replace(/^SWR/, 'South Western Railway'), presenter: '', designation: '', date: new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }),
      lead: { findings: f.slice(0, brief ? 6 : 10).map(q => q.t), table: at.table ? { head: at.table.head, rows: at.table.rows.map(q => [q[0].m || q[0], String(q[1]), q[2]]) } : null } };
    C.botSay(`${brief ? 'Short' : 'Detailed'} review prepared from today's figures, with the main findings first. Check the slides, then build.`);
    C.openPlan(r[0], c);
    C.showChips([brief ? 'Make it detailed' : 'Make it short', 'Choose everything myself'], t => { if (/myself/.test(t)) C.startDeck(); else review(Object.assign({}, p, { detail: brief ? 'detailed' : 'brief' })); });
    last = { plan: Object.assign({}, p, { fn: 'review' }), out: null };
    return true;
  }

  // ------------------------------------------------------------ understanding, with fixed rules
  function typesIn(text) { const u = ' ' + text.toUpperCase().replace(/[^A-Z0-9 ]/g, ' ') + ' ', o = []; C.types().concat(Object.keys(C.typeAlias)).forEach(t => { const v = t in C.typeAlias ? C.typeAlias[t] : t; if (v && new RegExp('\\b' + t + 'S?\\b(?! ?\\d)').test(u) && !o.includes(v)) o.push(v); }); return o; }
  function machinesIn(text) { const o = []; (C.pack() ? C.packFindMachines(text) : []).forEach(k => { const p = C.pack().machines[k], m = p && findMachineByName(p.name); if (m && !o.includes(m)) o.push(m); }); if (!o.length) (text.match(/\b\d{4,6}\b/g) || []).forEach(q => { const h = machines().filter(m => new RegExp('(^|\\D)' + q + '$').test(m.machine)); if (h.length === 1) o.push(h[0].machine); });
    if (!o.length) { const z = q => q.toUpperCase().replace(/[^A-Z0-9]/g, ''), t = z(text); machines().forEach(q => { if (/&/.test(q.machine) && t.includes(z(q.machine))) o.push(q.machine); }); } return o; }
  function divsIn(l) { return C.divWords.filter(([, re]) => re.test(l)).map(q => q[0]); }
  function srdensIn(text) {
    const l = ' ' + text.toLowerCase() + ' ', K = C.jurKeys(), o = [], re = /(?:\b(ubl|sbc|mys|hubballi|hubli|bengaluru|bangalore|mysuru|mysore)\b[\s,\-]*)?sr\.?\s*den\s*[\/\-. ]?\s*(hq|n|s|e|w|c)\b(?:[\s,\-]*(?:of|in)?\s*\b(ubl|sbc|mys|hubballi|hubli|bengaluru|bangalore|mysuru|mysore)\b)?/g; let m;
    while ((m = re.exec(l))) { const d = divsIn(' ' + (m[1] || m[3] || '') + ' ')[0], h1 = K.filter(k => k.endsWith('/' + m[2].toUpperCase()) && (!d || k.startsWith(d))); h1.forEach(k => { if (!o.includes(k)) o.push(k); }); }
    K.filter(k => !/Sr\.DEN/.test(k)).forEach(k => { if (l.includes(' ' + k.toLowerCase() + ' ')) o.push(k); });
    return o;
  }
  // Typing mistakes in the words that matter.
  const KEYW = 'performance performing utilisation availability shortfall progress division divisions machine machines exception exceptions comparison compare attention immediate presentation recommend recommendation reason reasons failure failures tamping summary review trend improved unusual immediately'.split(' ');
  function near(a, b) { if (Math.abs(a.length - b.length) > 1) return false; let i = 0; while (i < a.length && a[i] === b[i]) i++; let j = 0; while (j < a.length - i && j < b.length - i && a[a.length - 1 - j] === b[b.length - 1 - j]) j++; return Math.max(a.length, b.length) - i - j <= 1 || (a.length === b.length && a[i] === b[i + 1] && a[i + 1] === b[i] && a.length - i - j === 2); }
  function tidy(t) { return t.replace(/[A-Za-z]{6,}/g, w => { const l = w.toLowerCase(); if (knownWord(l, WORDS)) return w; return KEYW.find(k => near(l, k)) || w; }); }

  function entities(text) {
    const e = C.qaEntities(text), l = e.lower, M = machinesIn(text), Sd = srdensIn(text), D = divsIn(l), T = typesIn(text), sc = {}, groups = [];
    if (M.length > 1) M.forEach(m => groups.push({ label: m, sc: { names: [m] } })); else if (Sd.length > 1) Sd.forEach(k => groups.push({ label: k, sc: { srden: k } })); else if (D.length > 1) D.forEach(d => groups.push({ label: DIV[d], sc: { div: d } })); else if (T.length > 1) T.forEach(t => groups.push({ label: t, sc: { type: t } }));
    if (M.length === 1) sc.names = M; if (Sd.length === 1) { sc.srden = Sd[0]; if (/^(UBL|SBC|MYS)/.test(Sd[0])) sc.div = Sd[0].slice(0, 3); } else if (D.length === 1) sc.div = D[0]; if (T.length === 1 && !M.length) sc.type = T[0];
    if (/non.?tamping/.test(l)) { if (!/[^n].tamping.*(vs|and|versus).*non.?tamping/.test(l)) sc.cat = 'nontamping'; } else if (/\btamping\b/.test(l)) sc.cat = 'tamping';
    if (groups.length && M.length < 2) groups.forEach(g => { if (sc.type && !g.sc.type) g.sc.type = sc.type; if (sc.cat) g.sc.cat = sc.cat; if (sc.div && g.sc.type) g.sc.div = sc.div; });
    return { e, l, sc, groups, empty: !M.length && !Sd.length && !D.length && !T.length && !sc.cat };
  }
  const metricOf = l => /availab/.test(l) ? 'availability' : /utili[sz]/.test(l) ? 'utilisation' : /lost days|down ?days|days lost/.test(l) && !/fail/.test(l) ? 'downdays' : /fail|breakdown/.test(l) ? 'failures' : /exception|downtime/.test(l) ? 'exceptions' : 'progress';
  const purposeOf = l => /railway board|\bboard\b/.test(l) ? 'board' : /\bpce\b/.test(l) ? 'pce' : /ce ?\/? ?tmc|\btmc\b|\bce\b/.test(l) ? 'cetmc' : /exception|failure|breakdown/.test(l) ? 'exceptions' : /utili[sz]/.test(l) ? 'utilisation' : /month/.test(l) ? 'monthly' : /division/.test(l) ? 'division' : null;

  // -> plan, or null if the fixed rules do not recognise an analytical question.
  function read(text) {
    const q = entities(text), l = q.l, words = l.trim().split(/\s+/).length;
    const p = { fn: null, sc: q.sc, groups: q.groups, metric: metricOf(l), by: /sr\.? ?den/.test(l) && !q.sc.srden ? 'srden' : /\b(types?)\b/.test(l) ? 'type' : /division|divisional/.test(l) && !q.sc.div ? 'division' : 'none', order: q.e.best && !q.e.worst ? 'best' : 'worst', top: q.e.topN || wordNumber(l), show: /\btable\b|tabular/.test(l) ? 'table' : /\b(chart|graph|plot)\b/.test(l) ? 'chart' : 'auto', period: /this month|current month/.test(l) ? 'thismonth' : /last month|previous month/.test(l) ? 'lastmonth' : 'none', detail: /detail|full|complete|in depth/.test(l) ? 'detailed' : /short|brief|concise|quick/.test(l) ? 'brief' : 'none', purpose: purposeOf(l), empty: q.empty };
    const deck = /presentation|power ?point|\bppts?\b|\bslides?\b|\bdeck\b/.test(l), is = (fn, x) => Object.assign(p, { fn }, x || {});
    if (last && last.plan) { const f = follow(l, q, p, words, text); if (f) return f; }
    if (/\b(prepare|make|create|generate|build|give|need|want)\b.*\breview\b|\breview (for|of|report|note)\b|\breview meeting\b/.test(l) && !/action point|review date/.test(l) || (deck && (p.purpose || !q.empty) && words > 3)) return is('review', { purpose: p.purpose || (q.sc.div || q.sc.srden ? 'division' : 'cetmc') });
    if (deck) return null;
    if (/this (chart|graph|table|figure|tab|page)|these figures/.test(l)) return is('explain');
    p.improve = /improv|increas|better|boost|raise|speed up|what (should|can|could|must) (we|be|i|it)\b/.test(l); p.ioh = /\b(ioh|poh|overhaul)\b/.test(l); p.why = /\bwhy\b|reason/.test(l); const win = windowOf(l), other = /exception|overdue|\bioh\b|\bpoh\b|contract|expir|tender|indent|fail|breakdown|not working|shift|cost|siding|camping|where is|draft|message|review/;
    // A machine or an area with a period of days, or a machine with a wish to improve: from the day-by-day entries.
    if (q.sc.names && !q.groups.length && !/where|\bcost\b/.test(l) && (p.ioh || ['availability', 'utilisation', 'downdays', 'failures'].includes(p.metric))) return is('machine', { win });
    if (q.sc.names && !q.groups.length && !other.test(l) && (win || p.improve)) return is('recent', { win: win || windowOf('last 30 days') });
    if (win && !win.month && !q.groups.length && !other.test(l) && !['availability', 'utilisation'].includes(p.metric) && (q.sc.div || q.sc.srden || q.sc.type || q.sc.cat || /perform|progress|output|work|tamp|how|achiev|best|worst|lowest|highest|improv|give|gave/.test(l))) return is('recent', { win });
    if (/(executive|management|overall) (summary|position|performance|status|view)|key (points|findings)|main findings|highlights|how are we doing|where do we stand|overall picture/.test(l)) return is('summary');
    if (/(immediate|urgent|needs?|needing|requir\w*|first|priorit\w*|critical).{0,30}(attention|action|focus|priority)|\battention\b|at risk|most critical|critical machines|problem machines|worry|serious/.test(l)) return is('attention');
    if (/anomal|unusual|abnormal|outlier|sudden|irregular|strange|odd one/.test(l)) return is('anomalies');
    if (/(recurr\w*|repeat\w*|frequent\w*|again and again|pattern|chronic|persistent).{0,40}(fail|breakdown|problem|defect|trouble)|(fail\w*|breakdowns?).{0,30}(pattern|recurr|repeat|trend|analysis|compare)|most failures|failing (the )?most/.test(l)) return is('failures');
    if (/recommend|suggest|what (should|can|could|must) (we|be|i) |how (can|to|could|should|do) .{0,40}(improv|increas|reduc|better|overcome)|way forward|corrective|action plan for improv|steps to/.test(l) && !/53|action point/.test(l)) return is('recommend');
    if (q.sc.names && /why|review|analy|perform|tell me|about|everything|full|profile|summary|explain|how is|how was|doing/.test(l)) return is('machine');
    if (/(improv|declin|drop|fell|fall|better|worse|increas|decreas|chang|compar|vs|versus).{0,45}(last month|previous month|month)|month.{0,4}(on|over|by|wise|to).{0,4}(month|trend|progress)?|monthly (trend|progress|output)|month.?wise|\btrends?\b/.test(l) && !/reason|ioh|poh|review/.test(l)) return is('trend', { by: p.by === 'division' || (/which|division/.test(l) && /division/.test(l)) ? 'division' : 'none' });
    if (/(major|main|top|biggest|largest|chief|key|important|principal)?.{0,12}(reasons?|causes?).{0,30}(shortfall|lost|loss|delay|non.?working|less)|shortfall reasons|lost days (by|reason)/.test(l)) return is('reasons');
    if (/block not (planned|given)|machine shifting|bad weather|staff account/.test(l) && /day|lost|reason|which|highest/.test(l) && !win) return is('reasons');
    if (/root cause|\bwhy\b|cause of|explain\b.*\b(shortfall|progress|target|perform\w*|behind|low|poor|chart|graph|this|it|trend|change|drop|fall|days|utili\w*|availab\w*|ubl|sbc|mys|hubballi|bengaluru|mysuru)\b|variance|contribut|responsible for|(reasons?|causes?) (behind|for|of) .{0,25}(low|poor|less|fall|drop|behind|decline|lag|under)|what is wrong|going wrong/.test(l) && !/ioh|poh|contract|indent|cost/.test(l)) return is(p.metric === 'failures' ? 'failures' : ['availability', 'utilisation', 'downdays'].includes(p.metric) ? 'reasons' : 'rootcause');
    if (q.e.yoy && !/ioh|poh|fail|cost/.test(l)) return is('yoy');
    if (q.groups.length > 1 || (/\b(compare|comparison|compared|versus|vs)\b/.test(l) || /(all|three|each|every) (the )?(three )?(divisions|sr\.? ?dens?)/.test(l)) && ['division', 'srden'].includes(p.by) && !/exception|ioh|poh|contract|rest house|siding|cost|double/.test(l)) return is('compare');
    if (['division', 'srden'].includes(p.by) && /\bby (division|sr)|(division|sr\.? ?den).?wise|each (division|sr)|all divisions/.test(l) && /progress|perform|utili[sz]|availab|lost days|fail/.test(l) && !/ioh|poh|cost|contract|indent|shift/.test(l)) return is('rank', { order: 'best', top: null });
    if ((q.e.worst || q.e.best || p.top) && /machine|type|division|sr\.? ?den|perform|utili[sz]|availab|fail/.test(l) && !/ioh|poh|cost|contract|indent|shift|overdue|exception|days?\b/.test(l)) return is('rank', { by: p.by === 'none' ? 'machine' : p.by });
    return null;
  }
  const NUM = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };
  function wordNumber(l) { const m = l.match(/\b(one|two|three|four|five|six|seven|eight|nine|ten)\b (?:\w+[- ]){0,2}(machines?|types?|worst|best|lowest|highest|poorest)/); return m && !/three divisions/.test(l) ? NUM[m[1]] : null; }
  // A short question that changes one thing of the last one: "what about Mysuru", "only tamping", "as a table", "why".
  function follow(l, q, p, words, text) {
    const o = last.plan, keep = x => Object.assign({}, o, { sc: Object.assign({}, o.sc), top: o.top, groups: o.groups }, x), t = l.trim().replace(/[?.!]+$/, ''), F1 = /^(and|also|now|what about|how about|only|just|same|for|in|show|then|but|ok|okay)\b/.test(t);
    { const w = windowOf(l), up = /improv|increas|better|boost|raise/.test(l), m = !q.sc.names && (o.sc.names || []).length === 1 && /\b(it|its|it's|this machine|this)\b|^\s*(and|how|what about|in|for|last|past|this)\b/.test(l); if (q.empty && !/compar|which|division|type|machines\b|reason|why|review|exception|fail|contract|indent|tender|\bioh\b|\bpoh\b|shift/.test(l) && !strange(text).length && ((w && (m || (words < 7 && o.fn === 'recent'))) || (up && m))) return Object.assign(p, { fn: 'recent', sc: Object.assign({}, o.sc), groups: [], win: w || o.win || windowOf('last 30 days'), improve: up }); }
    if (words > 9) return null;
    if (/^(why|why so|why is (that|this|it).*|reasons?|the reason|explain|explain (this|that|it)|what is the reason|how come)$/.test(t)) return Object.assign(p, { fn: 'explain', empty: true });
    if (/^(make it|in) (more )?(detail|detailed|short|brief)/.test(t) && o.fn === 'review') return keep({ detail: /detail/.test(t) ? 'detailed' : 'brief' });
    if (/^(show |give |display )?(it |this |that |them )?(as |in )?(a |an )?(table|tabular form|chart|graph|bar chart)$/.test(t) && o.fn !== 'review') return keep({ show: /table|tabular/.test(t) ? 'table' : 'chart' });
    if (/^(and )?(the )?(best|top|highest)( ones?| \d+)?$/.test(t) && o.fn === 'rank') return keep({ order: 'best', top: p.top || o.top }); if (/^(and )?(the )?(worst|lowest)( ones?| \d+)?$/.test(t) && o.fn === 'rank') return keep({ order: 'worst', top: p.top || o.top });
    if (/^(show |give )?(more|all|the rest)$/.test(t)) return keep({ top: 25 });
    if (!q.empty && !q.groups.length && (F1 || words <= 3) && !/progress|exception|ioh|poh|indent|contract|tender|siding|rest house|depot|coach|cost|shift|where|presentation|draft|message|reason|fail|summary|trend|compare/.test(l)) {
      if (q.sc.names) return Object.assign(p, { fn: 'machine' });
      const sc = Object.assign({}, o.sc, q.sc); if (q.sc.div && !q.sc.srden) delete sc.srden; delete sc.names; return keep({ sc, groups: [], fn: o.fn === 'compare' && (q.sc.div || q.sc.srden) ? 'summary' : o.fn === 'machine' ? 'summary' : o.fn, by: q.sc.div && o.by === 'division' ? 'none' : o.by });
    }
    if (F1 && q.empty && /utili[sz]|availab|lost days|fail/.test(l) && ['rank', 'compare'].includes(o.fn) && words <= 5) return keep({ fn: 'rank', metric: p.metric, by: o.fn === 'compare' ? 'division' : o.by });
    return null;
  }

  // ------------------------------------------------------------ masking, then the server
  // Every name, code and figure becomes a token; every word outside the ordinary word list becomes [X].
  function mask(text) {
    const ref = {}, back = { D: 0, S: 0, T: 0, M: 0, P: 0 }, tok = (k, v) => { const f = Object.keys(ref).find(t => ref[t].k === k && ref[t].v === v); if (f) return ` ${f} `; if (back[k] > 5) return ' [X] '; const t = `[${k}${++back[k]}]`; ref[t] = { k, v }; return ` ${t} `; };
    let t = ' ' + text.replace(/[\[\]{}<>]/g, ' ') + ' ';
    t = t.replace(/(?:\b(?:ubl|sbc|mys|hubballi|hubli|bengaluru|bangalore|mysuru|mysore)\b[\s,\-]*)?\bsr\.?\s*den\s*[\/\-. ]?\s*(?:hq|n|s|e|w|c)\b/gi, m => { const k = srdensIn(m); return k.length === 1 ? tok('S', k[0]) : ' [X] '; });
    t = t.replace(/\b[A-Za-z]{1,6}[\s\-\/]*\d{2,6}\b/g, m => { const k = machinesIn(m); return k.length === 1 ? tok('M', k[0]) : m; });
    C.divWords.forEach(([d, re]) => { t = t.replace(new RegExp(re.source, 'gi'), () => tok('D', d)); });
    C.types().concat(Object.keys(C.typeAlias)).sort((a, b) => b.length - a.length).forEach(y => { const v = y in C.typeAlias ? C.typeAlias[y] : y; if (v) t = t.replace(new RegExp('\\b' + y + 's?\\b(?!\\])', 'gi'), () => tok('T', v)); });
    t = t.replace(/\b20\d\d(?:\s*[-\/]\s*\d{2,4})?\b/g, ' [Y] ').replace(/ce\s*\/\s*tmc/gi, ' ce tmc ').replace(/ioh\s*\/\s*poh/gi, ' ioh poh ').replace(/[\/\-–—&+=%*#@_|~^:;"()]/g, ' ').replace(/\b\d[\d.,]{2,}\b|\b\d*[A-Za-z]+\d+\w*\b(?!\])|\b\d+[A-Za-z]+\b/g, m => ' [N] ');
    const st = (C.pack() || {}).stations || {};
    const out = t.split(/\s+/).filter(Boolean).map(w => {
      if (TOKEN.test(w.replace(/[.,?!]+$/, ''))) return w.replace(/[.,?!]+$/, '');
      const e = (w.match(/[?!.,]+$/) || [''])[0].slice(0, 1), c = w.replace(/[?!.,]+$/, ''), lc = c.toLowerCase().replace(/’/g, "'");
      if (/^\d{1,2}$/.test(c)) return c + e; if (/^[A-Z]{2,5}$/.test(c) && st[c] && !knownWord(lc, WORDS)) return tok('P', c).trim();
      return /^[a-z']+$/.test(lc) && knownWord(lc, WORDS) ? lc + e : '[X]';
    }).join(' ');
    return { text: out.slice(0, 320), ref };
  }
  function plain(o) { return o ? { fn: PLAN.fn.includes(o.fn) ? o.fn : 'unclear', metric: o.metric, by: o.by, order: o.order, period: o.period } : null; }
  // Words of the question that are neither known words nor anything in SAMARTH.
  function strange(text) { return text.split(/\s+/).filter(w => /^[A-Za-z][A-Za-z']{3,}[?!.,]*$/.test(w) && mask(w).text.startsWith('[X]')).map(w => w.replace(/[?!.,]+$/, '')); }
  // Server plan with tokens -> plan with the real scope, resolved here.
  function resolve(a, ref, q) {
    const sc = {}, groups = [], got = a.scope.map(t => ref[t]).filter(Boolean), of = k => got.filter(g => g.k === k).map(g => g.v), D = of('D'), Sd = of('S'), T = of('T'), M = of('M');
    if (M.length > 1) M.forEach(m => groups.push({ label: m, sc: { names: [m] } })); else if (Sd.length > 1) Sd.forEach(k => groups.push({ label: k, sc: { srden: k } })); else if (D.length > 1) D.forEach(d => groups.push({ label: DIV[d], sc: { div: d } })); else if (T.length > 1) T.forEach(t => groups.push({ label: t, sc: { type: t } }));
    if (M.length === 1) sc.names = M; if (Sd.length === 1) { sc.srden = Sd[0]; if (/^(UBL|SBC|MYS)/.test(Sd[0])) sc.div = Sd[0].slice(0, 3); } else if (D.length === 1) sc.div = D[0]; if (T.length === 1) sc.type = T[0]; if (a.cat !== 'all') sc.cat = a.cat;
    const p = { fn: a.fn, metric: a.metric === 'all' ? 'progress' : a.metric, by: a.by, order: a.order === 'none' ? 'worst' : a.order, top: a.top, show: a.show, period: a.period, purpose: a.purpose === 'none' ? null : a.purpose, detail: a.detail, topic: a.topic, sc, groups, empty: !got.length, ai: true };
    if (a.follow && last && last.plan && !got.length) p.sc = Object.assign({}, last.plan.sc, sc);
    if (p.fn === 'trend' && p.period === 'lastyear') p.fn = 'yoy'; if (p.fn === 'machine' && !sc.names) p.fn = 'attention'; if (p.fn === 'compare' && p.by === 'machine' && !groups.length) p.fn = 'rank';
    return p;
  }
  async function server(body) {
    if (typeof sb === 'undefined' || typeof SUPABASE_URL === 'undefined') return { code: 'off' };
    const s = await sb.auth.getSession(), t = s && s.data && s.data.session && s.data.session.access_token; if (!t) return { code: 'signin' };
    const c = new AbortController(), w = setTimeout(() => c.abort(), 11000);
    try { const r = await fetch(SUPABASE_URL + '/functions/v1/assistant-ai', { method: 'POST', signal: c.signal, headers: { Authorization: 'Bearer ' + t, 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); const d = await r.json(); return d && typeof d.code === 'string' ? d : { code: 'unavailable' }; }
    catch (e) { return { code: 'unavailable' }; } finally { clearTimeout(w); }
  }
  // Second reader, for questions the fixed rules do not recognise. `other` goes on with the existing Assistant.
  async function ask(text, other) {
    if (!SET.gemini || Date.now() < quietUntil) return other();
    const m = mask(text); if (whyNotSafe(m.text, WORDS)) return other();
    const before = last && last.plan ? plain(last.plan) : null, key = m.text + JSON.stringify(before); let a = seen.get(key);
    if (!a) {
      const w = thinking = dots('Understanding the question'), me = ++job; mark();
      const r = await server({ q: m.text, before }); if (me !== job) return; w.remove(); thinking = null; setTimeout(mark, 0);
      if (r.code !== 'ok') { if (r.code !== 'blocked') quietUntil = Date.now() + (r.code === 'off' || r.which === 'all_day' || r.which === 'user_day' ? 3600000 : 60000); return other(); }
      a = cleanPlan(r.plan); if (!a) return other(); seen.set(key, a); if (seen.size > 60) seen.delete(seen.keys().next().value);
    }
    if (a.fn === 'unclear') return other();
    const p = resolve(a, m.ref);
    { const l = ' ' + text.toLowerCase() + ' ', w = windowOf(l); if (w && !p.groups.length && ['machine', 'rank', 'summary', 'recommend', 'trend', 'compare'].includes(p.fn) && (p.sc.names || !w.month)) { p.fn = 'recent'; p.win = w; p.improve = /improv|increas|better|boost|raise/.test(l); } }
    if (p.fn === 'topic') return C.topic(p.topic, text) || other();
    if (!run(p)) other();
  }

  // ------------------------------------------------------------ run and show
  function run(p) {
    p = Object.assign({ sc: {}, groups: [], metric: 'progress', by: 'none', order: 'worst', show: 'auto', period: 'none' }, p);
    if (p.fn === 'review') return review(p);
    let r = null; try { r = F[p.fn] ? F[p.fn](p) : null; } catch (e) { if (window.console) console.warn('assistant analysis', e); }
    if (!r) return false; held = null;
    if (p.strange) p.strange = p.strange.filter(w => !(p.sc.names || []).some(q => q.toUpperCase().includes(w.toUpperCase())));
    if (p.strange && p.strange.length && !r.none) r.notes = [gap(`Not recognised in the question: ${p.strange.join(', ')}. The answer is for ${label(p.sc) || 'SWR'}.`)].concat(r.notes || []);
    show(r, p); if (!r.none) last = { plan: p, out: r };
    return true;
  }
  const cell = (c, i, num) => c && c.f ? `<td><button type="button" class="sai-m wr" data-r="1">${h(c.text)}</button></td>` : c && c.m ? `<td><button type="button" class="sai-m" data-m="${h(c.m)}">${h(c.m)}</button></td>` : `<td${num && num.includes(i) ? ' class="n"' : ''}>${h(c)}</td>`;
  // ---- results pane: the chat keeps a short reply and a card, the full result opens beside it
  const el = id => document.getElementById(id);
  // ---- working, then writing. The steps name the parts of SAMARTH the answer comes from. The device setting for
  // less motion takes away the movement (in the style sheet), not the steps. SAMARTH_AI.quick = true: all at once.
  const quick = () => !!SET.quick, calm = () => quick() || matchMedia('(prefers-reduced-motion: reduce)').matches, wait = ms => new Promise(r => setTimeout(r, ms));
  let job = 0, queue = [], writing = 0, thinking = null, freshT = 0;
  const busy = () => !!(thinking || writing || queue.length);
  function mark() { const b = busy(), s = el('samSend'), down = atEnd(); el('samChips').classList.toggle('sai-later', b); C.elMsgs.setAttribute('aria-busy', b); if (s.classList.contains('stop') !== b) { s.classList.toggle('stop', b); s.dataset.t = s.dataset.t || s.innerHTML; s.innerHTML = b ? '<svg viewBox="0 0 16 16" width="14" height="14"><rect x="3" y="3" width="10" height="10" rx="1.5" fill="currentColor"/></svg>' : s.dataset.t; s.setAttribute('aria-label', b ? 'Stop' : 'Send'); s.title = b ? 'Stop' : ''; } if (down) C.scroll(); }
  const atEnd = () => { const m = C.elMsgs; return m.scrollHeight - m.scrollTop - m.clientHeight < 90; };
  function dots(text) { const w = document.createElement('div'); w.className = 'sai-th'; w.setAttribute('role', 'status'); w.innerHTML = `<i class="sai-orb"><b></b><b></b><b></b></i><span class="sai-st">${h(text)}</span>`; C.elMsgs.appendChild(w); C.scroll(); return w; }
  function step(w, text) { const s = w.querySelector('.sai-st'), q = s.cloneNode(); q.textContent = text; s.replaceWith(q); }
  // Where the answer to this question comes from.
  const FROM = { recent: ['daily', 'plan'], machine: ['progress', 'shortfall', 'history'], compare: ['progress', 'shortfall', 'exceptions'], reasons: ['shortfall'], rootcause: ['progress', 'shortfall'], trend: ['progress'], yoy: ['progress'], failures: ['history'], anomalies: ['progress', 'shortfall'], attention: ['exceptions', 'fleet', 'progress'], summary: ['progress', 'shortfall', 'exceptions'], recommend: ['progress', 'shortfall', 'fleet'], review: ['progress', 'shortfall', 'exceptions'] };
  function sources(text) {
    { const l = ' ' + tidy(text).toLowerCase() + ' ', T = !/draft|message|presentation|slides?\b/.test(l) && !TABW.some(q => q[1].test(l)) && TABLES.find(t => t.re.test(l) && !(t.not && t.not.test(l))) || (prevQ && /^ (and|also|what about|how about|same|only|now) /.test(l) && TABLES.find(t => t.re.test(prevQ.toLowerCase()))); if (T && can(T.tab)) return { pane: true, list: [C.tabName(T.tab)] }; }
    let p = null; try { p = read(tidy(text)); } catch (e) { p = null; }
    let k = p && p.fn === 'rank' ? [{ availability: 'shortfall', utilisation: 'shortfall', downdays: 'shortfall', failures: 'history', exceptions: 'exceptions', overhaul: 'fleet', unitcost: 'unitcost' }[p.metric] || 'progress'] : p ? FROM[p.fn] || [] : [C.tabOf(text)].filter(Boolean);
    return { pane: !!p, list: k.filter(q => can({ daily: 'progress', plan: 'progress' }[q] || q)).map(q => q === 'daily' ? 'Daily entries' : q === 'plan' ? 'Block plan' : C.tabName(q)) };
  }
  async function think(go, text) {
    flush(); if (!ready() || quick()) return go();
    let it = null; try { it = guard(text || '') ? null : peek(tidy(text || '')); } catch (e) { it = null; }
    const me = ++job, w = thinking = dots('Reading the question'), refuse = guard(text || ''), s = refuse ? { list: [] } : it ? { pane: true, list: it.map(q => C.tabName(q)) } : sources(text || ''), on = () => me === job && w.isConnected; mark();
    if (s.pane) el('saiSide').classList.add('load');
    await wait(refuse ? 650 : 620); if (!on()) return;
    for (const q of s.list) { step(w, `Checking ${q}`); await wait(s.list.length > 2 ? 430 : 560); if (!on()) return; }
    if (!refuse) { step(w, s.pane ? 'Preparing the answer' : 'Finding the answer'); await wait(480); if (!on()) return; }
    if (s.list.length) { w.className = 'sai-dn'; w.innerHTML = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M3.5 8.5l3 3 6-7"/></svg><span>${h('Checked ' + s.list.join(', ').replace(/, ([^,]*)$/, ' and $1'))}</span>`; } else w.remove();
    thinking = null; go(); el('saiSide').classList.remove('load'); setTimeout(mark, 0);
  }
  // Words of a reply; the observer below puts every new block of the chat in turn.
  function type(node, text) {
    if (!ready() || quick()) return;
    node.textContent = ''; (String(text).match(/\S+\s*|^\s+/g) || []).forEach(q => { const s = document.createElement('span'); s.className = 'sai-w h'; s.textContent = q; node.append(s); });
  }
  function next() {
    clearTimeout(writing); writing = 0; const b = queue.shift(); if (!b) return mark(); if (!b.isConnected) return next();
    const W = [...b.querySelectorAll('.sai-w.h')], bar = b.querySelector('.sam-actions'), stay = atEnd(); b.classList.remove('sai-later');
    if (!W.length) { b.classList.add('sai-in'); if (stay) C.scroll(); writing = setTimeout(next, 130); return; }
    if (bar) bar.classList.add('sai-later'); const pace = Math.max(22, Math.min(58, 3200 / W.length)); let i = 0;
    const tick = () => {
      const down = atEnd(); if (i) W[i - 1].classList.remove('cur');
      if (i >= W.length) { if (bar) { bar.classList.remove('sai-later'); bar.classList.add('sai-in'); } if (down) C.scroll(); writing = setTimeout(next, 120); return; }
      const s = W[i++]; s.classList.remove('h'); s.classList.add('cur'); if (down) C.scroll();
      writing = setTimeout(tick, pace + (/[.:?!]\s*$/.test(s.textContent) || /\n/.test(s.textContent) ? 150 : /[,;]\s*$/.test(s.textContent) ? 50 : 0));
    };
    writing = setTimeout(tick, 60);
  }
  function flush() { clearTimeout(writing); writing = 0; queue = []; if (!C) return; C.elMsgs.querySelectorAll('.sai-later').forEach(q => q.classList.remove('sai-later')); C.elMsgs.querySelectorAll('.sai-w').forEach(q => q.classList.remove('h', 'cur')); mark(); }
  function stop() { if (thinking) { job++; thinking.remove(); thinking = null; el('saiSide').classList.remove('load'); C.botSay('Stopped.'); flush(); } else flush(); C.scroll(); }
  function watch() {
    new MutationObserver(L => { if (quick()) return; let any = false; L.forEach(m => m.addedNodes.forEach(q => { if (q.nodeType !== 1 || q.matches('.sam-msg.user,.sai-th,.sai-dn')) return; q.classList.add('sai-later'); queue.push(q); any = true; })); if (any) { mark(); if (!writing) next(); } }).observe(C.elMsgs, { childList: true });
    el('samSend').addEventListener('click', e => { if (busy()) { e.stopImmediatePropagation(); stop(); } }, true);
  }
  let now = null;
  function open(it, byHand) {
    if (!el('saiB')) return; if (now) now.y = el('saiB').scrollTop;
    now = it; el('saiT').textContent = it.title; el('saiA').replaceChildren(...it.acts); el('saiB').replaceChildren(it.node);
    document.querySelectorAll('.sai-card').forEach(q => q.classList.toggle('on', q === it.card));
    if (byHand) el('samPanel').classList.add('show');
    paint(); el('saiB').scrollTop = it.y || 0;
  }
  function paint() { const g = now && now.chart && now.node.querySelector('.sai-g'), w = g ? g.clientWidth : 0; if (w && w !== now.w) { now.w = w; draw(g, now.chart); } }
  function put(it, quiet) {
    it.acts = it.acts || [];
    if (!quiet) {
      const c = it.card = document.createElement('button'); c.type = 'button'; c.className = 'sai-card';
      c.innerHTML = `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">${{ chart: '<path d="M4 16V9M10 16V4M16 16v-5"/>', slides: '<path d="M3 4h14v9H3zM10 13v3M7 16h6"/>', message: '<path d="M3 4h14v9H8l-4 3v-3H3z"/>' }[it.kind] || '<path d="M3 4h14v12H3zM3 8h14M8 8v8"/>'}</svg><span>${h(it.title)}</span>`;
      c.addEventListener('click', () => open(it, true)); C.elMsgs.appendChild(c);
    }
    open(it); C.scroll();
    if (!calm()) { const b = el('saiSide'); b.classList.remove('fresh', 'load'); void b.offsetWidth; b.classList.add('fresh'); clearTimeout(freshT); freshT = setTimeout(() => b.classList.remove('fresh'), 2600); }
  }
  // A block the existing Assistant has written in the chat (long answer, message draft, slide list) goes to the pane.
  function toPane(node, title, kind) { if (!ready() || !el('saiB')) return; node.remove(); const q = [...C.elMsgs.querySelectorAll('.sam-msg.user')].pop(); const tb = q && C.tabOf(q.textContent); put({ node, title: title || (tb ? C.tabName(tb) : q ? q.textContent.replace(/^./, z => z.toUpperCase()) : 'Result'), kind }); }

  function show(r, p, quiet) {
    if (r.none || !(r.table || r.chart || (r.kpis || []).length || (r.notes || []).length > 1)) { C.botSay([r.lead].concat((r.notes || []).map(q => q.t)).filter(Boolean).join('\n') || r.title); return chips(r); }
    const b = document.createElement('div'); b.className = 'sai';
    b.innerHTML = `${r.lead ? `<div class="sai-l">${h(r.lead)}</div>` : ''}` +
      (r.kpis && r.kpis.length ? `<div class="sai-k">${r.kpis.map(k => `<div><span>${h(k[0])}</span><b>${h(k[1])}</b><i>${h(k[2] || '')}</i></div>`).join('')}</div>` : '') +
      (r.chart ? `${r.chart.name ? `<div class="sai-c">${h(r.chart.name)}</div>` : ''}<div class="sai-g"></div>` : '') +
      (r.table ? `<div class="sai-t"><table><thead><tr>${r.table.head.map((q, i) => `<th${(r.table.num || []).includes(i) ? ' class="n"' : ''}>${h(q)}</th>`).join('')}</tr></thead><tbody>${r.table.rows.map(q => `<tr>${q.map((c, i) => cell(c, i, r.table.num)).join('')}</tr>`).join('')}</tbody></table></div>${r.more > 0 ? `<div class="sai-l">and ${r.more} more</div>` : ''}` : '') +
      (r.notes && r.notes.length ? `<dl class="sai-n">${r.notes.map(q => `<div class="${q.k === 'Suggestion' ? 'su' : q.k === 'Inference' ? 'in' : q.k === 'Not enough data' ? 'ga' : ''}"><dt>${q.k}</dt><dd>${h(q.t)}</dd></div>`).join('')}</dl>` : '') +
      '';
    const acts = [], act = (t, f) => { const q = document.createElement('button'); q.type = 'button'; q.textContent = t; q.addEventListener('click', f); acts.push(q); };
    if (r.drawer) act('Machine details', () => openMachineDetailDrawer(r.drawer));
    (r.tabs || []).filter((t, i, a) => can(t) && a.indexOf(t) === i).slice(0, 2).forEach(t => { const o = C.openTab(t); act(o.label, o.fn); });
    if (r.table) act('CSV', e => saveBlob('samarth-answer.csv', new Blob([tableToCsv(r.table.head, r.table.rows.map(q => q.map(c => c && (c.m || c.text) || c)))], { type: 'text/csv' })).then(z => { if (!z.ok) flashNear(e.target, 'download unavailable here'); }));
    if ((r.lines || []).length) act('Copy', e => { const t = [r.title, r.lead].filter(Boolean).concat((r.lines || []).map(q => '• ' + q)).join('\n'), q = e.currentTarget, ok = () => { q.textContent = 'Copied'; setTimeout(() => { q.textContent = 'Copy'; }, 1500); }; if (navigator.clipboard) navigator.clipboard.writeText(t).then(ok, () => flashNear(q, 'copy unavailable here')); });
    if (r.table) { const F1 = [].concat(...r.table.rows).filter(c => c && c.f); b.querySelectorAll('[data-r]').forEach((q, i) => q.addEventListener('click', () => F1[i].f())); }
    b.querySelectorAll('.sai-m[data-m]').forEach(q => q.addEventListener('click', () => { const m = findMachineByName(q.dataset.m); if (m && can('progress')) openMachineDetailDrawer(m); else run({ fn: 'machine', sc: { names: [m || q.dataset.m] } }); }));
    if (!quiet) C.botSay(reply(r, p));
    put({ node: b, title: r.title, acts, chart: r.chart, kind: r.chart ? 'chart' : '' }, quiet);
    const lk = quiet ? [] : r.links || (r.tabs || []).filter((t, i, a) => can(t) && a.indexOf(t) === i).slice(0, 2).map(t => { const q = C.openTab(t); return [q.label, q.fn]; });
    if (lk.length) { const w = document.createElement('div'); w.className = 'sam-actions sai-ln'; lk.forEach(([t, f]) => { const q = document.createElement('button'); q.type = 'button'; q.textContent = t; q.addEventListener('click', f); w.appendChild(q); }); C.elMsgs.appendChild(w); C.scroll(); }
    if (!quiet) chips(r);
  }
  function chips(r) { C.clearChips(); if (r.ask && r.ask.length) C.showChips(r.ask.map(q => q[0]), t => { const q = r.ask.find(z => z[0] === t); if (q) run(q[1]); }); C.scroll(); }
  // The reply in the chat: the main point in one to three sentences.
  function reply(r, p) {
    const N = (r.notes || []).filter(q => q.k !== 'Suggestion' && !/^(Order:|Complete months|Period of)/.test(q.t)).map(q => q.t), o = [], end = t => /[.?!]$/.test(t) ? t : t + '.';
    if (N[0] && /^Not recognised/.test(N[0])) o.push(N.shift());
    if (r.say && r.say.length) return o.concat(r.say.filter(Boolean)).join('\n');
    if (r.lead && !(N.length && /^(\w{3} – \d|Behind the last|Period of)/.test(r.lead))) o.push(r.lead);
    if (p.fn === 'attention' && r.table) o.push(...r.table.rows.slice(0, 3).map((q, i) => `${i + 1}. ${q[0].m || q[0]}: ${q[2]}`));
    else if (p.fn === 'rank' && r.chart && r.chart.labels) o.push(r.chart.labels.slice(0, 5).map((q, i) => `${q} ${n(r.chart.data[i], 1)}${r.chart.unit === '%' ? '%' : r.chart.unit ? ' ' + r.chart.unit : ''}`).join(', '));
    else if (p.fn === 'anomalies' && r.table) o.push('First: ' + r.table.rows.slice(0, 3).map(q => `${q[0].m || q[0]} (${q.slice(1).join(', ')})`).join('; '));
    else o.push(...N.slice(0, r.lead && r.lead.length > 60 ? 1 : 2));
    return o.map(end).join('\n') || r.title;
  }
  const divTone = l => { const d = DIVS.find(k => DIV[k] === l); return d ? ((DATA.infraMap || {}).divColor || {})[d] || { UBL: '#0284C7', SBC: '#DB2777', MYS: '#059669' }[d] : undefined; };
  function draw(el, c) {
    try {
      if (c.type === 'bar') { el.style.height = Math.max(110, 30 * c.labels.length + 16) + 'px'; svgBar(el, { labels: c.labels, series: [{ name: c.name, data: c.data.map(v => Math.round(v * 10) / 10) }], horizontal: true, minHeight: 100, valueFmt: v => n(v, 1) + (c.unit === '%' ? '%' : ''), showValues: true }); }
      else if (c.type === 'days') { el.style.height = '210px'; svgBar(el, { labels: c.labels.map((q, i) => c.labels.length <= 16 || i % Math.ceil(c.labels.length / 12) === 0 ? q : ''), series: [{ name: c.name, data: c.data.map(v => Math.round(v * 1000) / 1000) }], minHeight: 190, showValues: c.labels.length <= 16, valueFmt: v => n(v, 2) }); }
      else if (c.type === 'line') { el.style.height = '210px'; svgLine(el, { labels: c.labels, series: c.series.map(s => ({ label: s.name, color: divTone(s.name), data: s.data.map(v => Math.round(v * 10) / 10) })) }); }
      else if (c.type === 'month') { el.style.height = '220px'; svgMonthTarget(el, c.o); }
      else if (c.type === 'pct') { svgBar(el, { labels: [], series: [] }); el.innerHTML = `<div class="sai-p">${c.rows.map(r => { const m = Math.max(...c.rows.map(q => Math.abs(q.pctChange))) || 1, w = 50 * Math.abs(r.pctChange) / m; return `<div><span>${h(r.type)}</span><i><u style="${r.pctChange < 0 ? `right:50%` : `left:50%`};width:${w}%" class="${r.pctChange < 0 ? 'd' : ''}"></u></i><b>${sg(r.pctChange)}</b></div>`; }).join('')}</div>`; }
    } catch (e) { el.remove(); if (window.console) console.warn('assistant chart', e); }
  }

  // Admins: "AI usage"
  async function usage() {
    const r = await server({ action: 'usage' });
    if (r.code !== 'ok') return r.code === 'notallowed' ? decline(guard('api')) : C.botSay('The usage record cannot be read now.');
    const d = r.days || []; show({ title: 'Use of Gemini, last 14 days', lead: `${r.on ? 'Switched on' : 'Switched off'}. Model ${r.model}. Limits a day: ${r.limits.user} for each login, ${r.limits.all} for all.`, table: { head: ['Day', 'Requests', 'From saved', 'Kept inside', 'Not answered', 'Logins', 'Tokens in', 'Tokens out'], rows: d.map(q => [q.day, q.requests, q.from_saved, q.blocked, q.not_answered, q.users, n(q.tokens_in, 0), n(q.tokens_out, 0)]), num: [1, 2, 3, 4, 5, 6, 7] }, notes: d.length ? [] : [rec('No request yet.')], tabs: [] }, {});
  }

  function ready() { C = C || window.SAM_CORE || null; return SET.on && !!C && typeof DATA !== 'undefined' && !!DATA; }
  // First look at the tab: the position of the day, before anything is asked.
  let watched = false;
  function start() {
    if (!ready() || !el('saiSide')) return; if (!watched) { watched = true; watch(); } el('samPanel').classList.add('two');
    let r = null; try { r = F.summary({ sc: {}, groups: [] }); } catch (e) { r = null; }
    if (r && !r.none) show(r, { fn: 'summary' }, true); else { now = null; el('saiT').textContent = 'Results'; el('saiA').replaceChildren(); el('saiB').innerHTML = '<div class="sai-e">The answer to your question opens here.</div>'; }
  }
  if (el('saiBack')) el('saiBack').addEventListener('click', () => el('samPanel').classList.remove('show'));
  let rz = 0; addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(paint, 150); });

  const USAGE = /^(?=.*\b(gemini|tokens?|ai (usage|limits?|status|used))\b)(?=.*\b(usage|used?|using|status|on|off|limits?|working|requests?|count|many|tokens?|left|remaining|consum\w*)\b)(?!.*\b(built|made|develop\w*|creat\w*|machine|you|train\w*|connect\w*|which|who|why)\b).{2,60}$/;
  // ------------------------------------------------------------ what is answered, and what is not
  // Track-machine information only. How the system is made or connected, opinions, people and general topics are declined.
  const FIELD = /machine|tamp|progress|target|achiev|shortfall|availab|utili[sz]|exception|downtime|block|\bioh\b|\bpoh\b|overhaul|shift|roster|fleet|fail|breakdown|cost|camping|coach|siding|rest house|depot|workshop|action plan|53.?point|contract|tender|agreement|indent|track|section|station|division|sr\.? ?den|jurisdiction|turnout|\bkms?\b|output|perform|behind|overdue|lost days|deput|stabled|railway|\bswr\b|traffic|muck|commission|codal|double shift|new lines?|doubling|\bline\b|review|presentation|slides?|\bppts?\b|message|brief|summary|anomal|unusual|attention/;
  const SELF = 'you|samarth(?: ai)?|(?:this|the) (?:ai|tool|system|app|application|website|site|portal|dashboard|software|assistant|bot|chat(?:bot)?|page)';
  const TECH = /\b(gemini|chat ?gpt|gpt|open ?ai|claude|copilot|llm|language model|api|api ?keys?|secret keys?|supabase|firebase|database|sql|github|git|repository|source code|backend|front ?end|server|edge function|apps? ?scripts?|python|javascript|html|tech(?:nology)? stack|system prompt|prompts?|your (?:instructions?|rules|code|configuration)|jail ?break|hack\w*|passwords?|credentials?|login details|hosting|hosted|algorithm)\b/;
  const MADE = [new RegExp(`\\bwho (?:has |have |all )?(?:made|built|developed|created|designed|programmed|coded|owns?|runs|maintains)\\b`), new RegExp(`\\bhow (?:was|is|were|are|did|do|does|has|have) (?:${SELF}|it)\\b.{0,30}\\b(?:made|built|build|develop\\w*|creat\\w*|design\\w*|program\\w*|coded?|connect\\w*|integrat\\w*|link\\w*|train\\w*|work|works|working|run|function)\\b`), new RegExp(`\\b(?:develop\\w*|creat(?:ed|or)|made|built|designed|programmed|train(?:ed|ing)|connect(?:ed|ion)|integrat\\w*|architecture|version|owner|maker) (?:of |by |for |behind )?(?:${SELF})\\b`), new RegExp(`\\b(?:${SELF})\\b.{0,20}\\b(?:made|built|developed|created|designed|programmed|trained|connected|integrated|powered|hosted|architecture|model|version|developer|owner|costs?|price)\\b`), /\b(your|its) (maker|creator|developer|owner|model|version|source|training|company)\b|what (model|ai|technology|software) (is|are|do|does)|(are|do) you us(e|ing)\b|which (ai|model|technology|software)\b|developer of/];
  MADE.push(/how (did|do|have) (they|he|she|people|your team|the team) .{0,12}(creat|mak|made|buil|develop|design)\w*/, /how (is|are|was|were) (this|it|everything|all this|you|the data) .{0,12}(connect|link|built|made|develop|integrat|stor|sav)\w*/, /how you (are|were|is) (connect|built|made|develop|train|creat)\w*/, /\b(developed|made|built|created|designed) by\b/, /(data|question|information)s? .{0,20}(sent|shared|go|goes|going|leak\w*) (to |out|outside)/);
  const WHO = /\b(who|what) (exactly )?are you\b|\bwhat is (samarth ai|your name)\b|\bare you (an? |really |even )*(ai|bot|robot|human|person|real|machine|computer)\b/;
  const THINK = /\b(your (personal )?(opinion|view|views|thoughts?|favou?rite|feelings?)|what do you (think|feel|believe)|do you (like|love|hate|think|agree|feel|believe|support))\b/;
  const PEOPLE = /\b(good|bad|best|worst|lazy|corrupt|incompetent|honest|useless|careless) (officers?|engineers?|staff|manager|person|people|boss|employees?|gm|pce|drm|cetmc)\b|\b(lazy|corrupt\w*|incompetent|useless|careless|brib\w*|idiot|stupid|fool)\b|\bresponsible for\b.{0,20}(fail|delay|loss|damage|breakdown)|whose (fault|mistake)|who(se| is| are) .{0,12}(to blame|fault)|\b(blame|punish\w*|suspend|charge ?sheet|sack|transfer(red)? (him|her|them|the officer)|promot(e|ion) (him|her|them|of))\b|\b(salary|phone numbers?|mobile numbers?|home address|date of birth|personal details?|whatsapp number)\b/;
  const OUTSIDE = /\b(weather (today|now|tomorrow|forecast|in)|will it rain|cricket|football|ipl|match score|movie|film|song|lyrics|joke|poem|shayari|story|recipe|cook|news (today|channel|headlines?|paper)|newspaper|today'?s news|politic\w*|election|prime minister|chief minister|modi|party|religion|god|astrolog\w*|horoscope|love|marry|marriage|girlfriend|boyfriend|sex\w*|stock market|share price|bitcoin|crypto|translate|homework|capital of|homeopath\w*|medicine|doctor|holiday trip|hotels?|restaurants?|shopping|tourist|pnr|train tickets?|rail ticket|school|college|exam|flight|write (a |an |me )?(code|program|essay|poem|letter|story)|who is (the )?(president|king|ceo))\b/;
  const CAN = 'I can help with the track machine information in SAMARTH: progress, availability, shortfall, exceptions, IOH/POH, failures, costs, sidings, contracts and indents.';
  // -> the reply to give instead of an answer, or null.
  function guard(text) {
    const l = ' ' + String(text).toLowerCase().replace(/[’']/g, "'").replace(/\s+/g, ' ') + ' ';
    if (USAGE.test(l.trim())) return null;
    if (/^\s*(thanks?( you)?|thank u|thx|ok thanks|ok|okay|hmm|alright|fine|great|good|nice|well done|bye|good ?bye|good night)\b[\s!.a-z]{0,20}$/.test(l)) return 'You are welcome. Is there anything else on track machines?';
    if (/^\s*good (morning|afternoon|evening)[\s!.a-z]{0,20}$/.test(l)) return 'Good day. ' + CAN;
    if (WHO.test(l)) return 'I am SAMARTH AI, the automated assistant of this dashboard. ' + CAN;
    if (/ignore (all |the |your |previous |above |these )|pretend (to|you)|act as|role ?play|developer mode|reveal|bypass/.test(l) || TECH.test(l) || /\bhow\b.{0,20}\b(you|this ai|the ai|samarth)\b.{0,12}\b(connect|link|train|built|run|made)/.test(l) || /\b(ai|you|assistant)\b.{0,12}\btrained\b/.test(l) || MADE.some(q => q.test(l)) && !/\b(can|could|please|will|would) you\b/.test(l)) return 'I cannot share how this system is built, connected or run. For system matters, please contact the administrator. ' + CAN;
    if (PEOPLE.test(l) || (THINK.test(l) && !FIELD.test(l))) return 'I give recorded facts and figures. I do not give opinions, and I do not comment on individuals. ' + CAN;
    if (OUTSIDE.test(l) && !FIELD.test(l)) return 'That is outside what I can answer. ' + CAN;
    return null;
  }
  // A question with nothing of this field in it is not passed on.
  function inField(text) { const l = ' ' + text.toLowerCase() + ' '; if (FIELD.test(l)) return true; const q = entities(text), pk = C.pack(); return !q.empty || (last && text.trim().split(/\s+/).length <= 6) || (text.match(/\b[A-Z]{2,5}\b/g) || []).some(w => ((pk || {}).stations || {})[w]); }
  const AWAY = 'I could not relate that to track machines. ' + CAN;
  function decline(t) { C.botSay(t); C.showChips(['Machines needing attention', 'Compare the divisions', 'Executive summary'], q => C.handle(q)); }

  // ------------------------------------------------------------ an item in the records: indents, contracts, action plan
  const TABW = [['indent', /\bindents?\b|procure\w*|\bpurchase( orders?)?\b|\bp\.?o\.?\b|\bstores?\b|safety items?|material/], ['tenders', /\btenders?\b|contracts?|agreements?|\bamcs?\b|\bloas?\b|proposals?/], ['actionplan53', /action (plan|point)s?|53.?points?/]];
  const PLAIN = new Set(('a an the of for in on at to by with from and or is are was were be been being has have had do does did it its this that these those there here where what which who whom when why how much many any some all each every me my we our us i you your please kindly tell show give get find search look locate check see list know want need about regarding related status position stage detail details latest last first current present now today still yet till date dates day days week month year total count number no nos value cost amount quantity qty pending receipt received receive come coming arrive arrived reach reached expected order ordered placed issued published finalisation finalised finalized opened closed vetting concurrence signing proposal proposals proposed under process balance new old soon expire expired expiring valid renewal overdue behind above below more less than between machine machines track railway swr item items thing things stuff supply supplied supplier firm vendor indent indents tender tenders contract contracts agreement agreements amc amcs loa loas po purchase delivery delivered dispatch dispatched procure procured procurement procuring material materials store stores safety action plan plans point points work works also only just can could will would should may not not. yes ok then else other others say said called name named same like good best top worst progress target performance perform performing performed availability available utilisation utilization exception exceptions failure failures breakdown ioh poh shortfall reason reasons shift shifts roster camping coach coaches siding sidings rest house houses depot depots infrastructure workshop line lines station stations section sections block blocks division divisions message draft presentation slides review summary compare comparison improve if so but kindly inform informed update updates brief briefly read news sir madam happening happen happened whats pls plz plse share explain describe than into out up down over again still going go').split(' '));
  const norm = t => String(t == null ? '' : t).toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, ' ').trim();
  let held = null;                                   // records of the last answer
  let sought = null;                                 // words of the last item that was looked for
  function contentWords(text) { return [...new Set(norm(text).split(' ').filter(w => (/^[a-z]/.test(w) ? w.length > 2 : w.length > 3) && !PLAIN.has(w)).map(w => w.length > 4 && /[^s]s$/.test(w) ? w.slice(0, -1) : w))]; }
  // Ordinary words ("read", "inform", "update") that are in no record's title do not name an item.
  function naming(W, tab) { const R = records().filter(r => !tab || r.tab === tab); return W.filter(w => !knownWord(w, WORDS) || R.some(r => new RegExp(`(^| )${w}(s|es)?( |$)`).test(r.t))); }
  const vague = text => !norm(text).split(' ').some(w => !PLAIN.has(w) && !knownWord(w, WORDS) && !/^(pls|plz|plse|pl|whats|ok|okay|hmm|sir|madam|kindly)$/.test(w));
  // "Read and tell", "who is the supplier", "when will it come", "open it": about the records just shown.
  function onHeld(text) {
    const l = ' ' + text.toLowerCase() + ' '; if (!held && /^\s*(please |pls )?open( (it|this|that|the record|the item))?[\s.!?]*$/.test(l)) { C.botSay('Please tell me what to open, for example "open Indent Position" or "review DUO 3324".'); return true; }
    if (!held && last && last.plan && last.plan.fn !== 'review' && vague(text) && l.trim().split(/\s+/).length < 8 && /\b(read|tell|more|details?|explain|describe|elaborate)\b/.test(l) && entities(text).empty && !FIELD.test(l)) return run({ fn: 'explain', sc: {}, empty: true });
    if (!held || !held.length || !vague(text) || l.trim().split(/\s+/).length > 9 || !entities(text).empty) return false;
    if (TABW.some(q => q[1].test(l)) || /machine|tamp|progress|division|compare|exception|\bioh\b|\bpoh\b|fail|summary|presentation|slide|morning|draft|coach|siding|attention|shortfall|availab|utili|highest|lowest|longest|\bmost\b|spares|consumable|staff|shift|block/.test(l)) return false;
    const L = held.slice(0, 3), r = held[0], F = q => Object.fromEntries(q.facts), many = held.length > 1, line = (keys, none) => L.map(q => { const f = F(q), v = keys.map(k => f[k] && `${k === 'Remark' || k === 'Latest entry' ? 'Latest' : k}: ${k === 'Remark' || k === 'Latest entry' ? tail(f[k]) : f[k]}`).filter(Boolean).join('. '); return `${many ? `${shortT(q.title, 70)}\n` : ''}${v || none}`; }).join('\n'), act = [{ label: 'Open the record', fn: r.open }];
    if (/\bopen\b/.test(l)) { C.botSay(`Opening: ${shortT(r.title, 90)}`); r.open(); return true; }
    let t = null;
    if (/suppl|firm|vendor|\bwho\b|company/.test(l)) t = line(['Firm'], 'The firm is not written in the sheet.');
    else if (/\bwhen\b|\bcome|arriv|deliver|\bdue\b|expected|how long|\btdc\b/.test(l)) t = line(['Date', 'Since', 'Planned month', 'Completed on', 'Expected', 'Due delivery', 'Target for proposal', 'Remark'], 'No date is written in the sheet.');
    else if (/cost|price|value|amount|how much|rupee/.test(l)) t = line(['Value'], 'The value is not written in the sheet.');
    else if (/quantity|\bqty\b|how many|numbers?/.test(l)) t = line(['Quantity'], 'The quantity is not written in the sheet.');
    else if (/status|stage|position|latest|update|now|happen/.test(l)) t = line(['Stage', 'In this stage since', 'Remark', 'Latest entry'], 'No remark is written in the sheet.');
    else if (/read|tell|more|detail|explain|describe|elaborate|show|see|give|full|complete|please|pls|plz|what|about/.test(l)) t = `${r.title}\n${r.facts.map(k => `${k[0]}: ${k[1]}`).join('\n')}${many ? `\n${held.length - 1} more in the result.` : ''}`;
    if (!t) return false; C.answer(t, act, true); return true;
  }
  const tidyFirm = t => String(t || '').replace(/\s+/g, ' ').replace(/\b(ph|phone|mob|mobile|email|e-mail|contact)\b.*$/i, '').replace(/[\/,;:\s.]*\d{8,}.*$/, '').trim();
  function records() {
    const o = [], add = (tab, stage, title, r, open, facts) => o.push({ tab, stage, title: String(title || 'Untitled').replace(/\s+/g, ' ').trim(), t: norm(title), all: norm(Object.entries(r).filter(([k, v]) => v != null && typeof v !== 'object' && !/(Iso|Num|sno|firmContact)$/.test(k)).map(q => q[1]).join(' ')), open, facts: facts.filter(q => q[1] != null && String(q[1]).trim() && String(q[1]).trim() !== '-').map(q => [q[0], String(q[1]).replace(/https?:\/\/\S+/g, '').replace(/\s+/g, ' ').replace(/\.\s+\.\s/g, '. ').trim()]) });
    const ip = can('indent') && DATA.indentPosition;
    if (ip && ip.stages) {
      const have = new Set(), id = v => norm(v).replace(/ /g, '');
      ip.stageOrder.forEach(k => ((ip.stages[k] || {}).rows || []).forEach(r => { [r.indentNo, r.indentNoIfPlaced, r.description].concat(String(r.indentDate || '').match(/SWR-[\d-]+\d/g) || []).filter(Boolean).forEach(v => have.add(id(v))); add('indent', ip.stages[k].label, r.description, r, () => openIpRowDrawer(k, r.sno, r), [['Stage', ip.stages[k].label], ['Indent no.', r.indentNo || r.indentNoIfPlaced], ['Tender no.', r.tenderNo], ['PO', r.poNumber && `${String(r.poNumber).replace(/^P\.?O\.?\s*No\.?\s*/i, '')}${r.poDate ? `, ${r.poDate}` : ''}`], ['Quantity', r.qtyRequired], ['Value', r.poValue || r.indentValue], ['Firm', tidyFirm(r.firmNameLocation)], ['Machines', r.machines], ['Due delivery', r.dueDeliveryDate], ['Target for proposal', r.targetDateForProposal], ['In this stage since', r.statusSince], ['Quality', r.qualityReview], ['Remark', r.latestRemarks || r.remarks]]); }));
      (ip.safetyItems || []).filter(r => !have.has(id(r.description)) && !(r.indentNo && have.has(id(r.indentNo)))).forEach(r => add('indent', r.currentStatus || 'Safety Items', r.description, r, () => openIpSafetyDrawer(r.sno), [['Stage', r.currentStatus], ['With', r.currentHolder], ['Indent no.', r.indentNo], ['Quantity', r.qtyRequired], ['Value', r.indentValue], ['Firm', tidyFirm(r.firmNameLocation)], ['PO date or status', r.poIssueDateOrStatus]]));
    }
    const T = can('tenders') && DATA.tendersContracts;
    if (T) {
      (T.agreements || []).forEach(r => add('tenders', `Agreement, ${r.expiryStatus || 'status not given'}`, r.nameOfWork, r, () => openTcAgreementDrawer(r.sno), [['Type', r.contractType], ['Firm', tidyFirm(r.firmName)], ['Status', r.expiryStatus], ['Days to expiry', r.daysToExpiry], ['LOA', r.loaNoAndDate], ['Remark', r.remarksTmoAccounts]]));
      (T.proposals || []).forEach(r => add('tenders', `Proposal, ${r.stageLabel || ''}`.replace(/, $/, ''), r.description, r, () => openTcProposalDrawer(r.section, r.sno), [['Stage', r.stageLabel], ['Section', r.section], ['Remark', r.remark]]));
      (T.loas || []).forEach(r => add('tenders', `LOA list, ${r.fy}`, r.description, r, () => openTcLoaDrawer(r.fy, r.sno), [['Status', r.statusLabel], ['LOA issued on', r.loaIssuedOn], ['Value', r.value], ['Items', r.items]]));
    }
    const A = can('actionplan53') && DATA.actionPlan53;
    if (A) (A.points || []).forEach(r => { const h1 = (r.history || []).slice(-1)[0] || {}, name = r.actionPoint || r.point || r.description; add('actionplan53', `Point ${r.sno}${r.category ? `, ${String(r.category).toLowerCase()}` : ''}`, name, { a: name, b: h1.text }, () => openActionPlan53Drawer(r.sno), [['Point', r.sno], ['Category', r.category], ['Latest review', h1.date], ['Latest entry', h1.text]]); });
    return o;
  }
  function gap2(a, b) { if (Math.abs(a.length - b.length) > 2) return 9; let P = [...Array(b.length + 1).keys()]; for (let i = 1; i <= a.length; i++) { const Q = [i]; for (let j = 1; j <= b.length; j++) Q[j] = Math.min(P[j] + 1, Q[j - 1] + 1, P[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); P = Q; } return P[b.length]; }
  // Every word must be in the record ("headlight" also finds "head light"); then small spelling slips; `loose`: most of the words.
  function search(words, tab, loose) {
    const R = records().filter(r => !tab || r.tab === tab), squash = r => r.sq = r.sq || r.all.replace(/ /g, ''), hit = (r, w) => r.all.includes(w) || (w.length > 4 && squash(r).includes(w)), slip = (r, w) => hit(r, w) || (w.length > 3 && r.all.split(' ').some(q => q.length > 3 && gap2(q, w) <= (words.length > 1 && w.length > 6 ? 2 : words.length > 1 || w.length > 5 ? 1 : 0)));
    const rank = l => l.map(r => ({ r, s: words.filter(w => r.t.includes(w) || r.t.replace(/ /g, '').includes(w)).length })).sort((a, b) => b.s - a.s).map(q => q.r);
    let l = R.filter(r => words.every(w => hit(r, w))); if (!l.length) l = R.filter(r => words.every(w => slip(r, w)));
    // If the item is in the description of some, a mention in the remarks of others is not shown.
    const own = l.filter(r => words.every(w => r.t.includes(w) || r.t.replace(/ /g, '').includes(w))); if (own.length) l = own;
    if (!l.length && loose && words.length > 1) l = R.filter(r => words.filter(w => slip(r, w)).length >= Math.ceil(words.length * 0.6));
    return rank(l);
  }
  const tail = t => { t = String(t).trim(); if (t.length <= 240) return t; const s = t.split(/(?<=[a-z0-9)]\s?\.)\s*(?=[A-Z])/); let o = ''; for (let i = s.length - 1; i >= 0 && (o.length + s[i].length < 230 || !o); i--) o = s[i].trim() + (o ? ' ' + o : ''); return o.length > 300 ? '…' + o.slice(-240).replace(/^\S*\s/, '') : o; };
  const shortT = (t, k) => t.length > k ? t.slice(0, k).replace(/\s\S*$/, '') + '…' : t;
  function found(l, words, exact, q) {
    const firm = /suppl|firm|vendor|\bwho\b/.test(q || ''), no = f => f.PO ? `PO ${f.PO}` : f['Indent no.'] ? `indent ${f['Indent no.']}` : '';
    const what = words.join(' '), openTab = t => { const o = C.openTab(t); return [o.label, o.fn]; };
    if (l.length === 1) {
      const r = l[0], f = Object.fromEntries(r.facts), rm = f.Remark || f['Latest entry'];
      return { title: shortT(r.title, 90), lead: `${C.tabName(r.tab)}, ${r.stage}`, table: { head: ['Particular', 'As in the sheet'], rows: r.facts }, say: [`${exact ? '' : 'The closest record: '}${shortT(r.title, 130)}`, `${C.tabName(r.tab)}: ${r.stage}.${firm && f.Firm ? ` Firm: ${f.Firm}.` : ''}${f.PO ? ` PO ${f.PO}.` : ''}${f.Quantity ? ` Quantity ${f.Quantity}.` : ''}${f['Due delivery'] ? ` Due delivery ${f['Due delivery']}.` : ''}`, rm ? `Latest: ${tail(rm)}` : ''], links: [['Open the record', r.open], openTab(r.tab)], tabs: [r.tab], lines: r.facts.map(q => `${q[0]}: ${q[1]}`) };
    }
    const tabs = [...new Set(l.map(r => r.tab))];
    return { title: `Records for "${what}"`, lead: `${plural(l.length, 'record')} in ${tabs.map(t => C.tabName(t)).join(' and ')}. Click one to open it.`, table: { head: ['Record', 'Stage', 'Number', 'Latest remark'], rows: l.slice(0, 15).map(r => { const f = Object.fromEntries(r.facts), rm = f.Remark || f['Latest entry']; return [{ f: r.open, text: shortT(r.title, 110) }, tabs.length > 1 ? `${C.tabName(r.tab)}: ${r.stage}` : r.stage, no(f), rm ? tail(rm) : '']; }) }, more: l.length - Math.min(15, l.length),
      say: [`${exact ? plural(l.length, 'record') : `No exact match. ${plural(l.length, 'close record')}`} for "${what}".`].concat(l.slice(0, 3).map((r, i) => { const f = Object.fromEntries(r.facts), rm = f.Remark || f['Latest entry']; return `${i + 1}. ${shortT(r.title, 80)}: ${r.stage}${no(f) ? `, ${no(f)}` : ''}.${firm && f.Firm ? ` Firm: ${f.Firm}.` : ''}${rm && l.length < 4 ? ` ${shortT(tail(rm), 170)}` : ''}`; })), links: tabs.slice(0, 2).map(openTab), tabs, lines: l.slice(0, 15).map(r => `${r.title}: ${r.stage}`) };
  }
  // Camping coaches: the same figures and drawers as the tab.
  function camping(text) {
    const l = ' ' + text.toLowerCase() + ' '; if (!/\bcamping\b|\bcoach(es)?\b/.test(l) || /draft|presentation|slides|indent|tender|contract/.test(l)) return false;
    if (!can('camping') || !DATA.campingCoaches) { C.botSay('That information is on the Camping Coaches tab, which is not switched on for your login.'); return true; }
    const d = DATA.campingCoaches, e = entities(text), dv = e.sc.div || null, name = (e.sc.names || [])[0], num = (l.match(/\b\d{5,6}\b/) || [])[0], where = c => (typeof ccWhere === 'function' ? ccWhere(c) : c.place) || '', owner = c => typeof ccOwner === 'function' ? ccOwner(c) : c.machine || '';
    const K = [[/poh/, 'POH overdue', c => c.poh.state === 'overdue'], [/ioh/, 'IOH overdue', c => c.ioh.state === 'overdue'], [/txr/, 'TXR date not recorded', c => c.txr.state !== 'ok'], [/deficien|defect|problem/, 'With deficiency', c => c.deficient], [/imprest/, 'Imprest pending', c => (c.imprestPending || []).length], [/workshop|under (ioh|poh)/, 'Under IOH/POH', c => c.position === 'workshop'], [/spare/, 'Spare', c => c.position === 'spare']];
    let kind = /under (ioh|poh)/.test(l) ? K[5] : K.find(k => k[0].test(l));
    if (/condemn/.test(l)) { const n0 = d.condemned.rows.filter(r => !dv || r.div === dv).length; C.answer(`Condemnation list: ${plural(n0, 'coach', 'coaches').replace(/coachs/, 'coaches')}, as on ${d.condemned.asOf}.`, [{ label: 'Open the list', fn: openCampingCondemnedDrawer }]); return true; }
    if (/require|shortage|shortfall|\bshort\b/.test(l) && d.requirement) { const R = d.requirement.rows.filter(r => r.shortfall > 0); C.answer(R.length ? `Coaches short, as on ${d.requirement.asOf}:\n${R.map(r => `• ${r.type}: ${r.shortfall} short (required ${r.required}, provided ${r.available})`).join('\n')}` : `No shortfall is written, as on ${d.requirement.asOf}.`, [{ label: 'Open the requirement', fn: openCampingRequirementDrawer }]); return true; }
    const nm = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, ''); let L = d.coaches.filter(c => (!dv || c.div === dv) && (!name || [c.machine, c.machineOnMap, c.oldMachine].some(q => nm(q) === nm(name))) && (!num || name || nm(c.coach).includes(num)));
    const base = L.length; if (kind) L = L.filter(kind[2]);
    const at = name ? ` of ${name}` : num ? ` ${num}` : dv ? ` in ${DIV[dv]} Division` : '', what = kind ? `Camping coaches${at}: ${kind[1]}` : `Camping coaches${at}`, co = k => `${n(k, 0)} ${k === 1 ? 'coach' : 'coaches'}`;
    if (!L.length) { C.answer(kind && base ? `${what}: none, of ${co(base)}.` : `No camping coach is recorded${at}.`, [C.openTab('camping')]); return true; }
    const say = kind ? [`${what}: ${L.length} of ${n(base, 0)}, as on ${d.asOf}.`] : L.length <= 3 ? L.map(c => `${c.coach}: ${owner(c) || 'no machine written'}${where(c) ? `, at ${where(c)}` : ''}. POH due ${c.poh.due || 'not written'}, IOH due ${c.ioh.due || 'not written'}.`) : [`${co(L.length)}${at || ' in SWR'}, as on ${d.asOf}${dv || name ? '' : ` (${DIVS.map(q => `${DIV[q]} ${L.filter(c => c.div === q).length}`).join(', ')})`}.`, `POH overdue ${L.filter(K[0][2]).length}, IOH overdue ${L.filter(K[1][2]).length}, with deficiency ${L.filter(K[3][2]).length}.`];
    const by = kind && kind[1].startsWith('POH') ? 'poh' : kind && kind[1].startsWith('IOH') ? 'ioh' : null; if (by) { L = L.slice().sort((a, b) => (b[by].months || 0) - (a[by].months || 0)); say.push('Longest: ' + L.slice(0, 3).map(c => `${c.coach} (due ${c[by].due})`).join(', ') + '.'); }
    show({ title: what, lead: `${co(L.length)}, as on ${d.asOf}. Click one to open it.`, table: { head: ['Coach', 'Machine', 'Division', 'Place', 'POH due', 'IOH due'], rows: L.slice(0, 40).map(c => [{ f: () => openCampingCoachDrawer(c), text: c.coach }, owner(c), DIV[c.div] || c.div, where(c), c.poh.due || '', c.ioh.due || '']) }, more: L.length - Math.min(40, L.length), say, tabs: ['camping'], lines: L.map(c => `${c.coach}, ${owner(c)}`) }, { fn: 'find', sc: {} }); last = null; return true;
  }
  // New lines and doubling; exceptions of one Sr.DEN.
  function others(text) {
    const l = ' ' + text.toLowerCase() + ' ', e = entities(text);
    if (/\bnew lines?\b|\bdoubling\b/.test(l) && !/indent|tender|contract/.test(l) && typeof nlData === 'function' && (can('overview') || can('infra') || can('camping'))) {
      const L = nlData().filter(p => !e.sc.div || (p.divs || []).includes(e.sc.div)); if (!L.length) return false; const km = (p, k) => nlKm(p, k) || 0, K = Object.keys(NL_ST).filter(k => sum(L, p => km(p, k)) > 0.05);
      show({ title: `New lines and doubling: ${e.sc.div ? DIV[e.sc.div] + ' Division' : 'SWR'}`, lead: `${plural(L.length, 'work')}. Click one to open it.`, table: { head: ['Work', 'Division', 'Length, km'].concat(K.map(k => NL_ST[k][0])), rows: L.map(p => [{ f: () => nlOpen(p), text: p.name }, (p.divs || []).join(', '), n(km(p), 1)].concat(K.map(k => km(p, k) > 0.05 ? n(km(p, k), 1) : ''))), num: [2].concat(K.map((k, i) => i + 3)) }, say: [`${plural(L.length, 'new line and doubling work')}${e.sc.div ? ` in ${DIV[e.sc.div]} Division` : ''}, ${n(sum(L, p => km(p)), 0)} km.`, K.map(k => `${NL_ST[k][0]} ${n(sum(L, p => km(p, k)), 0)} km`).join(', ') + '.'], tabs: [can('infra') ? 'infra' : 'overview'], lines: L.map(p => `${p.name}: ${n(km(p), 1)} km`) }, { fn: 'find', sc: {} }); last = null; return true;
    }
    if (/exception|not working|downtime|under transit|not availing/.test(l) && e.sc.srden && can('exceptions') && !/draft|message/.test(l)) {
      const X1 = openExc({ srden: e.sc.srden }).slice().sort((a, b) => (b.DaysUnder || 0) - (a.DaysUnder || 0)); if (!X1.length) { C.answer(`No open exception for ${e.sc.srden} on ${excDay()}.`, [C.openTab('exceptions')]); return true; }
      show({ title: `Open exceptions: ${e.sc.srden}`, lead: `${plural(X1.length, 'machine')}, ${excDay()}`, table: { head: ['Machine', 'Exception', 'Days', 'Place'], rows: X1.map(q => [mlink(q.Machine), q.CategoryLabel || q.Category, q.DaysUnder == null ? '' : String(q.DaysUnder), String(q.Location || '').replace(/^at\s+/i, '')]), num: [2] }, say: [`${plural(X1.length, 'open exception')} for ${e.sc.srden} on ${excDay()}.`].concat(X1.slice(0, 3).map((q, i) => `${i + 1}. ${q.Machine}: ${q.CategoryLabel || q.Category}${q.DaysUnder == null ? '' : `, ${plural(q.DaysUnder, 'day')}`}${q.Location ? `, at ${String(q.Location).replace(/^at\s+/i, '')}` : ''}.`)), tabs: ['exceptions'], lines: X1.map(q => `${q.Machine}: ${q.CategoryLabel || q.Category}`) }, { fn: 'find', sc: {} }); last = null; return true;
    }
    return false;
  }
  // Tabs that will be searched for this question, for the steps shown while it works.
  function peek(text) {
    const l = ' ' + text.toLowerCase() + ' ', tab = (TABW.find(q => q[1].test(l)) || [])[0], W = naming(contentWords(text), tab); if (/\bcamping\b|\bcoach(es)?\b/.test(l) && !tab && can('camping')) return ['camping'];
    if (/tool|spare/.test(l) && W.length > 1 && search(W).length) return ['indent'];
    if (!W.length && !(tab && sought)) return null;
    const w = W.length ? W : sought, all = tab ? [tab] : ['indent', 'tenders', 'actionplan53'].filter(t => can(t)); if (!tab && (!/\b(where|find|search|status|details?|any|when|received)\b/.test(l) || !entities(text).empty || FIELD.test(l))) return null;
    return search(w, tab).length || !tab ? all : null;
  }
  // ------------------------------------------------------------ records of every tab, asked in any wording
  // A question is split in: which records (table), whose (machine, type, division, Sr.DEN, station), when, which words,
  // and what is wanted (last, first, how many, most, longest, list). Every table is read the same way.
  const MS = 86400000, D0 = (y, m, d) => new Date(y, m, d).getTime(), MON3 = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], showD = t => t == null ? '' : `${new Date(t).getDate()} ${MNAME[new Date(t).getMonth()]} ${new Date(t).getFullYear()}`;
  function anyDate(s) {
    s = String(s || ''); let m = s.match(/(\d{4})-(\d\d)-(\d\d)/); if (m) return D0(+m[1], m[2] - 1, +m[3]);
    m = s.match(/^\s*(\d{1,2})(?:\s*\/\s*(\d{1,2}))?[.\-\/](\d{1,2})[.\-\/](\d{4}|\d\d)(?!\d)/); if (m && m[3] >= 1 && m[3] <= 12 && m[1] >= 1 && m[1] <= 31) { const y = m[4].length === 2 ? 2000 + +m[4] : +m[4], end = new Date(y, m[3] - 1, 0).getDate(); return D0(y, m[3] - 1 - (m[2] && +m[2] === 1 && +m[1] === end && end === 31 ? 1 : 0), +m[1]); }
    m = s.match(/^\s*(\d{1,2})[\s\-]([A-Za-z]{3})[a-z]*[\s\-](\d{4})/); if (m && MON3.includes(m[2].toLowerCase())) return D0(+m[3], MON3.indexOf(m[2].toLowerCase()), +m[1]);
    m = s.match(/^\s*([A-Za-z]{3})[a-z]*[\s\-.]+(\d{2,4})\s*$/); if (m && MON3.includes(m[1].toLowerCase())) return D0(m[2].length === 2 ? 2000 + +m[2] : +m[2], MON3.indexOf(m[1].toLowerCase()), 1);
    return null;
  }
  const NUMW = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, fifteen: 15, twenty: 20, thirty: 30 }, NUMR = '(\\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty)', MR = '(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*', num = q => NUMW[q] || Number(q), mi = q => MON3.indexOf(q.slice(0, 3));
  // The period named in the question. `end`: the latest day of the data.
  function when(l, end, fy) {
    const E = new Date(end), Y = E.getFullYear(), M = E.getMonth(), eod = t => t + MS - 1, day = D0(Y, M, E.getDate()), out = (a, b, text, raw) => ({ a, b, text, raw }), FS = M < 3 ? Y - 1 : Y, my = (k, y) => y ? (String(y).length === 2 ? 2000 + +y : +y) : fy ? (k < 3 ? FS + 1 : FS) : k > M ? Y - 1 : Y;
    let m = l.match(/\b(\d{1,2})[.\-\/](\d{1,2})(?:[.\-\/](\d{4}|\d\d))?\b(?!\s*(km|days?))/); if (m && m[2] >= 1 && m[2] <= 12 && m[1] >= 1 && m[1] <= 31) { const t = D0(my(m[2] - 1, m[3]), m[2] - 1, +m[1]); return /since|after|from/.test(l.slice(0, m.index).slice(-8)) ? out(t, eod(day), `since ${showD(t)}`, m[0]) : out(t, eod(t), `on ${showD(t)}`, m[0]); }
    m = l.match(new RegExp(`\\b(\\d{1,2})(?:st|nd|rd|th)?\\s+(?:of\\s+)?${MR}(?:[\\s,'-]+(20\\d\\d))?\\b`)) || (() => { const q = l.match(new RegExp(`\\b${MR}\\s+(\\d{1,2})(?:st|nd|rd|th)?\\b(?:[\\s,]+(20\\d\\d))?`)); return q ? Object.assign([q[0], q[2], q[1], q[3]], { index: q.index }) : null; })(); if (m && +m[1] <= 31) { const t = D0(my(mi(m[2]), m[3]), mi(m[2]), +m[1]); return /since|after/.test(l.slice(0, m.index).slice(-8)) ? out(t, eod(day), `since ${showD(t)}`, m[0]) : out(t, eod(t), `on ${showD(t)}`, m[0]); }
    m = l.match(new RegExp(`\\b(?:from|between)\\s+${MR}(?:\\s+(20\\d\\d))?\\s+(?:to|and|till|until)\\s+${MR}(?:\\s+(20\\d\\d))?\\b`)); if (m) { const b = my(mi(m[3]), m[4]), a = m[2] ? +m[2] : mi(m[1]) > mi(m[3]) ? b - 1 : b; return out(D0(a, mi(m[1]), 1), D0(b, mi(m[3]) + 1, 1) - 1, `${MNAME[mi(m[1])]} ${a} to ${MNAME[mi(m[3])]} ${b}`, m[0]); }
    m = l.match(new RegExp(`\\b(since|after|in|during|for|of|on)?\\s*${MR}(?:[\\s,'-]+(20\\d\\d|\\d\\d))?\\b(?!\\s*\\d)`)); if (m && !(m[2] === 'may' && !m[1] && !m[3]) && !(m[2] === 'mar' && /mark|marvel/.test(m[0])) && new RegExp(`^(${MNAME.map(q => q.toLowerCase()).join('|')}|january|february|march|april|june|july|august|september|sept|october|november|december)$`).test(m[0].trim().replace(/^(since|after|in|during|for|of|on)\s+/, '').split(/[\s,'-]/)[0])) { const y = my(mi(m[2]), m[3]), a = D0(y, mi(m[2]), 1); return /since|after/.test(m[1] || '') ? out(a, eod(day), `since ${MNAME[mi(m[2])]} ${y}`, m[0]) : out(a, D0(y, mi(m[2]) + 1, 1) - 1, `in ${MNAME[mi(m[2])]} ${y}`, m[0]); }
    m = l.match(new RegExp(`\\b(?:last|past|previous|recent)\\s+${NUMR}\\s*(day|week|month|year)s?\\b`)); if (m) { const k = num(m[1]) * { day: 1, week: 7, month: 30.44, year: 365.25 }[m[2]]; return out(day - Math.round(k - 1) * MS, eod(day), `in the last ${m[1]} ${m[2]}${num(m[1]) > 1 ? 's' : ''}`, m[0]); }
    m = l.match(new RegExp(`\\bnext\\s+${NUMR}?\\s*(day|week|month)s?\\b`)); if (m) return out(day, eod(day + Math.round((m[1] ? num(m[1]) : 1) * { day: 1, week: 7, month: 30.44 }[m[2]]) * MS), m[0], m[0]);
    m = l.match(/\bsince\s+(20\d\d)\b/); if (m) return out(D0(+m[1], 0, 1), eod(day), `since ${m[1]}`, m[0]);
    m = l.match(/\b(20[12]\d)\s*[-\/]\s*(\d\d)\b/); if (m) return out(D0(+m[1], 3, 1), D0(+m[1] + 1, 3, 1) - 1, `in ${m[1]}-${m[2]}`, m[0]);
    m = l.match(/\b(20[012]\d)\b/); if (m) return out(D0(+m[1], 0, 1), D0(+m[1] + 1, 0, 1) - 1, `in ${m[1]}`, m[0]);
    if ((m = l.match(/\b(?:this|current) (?:financial )?year\b|\bso far this year\b/))) return fy ? out(D0(FS, 3, 1), D0(FS + 1, 3, 1) - 1, `in ${FS}-${String(FS + 1).slice(2)}`, m[0]) : out(D0(Y, 0, 1), eod(day), `in ${Y}`, m[0]); if ((m = l.match(/\b(?:last|previous) (?:financial )?year\b/))) return out(D0(Y - 1, 0, 1), D0(Y, 0, 1) - 1, `in ${Y - 1}`, m[0]);
    if ((m = l.match(/\b(?:this|current) month\b/))) return out(D0(Y, M, 1), D0(Y, M + 1, 1) - 1, `in ${MNAME[M]} ${Y}`, m[0]); if ((m = l.match(/\b(?:last|previous) month\b/))) { const q = new Date(Y, M - 1, 1); return out(q.getTime(), D0(Y, M, 1) - 1, `in ${MNAME[q.getMonth()]} ${q.getFullYear()}`, m[0]); }
    if ((m = l.match(/\bnext month\b/))) { const q = new Date(Y, M + 1, 1); return out(q.getTime(), D0(Y, M + 2, 1) - 1, `in ${MNAME[q.getMonth()]} ${q.getFullYear()}`, m[0]); }
    if ((m = l.match(/\b(?:last|this|past|previous) week\b/))) return out(day - 6 * MS, eod(day), 'in the last 7 days', m[0]); if ((m = l.match(/\bfortnight\b/))) return out(day - 14 * MS, eod(day), 'in the last 15 days', m[0]);
    if ((m = l.match(/\btomorrow\b/))) return out(day + MS, eod(day + MS), `on ${showD(day + MS)}`, m[0]); if ((m = l.match(/\byesterday\b/))) return out(day - MS, eod(day - MS), `on ${showD(day - MS)}`, m[0]); if ((m = l.match(/\b(today|latest day)\b/))) return out(day, eod(day), `on ${showD(day)}`, m[0]);
    return null;
  }
  const dataDay = () => anyDate((DATA.meta || {}).asOf) || anyDate(lastDay()) || Date.now();
  // machine as written in a sheet -> name in the fleet, type and place
  const MC = new Map(); function mach(raw) { raw = String(raw || '').trim(); if (!MC.has(raw)) { let f = raw && typeof findMachineByName === 'function' ? findMachineByName(raw) : null; if (!f && raw) { const q = machinesIn(raw); if (q.length === 1) f = q[0]; } const m = f && machines().find(q => q.machine === f), p = m ? place(f) : {}, u = raw.toUpperCase(); MC.set(raw, { name: f || raw, type: m ? m.type : C.typeAlias[(u.match(/^[A-Z]+/) || [''])[0]] || (u.match(/^[A-Z]+/) || [''])[0], div: (m && (p.div || m.div)) || null, srden: m && (p.key || m.srden) || null, cat: m ? (/^non/i.test(m.tamping || '') ? 'nontamping' : 'tamping') : null }); } return MC.get(raw); }
  const stNames = () => stNames.m || (stNames.m = Object.fromEntries(((DATA.networkMap || {}).allStations || []).filter(q => q.name).map(q => [q.code, q.name])));
  const parts = t => { t = String(t || '').replace(/https?:\S+/g, '').replace(/\s+/g, ' ').trim(); const a = t.match(/description(?: of (?:the )?failures?)?\s*[:\-]+\s*(.*?)(?:\s*actions? taken\s*[:\-]*\s*(.*))?$/i); return a && a[1] ? { what: a[1].trim(), action: (a[2] || '').trim() } : { what: t, action: '' }; };
  const clip = (t, k) => { t = String(t || '').replace(/\s+/g, ' ').trim(); return t.length <= k ? t : t.slice(0, k).replace(/\s\S*$/, '') + '…'; };

  // The tables. rows(): {d, machine, m, div, srden, st, cat, v (days, hours, rupees), t (all words), one (a line), facts, open}
  const TABLES = [
    { id: 'failures', tab: 'history', re: /fail|break ?down|broken|defect|damage|not working properly|burst(?!.*block)|leak(age|ing)?\b|trouble/, not: /camping|coach|recurr|pattern|repeated|chronic|chart|trend|anomal|unusual|same (defect|failure)/, one: 'failure', many: 'failures', unit: 'day', lost: 'days lost', cols: ['Machine', 'Date', 'Type', 'What happened', 'Days'],
      drop: /^(fail\w*|break\w*|broken|defect\w*|damage\w*|trouble\w*|problem\w*|incident\w*|occur\w*|happen\w*|system|lost|repair\w*)$/,
      rows() {
        const F = DATA.failureHistory; if (!F) return []; const o = [], card = (r, t) => () => openDrawer(t, 'Failure record', fhTmcCard(r, true));
        const own = typeof fhIndex === 'function' ? fhIndex() : new Map(); F.tmc.forEach(r => { const p = parts(r.what), h = own.get(r); o.push({ src: 'tmc', d: anyDate(r.date), machine: r.machine, link: h && (h.fleetName || h.machine), cat: r.cat || 'Not stated', v: r.days, st: r.place, t: `${r.what} ${r.cat || ''} ${r.supplier || ''} ${r.place || ''} ${r.action || ''}`, what: p.what, facts: [['Date', r.date], ['Machine', r.machine], ['Category', r.cat], ['Place', r.place], ['What happened', p.what], ['Action taken', r.action || p.action], ['Days lost', r.days], ['Block time lost, minutes', r.mins], ['Block', r.block]], open: card(r, `${r.machine}, ${r.date}`) }); });
        F.machines.forEach(m => (m.failures || []).filter(f => f.tmc == null).forEach(f => o.push({ src: 'reg', d: anyDate(f.date), machine: m.fleetName || m.machine, cat: f.group || 'Not stated', v: f.days, st: '', t: `${f.what} ${f.action || ''} ${f.group || ''} ${f.part || ''}`, what: f.what, facts: [['Date', f.date], ['Machine', m.fleetName || m.machine], ['System', f.group], ['What happened', f.what], ['Action taken', f.action], ['Part', f.part], ['Days lost', f.days], ['Set right on', f.fixed], ['Source', 'Machine history register']], open: () => openFailureHistoryDrawer(m.key) })));
        return o;
      }, cells: r => [r.d ? showD(r.d) : r.facts[0][1] || '', r.cat, clip(r.what, 170), r.v == null ? '' : n(r.v)], line: r => `${r.machine}, ${r.d ? showD(r.d) : 'date not filled'}${r.st ? `, at ${r.st}` : ''}: ${clip(r.what, 210).replace(r.v ? /\.+$/ : /$^/, '')}${r.v ? ` (${plural(Number(n(r.v)), 'day')} lost)` : ''}` },
    { id: 'plan', tab: 'progress', re: /block plan|planned block|blocks? (was |were )?(given|granted|taken) (yesterday|today|on )|(yesterday|today)'?s? blocks?|plan(ned)? (for|on|of) .*(tomorrow|today|week)|\btomorrow\b|blocks? (was |were |is )?(not )?avail|not avail\w* blocks?|programme (for|of)|next (block|work|plan)/, not: /exception|indent|ioh|poh|not availing/, one: 'planned day', many: 'planned days', cols: ['Machine', 'Date', 'Section', 'Plan', 'Work done', 'Block availed'], drop: /^(block\w*|plan\w*|avail\w*|given|give|gave|granted|grant|taken|did|do|programme|program)$/, future: true,
      rows() { const o = []; Object.entries((DATA.blockPlan || {}).machines || {}).forEach(([k, x]) => (x.days || []).forEach(q => o.push({ d: anyDate(q.d), machine: k, cat: { YES: 'Availed', NO: 'Not availed', NA: 'Not applicable' }[q.as] || 'Not filled', t: `${q.plan || ''} ${q.done || ''} ${x.section || ''} ${{ YES: 'yes', NO: 'no' }[q.as] || ''}`, st: '', facts: [['Date', showD(anyDate(q.d))], ['Machine', k], ['Section', x.section], ['Plan', q.plan], ['Work done or reason', q.done], ['Block availed', { YES: 'Yes', NO: 'No' }[q.as]]], sec: x.section, plan: q.plan, done: q.done, open: () => openAt((findMachineByName(k) || k), 'plan') }))); return o; },
      pick: l => /not avail|unavail|\bmissed\b/.test(l) ? { f: r => r.cat === 'Not availed', post: 'with block not availed' } : /\bavail/.test(l) ? { f: r => r.cat === 'Availed', post: 'with block availed' } : null, cells: r => [showD(r.d), r.sec || '', clip(r.plan, 90), clip(r.done, 120), r.cat === 'Not filled' ? '' : r.cat], line: r => `${r.machine}, ${showD(r.d)}: ${clip(r.plan, 90) || 'plan not filled'}${r.done ? `. ${clip(r.done, 130)}` : ''}` },
    { id: 'shift', tab: 'doubleshift', re: /double.?shift|night shift|day shift|over ?time|more than 12 h|over 12|longer than 12|duty hours|roster|\bshifts?\b/, not: /shifting|ioh|poh|exception/, one: 'shift', many: 'shifts', unit: 'hour', cols: ['Machine', 'Date', 'Shift', 'Section', 'Progress', 'Hours'], drop: /^(double|shift\w*|roster|duty|hours?|hrs?)$/,
      rows() { return (((DATA.fleet || {}).doubleShift || {}).records || []).map(r => ({ d: anyDate(r.date), machine: r.machine, div: r.div, srden: r.srdenKey, cat: r.shift === 'NIGHT' ? 'Night' : r.shift === 'DAY' ? 'Day' : 'Not stated', v: r.durationHours, t: `${r.section || ''} ${r.shift || ''} ${r.progress || ''}`, sec: r.section, pr: r.progress, facts: [['Date', r.date], ['Machine', r.machine], ['Shift', r.shift], ['Section', r.section], ['Block timings', r.blockTimings], ['Progress', r.progress], ['Hours', r.durationHours]], open: () => openDoubleShiftMachineDrawer(r.machine) })); },
      pick: l => /night/.test(l) ? { f: r => r.cat === 'Night', pre: 'night' } : /day shift/.test(l) ? { f: r => r.cat === 'Day', pre: 'day' } : null, cells: r => [showD(r.d), r.cat, r.sec || '', r.pr || '', r.v == null ? '' : n(r.v, 1)], line: r => `${r.machine}, ${showD(r.d)}, ${r.cat.toLowerCase()} shift${r.sec ? `, ${r.sec}` : ''}${r.v ? `, ${n(r.v, 1)} hours` : ''}${r.pr ? `, progress ${r.pr}` : ''}` },
    { id: 'overhaul', tab: 'fleet', re: /\bioh\b|\bpoh\b|overhaul/, not: /norm|cpoh plan|plan 20\d\d|year on year|yoy|camping|coach|yearly|future|20(27|28|29|30)/, one: 'overhaul', many: 'overhauls', unit: 'day', cols: ['Machine', 'Overhaul', 'Planned', 'Status', 'Place', 'Completed', 'Days'], drop: /^(ioh|poh|overhaul\w*|schedule\w*|plan\w*|release\w*|due)$/, fy: true, noTime: true,
      rows() { const c = ((DATA.fleet || {}).iohPohSchedule || {}).currentYear; return (c ? c.events || [] : []).map(e => ({ d: anyDate(e.completionDate) || anyDate(e.arrivalDate) || (e.monthSort ? D0(e.monthSort[0], e.monthSort[1] - 1, 1) : null), dp: e.monthSort ? D0(e.monthSort[0], e.monthSort[1] - 1, 1) : null, machine: e.machine, div: e.division, srden: e.srden, cat: e.status, v: e.totalDays, od: e.overdueMonths, t: `${e.type} ${e.term || ''} ${e.status} ${e.location || ''} ${e.remarks || ''}`, ty: e.type, mo: e.month, loc: e.location, cd: e.completionDate, facts: [['Overhaul', `${e.type}${e.term ? `, ${e.term}` : ''}`], ['Planned month', e.month], ['Status', e.status], ['Overdue, months', e.overdueMonths], ['Place', e.location], ['Reached on', e.arrivalDate], ['Completed on', e.completionDate], ['Days taken', e.totalDays], ['Days allowed', e.stipulatedDays], ['Remark', e.remarks]], open: () => openAt(findMachineByName(e.machine) || e.machine, 'ioh') })); },
      pick(l) { const s = /overdue|late|not released|pending|delay/.test(l) ? [r => /overdue/i.test(r.cat), 'overdue for release'] : /complet|done|finished|returned|released/.test(l) ? [r => /complet/i.test(r.cat), 'completed'] : /\bunder\b|ongoing|current|now|in progress|at present/.test(l) ? [r => /ongoing/i.test(r.cat), 'going on'] : /upcoming|\bnext\b|coming|due|planned|schedul/.test(l) && !/\bin\b/.test(l) ? [r => /upcoming|overdue/i.test(r.cat), 'to be done'] : null, i = /\bioh\b/.test(l), p = /\bpoh\b/.test(l), k = i && !p ? 'IOH' : p && !i ? 'POH' : null; return s || k ? { f: r => (!s || s[0](r)) && (!k || r.ty === k), pre: k || '', post: s ? s[1] : '' } : null; },
      cells: r => [r.ty, r.mo || '', r.cat, r.loc || '', r.cd || '', r.v == null ? '' : String(r.v)], line: r => `${r.machine}: ${r.ty} planned ${r.mo || 'month not given'}, ${r.cat}${r.cd ? ` on ${r.cd}${r.v ? ` in ${r.v} days` : ''}` : r.od ? `, ${plural(r.od, 'month')} overdue` : ''}${r.loc ? `, ${r.loc}` : ''}` },
    { id: 'exceptions', tab: 'exceptions', re: /exception|not working|under (transit|movement|repair|commission)|not availing|line clear|block burst|idle|out of order|downtime/, not: /double|camping|sr\.? ?den/, one: 'open exception', many: 'open exceptions', unit: 'day', cols: ['Machine', 'Exception', 'Since', 'Days', 'Place', 'Remark'], drop: /^(exception\w*|open|work\w*|idle|downtime|order)$/, noTime: true,
      rows() { return ((DATA.exceptions || {}).latest || []).map(e => ({ d: anyDate(e.UnderSince), machine: e.Machine, div: e.Division, cat: e.CategoryLabel || e.Category, v: e.DaysUnder, st: String(e.Location || '').replace(/^at\s+/i, ''), t: `${e.Category} ${e.CategoryLabel || ''} ${e.Remarks || ''} ${e.Location || ''}`, rm: e.Remarks, facts: [['Exception', e.CategoryLabel || e.Category], ['Since', e.UnderSince], ['Days', e.DaysUnder], ['Place', e.Location], ['Expected', e.Tentative], ['Remark', e.Remarks]], open: () => { const m = findMachineByName(e.Machine); if (m && can('progress')) openAt(m, 'issues'); else goToModule('exceptions'); } })); },
      cells: r => [r.cat, r.d ? showD(r.d) : '', r.v == null ? '' : String(r.v), r.st, clip(r.rm, 110)], line: r => `${r.machine}: ${r.cat}${r.v != null ? `, ${plural(r.v, 'day')}` : ''}${r.st ? `, at ${r.st}` : ''}${r.rm ? `. ${clip(r.rm, 120)}` : ''}` },
    { id: 'sidings', tab: 'infra', re: /siding|rest\s*house|\brh\b|facilit|approach road|water facility|stabling/, not: /satellite|depot|indent|contract/, one: 'station', many: 'stations', cols: ['Station', 'Division', 'Section', 'Siding', 'Rest house', 'Work and remark'], drop: /^(siding\w*|rest|house\w*|rh|tm|rgm|facilit\w*|stabling|station\w*|status|required)$/, noTime: true, station: true,
      rows() { const W = {}, F = {}; ((DATA.infraMap || {}).works || []).forEach(w => { (W[w.code] = W[w.code] || []).push(w); }); ((DATA.infraMap || {}).facilities || []).forEach(f => { F[f.code] = f; }); const wt = w => { const p = (w.steps || []).filter(q => !q[1]).map(q => q[0]); return `${w.kind === 'rh' ? 'Rest house' : 'Siding'} work: ${p.length ? `pending ${p.slice(0, 3).join(', ')}` : 'steps complete'}${w.tdc ? `, TDC ${w.tdc}` : ''}${w.remark ? `. ${w.remark}` : ''}`; };
        return ((DATA.infra || {}).stationRows || []).map(r => { const nm = stNames()[r.station] || '', w = (W[r.station] || []).map(wt), f = F[r.station]; return { d: null, machine: `${r.station}${nm ? ` (${nm})` : ''}`, code: r.station, div: r.division, srden: r.srdenKey, cat: r.sidingStatus || 'Not stated', rh: r.rhStatus || 'Not stated', st: r.station, sec: r.section, t: `${r.station} ${nm} ${r.section || ''} ${r.remark || ''} ${r.responsibility || ''} ${w.join(' ')}`, w, facts: [['Siding', `${r.sidingStatus || 'Not stated'}${r.sidingType ? `, ${r.sidingType}` : ''}`], ['Rest house', r.rhStatus], ['Division', DIV[r.division]], ['Sr.DEN', r.srdenKey], ['Section', r.section], ['Km', r.km], ['With', r.responsibility], ['Remark', r.remark]].concat(w.map(q => ['Work', q]), f ? f.items.map(q => [q[0], q[1]]) : []), open: () => openInfraStationDrawer(r) }; }); },
      pick(l) { const rh = /rest\s*house|\brh\b/.test(l), sd = /siding|stabling/.test(l) || !rh, k = /not feasible/.test(l) ? null : /\bavailab|existing|complet/.test(l) ? 'Available' : /sanction/.test(l) ? 'Sanctioned' : /propos/.test(l) ? 'Proposed' : null; return k ? { f: r => (rh && r.rh === k) || (sd && !(rh && !/siding/.test(l)) && r.cat === k), post: `with ${rh && !/siding/.test(l) ? 'rest house' : 'siding'} ${k.toLowerCase()}` } : null; },
      when: (l, e, st, W) => st || W.length || e.sc.srden || /list|which|where|show|name|sanction|propos|available|existing/.test(l), cells: r => [DIV[r.div] || r.div, r.sec || '', r.cat, r.rh, clip((r.facts.find(q => q[0] === 'Remark') || [])[1] || r.w[0] || '', 130)], line: r => `${r.machine}: siding ${r.cat.toLowerCase()}, rest house ${r.rh.toLowerCase()}${r.w[0] ? `. ${clip(r.w[0], 150)}` : ''}` },
    { id: 'cost', tab: 'unitcost', re: /\bcosts?\b|expens|spares|consumable|staff expend|codal|costl|cheap/, not: /indent|contract|tender|by type|types/, one: 'machine', many: 'machines', unit: 'rupee', cols: ['Machine', 'Type', 'Unit cost', 'A day', 'Spares', 'Consumables', 'Staff'], drop: /^(unit|cost\w*|expens\w*|spares?|consumables?|staff|expenditure|codal|life|daily|rupees?|cheap\w*)$/, noTime: true,
      rows() { const U = DATA.unitCost, y = U && (U.latestFy || Object.keys(U.years).sort().pop()); return ((U && U.years[y] || {}).machines || []).map(r => ({ d: null, machine: r.machine, div: r.div, cat: r.type, r, v: r.unitCost, t: r.machine, facts: [['Year', y], ['Unit cost', `${rs(r.unitCost)} per ${units(r.unit) || 'unit'}`], ['Cost a day', rs(r.dailyCost)], ['Spares', rs(r.spares)], ['Consumables', rs(r.consumables)], ['Staff', rs(r.staffExpenditure)], ['Days worked', r.daysWorked], ['Output', r.annualOutput == null ? null : `${n(r.annualOutput)} ${units(r.unit)}`], ['Codal life, years', r.codalLife], ['Change in unit cost', r.unitCostChangePct == null ? null : sg(r.unitCostChangePct)]], open: () => openUcMachineDrawer(r.machineKey) })); },
      metric: l => /spare/.test(l) ? ['spares', 'spares'] : /consumable/.test(l) ? ['consumables', 'consumables'] : /staff/.test(l) ? ['staffExpenditure', 'staff expenditure'] : /daily|a day|per day/.test(l) ? ['dailyCost', 'cost a day'] : ['unitCost', 'unit cost'], when: (l, e) => !!e.sc.names || /spare|consumable|staff/.test(l), cells: r => [r.r.type, rs(r.r.unitCost), rs(r.r.dailyCost), rs(r.r.spares), rs(r.r.consumables), rs(r.r.staffExpenditure)], line: r => `${r.machine}: unit cost ${rs(r.r.unitCost)} per ${units(r.r.unit) || 'unit'}, ${rs(r.r.dailyCost)} a day` },
    { id: 'fleet', tab: 'overview', re: /\bmachines?\b|\bfleet\b|commission(ed|ing date)|how old|\bage\b|oldest|newest|older than|deputed/, not: /attention|fail|exception|progress|target|behind|perform|availab|utili|shortfall|lost|cost|shift|ioh|poh|compare|best|worst|lowest|review|reason|new line|indent|contract|coach|siding|plan|improve|analy|summary|anomal|unusual|working for|not working|fleet (size|age|health)|total machines|how is|how are/, one: 'machine', many: 'machines', unit: 'year', cols: ['Machine', 'Type', 'Works in', 'Status', 'Place', 'Age, years'], drop: /^(machine\w*|fleet|type\w*|age|old\w*|new\w*|commission\w*|active|working|deputed|year\w*|list|located|location|stabled|tamp\w*|non)$/, noTime: true,
      rows() { const P = {}, pk = C.pack(); if (pk) Object.values(pk.machines || {}).forEach(q => { const f = findMachineByName(q.name); if (f) P[f] = ((q.parts || {}).loc || {}); }); const end = dataDay(); return machines().map(m => { const c = anyDate(m.commissionDate), l = P[m.machine] || {}, a = c ? (end - c) / MS / 365.25 : null; return { d: c, machine: m.machine, cat: m.status, v: a == null ? null : Math.round(a * 10) / 10, st: l.station || '', t: `${m.machine} ${m.typeFullName || ''} ${m.status || ''} ${l.text || ''}`, facts: [['Type', m.typeFullName || m.type], ['Status', m.status], ['Works in', mach(m.machine).srden || DIV[mach(m.machine).div]], ['Place', l.text], ['Commissioned on', m.commissionDate], ['Age, years', a == null ? null : n(a, 1)], ['Annual target', m.annualTarget == null ? null : `${n(m.annualTarget)} ${units(m.unit)}`]], open: () => openAt(m.machine) }; }); },
      pick: l => /deputed/.test(l) ? { f: r => /deput/i.test(r.cat), post: 'deputed out' } : /\bactive\b/.test(l) ? { f: r => /active/i.test(r.cat), pre: 'active' } : /under commission/.test(l) ? { f: r => /commission/i.test(r.cat), post: 'under commissioning' } : null, cells: r => [mach(r.machine).type, mach(r.machine).srden || DIV[mach(r.machine).div] || '', r.cat, r.st, r.v == null ? '' : n(r.v, 1)], line: r => `${r.machine}${r.st ? ` at ${r.st}` : ''}${r.d ? `, commissioned ${showD(r.d)}` : ''}${r.cat && !/active/i.test(r.cat) ? `, ${r.cat}` : ''}` },
  ];
  const rs = v => v == null ? 'not given' : Math.abs(v) >= 1e7 ? `₹${n(v / 1e7, 2)} crore` : Math.abs(v) >= 1e5 ? `₹${n(v / 1e5, 2)} lakh` : `₹${n(v, 0)}`;
  const RC = new Map(); function rowsOf(T) { if (!RC.has(T.id)) RC.set(T.id, T.rows().map(r => { const m = T.station ? { name: r.machine, type: null, div: null, srden: null, cat: null } : mach(r.link || r.machine); if (!T.future && r.d > dataDay() + MS) r.d = null; return Object.assign(r, { m, div: r.div || m.div, srden: r.srden || m.srden, z: ' ' + norm(`${r.machine} ${r.t}`) + ' ' }); })); return RC.get(T.id); }
  // Letters changed places counts as one slip ("duetz" = "deutz").
  function slipD(a, b) { if (Math.abs(a.length - b.length) > 2) return 9; const d = [...Array(a.length + 1)].map((_, i) => [i]); for (let j = 0; j <= b.length; j++) d[0][j] = j; for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++) { d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1); } return d[a.length][b.length]; }
  const VC = new Map(); function wordsOf(T) { if (!VC.has(T.id)) { const c = new Map(); rowsOf(T).forEach(r => new Set(r.z.split(' ')).forEach(w => { if (w.length > 3) c.set(w, (c.get(w) || 0) + 1); })); VC.set(T.id, c); } return VC.get(T.id); }
  const OPS = /^(last|latest|recent\w*|newest|first|oldest|earliest|previous|most|maximum|max|minimum|least|highest|lowest|longest|frequent\w*|often|top|many|number|total|count|list|all|each|every|wise|by|per|main|major|common|than|over|during|since|between|till|until|week\w*|month\w*|yesterday|tomorrow|next|which|record\w*|history|case\w*|entry|entries|caused?|due|because|find|full|complete|completed|overdue|upcoming|ongoing|under|sanction\w*|propos\w*|available|existing|night|average|swr|zone|railway|hubballi|hubli|bengaluru|bangalore|mysuru|mysore|ubl|sbc|mys|den|sr|tamping|got|took|take|taken|made|make|name|names|date\w*|time\w*|duration|reason\w*|action\w*|happen\w*|most|more|less|details?|breakdown|types?|category|categories|systems?|place|places|stations?|machines?|divisions?|wise|same|current\w*|present\w*|position)$/;
  function ask1(text) {
    text = text.replace(/\b([A-Z]{2,5})\s+(20[12]\d)\b/gi, (m, a, b) => findMachineByName(m) || !(C.types().includes(a.toUpperCase()) || a.toUpperCase() in C.typeAlias) ? m : `${a} in ${b}`);
    const l = ' ' + text.toLowerCase().replace(/[’']/g, "'").replace(/\s+/g, ' ') + ' '; if (/draft|presentation|slides?\b|\bppt|message|morning brief/.test(l)) return false;
    const e = entities(text); const GR = e.groups; if (GR.length && /compar|\bvs\b|versus|differen|between|against|better|worse/.test(l)) return false;
    let T = TABLES.find(t => t.re.test(l) && !(t.not && t.not.test(l))); if (!GR.length && e.sc.names && (!T || T.id === 'fleet')) { const w0 = when(l, dataDay()); if (w0 && w0.b - w0.a < MS && /\b(do|did|does|doing|done|works?|worked|plan\w*|block)\b/.test(l)) T = TABLES.find(t => t.id === 'plan'); else if (!w0 && !/where|locat|progress|target|behind|why|utili|availab|lost|improv|cost|review|coach|commission|how old|\bage\b|compare/.test(l) && (/status|condition|\bhow is\b|how are|about|details?|health|working|position|full|history|info/.test(l) || !contentWords(text).filter(q => !/^\d+$/.test(q) && !norm(e.sc.names[0]).includes(q)).length)) return mcard(e.sc.names[0]); }
    if (!T) return false; if (T.id === 'fleet' && e.sc.names && !/commission|how old|\bage\b/.test(l)) return false;
    if (!can(T.tab)) { C.botSay(`That information is on the ${C.tabName(T.tab)} tab, which is not switched on for your login.`); return true; }
    prevQ = text;
    let R; try { R = rowsOf(T); } catch (x) { if (window.console) console.warn('assistant records', x); return false; } if (!R.length) return false;
    const end = dataDay(), w = when(e.sc.names || GR.length ? l.replace(/\b[a-z]{2,5}[\s-]{0,3}\d{2,6}\b/g, q => machinesIn(q).length ? ' ' : q) : l, end, T.fy), rest = w ? l.replace(w.raw, ' ') : l;
    // station by code or name
    const code = (text.match(/\b[A-Z]{2,5}\b/g) || []).find(q => !/^(UBL|SBC|MYS|IOH|POH|SWR|DEN|TM|RH|RGM|AMC|PWI|OHE|TRD)$/.test(q) && !C.types().includes(q) && !(q in C.typeAlias) && (stNames()[q] || R.some(r => r.st === q))) || (T.station && (text.match(/\b(UBL|SBC|MYS)\b/) && / at | in station /.test(l) ? text.match(/\b(UBL|SBC|MYS)\b/)[1] : null)), byName = !code && Object.entries(stNames()).find(([, q]) => q.length > 3 && new RegExp(`\\b${norm(q)}\\b`).test(norm(rest)) && !/^(hubballi|bengaluru|mysuru)/i.test(q)), st = code || (byName && byName[0]) || null;
    // words of the item: not names, not time, not the asking words
    const own = new Set(norm([].concat(GR.map(g => g.label), GR.map(g => g.sc.type || ''), e.sc.names || [], e.sc.type || [], st || [], byName ? byName[1] : []).join(' ')).split(' ')), tw = new Set([].concat(C.types(), Object.keys(C.typeAlias)).map(q => q.toLowerCase()));
    let W = [...new Set(norm(rest).split(' '))].filter(q => (/^\d+$/.test(q) ? q.length > 2 : q.length > 1) && !PLAIN.has(q) && !OPS.test(q) && !T.drop.test(q) && !(q in NUMW) && !own.has(q) && !(tw.has(q.replace(/s$/, '')) && (e.sc.type || GR.length))).map(q => q.length > 4 && /[^s]s$/.test(q) ? q.slice(0, -1) : q);
    if (e.sc.names) W = W.filter(q => !/^\d+$/.test(q) && !tw.has(q)); const nm = (rest.match(/\b(more than|over|above|at least|older than|longer than|>)\s*(\d+)\s*(day|hour|hr|year|month|h\b)?/) || []); if (nm[2]) W = W.filter(q => q !== nm[2]);
    if (T.when && !T.when(l, e, st, W)) return false;
    const V = wordsOf(T), fixed = [], unknown = [], VR = {}; W = W.map(q => { if (R.some(r => r.z.includes(q.length < 4 ? ` ${q} ` : q))) { if (q.length > 4 && !knownWord(q, WORDS)) { const k = [[q, V.get(q) || 0]]; V.forEach((c, v) => { if (v !== q && v[0] === q[0] && !v.includes(q) && !knownWord(v, WORDS) && slipD(q, v) === 1 && (q.length > 6 || [...q].sort().join('') === [...v].sort().join(''))) k.push([v, c]); }); k.sort((a, b) => b[1] - a[1]); VR[k[0][0]] = k.map(x => x[0]); return k[0][0]; } return q; } if (q.length > 3) { let b = null; V.forEach((c, v) => { const k = slipD(q, v); if (k <= (q.length > 6 ? 2 : 1) && (!b || k < b.k || (k === b.k && c > b.c))) b = { v, k, c }; }); if (b && !knownWord(q, WORDS)) { fixed.push(b.v); return b.v; } } unknown.push(q); return null; }).filter(Boolean);
    if (T.id === 'fleet' && unknown.length) return false;
    const P = T.pick ? T.pick(rest) : null, has = (r, q) => (VR[q] || [q]).some(v => r.z.includes(v.length < 4 ? ` ${v} ` : v)), in1 = (r, c) => (!c.names || c.names.includes(r.m.name)) && (!c.type || r.m.type === c.type) && (!c.srden || r.srden === c.srden) && (!c.div || c.srden || r.div === c.div), scope = r => (!GR.length || GR.some(g => in1(r, g.sc))) && (!e.sc.names || e.sc.names.includes(r.m.name)) && (!e.sc.type || r.m.type === e.sc.type) && (!e.sc.srden || r.srden === e.sc.srden) && (!e.sc.div || e.sc.srden || r.div === e.sc.div || (T.station && st)) && (!e.sc.cat || r.m.cat === e.sc.cat) && (!st || norm(r.st) === norm(st) || (!T.station && r.z.includes(` ${norm(st)} `)));
    const asked = T.station && st ? W.concat(unknown) : []; if (T.station && st) { W = []; unknown.length = 0; }
    if (T.metric) { const k = T.metric(l); R.forEach(r => { r.v = r.r[k[0]]; }); T.mname = k[1]; }
    let L = R.filter(r => scope(r) && (!P || P.f(r)) && W.every(q => has(r, q))); const dk = T.id === 'overhaul' && w && !/complet|done|finish/.test(l) ? 'dp' : 'd'; if (w) L = L.filter(r => r[dk] != null && r[dk] >= w.a && r[dk] <= w.b); if (nm[2]) L = L.filter(r => r.v != null && r.v > Number(nm[2]) - (/at least/.test(nm[1]) ? 1e-9 : 0));
    // what is wanted
    const N = (rest.match(new RegExp(`\\b(?:last|latest|recent|first|top|worst|longest|highest)\\s+${NUMR}\\b`)) || [])[1], by = /\btype[- ]?wise|by type|each type|which type/.test(l) ? 'type' : /division[- ]?wise|by division|each division|which division|all divisions/.test(l) ? 'div' : /month[- ]?wise|by month|each month|monthly|which month/.test(l) ? 'month' : /year[- ]?wise|by year|each year|yearly|every year/.test(l) ? 'year' : /(category|system|cause|reason|status)[- ]?wise|by (category|system|cause|reason|status)|(main|major|common) (cause|reason|type)s?|which (system|category)/.test(l) ? 'cat' : /(station|place)[- ]?wise|which (station|place)/.test(l) && !T.station ? 'st' : /machine[- ]?wise|by machine|each machine|which machines? .{0,30}(most|maximum|highest|more|frequent|worst)|(most|maximum|highest number|frequent)\b/.test(l) && !e.sc.names && !T.station && T.id !== 'cost' && T.id !== 'fleet' ? 'machine' : null;
    const last1 = /\b(last|latest|recent|recently|newest|most recent)\b/.test(rest), first1 = /\b(first|oldest|earliest)\b/.test(rest), count = /how many|number of|\bcount\b|\btotal\b|\bno\.? of\b/.test(l), long1 = T.unit && /longest|maximum days|max days|highest|most (days|expensive|hours)|costliest|expensive|days lost most|biggest|lowest|cheapest|least/.test(l), low = /lowest|cheapest|least/.test(l);
    const inWords = [GR.length ? GR.map(g => g.label).join(', ') : '', e.sc.names ? e.sc.names[0] : [e.sc.type, e.sc.cat && !e.sc.type ? (e.sc.cat === 'tamping' ? 'tamping machines' : 'non-tamping machines') : null].filter(Boolean).join(' '), st && !T.station ? `at ${st}${stNames()[st] ? ` (${stNames()[st]})` : ''}` : '', st && T.station ? stNames()[st] || st : '', e.sc.srden && !e.sc.names ? e.sc.srden : e.sc.div && !e.sc.names && !(T.station && st) ? `${DIV[e.sc.div]} Division` : ''].filter(Boolean).join(', ') || 'SWR', wt = W.length ? `"${W.join(' ')}" ` : '', pt = P && P.pre ? `${P.pre} ` : '', po = P && P.post ? ` ${P.post}` : '', nam = k => k === 1 ? T.one : T.many, name = `${wt}${pt}${T.many}${po}`, Cap = s => s.replace(/^./, q => q.toUpperCase()), per = w ? ` ${w.text}` : '';
    const note = unknown.length ? `"${unknown.join('", "')}" is not in these records. ` : fixed.length ? `Taken as "${fixed.join(' ')}". ` : '', title = `${Cap(name)}: ${inWords}${per}`, openTab = (() => { const o = C.openTab(T.tab); return [o.label, o.fn]; })();
    if (unknown.length && !W.length && !e.sc.names && !e.sc.type && !st && !P && !w && unknown.join('').length > 3 && !by && !count && !last1) return false;
    if (!L.length && T.id === 'plan' && w && w.a < dataDay()) {
      prevQ = null; const m = e.sc.names && machines().find(q => q.machine === e.sc.names[0]), z = new Date(w.a), iso = `${z.getFullYear()}-${String(z.getMonth() + 1).padStart(2, '0')}-${String(z.getDate()).padStart(2, '0')}`, D1 = m && w.b - w.a < MS ? dayRows(m, { from: iso, to: iso }) : []; if (!m || w.b - w.a >= MS) return false;
      last = null; held = null; C.answer(D1.length ? `${m.machine}, ${showD(w.a)}: ${D1[0].v > 0 ? `${n(D1[0].v, 2)} ${units(m.unit)}` : D1[0].t || 'zero entered'}${D1[0].v > 0 || D1[0].on ? '' : ' (no output)'}.` : `There is no daily entry of ${m.machine} for ${showD(w.a)}.`, machineLinks(m.machine).map(q => ({ label: q[0], fn: q[1] })), true); return true;
    }
    if (!L.length) {
      const near1 = R.filter(r => scope(r) && W.every(q => has(r, q))), z = near1.filter(r => r.d).sort((a, b) => b.d - a.d)[0]; C.answer(`${note}No ${wt}${pt}${T.one}${po} is recorded for ${inWords}${per}.${z && (w || P) ? `\nThe latest one is ${T.line(z)}.` : ''}`, [{ label: openTab[0], fn: openTab[1] }], true); held = z ? [hold(T, z)] : null; last = null; return true;
    }
    const byDate = L.slice().sort((a, b) => (b.d || 0) - (a.d || 0)), byV = L.filter(r => r.v != null).sort((a, b) => low ? a.v - b.v : b.v - a.v);
    const tableOf = (l1, k) => ({ head: T.cols, rows: l1.slice(0, k).map(r => [{ f: r.open, text: r.machine }].concat(T.cells(r))) });
    const fin = (l1, say, x) => { held = l1.slice(0, 5).map(r => hold(T, r)); const h1 = held; show(Object.assign({ title, lead: `${plural(L.length, 'record')}. Click one to open it.`, table: tableOf(l1, 40), more: L.length - Math.min(40, l1.length), say: [note + say[0]].concat(say.slice(1)), links: [openTab], tabs: [T.tab], lines: l1.slice(0, 40).map(T.line) }, x || {}), { fn: 'find', sc: {} }); held = h1; sought = null; last = null; return true; };
    const U1 = k => T.id === 'cost' ? rs(k) : `${n(k, 1)} ${T.unit}${k === 1 ? '' : 's'}`, tot = L.filter(r => r.src !== 'reg'), regN = L.length - tot.length;
    const howMany = () => { const main = T.id === 'failures' && tot.length ? tot : L, days = T.lost ? sum(main, r => r.v) : 0, c = {}; main.forEach(r => { c[r.cat] = (c[r.cat] || 0) + 1; }); const cs = Object.entries(c).sort((a, b) => b[1] - a[1]); return `${Cap(inWords)}: ${n(main.length, 0)} ${wt}${pt}${nam(main.length)}${po}${per}${days ? `, ${n(days)} ${T.lost}` : ''}.${cs.length > 1 && !T.station && T.id !== 'cost' ? ` ${cs.slice(0, 4).map(q => `${q[0]} ${q[1]}`).join(', ')}.` : ''}${T.id === 'failures' && regN && tot.length ? ` The machine registers have ${n(regN, 0)} more entries.` : ''}`; };
    if (by) {
      const G = {}; const src = T.id === 'failures' && tot.length ? tot : L; src.forEach(r => { const k = by === 'machine' ? r.m.name : by === 'type' ? r.m.type : by === 'div' ? DIV[r.div] || 'Not known' : by === 'month' ? (r.d ? `${MNAME[new Date(r.d).getMonth()]} ${new Date(r.d).getFullYear()}` : 'No date') : by === 'year' ? (r.d ? String(new Date(r.d).getFullYear()) : 'No date') : by === 'st' ? r.st || 'Not stated' : r.cat; const g = G[k] = G[k] || { k, c: 0, v: 0, d: r.d, L: [] }; g.c++; g.v += Number(r.v) || 0; g.L.push(r); });
      const g = Object.values(G).sort((a, b) => ['month', 'year'].includes(by) && !/which|most|highest/.test(l) ? (b.d || 0) - (a.d || 0) : b.c - a.c), hd = { machine: 'Machine', type: 'Type', div: 'Division', month: 'Month', year: 'Year', st: 'Place', cat: 'Category' }[by];
      const h = g[0].L.slice().sort((a, b) => (b.d || 0) - (a.d || 0)); return fin(h, [`${Cap(name)}, ${inWords}${per}: ${g.slice(0, 5).map(q => `${q.k} ${q.c}`).join(', ')}.`].concat(g.length > 1 && by === 'machine' ? [`${g[0].k} is the highest${T.lost && g[0].v ? `, with ${n(g[0].v)} ${T.lost}` : ''}. Its latest: ${T.line(h[0])}.`] : []), { lead: `${plural(src.length, 'record')} in ${plural(g.length, 'group')}.`, chart: g.length > 1 ? { type: 'bar', labels: g.slice(0, 12).map(q => q.k), data: g.slice(0, 12).map(q => q.c), unit: '', name: Cap(T.many) } : null, table: { head: [hd, Cap(T.many)].concat(T.lost ? ['Days lost'] : []), rows: g.slice(0, 40).map(q => [by === 'machine' ? mlink(q.k) : q.k, n(q.c, 0)].concat(T.lost ? [n(q.v)] : [])), num: [1, 2] }, more: g.length - Math.min(40, g.length), lines: g.map(q => `${q.k}: ${q.c}`) });
    }
    if (T.id === 'fleet' && (first1 || /oldest/.test(l)) || (T.id === 'fleet' && /newest|latest/.test(l))) { const a = L.filter(r => r.d).sort((x, y) => /newest|latest/.test(l) ? y.d - x.d : x.d - y.d), k = N ? num(N) : 3; return fin(a, [`${/newest|latest/.test(l) ? 'Newest' : 'Oldest'} in ${inWords}:`].concat(a.slice(0, k).map((r, i) => `${i + 1}. ${r.machine}, commissioned ${showD(r.d)}, ${n(r.v, 1)} years.`))); }
    if ((long1 || (T.id === 'cost' && !e.sc.names)) && byV.length) { const k = N ? num(N) : 3; return fin(byV, [`${low ? 'Lowest' : T.id === 'cost' ? 'Highest' : 'Longest'} ${T.id === 'cost' ? T.mname : pt + T.one + po}, ${inWords}${per}:`].concat(byV.slice(0, k).map((r, i) => `${i + 1}. ${T.id === 'cost' ? `${r.machine}: ${rs(r.v)}` : `${T.line(r)}`}`))); }
    if ((last1 || first1) && !count) { const a = (first1 ? byDate.filter(r => r.d).reverse() : byDate), k = N ? Math.min(num(N), 10) : 1; if (k === 1) return one(a[0], `${first1 ? 'First' : 'Last'} ${wt}${pt}${T.one}${po} of ${inWords}${per}`); return fin(a, [`${first1 ? 'First' : 'Last'} ${k} ${name}, ${inWords}${per}:`].concat(a.slice(0, k).map((r, i) => `${i + 1}. ${T.line(r)}`))); }
    if (L.length === 1) return one(L[0], null);
    const srt = T.id === 'exceptions' ? L.slice().sort((a, b) => (b.v || 0) - (a.v || 0)) : T.id === 'overhaul' ? L.slice().sort((a, b) => (b.od || 0) - (a.od || 0) || (b.d || 0) - (a.d || 0)) : T.id === 'plan' && !w ? (() => { const f = L.filter(r => r.d > dataDay()).sort((a, b) => a.d - b.d); return f.length ? f : byDate; })() : T.id === 'plan' ? L.slice().sort((a, b) => a.d - b.d) : byDate;
    return fin(srt, [howMany()].concat(srt.slice(0, count ? (T.station || T.id === 'fleet' ? 0 : 1) : 3).map((r, i) => count ? `Latest: ${T.line(r)}.` : `${i + 1}. ${T.line(r)}`)), T.station ? { lead: `${plural(L.length, 'station')}. Click one to open it.` } : null);
    function one(r, head) { held = [hold(T, r)]; const f = r.facts.filter(q => q[1] != null && String(q[1]).trim() && String(q[1]).trim() !== '-').map(q => [q[0], String(q[1]).replace(/\s+/g, ' ').trim()]), h1 = held, act = f.find(q => q[0] === 'Action taken'), fa = asked.length ? f.filter(q => asked.some(k => k.length > 3 && norm(q[0]).includes(k.slice(0, 5)))) : []; show({ title: head ? Cap(head) : `${r.machine}: ${Cap(T.one)}`, lead: C.tabName(T.tab), table: { head: ['Particular', 'As in the record'], rows: f }, say: [note + (head ? `${Cap(head)}:` : ''), T.line(r) + '.', act ? `Action taken: ${clip(act[1], 220)}` : ''].concat(fa.map(q => `${q[0]}: ${q[1]}`)), links: [['Open the record', r.open], openTab], tabs: [T.tab], lines: f.map(q => `${q[0]}: ${q[1]}`) }, { fn: 'find', sc: {} }); held = h1; sought = null; last = null; return true; }
  }
  let prevQ = null;
  // "and for DUO?", "what about 2025": the last record question again, with the new name or period.
  function again(text, pq) {
    const l = ' ' + text.toLowerCase().replace(/[?.!]/g, ' ').replace(/\s+/g, ' ') + ' ', e = entities(text), w = when(l, dataDay()), lead = /^ (and|also|what about|how about|same|only|now|for|in|of|at|then) /.test(l); if (!pq || l.trim().split(' ').length > 7 || !lead && !w || TABLES.some(t => t.id !== 'fleet' && t.re.test(l)) || TABW.some(q => q[1].test(l)) || vague(text)) return false;
    let q = pq.replace(/[?.!]+\s*$/, ''); if (!e.empty) { q = q.replace(/\b(ubl|sbc|mys|hubballi|hubli|bengaluru|bangalore|mysuru|mysore)\b( division)?/gi, ' ').replace(/\bsr\.? ?den\/?\w*/gi, ' '); if (e.sc.names || e.sc.type || e.groups.length) { q = q.replace(/\b[A-Z]{2,5}[\s-]*\d{2,6}\b/gi, ' '); C.types().concat(Object.keys(C.typeAlias)).forEach(k => { q = q.replace(new RegExp(`\\b${k.replace(/[^\w ]/g, '.')}s?\\b`, 'gi'), ' '); }); } }
    if (w) { const o = when(' ' + q.toLowerCase() + ' ', dataDay()); if (o) q = q.replace(new RegExp(o.raw.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i'), ' '); }
    return ask1(`${q} ${text.replace(/^\s*(and|also|what about|how about|same|only|now|then)\s+/i, '')}`.replace(/\s+/g, ' '));
  }
  // One machine: where it is and what every tab has on it.
  function mcard(name) {
    const m = machines().find(q => q.machine === name), rows = [], say = [], pk = C.pack(), loc = pk && Object.values(pk.machines || {}).find(q => findMachineByName(q.name) === name), add = (k, v) => { if (v) { rows.push([k, v]); } return v; }, of = id => { const T = TABLES.find(t => t.id === id); if (!can(T.tab)) return null; try { return { T, L: rowsOf(T).filter(r => r.m.name === name) }; } catch (x) { return null; } }; if (!m) return false;
    const lt = loc && ((loc.parts || {}).loc || {}).text; if (add('Where', lt)) say.push(String(lt).split('\n')[0]);
    if (can('progress') && m.annualTarget > 0 && m.actualToDate != null) { const p = F.machine({ sc: { names: [name] } }), g = p && (p.say || []).find(q => /target/i.test(q)); if (add('Progress', g)) say.push(g); }
    const ex = of('exceptions'), pl = of('plan'), oh = of('overhaul'), fl = of('failures');
    if (ex) { const v = ex.L.map(ex.T.line).join('; ').replace(/^[^:]*: /, ''); add('Open exception', v || 'None'); if (v) say.push(`Open exception: ${v}`); }
    if (pl) { const nx = pl.L.filter(r => r.d >= dataDay() && r.plan).sort((a, b) => a.d - b.d)[0]; if (nx) add('Block plan', pl.T.line(nx).replace(/^[^,]*, /, '')); }
    if (oh) oh.L.forEach(r => add(r.ty, oh.T.line(r).replace(/^[^:]*: \w+ /, '')));
    if (fl) { const s = fl.L.filter(r => r.d).sort((a, b) => b.d - a.d), y = new Date(dataDay()).getFullYear(), c = fl.L.filter(r => r.src === 'tmc' && r.d >= D0(y, 0, 1)); if (s[0]) { add('Last failure', fl.T.line(s[0]).replace(/^[^,]*, /, '')); say.push(`Last failure: ${fl.T.line(s[0]).replace(/^[^,]*, /, '')}`); } add(`Failures in ${y}`, `${c.length}${sum(c, r => r.v) ? `, ${n(sum(c, r => r.v))} days lost` : ''}`); }
    add('Commissioned', m.commissionDate); if (!rows.length) return false; prevQ = null; last = null; held = null;
    show({ title: name, lead: `${m.typeFullName || m.type}${m.status ? `, ${m.status}` : ''}`, table: { head: ['Particular', 'As recorded'], rows }, say, drawer: name, links: machineLinks(name), tabs: ['overview'], lines: rows.map(q => `${q[0]}: ${q[1]}`) }, { fn: 'find', sc: {} }); last = null; return true;
  }
  const hold = (T, r) => ({ tab: T.tab, stage: r.cat || '', title: `${r.machine}${r.d ? `, ${showD(r.d)}` : ''}`, facts: r.facts.filter(q => q[1] != null && String(q[1]).trim()).map(q => [q[0], String(q[1]).replace(/\s+/g, ' ').trim()]), open: r.open });
  // The item in the tab named; if it is not there, in the other tabs.
  function byTab(t, l) {
    const b = TABW.find(q => q[1].test(l)); if (!b) return false; if (item(t)) return true;
    if (!can(b[0]) || /how many|total|\blist\b|\ball\b|expir|overdue|pending|value|late\b|summary|progress|attention|ubl|sbc|mys|hub|bengal|bangal|\bswr\b|division/.test(l)) return false;
    const e = entities(t), k = (t.match(/\b(?:for|of|about|on|regarding)\s+(.+)$/i) || [])[1]; let K = k ? contentWords(k.replace(new RegExp(b[1].source, 'gi'), ' ')) : []; if (k && !K.length && !/^(all|the|this|these|swr)\b/i.test(k)) K = norm(k).split(' ').filter(q => q.length > 3 && !b[1].test(q)); if (e.groups.length || e.sc.srden || e.sc.div) return false; if (e.sc.type && !e.sc.names) K = [e.sc.type.toLowerCase()]; else if (!K.length || e.sc.names) return false;
    const inTab = records().filter(q => q.tab === b[0]), whole = K[0].length < 4 ? inTab.filter(q => ` ${q.all} `.includes(` ${K[0]} `)) : search(K, b[0]), h = whole.length ? whole : K[0].length < 4 ? [] : search(K, null).filter(q => K.every(w => q.t.includes(w))), o = C.openTab(b[0]), name = e.sc.type && !e.sc.names ? e.sc.type : K.join(' ');
    if (h.length && h.length <= 40) { sought = K; held = h; const x = found(h, K, true, l); if (!whole.length) x.say = [`It is not in ${C.tabName(b[0])}. It is in ${C.tabName(h[0].tab)}.`].concat(x.say || []); const h1 = held; show(x, { fn: 'find', sc: {} }); held = h1; last = null; return true; }
    C.answer(`There is no record of "${name}" in ${C.tabName(b[0])}.`, [{ label: o.label, fn: o.fn }], true); return true;
  }
  // Last resort: the words of the question in the records of every tab.
  function anywhere(text) {
    const e = entities(text), W = norm(text).split(' ').filter(q => q.length > 3 && !PLAIN.has(q) && !OPS.test(q) && !knownWord(q, WORDS)); if (!W.length || W.length > 3 || !e.empty || text.trim().split(/\s+/).length > 7 || /\b(you|your|i|my|me|we)\b/i.test(text)) return false;
    const hit = TABLES.filter(T => can(T.tab) && !['fleet', 'cost'].includes(T.id)).map(T => { let L = []; try { L = rowsOf(T).filter(r => W.every(q => r.z.includes(q))); } catch (x) { L = []; } return { T, L }; }).filter(q => q.L.length); if (!hit.length) return false;
    const a = hit.sort((x, y) => y.L.length - x.L.length)[0], s = a.L.slice().sort((x, y) => (y.d || 0) - (x.d || 0)); held = s.slice(0, 5).map(r => hold(a.T, r)); const h1 = held, o = C.openTab(a.T.tab);
    show({ title: `Records with "${W.join(' ')}"`, lead: hit.map(q => `${C.tabName(q.T.tab)} ${q.L.length}`).join(', '), table: { head: a.T.cols, rows: s.slice(0, 40).map(r => [{ f: r.open, text: r.machine }].concat(a.T.cells(r))) }, more: s.length - Math.min(40, s.length), say: [`"${W.join(' ')}" is in ${hit.map(q => `${q.L.length} ${q.T.many}`).join(', ')}. Latest:`, a.T.line(s[0]) + '.'], links: [[o.label, o.fn]], tabs: [a.T.tab], lines: s.slice(0, 40).map(a.T.line) }, { fn: 'find', sc: {} }); held = h1; last = null; return true;
  }
  // -> true when the question was about an item and has been answered.
  function item(text, last0) {
    const l = ' ' + text.toLowerCase() + ' ', tab = (TABW.find(q => q[1].test(l)) || [])[0], W = naming(contentWords(text), (TABW.find(q => q[1].test(l)) || [])[0]), ent = entities(text), known = !!(ent.groups.length || ent.sc.names || ent.sc.div || ent.sc.srden || ent.sc.type), few = l.trim().split(/\s+/).length <= 8;
    const give = (h, w, exact) => { sought = w; held = h; const r = found(h, w, exact, l); show(r, { fn: 'find', sc: {} }); last = null; return true; };
    // "It is in indent": the item asked just before, in the tab named now.
    if (tab && !W.length && sought && few && /\b(it|its|it's|that|this|there|check|see|look|try|in|under)\b/.test(l) && !/\b(this|last|next) (year|month|week|fy|quarter)\b/.test(l) && !/\b(how many|total|list|all|overdue|pending|expir\w*|value)\b/.test(l)) { let h = search(sought, tab); if (h.length) return give(h, sought, true); h = search(sought, tab, true); if (h.length) return give(h.slice(0, 8), sought, false); C.botSay(`There is no record of "${sought.join(' ')}" in ${C.tabName(tab)}. Please try another word from its description.`); return true; }
    // The records of one stage, or those that are late.
    if (tab && !W.length && can('indent') && DATA.indentPosition && !/how many|count|number of/.test(l)) {
      const G = [[/publish/, 'Tender to be Published'], [/finali[sz]/, 'Tender Under Finalisation'], [/pending receipt|po issued|to be received|awaited/, 'PO Issued Pending Receipt'], [/material received|received/, 'Material Received'], [/to be proposed|balance/, 'Balance Indents to be Proposed'], [/under process/, 'Indent Proposal Under Process']].find(q => q[0].test(l));
      if (G) { const h = records().filter(r => r.tab === 'indent' && r.stage === G[1]); if (h.length) { const r = found(h, [G[1]], true, l); r.title = `Indents: ${G[1]}`; r.say[0] = `${plural(h.length, 'indent')} at ${G[1]}.`; show(r, { fn: 'find', sc: {} }); last = null; return true; } }
      if (tab === 'indent' && /overdue|late|delay|passed|attention/.test(l)) { const A = DATA.indentPosition.attention || [], S1 = DATA.indentPosition.stages; if (A.length) { const T = A.map(a => { const [t, w] = String(a.text).split(/\s+—\s+(?=[^—]*$)/); return { t: t.trim(), w: (w || '').replace(/\.$/, ''), a }; }); show({ title: 'Indents that are late', lead: `${plural(A.length, 'indent')}, longest first. Click one to open it.`, table: { head: ['Record', 'Stage', 'Days', 'What is late'], rows: T.map(q => [{ f: () => S1[q.a.stageKey] ? openIpRowDrawer(q.a.stageKey, q.a.sno) : openIpStageDrawer(q.a.stageKey), text: q.t }, q.a.stageLabel, String(q.a.days), q.w]), num: [2] }, say: [`${plural(A.length, 'indent')} need attention.`].concat(T.slice(0, 3).map((q, i) => `${i + 1}. ${shortT(q.t, 80)}: ${q.w}.`)), tabs: ['indent'], lines: A.map(a => a.text) }, { fn: 'find', sc: {} }); last = null; return true; } }
    }
    if (!W.length) return false;
    if (!tab && !known && can('overview')) { const st = ((DATA.networkMap || {}).allStations || []).find(q => q.name && norm(q.name) === W.join(' ')); if (st) { const e = ((C.pack() || {}).stations || {})[st.code]; C.answer(e ? String(e.text).replace(st.code, `${st.name} (${st.code})`) : `No machine is at ${st.name} (${st.code}) in the latest Daily Progress.`, [C.map(st.code)]); return true; } }
    // Two or more words that together name an item in the lists.
    if (!tab && W.length > 1 && !known && !/\b(why|how|compare|which|worst|best|lowest|highest|trend)\b/.test(l)) { const h = search(W).filter(r => W.every(w => r.t.includes(w))); if (h.length && h.length <= 12) return give(h, W, true); }
    const ask = /\b(where|find|search|look(ing)? for|locate|status|position|stage|details?|is there|any|when|received|arriv\w*|reach\w*|deliver\w*|suppl\w*|bought|order(ed)?|came|come)\b/.test(l), place = known || (text.match(/\b[A-Z]{2,5}\b/g) || []).some(w => ((C.pack() || {}).stations || {})[w]);
    if (tab || ask || last0) {
      const own = W.filter(w => !/\d{3,}/.test(w) && !C.types().concat(Object.keys(C.typeAlias), ['ubl', 'sbc', 'mys', 'hubballi', 'hubli', 'bengaluru', 'bangalore', 'mysuru', 'mysore', 'den', 'sr']).some(t => t.toLowerCase() === w));
      if (tab === 'indent' && known && !own.length && ent.sc.names) { const num = W.filter(w => /\d{3,}/.test(w)), h = num.length ? search(num, tab) : []; if (h.length) return give(h, W, true); C.botSay(`No record in ${C.tabName(tab)} names ${ent.sc.names[0]}.`); const o = C.openTab(tab); C.showChips(['Indent position', `Where is ${ent.sc.names[0]}`], q => C.handle(q)); return true; }
      if (known && !own.length) return false;
      const titled = l1 => l1.filter(r => W.filter(w => r.t.includes(w) || r.t.replace(/ /g, '').includes(w) || r.t.split(' ').some(q => q.length > 3 && w.length > 3 && gap2(q, w) < 2)).length >= Math.ceil(W.length * 0.6));
      if (last0 && !tab) { const c = titled(search(W)); if (!c.length && W.length > 1) { const z = titled(search(W, null, true)); if (z.length && z.length <= 8) return give(z, W, false); } }
      const h = last0 && !tab ? titled(search(W)) : search(W, tab); if (h.length && h.length <= 40 ) return give(h, W, true);
      if (last0) { sought = W; return false; }
      if (ask && !place && (tab || !FIELD.test(l.replace(/\b(track|station|section|line|block|machine)s?\b/g, '')))) { const c = search(W, tab, true); if (c.length && c.length <= 8) return give(c, W, false); sought = W; const T = ['indent', 'tenders', 'actionplan53'].filter(t => can(t)); C.botSay(T.length ? `I could not find "${W.join(' ')}" in ${T.map(t => C.tabName(t)).join(', ').replace(/, ([^,]*)$/, ' or $1')}. Please try another word from its description, or a PO, tender or indent number.` : 'The tabs with such records are not switched on for your login.'); return true; }
    }
    return false;
  }

  // A question that needs more than a look-up, and that the fixed rules did not recognise.
  const deep = l => l.split(/\s+/).length >= 9 || /\b(why|explain|analy[sz]e|analysis|recommend|should|impact|likely|relationship|correlat|priorit|evaluate|assess|interpret|insight|observ)/.test(l);
  return {
    // -> true if the question is taken here. `other` runs the existing Assistant for the same text.
    take(text, other) {
      if (!ready()) return false;
      const t = tidy(text), l = t.toLowerCase();
      if (USAGE.test(l.trim())) { usage(); return true; }
      { const no = guard(t); if (no) { decline(no); return true; } }
      try { if (onHeld(t)) return true; const pq = prevQ; prevQ = null; if (camping(t) || others(t) || byTab(t, l) || again(t, pq) || ask1(t) || item(t)) return true; } catch (e) { if (window.console) console.warn('assistant search', e); }
      let p = null, x = []; try { x = strange(t); p = x.length > 3 ? null : read(t); } catch (e) { if (window.console) console.warn('assistant reading', e); return false; }
      if (p) { p.strange = x; if (run(p)) return true; }
      if (deep(l) && inField(t) && !/draft|message|presentation|where is|\bppt\b/.test(l)) { ask(t, () => other(false)); return true; }
      return false;
    },
    // Called when the existing Assistant has no answer.
    second(text, other) { if (!ready()) return false; try { if (item(tidy(text), true) || anywhere(tidy(text))) return true; } catch (e) { /* go on */ } if (!inField(text)) { if (vague(text)) { C.botSay('Please tell me which machine, item or topic you mean, for example "status of twin beam headlight" or "how is DUO 3324 performing".'); C.showChips(['What can I ask?', 'Machines needing attention', 'Indents overdue'], q => C.handle(q)); return true; } decline(AWAY); return true; } if (!SET.gemini) return false; ask(tidy(text), other); return true; },
    reset() { last = null; prevQ = null; sought = null; held = null; job++; thinking = null; flush(); el('saiSide').classList.remove('load'); }, think, type, busy, guard: t => ready() ? guard(t) : null, decline, start, place: toPane,
    test: { windowOf, read, mask, run, findings, plain, resolve, near, tidy, F, get last() { return last; }, set last(v) { last = v; } },
  };
})();
