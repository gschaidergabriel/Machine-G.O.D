(function(){
  'use strict';

  const ET = window.EntityTube;
  const t = ET.t;
  const el = ET.el;
  const api = ET.api;
  const toast = ET.toast;
  const nav = ET.nav;
  const state = ET.state;

  ET.views.watch = function(container, params){
    container.innerHTML = '';
    const id = params.id;
    if(!id){
      container.append(el('div', { class: 'tube-error' }, [t('watch.noid')]));
      return;
    }

    const wrap = el('div', { class: 'tube-watch' + (ET.prefs && ET.prefs.get('theater') ? ' theater' : '') });
    const main = el('div', { class: 'tube-watch-main' });
    const side = el('div', { class: 'tube-watch-side' });
    wrap.append(main, side);
    container.append(wrap);

    function load(){
      main.innerHTML = '';
      side.innerHTML = '';
      for(let i=0;i<3;i++) main.append(el('div', { class: 'tube-skeleton' }));

      api('/tube/video?id=' + encodeURIComponent(id))
        .then(r => {
          const v = r.video;
          renderPlayer(v);
          renderMeta(v);
          renderRelated(r.related || []);
          api('/tube/event', { method: 'POST', body: JSON.stringify({ type: 'open', video: v }) }).catch(()=>{});
        })
        .catch(e => {
          main.innerHTML = '';
          main.append(el('div', { class: 'tube-error' }, [t('common.error') + ': ' + e.message]));
        });
    }

    function renderPlayer(v){
      main.innerHTML = '';
      const pw = el('div', { class: 'tube-player-wrap' });
      const vid = el('video', {
        class: 'tube-video',
        controls: true,
        playsinline: true,
        preload: 'metadata'
      });
      vid.onplay = () => api('/tube/event', { method: 'POST', body: JSON.stringify({ type: 'play', id: v.id }) }).catch(()=>{});
      vid.onended = () => {
        if(ET.prefs.get('autonext') !== false && side.dataset.nextId) nav('watch', { id: side.dataset.nextId });
      };
      pw.append(vid);
      ET.state.player = { vid, id, title: v.title };
      const resume = ET.ux ? ET.ux.takeMini(id) : null;
      const startAt = resume != null ? resume : Number(params.t) || 0;
      if(startAt > 0){
        vid.addEventListener('loadedmetadata', () => { vid.currentTime = startAt; if(resume != null) vid.play().catch(()=>{}); }, { once: true });
      }

      const vr = el('div', { class: 'tube-vlc-row' });
      [['play_vlc', false], ['play_vlc_full', true]].forEach(([k, fs]) => {
        const b = el('button', { class: 'tube-btn tube-btn-vlc' + (fs===null?' tube-btn-secondary':'') }, [t('watch.' + k)]);
        b.onclick = fs===null ? () => vid.play().catch(()=>{}) : () => playVlc(v.id, fs);
        if(fs === false){
          vid.addEventListener('error', () => {
            toast(t('watch.playback_error'), 'error');
            b.textContent = t('watch.open_vlc');
          }, { once: true });
        }
        vr.append(b);
      });
      // remembered volume, speed, subtitles, resume position; double-click toggles fullscreen
      const P = ET.prefs, posKey = 'tube:pos';
      const readPos = () => { try { return JSON.parse(localStorage.getItem(posKey) || '{}'); } catch(e) { return {}; } };
      const writePos = (t0) => { const m = readPos(); if(t0 > 5 && vid.duration && t0 < vid.duration - 10) m[id] = Math.floor(t0); else delete m[id];
        const k = Object.keys(m); if(k.length > 200) delete m[k[0]]; try { localStorage.setItem(posKey, JSON.stringify(m)); } catch(e) {} };
      if(P.get('vol') != null) vid.volume = P.get('vol');
      if(P.get('muted') != null) vid.muted = !!P.get('muted');
      if(P.get('rate')) vid.defaultPlaybackRate = vid.playbackRate = P.get('rate');
      vid.addEventListener('volumechange', () => { P.set('vol', vid.volume); P.set('muted', vid.muted); });
      vid.addEventListener('ratechange', () => P.set('rate', vid.playbackRate));
      let lastSave = 0;
      vid.addEventListener('timeupdate', () => { const n = Date.now(); if(n - lastSave > 5000){ lastSave = n; writePos(vid.currentTime); } });
      vid.addEventListener('pause', () => writePos(vid.currentTime));
      vid.addEventListener('ended', () => writePos(0));
      vid.addEventListener('loadedmetadata', () => {
        const saved = readPos()[id];
        if(saved && !(Number(params.t) > 0) && !(resume != null)) vid.currentTime = saved;
        const want = P.get('subs');
        for(const tr of vid.textTracks) tr.mode = (want && tr.language === want) ? 'showing' : 'disabled';
      }, { once: true });
      vid.textTracks.addEventListener && vid.textTracks.addEventListener('change', () => {
        const on = [...vid.textTracks].find(x => x.mode === 'showing'); P.set('subs', on ? on.language : '');
      });
      vid.addEventListener('dblclick', () => { if(document.fullscreenElement) document.exitFullscreen(); else vid.requestFullscreen && vid.requestFullscreen(); });
      const au = el('label', { class: 'tube-autonext' }, [
        el('input', { type: 'checkbox', checked: P.get('autonext') !== false, onchange: e => P.set('autonext', e.target.checked) }), ' Autoplay'
      ]);
      vid.src = ET.apiBase + '/tube/stream?id=' + encodeURIComponent(id); // the id the card used; v.id can carry a source prefix the stream rejects
      vid.addEventListener('loadedmetadata', () => { vid.play().catch(() => {}); }, { once: true });
      vr.append(au);
      pw.append(vr);

      const cw = el('div', { class: 'tube-vlc-ctl', hidden: true });
      ['pause','play','stop','fullscreen'].forEach(cmd => {
        const b = el('button', { class: 'tube-btn tube-btn-sm' }, [cmd]);
        b.onclick = () => ctlVlc(cmd);
        cw.append(b);
      });
      const si = el('input', { type: 'number', placeholder: t('watch.seek_ph'), class: 'tube-inp-sm' });
      const sb = el('button', { class: 'tube-btn tube-btn-sm' }, [t('watch.seek')]);
      sb.onclick = () => ctlVlc('seek', si.value);
      cw.append(si, sb);
      const vi = el('input', { type: 'number', placeholder: t('watch.volume_ph'), class: 'tube-inp-sm', min: '0', max: '512' });
      const vb = el('button', { class: 'tube-btn tube-btn-sm' }, [t('watch.volume')]);
      vb.onclick = () => ctlVlc('volume', vi.value);
      cw.append(vi, vb);
      pw.append(cw);
      main.append(pw);
    }

    function renderMeta(v){
      const mt = el('div', { class: 'tube-meta' });
      mt.append(el('h1', { class: 'tube-title' }, [v.title]));

      const cr = el('div', { class: 'tube-chan-row' });
      cr.append(
        el('img', { class: 'tube-avatar', src: ET.apiBase + '/tube/thumb?id=' + encodeURIComponent(v.channel_id||''), alt: '' }),
        el('span', { class: 'tube-chan-name' }, [v.channel])
      );
      const sb = el('button', { class: 'tube-btn tube-btn-sub' }, [t('watch.subscribe')]);
      sb.onclick = () => toggleSub(v.channel_id, sb);
      cr.append(sb);
      mt.append(cr);

      const ar = el('div', { class: 'tube-act-row' });
      const lb = el('button', { class: 'tube-btn tube-btn-icon' }, ['👍']);
      lb.onclick = () => api('/tube/like', { method: 'POST', body: JSON.stringify({ id: v.id }) })
        .then(() => lb.classList.toggle('active'))
        .catch(()=>{});
      const svb = el('button', { class: 'tube-btn tube-btn-icon' }, ['💾']);
      svb.onclick = () => showSaveMenu(v, svb);
      ar.append(lb, svb);
      mt.append(ar);

      const dw = el('div', { class: 'tube-desc-wrap' });
      const db = el('button', { class: 'tube-desc-toggle' }, [t('watch.show_more')]);
      const dt = el('div', { class: 'tube-desc', hidden: true }, [v.description || '']);
      db.onclick = () => {
        dt.hidden = !dt.hidden;
        db.textContent = dt.hidden ? t('watch.show_more') : t('watch.show_less');
      };
      dw.append(db, dt);
      mt.append(dw);
      main.append(mt);
    }

    function renderRelated(items){
      side.append(el('h2', { class: 'tube-section-title' }, [t('watch.related')]));
      const list = el('div', { class: 'tube-related-list' });
      items.slice(0, 20).forEach((it, i) => {
        if(i === 0) side.dataset.nextId = it.id;
        const row = el('div', { class: 'tube-related-row', 'data-id': it.id });
        const th = el('div', { class: 'tube-related-thumb' });
        const img = el('img', { src: ET.apiBase + '/tube/thumb?id=' + encodeURIComponent(it.id), alt: '', loading: 'lazy' });
        if(it.duration) th.append(el('span', { class: 'tube-duration' }, [formatDur(it.duration)]));
        th.append(img);
        const mt = el('div', { class: 'tube-related-meta' });
        mt.append(
          el('div', { class: 'tube-related-title' }, [it.title]),
          el('div', { class: 'tube-related-chan' }, [it.channel])
        );
        row.append(th, mt);
        row.onclick = () => nav('watch', { id: it.id });
        list.append(row);
      });
      side.append(list);
    }

    function playVlc(v, fs){
      api('/tube/vlc/play', { method: 'POST', body: JSON.stringify({ id: v, fullscreen: fs }) })
        .then(r => { if(r.pid) document.querySelector('.tube-vlc-ctl').hidden = false; })
        .catch(e => toast(t('common.error') + ': ' + e.message, 'error'));
    }

    function ctlVlc(cmd, val){
      const body = { cmd };
      if(val !== undefined) body[cmd === 'seek' ? 'position' : 'volume'] = Number(val);
      api('/tube/vlc/ctl', { method: 'POST', body: JSON.stringify(body) })
        .catch(e => toast(e.message, 'error'));
    }

    function toggleSub(cid, btn){
      if(!cid) return;
      const sub = btn.classList.toggle('subscribed');
      api('/tube/' + (sub ? 'subscribe' : 'unsubscribe'), { method: 'POST', body: JSON.stringify({ channel_id: cid }) })
        .catch(() => btn.classList.toggle('subscribed'));
    }

    function showSaveMenu(v, anchor){
      api('/tube/playlists')
        .then(r => {
          const menu = el('div', { class: 'tube-menu' });
          (r.playlists || []).forEach(pl => {
            const item = el('label', { class: 'tube-menu-item' });
            const cb = el('input', { type: 'checkbox' });
            cb.onchange = () => {
              api('/tube/playlists/' + (cb.checked ? 'add' : 'remove'), {
                method: 'POST',
                body: JSON.stringify({ pid: pl.id, video: { id: v.id, title: v.title, channel: v.channel, duration: v.duration, thumb: v.thumb, source: v.source, url: v.url } })
              })
                .then(() => toast(t('watch.saved')))
                .catch(()=>{});
              menu.remove();
            };
            item.append(cb, el('span', {}, [pl.name]));
            menu.append(item);
          });
          const createBtn = el('button', { class: 'tube-menu-create' }, [t('watch.create_playlist')]);
          createBtn.onclick = () => {
            const name = prompt(t('watch.playlist_name'));
            if(name){
              api('/tube/playlists', { method: 'POST', body: JSON.stringify({ name }) })
                .then(r => api('/tube/playlists/add', {
                  method: 'POST',
                  body: JSON.stringify({ pid: r.id, video: { id: v.id, title: v.title, channel: v.channel, duration: v.duration, thumb: v.thumb, source: v.source, url: v.url } })
                }))
                .then(() => toast(t('watch.saved')))
                .catch(()=>{});
            }
            menu.remove();
          };
          menu.append(createBtn);
          document.body.append(menu);
          const rc = anchor.getBoundingClientRect();
          menu.style.top = rc.bottom + 'px';
          menu.style.left = rc.left + 'px';
          setTimeout(() => document.addEventListener('click', function f(e){
            if(!menu.contains(e.target)){
              menu.remove();
              document.removeEventListener('click', f);
            }
          }), 0);
        })
        .catch(()=>{});
    }

    function formatDur(s){
      const h = Math.floor(s/3600), m = Math.floor((s%3600)/60), sec = s%60;
      return (h?h+':':'') + String(m).padStart(2,'0') + ':' + String(sec).padStart(2,'0');
    }

    load();
  };
})();
