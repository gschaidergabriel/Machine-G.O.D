(function () {
  'use strict';

  const { views, api, el, t, toast } = window.EntityTube;
  const maxLanguages = 10;
  const uiLanguages = 'en de fr es it pt nl pl ru uk tr ar he fa hi ja ko zh'.split(' ');
  let uiLanguage;
  function label(key, fallback, vars) {
    const dictionaries = window.TUBE_I18N || {};
    const translated = (dictionaries[uiLanguage] || {})[key] ||
      (uiLanguage ? (dictionaries.en || {})[key] : t(key, vars));
    const message = translated && translated !== key ? translated : fallback;
    return message.replace(/\{(\w+)\}/g, (token, name) =>
      vars && Object.prototype.hasOwnProperty.call(vars, name) ? vars[name] : token);
  }

  const post = (path, body = {}) => api(path, { method: 'POST', body: JSON.stringify(body) });
  const button = (title, onclick, type = 'button') =>
    el('button', { class: 'tube-btn', type, onclick }, [title]);
  const hint = text => el('p', { class: 'tube-hint' }, [text]);
  const group = (title, children) =>
    el('fieldset', { class: 'tube-fieldset' }, [el('legend', {}, [title]), ...children]);

  function checkbox(title, checked, change, attrs = {}) {
    const input = el('input', { type: 'checkbox', ...attrs, onchange: change }, []);
    input.checked = checked;
    return el('label', { class: 'tube-toggle-row' }, [input, ' ', title]);
  }

  function frame(container, title, className) {
    const content = el('fieldset', { class: className, style: 'min-width:0;border:0;padding:0;margin:0;accent-color:#c81e28' }, [
      hint(label('common.loading', 'Loading…'))
    ]);
    container.textContent = '';
    container.append(el('h2', { class: 'tube-section-title' }, [title]), content);
    return content;
  }

  async function run(content, action, restore = () => {}) {
    content.disabled = true;
    try {
      await action();
    } catch (error) {
      restore();
      toast(label('common.error', 'Error') + ' — ' + error.message, 'error');
    } finally {
      content.disabled = false;
    }
  }

  views.sources = async function (container) {
    const content = frame(container, label('nav.sources', 'Sources'), 'tube-sources');
    const list = el('div', { class: 'tube-sources-list' }, []);
    let sources = (await api('/sources')).sources;
    const type = el('select', {}, [
      el('option', { value: 'm3u' }, [label('sources.m3u', 'M3U playlist')]),
      el('option', { value: 'template' }, [label('sources.template', 'Search template')])
    ]);
    const name = el('input', { type: 'text', required: '' }, []);
    const url = el('input', { type: 'text', required: '', spellcheck: 'false' }, []);
    const templateHint = hint(label('sources.template_hint', 'Use {q} where the search query belongs.'));
    const field = (title, control) => el('label', { class: 'tube-form-row' }, [title, ' ', control]);
    templateHint.hidden = true;
    type.addEventListener('change', () => { templateHint.hidden = type.value !== 'template'; });

    function renderList() {
      list.textContent = '';
      if (!sources.length) list.append(hint(label('sources.empty', 'No sources added.')));
      for (const source of sources) {
        const health = source.health || {};
        const status = health.ok === true ? label('sources.healthy', 'Reachable') :
          health.ok === false ? label('sources.unhealthy', 'Unreachable') :
            label('sources.unchecked', 'Health unknown');
        const enabled = checkbox(label('sources.enabled', 'Enabled'), source.enabled !== false, event => {
          const input = event.target;
          run(content, async () => {
            const result = await post('/sources/enable', { name: source.name, enabled: input.checked });
            source.enabled = result.enabled;
          }, () => { input.checked = source.enabled !== false; });
        });
        const remove = button(label('common.remove', 'Remove'), () => run(content, async () => {
          await post('/sources/remove', { name: source.name });
          sources = sources.filter(item => item !== source);
          renderList();
        }));
        list.append(el('div', { class: 'tube-source-row' }, [
          el('div', { class: 'tube-src-info' }, [
            el('strong', {}, [source.name]), el('span', { class: 'tube-src-type' }, [source.type]),
            el('span', { class: 'tube-src-url' }, [source.url])
          ]),
          el('span', { class: 'tube-src-health' }, [status]), enabled, remove
        ]));
      }
    }

    const form = el('form', { class: 'tube-add-source', onsubmit: event => {
      event.preventDefault();
      const body = { type: type.value, name: name.value.trim(), url: url.value.trim() };
      if (!body.name || !body.url || (body.type === 'template' && !body.url.includes('{q}'))) {
        toast(label('sources.invalid', 'Enter a name and URL. Search templates require {q}.'), 'error');
        return;
      }
      if (sources.some(source => source.name === body.name)) {
        toast(label('sources.duplicate', 'A source already uses that name.'), 'error');
        return;
      }
      run(content, async () => {
        const result = await post('/sources/add', body);
        sources.push(result.source);
        form.reset();
        templateHint.hidden = true;
        renderList();
      });
    } }, [
      el('h3', {}, [label('sources.add_title', 'Add source')]),
      field(label('sources.type', 'Type'), type), field(label('sources.name', 'Name'), name),
      field(label('sources.url', 'URL'), url), templateHint,
      button(label('common.add', 'Add'), () => {}, 'submit')
    ]);
    content.textContent = '';
    content.append(list, form);
    renderList();
  };

  views.settings = async function (container) {
    const content = frame(container, label('nav.settings', 'Settings'), 'tube-settings-form');
    let settings = await api('/settings');
    const languages = window.TUBE_LANGS || [];
    const languageName = code => {
      const language = languages.find(item => item.code === code);
      return language ? language.en + ' (' + language.native + ')' : code;
    };
    const prefs = window.EntityTube?.prefs;

    function render() {
      const selected = settings.langs || [];
      const codes = [...new Set([...languages.map(item => item.code), ...selected])];
      const grid = el('div', { class: 'tube-lang-grid' }, codes.map(code => {
        const row = checkbox(languageName(code), selected.includes(code), event => {
          const next = event.target.checked ? [...selected, code] : selected.filter(item => item !== code);
          if (next.length <= maxLanguages) save({ langs: next });
        }, { value: code });
        row.firstChild.disabled = selected.length >= maxLanguages && !selected.includes(code);
        return row;
      }));
      const ui = el('select', { onchange: event => save({ ui_lang: event.target.value }) },
        [...new Set([...uiLanguages, settings.ui_lang || 'en'])].map(code =>
          el('option', { value: code }, [languageName(code)])));
      ui.value = settings.ui_lang || 'en';

      const learning = checkbox(label('settings.learning_label', 'Learn from my activity'),
        settings.learning !== false, event => save({ learning: event.target.checked }));
      const onion = checkbox(label('settings.onion_label', 'Enable onion sources'),
        settings.onion_enabled === true, event => {
          const enabled = event.target.checked;
          if (enabled && !localStorage.getItem('tube:onion_notice_shown') && !window.confirm(label(
            'settings.onion_notice',
            'Tor must be installed and running on the host. Only lawful content may be indexed. Enable onion sources?'
          ))) {
            event.target.checked = false;
            return;
          }
          save({ onion_enabled: enabled });
        });

      // Appearance group (local prefs, no server save)
      const preview = prefs ? checkbox(label('settings.preview', 'Play a muted preview when hovering a video'),
        prefs.get('preview'), event => { prefs.set('preview', event.target.checked); window.EntityTube.ux?.apply(); })
        : hint(label('settings.preview', 'Play a muted preview when hovering a video'));
      const glow = prefs ? checkbox(label('settings.glow', 'Glow effect on hover'),
        prefs.get('glow'), event => { prefs.set('glow', event.target.checked); window.EntityTube.ux?.apply(); })
        : hint(label('settings.glow', 'Glow effect on hover'));
      const density = prefs ? el('select', {
        onchange: event => { prefs.set('density', event.target.value); window.EntityTube.ux?.apply(); }
      }, [
        el('option', { value: 'compact' }, [label('settings.density.compact', 'Compact')]),
        el('option', { value: 'comfortable' }, [label('settings.density.comfortable', 'Comfortable')]),
        el('option', { value: 'large' }, [label('settings.density.large', 'Large')])
      ]) : hint(label('settings.density', 'Density'));
      if (prefs) density.value = prefs.get('density');

      content.textContent = '';
      container.firstChild.textContent = label('nav.settings', 'Settings');
      content.append(
        group(label('settings.appearance', 'Appearance'), [
          preview, glow, el('label', { class: 'tube-form-row' }, [label('settings.density', 'Density'), ' ', density])
        ]),
        group(label('settings.content_langs', 'Content languages'), [
          hint(label('settings.content_langs_hint', 'Select up to 10 languages.', { max: maxLanguages })), grid
        ]),
        group(label('settings.ui_lang', 'Interface language'), [ui]),
        group(label('settings.learning', 'Learning'), [learning]),
        group(label('settings.onion', 'Onion sources'), [
          onion, hint(label('settings.onion_hint', 'Tor must be installed and running on the host.'))
        ])
      );
    }

    function save(patch) {
      run(content, async () => {
        settings = (await post('/settings', patch)).settings;
        if (patch.onion_enabled) localStorage.setItem('tube:onion_notice_shown', '1');
        if (patch.ui_lang || patch.langs) {
          const language = settings.ui_lang || 'en';
          localStorage.setItem('tube:lang', JSON.stringify({
            code: language, ui: language, content: settings.langs || []
          }));
          if (patch.ui_lang) {
            uiLanguage = language;
            document.documentElement.dir = ['ar', 'he', 'fa', 'ur'].includes(language) ? 'rtl' : 'ltr';
            const badge = document.getElementById('tube-lang-code');
            if (badge) badge.textContent = language.toUpperCase();
          }
        }
        render();
      }, render);
    }
    render();
  };

  function stat(title, value) {
    return el('div', { class: 'tube-nn-stat' }, [el('strong', {}, [title]), ' ', String(value)]);
  }

  views.taste = async function (container) {
    const content = frame(container, label('nav.taste', 'Taste profile'), 'tube-taste-wrap');
    const none = label('taste.none', 'None yet');

    async function refresh() {
      const [taste, nn, settings] = await Promise.all([api('/taste/status'), api('/nn/status'), api('/settings')]);
      const learning = settings.learning !== false;
      const interests = (taste.top_interests || []).map(({ term, weight }) =>
        el('li', { class: 'tube-interest-row' }, [stat(term, Number(weight).toFixed(3))]));

      function action(title, path, body, prompt) {
        return button(title, () => {
          if (prompt && !window.confirm(prompt)) return;
          run(content, async () => {
            await post(path, body);
            await refresh();
          });
        });
      }

      content.textContent = '';
      content.append(
        group(label('taste.explainable', 'What shapes your recommendations'), [
          hint(label('taste.weight_hint', 'Higher interest weights give matching topics more influence.')),
          interests.length ? el('ul', {}, interests) : hint(none),
          stat(label('taste.preferred_langs', 'Preferred languages'), (taste.preferred_langs || []).join(', ') || none),
          stat(label('taste.duration_band', 'Preferred duration'), taste.preferred_duration_band || none),
          stat(label('taste.excluded_channels', 'Excluded channels'), (taste.excluded_channels || []).length),
          stat(label('taste.excluded_sources', 'Excluded sources'), (taste.excluded_sources || []).length),
          stat(label('taste.events', 'Events learned from'), taste.events_count || 0),
          stat(label('taste.learning_status', 'Learning'), learning ? label('taste.learning_on', 'On') : label('taste.learning_off', 'Paused')),
          ...(learning ? [action(label('settings.pause_profile', 'Pause learning'), '/profile/pause')] : []),
          action(label('settings.reset_profile', 'Reset profile'), '/profile/reset', {}, label('settings.confirm_reset_profile', 'Reset your learned interests?'))
        ]),
        group(label('taste.nn_status', 'Neural ranker'), [
          stat(label('taste.samples', 'Samples'), nn.samples),
          stat(label('taste.blend', 'Ranking blend'), Number(nn.blend).toFixed(2)),
          stat(label('taste.version', 'Version'), nn.version),
          action(label('taste.nn_train', 'Train ranker'), '/nn/train', { epochs: 1 }),
          action(label('taste.nn_reset', 'Reset ranker'), '/nn/reset', {}, label('taste.confirm_nn_reset', 'Reset the neural ranker?'))
        ])
      );
    }
    await refresh();
  };
})();
