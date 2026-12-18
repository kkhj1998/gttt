/* 广铁积分任务控制台 · 单用户免登录 */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const S = { user: null, status: null, tab: 'home', timer: null };

  // 当页面来自 file:// 或 asset loader 时，接口回落到本机服务
  const APP_SHELL = location.protocol === 'file:' || location.hostname === 'appassets.androidplatform.net';
  const API_BASE = APP_SHELL ? 'http://127.0.0.1:8765' : '';

  // 授权链接（用户指定版本，原样使用）
  const OAUTH_URL = 'https://open.weixin.qq.com/connect/oauth2/authorize?appid=ww2dd5ef4513728159'
    + '&redirect_uri=https%3A%2F%2Fgt-wx.gtrmt.cn%2F%:%2F'
    + '&response_type=code&scope=snsapi_base&wxurl=zf';
  const PLATFORM_URL = 'https://gt-wx.gtrmt.cn/?path=zd';
  const ACCENT = {
    sign: '#4E6A4C', read: '#5B7A8C', read_time: '#6C8A63', video: '#B2422F',
    video_time: '#A07A3A', like: '#B2422F', share: '#4E6A4C', comment: '#8A6B4A', step: '#5B7A8C'
  };

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pad2 = (n) => String(n).padStart(2, '0');

  function toast(t) {
    const el = $('#toast');
    if (!el) return;
    el.textContent = t;
    el.classList.add('on');
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove('on'), 2400);
  }

  function setTheme(mode) {
    const dark = mode === 'dark' || (mode === 'system' && window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
    document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
    document.documentElement.setAttribute('data-theme-pref', mode);
    try { localStorage.setItem('gt_theme', mode); } catch (e) { }
  }

  async function api(path, opt) {
    opt = opt || {};
    const headers = { 'Accept': 'application/json' };
    if (opt.body) headers['Content-Type'] = 'application/json';
    const r = await fetch(API_BASE + path, {
      method: opt.method || (opt.body ? 'POST' : 'GET'),
      headers, body: opt.body ? JSON.stringify(opt.body) : undefined, credentials: 'same-origin'
    });
    let data = {};
    try { data = await r.json(); } catch (e) { }
    if (!r.ok || (data && data.error)) throw new Error((data && data.error) || ('请求失败 ' + r.status));
    return data;
  }

  function fmtTime(iso) {
    if (!iso) return '--';
    const d = new Date(iso);
    if (isNaN(d)) return String(iso).slice(11, 19) || '--';
    return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
  }
  async function boot() {
    setTheme(localStorage.getItem('gt_theme') || 'light');
    try { await refresh(); } catch (e) { toast(e.message || '加载失败'); }
    render();
    if (!S.timer) S.timer = setInterval(() => {
      if (!S.user || document.hidden) return;   // 后台不轮询，省电
      refresh(true);
    }, 90000);
  }

  async function refresh(silent) {
    const data = await api('/api/v1/status');
    S.user = data.user;
    S.status = data;
    if (!silent) render(); else renderIfChanged();
  }

  let lastSig = '';
  function renderIfChanged() {
    if (($('#sheet-root') || {}).innerHTML) return;
    const ae = document.activeElement;
    if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA')) return;
    const sig = JSON.stringify([S.status && S.status.summary, S.status && S.status.logs && S.status.logs.slice(0, 4), S.tab]);
    if (sig !== lastSig) render();
  }

  /* ---------------- 骨架 ---------------- */
  function header(sub) {
    const s = (S.status && S.status.summary) || {};
    const state = !s.bound ? ['未绑定', 'bad'] : (s.engine_on ? ['挂机中', ''] : ['已停止', 'warn']);
    return `<div class="top">
      <div class="brandline">
        <div class="logo">广</div>
        <div>
          <h1>积分手账</h1>
          <div class="sub">${esc(sub || '广铁企业号 · 每日任务')}</div>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:8px">
        <span class="pill ${state[1]}"><span class="dot"></span>${state[0]}</span>
        <button class="round-btn" data-act="theme" aria-label="切换主题">${document.documentElement.getAttribute('data-theme') === 'dark' ? '☀' : '☾'}</button>
      </div>
    </div>`;
  }

  function viewApp() {
    const tabs = [['home', '总览', '◧'], ['study', '任务', '✎'], ['mine', '我的', '☰']];
    return `${content()}
      <nav class="nav"><div class="inner">
        ${tabs.map((t) => `<button data-act="tab" data-v="${t[0]}" class="${S.tab === t[0] ? 'on' : ''}"><span class="ic">${t[2]}</span><span>${t[1]}</span></button>`).join('')}
      </div></nav>`;
  }
  function content() {
    if (S.tab === 'study') return viewStudy();
    if (S.tab === 'mine') return viewMine();
    return viewHome();
  }

  /* ---------------- 总览 ---------------- */
  function viewHome() {
    const s = (S.status && S.status.summary) || { today_total: 0, cap_total: 45, items: [], trend: [] };
    const items = s.items || [];
    const done = items.filter((i) => i.got >= i.top).length;
    const pct = Math.min(100, Math.round(100 * (s.today_total || 0) / (s.cap_total || 45)));
    const trend = s.trend || [];
    const maxT = Math.max(1, ...trend.map((t) => t.total));
    const logs = (S.status && S.status.logs) || [];
    return `
      ${header()}
      <div class="card hero">
        <div class="inner">
          <div class="ring" style="--pct:${pct}">
            <div class="val"><b class="tnum">${s.today_total || 0}</b><span>OF ${s.cap_total || 45}</span></div>
          </div>
          <div class="hero-copy">
            <div class="kicker">TODAY / 每日积分</div>
            <div class="big">${(s.today_total || 0) >= (s.daily_goal || 40) ? '今日目标已达成，明天 8:00 继续。' : (s.engine_on ? '慢慢来，剩下的交给它。' : '挂机没开，先按一下启动。')}</div>
            <div class="meta">
              <i>完成度 ${pct}%</i>
              <i>分项 ${done}/${items.length}</i>
              <i>目标 ${s.daily_goal || 40} 分</i>
            </div>
          </div>
        </div>
        <div class="scene">
          <div class="sun"></div>
          <div class="hill b"></div><div class="hill c"></div><div class="hill"></div>
          <div class="rail"></div>
        </div>
        <div class="actions" style="padding:0 16px 16px">
          <button class="btn ${s.engine_on ? 'ghost' : ''}" data-act="${s.engine_on ? 'engine-stop' : 'engine-start'}">
            ${s.engine_on ? '停下歇会儿' : '开始挂机'}
          </button>
          <button class="btn ghost" data-act="run-now">同步积分</button>
        </div>
        ${s.last_error ? `<div class="notice bad" style="margin:0 16px 16px">${esc(s.last_error)}</div>` : ''}
      </div>

      <div class="grid2">
        <div class="stat"><div class="k">已完成</div><div class="v tnum">${done}<small>项</small></div></div>
        <div class="stat"><div class="k">待完成</div><div class="v tnum">${items.length - done}<small>项</small></div></div>
      </div>

      <div class="section-label"><h2>近七日</h2><span>LAST 7 DAYS</span></div>
      <div class="card">
        ${trend.length ? `<div class="bars" style="display:flex;align-items:flex-end;gap:8px;height:108px">
          ${trend.map((t) => `<div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:5px;height:100%">
            <div style="width:100%;max-width:26px;border-radius:8px 8px 3px 3px;background:linear-gradient(180deg,var(--moss),#8FB383);min-height:3px;height:${Math.max(3, Math.round(100 * t.total / maxT))}%"></div>
            <div style="font-size:10px;color:var(--ink-2)">${esc(String(t.day).slice(5))}</div>
          </div>`).join('')}</div>
          <p class="card-desc" style="margin-top:10px;text-align:center">柱高为当日积分合计</p>`
          : '<div class="empty">还没有数据，跑一天就有了</div>'}
      </div>

      <div class="section-label"><h2>今日分项</h2><span>${items.length} ITEMS</span></div>
      <div class="tickets">
        ${items.map((i) => `
          <div class="ticket ${i.got >= i.top ? 'done' : ''}" style="--accent:${ACCENT[i.key] || '#4E6A4C'}">
            <div class="body">
              <div class="t">${esc(i.name)}</div>
              <div class="d">${esc(i.desc)}</div>
            </div>
            <div class="score tnum">${i.got}/${i.top}</div>
          </div>`).join('')}
      </div>

      <div class="section-label"><h2>最近</h2><span>LOG</span></div>
      <div class="logs">${logs.length ? logs.map(logRow).join('') : '<div class="empty">暂无任务记录</div>'}</div>
      <p class="card-desc" style="text-align:center;margin-top:14px">积分以平台实际到账为准</p>`;
  }

  function logRow(l) {
    return `<div class="log ${esc(l.level || 'info')}">
      <span class="tm">${esc(fmtTime(l.ts))}</span><span class="msg">${esc(l.message)}</span></div>`;
  }

  /* ---------------- 任务 ---------------- */
  function viewStudy() {
    const s = (S.status && S.status.summary) || {};
    const st = (S.status && S.status.settings) || {};
    const sw = (key, name, desc) => `
      <div class="row">
        <div class="txt"><b>${name}</b><span>${desc}</span></div>
        <button class="sw ${st[key] ? 'on' : ''}" data-act="toggle" data-key="${key}" aria-label="${name}"><i></i></button>
      </div>`;
    const rhythm = Number(st.read_interval || 120);
    const cap = Number(st.comment_daily || 1);
    const pool = st.comment_pool || [];
    return `
      ${header('开关与节奏')}
      <div class="card">
        <div class="card-head">
          <div><div class="kicker">AUTO / 自动任务</div><div class="card-title">让它替你做完</div></div>
          <span class="pill"><span class="dot"></span>${s.engine_on ? '运行中' : '待机'}</span>
        </div>
        <div class="rows">
          ${sw('sign', '签到', '每日一次')}
          ${sw('read', '阅读与时长', '先点开内容，再累计停留')}
          ${sw('like', '点赞', '每 2 条计 1 分')}
          ${sw('share', '分享', '每篇 2 分')}
          ${sw('comment', '留言', '被采用才计分')}
          ${sw('video', '视频', '观看次数与时长')}
          ${sw('step', '步数', '按当日额度自动领取')}
        </div>
      </div>

      <div class="section-label"><h2>留言券</h2><span>${s.comment_used || 0} / ${s.comment_cap || cap} 已发${(s.comment_used || 0) >= (s.comment_cap || cap) ? ' · 已完成' : ''}</span></div>
      <div class="card" style="border-style:dashed">
        <div class="card-head">
          <div><div class="kicker">NOTE / 每日留言</div><div class="card-title">选一句，交给它</div></div>
          <span class="pill ${s.comment_done ? '' : 'warn'}">${s.comment_done ? "今日留言已完成" : (pool.length + " 条可用")}</span>
        </div>
        <div class="meter"><i style="width:${Math.min(100, 100 * (s.comment_used || 0) / (s.comment_cap || cap))}%"></i></div>
        <div class="field">
          <label>留言池（每行一条，最多 20 条）</label>
          <textarea class="input" id="f-pool" placeholder="每行一条，留空用内置文案">${esc(pool.join('\n'))}</textarea>
        </div>
        <div class="field"><label>留言板块（按内容栏目匹配）</label><input class="input" id="f-board" value="${esc(st.comment_board || '站段')}" placeholder="站段" /></div>
        <label class="card-desc" style="display:block;margin-top:12px">每日上限</label>
        <div class="chips">
          ${[1, 2, 3, 4, 5].map((n) => `<button class="chip ${cap === n ? 'on' : ''}" data-act="chip-comment" data-v="${n}">${n} 条</button>`).join('')}
        </div>
        <button class="btn block" data-act="save-comments" style="margin-top:14px">保存留言券</button>
      </div>

      <div class="section-label"><h2>阅读节奏</h2><span>RHYTHM</span></div>
      <div class="card">
        <p class="card-desc">间隔越短完成越快，越长越像真人。允许 60–360 秒。</p>
        <div class="chips">
          <button class="chip ${rhythm === 60 ? 'on' : ''}" data-act="chip-rhythm" data-v="60">60 秒</button>
          <button class="chip ${rhythm === 90 ? 'on' : ''}" data-act="chip-rhythm" data-v="90">90 秒</button>
          <button class="chip ${![60, 90].includes(rhythm) ? 'on' : ''}" data-act="chip-rhythm" data-v="custom">自定义</button>
        </div>
        <div class="field"><label>文章阅读间隔（秒）</label><input class="input" id="f-rhythm" type="number" min="60" max="360" value="${rhythm}" /></div>
        <button class="btn block" data-act="save-rhythm" style="margin-top:12px">保存节奏</button>
      </div>
      <p class="card-desc" style="text-align:center;margin-top:16px">分项达上限会自动停下；同篇当天不重复读，留言间隔 20 分钟以上。</p>`;
  }

  /* ---------------- 我的 ---------------- */
  function viewMine() {
    const s = (S.status && S.status.summary) || {};
    const theme = localStorage.getItem('gt_theme') || 'light';
    return `
      ${header('绑定与本机设置')}
      <div class="card">
        <div class="card-head">
          <div><div class="kicker">LINK / 平台授权</div><div class="card-title">广铁企业号绑定</div></div>
          <span class="pill ${s.bound ? '' : 'bad'}"><span class="dot"></span>${s.bound ? '已绑定' : '未绑定'}</span>
        </div>
        <div class="rows">
          <div class="row"><span class="card-desc">手机号</span><b>${esc((S.user || {}).gt_mobile || '--')}</b></div>
        </div>
        <div class="actions">
          <button class="btn" data-act="bind-sheet">管理绑定</button>
          <button class="btn ghost" data-act="oauth">微信内授权（自动回填）</button>
        </div>
      </div>

      <div class="section-label"><h2>外观</h2><span>THEME</span></div>
      <div class="card">
        <div class="chips">
          <button class="chip ${theme === 'light' ? 'on' : ''}" data-act="set-theme" data-v="light">奶油纸</button>
          <button class="chip ${theme === 'dark' ? 'on' : ''}" data-act="set-theme" data-v="dark">夜航</button>
          <button class="chip ${theme === 'system' ? 'on' : ''}" data-act="set-theme" data-v="system">跟随系统</button>
        </div>
      </div>

      <div class="card" style="margin-top:14px">
        <div class="kicker">RULES</div>
        <div class="card-title" style="margin:6px 0 8px">每日 45 分怎么来</div>
        <div class="card-desc">签到 1 · 阅读 8 · 阅读时长 6 · 视频 2 · 视频时长 6 · 点赞 5 · 分享 10 · 留言 5 · 步数 2。留言需被集团采用才入账。</div>
      </div>`;
  }

  /* ---------------- 弹层 ---------------- */
  function sheet({ title, sub, body }) {
    $('#sheet-root').innerHTML = `
      <div class="mask" data-act="sheet-close">
        <div class="sheet" data-stop="1">
          <h3>${esc(title)}</h3>${sub ? `<div class="sub">${sub}</div>` : ''}
          ${body}
          <div style="margin-top:16px"><button class="btn ghost block" data-act="sheet-close">收起</button></div>
        </div>
      </div>`;
  }
  function closeSheet() { $('#sheet-root').innerHTML = ''; }

  function bindSheet() {
    sheet({
      title: '管理绑定',
      sub: '当前：' + (S.status && S.status.summary && S.status.summary.bound ? '已绑定' : '未绑定'),
      body: `
        <div class="steps">
          <p>点「微信内授权」会打开企业微信授权页，同意后返回本 App：App 会自动读取剪贴板里的 <b>code</b> 并完成绑定。</p>
          <p>若没有自动绑定，也可在微信里复制跳转链接，回到本页粘贴后点「一键绑定」。</p>
          <p>授权码 5 分钟内有效且只能用一次，粘贴后立刻点「一键绑定」。</p>
        </div>
        <div class="field"><label>授权链接（含 code=）</label>
          <textarea class="input" id="f-bind" placeholder="粘贴微信里复制的完整授权链接"></textarea></div>
        <div class="actions" style="margin-top:12px">
          <button class="btn ghost" data-act="bind-paste">读剪贴板</button>
          <button class="btn" data-act="bind-submit">一键绑定</button>
        </div>
        <div class="actions" style="margin-top:10px">
          <button class="btn ghost" data-act="oauth">微信内授权（自动回填）</button>
          <button class="btn ghost" data-act="open-platform">打开平台</button>
        </div>
        <button class="btn brick block" data-act="unbind" style="margin-top:10px">解绑</button>
        <button class="btn ghost block" data-act="bind-diag" style="margin-top:10px">诊断令牌（会消耗该授权码一次）</button>
        <div id="diag-box"></div>`
    });
  }

  function renderDiag(res) {
    const box = $('#diag-box');
    if (!box) return;
    box.innerHTML = `
      <div class="notice ${res.ok ? 'ok' : 'bad'}">${esc(res.message || '')}</div>
      ${(res.candidates || []).length ? `<p class="card-desc" style="margin-top:8px">识别到：${res.candidates.map((c) => esc(c.source + '（' + c.len + ' 字符）')).join('；')}</p>` : ''}
      ${(res.attempts || []).length ? `<div class="logs" style="max-height:170px;margin-top:8px">${res.attempts.map((a) => `
        <div class="log ${a.ok ? 'success' : 'warn'}"><span class="tm">${esc(a.mode)}</span>
        <span class="msg">HTTP ${a.http} · ${esc(String(a.code))}</span></div>`).join('')}</div>` : ''}`;
  }

  /* ---------------- 事件 ---------------- */
  document.addEventListener('click', async (e) => {
    const t = e.target.closest('[data-act]');
    if (!t) return;
    const act = t.getAttribute('data-act');
    const v = t.getAttribute('data-v');
    const key = t.getAttribute('data-key');
    try {
      switch (act) {
        case 'theme': {
          const now = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
          setTheme(now); render(); break;
        }
        case 'set-theme':
          setTheme(v); api('/api/v1/theme', { body: { theme: v } }).catch(() => { }); render(); break;
        case 'tab':
          S.tab = v; render(); break;
        case 'engine-start':
          t.disabled = true;
          try { if (window.GTNative && window.GTNative.resumeEngine) window.GTNative.resumeEngine(); } catch (e) { }
          await api('/api/v1/task/start', { body: {} });
          toast('已开始挂机'); await refresh(); break;
        case 'engine-stop':
          await api('/api/v1/task/stop', { body: {} });
          toast('已停止，后台已释放，明天 8 点自动开始');
          setTimeout(() => {
            try { if (window.GTNative && window.GTNative.pauseEngine) window.GTNative.pauseEngine(); } catch (e) { }
          }, 900);
          break;
        case 'run-now':
          toast('正在同步…');
          try { await api('/api/v1/task/run', { body: {} }); } catch (err) { toast(err.message); }
          await refresh(); break;
        case 'toggle': {
          const st = (S.status && S.status.settings) || {};
          const next = !st[key];
          await api('/api/v1/settings', { body: { [key]: next } });
          S.status.settings[key] = next; render(); break;
        }
        case 'chip-rhythm': {
          const el = $('#f-rhythm');
          if (v === 'custom') { if (el) el.focus(); }
          else if (el) el.value = v;
          document.querySelectorAll('[data-act="chip-rhythm"]').forEach((c) => c.classList.toggle('on', c === t));
          break;
        }
        case 'chip-comment':
          await api('/api/v1/settings', { body: { comment_daily: Number(v) } });
          S.status.settings.comment_daily = Number(v);
          document.querySelectorAll('[data-act="chip-comment"]').forEach((c) => c.classList.toggle('on', c === t));
          break;
        case 'save-rhythm': {
          const iv = Number(($('#f-rhythm') || {}).value || 120);
          if (!(iv >= 60 && iv <= 360)) { toast('间隔需 60–360 秒'); break; }
          await api('/api/v1/settings', { body: { read_interval: iv } });
          S.status.settings.read_interval = iv; toast('节奏已保存'); break;
        }
        case 'save-comments': {
          const pool = ($('#f-pool') || {}).value || '';
          await api('/api/v1/settings', { body: { comment_pool: pool } });
          toast('留言券已保存'); break;
        }
        case 'oauth': {
          let opened = false;
          try { opened = !!(window.GTNative && window.GTNative.openWework(OAUTH_URL)); } catch (e) { }
          if (!opened) { try { window.open(OAUTH_URL, '_blank'); } catch (e) { } }
          toast(opened ? '已复制授权链接并唤起企业微信，授权后回本页自动绑定'
                       : '已复制授权链接，请到企业微信里粘贴打开，授权后回本页');
          break;
        }
        case 'open-platform':
          window.open(PLATFORM_URL, '_blank');
          toast('在微信里打开后复制带 code 的链接'); break;
        case 'bind-sheet':
          bindSheet(); break;
        case 'bind-paste': {
          let txt = '';
          try { if (window.GTNative && window.GTNative.clip) txt = window.GTNative.clip() || ''; } catch (e) { }
          if (!txt) { try { txt = await navigator.clipboard.readText(); } catch (e) { } }
          if (txt) {
            const el = $('#f-bind'); if (el) el.value = txt;
            toast('已读取剪贴板');
          } else {
            toast('读不到剪贴板，请长按输入框粘贴');
          }
          break;
        }
        case 'bind-submit': {
          const raw = (($('#f-bind') || {}).value || '').trim();
          if (!raw) { toast('请先粘贴授权链接'); break; }
          try {
            const res = await api('/api/v1/bind', { body: { url: raw } });
            toast(res.mobile ? ('绑定成功：' + res.mobile) : '绑定成功，已开始挂机');
            closeSheet(); await refresh();
            if (res.warning) setTimeout(() => toast(res.warning), 2400);
          } catch (err) { toast(err.message); }
          break;
        }
        case 'bind-diag': {
          const raw = (($('#f-bind') || {}).value || '').trim();
          if (!raw) { toast('请先粘贴授权链接'); break; }
          t.disabled = true; t.textContent = '诊断中…';
          try {
            const res = await api('/api/v1/bind/probe', { body: { url: raw } });
            renderDiag(res);
            t.disabled = false; t.textContent = res.ok ? '诊断通过' : '诊断令牌';
          } catch (err) { t.disabled = false; t.textContent = '诊断令牌'; toast(err.message); }
          break;
        }
        case 'unbind':
          await api('/api/v1/bind/clear', { body: {} });
          toast('已解绑'); closeSheet(); await refresh(); break;
        case 'sheet-close':
          if (e.target.closest('[data-stop]') && e.target !== t) break;
          closeSheet(); break;
        default: break;
      }
    } catch (err) { toast(err.message || '操作失败'); }
  });

  async function autoBindFromClip(raw) {
    if (!S.status || !S.status.summary) return;
    if (S.status.summary.bound) return;   // 已绑定就不覆盖，避免误换票
    try {
      const res = await api('/api/v1/bind', { body: { url: raw } });
      toast(res.mobile ? ('已自动绑定：' + res.mobile) : '已自动绑定');
      await refresh();
    } catch (e) {
      toast('自动绑定失败：' + e.message);
    }
  }

  // 由 Android 壳在回到前台时调用（从微信授权返回后自动回填）
  window.__gtClip = function (text) {
    if (!text || S.clip === text) return;
    if (!/[?&]code=[A-Za-z0-9_\-]{20,}/.test(text)) return;
    S.clip = text;
    autoBindFromClip(text);
  };

  function render() {
    const root = $('#app');
    if (!S.user) {
      root.innerHTML = `${header('正在读取本机数据')}
        <div class="card"><div class="card-desc">如果一直停在这里，确认服务端已启动：<br><code>cd gt-integral && ./run.sh</code></div></div>`;
      return;
    }
    root.innerHTML = viewApp();
    lastSig = JSON.stringify([S.status && S.status.summary, S.status && S.status.logs && S.status.logs.slice(0, 4), S.tab]);
  }

  boot();
})();
