(function(){
  'use strict';

  const { api, el, nav, skeleton, t, toast, views } = window.EntityTube;
  const base = location.protocol + '//' + location.hostname + ':8872';
  const categories = { all: 'All', music: 'Music', gaming: 'Gaming', science: 'Science',
    news: 'News', tech: 'Technology', documentary: 'Documentary' };
  const sources = { all: 'All', youtube: 'YouTube', bilibili: 'Bilibili', niconico: 'Niconico',
    dailymotion: 'Dailymotion', peertube: 'PeerTube', archive: 'Internet Archive',
    templates: 'Templates', tv: 'TV' };
  const gridStyle = 'display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,220px),1fr));gap:16px';
  const buttonStyle = 'font:inherit;color:inherit;background:#121214;border:1px solid #26262b;border-radius:8px;cursor:pointer';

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
    return el('div', { class: 'tube-chip-row', style: 'display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px' },
      Object.entries(options).map(([id, name]) => el('button', {
        type: 'button',
        class: 'tube-chip' + (id === selected ? ' active' : ''),
        'aria-pressed': String(id === selected),
        style: buttonStyle + ';padding:6px 12px' + (id === selected ? ';background:#c81e28' : ''),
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
      class: list ? 'tube-list-thumb' : 'tube-thumb',
      style: 'position:relative;aspect-ratio:16/9;background:#121214;overflow:hidden;border-radius:8px'
    }, [
      el('img', { src: base + path('/tube/thumb', { id: item.id }), alt: '', loading: 'lazy',
        style: 'display:block;width:100%;height:100%;object-fit:cover',
        onerror: event => { event.currentTarget.hidden = true; event.currentTarget.style.display = 'none'; } })
    ]);
    if (Number(item.duration) > 0) {
      media.append(el('span', { class: 'tube-dur', style: 'position:absolute;inset:auto 6px 6px auto;background:#0a0a0b;padding:2px 4px' },
        [duration(item.duration)]));
    }
    const openButton = el('button', {
      type: 'button', style: 'font:inherit;color:inherit;background:transparent;border:0;padding:0;text-align:start;cursor:pointer',
      onclick: () => open(item)
    }, [title]);
    media.addEventListener('click', () => open(item));
    media.style.cursor = 'pointer';

    const details = [el('h3', { class: list ? 'tube-list-title' : 'tube-title', style: 'margin:0' }, [openButton])];
    if (item.channel) {
      details.push(el('button', {
        type: 'button', class: 'tube-chan', style: buttonStyle + ';margin-block:4px;padding:2px 6px',
        onclick: () => nav('channel', item.channel_id ? { id: item.channel_id, name: item.channel } : { q: item.channel })
      }, [item.channel]));
    }
    if (item.source) {
      details.push(el('div', { class: 'tube-meta', style: 'color:#8a8a94' },
        [label('search.source.' + item.source, sources[item.source] || item.source)]));
    }
    const style = list
      ? 'display:grid;grid-template-columns:minmax(100px, min(42%,320px)) minmax(0,1fr);gap:16px'
      : 'display:grid;align-content:start;gap:8px';
    return el('article', { class: list ? 'tube-list-row' : 'tube-card', style }, [
      media, el('div', { class: list ? 'tube-list-meta' : 'tube-info' }, details)
    ]);
  }

  function fill(target, items, list){
    target.replaceChildren(...(items.length
      ? items.map(item => video(item, list))
      : [message('common.empty', 'No videos found.')]));
  }

  async function load(target, url, list){
    try {
      const { items } = await api(url);
      fill(target, items, list);
    } catch {
      target.replaceChildren(message('common.error', 'Something went wrong.', true));
    }
  }

  views.home = function(container, params = {}){
    const { cat } = routeParams('home', params);
    const selected = Object.keys(categories).includes(cat) ? cat : 'all';
    const grid = el('div', { class: 'tube-grid', style: gridStyle }, [skeleton()]);
    const recs = el('section', { class: 'tube-rec-section', hidden: '', style: 'margin-bottom:24px' });
    container.replaceChildren(chips(categories, selected, 'home.', id => nav('home', id === 'all' ? {} : { cat: id })), recs, grid);

    const heading = label('home.recommended', 'Recommended for you');
    api('/recs?n=12').then(({ items }) => {
      if (!items.length) return;
      const row = el('div', { class: 'tube-rec-row', style: 'display:grid;grid-auto-flow:column;grid-auto-columns:min(75%,240px);gap:16px;overflow-x:auto;padding-bottom:8px' });
      fill(row, items, false);
      recs.append(el('h2', { class: 'tube-section-title' }, [heading]), row);
      recs.hidden = false;
    }).catch(() => {});
    const query = selected === 'tech' ? 'technology' : selected;
    return load(grid, selected === 'all' ? '/home' : path('/search', { q: query }), false);
  };

  views.search = function(container, params = {}){
    const { q = '', src } = routeParams('search', params);
    const query = q.trim();
    const selected = Object.keys(sources).includes(src) ? src : 'all';
    const list = el('div', { class: 'tube-list', style: 'display:grid;gap:16px' }, [skeleton()]);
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
      const button = el('button', { type: 'button', class: 'tube-btn tube-btn-sub', style: buttonStyle });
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
    const grid = el('div', { class: 'tube-grid', style: gridStyle }, [skeleton()]);
    container.replaceChildren(el('section', { class: 'tube-channel' }, [header, grid]));

    const request = channelId ? { id: channelId } : { q: query };
    await Promise.all([
      load(grid, path('/channel', request), false),
      addSubscription(header, channelId || query, title)
    ]);
  };
})();
