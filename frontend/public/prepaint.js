// SPDX-License-Identifier: AGPL-3.0-or-later
// public/prepaint.js -- T1230. The pre-paint boot scripts, moved OUT of
// index.html so the page needs no inline <script> and CSP can run enforcing
// with a plain `script-src 'self'`.
//
// These five ran inline because they must execute BEFORE first paint: they set
// the viewport, the dark class and tone, the radius factor, the font stack and
// the display overrides. A reload that painted first and applied them after
// would flash the previous look. Same-origin and tiny, so the extra request is
// paid once and cached.
//
// Order is load-bearing and preserved verbatim from index.html: the display
// block relies on the dark class already being on <html>, which the theme
// block above puts there.
//
// The fonts section is GENERATED -- edit src/theme/fonts.json and run
// `node scripts/gen_fonts.cjs`. It used to be spliced into index.html; the
// generator now targets this file (its --check mode guards the two from
// drifting apart).

// 0. Device preview (T2591). FIRST, before anything reads storage: the page inside the
// preview frame is same-origin, so it shares sessionStorage and the browser's history
// with the window around it. Here it gets its own: every key lives under `edablo_frame:`
// (it survives a reload of the frame), and pushState keeps a list inside the frame, so
// clicking through the preview leaves no dead Back steps behind. The list is private, so
// each move tells the frame element whether a step back exists (T2725: the Back arrow
// beside the device). Literals are named in src/state/deviceFrame.js. Does nothing in an ordinary window.
(function(){try{
  var f=window.frameElement;if(!f||!f.hasAttribute('data-device-frame'))return;
  var real=window.sessionStorage,P='edablo_frame:'; // edablo-lint-allow-storage (pre-paint: runs before any module; own try/catch)
  var own=function(){var o=[];for(var i=0;i<real.length;i++){var k=real.key(i);if(k.indexOf(P)===0)o.push(k.slice(P.length));}return o;};
  var box={
    getItem:function(k){return real.getItem(P+k);},
    setItem:function(k,v){real.setItem(P+k,v);},
    removeItem:function(k){real.removeItem(P+k);},
    clear:function(){own().forEach(function(k){real.removeItem(P+k);});},
    key:function(i){var k=own()[i];return k===undefined?null:k;},
    get length(){return own().length;}
  };
  Object.defineProperty(window,'sessionStorage',{configurable:true,enumerable:true,value:box});
  var d=document.documentElement;d.setAttribute('data-device-frame','');d.setAttribute('data-pointer','touch');
  var h=window.history,put=h.replaceState.bind(h);
  // The outer window adds this parameter so that the address of the frame differs from its own.
  var u=new URL(location.href);if(u.searchParams.has('device_frame')){u.searchParams.delete('device_frame');put(h.state,'',u.href);}
  var list=[{s:h.state,u:location.href}],at=0;
  var tell=function(){f.dispatchEvent(new CustomEvent('device-frame-step',{detail:at>0}));};tell(); // now: a reload starts a new list
  h.replaceState=function(s,t,url){put(s,t,url);list[at]={s:s,u:location.href};};
  h.pushState=function(s,t,url){put(s,t,url);list.length=at+1;list.push({s:s,u:location.href});at++;tell();};
  h.go=function(n){
    if(!n){location.reload();return;}
    var to=Math.max(0,Math.min(list.length-1,at+n));if(to===at)return;
    at=to;put(list[at].s,'',list[at].u);tell();
    setTimeout(function(){window.dispatchEvent(new PopStateEvent('popstate',{state:list[at].s}));},0);
  };
  h.back=function(){h.go(-1);};h.forward=function(){h.go(1);};
}catch(e){}})();

// 1. Viewport / ?desktop support escape hatch (T39 S6).
(function(){try{var q=new URLSearchParams(location.search).get('desktop');if(q==='1'){localStorage.setItem('edablo_force_desktop','1');}else if(q==='0'){localStorage.removeItem('edablo_force_desktop');}if(localStorage.getItem('edablo_force_desktop')==='1'){var v=document.querySelector('meta[name="viewport"]');if(v){v.setAttribute('content','width=1440');}}}catch(e){}})(); // edablo-lint-allow-storage (pre-paint: runs before any module, so the storage.js helpers cannot load; each block has its own try/catch)

// 2. Theme: dark class, tone, light variant, high contrast (before paint).
(function(){try{var d=document.documentElement;var t=localStorage.getItem('edablo_theme');var isDark=t==='dark'||(t==='system'&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches);var c={graphite:'#1b1b1d',black:'#0a0a0b',navy:'#111a2b',dim:'#2b2e35'};var m=document.querySelector('meta[name="theme-color"]');if(isDark){d.classList.add('dark');var o=localStorage.getItem('edablo_theme_tone');if(!c[o])o='graphite';if(o!=='graphite')d.setAttribute('data-tone',o);if(m)m.setAttribute('content',c[o]);}else{var lv=localStorage.getItem('edablo_theme_light');if(lv==='soft')d.setAttribute('data-light','soft');}if(localStorage.getItem('edablo_high_contrast')==='1')d.setAttribute('data-contrast','high');}catch(e){}})(); // edablo-lint-allow-storage (pre-paint: runs before any module, so the storage.js helpers cannot load; each block has its own try/catch)

// 3. Radius factor (T210) -- the TENANT's value since T1923, cached by
// state/tenantLook.js from getMenu. Absent -> index.css default (0.5).
(function(){try{var r=parseInt(localStorage.getItem('edablo_tenant_radius'),10);if(isFinite(r)&&r>=0&&r<=100){document.documentElement.style.setProperty('--radius-factor',String(r/100));}}catch(e){}})(); // edablo-lint-allow-storage (pre-paint: runs before any module, so the storage.js helpers cannot load; each block has its own try/catch)

/* @generated:fonts start -- edit src/theme/fonts.json, then run scripts/gen_fonts.cjs */
// Sets --font-ui before paint, so a reload does not flash the previous face.
// T1923: the TENANT font, cached by state/tenantLook.js (no longer per user).
(function(){try{var f=localStorage.getItem('edablo_tenant_font');var m={"archivo":"'Archivo', ui-sans-serif, system-ui, sans-serif","atkinson":"'Atkinson Hyperlegible Next', ui-sans-serif, system-ui, sans-serif","caveat":"'Caveat', cursive","comicrelief":"'Comic Relief', cursive","comicsys":"'Comic Sans MS', 'Chalkboard SE', cursive","dmsans":"'DM Sans', ui-sans-serif, system-ui, sans-serif","figtree":"'Figtree', ui-sans-serif, system-ui, sans-serif","geist":"'Geist', ui-sans-serif, system-ui, sans-serif","plexmono":"'IBM Plex Mono', ui-monospace, 'SFMono-Regular', Menlo, monospace","plex":"'IBM Plex Sans', ui-sans-serif, system-ui, sans-serif","inter":"'Inter', ui-sans-serif, system-ui, -apple-system, sans-serif","jetbrains":"'JetBrains Mono', ui-monospace, 'SFMono-Regular', Menlo, monospace","lexend":"'Lexend', ui-sans-serif, system-ui, sans-serif","lora":"'Lora', ui-serif, Georgia, serif","manrope":"'Manrope', ui-sans-serif, system-ui, sans-serif","merriweather":"'Merriweather', ui-serif, Georgia, serif","nunito":"'Nunito', ui-sans-serif, system-ui, sans-serif","opensans":"'Open Sans', ui-sans-serif, system-ui, sans-serif","patrick":"'Patrick Hand', cursive","jakarta":"'Plus Jakarta Sans', ui-sans-serif, system-ui, sans-serif","condensed":"'Roboto Condensed', ui-sans-serif, system-ui, sans-serif","robotoslab":"'Roboto Slab', ui-serif, Georgia, serif","rubik":"'Rubik', ui-sans-serif, system-ui, sans-serif","shantell":"'Shantell Sans', cursive","source":"'Source Sans 3', ui-sans-serif, system-ui, sans-serif","sourceserif":"'Source Serif 4', ui-serif, Georgia, serif","grotesk":"'Space Grotesk', ui-sans-serif, system-ui, sans-serif","spacemono":"'Space Mono', ui-monospace, 'SFMono-Regular', Menlo, monospace","system":"ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif","worksans":"'Work Sans', ui-sans-serif, system-ui, sans-serif"};if(m[f]){document.documentElement.style.setProperty('--font-ui',m[f]);}}catch(e){}})(); // edablo-lint-allow-storage (pre-paint: runs before any module; own try/catch)
/* @generated:fonts end */

// 5. Display overrides: shadow depth, text size, icon size (T975).
(function(){try{var o=JSON.parse(localStorage.getItem('edablo_display')||'null');if(!o)return;var d=document.documentElement;var dark=d.classList.contains('dark');var apply=function(m){if(!m||typeof m!=='object')return;Object.keys(m).forEach(function(k){var v=m[k];if(/^--[a-z0-9-]+$/.test(k)&&typeof v==='string'&&/^[0-9]+(\.[0-9]+)?(px|rem|em)?$/.test(v)){d.style.setProperty(k,v);}});};apply(o.both);apply(dark?o.dark:o.light);}catch(e){}})(); // edablo-lint-allow-storage (pre-paint: runs before any module, so the storage.js helpers cannot load; each block has its own try/catch)


// 6. React commit-chain recorder (T2117). Not a paint concern -- it lives here
// because this is the only script guaranteed to run BEFORE react-dom evaluates,
// and react-dom reads __REACT_DEVTOOLS_GLOBAL_HOOK__ exactly once, at load.
// Why it exists: React #185 ("Maximum update depth exceeded") is thrown by the
// FIRST update scheduled after a counter passes 50, and that counter is raised by
// every commit that leaves Sync/Continuous/Default work pending. So the frame in
// the report (T2117: a keystroke in the inline cell editor) is a bystander; the
// component that kept re-scheduling work is in the commits BEFORE it, which no
// stack shows. This keeps the last 80 commits in a ring: time, the DOM event in
// flight, pending lanes at commit and after passive effects, and the components
// whose useState/useReducer value (or class state) changed in that commit.
// observability/sentry.js attaches it to a #185 event. Steps aside entirely when a
// real React DevTools hook is already installed. Bounded: changed subtrees only
// (a bailed-out subtree keeps its child pointer), at most 20000 fibers per commit.
// T2149: this runs for every user on every commit, and walking the fibers cost
// 0.22 ms/commit while scrolling a table. The ring itself costs nothing, so the walk
// now starts only inside a chain: ARM commits in a row that left work pending in
// SYNC_LANES (42 = Sync|InputContinuous|Default, the mask react-dom's own nested-update
// counter tests). A runaway passes ARM long before that counter's 50, so the commits
// that matter still carry names; an ordinary commit records n=0. To walk every commit
// while debugging: localStorage.edablo_commit_trace='1'.
(function(){try{
  if(window.__REACT_DEVTOOLS_GLOBAL_HOOK__)return;
  var ring=[],src={},MAX=80,ARM=8,SYNC_LANES=42,chain=0,always=false,NONE={u:[],m:0,n:0};
  try{always=localStorage.getItem('edablo_commit_trace')==='1';}catch(e){} // edablo-lint-allow-storage (pre-paint: runs before any module; own try/catch)
  var fnOf=function(t){if(!t)return null;if(typeof t==='function')return t;if(t.render)return t.render;if(t.type)return fnOf(t.type);return null;};
  var nm=function(f){var fn=fnOf(f.type);if(!fn)return null;var n=fn.displayName||fn.name||'anon';if(!src[n]){try{src[n]=String(fn).slice(0,120);}catch(e){src[n]='?';}}return n;};
  var host=function(f){for(var c=f.child,i=0;c&&i<12;c=c.child,i++){if(c.tag===5&&c.stateNode){var el=c.stateNode;return el.tagName.toLowerCase()+(typeof el.className==='string'&&el.className?'.'+el.className.split(' ').slice(0,3).join('.'):'');}}return '';};
  var changed=function(f,a){
    if(f.tag===1)return f.memoizedState!==a.memoizedState?'s':'';
    if(f.tag!==0&&f.tag!==11&&f.tag!==15)return '';
    var h=f.memoizedState,ah=a.memoizedState,i=0,out='';
    while(h&&ah){if(h.queue&&h.memoizedState!==ah.memoizedState)out+=(out?',':'')+i;h=h.next;ah=ah.next;i++;}
    return out;
  };
  var walk=function(root){
    var upd=[],mounts=0,seen=0,stack=[root.current];
    while(stack.length&&seen<20000){
      var f=stack.pop();seen++;var a=f.alternate;
      if(!a){mounts++;}else{var c=changed(f,a);if(c&&upd.length<10){var n=nm(f);if(n)upd.push(n+'#'+c+(upd.length<4?'@'+host(f):''));}}
      if(f.sibling)stack.push(f.sibling);
      if(f.child&&(!a||f.child!==a.child))stack.push(f.child);
    }
    return {u:upd,m:mounts,n:seen};
  };
  var last=null;
  window.__REACT_DEVTOOLS_GLOBAL_HOOK__={
    supportsFiber:true,renderers:new Map(),
    inject:function(){return 1;},checkDCE:function(){},
    onCommitFiberUnmount:function(){},
    onCommitFiberRoot:function(id,root){try{
      chain=last&&((last.pl&SYNC_LANES)||(last.pp>0&&(last.pp&SYNC_LANES)))?chain+1:0;
      var w=always||chain>=ARM?walk(root):NONE,ev=window.event;
      last={t:Math.round(performance.now()),ev:ev?ev.type:'',pl:root.pendingLanes,pp:-1,m:w.m,n:w.n,u:w.u.join(' ')};
      ring.push(last);if(ring.length>MAX)ring.shift();
    }catch(e){}},
    onPostCommitFiberRoot:function(id,root){try{if(last)last.pp=root.pendingLanes;}catch(e){}}
  };
  window.__edabloCommitTrace=function(){return {
    lines:ring.map(function(r){return r.t+' '+(r.ev||'-')+' pl='+r.pl+' pp='+r.pp+' n='+r.n+' m='+r.m+(r.u?' u='+r.u:'');}),
    src:Object.keys(src).filter(function(k){return ring.some(function(r){return r.u.indexOf(k+'#')>=0;});}).slice(0,60).map(function(k){return k+' = '+src[k];})
  };};
}catch(e){}})();
