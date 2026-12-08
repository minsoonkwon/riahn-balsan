// 매장 게시판 관리자 페이지 (원본: _build/board/admin/admin.js — 라이브러리 없이 Supabase REST 만 씀)
(function(){
'use strict';
var C = window.BOARD_CFG || {};
var S = (C.supabase_url || '').replace(/\/$/, ''), K = C.anon_key || '';
var KEY = 'riahn_board_' + C.store;
var MED = /치료|재생|완치|개선\s*보장|100\s*%/;
var MAX_PHOTOS = 10;
var $ = function(s, r){ return (r || document).querySelector(s); };
var $$ = function(s, r){ return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
var tok = null, posts = [], filter = 'all', editing = null, photos = [];
try { tok = JSON.parse(localStorage.getItem(KEY)); } catch (e) {}

function esc(s){ return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
function show(v){ ['login','list','edit'].forEach(function(x){ $('#v-' + x).hidden = x !== v; }); $('#logout').hidden = v === 'login'; window.scrollTo(0, 0); }
function toast(msg, bad){ var t = $('#toast'); t.textContent = msg; t.className = 'show' + (bad ? ' bad' : ''); clearTimeout(toast.t); toast.t = setTimeout(function(){ t.className = ''; }, bad ? 6000 : 4000); }
function keep(t){ tok = t; if (t) localStorage.setItem(KEY, JSON.stringify(t)); else localStorage.removeItem(KEY); }
function pub(path){ return S + '/storage/v1/object/public/board/' + path; }
function ymd(s){ if (!s) return ''; var d = new Date(s.length <= 10 ? s + 'T00:00:00+09:00' : s); return d.toLocaleDateString('ko-KR', {timeZone:'Asia/Seoul'}).replace(/\s/g, '').replace(/\.$/, ''); }
function todayKST(){ return new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10); }
function evState(p){ var t = todayKST(); if (p.start_date && p.start_date > t) return '예정'; if (p.end_date && p.end_date < t) return '종료'; return '진행 중'; }

// ───────── 로그인 ─────────
async function auth(grant, body){
  var r = await fetch(S + '/auth/v1/token?grant_type=' + grant, {method:'POST', headers:{apikey:K, 'Content-Type':'application/json'}, body:JSON.stringify(body)});
  var j = await r.json().catch(function(){ return {}; });
  if (!r.ok) throw new Error(/invalid/i.test(j.error_description || j.msg || '') ? '이메일 또는 비밀번호가 맞지 않습니다' : (j.error_description || j.msg || '로그인 실패'));
  keep({access_token:j.access_token, refresh_token:j.refresh_token, exp:Date.now() + (j.expires_in - 60) * 1000});
}
async function ensure(){
  if (tok && Date.now() > tok.exp) {
    try { await auth('refresh_token', {refresh_token:tok.refresh_token}); }
    catch (e) { keep(null); show('login'); throw new Error('다시 로그인해 주세요'); }
  }
}
async function api(path, opt){
  opt = opt || {};
  await ensure();
  var h = Object.assign({apikey:K}, tok ? {Authorization:'Bearer ' + tok.access_token} : {}, opt.headers || {});   // 공개 키는 apikey 에만
  var r = await fetch(S + path, Object.assign({}, opt, {headers:h}));
  if (r.status === 401) { keep(null); show('login'); throw new Error('다시 로그인해 주세요'); }
  var txt = await r.text(), j = null;
  if (txt) { try { j = JSON.parse(txt); } catch (e) { j = txt; } }
  if (!r.ok) throw new Error((j && (j.message || j.error_description || j.error)) || ('오류 ' + r.status));
  return j;
}

// ───────── 목록 ─────────
async function loadList(){
  posts = await api('/rest/v1/posts?select=*&store=eq.' + encodeURIComponent(C.store) + '&order=created_at.desc') || [];
  drawList();
}
function dname(key){ var d = (C.designers || []).filter(function(x){ return x.key === key; })[0]; return d ? d.name + ' ' + d.rank : ''; }
function drawList(){
  var ul = $('#list');
  var rows = posts.filter(function(p){ return filter === 'all' || p.kind === filter; });
  if (!rows.length) { ul.innerHTML = '<li class="ad-empty">아직 올린 글이 없습니다.</li>'; return; }
  ul.innerHTML = rows.map(function(p){
    var im = (p.images || [])[0];
    var th = im ? '<img class="ad-thumb" src="' + esc(pub(im.path)) + '" alt="" loading="lazy">' : '<span class="ad-thumb"></span>';
    var meta = '<span class="k">' + esc(C.labels[p.kind] || p.kind) + '</span><span>' + esc(ymd(p.created_at)) + '</span>';
    if (p.kind === 'event') meta += '<span class="st">' + evState(p) + (p.end_date ? ' · ~' + esc(ymd(p.end_date)) : '') + '</span>';
    if (p.kind === 'style' && p.designer) meta += '<span>' + esc(dname(p.designer)) + '</span>';
    if (p.hidden) meta += '<span class="st">숨김</span>';
    return '<li class="ad-item' + (p.hidden ? ' is-hidden' : '') + '" data-id="' + esc(p.id) + '">' + th +
      '<div><div class="ad-meta">' + meta + '</div><b>' + esc(p.title) + '</b></div>' +
      '<div class="ad-acts"><button type="button" data-act="edit">수정</button>' +
      '<button type="button" data-act="hide">' + (p.hidden ? '다시 보이기' : '숨기기') + '</button>' +
      '<button type="button" data-act="del" class="del">삭제</button></div></li>';
  }).join('');
}
$('#filter').addEventListener('click', function(e){
  var b = e.target.closest('button'); if (!b) return;
  filter = b.getAttribute('data-k');
  $$('#filter button').forEach(function(x){ x.classList.toggle('on', x === b); });
  drawList();
});
$('#list').addEventListener('click', async function(e){
  var b = e.target.closest('button[data-act]'); if (!b) return;
  var id = b.closest('.ad-item').getAttribute('data-id');
  var p = posts.filter(function(x){ return x.id === id; })[0]; if (!p) return;
  var act = b.getAttribute('data-act');
  try {
    if (act === 'edit') return openEdit(p);
    if (act === 'hide') {
      await api('/rest/v1/posts?id=eq.' + id, {method:'PATCH', headers:{'Content-Type':'application/json', Prefer:'return=minimal'}, body:JSON.stringify({hidden:!p.hidden})});
      toast(p.hidden ? '다시 보이게 했습니다.' : '숨겼습니다. 홈페이지에서 곧 빠집니다.');
    }
    if (act === 'del') {
      if (!confirm('「' + p.title + '」 글을 지울까요?\n지운 글과 사진은 되살릴 수 없습니다. (잠시 내리려면 「숨기기」)')) return;
      await api('/rest/v1/posts?id=eq.' + id, {method:'DELETE', headers:{Prefer:'return=minimal'}});
      await removeFiles((p.images || []).map(function(x){ return x.path; }));
      toast('지웠습니다.');
    }
    await loadList();
  } catch (err) { toast(err.message, true); }
});

// ───────── 글쓰기 ─────────
var F = $('#f-post');
function syncKind(){
  var k = F.kind.value;
  $$('.ad-only').forEach(function(el){ el.hidden = el.getAttribute('data-for') !== k; });
}
function openEdit(p){
  editing = p || null;
  F.reset();
  photos = [];
  $('#edit-h').textContent = p ? '글 수정' : '새 글 쓰기';
  $('#submit').textContent = p ? '수정 저장' : '올리기';
  if (p) {
    F.kind.value = p.kind; F.title.value = p.title || ''; F.body.value = p.body || '';
    F.designer.value = p.designer || ''; F.category.value = p.category || '';
    F.start.value = p.start_date || ''; F.end.value = p.end_date || '';
    photos = (p.images || []).map(function(x){ return {path:x.path, w:x.w, h:x.h, url:pub(x.path)}; });
  }
  syncKind(); drawPhotos(); show('edit');
}
function drawPhotos(){
  $('#photos').innerHTML = photos.map(function(p, i){
    return '<li><img src="' + esc(p.url) + '" alt="">' +
      '<span class="ph-btns">' + (i ? '<button type="button" data-mv="' + i + '" aria-label="앞으로">←</button>' : '') +
      '<button type="button" data-rm="' + i + '" aria-label="빼기">×</button></span></li>';
  }).join('');
}
$('#photos').addEventListener('click', function(e){
  var b = e.target.closest('button'); if (!b) return;
  if (b.hasAttribute('data-rm')) photos.splice(+b.getAttribute('data-rm'), 1);
  if (b.hasAttribute('data-mv')) { var i = +b.getAttribute('data-mv'); var t = photos[i - 1]; photos[i - 1] = photos[i]; photos[i] = t; }
  drawPhotos();
});
async function resize(file){
  var src;
  try { src = await createImageBitmap(file, {imageOrientation:'from-image'}); }
  catch (e) {
    src = await new Promise(function(ok, no){
      var im = new Image(); im.onload = function(){ ok(im); };
      im.onerror = function(){ no(new Error('사진을 열 수 없습니다: ' + file.name + ' (JPG·PNG 로 올려 주세요)')); };
      im.src = URL.createObjectURL(file);
    });
  }
  var w = src.width, h = src.height, s = Math.min(1, 1600 / w, 2400 / h);
  var cw = Math.round(w * s), ch = Math.round(h * s);
  var c = document.createElement('canvas'); c.width = cw; c.height = ch;
  var g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, cw, ch); g.drawImage(src, 0, 0, cw, ch);
  var blob = await new Promise(function(ok){ c.toBlob(ok, 'image/jpeg', 0.82); });   // 다시 저장하면서 위치(GPS) 등 사진 정보가 빠짐
  return {blob:blob, w:cw, h:ch, url:URL.createObjectURL(blob), isNew:true};
}
$('#pick').addEventListener('change', async function(){
  var files = Array.prototype.slice.call(this.files || []);
  this.value = '';
  if (photos.length + files.length > MAX_PHOTOS) { toast('사진은 ' + MAX_PHOTOS + '장까지 올릴 수 있습니다.', true); files = files.slice(0, MAX_PHOTOS - photos.length); }
  for (var i = 0; i < files.length; i++) {
    try { photos.push(await resize(files[i])); drawPhotos(); } catch (e) { toast(e.message, true); }
  }
});
function newName(){
  var id = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : (Date.now().toString(16) + '-' + Math.random().toString(16).slice(2, 10));
  return C.store + '/' + id + '.jpg';
}
async function upload(p){
  var name = newName();
  await api('/storage/v1/object/board/' + name, {method:'POST', headers:{'Content-Type':'image/jpeg', 'x-upsert':'false'}, body:p.blob});
  return {path:name, w:p.w, h:p.h};
}
async function removeFiles(paths){
  if (!paths.length) return;
  try { await api('/storage/v1/object/board', {method:'DELETE', headers:{'Content-Type':'application/json'}, body:JSON.stringify({prefixes:paths})}); } catch (e) {}
}
F.addEventListener('change', function(e){ if (e.target.name === 'kind') syncKind(); });
F.addEventListener('submit', async function(e){
  e.preventDefault();
  var kind = F.kind.value, title = F.title.value.trim(), body = F.body.value.trim();
  if (!title) return toast('제목을 써 주세요.', true);
  if (kind === 'style' && !F.designer.value) return toast('디자이너를 골라 주세요.', true);
  if (kind === 'style' && !photos.length) return toast('스타일 글에는 사진이 1장 이상 필요합니다.', true);
  if (kind === 'event' && !F.end.value) return toast('이벤트 종료일을 넣어 주세요. (종료일이 지나면 「종료」로 바뀝니다)', true);
  if (kind === 'event' && F.start.value && F.end.value < F.start.value) return toast('종료일이 시작일보다 빠릅니다.', true);
  if (MED.test(title + ' ' + body) && !confirm('「치료 · 재생 · 완치 · 100%」 같은 의료·효능 표현은 홈페이지 규칙상 쓰지 않습니다.\n「관리 · 케어」 같은 말로 바꾸는 것을 권합니다.\n\n그래도 이대로 올릴까요?')) return;
  var btn = $('#submit'); btn.disabled = true; btn.textContent = '올리는 중…';
  try {
    var imgs = [];
    for (var i = 0; i < photos.length; i++) imgs.push(photos[i].isNew ? await upload(photos[i]) : {path:photos[i].path, w:photos[i].w, h:photos[i].h});
    var row = {store:C.store, kind:kind, title:title, body:body, images:imgs,
      designer: kind === 'style' ? F.designer.value : null,
      category: kind === 'style' && F.category.value ? F.category.value : null,
      start_date: kind === 'event' && F.start.value ? F.start.value : null,
      end_date: kind === 'event' && F.end.value ? F.end.value : null};
    if (editing) {
      await api('/rest/v1/posts?id=eq.' + editing.id, {method:'PATCH', headers:{'Content-Type':'application/json', Prefer:'return=minimal'}, body:JSON.stringify(row)});
      await removeFiles((editing.images || []).filter(function(o){ return !imgs.some(function(n){ return n.path === o.path; }); }).map(function(o){ return o.path; }));
    } else {
      await api('/rest/v1/posts', {method:'POST', headers:{'Content-Type':'application/json', Prefer:'return=minimal'}, body:JSON.stringify(row)});
    }
    toast(editing ? '고쳤습니다. 보통 15분 안에 홈페이지에 반영됩니다.' : '올렸습니다. 보통 15분 안에 홈페이지에 나타납니다.');
    editing = null;
    await loadList(); show('list');
  } catch (err) { toast(err.message, true); }
  finally { btn.disabled = false; btn.textContent = editing ? '수정 저장' : '올리기'; }
});
$('#new').addEventListener('click', function(){ openEdit(null); });
$('#cancel').addEventListener('click', function(){
  if (photos.some(function(p){ return p.isNew; }) && !confirm('쓰던 내용을 버리고 목록으로 갈까요?')) return;
  editing = null; show('list');
});

// ───────── 시작 ─────────
(C.designers || []).forEach(function(d){ var o = document.createElement('option'); o.value = d.key; o.textContent = d.name + ' ' + d.rank; F.designer.appendChild(o); });
(C.categories || []).forEach(function(c){ var o = document.createElement('option'); o.value = c; o.textContent = c; F.category.appendChild(o); });
$('#f-login').addEventListener('submit', async function(e){
  e.preventDefault();
  var b = this.querySelector('button'); b.disabled = true;
  try { await auth('password', {email:this.email.value.trim(), password:this.password.value}); this.reset(); await loadList(); show('list'); }
  catch (err) { toast(err.message, true); }
  finally { b.disabled = false; }
});
$('#logout').addEventListener('click', async function(){
  try { await api('/auth/v1/logout', {method:'POST'}); } catch (e) {}
  keep(null); show('login');
});
if (!S || !K) { $('#no-cfg').hidden = false; $('#f-login').hidden = true; show('login'); return; }
if (tok) { loadList().then(function(){ show('list'); }, function(){ show('login'); }); }
else show('login');
})();
