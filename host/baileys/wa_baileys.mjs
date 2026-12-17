import makeWASocket, { useMultiFileAuthState, DisconnectReason, fetchLatestBaileysVersion, Browsers } from '@whiskeysockets/baileys';
import pino from 'pino';
import QRCode from 'qrcode';
import http from 'http';
import fs from 'fs';
import path from 'path';
import { handleExtra } from './wa_api.mjs';

import { buildMessage, checkAllowed, ROUTES } from './wa_api.mjs';

const HOME = path.dirname(new URL(import.meta.url).pathname);
const AUTH_DIR = path.join(HOME, 'auth');
const ALLOW_FILE = path.join(HOME, 'allow.json');
const QR_FILE = path.join(HOME, 'qr.png');
const MEDIA_DIR = path.join(HOME, 'media');
const PORT = parseInt(process.env.WA_BAILEYS_PORT || '8866', 10);
const INBOX_MAX = 200;

if (!fs.existsSync(MEDIA_DIR)) fs.mkdirSync(MEDIA_DIR, { mode: 0o700 });

let sock = null;
let status = { state: 'connecting', me: null, qrCount: 0, lastError: null };
let inbox = [];

const inbox = [];
const MAX_INBOX = 200;
const readIds = new Set();

function loadAllowlist() {
  try {
    if (fs.existsSync(ALLOW_FILE)) {
      return JSON.parse(fs.readFileSync(ALLOW_FILE, 'utf-8'));
    }
  } catch {}
  return [];
}

function appendInbox(msg) {
  inbox.push(msg);
  if (inbox.length > MAX_INBOX) inbox.shift();
}

function saveVoiceNote(buffer, id) {
  const file = path.join(MEDIA_DIR, `${id}.ogg`);
  fs.writeFileSync(file, buffer, { mode: 0o600 });
  return file;
}

function start() {
  useMultiFileAuthState(AUTH_DIR).then(async ({ state, saveCreds: saveCredsFn }) => {
    let version;
    try {
      version = (await fetchLatestBaileysVersion()).version;
    } catch {}

    sock = makeWASocket({
      version,
      logger: pino({ level: 'silent' }),
      printQRInTerminal: false,
      browser: process.env.WA_PAIR_PHONE ? Browsers.ubuntu('Chrome') : Browsers.macOS('Desktop'),
      markOnlineOnConnect: false,
      syncFullHistory: false,
      auth: state
    });

    sock.ev.on('creds.update', saveCredsFn);

    sock.ev.on('connection.update', async (update) => {
      const { connection, lastDisconnect, qr } = update;

      if (qr) {
        status.qrCount++;
        await QRCode.toFile(QR_FILE, qr, { width: 480 });
        if (status.qrCount > 60) {
          console.error('Too many QR codes generated');
          process.exit(3);
        }
        if (process.env.WA_PAIR_PHONE && !sock.authState.creds.registered && !status.pairCode) {
          try {
            status.pairCode = await sock.requestPairingCode(process.env.WA_PAIR_PHONE.replace(/\D/g, ''));
            fs.writeFileSync(path.join(HOME, 'pair.txt'), status.pairCode);
            console.log('PAIRING CODE ready');
          } catch (e) {
            status.lastError = String(e).slice(0, 120);
          }
        }
      }

      if (connection === 'open') {
        status = { state: 'open', me: sock.user.id, qrCount: status.qrCount, lastError: null };
        if (fs.existsSync(QR_FILE)) fs.unlinkSync(QR_FILE);
      }

      if (connection === 'close') {
        status.state = 'closed';
        const statusCode = lastDisconnect?.error?.output?.statusCode;
        if (statusCode === DisconnectReason.loggedOut) {
          console.error('Logged out');
          process.exit(4);
        }
        const delay = 3000 + Math.random() * 3000;
        setTimeout(start, delay);
      }
    });

    sock.ev.on('messages.upsert', async ({ messages, type }) => {
      if (type !== 'notify') return;
      for (const m of messages) {
        if (m.key.fromMe || !m.message) continue;
        let text = '';
        let voicePath = null;
        if (m.message.conversation) text = m.message.conversation;
        else if (m.message.extendedTextMessage?.text) text = m.message.extendedTextMessage.text;
        else if (m.message.imageMessage?.caption) text = m.message.imageMessage.caption;
        else if (m.message.audioMessage) {
          try {
            const buffer = await sock.downloadMediaMessage(m.message);
            text = '[voice note]';
            voicePath = saveVoiceNote(buffer, m.key.id);
          } catch {}
        }
        if (!text && !voicePath) continue;
        appendInbox({
          id: m.key.id,
          from: m.key.remoteJid,
          participant: m.key.participant,
          name: m.pushName,
          ts: m.messageTimestamp,
          text,
          voice: voicePath
        });
      }
    });
  });
}

import { buildMessage, checkAllowed, ROUTES } from './wa_api.mjs';

const server = http.createServer(async (req, res) => {
  if (req.headers['x-mgd'] !== '1') {
    res.writeHead(403, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify({ error: 'Forbidden' }));
  }

  const url = new URL(req.url, `http://localhost:${PORT}`);
  let rawBody = '';
  if (req.method === 'POST') { for await (const c of req) rawBody += c; }
  if (url.pathname !== '/status' && !(url.pathname === '/send' && !(rawBody.includes('"type"')))) {
    if (await handleExtra({ sock, status, allow: loadAllowlist, inboxFile: INBOX_FILE }, req, res, url, rawBody)) return;
  }

  // Validate route
  if (!ROUTES.includes(pathname)) {
    res.writeHead(404, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify({ error: 'Not found' }));
  }

  // GET /status
  if (req.method === 'GET' && pathname === '/status') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify(status));
  }

  if (req.method === 'GET' && url.pathname === '/inbox') {
    const since = url.searchParams.get('since');
    let idx = 0;
    if (since) {
      idx = inbox.findIndex(m => m.id === since);
      if (idx === -1) idx = 0;
      else idx += 1;
    }
    const messages = inbox.slice(idx).filter(m => !readIds.has(m.id));
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify({ messages }));
  }

  if (req.method === 'POST' && url.pathname === '/read') {
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', () => {
      try {
        const { ids } = JSON.parse(body);
        if (Array.isArray(ids)) ids.forEach(id => readIds.add(id));
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true }));
      } catch (e) {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
    return;
  }

  if (req.method === 'POST' && url.pathname === '/presence') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', async () => {
      try {
        const { jid, type } = JSON.parse(body);
        if (!['typing', 'recording', 'available'].includes(type)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Invalid presence type' }));
        }
        await sock.sendPresenceUpdate(type, jid);
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true }));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
    return;
  }

  if (req.method === 'GET' && url.pathname === '/groups') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }
    try {
      const groups = await sock.groupFetchAllParticipating();
      const list = Object.values(groups).map(g => ({
        id: g.id,
        subject: g.subject,
        participants: g.participants.map(p => p.id)
      }));
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ groups: list }));
    } catch (e) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: e.message }));
    }
    return;
  }

  if (req.method === 'POST' && url.pathname === '/media') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', async () => {
      try {
        const { id } = JSON.parse(body);
        if (!id) throw new Error('Missing id');
        const mediaDir = MEDIA_DIR;
        const files = fs.readdirSync(mediaDir).filter(f => f.startsWith(`${id}.`));
        if (!files.length) throw new Error('Media not found');
        const file = path.join(mediaDir, files[0]);
        if (!fs.existsSync(file)) throw new Error('Media not found');
        res.writeHead(200, { 'Content-Type': 'application/octet-stream' });
        res.end(fs.readFileSync(file));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
    return;
  }

  if (req.method === 'GET' && url.pathname === '/contacts') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }
    try {
      const list = Object.entries(sock.store.contacts || {}).map(([jid, c]) => ({
        jid,
        name: c.name || c.notify || jid
      }));
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ contacts: list }));
    } catch (e) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: e.message }));
    }
    return;
  }

  if (req.method === 'POST' && url.pathname === '/send') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }

    const body = rawBody;
    (async () => {
      try {
        const { to, kind, args } = JSON.parse(body);
        if (!to || !kind) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Missing to or kind' }));
        }

        if (['image', 'document', 'voice'].includes(kind) && !args?.buffer) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: `buffer required for ${kind}` }));
        }
        if (kind === 'text' && !args?.text) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'text required for text' }));
        }
        if (kind === 'edit' && (!args?.text || !args?.key)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'text and key required for edit' }));
        }
        if (kind === 'delete' && !args?.key) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'key required for delete' }));
        }
        if (kind === 'reaction' && (!args?.key || !args?.emoji)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'key and emoji required for reaction' }));
        }
        if (kind === 'poll' && (!args?.name || !args?.values)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'name and values required for poll' }));
        }
        if (kind === 'location' && (!args?.lat || args?.lon === undefined)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'lat and lon required for location' }));
        }

        const cleaned = to.replace(/\D/g, '');
        const isGroup = cleaned.length >= 10 || to.includes('-') || to.includes('@g.us');
        const jid = to.includes('@') ? to : `${cleaned}${isGroup ? '@g.us' : '@s.whatsapp.net'}`;
        const allowlist = loadAllowlist();
        if (!checkAllowed(jid, allowlist)) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Not allowed' }));
        }

        const message = buildMessage(kind, {
          ...args,
          buffer: args.buffer ? Buffer.from(args.buffer, 'base64') : undefined
        });

        await sock.presenceSubscribe(jid);
        await sock.sendPresenceUpdate('composing', jid);
        const delay = Math.min(5000, 600 + (args.text?.length || 0) * 35 + Math.random() * 600);
        await new Promise(r => setTimeout(r, delay));
        await sock.sendPresenceUpdate('paused', jid);
        const sent = await sock.sendMessage(jid, message);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true, id: sent?.key?.id, jid }));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    })();
    return;
  }
});

loadInbox();
server.on('error', (e) => {
  status.lastError = e.message;
  console.error('Server error:', e.message);
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`Listening on 127.0.0.1:${PORT}`);
});

start();

export { sock, status, server, inbox, readIds };