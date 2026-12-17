//! Markdown subset renderer (port of desk/src/md.js, same output bytes for the same input, same XSS rules):
//! everything is HTML-escaped first; only http(s)/mailto links become anchors; other links keep only their text.
//! Blocks: fenced code (with Copy button), headings #..### (as h3..h5), ---, > quote, - * lists, 1. lists, paragraphs (newline = <br>).

fn esc(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 8);
    for c in s.chars() {
        match c {
            '&' => o.push_str("&amp;"),
            '<' => o.push_str("&lt;"),
            '>' => o.push_str("&gt;"),
            '"' => o.push_str("&quot;"),
            '\'' => o.push_str("&#39;"),
            c => o.push(c),
        }
    }
    o
}

/// replace `delim ... delim` (non-greedy, at least one char between) with open/close tags
fn pair(s: &str, delim: &str, open: &str, close: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut rest = s;
    loop {
        let Some(i) = rest.find(delim) else { break };
        let after = &rest[i + delim.len()..];
        // content needs >= 1 char: search the closing delimiter after the first char
        let first = after.chars().next().map_or(0, |c| c.len_utf8());
        let Some(j) = after.get(first..).and_then(|t| t.find(delim)).map(|j| j + first) else { break };
        out.push_str(&rest[..i]);
        out.push_str(open);
        out.push_str(&after[..j]);
        out.push_str(close);
        rest = &after[j + delim.len()..];
    }
    out.push_str(rest);
    out
}

/// `[^()\s]*(\([^()\s]*\)[^()\s]*)*` starting at `s`, returns the byte length matched
fn url_len(s: &str) -> usize {
    let plain = |c: char| c != '(' && c != ')' && !c.is_whitespace();
    let run = |t: &str| t.char_indices().find(|(_, c)| !plain(*c)).map_or(t.len(), |(i, _)| i);
    let mut n = run(s);
    loop {
        let t = &s[n..];
        if !t.starts_with('(') {
            break;
        }
        let inner = run(&t[1..]);
        if !t[1 + inner..].starts_with(')') {
            break;
        }
        n += 1 + inner + 1;
        n += run(&s[n..]);
    }
    n
}

fn links(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut i = 0;
    while i < s.len() {
        let rest = &s[i..];
        if rest.starts_with('[') {
            if let Some(close) = rest.find(']') {
                let text = &rest[1..close];
                if !text.is_empty() && rest[close + 1..].starts_with('(') {
                    let body = &rest[close + 2..];
                    let n = url_len(body);
                    if body[n..].starts_with(')') {
                        let url = &body[..n];
                        let safe = url.starts_with("http://") || url.starts_with("https://") || url.starts_with("mailto:");
                        if safe {
                            out.push_str(&format!("<a href=\"{url}\" target=\"_blank\" rel=\"noopener noreferrer\">{text}</a>"));
                        } else {
                            out.push_str(text);
                        }
                        i += close + 2 + n + 1;
                        continue;
                    }
                }
            }
        }
        let c = rest.chars().next().unwrap();
        out.push(c);
        i += c.len_utf8();
    }
    out
}

/// input is already HTML-escaped text
fn inline(text: &str) -> String {
    let mut codes: Vec<String> = Vec::new();
    let mut t = String::new();
    let mut rest = text;
    loop {
        let Some(i) = rest.find('`') else { break };
        let after = &rest[i + 1..];
        match after.find('`') {
            Some(j) if j > 0 => {
                t.push_str(&rest[..i]);
                t.push_str(&format!("__CODE_{}__", codes.len()));
                codes.push(after[..j].to_string());
                rest = &after[j + 1..];
            }
            _ => {
                t.push_str(&rest[..i + 1]);
                rest = after;
            }
        }
    }
    t.push_str(rest);
    let mut t = pair(&t, "**", "<strong>", "</strong>");
    t = pair(&t, "*", "<em>", "</em>");
    for (k, c) in codes.iter().enumerate() {
        t = t.replace(&format!("__CODE_{k}__"), &format!("<code>{c}</code>"));
    }
    links(&t)
}

fn code_block(lang: &str, lines: &[&str]) -> String {
    format!("<div class=\"code\"><div class=\"code-h\"><span class=\"lang\">{}</span><button type=\"button\" data-copy>Copy</button></div><pre><code>{}</code></pre></div>", esc(lang), esc(&lines.join("\n")))
}

pub fn render(text: &str) -> String {
    if text.is_empty() {
        return String::new();
    }
    let mut out: Vec<String> = Vec::new();
    let mut para: Vec<&str> = Vec::new();
    let mut list: Option<&str> = None;
    let mut fence: Option<(String, Vec<&str>)> = None;
    macro_rules! close_list {
        () => {
            if let Some(l) = list.take() {
                out.push(format!("</{l}>"));
            }
        };
    }
    macro_rules! flush_para {
        () => {
            if !para.is_empty() {
                let p = para.iter().map(|l| esc(l)).collect::<Vec<_>>().join("<br>");
                out.push(format!("<p>{}</p>", inline(&p)));
                para.clear();
            }
        };
    }
    for line in text.split('\n') {
        if let Some((lang, buf)) = fence.as_mut() {
            if line == "```" {
                out.push(code_block(lang, buf));
                fence = None;
            } else {
                buf.push(line);
            }
            continue;
        }
        if let Some(l) = line.strip_prefix("```") {
            if l.chars().all(|c| c.is_alphanumeric() || c == '_') {
                flush_para!();
                close_list!();
                fence = Some((l.to_string(), Vec::new()));
                continue;
            }
        }
        let hashes = line.chars().take_while(|c| *c == '#').count();
        let heading = (1..=6).contains(&hashes) && line[hashes..].starts_with(char::is_whitespace) && !line[hashes..].trim_start().is_empty();
        let t = line.trim_start();
        let ul = (t.starts_with("- ") || t.starts_with("* ") || t.starts_with("-\t") || t.starts_with("*\t")) && !t[1..].trim().is_empty();
        let digits = t.chars().take_while(|c| c.is_ascii_digit()).count();
        let ol = digits > 0 && t[digits..].starts_with('.') && t[digits + 1..].starts_with(char::is_whitespace) && !t[digits + 1..].trim().is_empty();
        let quote = line.starts_with('>');
        let hr = line == "---";
        if heading || hr || quote || ul || ol {
            flush_para!();
        }
        if heading {
            close_list!();
            let lv = hashes.min(3) + 2;
            out.push(format!("<h{lv}>{}</h{lv}>", inline(&esc(line[hashes..].trim_start()))));
        } else if hr {
            close_list!();
            out.push("<hr>".into());
        } else if quote {
            close_list!();
            out.push(format!("<blockquote>{}</blockquote>", inline(&esc(line[1..].trim_start()))));
        } else if ul {
            if list != Some("ul") {
                close_list!();
                out.push("<ul>".into());
                list = Some("ul");
            }
            out.push(format!("<li>{}</li>", inline(&esc(t[1..].trim()))));
        } else if ol {
            if list != Some("ol") {
                close_list!();
                let n = &t[..digits];
                out.push(if n == "1" { "<ol>".into() } else { format!("<ol start=\"{n}\">") });
                list = Some("ol");
            }
            out.push(format!("<li>{}</li>", inline(&esc(t[digits + 1..].trim()))));
        } else if line.trim().is_empty() {
            flush_para!();
        } else {
            close_list!();
            para.push(line);
        }
    }
    flush_para!();
    close_list!();
    if let Some((lang, buf)) = fence {
        out.push(code_block(&lang, &buf));
    }
    out.join("\n")
}

#[cfg(test)]
mod tests {
    use super::render;

    fn has(h: &str, n: &str) {
        assert!(h.contains(n), "expected {n:?} in {h:?}");
    }
    fn not(h: &str, n: &str) {
        assert!(!h.contains(n), "unexpected {n:?} in {h:?}");
    }

    #[test]
    fn empty_and_escape() {
        assert_eq!(render(""), "");
        let o = render("<script>alert(1)</script>");
        not(&o, "<script");
        has(&o, "&lt;script");
        let o = render("<img src=x onerror=alert(1)>");
        not(&o, "<img");
        has(&o, "&lt;img");
    }

    #[test]
    fn fences() {
        let o = render("```js\nconsole.log(\"hi\")\n```");
        has(&o, "<div class=\"code\">");
        has(&o, "<span class=\"lang\">js</span>");
        has(&o, "<button type=\"button\" data-copy>Copy</button>");
        has(&o, "<pre><code>console.log(&quot;hi&quot;)</code></pre>");
        has(&render("```\nplain text\n```"), "<span class=\"lang\"></span>");
        let o = render("```html\n<b>bold</b>\n```");
        has(&o, "&lt;b&gt;bold&lt;/b&gt;");
        not(&o, "<b>bold</b>");
        let o = render("```js\nconsole.log(\"hi\")\nno closing fence");
        has(&o, "console.log(&quot;hi&quot;)");
        has(&o, "no closing fence");
    }

    #[test]
    fn inline_styles() {
        has(&render("Use `console.log()` to print"), "<code>console.log()</code>");
        has(&render("**bold text**"), "<strong>bold text</strong>");
        has(&render("*italic text*"), "<em>italic text</em>");
        let o = render("`**not bold**`");
        has(&o, "<code>**not bold**</code>");
        not(&o, "<strong>");
    }

    #[test]
    fn blocks() {
        has(&render("# Heading 3"), "<h3>Heading 3</h3>");
        has(&render("## Heading 4"), "<h4>Heading 4</h4>");
        has(&render("### Heading 5"), "<h5>Heading 5</h5>");
        has(&render("---"), "<hr>");
        has(&render("> quoted text"), "<blockquote>quoted text</blockquote>");
        let o = render("- item 1\n- item 2");
        has(&o, "<ul>\n<li>item 1</li>\n<li>item 2</li>\n</ul>");
        assert_eq!(o.matches("<ul>").count(), 1);
        let o = render("1. first\n2. second");
        has(&o, "<ol>\n<li>first</li>\n<li>second</li>\n</ol>");
        has(&render("3. third"), "<ol start=\"3\">");
        let o = render("line one\nline two\n\nline three");
        has(&o, "<p>line one<br>line two</p>");
        has(&o, "<p>line three</p>");
        let o = render("---\n# Heading 1");
        has(&o, "<hr>");
        has(&o, "<h3>Heading 1</h3>");
        let o = render("Some text\n## Heading 2");
        has(&o, "<p>Some text</p>");
        has(&o, "<h4>Heading 2</h4>");
        let o = render("Some text\n> quoted");
        has(&o, "<blockquote>quoted</blockquote>");
        let o = render("- item 1\n- item 2\nParagraph after list");
        has(&o, "<ul>\n<li>item 1</li>\n<li>item 2</li>\n</ul>");
        has(&o, "<p>Paragraph after list</p>");
        let o = render("1. first\n2. second\n### Heading");
        has(&o, "<h5>Heading</h5>");
    }

    #[test]
    fn links() {
        let o = render("[link](http://example.com)");
        has(&o, "href=\"http://example.com\"");
        has(&o, "target=\"_blank\"");
        has(&o, "rel=\"noopener noreferrer\"");
        has(&render("[link](https://example.com)"), "href=\"https://example.com\"");
        has(&render("[email](mailto:test@example.com)"), "href=\"mailto:test@example.com\"");
        assert_eq!(render("[x](javascript:alert(1))"), "<p>x</p>");
        assert_eq!(render("[link](ftp://example.com)"), "<p>link</p>");
        let o = render("[wiki](https://en.wikipedia.org/wiki/A_(b))");
        has(&o, "href=\"https://en.wikipedia.org/wiki/A_(b)\"");
        has(&o, ">wiki<");
        has(&render("[test](https://example.com/a_(b_(c)))"), "test");
    }

    #[test]
    fn hostile_input_never_panics() {
        for s in ["[", "[]()", "[a](", "**", "*", "`", "``", "```", "[a](b", "# ", "- ", "1. ", "é**é*é`é[é](é)", "\u{0}\u{1}", "[é](http://é)(("] {
            let _ = render(s);
        }
        let big = "[a](http://x) **b** `c` ".repeat(20000);
        assert!(render(&big).len() > big.len());
    }
}
