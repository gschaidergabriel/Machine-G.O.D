function buildMessage(kind, args) {
  switch (kind) {
    case 'text': {
      const msg = { text: args.text };
      if (args.quoted) msg.contextInfo = { quotedMessage: args.quoted };
      return msg;
    }
    case 'reaction': return { text: args.emoji, reaction: { key: args.key, emoji: args.emoji } };
    case 'voice': return { ptt: true, mimetype: 'audio/ogg; codecs=opus' };
    case 'image': return { image: args.buffer, caption: args.caption };
    case 'document': return { document: args.buffer, fileName: args.fileName, mimetype: args.mimetype };
    case 'poll': return { poll: { name: args.name, values: args.values } };
    case 'location': return { location: { degreesLatitude: args.lat, degreesLongitude: args.lon } };
    case 'edit': return { text: args.text, key: args.key, edit: {} };
    case 'delete': return { delete: args.key, delete: {} };
    default: return {};
  }
}

function checkAllowed(jid, allowlist) {
  return allowlist.includes(jid);
}

const ROUTES = ['/status', '/send', '/inbox', '/read', '/presence', '/groups', '/media', '/contacts'];

export { buildMessage, checkAllowed, ROUTES };