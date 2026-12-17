function mdRender(text) {
  if (!text || typeof text !== 'string') return '';

  const lines = text.split('\n');
  const output = [];
  let inCodeBlock = false;
  let codeLang = '';
  let codeContent = [];
  let inParagraph = false;
  let paragraphLines = [];
  let listState = null; // null, 'ul', 'ol'

  function escapeHtml(str) {
    return str
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function closeList() {
    if (listState === 'ul') {
      output.push('</ul>');
      listState = null;
    } else if (listState === 'ol') {
      output.push('</ol>');
      listState = null;
    }
  }

  function flushParagraph() {
    if (paragraphLines.length > 0) {
      let p = paragraphLines.map(escapeHtml).join('<br>');
      p = processInline(p);
      output.push('<p>' + p + '</p>');
      paragraphLines = [];
      inParagraph = false;
    }
  }

  function processInline(text) {
    const codeParts = [];
    let processed = text.replace(/`([^`]+)`/g, (match, content) => {
      const placeholder = `__CODE_${codeParts.length}__`;
      codeParts.push(escapeHtml(content));
      return placeholder;
    });
    processed = processed
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.+?)\*/g, '<em>$1</em>');
    processed = processed.replace(/__CODE_(\d+)__/g, (match, idx) => {
      return '<code>' + codeParts[parseInt(idx)] + '</code>';
    });
    // Links with http/https/mailto - allow one level of balanced parentheses in URL
    processed = processed.replace(
      /\[([^\]]+)\]\((https?:\/\/[^()\s]*(?:\([^()\s]*\)[^()\s]*)*|mailto:[^()\s]*(?:\([^()\s]*\)[^()\s]*)*)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
    );
    // Non-http(s)/mailto links: swallow entire [text](url) including closing paren, output only text
    // Allow one level of balanced parentheses in URL
    processed = processed.replace(/\[([^\]]+)\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*\)/g, '$1');
    return processed;
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    if (!inCodeBlock) {
      const fenceMatch = line.match(/^```(\w*)$/);
      if (fenceMatch) {
        flushParagraph();
        closeList();
        inCodeBlock = true;
        codeLang = fenceMatch[1] || '';
        codeContent = [];
        continue;
      }
    }

    if (inCodeBlock) {
      const fenceEnd = line.match(/^```$/);
      if (fenceEnd) {
        const escapedCode = codeContent.map(escapeHtml).join('\n');
        output.push(
          '<div class="code">' +
            '<div class="code-h">' +
              '<span class="lang">' + escapeHtml(codeLang) + '</span>' +
              '<button type="button" data-copy>Copy</button>' +
            '</div>' +
            '<pre><code>' + escapedCode + '</code></pre>' +
          '</div>'
        );
        inCodeBlock = false;
        codeLang = '';
        codeContent = [];
      } else {
        codeContent.push(line);
      }
      continue;
    }

    const hMatch = line.match(/^(#{1,6})\s+(.+)$/);
    const hrMatch = line.match(/^---$/);
    const blockquoteMatch = line.match(/^>\s*(.*)$/);
    const ulMatch = line.match(/^\s*[-*]\s+(.+)$/);
    const olMatch = line.match(/^\s*(\d+)\.\s+(.+)$/);

    const isSpecialLine = hMatch || hrMatch || blockquoteMatch || ulMatch || olMatch;

    if (isSpecialLine) {
      flushParagraph();
    }

    if (hMatch) {
      closeList();
      const lv = Math.min(hMatch[1].length, 3) + 2;
      output.push('<h' + lv + '>' + processInline(escapeHtml(hMatch[2])) + '</h' + lv + '>');
    } else if (hrMatch) {
      closeList();
      output.push('<hr>');
    } else if (blockquoteMatch) {
      closeList();
      output.push('<blockquote>' + processInline(escapeHtml(blockquoteMatch[1])) + '</blockquote>');
    } else if (ulMatch) {
      if (listState !== 'ul') {
        closeList();
        output.push('<ul>');
        listState = 'ul';
      }
      output.push('<li>' + processInline(escapeHtml(ulMatch[1])) + '</li>');
    } else if (olMatch) {
      if (listState !== 'ol') {
        closeList();
        output.push(olMatch[1] === '1' ? '<ol>' : '<ol start="' + olMatch[1] + '">');
        listState = 'ol';
      }
      output.push('<li>' + processInline(escapeHtml(olMatch[2])) + '</li>');
    } else if (line.trim() === '') {
      flushParagraph();
    } else {
      closeList();
      if (!inParagraph) {
        inParagraph = true;
      }
      paragraphLines.push(line);
    }
  }

  flushParagraph();
  closeList();

  if (inCodeBlock) {
    const escapedCode = codeContent.map(escapeHtml).join('\n');
    output.push(
      '<div class="code">' +
        '<div class="code-h">' +
          '<span class="lang">' + escapeHtml(codeLang) + '</span>' +
          '<button type="button" data-copy>Copy</button>' +
        '</div>' +
        '<pre><code>' + escapedCode + '</code></pre>' +
      '</div>'
    );
  }

  return output.join('\n');
}

if (typeof module !== 'undefined') module.exports = { mdRender };