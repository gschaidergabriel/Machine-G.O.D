import makeWASocket, { useMultiFileAuthState, DisconnectReason, fetchLatestBaileysVersion, Browsers } from '@whiskeysockets/baileys';
import pino from 'pino';
import QRCode from 'qrcode';
import http from 'http';
import fs from 'fs';
import path from 'path';
import { handleExtra } from './wa_api.mjs';

const HOME = path.dirname(new URL(import.meta.url).pathname);
const AUTH_DIR = path.join(HOME, 'auth');
const INBOX_FILE = path.join(HOME, 'inbox.jsonl');
const ALLOW_FILE = path.join(HOME, 'allow.json');
const QR_FILE = path.join(HOME, 'qr.png');
const PORT = parseInt(process.env.WA_BAILEYS_PORT || '8866', 10);

let sock = null;
let status = { state: 'connecting', me: null, qrCount: 0, lastError: null };

function loadAllowlist() {
  try {
    if (fs.existsSync(ALLOW_FILE)) {
      return JSON.parse(fs.readFileSync(ALLOW_FILE, 'utf-8'));
    }
  } catch {}
  return [];
}

function appendInbox(line) {
  fs.appendFileSync(INBOX_FILE, JSON.stringify(line) + '\n');
}

function start() {
  useMultiFileAuthState(AUTH_DIR).then(async ({ state, saveCreds: saveCredsFn }) => {
    let version;
    try {
      version = (await fetchLatestBaileysVersion()).version;
    } catch { /* library default */ }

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
          try { status.pairCode = await sock.requestPairingCode(process.env.WA_PAIR_PHONE.replace(/\D/g, '')); fs.writeFileSync(path.join(HOME, 'pair.txt'), status.pairCode); console.log('PAIRING CODE ready'); } catch (e) { status.lastError = String(e).slice(0, 120); }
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
        let text = '';
        if (m.message.conversation) text = m.message.conversation;
        else if (m.message.extendedTextMessage?.text) text = m.message.extendedTextMessage.text;
        else if (m.message.imageMessage?.caption) text = m.message.imageMessage.caption;
        if (!text) continue;
        appendInbox({
          id: m.key.id,
          from: m.key.remoteJid,
          participant: m.key.participant,
          name: m.pushName,
          ts: m.messageTimestamp,
          text
        });
      }
    });
  });
}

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

  if (req.method === 'GET' && url.pathname === '/status') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify(status));
  }

  if (req.method === 'POST' && url.pathname === '/send') {
    if (status.state !== 'open') {
      res.writeHead(409, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ error: 'Not connected' }));
    }

    const body = rawBody;
    (async () => {
      try {
        const { to, text } = JSON.parse(body);
        if (!text || text.length > 4000) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Invalid text' }));
        }

        const jid = to.includes('@') ? to : `${to.replace(/\D/g, '')}@s.whatsapp.net`;
        const allowlist = loadAllowlist();
        if (!allowlist.includes(jid)) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          return res.end(JSON.stringify({ error: 'Not allowed' }));
        }

        await sock.presenceSubscribe(jid);
        await sock.sendPresenceUpdate('composing', jid);
        const delay = Math.min(5000, 600 + text.length * 35 + Math.random() * 600);
        await new Promise(r => setTimeout(r, delay));
        await sock.sendPresenceUpdate('paused', jid);
        const sent = await sock.sendMessage(jid, { text });

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true, id: sent.key.id, jid }));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    })();
    return;
  }

  res.writeHead(404, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify({ error: 'Not found' }));
});

server.on('error', (e) => {
  status.lastError = e.message;
  console.error('Server error:', e.message);
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`Listening on 127.0.0.1:${PORT}`);
});

start();

export { sock, status, server };