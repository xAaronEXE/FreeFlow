'use strict';

function csvCell(value) {
  let text = String(value == null ? '' : value);
  // Keep formula-like dictation and app names literal when opened in a spreadsheet.
  if (/^\s*[=+@-]|^[\t\r\n]/.test(text)) text = "'" + text;
  return /[",\n\r]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
}

function textWordCount(text) {
  return String(text || '').trim().split(/\s+/).filter(Boolean).length;
}

function buildHistoryCsv(entries) {
  const lines = ['Date,App,Inserted,Words,WPM,Speaking ms,Insert ms,Text'];
  entries.slice().reverse().forEach((e) => {
    const when = new Date((Number(e.ts) || 0) * 1000).toISOString();
    const words = Number(e.words) || textWordCount(e.text);
    lines.push([
      when, e.app || '', e.ok === false ? 'no' : 'yes', words, Number(e.wpm) || 0,
      Number(e.duration_ms) || 0, Number(e.latency_ms) || 0, e.text || '',
    ].map(csvCell).join(','));
  });
  return '\ufeff' + lines.join('\r\n') + '\r\n';
}

module.exports = { buildHistoryCsv };
