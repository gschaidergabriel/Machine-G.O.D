(function () {
  'use strict';

  const tube = window.EntityTube;
  const { api, card, el, nav, skeleton, t, toast } = tube;
  const streamPath = location.protocol + '//' + location.hostname + ':8872/tube/stream?id=';

  function button(key, onclick, danger = false) {
    return el('button', {
      type: 'button',
      class: 'tube-btn tube-btn-sm' + (danger ? ' tube-btn-danger' : ''),
      onclick
    }, [t(key)]);
  }

  function empty(key) {
    return el('p', { class: 'tube-empty' }, [t(key)]);
  }

  function header(title, actions) {
    return el('div', { class: 'tube-view-header' }, [el('h2', {}, [title]), ...actions]);
  }

  function post(path, data) {
    return api(path, { method: 'POST', body: JSON.stringify(data) });
  }

  function mount(container, path, render) {
    const panel = el('section', { class: 'tube-library' }, []);
    container.textContent = '';
    container.append(panel);
    let pending = false;

    async function load() {
      panel.textContent = '';
      panel.append(skeleton());
      try {
        const data = await api(path);
        if (!panel.parentNode) return;
        panel.textContent = '';
        panel.append(...render(data, change));
      } catch (error) {
        panel.textContent = '';
        panel.append(el('p', { class: 'tube-error', role: 'alert' }, [
          t('common.error') + ' ' + error.message
        ]));
      }
    }

    async function change(route, body, success, after = load) {
      if (pending) return;
      pending = true;
      try {
        await post(route, body);
        if (!panel.parentNode) return;
        toast(t(success));
        await after();
      } catch (error) {
        if (panel.parentNode) toast(t('common.error') + ' ' + error.message, 'error');
      } finally {
        pending = false;
      }
    }

    return load();
  }

  function askName(key, current = '') {
    const name = window.prompt(t(key), current);
    return name === null ? '' : name.trim();
  }

  function playlistActions(playlist, change, detail) {
    const { id: pid, name } = playlist;
    return [
      button('playlist.rename', () => {
        const next = askName('playlist.rename_prompt', name);
        if (next && next !== name) {
          return change('/playlists/rename', { pid, name: next }, 'playlist.renamed');
        }
      }),
      button('playlist.delete', () => {
        if (!window.confirm(t('playlist.delete_confirm', { name }))) return;
        const body = { pid };
        if (detail) {
          return change('/playlists/delete', body, 'playlist.deleted', () => nav('playlists'));
        }
        return change('/playlists/delete', body, 'playlist.deleted');
      }, true)
    ];
  }

  function playAll(items, slot) {
    if (slot.firstChild) return;
    let index = 0;
    const title = el('h3', {}, []);
    const player = el('video', {
      class: 'tube-video',
      controls: '',
      playsinline: '',
      'aria-label': t('playlist.play_all'),
      style: 'display:block;width:100%;max-height:60vh'
    }, []);
    slot.append(title, player);

    function start() {
      const item = items[index];
      title.textContent = item.title;
      player.src = streamPath + encodeURIComponent(item.id);
      player.play().catch(() => {});
    }

    player.addEventListener('play', () => {
      const { id, title, channel, source, duration } = items[index];
      post('/event', { type: 'play', id, title, channel, source, duration }).catch(() => {});
    });
    player.addEventListener('ended', () => {
      if (index + 1 < items.length) {
        index += 1;
        start();
      } else {
        slot.textContent = '';
      }
    });
    player.addEventListener('error', () => {
      if (!slot.isConnected) return;
      toast(t('common.error'), 'error');
      slot.textContent = '';
    });
    start();
  }

  tube.views.playlists = function (container, params = {}) {
    return mount(container, '/playlists', ({ playlists }, change) => {
      const list = playlists || [];
      if (params.pid) {
        const playlist = list.find(item => item.id === params.pid);
        const back = button('nav.playlists', () => nav('playlists'));
        if (!playlist) {
          return [header(t('nav.playlists'), [back]), empty('playlist.not_found')];
        }

        const items = playlist.items || [];
        const slot = el('div', { class: 'tube-playlist-player' }, []);
        const actions = [back, ...playlistActions(playlist, change, true)];
        if (items.length) actions.push(button('playlist.play_all', () => playAll(items, slot)));

        const content = items.length ? el('div', { class: 'tube-cards' }, items.map(item => {
          const tile = card(item);
          const remove = button('playlist.remove', event => {
            event.stopPropagation();
            return change('/playlists/remove', { pid: playlist.id, id: item.id }, 'playlist.removed');
          }, true);
          tile.append(el('div', { class: 'tube-card-actions' }, [remove]));
          return tile;
        })) : empty('playlist.empty_items');
        return [header(playlist.name, actions), slot, content];
      }

      const create = button('playlist.create', () => {
        const name = askName('playlist.create_prompt');
        if (name) return change('/playlists', { name }, 'playlist.created');
      });
      const content = list.length ? el('div', { class: 'tube-pl-list' }, list.map(playlist =>
        el('div', { class: 'tube-pl-row' }, [
          el('div', { class: 'tube-pl-info' }, [
            el('h3', { class: 'tube-pl-name' }, [playlist.name]),
            el('p', { class: 'tube-pl-meta' }, [(playlist.items || []).length + ' ' + t('playlist.items')])
          ]),
          el('div', { class: 'tube-pl-actions' }, [
            button('playlist.open', () => nav('playlists', { pid: playlist.id })),
            ...playlistActions(playlist, change, false)
          ])
        ])
      )) : empty('playlist.empty');
      return [header(t('nav.playlists'), [create]), content];
    });
  };

  tube.views.history = function (container) {
    return mount(container, '/history', ({ items = [] }, change) => {
      const actions = [];
      if (items.length) {
        actions.push(button('history.clear', () => {
          if (window.confirm(t('history.clear_confirm'))) {
            return change('/history/clear', {}, 'history.cleared');
          }
        }, true));
      }
      const content = items.length
        ? el('div', { class: 'tube-cards' }, items.map(item => card(item)))
        : empty('history.empty');
      return [header(t('nav.history'), actions), content];
    });
  };

  tube.views.subs = function (container) {
    return mount(container, '/subs', ({ subscriptions = [] }, change) => {
      const content = subscriptions.length
        ? el('div', { class: 'tube-subs-list' }, subscriptions.map(({ channel_id, name }) =>
          el('div', { class: 'tube-sub-row' }, [
            el('div', { class: 'tube-sub-info' }, [
              el('h3', {}, [name]),
              el('p', { class: 'tube-sub-id' }, [channel_id])
            ]),
            button('subs.unsubscribe', () => {
              if (window.confirm(t('subs.unsubscribe_confirm', { name }))) {
                return change('/unsubscribe', { channel_id }, 'subs.unsubscribed');
              }
            }, true)
          ])
        ))
        : empty('subs.empty');
      return [header(t('nav.subs'), []), content];
    });
  };
})();
