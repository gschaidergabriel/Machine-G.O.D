/** Baileys WhatsApp API message builders and routes */

/**
 * Build a Baileys message content object from kind and args.
 * @param {string} kind - Message kind: text, reaction, voice, image, document, poll, location, edit, delete
 * @param {object} args - Arguments for the message kind
 * @returns {object} Baileys message content object
 */
export function buildMessage(kind, args) {
  switch (kind) {
    case 'text': {
      const msg = { text: args.text };
      if (args.quoted) msg.contextInfo = { quotedMessage: args.quoted };
      return msg;
    }
    case 'reaction': {
      return { reaction: { emoji: args.emoji, text: 'reaction' } };
    }
    case 'voice': {
      return {
        ptt: true,
        mimetype: 'audio/ogg; codecs=opus'
      };
    }
    case 'image': {
      return { image: {}, caption: args.caption || '' };
    }
    case 'document': {
      return {
        document: {},
        fileName: args.fileName,
        mimetype: args.mimetype
      };
    }
    case 'poll': {
      return {
        poll: {
          name: args.name,
          values: args.values
        }
      };
    }
    case 'location': {
      return {
        location: {
          degreesLatitude: args.lat,
          degreesLongitude: args.lon
        }
      };
    }
    case 'edit': {
      return { text: args.text, edit: 'edit' };
    }
    case 'delete': {
      return { delete: args.key };
    }
    default:
      return {};
  }
}

/**
 * Check if a JID is in the allowlist.
 * Handles multi-device JIDs (strips :<num> suffix) and @lid domain.
 * @param {string} jid - The JID to check
 * @param {string[]} allowlist - Array of allowed JIDs
 * @returns {boolean} True if allowed
 */
export function checkAllowed(jid, allowlist) {
  if (!jid || !Array.isArray(allowlist)) return false;
  // Strip multi-device suffix (:<num>) and @lid domain for comparison
  const normalized = jid.replace(/:\d+$/, '').replace(/@lid$/, '@s.whatsapp.net');
  return allowlist.some(allowed => {
    const normAllowed = allowed.replace(/:\d+$/, '').replace(/@lid$/, '@s.whatsapp.net');
    return allowed === normalized || normAllowed === normalized;
  });
}

/**
 * Route definitions for the WhatsApp gateway
 */
export const ROUTES = [
  '/status',
  '/send',
  '/inbox',
  '/read',
  '/presence',
  '/groups',
  '/media',
  '/contacts'
];