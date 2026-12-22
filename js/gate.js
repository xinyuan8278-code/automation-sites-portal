/* =========================================================================
 * gate.js — 基于 IP 的访问密码门禁（分享站 20260901081350-135edc40be94）
 * -------------------------------------------------------------------------
 * 设计依据：任务 t_6c1bf439《访问密码控制方案设计决策》
 *   A 错误处理   ：提示重试 + 连续 5 次错误锁定该 IP 30 分钟，到期自动解除
 *   B IP 绑定    ：前端 IP 回显接口 + localStorage 按 IP 键持久化；
 *                  全部回显端点失败时降级为设备 UUID 键（不瘫痪、不绕过）
 *   C 失效条件   ：默认有效期 30 天（EXPIRE_DAYS 可配 7/30/0=永不过期）；
 *                  改密 bump SALT_VER 后旧授权键整体失效；锁定期满自动解除
 *   D 密码存储   ：仅存 SHA-256(salt+password) 摘要常量，不落明文；
 *                  校验用恒定时间比较；站点为 http，crypto.subtle 不可用，
 *                  故内嵌纯 JS SHA-256 实现
 * 安全边界（防君子不防小人，设计文档 3.2）：禁用 JS / 查看源码 / 清除
 * localStorage 均可绕过；摘要可离线爆破；如需服务端强度须升级服务端方案。
 * -------------------------------------------------------------------------
 * 2026-09-14 实现说明（与设计文档的差异，基于浏览器 CORS 实测）：
 *   设计文档 A.1 将 ip.3322.net 列为主端点，但该端点与 members.3322.org
 *   均不返回 Access-Control-Allow-Origin 头，浏览器跨源 fetch 会被 CORS
 *   拦截（curl 可达 ≠ 浏览器可用）。实测仅 ifconfig.me/ip 与 myip.ipip.net
 *   带 ACAO:*，故回退链顺序调整为：ifconfig.me/ip → myip.ipip.net →
 *   设备键降级。其余逻辑与设计文档一致。
 * ========================================================================= */
(function () {
  'use strict';

  /* 同步隐藏正文：脚本位于 <head>，解析到此时 body 尚未渲染，正文不会闪现；
   * 已授权 IP 在决定放行时移除该类，全程无闪烁。 */
  (function hideBodyNow() {
    try {
      var s = document.createElement('style');
      s.textContent = 'html.htfc-gate-on body{visibility:hidden!important;}';
      (document.head || document.documentElement).appendChild(s);
      document.documentElement.classList.add('htfc-gate-on');
    } catch (e) { /* ignore */ }
  })();

  /* ---------------- 常量（设计决策 4.4 / 4.3） ---------------- */
  var SALT = 'f9ec9865bc298652dcb37899e46cc5ad';          // 随机固定盐，随代码发布
  var SALT_VER = 1;                                        // 密码版本号：改密即 bump，旧授权键全部失效
  var DIGEST = '5cae24fb6933e0d130d93acac39c9d1c92338e17e8764934f58bc76e6a663298'; // sha256(SALT+'HTFC2609')
  var EXPIRE_DAYS = 30;                                    // 默认 30 天；7 / 30 / 0=永不过期
  var MAX_FAILS = 5;                                       // 连续错误阈值
  var LOCK_MINUTES = 30;                                   // 锁定时长（分钟）
  var IP_TIMEOUT_MS = 3000;                                // 单次 IP 回显请求超时

  /* 浏览器可用的 IP 回显端点（http，且必须带 ACAO:*，见文件头说明）。
   * ip.3322.net / members.3322.org 无 ACAO 头，浏览器内必被 CORS 拦截，不再列入。 */
  var IP_ENDPOINTS = [
    { url: 'http://ifconfig.me/ip', re: null },
    { url: 'http://myip.ipip.net',  re: /(\d{1,3}(?:\.\d{1,3}){3})/ }
  ];

  var LS_AUTH_PREFIX = 'htfc_gate_v' + SALT_VER + '_auth_';
  var LS_LOCK_PREFIX = 'htfc_gate_v' + SALT_VER + '_lock_';
  var LS_DEVICE_KEY  = 'htfc_gate_v' + SALT_VER + '_device';

  /* ---------------- 纯 JS SHA-256（站点为 http，无 crypto.subtle） ---------------- */
  var K256 = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
  ];
  var H256 = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];

  function rotr(x, n) { return ((x >>> n) | (x << (32 - n))) >>> 0; }

  function sha256Hex(msg) {
    var bytes = [];
    for (var i = 0; i < msg.length; i++) {
      var c = msg.charCodeAt(i);
      if (c > 255) throw new Error('gate: sha256 input must be ASCII');
      bytes.push(c);
    }
    var bitLen = msg.length * 8;
    var bitLenHi = Math.floor(bitLen / 0x100000000);
    var bitLenLo = bitLen >>> 0;
    bytes.push(0x80);
    while (bytes.length % 64 !== 56) bytes.push(0);
    bytes.push(
      (bitLenHi >>> 24) & 255, (bitLenHi >>> 16) & 255, (bitLenHi >>> 8) & 255, bitLenHi & 255,
      (bitLenLo >>> 24) & 255, (bitLenLo >>> 16) & 255, (bitLenLo >>> 8) & 255, bitLenLo & 255
    );
    var h = H256.slice();
    var w = new Array(64);
    for (var off = 0; off < bytes.length; off += 64) {
      for (var t = 0; t < 16; t++) {
        w[t] = ((bytes[off + t * 4] << 24) | (bytes[off + t * 4 + 1] << 16) |
                (bytes[off + t * 4 + 2] << 8) | bytes[off + t * 4 + 3]) >>> 0;
      }
      for (t = 16; t < 64; t++) {
        var s0 = rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18) ^ (w[t - 15] >>> 3);
        var s1 = rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19) ^ (w[t - 2] >>> 10);
        w[t] = (w[t - 16] + s0 + w[t - 7] + s1) >>> 0;
      }
      var a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
      for (var j = 0; j < 64; j++) {
        var S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        var ch = (e & f) ^ ((~e) & g);
        var temp1 = (hh + S1 + ch + K256[j] + w[j]) >>> 0;
        var S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var temp2 = (S0 + maj) >>> 0;
        hh = g; g = f; f = e; e = (d + temp1) >>> 0; d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
      }
      h[0] = (h[0] + a) >>> 0; h[1] = (h[1] + b) >>> 0; h[2] = (h[2] + c) >>> 0; h[3] = (h[3] + d) >>> 0;
      h[4] = (h[4] + e) >>> 0; h[5] = (h[5] + f) >>> 0; h[6] = (h[6] + g) >>> 0; h[7] = (h[7] + hh) >>> 0;
    }
    var hex = '';
    for (var k = 0; k < 8; k++) hex += ('00000000' + h[k].toString(16)).slice(-8);
    return hex;
  }

  /* 恒定时间字符串比较 */
  function safeEqual(a, b) {
    if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
    var diff = 0;
    for (var i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
    return diff === 0;
  }

  /* ---------------- localStorage 安全封装（隐私模式不抛错） ---------------- */
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* 隐私模式：仅本次会话有效 */ } }
  function lsDel(k) { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } }

  /* ---------------- IP 获取与键生成（设计决策 4.2） ---------------- */
  function normalizeIp(raw) {
    if (!raw) return null;
    var t = String(raw).trim();
    if (t.indexOf(':') !== -1) {                       // IPv6：取前 64 位（前 4 组）作键
      var groups = t.split(':').filter(function (x) { return x !== ''; });
      return 'v6:' + groups.slice(0, 4).join(':');
    }
    if (/^(\d{1,3})(\.\d{1,3}){3}$/.test(t)) return t; // IPv4 原样作键
    return null;
  }

  function fetchText(url, timeoutMs) {
    return new Promise(function (resolve) {
      var done = false;
      var ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
      var timer = setTimeout(function () {
        if (done) return;
        done = true;
        try { if (ctrl) ctrl.abort(); } catch (e) { /* ignore */ }
        resolve(null);
      }, timeoutMs);
      var finish = function (val) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        resolve(val);
      };
      try {
        fetch(url, { signal: ctrl ? ctrl.signal : undefined, cache: 'no-store', credentials: 'omit' })
          .then(function (r) { return r.text(); })
          .then(function (t) { finish(t || null); })
          .catch(function () { finish(null); });
      } catch (e) {
        finish(null);
      }
    });
  }

  function extractIp(text) {
    if (!text) return null;
    var t = text.trim();
    if (/^(\d{1,3})(\.\d{1,3}){3}$/.test(t)) return t;
    if (/^[0-9a-fA-F:]+$/.test(t) && t.indexOf(':') !== -1) return t;
    var m = t.match(/(\d{1,3}(?:\.\d{1,3}){3})/);
    return m ? m[1] : null;
  }

  function getPublicIp() {
    var idx = 0;
    function next() {
      if (idx >= IP_ENDPOINTS.length) return Promise.resolve(null);
      var ep = IP_ENDPOINTS[idx++];
      return fetchText(ep.url, IP_TIMEOUT_MS).then(function (text) {
        var ip = extractIp(text);
        if (ip) return ip;
        return next();
      });
    }
    return next();
  }

  function getDeviceKey() {
    var v = lsGet(LS_DEVICE_KEY);
    if (!v) {
      v = 'dev-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12);
      lsSet(LS_DEVICE_KEY, v);
    }
    return v;
  }

  function makeBindingKey() {
    return getPublicIp().then(function (ip) {
      var norm = normalizeIp(ip);
      if (norm) return { key: norm, mode: 'ip' };
      return { key: getDeviceKey(), mode: 'device' };
    });
  }

  /* ---------------- 授权 / 锁定记录读写 ---------------- */
  function authKey(bk) { return LS_AUTH_PREFIX + bk.key; }
  function lockKey(bk) { return LS_LOCK_PREFIX + bk.key; }

  function readAuth(bk) {
    try {
      var rec = JSON.parse(lsGet(authKey(bk)) || 'null');
      if (rec && rec.ok === 1) return rec;
    } catch (e) { /* 损坏记录按未授权处理 */ }
    return null;
  }
  function writeAuth(bk, rec) { lsSet(authKey(bk), JSON.stringify(rec)); }

  function readLock(bk) {
    try {
      var rec = JSON.parse(lsGet(lockKey(bk)) || 'null');
      if (rec && typeof rec.fails === 'number') return rec;
    } catch (e) { /* ignore */ }
    return null;
  }
  function writeLock(bk, rec) { lsSet(lockKey(bk), JSON.stringify(rec)); }
  function clearLock(bk) { lsDel(lockKey(bk)); }
  function clearAuth(bk) { lsDel(authKey(bk)); }

  function isAuthorized(bk) {
    var rec = readAuth(bk);
    if (!rec) return false;
    if (rec.expiresAt && rec.expiresAt > 0 && rec.expiresAt <= Date.now()) {
      clearAuth(bk);          // 到期即失效（设计决策 4.3）
      return false;
    }
    return true;              // expiresAt=0 表示永不过期
  }

  /* ---------------- UI ---------------- */
  var STYLE = '' +
    'html.htfc-gate-on body{visibility:hidden!important;}' +
    '#htfc-gate{position:fixed;top:0;left:0;right:0;bottom:0;z-index:2147483000;display:flex;' +
      'align-items:center;justify-content:center;background:linear-gradient(160deg,#0F2A43 0%,#123A5C 55%,#0d2240 100%);' +
      'visibility:visible;' + /* body 被 visibility:hidden 时，遮罩自身必须显式可见 */
      'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;}' +
    '#htfc-gate *{box-sizing:border-box;}' +
    '.htfc-gate-card{width:min(92vw,384px);background:#fff;border-radius:14px;padding:30px 28px 24px;' +
      'box-shadow:0 18px 50px rgba(0,0,0,.35);text-align:center;color:#1a2b3c;}' +
    '.htfc-gate-brand{display:flex;align-items:center;justify-content:center;gap:8px;font-size:17px;font-weight:700;color:#0F2A43;}' +
    '.htfc-gate-brand .htfc-gate-mark{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;' +
      'border-radius:8px;background:#0F2A43;color:#fff;font-size:13px;font-weight:800;}' +
    '.htfc-gate-desc{margin:14px 0 18px;font-size:13px;color:#5b6b7c;line-height:1.6;}' +
    '.htfc-gate-checking{display:flex;align-items:center;justify-content:center;gap:8px;padding:10px 0 6px;font-size:13px;color:#5b6b7c;}' +
    '.htfc-gate-checking .htfc-spin{width:14px;height:14px;border:2px solid #c8d4df;border-top-color:#0F2A43;border-radius:50%;animation:htfc-rot .8s linear infinite;}' +
    '@keyframes htfc-rot{to{transform:rotate(360deg);}}' +
    '.htfc-gate-form{display:none;}' +
    '.htfc-gate-input{width:100%;height:44px;padding:0 14px;border:1px solid #ccd6df;border-radius:9px;font-size:15px;' +
      'outline:none;transition:border-color .15s;color:#1a2b3c;}' +
    '.htfc-gate-input:focus{border-color:#0F2A43;}' +
    '.htfc-gate-input:disabled{background:#f2f5f8;color:#9aa7b3;}' +
    '.htfc-gate-btn{width:100%;height:44px;margin-top:12px;border:0;border-radius:9px;background:#0F2A43;color:#fff;' +
      'font-size:15px;font-weight:600;cursor:pointer;transition:background .15s;}' +
    '.htfc-gate-btn:hover{background:#16405f;}' +
    '.htfc-gate-btn:disabled{background:#9fb2c2;cursor:not-allowed;}' +
    '.htfc-gate-msg{min-height:18px;margin-top:10px;font-size:12.5px;color:#c0392b;}' +
    '.htfc-gate-note{margin-top:14px;font-size:11.5px;color:#97a5b2;line-height:1.7;}' +
    '.htfc-gate-lock{display:none;padding:8px 0 4px;}' +
    '.htfc-gate-lock-icon{font-size:34px;margin-bottom:10px;}' +
    '.htfc-gate-lock-title{font-size:14.5px;font-weight:600;color:#1a2b3c;margin-bottom:6px;}' +
    '.htfc-gate-countdown{font-size:13px;color:#c0392b;margin-bottom:4px;}' +
    '.htfc-gate-lock-note{margin-top:12px;font-size:11.5px;color:#97a5b2;line-height:1.7;}';

  var overlay = null, card = null;
  var checkingEl = null, formEl = null, lockEl = null;
  var inputEl = null, btnEl = null, msgEl = null, noteEl = null;
  var lockTitleEl = null, countdownEl = null;
  var currentBk = null, countdownTimer = null;

  function whenBody(fn) {
    if (document.body) { fn(); return; }
    document.addEventListener('DOMContentLoaded', fn);
  }

  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html !== undefined) n.innerHTML = html;
    return n;
  }

  function buildUI() {
    var styleEl = document.createElement('style');
    styleEl.textContent = STYLE;
    document.head.appendChild(styleEl);

    overlay = el('div', null, null);
    overlay.id = 'htfc-gate';
    card = el('div', 'htfc-gate-card', '');

    card.appendChild(el('div', 'htfc-gate-brand',
      '<span class="htfc-gate-mark">HT</span><span>华泰期货 · 访问验证</span>'));
    card.appendChild(el('p', 'htfc-gate-desc', '请输入访问密码后继续浏览'));

    checkingEl = el('div', 'htfc-gate-checking', '<span class="htfc-spin"></span><span>正在校验访问状态…</span>');
    card.appendChild(checkingEl);

    formEl = el('div', 'htfc-gate-form', '');
    inputEl = el('input', 'htfc-gate-input', null);
    inputEl.type = 'password';
    inputEl.placeholder = '访问密码';
    inputEl.autocomplete = 'off';
    inputEl.setAttribute('autocapitalize', 'off');
    inputEl.setAttribute('autocorrect', 'off');
    btnEl = el('button', 'htfc-gate-btn', '进 入');
    btnEl.type = 'button';
    msgEl = el('div', 'htfc-gate-msg', '');
    noteEl = el('div', 'htfc-gate-note', '');
    formEl.appendChild(inputEl);
    formEl.appendChild(btnEl);
    formEl.appendChild(msgEl);
    formEl.appendChild(noteEl);
    card.appendChild(formEl);

    lockEl = el('div', 'htfc-gate-lock', '');
    lockTitleEl = el('div', 'htfc-gate-lock-title', '连续 ' + MAX_FAILS + ' 次输入错误，已锁定');
    countdownEl = el('div', 'htfc-gate-countdown', '');
    lockEl.appendChild(el('div', 'htfc-gate-lock-icon', '&#128274;'));
    lockEl.appendChild(lockTitleEl);
    lockEl.appendChild(countdownEl);
    lockEl.appendChild(el('div', 'htfc-gate-lock-note',
      '锁定到期后自动解除，届时可重新输入密码。'));
    card.appendChild(lockEl);

    overlay.appendChild(card);
    document.body.appendChild(overlay);

    inputEl.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter') onAttempt();
    });
    btnEl.addEventListener('click', onAttempt);
  }

  function setNote(bk) {
    noteEl.textContent =
      '授权有效期 ' + (EXPIRE_DAYS > 0 ? EXPIRE_DAYS + ' 天' : '永久') +
      '，同一 IP 后续访问免输密码。' +
      (bk && bk.mode === 'device' ? '（网络校验不可用，已降级为设备级授权，仅本浏览器生效）' : '');
  }

  function showChecking() {
    checkingEl.style.display = 'flex';
    formEl.style.display = 'none';
    lockEl.style.display = 'none';
  }
  function showForm(bk) {
    checkingEl.style.display = 'none';
    formEl.style.display = 'block';
    lockEl.style.display = 'none';
    msgEl.textContent = '';
    setNote(bk);
    if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }
    if (!inputEl.disabled) inputEl.focus();
  }
  function showMsg(t) { msgEl.textContent = t; }

  function release() {
    if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }
    if (overlay && overlay.parentNode) overlay.parentNode.removeChild(overlay);
    document.documentElement.classList.remove('htfc-gate-on');
  }

  /* ---------------- 锁定倒计时（设计决策 4.1：30 分钟自动解除） ---------------- */
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function fmtRemain(ms) {
    var s = Math.max(0, Math.ceil(ms / 1000));
    return pad2(Math.floor(s / 60)) + ':' + pad2(s % 60);
  }
  function showLock(bk) {
    var rec = readLock(bk);
    var until = rec && rec.lockedUntil ? rec.lockedUntil : Date.now() + LOCK_MINUTES * 60000;
    checkingEl.style.display = 'none';
    formEl.style.display = 'none';
    lockEl.style.display = 'block';
    inputEl.disabled = true;
    btnEl.disabled = true;
    if (countdownTimer) clearInterval(countdownTimer);
    countdownTimer = setInterval(function () {
      var remain = until - Date.now();
      if (remain <= 0) {
        clearInterval(countdownTimer); countdownTimer = null;
        clearLock(bk);
        inputEl.disabled = false;
        btnEl.disabled = false;
        showForm(bk);
        return;
      }
      countdownEl.textContent = '剩余 ' + fmtRemain(remain) + ' 后自动解锁';
    }, 500);
    countdownEl.textContent = '剩余 ' + fmtRemain(until - Date.now()) + ' 后自动解锁';
  }

  /* ---------------- 密码校验 ---------------- */
  function onAttempt() {
    if (!currentBk) return;
    var val = inputEl.value;
    if (!val) { showMsg('请输入密码'); return; }
    if (safeEqual(sha256Hex(SALT + val), DIGEST)) {
      var now = Date.now();
      writeAuth(currentBk, {
        ok: 1,
        grantedAt: now,
        expiresAt: EXPIRE_DAYS > 0 ? now + EXPIRE_DAYS * 86400000 : 0
      });
      clearLock(currentBk);
      release();
      return;
    }
    var lock = readLock(currentBk) || { fails: 0 };
    lock.fails = (lock.fails || 0) + 1;
    if (lock.fails >= MAX_FAILS) {
      lock.lockedUntil = Date.now() + LOCK_MINUTES * 60000;
      writeLock(currentBk, lock);
      showLock(currentBk);
      return;
    }
    writeLock(currentBk, lock);
    inputEl.value = '';
    showMsg('密码错误，请重试（剩余 ' + (MAX_FAILS - lock.fails) + ' 次）');
    inputEl.focus();
  }

  /* ---------------- 对外接口（抽象，便于未来切换服务端方案） ---------------- */
  window.HtfcGate = {
    version: '1.0.0',
    saltVer: SALT_VER,
    sha256Hex: sha256Hex,
    safeEqual: safeEqual,
    normalizeIp: normalizeIp,
    getBindingKey: makeBindingKey,
    isAuthorized: function () { return currentBk ? isAuthorized(currentBk) : false; },
    status: function () {
      return currentBk
        ? { mode: currentBk.mode, key: currentBk.key, authorized: isAuthorized(currentBk) }
        : { mode: null, key: null, authorized: false };
    },
    authorize: function (pwd) {
      return makeBindingKey().then(function (bk) {
        currentBk = bk;
        if (typeof pwd !== 'string' || !pwd) return { ok: false, reason: 'empty' };
        var lock = readLock(bk);
        if (lock && lock.lockedUntil && lock.lockedUntil > Date.now()) {
          return { ok: false, reason: 'locked', lockedUntil: lock.lockedUntil }; // 锁定期间拒绝任何提交
        }
        if (lock) clearLock(bk);
        if (safeEqual(sha256Hex(SALT + pwd), DIGEST)) {
          var now = Date.now();
          writeAuth(bk, { ok: 1, grantedAt: now, expiresAt: EXPIRE_DAYS > 0 ? now + EXPIRE_DAYS * 86400000 : 0 });
          clearLock(bk);
          return { ok: true, mode: bk.mode, key: bk.key };
        }
        lock = readLock(bk) || { fails: 0 };
        lock.fails = (lock.fails || 0) + 1;
        if (lock.fails >= MAX_FAILS) {
          lock.lockedUntil = Date.now() + LOCK_MINUTES * 60000;
          writeLock(bk, lock);
          return { ok: false, reason: 'locked', lockedUntil: lock.lockedUntil };
        }
        writeLock(bk, lock);
        return { ok: false, reason: 'wrong', remaining: MAX_FAILS - lock.fails };
      });
    }
  };

  /* ---------------- 启动 ---------------- */
  function start() {
    whenBody(function () {
      buildUI();                    // 遮罩 + “校验中”即刻可见，无白屏
      makeBindingKey().then(function (bk) {
        currentBk = bk;
        var lock = readLock(bk);
        if (lock && lock.lockedUntil && lock.lockedUntil > Date.now()) { showLock(bk); return; }
        if (lock) clearLock(bk);
        if (isAuthorized(bk)) { release(); return; }   // 已授权 IP：直接放行
        showForm(bk);                                   // 未授权：弹密码层
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
