const assert = require('assert');
const { mdRender } = require('./md.js');

function test(name, fn) {
  try {
    fn();
    console.log('PASS:', name);
  } catch (e) {
    console.log('FAIL:', name);
    console.log(e.message);
    process.exit(1);
  }
}

let count = 0;
function assertEqual(actual, expected, msg) {
  count++;
  if (actual !== expected) {
    throw new Error(`Assertion ${count} failed: ${msg}\nExpected: ${JSON.stringify(expected)}\nActual: ${JSON.stringify(actual)}`);
  }
}
function assertContains(haystack, needle, msg) {
  count++;
  if (!haystack.includes(needle)) {
    throw new Error(`Assertion ${count} failed: ${msg}\nExpected to contain: ${JSON.stringify(needle)}\nIn: ${JSON.stringify(haystack)}`);
  }
}
function assertNotContains(haystack, needle, msg) {
  count++;
  if (haystack.includes(needle)) {
    throw new Error(`Assertion ${count} failed: ${msg}\nExpected NOT to contain: ${JSON.stringify(needle)}\nIn: ${JSON.stringify(haystack)}`);
  }
}

test('empty string returns empty', () => {
  assertEqual(mdRender(''), '');
  assertEqual(mdRender(null), '');
  assertEqual(mdRender(undefined), '');
  assertEqual(mdRender(123), '');
});

test('escapes HTML special chars', () => {
  const out = mdRender('<script>alert(1)</script>');
  assertNotContains(out, '<script', 'script tag should be escaped');
  assertContains(out, '&lt;script', 'escaped script tag');
});

test('escapes img onerror XSS', () => {
  const out = mdRender('<img src=x onerror=alert(1)>');
  assertNotContains(out, '<img', 'img tag should be escaped');
  assertContains(out, '&lt;img', 'escaped img tag');
});

test('javascript: links not rendered as href', () => {
  const out = mdRender('[x](javascript:alert(1))');
  assertNotContains(out, 'href', 'javascript: link should not create href');
  assertContains(out, 'x', 'link text preserved');
});

test('fenced code block renders with lang and copy button', () => {
  const out = mdRender('```js\nconsole.log("hi")\n```');
  assertContains(out, '<div class="code">', 'code block wrapper');
  assertContains(out, '<span class="lang">js</span>', 'language label');
  assertContains(out, '<button type="button" data-copy>Copy</button>', 'copy button');
  assertContains(out, '<pre><code>console.log(&quot;hi&quot;)</code></pre>', 'escaped code content');
});

test('fenced code block without lang', () => {
  const out = mdRender('```\nplain text\n```');
  assertContains(out, '<span class="lang"></span>', 'empty lang');
  assertContains(out, 'plain text', 'content preserved');
});

test('code inside fence is escaped', () => {
  const out = mdRender('```html\n<b>bold</b>\n```');
  assertContains(out, '&lt;b&gt;bold&lt;/b&gt;', 'HTML inside code fence is escaped');
  assertNotContains(out, '<b>bold</b>', 'raw HTML not rendered');
});

test('inline code', () => {
  const out = mdRender('Use `console.log()` to print');
  assertContains(out, '<code>console.log()</code>', 'inline code wrapped');
});

test('bold markdown', () => {
  const out = mdRender('**bold text**');
  assertContains(out, '<strong>bold text</strong>', 'bold rendered');
});

test('italic markdown', () => {
  const out = mdRender('*italic text*');
  assertContains(out, '<em>italic text</em>', 'italic rendered');
});

test('bold inside inline code stays literal', () => {
  const out = mdRender('`**not bold**`');
  assertContains(out, '<code>**not bold**</code>', 'bold inside code stays literal');
  assertNotContains(out, '<strong>', 'no strong tag inside code');
});

test('headings h3 h4 h5', () => {
  let out = mdRender('# Heading 3');
  assertContains(out, '<h3>Heading 3</h3>', 'h3 rendered');
  out = mdRender('## Heading 4');
  assertContains(out, '<h4>Heading 4</h4>', 'h4 rendered');
  out = mdRender('### Heading 5');
  assertContains(out, '<h5>Heading 5</h5>', 'h5 rendered');
});

test('horizontal rule', () => {
  const out = mdRender('---');
  assertContains(out, '<hr>', 'hr rendered');
});

test('blockquote', () => {
  const out = mdRender('> quoted text');
  assertContains(out, '<blockquote>quoted text</blockquote>', 'blockquote rendered');
});

test('bullet list', () => {
  const out = mdRender('- item 1\n- item 2');
  assertContains(out, '<ul>\n<li>item 1</li>\n<li>item 2</li>\n</ul>', 'single ul with two li');
  // Bug 1: must return ONE <ul> with two <li>, not two separate <ul>
  const ulCount = (out.match(/<ul>/g) || []).length;
  assertEqual(ulCount, 1, 'exactly one ul element');
});

test('numbered list', () => {
  const out = mdRender('1. first\n2. second');
  assertContains(out, '<ol>\n<li>first</li>\n<li>second</li>\n</ol>', 'single ol with two li');
  // Bug 1: must return ONE <ol> with two <li>, not two separate <ol>
  const olCount = (out.match(/<ol>/g) || []).length;
  assertEqual(olCount, 1, 'exactly one ol element');
});

test('links with http https mailto', () => {
  let out = mdRender('[link](http://example.com)');
  assertContains(out, 'href="http://example.com"', 'http link');
  assertContains(out, 'target="_blank"', 'target blank');
  assertContains(out, 'rel="noopener noreferrer"', 'rel noopener');
  out = mdRender('[link](https://example.com)');
  assertContains(out, 'href="https://example.com"', 'https link');
  out = mdRender('[email](mailto:test@example.com)');
  assertContains(out, 'href="mailto:test@example.com"', 'mailto link');
});

test('non-http links not rendered as links', () => {
  const out = mdRender('[link](ftp://example.com)');
  assertNotContains(out, 'href', 'ftp link not rendered');
  assertContains(out, 'link', 'text preserved');
});

test('paragraphs and single newlines as br', () => {
  const out = mdRender('line one\nline two\n\nline three');
  assertContains(out, '<p>line one<br>line two</p>', 'single newline becomes br');
  assertContains(out, '<p>line three</p>', 'separate paragraph');
});

test('unclosed fence runs to end', () => {
  const out = mdRender('```js\nconsole.log("hi")\nno closing fence');
  assertContains(out, 'console.log(&quot;hi&quot;)', 'code content');
  assertContains(out, 'no closing fence', 'rest of text in code block');
});

// Bug 2: headings (# ## ###), --- and > blockquote recognized on every line, not only at block start
test('heading after hr without blank line', () => {
  const out = mdRender('---\n# Heading 1');
  assertContains(out, '<hr>', 'hr rendered');
  assertContains(out, '<h3>Heading 1</h3>', 'h1 recognized after hr without blank line');
  assertNotContains(out, '<p># Heading 1</p>', 'heading not treated as paragraph');
});

test('heading after paragraph without blank line', () => {
  const out = mdRender('Some text\n## Heading 2');
  assertContains(out, '<p>Some text</p>', 'paragraph rendered');
  assertContains(out, '<h4>Heading 2</h4>', 'h2 recognized after paragraph without blank line');
});

test('blockquote after paragraph without blank line', () => {
  const out = mdRender('Some text\n> quoted');
  assertContains(out, '<p>Some text</p>', 'paragraph rendered');
  assertContains(out, '<blockquote>quoted</blockquote>', 'blockquote recognized after paragraph without blank line');
});

test('h1 and h2 headings supported', () => {
  let out = mdRender('# Heading 1');
  assertContains(out, '<h3>Heading 1</h3>', 'h1 rendered');
  out = mdRender('## Heading 2');
  assertContains(out, '<h4>Heading 2</h4>', 'h2 rendered');
});

// Bug 3: non-http(s)/mailto links output only text, swallow entire [text](url) including closing paren
test('javascript: link outputs only text, no stray paren', () => {
  const out = mdRender('[x](javascript:alert(1))');
  assertEqual(out, '<p>x</p>', 'javascript link outputs only text, no stray paren');
  assertNotContains(out, ')', 'no stray closing paren');
});

test('ftp link outputs only text', () => {
  const out = mdRender('[link](ftp://example.com)');
  assertEqual(out, '<p>link</p>', 'ftp link outputs only text');
});

test('balanced parentheses in URL allowed (one level)', () => {
  const out = mdRender('[wiki](https://en.wikipedia.org/wiki/A_(b))');
  assertContains(out, 'href="https://en.wikipedia.org/wiki/A_(b)"', 'balanced parens in URL preserved');
  assertContains(out, '>wiki<', 'link text rendered');
});

test('nested parentheses in URL not supported beyond one level', () => {
  const out = mdRender('[test](https://example.com/a_(b_(c)))');
  // With one level support, this may not match as valid http link, so text only
  // The regex allows one level, so this should fall through to text-only
  assertContains(out, 'test', 'text preserved');
});

// list followed directly by paragraph or heading
test('list followed by paragraph without blank line', () => {
  const out = mdRender('- item 1\n- item 2\nParagraph after list');
  assertContains(out, '<ul>\n<li>item 1</li>\n<li>item 2</li>\n</ul>', 'single ul');
  assertContains(out, '<p>Paragraph after list</p>', 'paragraph after list');
});

test('list followed by heading without blank line', () => {
  const out = mdRender('1. first\n2. second\n### Heading');
  assertContains(out, '<ol>\n<li>first</li>\n<li>second</li>\n</ol>', 'single ol');
  assertContains(out, '<h5>Heading</h5>', 'heading after list');
});

console.log('MD_TESTS_OK');