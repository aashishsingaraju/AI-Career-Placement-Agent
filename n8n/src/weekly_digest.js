// n8n Code node: "Build digest emails" (workflow: Career Agent - weekly digest)
// Input : one item from the HTTP Request node -> GET /reports/weekly
//         {period_start, period_end, users: [{user, analyses, interviews_completed, ...}]}
// Output: one item per active user -> {from, to, subject, html}

// ---- edit these two lines ----
const FROM = 'AI Career Agent <your.address@gmail.com>';   // must match your SMTP / Gmail account
const APP_URL = 'http://localhost:8501';                   // the Streamlit app link shown in emails

const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const row = (label, value) => `<tr><td style="padding:6px 10px;color:#6b7280">${esc(label)}</td><td style="padding:6px 10px;font-weight:bold">${esc(value ?? '-')}</td></tr>`;

const out = [];
for (const item of $input.all()) {
  const report = item.json || {};
  const day = (iso) => (iso || '').slice(0, 10);
  for (const u of report.users || []) {
    const user = u.user || {};
    if (!user.email) continue;
    const tips = [];
    if (!u.interviews_completed) tips.push('Finish at least one mock interview this week.');
    if ((u.weak_topics || []).length) tips.push('Revise: ' + u.weak_topics.join(', ') + '.');
    if (u.latest_match_percent != null && u.latest_match_percent < 70) tips.push('Work through the next week of your roadmap to raise your skill match.');
    if (!tips.length) tips.push('Great work — keep the streak going!');
    const html = `<div style="font-family:Arial,Helvetica,sans-serif;max-width:600px;margin:auto;color:#1f2937;line-height:1.5">
      <div style="background:#4f46e5;color:#fff;padding:16px 20px;border-radius:8px 8px 0 0"><b>🎯 Your weekly placement-prep digest</b></div>
      <div style="border:1px solid #e5e7eb;border-top:none;padding:20px;border-radius:0 0 8px 8px">
      <p>Hi ${esc(user.name || 'there')}, here's your progress from ${esc(day(report.period_start))} to ${esc(day(report.period_end))}.</p>
      <table style="border-collapse:collapse;width:100%">
        ${row('Resume analyses', u.analyses)}
        ${row('Mock interviews completed', u.interviews_completed)}
        ${row('Target role', u.latest_target_role)}
        ${row('Latest skill match', u.latest_match_percent != null ? u.latest_match_percent + '%' : null)}
        ${row('Latest resume score', u.latest_resume_score != null ? u.latest_resume_score + '/100' : null)}
        ${row('Average interview score', u.average_interview_score != null ? u.average_interview_score + '/100' : null)}
      </table>
      <h3>Focus for next week</h3><ul>${tips.map((t) => `<li>${esc(t)}</li>`).join('')}</ul>
      <p style="margin:24px 0"><a href="${esc(APP_URL)}" style="background:#4f46e5;color:#fff;padding:10px 18px;border-radius:6px;text-decoration:none">Open the app</a></p>
      </div></div>`;
    out.push({ json: { from: FROM, to: user.email, subject: 'Your weekly placement-prep digest', html } });
  }
}
return out;
