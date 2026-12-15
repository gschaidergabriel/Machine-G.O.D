(function(){
  'use strict';

  const { api, el, nav, skeleton, skeletons, t, toast, views } = window.EntityTube;
  const base = location.protocol + '//' + location.hostname + ':8872';
  const categories = { all: 'All', music: 'Music', gaming: 'Gaming', science: 'Science',
    news: 'News', tech: 'Technology', documentary: 'Documentary' };
  const sources = { all: 'All', youtube: 'YouTube', bilibili: 'Bilibili', niconico: 'Niconico',
    dailymotion: 'Dailymotion', peertube: 'PeerTube', archive: 'Internet Archive',
    templates: 'Templates', tv: 'TV' };

  function label(key, fallback){
    const value = t(key);
    return value === key ? fallback : value;
  }

  function routeParams(view, params){
    const prefix = '#tube/' + view + '/';
    return location.hash.startsWith(prefix)
      ? Object.fromEntries(new URLSearchParams(location.hash.slice(prefix.length)))
      : params;
  }

  function path(route, params){
    return route + '?' + new URLSearchParams(params);
  }

  function message(key, fallback, error){
    return el('p', { class: error ? 'tube-error' : 'tube-empty', role: error ? 'alert' : 'status' }, [
      label(key, fallback)
    ]);
  }

  function chips(options, selected, namespace, select){
    return el('div', { class: 'tube-chip-row' },
      Object.entries(options).map(([id, name]) => el('button', {
        type: 'button',
        class: 'tube-chip' + (id === selected ? ' active' : ''),
        'aria-pressed': String(id === selected),
        onclick: () => select(id)
      }, [label(namespace + id, name)])));
  }

  function duration(seconds){
    const total = Math.floor(seconds);
    const minutes = Math.floor(total / 60);
    const hours = Math.floor(minutes / 60);
    const pad = value => String(value).padStart(2, '0');
    return (hours ? hours + ':' + pad(minutes % 60) : minutes) + ':' + pad(total % 60);
  }

  function open(item){
    if (item.source === 'youtube' && views.watch) {
      nav('watch', { id: item.id });
      return;
    }
    const body = item.url ? { url: item.url } : { id: item.id };
    api('/vlc/play', { method: 'POST', body: JSON.stringify(body) })
      .then(() => {
        if (!/^[A-Za-z0-9_:.\-]{3,80}$/.test(item.id)) return;
        for (const type of ['open', 'play']) {
          api('/event', { method: 'POST', body: JSON.stringify({ ...item, type }) }).catch(() => {});
        }
      })
      .catch(() => toast(label('common.error', 'Something went wrong.'), 'error'));
  }

  function video(item, list){
    const title = item.title || label('common.untitled', 'Untitled');
    const media = el('div', {
      class: list ? 'tube-list-thumb' : 'tube-thumb'
    }, [
      el('img', { src: base + path('/tube/thumb', { id: item.id }), alt: '', loading: 'lazy',
        onerror: event => { event.currentTarget.hidden = true; } })
    ]);
    if (Number(item.duration) > 0) {
      media.append(el('span', { class: 'tube-dur' },
        [duration(item.duration)]));
    }
    const openButton = el('button', {
      type: 'button', class: 'tube-open',
      onclick: () => open(item)
    }, [title]);
    media.addEventListener('click', () => open(item));

    const details = [el('h3', { class: list ? 'tube-list-title' : 'tube-title' }, [openButton])];
    if (item.channel) {
      details.push(el('button', {
        type: 'button', class: 'tube-chan',
        onclick: () => nav('channel', item.channel_id ? { id: item.channel_id, name: item.channel } : { q: item.channel })
      }, [item.channel]));
    }
    if (item.source) {
      details.push(el('div', { class: 'tube-meta' },
        [label('search.source.' + item.source, sources[item.source] || item.source)]));
    }
    return el('article', { class: list ? 'tube-list-row' : 'tube-card', 'data-id': item.id }, [
      media, el('div', { class: list ? 'tube-list-meta' : 'tube-info' }, details)
    ]);
  }

  const BATCH = 12;
  function fill(target, items, list){
    if(!items.length){ target.replaceChildren(message('common.empty', 'No videos found.')); return; }
    let shown = 0;
    const nKey = 'tube:n:' + location.hash;
    let want = Number(sessionStorage.getItem(nKey)) || 0;
    const more = el('button', { class: 'tube-btn tube-more', type: 'button' }, [t('watch.show_more')]);
    function next(){
      const take = Math.max(BATCH, want - shown); want = 0;
      const chunk = items.slice(shown, shown + take).map((item, i) => { const node = video(item, list); node.style.setProperty('--i', i); return node; });
      shown += chunk.length;
      try { sessionStorage.setItem(nKey, String(shown)); } catch(e) {}
      more.remove();
      target.append(...chunk);
      if(shown < items.length){ target.append(more); watch(); }
    }
    let io = null;
    function watch(){
      if(io) io.disconnect();
      if(!('IntersectionObserver' in window)) return;
      io = new IntersectionObserver(es => { if(es.some(e => e.isIntersecting)) next(); }, { rootMargin: '400px' });
      io.observe(more);
    }
    more.onclick = next;
    target.replaceChildren();
    next();
  }

  async function load(target, url, list, render = fill){
    let lg = ''; try { lg = JSON.parse(localStorage.getItem('tube:lang')).content.join(); } catch(e) {}
    const key = 'tube:c:' + url + '|' + lg;
    let cached = null;
    try { cached = JSON.parse(localStorage.getItem(key) || 'null'); } catch(e) {}
    if(cached && cached.length) render(target, cached, list); // instant paint from the last visit, refreshed below
    try {
      const { items } = await api(url);
      try { localStorage.setItem(key, JSON.stringify(items.slice(0, 48))); } catch(e) {}
      if(!cached || JSON.stringify(cached.map(i => i.id)) !== JSON.stringify(items.slice(0, 48).map(i => i.id))) render(target, items, list);
    } catch {
      if(cached && cached.length) return;
      target.replaceChildren(message('common.error', 'Something went wrong.', true));
    }
  }

  // structured start page: one titled shelf per group, each a snap-scrolling row with "show all"
  const SHELF = 10;
  function shelves(target, items, list){
    if(!items.length){ target.replaceChildren(message('common.empty', 'No videos found.')); return; }
    const groups = [];
    const quick = items.filter(i => i.duration && i.duration < 300);
    if(quick.length >= 4) groups.push([t('home.quick') === 'home.quick' ? 'Quick watches' : t('home.quick'), quick]);
    const bySrc = {};
    items.forEach(i => { (bySrc[i.source || 'other'] = bySrc[i.source || 'other'] || []).push(i); });
    Object.keys(bySrc).forEach(k => groups.push([sources[k] || k, bySrc[k]]));
    target.replaceChildren(...groups.map(([name, arr]) => {
      const row = el('div', { class: 'tube-rec-row tube-shelf-row' });
      const section = el('section', { class: 'tube-shelf' });
      const head = el('div', { class: 'tube-shelf-head' }, [el('h2', { class: 'tube-section-title' }, [name]), el('span', { class: 'tube-shelf-count' }, [String(arr.length)])]);
      row.append(...arr.slice(0, SHELF).map((item, i) => { const n = video(item, list); n.style.setProperty('--i', i); return n; }));
      if(arr.length > SHELF){
        const all = el('button', { class: 'tube-btn tube-btn-sm', type: 'button' }, [t('watch.show_more') + ' (' + arr.length + ')']);
        all.onclick = () => { const g = el('div', { class: 'tube-grid' }); fill(g, arr, list); row.replaceWith(g); all.remove(); };
        head.append(all);
      }
      section.append(head, row);
      return section;
    }));
  }

  views.home = function(container, params = {}){
    const { cat } = routeParams('home', params);
    const selected = Object.keys(categories).includes(cat) ? cat : 'all';
    const grid = el('div', { class: 'tube-shelves' }, [el('div', { class: 'tube-grid' }, skeletons(8))]);
    const recs = el('section', { class: 'tube-rec-section', hidden: '' });
    container.replaceChildren(chips(categories, selected, 'home.', id => nav('home', id === 'all' ? {} : { cat: id })), recs, grid);

    const heading = label('home.recommended', 'Recommended for you');
    api('/recs?n=12').then(({ items }) => {
      if (!items.length) return;
      const row = el('div', { class: 'tube-rec-row' });
      fill(row, items, false);
      recs.append(el('h2', { class: 'tube-section-title' }, [heading]), row);
      recs.hidden = false;
    }).catch(() => {});
    const query = selected === 'tech' ? 'technology' : selected;
    return load(grid, selected === 'all' ? '/home' : path('/search', { q: query }), false, shelves);
  };

  views.search = function(container, params = {}){
    const { q = '', src } = routeParams('search', params);
    const query = q.trim();
    const selected = Object.keys(sources).includes(src) ? src : 'all';
    const list = el('div', { class: 'tube-list' }, skeletons(4));
    const filters = chips(sources, selected, 'search.source.', id => {
      nav('search', id === 'all' ? { q: query } : { q: query, src: id });
    });
    container.replaceChildren(filters, list);
    if (!query) {
      list.replaceChildren(message('search.enter_query', 'Enter a search query.'));
      return;
    }
    const request = selected === 'all' ? { q: query } : { q: query, only: selected };
    return load(list, path('/search', request), true);
  };

  async function addSubscription(header, channelId, name){
    try {
      const { subscriptions } = await api('/subs');
      let subscribed = subscriptions.some(entry => entry.channel_id === channelId);
      const button = el('button', { type: 'button', class: 'tube-btn tube-btn-sub' });
      function update(){
        button.textContent = subscribed
          ? label('watch.unsubscribe', 'Unsubscribe')
          : label('watch.subscribe', 'Subscribe');
        button.setAttribute('aria-pressed', String(subscribed));
      }
      button.addEventListener('click', async () => {
        button.disabled = true;
        try {
          await api(subscribed ? '/unsubscribe' : '/subscribe', {
            method: 'POST', body: JSON.stringify({ channel_id: channelId, name: Array.from(name).slice(0, 80).join('') })
          });
          subscribed = !subscribed;
          update();
        } catch {
          toast(label('common.error', 'Something went wrong.'), 'error');
        } finally {
          button.disabled = false;
        }
      });
      update();
      header.append(button);
    } catch {
      header.append(message('common.error', 'Something went wrong.', true));
    }
  }

  views.channel = async function(container, params = {}){
    const { id = '', q = '', name = '' } = routeParams('channel', params);
    const channelId = id.trim();
    const query = q.trim();
    if (!channelId && !query) {
      container.replaceChildren(message('channel.noid', 'Choose a channel.'));
      return;
    }

    const title = name.trim() || query || channelId;
    const header = el('header', { class: 'tube-chan-header' }, [el('h1', {}, [title])]);
    const grid = el('div', { class: 'tube-grid' }, skeletons(8));
    container.replaceChildren(el('section', { class: 'tube-channel' }, [header, grid]));

    const request = channelId ? { id: channelId } : { q: query };
    await Promise.all([
      load(grid, path('/channel', request), false),
      addSubscription(header, channelId || query, title)
    ]);
  };
})();
