// n8n Code node: "Build email" (workflow: Career Agent - event emails)
// Input : items from the Webhook node -> item.json.body = {event, occurred_at, user, data}
// Output: one item per email -> {from, to, subject, html}
// Items without a user email or with an unknown event are dropped (no error).

// ---- edit these two lines ----
const FROM = 'AI Career Agent <your.address@gmail.com>';   // must match your SMTP / Gmail account
const APP_URL = 'http://localhost:8501';                   // the Streamlit app link shown in emails

const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const list = (arr) => (arr && arr.length ? '<ul>' + arr.map((x) => `<li>${esc(x)}</li>`).join('') + '</ul>' : '<p style="color:#6b7280">None</p>');
const stat = (label, value) => `<td style="padding:10px 14px;background:#f3f4f6;border-radius:6px;text-align:center">
  <div style="font-size:22px;font-weight:bold;color:#111827">${esc(value ?? '-')}</div>
  <div style="font-size:12px;color:#6b7280">${esc(label)}</div></td>`;
const button = (text) => `<p style="margin:24px 0"><a href="${esc(APP_URL)}" style="background:#4f46e5;color:#fff;padding:10px 18px;border-radius:6px;text-decoration:none">${esc(text)}</a></p>`;
const layout = (title, inner) => `<div style="font-family:Arial,Helvetica,sans-serif;max-width:600px;margin:auto;color:#1f2937;line-height:1.5">
  <div style="background:#4f46e5;color:#fff;padding:16px 20px;border-radius:8px 8px 0 0"><b>🎯 AI Career &amp; Placement Agent</b></div>
  <div style="border:1px solid #e5e7eb;border-top:none;padding:20px;border-radius:0 0 8px 8px">
  <h2 style="margin-top:0">${esc(title)}</h2>${inner}
  <p style="font-size:12px;color:#9ca3af;margin-top:28px">You received this because you used the AI Career &amp; Placement Agent.</p></div></div>`;

function welcome(user) {
  return {
    subject: 'Welcome to AI Career & Placement Agent',
    html: layout(`Welcome, ${user.name || 'there'}!`, `
      <p>Your account is ready. Here is what the agents can do for you:</p>
      <ol><li>Analyse your resume and give it an ATS-style score</li>
      <li>Recommend roles and find matching jobs</li>
      <li>Show your skill gap and build a week-by-week roadmap</li>
      <li>Run mock interviews with instant feedback</li></ol>
      <p>Each time you finish an analysis or an interview, we'll email you a short report.</p>
      ${button('Upload your resume')}`),
  };
}

function careerReport(user, d) {
  const jobs = (d.top_jobs || []).map((j) => `<li>${j.url ? `<a href="${esc(j.url)}">${esc(j.title)}</a>` : esc(j.title)}${j.company ? ' — ' + esc(j.company) : ''}</li>`).join('');
  return {
    subject: `Your career report: ${d.target_role || 'results ready'}`,
    html: layout(`Hi ${user.name || d.student_name || 'there'}, your career report is ready`, `
      <table style="width:100%;border-spacing:8px"><tr>
        ${stat('Resume score', d.resume_score != null ? d.resume_score + '/100' : '-')}
        ${stat('Skill match', d.match_percent != null ? d.match_percent + '%' : '-')}
        ${stat('Best-fit role', d.target_role)}</tr></table>
      <h3>Skills to learn next</h3>${list(d.missing_skills)}
      <h3>Recommended roles</h3>${list(d.recommended_roles)}
      <h3>Top matching jobs</h3>${jobs ? '<ul>' + jobs + '</ul>' : '<p style="color:#6b7280">No jobs found this time.</p>'}
      ${d.summary ? `<h3>Advisor's summary</h3><p>${esc(d.summary).replace(/\n/g, '<br>')}</p>` : ''}
      ${button('Practise a mock interview')}`),
  };
}

function interviewReport(user, d) {
  const r = d.report || {};
  return {
    subject: `Mock interview feedback: ${r.overall_score ?? '-'}/100 (${d.role || 'interview'})`,
    html: layout(`Hi ${user.name || 'there'}, here's your interview feedback`, `
      <table style="width:100%;border-spacing:8px"><tr>
        ${stat('Overall score', r.overall_score != null ? r.overall_score + '/100' : '-')}
        ${stat('Verdict', r.verdict)}
        ${stat('Questions answered', d.answered)}</tr></table>
      <h3>Strong topics</h3>${list(r.strong_topics)}
      <h3>Topics to revise</h3>${list(r.weak_topics)}
      ${r.summary ? `<h3>Summary</h3><p>${esc(r.summary)}</p>` : ''}
      ${button('Try another interview')}`),
  };
}

const out = [];
for (const item of $input.all()) {
  const body = item.json.body || item.json;          // Webhook node puts the POST body in .body
  const user = body.user || {};
  if (!user.email) continue;                         // nobody to send to
  let mail = null;
  if (body.event === 'user.registered') mail = welcome(user);
  else if (body.event === 'analysis.completed') mail = careerReport(user, body.data || {});
  else if (body.event === 'interview.completed') mail = interviewReport(user, body.data || {});
  if (mail) out.push({ json: { from: FROM, to: user.email, event: body.event, ...mail } });
}
return out;
