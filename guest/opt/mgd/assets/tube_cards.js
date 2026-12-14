(function(){
    var TUBE_CARDS = {
        dismissedKey: "tube_dismissed",
        pollInterval: 4000,
        lastTs: 0,
        timer: null,
        dock: null,
        hostBase: "",
        api: null,
        el: null,
        t: null
    };

    function init(){
        if (TUBE_CARDS.dock) return;
        var bar = document.getElementById("p-mg");
        if (!bar) return;
        TUBE_CARDS.hostBase = location.protocol + "//" + location.hostname + ":8872";
        if (window.EntityTube && EntityTube.api){
            TUBE_CARDS.api = EntityTube.api;
            TUBE_CARDS.el = EntityTube.el;
            TUBE_CARDS.t = EntityTube.t;
        }
        buildDock(bar);
        restoreDismissed();
        startPoll();
    }

    function buildDock(parent){
        var dock = TUBE_CARDS.el("div", {class: "tube-cards", id: "tube-dock"}, []);
        parent.appendChild(dock);
        TUBE_CARDS.dock = dock;
    }

    function restoreDismissed(){
        try{
            var raw = sessionStorage.getItem(TUBE_CARDS.dismissedKey);
            if (raw) TUBE_CARDS.dismissed = new Set(JSON.parse(raw));
            else TUBE_CARDS.dismissed = new Set();
        }catch(e){ TUBE_CARDS.dismissed = new Set(); }
    }

    function saveDismissed(){
        try{ sessionStorage.setItem(TUBE_CARDS.dismissedKey, JSON.stringify(Array.from(TUBE_CARDS.dismissed))); }catch(e){}
    }

    function startPoll(){
        if (TUBE_CARDS.timer) return;
        pollOnce();
        TUBE_CARDS.timer = setInterval(pollOnce, TUBE_CARDS.pollInterval);
    }

    function pollOnce(){
        var url = TUBE_CARDS.hostBase + "/api/video?after=" + encodeURIComponent(TUBE_CARDS.lastTs);
        fetchWithMGD(url)
            .then(function(r){ return r.json(); })
            .then(function(data){
                var videos = data && data.videos ? data.videos : [];
                videos.forEach(processEntry);
                if (videos.length) TUBE_CARDS.lastTs = Math.max(TUBE_CARDS.lastTs, videos[videos.length-1].ts || 0);
            })
            .catch(function(){});
    }

    function fetchWithMGD(url, opts){
        opts = opts || {};
        opts.headers = opts.headers || {};
        opts.headers["X-MGD"] = "1";
        return fetch(url, opts);
    }

    function processEntry(entry){
        if (!entry || !entry.id) return;
        if (TUBE_CARDS.dismissed.has(entry.id)) return;
        if (document.getElementById("tube-card-" + entry.id)) return;

        var title = entry.title || entry.url;
        var vid = entry.vid || "";
        var thumbUrl = vid ? (TUBE_CARDS.hostBase + "/tube/thumb?id=" + encodeURIComponent(vid)) : "";
        var metaUrl = TUBE_CARDS.hostBase + "/tube/video?id=" + encodeURIComponent(entry.id);

        fetchWithMGD(metaUrl)
            .then(function(r){ return r.json(); })
            .then(function(meta){
                var video = meta && meta.video ? meta.video : null;
                if (video){
                    title = video.title || title;
                    thumbUrl = video.thumb ? (TUBE_CARDS.hostBase + "/tube/thumb?id=" + encodeURIComponent(video.id)) : thumbUrl;
                }
                renderCard(entry.id, title, video ? video.channel : "", thumbUrl, entry.url, video);
            })
            .catch(function(){
                renderCard(entry.id, title, "", thumbUrl, entry.url, null);
            });
    }

    function renderCard(id, title, channel, thumbUrl, url, meta){
        var dock = TUBE_CARDS.dock;
        if (!dock) return;

        var card = TUBE_CARDS.el("div", {class: "tube-card", id: "tube-card-" + id}, [
            TUBE_CARDS.el("img", {class: "tube-thumb", src: thumbUrl || "", alt: "", loading: "lazy"}, []),
            TUBE_CARDS.el("div", {class: "tube-info"}, [
                TUBE_CARDS.el("div", {class: "tube-title"}, [document.createTextNode(title)]),
                channel ? TUBE_CARDS.el("div", {class: "tube-channel"}, [document.createTextNode(channel)]) : null
            ].filter(Boolean)),
            TUBE_CARDS.el("div", {class: "tube-actions"}, [
                TUBE_CARDS.el("button", {class: "tube-btn tube-play", type: "button"}, [document.createTextNode(TUBE_CARDS.t ? TUBE_CARDS.t("watch.play_vlc") : "Play")]),
                TUBE_CARDS.el("button", {class: "tube-btn tube-fullscreen", type: "button"}, [document.createTextNode(TUBE_CARDS.t ? TUBE_CARDS.t("watch.play_vlc_full") : "Fullscreen")]),
                TUBE_CARDS.el("button", {class: "tube-btn tube-here", type: "button"}, [document.createTextNode(TUBE_CARDS.t ? TUBE_CARDS.t("watch.play_here") : "Play here")]),
                TUBE_CARDS.el("button", {class: "tube-btn tube-dismiss", type: "button", "aria-label": TUBE_CARDS.t ? TUBE_CARDS.t("common.dismiss") : "Dismiss"}, [document.createTextNode("×")])
            ])
        ]);

        var actions = card.querySelector(".tube-actions");
        actions.querySelector(".tube-play").onclick = function(){ playVlc(url, false); };
        actions.querySelector(".tube-fullscreen").onclick = function(){ playVlc(url, true); };
        actions.querySelector(".tube-here").onclick = function(){ playHere(url, meta); };
        actions.querySelector(".tube-dismiss").onclick = function(){ dismiss(id); };

        dock.appendChild(card);
    }

    function playVlc(videoUrl, fullscreen){
        fetchWithMGD(TUBE_CARDS.hostBase + "/tube/vlc/play", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({url: videoUrl, fullscreen: fullscreen})
        }).catch(function(){});
        postEvent("play", {url: videoUrl, fullscreen: fullscreen});
    }

    function playHere(videoUrl, meta){
        var panel = TUBE_CARDS.el("div", {class: "tube-panel"}, [
            TUBE_CARDS.el("video", {controls: true, autoplay: true, src: TUBE_CARDS.hostBase + "/tube/stream?id=" + encodeURIComponent(meta?.id || videoUrl)}, []),
            TUBE_CARDS.el("button", {class: "tube-close", type: "button"}, [document.createTextNode("×")])
        ]);
        panel.querySelector(".tube-close").onclick = function(){ panel.remove(); };
        document.body.appendChild(panel);
        postEvent("open", {url: videoUrl});
    }

    function dismiss(id){
        TUBE_CARDS.dismissed.add(id);
        saveDismissed();
        var card = document.getElementById("tube-card-" + id);
        if (card) card.remove();
        postEvent("skip", {id: id});
    }

    function postEvent(type, payload){
        fetchWithMGD(TUBE_CARDS.hostBase + "/tube/event", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({type: type, video: payload})
        }).catch(function(){});
    }

    if (document.readyState === "loading"){
        document.addEventListener("DOMContentLoaded", init);
    }else{
        init();
    }
})();