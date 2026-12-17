// Pure helpers + extra routes for the WhatsApp gateway. No baileys import at load time (lazy for media).
import fs from 'fs';

export const ROUTES = ['/status', '/send', '/inbox', '/read', '/presence', '/groups', '/media', '/contacts'];

// Multi-device JIDs ("123:5@s.whatsapp.net") match the plain JID; @lid and groups (@g.us) only match when listed as they are.
export function normJid(j) { return String(j || '').replace(/:\d+@/, '@'); }
export function checkAllowed(jid, allow) { const n = normJid(jid); return Array.isArray(allow) && allow.some(a => normJid(a) === n); }

// Returns the content for sock.sendMessage(jid, content, {quoted}); `quoted` is carried on the object and must be split off by the caller.
export function buildMessage(type, p = {}) {
  const q = p.quoted ? { quoted: p.quoted } : {};
  switch (type) {
    case 'text': return { text: String(p.text ?? ''), ...q };
    case 'reaction': return { react: { key: p.key, text: p.emoji ?? '' } };
    case 'voice': return { audio: p.buffer, ptt: true, mimetype: 'audio/ogg; codecs=opus', ...q };
    case 'image': return { image: p.buffer, caption: p.caption ?? '', ...q };
    case 'document': return { document: p.buffer, fileName: p.fileName, mimetype: p.mimetype || 'application/octet-stream', caption: p.caption, ...q };
    case 'poll': return { poll: { name: p.name, values: p.values, selectableCount: p.selectableCount || 1 } };
    case 'location': return { location: { degreesLatitude: p.lat, degreesLongitude: p.lon, name: p.name } };
    case 'edit': return { text: String(p.text ?? ''), edit: p.key };
    case 'delete': return { delete: p.key };
    default: throw new Error('unknown message type: ' + type);
  }
}

const J = (res, code, o) => { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(o)); return true; };

// Handles every route except /status and plain-text /send. Returns true when it answered.
export async function handleExtra({ sock, status, allow, inboxFile }, req, res, url, body) {
  const p = url.pathname, post = req.method === 'POST';
  if (p === '/inbox' && req.method === 'GET') {
    const since = parseInt(url.searchParams.get('since') || '0', 10), limit = Math.min(500, parseInt(url.searchParams.get('limit') || '100', 10));
    let rows = [];
    try { rows = fs.readFileSync(inboxFile, 'utf-8').split('\n').filter(Boolean).map(l => JSON.parse(l)); } catch {}
    return J(res, 200, { messages: rows.filter(r => Number(r.ts || 0) > since && checkAllowed(r.from, allow())).slice(-limit) });
  }
  if (p === '/contacts' && req.method === 'GET') return J(res, 200, { allowed: allow() });
  if (!['/send', '/read', '/presence', '/groups', '/media'].includes(p)) return false;
  if (status.state !== 'open') return J(res, 409, { error: 'Not connected' });
  try {
    if (p === '/groups' && req.method === 'GET') {
      const g = await sock.groupFetchAllParticipating();
      return J(res, 200, { groups: Object.values(g).filter(x => checkAllowed(x.id, allow())).map(x => ({ id: x.id, subject: x.subject, size: x.participants?.length })) });
    }
    if (!post) return false;
    const b = JSON.parse(body || '{}');
    const jid = b.to ? (String(b.to).includes('@') ? b.to : `${String(b.to).replace(/\D/g, '')}@s.whatsapp.net`) : null;
    if (!jid || !checkAllowed(jid, allow())) return J(res, 403, { error: 'Not allowed' });
    if (p === '/read') { await sock.readMessages(b.keys || []); return J(res, 200, { ok: true }); }
    if (p === '/presence') { await sock.sendPresenceUpdate(b.type || 'composing', jid); return J(res, 200, { ok: true }); }
    if (p === '/media') {
      const { downloadMediaMessage } = await import('@whiskeysockets/baileys');
      const buf = await downloadMediaMessage(b.message, 'buffer', {});
      if (buf.length > 16e6) return J(res, 413, { error: 'too large' });
      return J(res, 200, { base64: buf.toString('base64'), bytes: buf.length });
    }
    if (p === '/send' && b.type) {
      if (b.base64) b.buffer = Buffer.from(b.base64, 'base64');
      const { quoted, ...content } = buildMessage(b.type, b);
      const sent = await sock.sendMessage(jid, content, quoted ? { quoted } : undefined);
      return J(res, 200, { ok: true, id: sent?.key?.id, jid });
    }
    return false;
  } catch (e) { return J(res, 500, { error: e.message }); }
}
