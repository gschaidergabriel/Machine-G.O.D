import makeWASocket, { useMultiFileAuthState, DisconnectReason, fetchLatestBaileysVersion, Browsers } from '@whiskeysockets/baileys';
import pino from 'pino';
import QRCode from 'qrcode';
import http from 'http';
import fs from 'fs';
import path from 'path';
import { URL } from 'url';

const HOME = path.dirname(new URL(import.meta.url).pathname);
const AUTH_DIR = path.join(HOME, 'auth');
const INBOX_FILE = path.join(HOME, 'inbox.jsonl');
const ALLOW_FILE = path.join(HOME, 'allow.json');
const QR_FILE = path.join(HOME, 'qr.png');
const MEDIA_DIR = path.join(HOME, 'media');
const PORT = parseInt(process.env.WA_BAILEYS_PORT || '8866', 10);
const INBOX_MAX = 200;

let sock = null;
let status = { state: 'connecting', me: null, qrCount: 0, lastError: null };
let inbox = [];

function loadAllowlist() {
  try {
    if (fs.existsSync(ALLOW_FILE)) {
      return JSON.parse(fs.readFileSync(ALLOW_FILE, 'utf-8'));
    }
  } catch {}
  return [];
}

function saveInbox() {
  if (!fs.existsSync(HOME)) fs.mkdirSync(HOME, { recursive: true });
  const lines = inbox.slice(-INBOX_MAX).map(m => JSON.stringify(m)).join('\n');
  if (lines) {
    fs.writeFileSync(INBOX_FILE, lines + '\n');
  } else {
    fs.writeFileSync(INBOX_FILE, '');
  }
}

function addToInbox(msg) {
  const entry = {
    id: msg.key.id,
    from: msg.key.remoteJid,
    participant: msg.key.participant,
    name: msg.pushName,
    ts: msg.messageTimestamp,
    read: false
  };
  if (msg.message.conversation) entry.text = msg.message.conversation;
  else if (msg.message.extendedTextMessage?.text) entry.text = msg.message.extendedTextMessage.text;
  else if (msg.message.imageMessage?.caption) entry.text = msg.message.imageMessage.caption;
  inbox.push(entry);
  if (inbox.length > INBOX_MAX) inbox.shift();
  saveInbox();
}

function isGroupJid(jid) {
  if (!jid) return false;
  // Strip multi-device suffix (:<num>) for group detection
  const base = jid.replace(/:\d+$/, '');
  return base.endsWith('@g.us');
}

function loadInbox() {
  try {
    if (fs.existsSync(INBOX_FILE)) {
      const data = fs.readFileSync(INBOX_FILE, 'utf-8').trim();
      if (data) inbox = data.split('\n').map(l => JSON.parse(l));
      else inbox = [];
    }
  } catch {}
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

    sock.ev.on('messages.upsert', ({ messages, type }) => {
      if (type !== 'notify') return;
      for (const m of messages) {
        if (m.key.fromMe || !m.message) continue;
        addToInbox(m);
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
  const pathname = url.pathname;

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

  // GET /inbox?since=ID
  if (req.method === 'GET' && pathname === '/inbox') {
    const since = url.searchParams.get('since');
    let result = inbox.filter(m => !m.read);
    if (since) {
      result = result.filter(m => m.id > since);
    }
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify(result));
  }

  // POST /read
  if (req.method === 'POST' && pathname === '/read') {
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', () => {
      try {
        const { id } = JSON.parse(body);
        const msg = inbox.find(m => m.id === id);
        if (msg) {
          msg.read = true;
          saveInbox();
        }
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true }));
      } catch {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Invalid request' }));
      }
    });
    return;
  }

  // POST /presence
  if (req.method === 'POST' && pathname === '/presence') {
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', async () => {
      if (status.state !== 'open') {
        res.writeHead(409, { 'Content-Type': 'application/json' });
        return res.end(JSON.stringify({ error: 'Not connected' }));
      }
      try {
        const { jid, presence } = JSON.parse(body);
        if (!jid || !['typing', 'recording', 'available'].includes(presence)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Invalid request' }));
        }
        const allowlist = loadAllowlist();
        if (!checkAllowed(jid, allowlist)) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Not allowed' }));
        }
        await sock.sendPresenceUpdate(presence, jid);
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true }));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
    return;
  }

  // GET /groups
  if (req.method === 'GET' && pathname === '/groups') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }
    try {
      const rows = await sock.groupFetchAllParticipating();
      const groups = Object.values(rows).map(g => ({
        id: g.id,
        subject: g.subject,
        participants: g.participants.length
      }));
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(groups));
    } catch (e) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: e.message }));
    }
    return;
  }

  // POST /media
  if (req.method === 'POST' && pathname === '/media') {
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', async () => {
      if (status.state !== 'open') {
        res.writeHead(409, { 'Content-Type': 'application/json' });
        return res.end(JSON.stringify({ error: 'Not connected' }));
      }
      try {
        const { jid, id, type } = JSON.parse(body);
        if (!jid || !id || !['image', 'video', 'audio', 'document'].includes(type)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Invalid request' }));
        }
        const allowlist = loadAllowlist();
        if (!checkAllowed(jid, allowlist)) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Not allowed' }));
        }
        const download = await sock.downloadMediaMessage({ key: { remoteJid: jid, id, fromMe: false } });
        if (!fs.existsSync(MEDIA_DIR)) fs.mkdirSync(MEDIA_DIR, { recursive: true });
        const mediaPath = path.join(MEDIA_DIR, `${id}`);
        fs.writeFileSync(mediaPath, download);
        fs.chmodSync(mediaPath, 0o600);
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true, path: mediaPath }));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
    return;
  }

  // GET /contacts
  if (req.method === 'GET' && pathname === '/contacts') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }
    try {
      const contacts = await sock.groupFetchAllMemberEntries();
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ contacts: contacts.map(c => c.jid) }));
    } catch (e) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: e.message }));
    }
    return;
  }

  // POST /send
  if (req.method === 'POST' && pathname === '/send') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }

    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', async () => {
      try {
        const { kind, args } = JSON.parse(body);
        if (!kind || !ROUTES.includes('/' + kind.split(' ')[0] || '/send')) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Invalid kind' }));
        }

        const to = args.to || args.jid;
        if (!to) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Missing recipient' }));
        }

        const jid = to.includes('@') ? to : `${to.replace(/\D/g, '')}@s.whatsapp.net`;
        const allowlist = loadAllowlist();
        if (!checkAllowed(jid, allowlist)) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Not allowed' }));
        }

        const content = buildMessage(kind, args);
        if (!content || Object.keys(content).length === 0) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Invalid message' }));
        }

        let sent;
        if (isGroupJid(jid)) {
          sent = await sock.sendMessage(jid, content);
        } else {
          sent = await sock.sendMessage(jid, content);
        }

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true, id: sent?.key?.id, jid }));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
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

export { sock, status, server };