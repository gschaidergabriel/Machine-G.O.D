/* Claude-Code-desktop style chat tab over /api/chat/* + banner collapse on first typing. No secrets, no storage of text. */
(function(){
  var $=function(s,r){return (r||document).querySelector(s)};
  function ready(f){document.readyState!="loading"?f():document.addEventListener("DOMContentLoaded",f)}
  ready(function(){
    var hd=$("#hd");if(hd&&!$("#hdbg")){var bg=document.createElement("div");bg.id="hdbg";hd.insertBefore(bg,hd.firstChild)}
    var bar=$("#bar .tab-wrap"),panes=$("#panes");if(!bar||!panes)return;
    var tab=document.createElement("div");tab.className="tab tab-underline";tab.dataset.t="cc";tab.textContent="Chat";bar.insertBefore(tab,bar.firstChild);
    var p=document.createElement("div");p.className="pane";p.id="p-cc";
    p.innerHTML='<div id="cc-list"><div class="cc-empty">What shall we build?</div></div><div id="cc-bar"><div id="cc-box"><textarea id="cc-in" rows="1" placeholder="Message Machine God" aria-label="message"></textarea><button id="cc-go" title="Send" aria-label="send">↑</button></div><div id="cc-hint">Enter to send · Shift+Enter for a new line</div></div>';
    panes.appendChild(p);
    tab.addEventListener("click",function(){if(typeof act=="function")act("cc")});
    var list=$("#cc-list"),inp=$("#cc-in"),go=$("#cc-go"),busy=false,job=null;
    function add(cls,txt){var d=document.createElement("div");d.className=cls;d.textContent=txt;var e=$(".cc-empty",list);if(e)e.remove();list.appendChild(d);list.scrollTop=list.scrollHeight;return d}
    function typing(){document.body.classList.add("cc-typing")}
    inp.addEventListener("input",function(){if(inp.value)typing();inp.style.height="auto";inp.style.height=Math.min(inp.scrollHeight,window.innerHeight*.3)+"px"});
    inp.addEventListener("keydown",function(e){if(e.key=="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();send()}});
    go.addEventListener("click",send);
    function rid(){var a=new Uint8Array(16);crypto.getRandomValues(a);return Array.prototype.map.call(a,function(b){return("0"+b.toString(16)).slice(-2)}).join("")}
    function send(){
      var t=inp.value.trim();if(!t||busy)return;busy=true;go.disabled=true;typing();
      add("cc-u",t);inp.value="";inp.style.height="auto";var dots=add("cc-dots","");
      fetch("/api/chat/send",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:t,conv:"cc",request_id:rid()})})
        .then(function(r){return r.json()}).then(function(r){if(r.error)throw new Error(r.error);job=r.job;poll(r.job,0,dots)})
        .catch(function(e){dots.remove();add("cc-a","Error: "+e.message);busy=false;go.disabled=false});
    }
    function poll(j,after,dots){
      fetch("/api/chat/poll?job="+encodeURIComponent(j)+"&after="+after).then(function(r){return r.json()}).then(function(r){
        if(r.error)throw new Error(r.error);
        (r.events||[]).forEach(function(e){dots.remove();if(e.kind=="tool")add("cc-t",e.text);else if(e.kind=="text"||e.kind=="result")add("cc-a",e.text);dots=dots.isConnected?dots:add("cc-dots","")});
        if(r.done){dots.remove();busy=false;go.disabled=false;job=null;inp.focus();return}
        setTimeout(function(){poll(j,r.next,dots)},900);
      }).catch(function(e){dots.remove();add("cc-a","Error: "+e.message);busy=false;go.disabled=false});
    }
    /* typing anywhere (console, search...) also folds the banner */
    document.addEventListener("keydown",function(e){if(e.key&&e.key.length==1&&!e.ctrlKey&&!e.metaKey)typing()},true);
  });
})();
