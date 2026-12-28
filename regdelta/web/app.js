const view = document.getElementById('view');
const state = { severity: '', q: '', reviewStatus: 'pending' };

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtDate = (d) => d ? new Date(d + (d.length === 10 ? 'T00:00:00Z' : '')).toLocaleDateString('en-GB', { day:'2-digit', month:'short', year:'numeric' }) : '—';
const api = async (path, opts) => {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
};

function sev(s) { return `<span class="sev ${esc(s)}">${esc(s || 'low')}</span>`; }
function tags(list) { return (list || []).map(t => `<span class="tag">${esc(t)}</span>`).join(''); }

async function route() {
  const hash = location.hash.replace(/^#\/?/, '') || 'overview';
  const [page, id] = hash.split('/');
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('active', a.dataset.route === page));
  view.innerHTML = '<div class="loading">Loading…</div>';
  try {
    if (page === 'overview') return renderOverview();
    if (page === 'feed') return renderFeed();
    if (page === 'review') return renderReview();
    if (page === 'proposal') return renderProposal(id);
    if (page === 'doc') return renderDoc(id);
    if (page === 'policies') return renderPolicies();
    if (page === 'policy') return renderPolicy(id);
    if (page === 'audit') return renderAudit();
    view.innerHTML = '<div class="empty">Not found.</div>';
  } catch (err) {
    view.innerHTML = `<div class="panel"><h3>Error</h3><p class="section-body">${esc(err.message)}</p></div>`;
  }
}

async function refreshBadge() {
  const { proposals } = await api('/api/proposals?status=pending');
  const b = document.getElementById('pendingBadge');
  if (b) b.textContent = proposals.length || '';
}

async function renderOverview() {
  const d = await api('/api/overview');
  const c = d.counts;
  const total = Object.values(d.severity).reduce((a, b) => a + b, 0) || 1;
  const sevBar = ['critical','high','medium','low'].map(k => {
    const w = ((d.severity[k] || 0) / total * 100).toFixed(1);
    return `<span style="width:${w}%;background:var(--${k === 'critical' ? 'crit' : k === 'high' ? 'high' : k === 'medium' ? 'med' : 'low'})" title="${k}: ${d.severity[k] || 0}"></span>`;
  }).join('');
  view.innerHTML = `
    <div class="eyebrow">Regulatory change desk</div>
    <h1>What changed, and which policy it breaks.</h1>
    <p class="sub">Regdelta reads new US banking rules, pulls out the operative obligations and threshold moves, then drafts the amendment each internal policy needs — with the citation attached and a review step before anything is applied.</p>
    <div class="kpis">
      <div class="kpi"><div class="n">${c.rules + c.proposed_rules}</div><div class="l">Rules in the feed</div><div class="h">${c.rules} final · ${c.proposed_rules} proposed</div></div>
      <div class="kpi"><div class="n">${c.obligations}</div><div class="l">Obligations extracted</div><div class="h">must / shall / prohibited</div></div>
      <div class="kpi"><div class="n">${c.impacts}</div><div class="l">Policy sections impacted</div><div class="h">${c.policies} policies monitored</div></div>
      <div class="kpi"><div class="n">${c.pending}</div><div class="l">Amendments awaiting review</div><div class="h">${c.accepted} applied</div></div>
    </div>
    <div class="grid2">
      <div class="panel">
        <h3>Latest changes</h3>
        <table>
          <thead><tr><th>Published</th><th>Rule</th><th>Agency</th><th class="num">Impacts</th><th class="num">Drafts</th></tr></thead>
          <tbody>${d.recent.map(r => `
            <tr onclick="location.hash='#/doc/${r.id}'" style="cursor:pointer">
              <td class="mono">${esc(fmtDate(r.published_at))}</td>
              <td><div class="doc-title">${esc(r.title)}</div><div class="meta">${esc(r.doc_number)} · ${sev(r.severity)}</div></td>
              <td>${esc(r.agency || '—')}</td>
              <td class="num">${r.impact_count}</td>
              <td class="num">${r.pending_count}</td>
            </tr>`).join('')}</tbody>
        </table>
      </div>
      <div>
        <div class="panel">
          <h3>Feed by severity</h3>
          <div class="bar">${sevBar}</div>
          <div class="legend">
            <span><i style="background:var(--crit)"></i>critical ${d.severity.critical || 0}</span>
            <span><i style="background:var(--high)"></i>high ${d.severity.high || 0}</span>
            <span><i style="background:var(--med)"></i>medium ${d.severity.medium || 0}</span>
            <span><i style="background:var(--low)"></i>low ${d.severity.low || 0}</span>
          </div>
        </div>
        <div class="panel">
          <h3>Areas touched</h3>
          ${d.areas.map(a => `<div class="row" style="justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--rule)"><span class="mono">${esc(a.area)}</span><span class="mono">${a.c}</span></div>`).join('') || '<div class="empty">No areas yet.</div>'}
        </div>
        <div class="panel">
          <h3>Audit chain</h3>
          <div class="row"><span class="mono">${d.audit.entries} entries</span><span class="spacer"></span>${d.audit.ok ? '<span class="sev low" style="color:var(--ok)">chain intact</span>' : '<span class="sev critical">chain broken</span>'}</div>
          <p class="meta" style="margin-top:8px">Every ingest, match, draft and decision is hash-chained. <a href="#/audit">Inspect the trail</a>.</p>
        </div>
      </div>
    </div>`;
}

async function renderFeed() {
  const params = new URLSearchParams();
  if (state.q) params.set('q', state.q);
  if (state.severity) params.set('severity', state.severity);
  const d = await api('/api/documents?' + params.toString());
  view.innerHTML = `
    <div class="eyebrow">Change feed</div>
    <h1>Rules published by the banking regulators</h1>
    <p class="sub">Pulled from the Federal Register API. Each row is analysed on arrival: obligations, CFR amendments, threshold moves and the policy sections they touch.</p>
    <div class="row" style="margin-bottom:14px">
      <input type="search" id="q" placeholder="Search title, abstract, document number" value="${esc(state.q)}">
      <div class="chips" style="margin:0">
        ${['','critical','high','medium','low'].map(s => `<button class="chip ${state.severity === s ? 'on' : ''}" data-sev="${s}">${s || 'all'}</button>`).join('')}
      </div>
      <span class="spacer"></span>
      <span class="mono" style="color:var(--muted)">${d.count} documents</span>
    </div>
    <div class="panel" style="padding:0">
      <table>
        <thead><tr><th>Published</th><th>Document</th><th>Agency</th><th>Type</th><th>Severity</th><th class="num">Impacts</th><th class="num">Drafts</th></tr></thead>
        <tbody>${d.documents.map(r => `
          <tr onclick="location.hash='#/doc/${r.id}'" style="cursor:pointer">
            <td class="mono">${esc(fmtDate(r.published_at))}</td>
            <td><div class="doc-title">${esc(r.title)}</div><div class="meta">${esc(r.doc_number)} ${tags(r.areas).slice(0, 160)}</div></td>
            <td>${esc(r.agency || '—')}</td>
            <td>${esc(r.doc_type)}</td>
            <td>${sev(r.severity)}</td>
            <td class="num">${r.impact_count}</td>
            <td class="num">${r.pending_count}</td>
          </tr>`).join('') || '<tr><td colspan="7" class="empty">No documents match.</td></tr>'}</tbody>
      </table>
    </div>`;
  const input = document.getElementById('q');
  input.addEventListener('keydown', e => { if (e.key === 'Enter') { state.q = input.value.trim(); renderFeed(); } });
  document.querySelectorAll('[data-sev]').forEach(b => b.addEventListener('click', () => { state.severity = b.dataset.sev; renderFeed(); }));
}

async function renderDoc(id) {
  const d = await api(`/api/documents/${id}`);
  const reg = d.obligations.filter(o => o.in_regulatory_text);
  const pre = d.obligations.filter(o => !o.in_regulatory_text);
  view.innerHTML = `
    <div class="crumbs"><a href="#/feed">Change feed</a> / ${esc(d.doc_number)}</div>
    <div class="row" style="align-items:flex-start">
      <div style="flex:1">
        <h1 style="max-width:34ch">${esc(d.title)}</h1>
        <div class="row" style="margin:10px 0 4px">${sev(d.severity)} ${tags(d.areas)}</div>
      </div>
      <a class="btn" href="${esc(d.html_url)}" target="_blank" rel="noopener">Federal Register ↗</a>
      <a class="btn" href="/api/documents/${d.id}/evidence" target="_blank">Evidence pack</a>
    </div>
    <div class="panel" style="margin-top:18px">
      <dl class="kv">
        <dt>Agency</dt><dd>${esc(d.agency || '—')}</dd>
        <dt>Type</dt><dd>${esc(d.doc_type)}</dd>
        <dt>Published</dt><dd>${esc(fmtDate(d.published_at))}</dd>
        <dt>Effective</dt><dd>${esc(d.effective_on || 'not stated in the text')}</dd>
        <dt>Abstract</dt><dd>${esc(d.abstract || '—')}</dd>
      </dl>
    </div>
    <h2>What the rule changes</h2>
    <div class="grid2">
      <div class="panel">
        <h3>CFR amendments (${d.amendments.length})</h3>
        ${d.amendments.map(a => `
          <div style="padding:9px 0;border-bottom:1px solid var(--rule)">
            <div class="mono">§ ${esc(a.section)} · ${esc(a.action)}</div>
            <div class="meta">${esc((a.instruction || '').slice(0, 340))}</div>
          </div>`).join('') || '<div class="empty">No amendatory instructions parsed from this document.</div>'}
      </div>
      <div class="panel">
        <h3>Threshold moves (${d.thresholds.length})</h3>
        ${d.thresholds.map(t => `
          <div style="padding:9px 0;border-bottom:1px solid var(--rule)">
            <div class="mono">${esc(t.from_label)} → ${esc(t.to_label)}</div>
            <div class="meta">${esc((t.text || '').slice(0, 240))}</div>
          </div>`).join('') || '<div class="empty">No numeric threshold change detected.</div>'}
      </div>
    </div>
    <h2>Obligations</h2>
    <div class="panel" style="padding:0">
      <table>
        <thead><tr><th>Kind</th><th>Requirement</th><th>Citation</th><th>Source</th></tr></thead>
        <tbody>${[...reg, ...pre].slice(0, 40).map(o => `
          <tr>
            <td><span class="tag">${esc(o.kind)}</span></td>
            <td>${esc(o.text)}</td>
            <td class="mono">${esc(o.citation)}</td>
            <td class="meta">${o.in_regulatory_text ? 'regulatory text' : 'preamble'}</td>
          </tr>`).join('') || '<tr><td colspan="4" class="empty">No operative obligations found.</td></tr>'}</tbody>
      </table>
    </div>
    <h2>Policy impact</h2>
    ${d.impacts.map(i => `
      <div class="panel">
        <div class="row">
          <div><div class="doc-title">§${esc(i.number)} ${esc(i.heading)}</div>
          <div class="meta">${esc(i.policy_title)} · confidence ${esc(i.confidence)} · score ${i.score}</div></div>
          <span class="spacer"></span>
          ${i.status === 'addressed' ? '<span class="sev low" style="color:var(--ok)">addressed</span>' : i.status === 'dismissed' ? '<span class="meta">dismissed</span>' : '<span class="sev high">open</span>'}
        </div>
        <div class="quote">${esc(i.rationale)}</div>
        <div class="row">${(i.signals || []).map(s => `<span class="tag">${esc(s.type)} +${s.weight}</span>`).join('')}</div>
      </div>`).join('') || '<div class="empty">No policy section matched this rule.</div>'}
    <h2>Drafted amendments</h2>
    ${d.proposals.map(p => `
      <div class="item" onclick="location.hash='#/proposal/${p.id}'">
        <div class="t">${esc(p.title)}</div>
        <div class="m">${esc(p.kind)} · ${esc(p.confidence)} confidence · ${esc(p.status)}</div>
      </div>`).join('') || '<div class="empty">Nothing drafted for this rule yet.</div>'}`;
}

async function renderReview() {
  const d = await api(`/api/proposals?status=${state.reviewStatus}`);
  view.innerHTML = `
    <div class="eyebrow">Review queue</div>
    <h1>Drafted amendments</h1>
    <p class="sub">Each draft is generated from the rule's own words. Accept applies it to the policy, bumps the version and writes the audit entry. Reject keeps the reasoning on file.</p>
    <div class="chips">${['pending','accepted','rejected','all'].map(s => `<button class="chip ${state.reviewStatus === s ? 'on' : ''}" data-st="${s}">${s}</button>`).join('')}</div>
    <div class="panel" style="padding:0">
      <table>
        <thead><tr><th>Draft</th><th>Policy</th><th>Rule</th><th>Confidence</th><th>Status</th></tr></thead>
        <tbody>${d.proposals.map(p => `
          <tr onclick="location.hash='#/proposal/${p.id}'" style="cursor:pointer">
            <td><div class="doc-title">${esc(p.title)}</div><div class="meta">${esc(p.kind)}</div></td>
            <td>${esc(p.policy_title || 'New policy needed')}<div class="meta">§${esc(p.section_number || '—')} ${esc(p.section_heading || '')}</div></td>
            <td class="mono">${esc(p.doc_number)}<div class="meta">${sev(p.severity)}</div></td>
            <td>${esc(p.confidence)}</td>
            <td>${esc(p.status)}</td>
          </tr>`).join('') || '<tr><td colspan="5" class="empty">Nothing here.</td></tr>'}</tbody>
      </table>
    </div>`;
  document.querySelectorAll('[data-st]').forEach(b => b.addEventListener('click', () => { state.reviewStatus = b.dataset.st; renderReview(); }));
}

function diffHtml(diff) {
  return (diff || '').split('\n').map(line => {
    if (line.startsWith('+++') || line.startsWith('---')) return `<div class="hunk">${esc(line)}</div>`;
    if (line.startsWith('@@')) return `<div class="hunk">${esc(line)}</div>`;
    if (line.startsWith('+')) return `<div class="add">${esc(line)}</div>`;
    if (line.startsWith('-')) return `<div class="del">${esc(line)}</div>`;
    return `<div>${esc(line)}</div>`;
  }).join('');
}

async function renderProposal(id) {
  const p = await api(`/api/proposals/${id}`);
  const doc = p.document || {};
  const section = p.section;
  view.innerHTML = `
    <div class="crumbs"><a href="#/review">Review queue</a> / draft ${p.id}</div>
    <div class="row" style="align-items:flex-start">
      <div style="flex:1">
        <h1 style="max-width:36ch">${esc(p.title)}</h1>
        <div class="row" style="margin-top:8px">
          <span class="tag">${esc(p.kind)}</span><span class="tag">${esc(p.confidence)} confidence</span>
          <span class="tag">${esc(p.status)}</span>
        </div>
      </div>
    </div>
    ${p.status !== 'pending' ? `<div class="notice">This draft was ${esc(p.status)} by ${esc(p.reviewer || 'an analyst')}${p.applied_version ? ` · policy now at v${p.applied_version}` : ''}.${p.comment ? ' Comment: ' + esc(p.comment) : ''}</div>` : ''}
    <div class="grid2" style="margin-top:18px">
      <div>
        <div class="panel">
          <h3>Proposed change${section ? ` · ${esc(section.policy_title)} §${esc(section.number)}` : ' · new policy section'}</h3>
          <div class="diff">${diffHtml(p.diff)}</div>
        </div>
        ${p.status === 'pending' ? `
        <div class="panel">
          <h3>Edit before applying</h3>
          <textarea id="edited">${esc(p.after_text || '')}</textarea>
          <div class="row" style="margin-top:10px">
            <input type="text" id="reviewer" placeholder="Your name" value="compliance.analyst" style="min-width:180px">
            <input type="text" id="comment" placeholder="Review note (optional)" style="min-width:260px">
          </div>
          <div class="row" style="margin-top:12px">
            <button class="btn primary" id="accept">Accept and apply</button>
            <button class="btn danger" id="reject">Reject</button>
          </div>
        </div>` : ''}
      </div>
      <div>
        <div class="panel">
          <h3>Why this fired</h3>
          <div class="quote">${esc(p.rationale)}</div>
          ${(p.impact && p.impact.signals || []).map(s => `<div style="padding:7px 0;border-bottom:1px solid var(--rule)"><div class="mono">${esc(s.type)} · weight ${s.weight}</div><div class="meta">${esc(s.detail)}</div></div>`).join('')}
        </div>
        <div class="panel">
          <h3>Source rule</h3>
          <div class="doc-title">${esc(doc.title)}</div>
          <div class="meta">${esc(doc.doc_number)} · ${esc(doc.agency)} · published ${esc(fmtDate(doc.published_at))} · effective ${esc(doc.effective_on || 'not stated')}</div>
          ${doc.html_url ? `<p><a href="${esc(doc.html_url)}" target="_blank" rel="noopener">Open the Federal Register notice ↗</a></p>` : ''}
          <h3 style="margin-top:16px">Operative text</h3>
          ${(doc.obligations || []).slice(0, 3).map(o => `<div class="quote" style="font-size:12.5px">${esc(o.text)}<div class="meta mono" style="margin-top:4px">${esc(o.citation)} · ${esc(o.kind)}</div></div>`).join('') || '<div class="empty">No obligation text extracted.</div>'}
        </div>
        ${section ? `<div class="panel"><h3>Current policy text</h3><div class="section-body">${esc(section.body)}</div></div>` : ''}
      </div>
    </div>`;
  const accept = document.getElementById('accept');
  if (accept) {
    accept.onclick = async () => {
      accept.disabled = true;
      await api(`/api/proposals/${p.id}/decision`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          decision: 'accept',
          reviewer: document.getElementById('reviewer').value.trim() || 'compliance.analyst',
          comment: document.getElementById('comment').value.trim(),
          edited_text: document.getElementById('edited').value,
        }),
      });
      await refreshBadge();
      renderProposal(id);
    };
    document.getElementById('reject').onclick = async () => {
      await api(`/api/proposals/${p.id}/decision`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          decision: 'reject',
          reviewer: document.getElementById('reviewer').value.trim() || 'compliance.analyst',
          comment: document.getElementById('comment').value.trim(),
        }),
      });
      await refreshBadge();
      renderProposal(id);
    };
  }
}

async function renderPolicies() {
  const d = await api('/api/policies');
  view.innerHTML = `
    <div class="eyebrow">Policy library</div>
    <h1>Internal policies under monitoring</h1>
    <p class="sub">The seed library is a realistic mid-size bank set: seven policies, ${d.policies.reduce((a, p) => a + p.sections, 0)} numbered sections, each tagged with the compliance areas it owns.</p>
    <div class="panel" style="padding:0">
      <table>
        <thead><tr><th>Policy</th><th>Owner</th><th class="num">Sections</th><th class="num">Impacts</th><th class="num">Pending</th><th class="num">Version</th></tr></thead>
        <tbody>${d.policies.map(p => `
          <tr onclick="location.hash='#/policy/${p.id}'" style="cursor:pointer">
            <td><div class="doc-title">${esc(p.title)}</div><div class="meta mono">${esc(p.key)}</div></td>
            <td>${esc(p.owner || '—')}</td>
            <td class="num">${p.sections}</td>
            <td class="num">${p.impacts}</td>
            <td class="num">${p.pending}</td>
            <td class="num">v${p.version}</td>
          </tr>`).join('')}</tbody>
      </table>
    </div>`;
}

async function renderPolicy(id) {
  const p = await api(`/api/policies/${id}`);
  view.innerHTML = `
    <div class="crumbs"><a href="#/policies">Policy library</a> / ${esc(p.key)}</div>
    <div class="row" style="align-items:flex-start">
      <div style="flex:1"><h1>${esc(p.title)}</h1>
      <div class="meta">Owner: ${esc(p.owner || '—')} · version ${p.version} · updated ${esc(fmtDate((p.updated_at || '').slice(0,10)))}</div></div>
    </div>
    ${p.sections.map(s => `
      <div class="panel">
        <div class="row"><div class="doc-title">§${esc(s.number)} ${esc(s.heading)}</div><span class="spacer"></span>${(s.proposals || []).filter(x => x.status === 'pending').length ? `<span class="sev high">${s.proposals.filter(x => x.status === 'pending').length} draft</span>` : ''}</div>
        <div class="section-body" style="margin-top:10px">${esc(s.body)}</div>
        <div class="row" style="margin-top:10px">${tags(s.tags)}</div>
        ${(s.proposals || []).map(x => `<div class="item" onclick="location.hash='#/proposal/${x.id}'"><div class="t">${esc(x.title)}</div><div class="m">${esc(x.kind)} · ${esc(x.status)}</div></div>`).join('')}
      </div>`).join('')}
    <h2>Version history</h2>
    <div class="panel" style="padding:0">
      <table><thead><tr><th>Version</th><th>Note</th><th>When</th></tr></thead>
      <tbody>${p.versions.map(v => `<tr><td class="mono">v${v.version}</td><td>${esc(v.note)}</td><td class="mono">${esc(v.created_at)}</td></tr>`).join('') || '<tr><td colspan="3" class="empty">No applied amendments yet.</td></tr>'}</tbody></table>
    </div>`;
}

async function renderAudit() {
  const d = await api('/api/audit');
  view.innerHTML = `
    <div class="eyebrow">Audit trail</div>
    <h1>Every action, hash-chained</h1>
    <p class="sub">Each entry hashes the previous one, so a deleted or edited record breaks the chain. This is the artefact an examiner asks for.</p>
    <div class="panel"><div class="row"><span class="mono">${d.chain.entries} entries</span><span class="spacer"></span>${d.chain.ok ? '<span class="sev low" style="color:var(--ok)">chain intact</span>' : `<span class="sev critical">chain broken at ${d.chain.broken_at}</span>`}</div>
    <div class="meta mono" style="margin-top:6px;word-break:break-all">head ${esc((d.chain.head || '').slice(0, 64))}…</div></div>
    <div class="panel" style="padding:0">
      <table><thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Entity</th><th>Hash</th></tr></thead>
      <tbody>${d.entries.map(e => `<tr><td class="mono">${esc(e.ts)}</td><td>${esc(e.actor)}</td><td>${esc(e.action)}</td><td class="mono">${esc(e.entity)}</td><td class="mono chain">${esc((e.hash || '').slice(0, 16))}…</td></tr>`).join('')}</tbody></table>
    </div>`;
}

window.addEventListener('hashchange', route);
route();
refreshBadge();
