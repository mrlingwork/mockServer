# -*- coding: utf-8 -*-
"""
Web 管理后台：对 responses/<api>/<场景>.json 进行可视化 CRUD。

- 前端：原生 HTML/JS，无外部依赖
- 后端：标准库 JSON/文件操作
- 路径安全：仅允许操作已注册接口目录下的 *.json 文件
"""

from __future__ import unicode_literals

import json
import os
import re
import time

from . import auth as auth_mod
from . import confloader
from . import logger


# 文件名白名单：仅排除路径分隔符 / \ 与 Windows 保留字符 : * ? " < > |，
# 其余常见中英文、数字与特殊符号（含括号、空格、中文标点等）均允许，必须以 .json 结尾
_SAFE_NAME_RE = re.compile(r'^[^/\\:*?"<>|]+\.json$')

INDEX_HTML = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>QCC Mock 管理后台</title>
  <style>
    :root {
      --bg: #f5f7fa;
      --panel: #fff;
      --border: #e0e6ed;
      --primary: #409eff;
      --primary-hover: #66b1ff;
      --danger: #f56c6c;
      --danger-hover: #f78989;
      --success: #67c23a;
      --text: #303133;
      --text-muted: #909399;
      --radius: 6px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      background: var(--bg); color: var(--text); height: 100vh; overflow: hidden;
    }
    .layout { display: flex; height: 100vh; }
    .sidebar {
      width: 260px; background: var(--panel); border-right: 1px solid var(--border);
      display: flex; flex-direction: column;
    }
    .sidebar h2 { margin: 0; padding: 16px; font-size: 16px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .server-info-badge { position: relative; display: inline-flex; align-items: center; gap: 5px; cursor: pointer; font-size: 13px; font-weight: normal; color: var(--text-muted); user-select: none; }
    .server-info-badge:hover, .server-info-badge:focus { color: var(--primary); outline: none; }
    .server-info-badge .dot { width: 7px; height: 7px; border-radius: 50%; background: #22c55e; box-shadow: 0 0 0 3px rgba(34,197,94,.18); }
    .server-info-pop { display: none; position: absolute; top: 150%; right: 0; z-index: 60; min-width: 200px; padding: 10px 12px; background: #fff; border: 1px solid var(--border); border-radius: var(--radius); box-shadow: 0 6px 20px rgba(0,0,0,.14); font-size: 12px; color: #333; line-height: 1.6; white-space: nowrap; cursor: default; }
    .server-info-pop .row { display: flex; justify-content: space-between; gap: 18px; }
    .server-info-pop .row + .row { margin-top: 5px; }
    .server-info-pop .k { color: var(--text-muted); }
    .server-info-pop .v { font-family: "SFMono-Regular", Consolas, Menlo, monospace; }
    .server-info-badge:hover .server-info-pop, .server-info-badge:focus .server-info-pop, .server-info-badge.show .server-info-pop { display: block; }
    .api-list { flex: 1; overflow-y: auto; padding: 8px; }
    .api-item {
      padding: 10px 12px; margin-bottom: 6px; border-radius: var(--radius);
      cursor: pointer; transition: background .2s; border: 1px solid transparent;
    }
    .api-item:hover { background: #ecf5ff; border-color: #d9ecff; }
    .api-item.active { background: var(--primary); color: #fff; border-color: var(--primary); }
    .api-item .code { font-weight: bold; font-size: 14px; }
    .api-item .path-row { display: flex; align-items: center; gap: 6px; margin-top: 2px; }
    .api-item .path { font-size: 12px; opacity: .8; word-break: break-all; flex: 1; }
    .api-item .copy-path-btn {
      flex: none; padding: 1px 6px; font-size: 11px; line-height: 16px; border-radius: 3px;
      background: rgba(64,158,255,.12); color: var(--primary); border: 1px solid rgba(64,158,255,.3);
      cursor: pointer; opacity: 0; transition: opacity .2s;
    }
    .api-item:hover .copy-path-btn, .api-item.active .copy-path-btn { opacity: 1; }
    .api-item.active .copy-path-btn { background: rgba(255,255,255,.25); color: #fff; border-color: rgba(255,255,255,.5); }
    .main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
    .toolbar {
      height: 56px; background: var(--panel); border-bottom: 1px solid var(--border);
      display: flex; align-items: center; padding: 0 16px; gap: 10px;
    }
    .toolbar h3 { margin: 0; flex: 1; font-size: 16px; }
    .btn {
      padding: 8px 14px; border: 1px solid var(--border); background: #fff; border-radius: var(--radius);
      cursor: pointer; font-size: 13px; transition: all .2s;
    }
    .btn:hover { border-color: var(--primary); color: var(--primary); }
    .btn-primary { background: var(--primary); color: #fff; border-color: var(--primary); }
    .btn-primary:hover { background: var(--primary-hover); color: #fff; }
    .btn-danger { color: var(--danger); border-color: var(--danger); }
    .btn-danger:hover { background: var(--danger); color: #fff; }
    .btn-outline { color: var(--primary); border-color: var(--primary); }
    .btn-outline:hover { background: var(--primary); color: #fff; }
    .editor-actions {
      margin-top: 10px; display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
    }
    .act-group { display: flex; gap: 8px; flex-wrap: wrap; }
    .act-divider { width: 1px; align-self: stretch; min-height: 22px; background: var(--border); }
    .act-tools .btn { color: var(--text-muted); }
    .act-tools .btn:hover:not(:disabled) { color: var(--text); }
    .btn-success { background: var(--success); color: #fff; border-color: var(--success); }
    .workspace { flex: 1; display: flex; overflow: hidden; }
    .file-panel {
      width: 260px; background: var(--panel); border-right: 1px solid var(--border);
      display: flex; flex-direction: column;
    }
    .file-panel h4 { margin: 0; padding: 12px 14px; font-size: 14px; border-bottom: 1px solid var(--border); }
    .file-list { flex: 1; overflow-y: auto; padding: 8px; }
    .file-item {
      padding: 8px 10px; margin-bottom: 4px; border-radius: var(--radius);
      cursor: pointer; display: flex; justify-content: space-between; align-items: center;
      font-size: 13px; border: 1px solid transparent;
    }
    .file-item:hover { background: #f5f7fa; border-color: var(--border); }
    .file-item.active { background: #ecf5ff; border-color: var(--primary); color: var(--primary); }
    .file-item .default-badge { font-size: 11px; color: var(--text-muted); flex: none; }
    .file-item .fname {
      flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }
    .file-actions { display: none; gap: 2px; flex: none; margin-left: 6px; }
    .file-item:hover .file-actions, .file-item.active .file-actions { display: flex; }
    .file-actions button {
      width: 22px; height: 22px; padding: 0; line-height: 1; font-size: 12px;
      border: 1px solid transparent; border-radius: 4px; background: transparent;
      cursor: pointer; color: var(--text-muted);
    }
    .file-actions button:hover { background: #fff; border-color: var(--border); color: var(--text); }
    .file-actions button.act-del:hover { border-color: var(--danger); color: var(--danger); }
    .file-item.active .file-actions button { color: var(--primary); }
    .file-item.active .file-actions button:hover { background: rgba(255,255,255,.85); }
    .fname-input {
      flex: 1; min-width: 0; font-size: 13px; padding: 3px 6px; border-radius: 4px;
      border: 1px solid var(--primary); outline: none; background: #fff; color: var(--text);
      font-family: inherit;
    }
    .fname-input.invalid { border-color: var(--danger); background: #fff6f6; }
    .inline-hint { font-size: 11px; color: var(--text-muted); padding: 2px 10px 6px; }
    .inline-hint.error { color: var(--danger); }
    .ctx-menu {
      position: absolute; z-index: 3000; min-width: 132px; background: #fff;
      border: 1px solid var(--border); border-radius: var(--radius);
      box-shadow: 0 6px 20px rgba(0,0,0,.12); padding: 4px 0; font-size: 13px;
    }
    .ctx-menu div {
      padding: 7px 14px; cursor: pointer; display: flex; align-items: center; gap: 8px;
    }
    .ctx-menu div:hover { background: #f5f7fa; }
    .ctx-menu div.danger { color: var(--danger); }
    .ctx-menu div.disabled { color: var(--text-muted); cursor: not-allowed; opacity: .55; }
    .ctx-menu div.disabled:hover { background: transparent; }
    .ctx-menu hr { border: 0; border-top: 1px solid var(--border); margin: 4px 0; }
    .editor-panel { flex: 1; display: flex; flex-direction: column; padding: 16px; overflow: hidden; }
    .editor-info { margin-bottom: 10px; font-size: 13px; color: var(--text-muted); }
    .editor-info code { background: #f0f0f0; padding: 2px 6px; border-radius: 4px; }
    textarea {
      flex: 1; width: 100%; border: 1px solid var(--border); border-radius: var(--radius);
      padding: 12px; font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
      font-size: 13px; line-height: 1.6; resize: none; outline: none;
    }
    textarea:focus { border-color: var(--primary); }
    .status-bar {
      height: 36px; background: var(--panel); border-top: 1px solid var(--border);
      display: flex; align-items: center; padding: 0 16px; font-size: 12px; color: var(--text-muted);
    }
    .toast {
      position: fixed; bottom: 20px; right: 20px; padding: 10px 16px; border-radius: var(--radius);
      color: #fff; font-size: 13px; z-index: 100; opacity: 0; transition: opacity .3s;
    }
    .toast.show { opacity: 1; }
    .toast.success { background: var(--success); }
    .toast.error { background: var(--danger); }
    .empty { display: flex; align-items: center; justify-content: center; height: 100%; color: var(--text-muted); font-size: 14px; }
    .search-box { padding: 8px 10px; border-bottom: 1px solid var(--border); }
    .search-box input {
      width: 100%; box-sizing: border-box; padding: 7px 10px; font-size: 13px;
      border: 1px solid var(--border); border-radius: var(--radius); outline: none;
    }
    .search-box input:focus { border-color: var(--primary); }
    .search-box span { display: block; margin-top: 6px; font-size: 11px; color: var(--text-muted); }
    .tag-paging {
      display: inline-block; margin-left: 6px; padding: 0 5px; border-radius: 3px;
      font-size: 10px; line-height: 15px; background: #e8f0fe; color: #1a73e8; vertical-align: middle;
    }
    .path-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .path-bar code { background: #f0f0f0; padding: 2px 6px; border-radius: 4px; word-break: break-all; }
    .path-bar .btn { padding: 3px 8px; font-size: 12px; }
    .file-search { padding: 8px 10px; border-bottom: 1px solid var(--border); }
    .file-search input {
      width: 100%; box-sizing: border-box; padding: 6px 10px; font-size: 13px;
      border: 1px solid var(--border); border-radius: var(--radius); outline: none;
    }
    .file-search input:focus { border-color: var(--primary); }
    .modal-mask {
      position: fixed; inset: 0; background: rgba(0,0,0,.4);
      display: none; align-items: center; justify-content: center; z-index: 200;
    }
    .modal-mask.show { display: flex; }
    .modal { background: #fff; border-radius: 8px; width: 520px; max-width: 92vw; max-height: 84vh; overflow: auto; box-shadow: 0 8px 30px rgba(0,0,0,.2); }
    .modal-header { display: flex; justify-content: space-between; align-items: center; padding: 14px 16px; border-bottom: 1px solid var(--border); font-weight: bold; font-size: 15px; }
    .modal-body { padding: 16px; font-size: 13px; }
    .modal-body .kv { margin-bottom: 14px; }
    .modal-body .kv label { display: block; color: var(--text-muted); margin-bottom: 4px; }
    .modal-body .kv code { display: block; background: #f5f7fa; padding: 8px 10px; border-radius: 6px; font-family: monospace; word-break: break-all; white-space: pre-wrap; }
    .modal-body .copy-row { display: flex; gap: 8px; margin-top: 6px; }
    .acct-card { border: 1px solid var(--border); border-radius: 6px; padding: 12px; margin-bottom: 10px; }
    .acct-head { font-weight: bold; font-size: 13px; margin-bottom: 8px; color: var(--text); }
    .acct-head .acct-key { font-weight: normal; color: var(--text-muted); font-family: monospace; font-size: 12px; margin-left: 6px; }
    .acct-sep { border: none; border-top: 1px dashed var(--border); margin: 14px 0; }
    .kv .btn-eye { flex: none; }
    .secret-warn { color: #e6a23c; font-size: 12px; margin: 2px 0 0; }
    .modal-body textarea {
      width: 100%; border: 1px solid var(--border); border-radius: 6px;
      padding: 10px; font-family: "SFMono-Regular", Consolas, Menlo, monospace;
      font-size: 12px; line-height: 1.5; resize: vertical; outline: none;
    }
    .modal-body textarea:focus { border-color: var(--primary); }
  </style>
</head>
<body>
  <div class="layout">
    <div class="sidebar">
      <h2>
        <span>Mock 管理后台</span>
        <span class="server-info-badge" id="serverInfoBadge" tabindex="0" role="button" aria-label="运行信息" title="悬浮或点击查看启动时间/运行时长">
          <span class="dot"></span>⏱
          <div class="server-info-pop" id="serverInfo">
            <div class="row"><span class="k">启动时间</span><span class="v" id="startTime">--</span></div>
            <div class="row"><span class="k">运行时长</span><span class="v" id="uptime">--</span></div>
          </div>
        </span>
      </h2>
      <div class="search-box">
        <label style="font-size:12px;color:var(--text-muted);">数据源</label>
        <select id="sourceSelect" style="width:100%;box-sizing:border-box;padding:7px 10px;font-size:13px;border:1px solid var(--border);border-radius:var(--radius);outline:none;"></select>
        <input id="apiSearch" type="search" placeholder="搜索接口编号 / 名称 / 路径" autocomplete="off">
        <span id="apiCount"></span>
      </div>
      <div class="api-list" id="apiList"></div>
    </div>
    <div class="main">
      <div class="toolbar">
        <h3 id="currentTitle">请选择接口</h3>
        <button class="btn" id="btnConfig" title="编辑当前数据源接口注册表">⚙ 注册表</button>
        <button class="btn" id="btnToken" title="查看联调密钥/Token">🔑 Token</button>
        <button class="btn" id="btnCalls" title="查看调用记录">📊 调用记录</button>
        <button class="btn btn-success" id="btnReload" title="重新加载配置">🔄 重载</button>
      </div>
      <div class="workspace" id="workspace">
        <div class="file-panel">
          <h4>报文文件</h4>
          <div class="file-search">
            <input id="fileSearch" type="search" placeholder="搜索文件名…" autocomplete="off">
          </div>
          <div class="file-list" id="fileList">
            <div class="empty">请选择左侧接口</div>
          </div>
        </div>
        <div class="editor-panel">
          <div class="editor-info" id="editorInfo"></div>
          <textarea id="editor" placeholder="选择或创建一个报文文件…" spellcheck="false"></textarea>
          <div class="editor-actions">
            <div class="act-group">
              <button class="btn btn-primary" id="btnSave">💾 保存</button>
              <button class="btn btn-outline" id="btnAdd">➕ 新增</button>
              <button class="btn btn-danger" id="btnDelete">🗑 删除</button>
            </div>
            <div class="act-divider"></div>
            <div class="act-group act-tools">
              <button class="btn" id="btnFormat" title="格式化 JSON">🔧 格式化</button>
              <button class="btn" id="btnPreview" disabled title="预览引擎组装后的完整响应">👁 预览</button>
              <button class="btn" id="btnCopyCurl" disabled title="复制可直接执行的 curl 命令">📋 curl</button>
            </div>
          </div>
        </div>
      </div>
      <div class="workspace" id="callsPanel" style="display:none; flex-direction:column; padding:16px;">
        <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:12px;">
          <strong style="font-size:15px;">📊 调用记录</strong>
          <select id="callSource" style="padding:6px 10px;font-size:13px;border:1px solid var(--border);border-radius:var(--radius);"></select>
          <select id="callStatus" style="padding:6px 10px;font-size:13px;border:1px solid var(--border);border-radius:var(--radius);">
            <option value="">业务状态: 全部</option>
            <option value="200">200 成功</option>
            <option value="201">201 无结果</option>
            <option value="101">101 KEY无效</option>
            <option value="107">107 签名错误</option>
            <option value="115">115 过期</option>
            <option value="404">404 未找到</option>
            <option value="405">405 方法不允许</option>
            <option value="401">401 鉴权失败</option>
          </select>
          <input id="callQuery" type="search" placeholder="关键字：路径/接口/命中值/客户端IP" style="padding:6px 10px;font-size:13px;border:1px solid var(--border);border-radius:var(--radius);min-width:240px;outline:none;">
          <button class="btn btn-primary" id="callRefresh">🔄 刷新</button>
          <button class="btn btn-danger" id="callClear">🗑 清空</button>
          <button class="btn" id="callBack">← 返回报文管理</button>
          <span id="callMeta" style="font-size:12px;color:var(--text-muted);"></span>
        </div>
        <div style="flex:1; overflow:auto; border:1px solid var(--border); border-radius:var(--radius); background:#fff;">
          <table style="width:100%; border-collapse:collapse; font-size:12px;">
            <thead style="position:sticky; top:0; background:#f5f7fa;">
              <tr>
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">时间</th>
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">源</th>
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">方法</th>
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">路径 / 接口</th>
                <th style="padding:8px; text-align:center; border-bottom:1px solid var(--border);">HTTP</th>
                <th style="padding:8px; text-align:center; border-bottom:1px solid var(--border);">业务</th>
                <th style="padding:8px; text-align:center; border-bottom:1px solid var(--border);">鉴权</th>
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">命中值</th>
                <th style="padding:8px; text-align:center; border-bottom:1px solid var(--border);">出参报文</th>
                <th style="padding:8px; text-align:right; border-bottom:1px solid var(--border);">耗时</th>
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">客户端</th>
              </tr>
            </thead>
            <tbody id="callsBody"></tbody>
          </table>
        </div>
      </div>
      <div class="status-bar" id="statusBar">就绪</div>
    </div>
  </div>
  <div class="modal-mask" id="modalMask">
    <div class="modal">
      <div class="modal-header"><span id="modalTitle">联调 Token</span><button class="btn" id="modalClose">✕ 关闭</button></div>
      <div class="modal-body" id="modalBody"></div>
    </div>
  </div>
    <div class="modal-mask" id="configModal">
    <div class="modal" style="width:760px;">
      <div class="modal-header"><span id="configTitle">编辑数据源注册表</span><button class="btn" id="configClose">✕ 关闭</button></div>
      <div class="modal-body">
        <div style="margin-bottom:10px; font-size:12px; color:var(--text-muted);">
          修改后写入 <code>config/sources/&lt;code&gt;.json</code> 的 apis 段并<b>立即热重载</b>。注意：仅修改 path / match / paging / methods 等路由与匹配配置；报文内容请在左侧接口文件里改。
        </div>
        <textarea id="configEditor" spellcheck="false" style="height:440px;"></textarea>
        <div style="margin-top:12px; display:flex; gap:10px;">
          <button class="btn btn-primary" id="configSave">💾 保存并热重载</button>
          <button class="btn" id="configFormat">🔧 格式化</button>
        </div>
      </div>
    </div>
  </div>
  <div class="toast" id="toast"></div>

  <script>
    const state = { sources: [], source: '', apis: [], currentApi: null, currentFile: null, dirty: false, keyword: '', currentFiles: [], fileKeyword: '' };
    const $ = id => document.getElementById(id);

    function toast(msg, type = 'success') {
      const el = $('toast');
      el.textContent = msg;
      el.className = 'toast ' + type + ' show';
      setTimeout(() => el.className = 'toast', 2500);
    }

    function setStatus(text) {
      $('statusBar').textContent = text;
    }

    function copyText(text, msg) {
      const done = () => toast(msg || '已复制');
      const fallback = () => {
        const ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.focus(); ta.select();
        try { document.execCommand('copy'); done(); }
        catch (e) { toast('复制失败，请手动选择', 'error'); }
        document.body.removeChild(ta);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(fallback);
      } else { fallback(); }
    }

    function showModal(id) { $(id).classList.add('show'); }
    function hideModal(id) { $(id).classList.remove('show'); }

    async function fetchJSON(url, opts) {
      const res = await fetch(url, opts);
      const text = await res.text();
      try {
        const data = JSON.parse(text);
        // 后端业务错误仍返回 HTTP 200，但报文中 Status != "200"，必须以此判定成败
        const ok = res.ok && (typeof data.Status !== 'string' || data.Status === '200');
        return { ok, data, status: res.status };
      }
      catch { return { ok: res.ok, data: text, status: res.status }; }
    }

    async function loadSources() {
      const r = await fetchJSON('/admin/api/sources');
      if (!r.ok) { toast('加载数据源列表失败', 'error'); return; }
      state.sources = r.data.Result || [];
      const sel = $('sourceSelect');
      sel.innerHTML = state.sources.map(s =>
        `<option value="${s.code}">${s.name}（${s.code} · ${s.authType}${s.envelope === 'raw' ? ' · 原样' : ''}）</option>`).join('');
      const csel = $('callSource');
      csel.innerHTML = '<option value="">全部数据源</option>' + state.sources.map(s =>
        `<option value="${s.code}">${s.name}</option>`).join('');
      state.source = state.sources.length ? state.sources[0].code : '';
      sel.value = state.source;
    }

    async function loadApis() {
      const r = await fetchJSON('/admin/api/apis?source=' + encodeURIComponent(state.source || ''));
      if (!r.ok) { toast('加载接口列表失败', 'error'); return; }
      state.apis = r.data.Result || [];
      renderApiList();
      setStatus(`数据源 ${state.source} 已加载 ${state.apis.length} 个接口`);
    }

    function filteredApis() {
      const kw = (state.keyword || '').trim().toLowerCase();
      if (!kw) return state.apis;
      return state.apis.filter(a =>
        String(a.apiCode).indexOf(kw) >= 0 ||
        (a.name || '').toLowerCase().indexOf(kw) >= 0 ||
        (a.path || '').toLowerCase().indexOf(kw) >= 0);
    }

    function renderApiList() {
      const box = $('apiList');
      const list = filteredApis();
      $('apiCount').textContent = state.keyword
        ? `匹配 ${list.length} / ${state.apis.length} 个接口`
        : `共 ${state.apis.length} 个接口`;
      if (!list.length) { box.innerHTML = '<div class="empty">无匹配接口</div>'; return; }
      box.innerHTML = list.map(api => `
        <div class="api-item ${state.currentApi === api.apiCode ? 'active' : ''}" data-code="${api.apiCode}">
          <div class="code">${api.apiCode} ${api.name}${api.paging ? '<span class="tag-paging">分页</span>' : ''}</div>
          <div class="path-row">
            <div class="path">${api.path}</div>
            <button class="copy-path-btn" data-path="${api.path}" type="button" title="复制资源路径">复制</button>
          </div>
        </div>
      `).join('');
      box.querySelectorAll('.api-item').forEach(el => {
        el.onclick = () => selectApi(el.dataset.code);
      });
      box.querySelectorAll('.copy-path-btn').forEach(btn => {
        btn.onclick = (e) => { e.stopPropagation(); copyText(btn.dataset.path, '已复制：' + btn.dataset.path); };
      });
    }

    async function selectApi(code) {
      state.currentApi = code;
      state.currentFile = null;
      state.dirty = false;
      renderApiList();
      const api = state.apis.find(a => a.apiCode === code);
      $('currentTitle').textContent = api ? `${code} ${api.name}` : code;
      $('editor').value = '';
      $('editorInfo').innerHTML = '';
      $('btnPreview').disabled = true;
      await loadFiles(code);
    }

    async function loadFiles(code) {
      const box = $('fileList');
      box.innerHTML = '<div class="empty">加载中…</div>';
      const r = await fetchJSON(`/admin/api/files?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(code)}`);
      if (!r.ok) { box.innerHTML = '<div class="empty">加载失败</div>'; return; }
      state.currentFiles = r.data.Result || [];
      renderFiles();
      setStatus(`接口 ${code} 共 ${state.currentFiles.length} 个报文文件`);
    }

    function renderFiles() {
      const box = $('fileList');
      const kw = (state.fileKeyword || '').trim().toLowerCase();
      const files = (state.currentFiles || []).filter(f => !kw || f.name.toLowerCase().indexOf(kw) >= 0);
      if (!files.length) { box.innerHTML = '<div class="empty">无匹配文件</div>'; return; }
      box.innerHTML = files.map(f => `
        <div class="file-item ${state.currentFile === f.name ? 'active' : ''}" data-name="${escapeHtml(f.name)}" data-default="${f.isDefault ? '1' : ''}">
          <span class="fname" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>
          ${f.isDefault ? '<span class="default-badge">默认</span>' : ''}
          <span class="file-actions">
            ${f.isDefault ? '' : '<button class="act-rename" type="button" title="重命名">✏️</button>'}
            <button class="act-clone" type="button" title="复制为新文件">📄</button>
            ${f.isDefault ? '' : '<button class="act-del" type="button" title="删除">🗑</button>'}
          </span>
        </div>
      `).join('');
      box.querySelectorAll('.file-item').forEach(el => {
        const name = el.dataset.name;
        el.onclick = (e) => {
          if (e.target.closest('.file-actions')) return;
          if (el.querySelector('.fname-input')) return;
          selectFile(name);
        };
        el.oncontextmenu = (e) => { e.preventDefault(); showCtxMenu(e, el); };
        const btnR = el.querySelector('.act-rename');
        if (btnR) btnR.onclick = (e) => { e.stopPropagation(); startInlineEdit(el, 'rename'); };
        const btnC = el.querySelector('.act-clone');
        if (btnC) btnC.onclick = (e) => { e.stopPropagation(); startInlineEdit(el, 'clone'); };
        const btnD = el.querySelector('.act-del');
        if (btnD) btnD.onclick = (e) => { e.stopPropagation(); deleteFileByName(name); };
      });
    }

    function closeCtxMenu() {
      const m = document.querySelector('.ctx-menu');
      if (m) m.remove();
    }

    function showCtxMenu(e, el) {
      closeCtxMenu();
      const name = el.dataset.name;
      const isDefault = el.dataset.default === '1';
      const menu = document.createElement('div');
      menu.className = 'ctx-menu';
      menu.innerHTML = `
        <div class="${isDefault ? 'disabled' : ''}" data-act="rename">✏️ 重命名</div>
        <div data-act="clone">📄 复制文件</div>
        <hr>
        <div class="${isDefault ? 'disabled' : 'danger'}" data-act="delete">🗑 删除</div>`;
      menu.style.left = e.pageX + 'px';
      menu.style.top = e.pageY + 'px';
      document.body.appendChild(menu);
      const r = menu.getBoundingClientRect();
      if (r.right > window.innerWidth) menu.style.left = (e.pageX - r.width) + 'px';
      if (r.bottom > window.innerHeight) menu.style.top = (e.pageY - r.height) + 'px';
      menu.querySelectorAll('div[data-act]').forEach(item => {
        item.onclick = () => {
          if (item.classList.contains('disabled')) return;
          const act = item.dataset.act;
          closeCtxMenu();
          if (act === 'rename') startInlineEdit(el, 'rename');
          else if (act === 'clone') startInlineEdit(el, 'clone');
          else if (act === 'delete') deleteFileByName(name);
        };
      });
    }
    document.addEventListener('click', closeCtxMenu);
    document.addEventListener('scroll', closeCtxMenu, true);

    function startInlineEdit(el, mode) {
      closeCtxMenu();
      if (el.querySelector('.fname-input')) return;
      const oldName = el.dataset.name;
      const base = oldName.replace(/\.json$/i, '');
      const initial = mode === 'clone' ? base + '_copy' : base;
      const raw = el.innerHTML;

      el.innerHTML = `<input class="fname-input" type="text" spellcheck="false" value="${escapeHtml(initial)}">
                      <span class="default-badge">.json</span>`;
      const input = el.querySelector('.fname-input');
      input.focus();
      input.select();

      let finished = false;
      const restore = () => {
        if (finished) return;
        finished = true;
        el.innerHTML = raw;
        renderFiles();
      };
      const submit = async () => {
        if (finished) return;
        let v = (input.value || '').trim();
        if (!v) { restore(); return; }
        if (!v.toLowerCase().endsWith('.json')) v += '.json';
        if (v === oldName && mode === 'rename') { restore(); return; }
        const err = validateFileName(v, oldName, mode);
        if (err) {
          input.classList.add('invalid');
          toast(err, 'error');
          input.focus();
          return;
        }
        finished = true;
        if (mode === 'rename') await doRename(oldName, v);
        else await doClone(oldName, v);
      };
      input.oninput = () => input.classList.remove('invalid');
      input.onkeydown = (e) => {
        if (e.key === 'Enter') { e.preventDefault(); submit(); }
        else if (e.key === 'Escape') { e.preventDefault(); restore(); }
      };
      input.onblur = () => setTimeout(restore, 120);
      input.onclick = (e) => e.stopPropagation();
    }

    function validateFileName(name, oldName, mode) {
      if (name === '_default.json') return '不能使用保留名 _default.json';
      if (/[\\/]|\.\./.test(name)) return '文件名不能包含 / \\ 或 ..';
      const exists = (state.currentFiles || []).some(
        f => f.name.toLowerCase() === name.toLowerCase() && !(mode === 'rename' && f.name === oldName));
      if (exists) return '文件已存在：' + name;
      return null;
    }

    async function doRename(oldName, newName) {
      const url = `/admin/api/file/rename?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}`
        + `&old=${encodeURIComponent(oldName)}&new=${encodeURIComponent(newName)}`;
      const r = await fetchJSON(url, { method: 'POST' });
      if (!r.ok) { toast(r.data.Message || '重命名失败', 'error'); renderFiles(); return; }
      toast('已重命名为 ' + newName);
      const wasCurrent = state.currentFile === oldName;
      if (wasCurrent) state.currentFile = newName;
      await loadFiles(state.currentApi);
      if (wasCurrent) { updateEditorInfo(); setStatus(`已重命名为 ${newName}`); }
    }

    async function doClone(fromName, toName) {
      const url = `/admin/api/file/clone?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}`
        + `&from=${encodeURIComponent(fromName)}&to=${encodeURIComponent(toName)}`;
      const r = await fetchJSON(url, { method: 'POST' });
      if (!r.ok) { toast(r.data.Message || '复制失败', 'error'); renderFiles(); return; }
      toast('已复制为 ' + toName);
      await loadFiles(state.currentApi);
      selectFile(toName);
    }

    async function deleteFileByName(name) {
      closeCtxMenu();
      if (name === '_default.json') { toast('不允许删除默认报文', 'error'); return; }
      if (!confirm(`确定删除 ${name} 吗？删除后不可恢复。`)) return;
      const r = await fetchJSON(`/admin/api/file?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}&name=${encodeURIComponent(name)}`, { method: 'DELETE' });
      if (!r.ok) { toast(r.data.Message || '删除失败', 'error'); return; }
      toast('删除成功');
      if (state.currentFile === name) {
        state.currentFile = null;
        state.dirty = false;
        $('editor').value = '';
        $('btnPreview').disabled = true;
        $('btnCopyCurl').disabled = true;
        $('editorInfo').innerHTML = '';
        setStatus('文件已删除');
      }
      await loadFiles(state.currentApi);
    }

    async function selectFile(name) {
      if (state.dirty && !confirm('当前文件未保存，确定要切换吗？')) return;
      const r = await fetchJSON(`/admin/api/file?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}&name=${encodeURIComponent(name)}`);
      if (!r.ok) { toast('读取文件失败', 'error'); return; }
      state.currentFile = name;
      state.dirty = false;
      $('editor').value = r.data.Result || '';
      $('btnPreview').disabled = false;
      $('btnCopyCurl').disabled = false;
      renderFileList();
      updateEditorInfo();
      setStatus(`已加载 ${name}`);
    }

    function renderFileList() {
      document.querySelectorAll('.file-item').forEach(el => {
        el.classList.toggle('active', el.dataset.name === state.currentFile);
      });
    }

    function updateEditorInfo() {
      const api = state.apis.find(a => a.apiCode === state.currentApi);
      const match = api ? `匹配参数 <code>${api.match}</code>` : '';
      const relPath = `responses/${state.currentApi}/${state.currentFile}`;
      $('editorInfo').innerHTML = `
        <div class="path-bar">
          <span>路径：</span>
          <code id="pathText">${relPath}</code>
          <button class="btn" id="btnCopyPath" type="button">📋 复制路径</button>
          <span>${match}</span>
        </div>`;
      $('btnCopyPath').onclick = () => copyText(relPath, '路径已复制');
    }

    async function saveFile() {
      if (!state.currentApi || !state.currentFile) { toast('请先选择文件', 'error'); return; }
      const content = $('editor').value;
      try { JSON.parse(content); } catch(e) { toast('JSON 格式错误：' + e.message, 'error'); return; }
      const r = await fetchJSON(`/admin/api/file?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}&name=${encodeURIComponent(state.currentFile)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: content
      });
      if (!r.ok) { toast(r.data.Message || '保存失败', 'error'); return; }
      state.dirty = false;
      toast('保存成功，热加载 2 秒内生效');
      setStatus(`已保存 ${state.currentFile}`);
    }

    async function addFile() {
      if (!state.currentApi) { toast('请先选择接口', 'error'); return; }
      let name = prompt('请输入文件名（如：腾讯，自动补 .json；不要包含 / 或 ..）');
      if (!name) return;
      name = name.trim();
      if (!name.toLowerCase().endsWith('.json')) name += '.json';
      if (name === '_default.json') { toast('不能使用保留名 _default.json', 'error'); return; }
      const r = await fetchJSON(`/admin/api/file?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}&name=${encodeURIComponent(name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}'
      });
      if (!r.ok) { toast(r.data.Message || '创建失败', 'error'); return; }
      toast('创建成功：' + name);
      await loadFiles(state.currentApi);
      selectFile(name);
    }

    async function deleteFile() {
      if (!state.currentApi || !state.currentFile) { toast('请先选择文件', 'error'); return; }
      await deleteFileByName(state.currentFile);
    }

    function formatJSON() {
      const raw = $('editor').value;
      try {
        $('editor').value = JSON.stringify(JSON.parse(raw), null, 2);
        state.dirty = true;
      } catch(e) { toast('JSON 格式错误：' + e.message, 'error'); }
    }

    async function previewResponse() {
      if (!state.currentApi || !state.currentFile) return;
      const r = await fetchJSON(`/admin/api/preview?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}&name=${encodeURIComponent(state.currentFile)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}'
      });
      if (!r.ok) { toast('预览失败', 'error'); return; }
      const win = window.open('', '_blank');
      win.document.write('<pre style="background:#f5f7fa;padding:16px;font:13px monospace;white-space:pre-wrap;">' + JSON.stringify(r.data.Result, null, 2) + '</pre>');
    }

    async function reloadConfig() {
      const r = await fetchJSON('/admin/reload', { method: 'POST' });
      if (!r.ok) { toast('重载失败', 'error'); return; }
      toast('配置已重载');
      await loadApis();
      if (state.currentApi) await loadFiles(state.currentApi);
    }

    async function openConfig() {
      const r = await fetchJSON('/admin/api/config?source=' + encodeURIComponent(state.source));
      if (!r.ok) { toast('加载注册表失败', 'error'); return; }
      const src = state.sources.find(s => s.code === state.source);
      $('configTitle').textContent = '编辑数据源注册表：' + (src ? src.name + '（' + src.code + '）' : state.source);
      $('configEditor').value = JSON.stringify(r.data.Result, null, 2);
      showModal('configModal');
    }

    async function saveConfig() {
      const content = $('configEditor').value;
      try { JSON.parse(content); }
      catch (e) { toast('JSON 格式错误：' + e.message, 'error'); return; }
      const r = await fetchJSON('/admin/api/config?source=' + encodeURIComponent(state.source), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: content
      });
      if (!r.ok) { toast(r.data.Message || '保存失败', 'error'); return; }
      toast(r.data.Message || '注册表已保存并热重载');
      hideModal('configModal');
      await loadSources();
      state.source = state.sources.length ? state.sources[0].code : '';
      $('sourceSelect').value = state.source;
      await loadApis();
      if (state.currentApi) await loadFiles(state.currentApi);
    }

    function formatConfig() {
      try { $('configEditor').value = JSON.stringify(JSON.parse($('configEditor').value), null, 2); }
      catch (e) { toast('JSON 格式错误：' + e.message, 'error'); }
    }

    function escapeHtml(s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
      ));
    }
    async function openToken() {
      const r = await fetchJSON('/admin/token?source=' + encodeURIComponent(state.source));
      if (!r.ok) { toast('获取凭据失败', 'error'); return; }
      const d = r.data.Result || {};
      const authType = d.authType || 'qcc';
      let html = '';
      if (authType === 'none') {
        html = `<div class="acct-card"><div class="acct-head">无需签名</div>
          <div style="color:var(--text-muted);font-size:13px;">该数据源 auth.type=none，请求不需要任何签名/头。直接带业务参数调用即可。</div></div>`;
      } else if (authType === 'header') {
        html = (d.accounts || []).map(a => `
          <div class="acct-card">
            <div class="acct-head">${escapeHtml(a.remark || (a.appKey || '账号'))}<span class="acct-key">${escapeHtml(a.appKey)}</span></div>
            <div class="kv"><label>请求头 ${escapeHtml(a.headerName || 'Authorization')}</label><code>${escapeHtml(a.headerValue)}</code>
              <div class="copy-row"><button class="btn btn-copy" data-copy='${escapeHtml(a.headerValue)}'>📋 复制请求头</button></div></div>
            <div class="kv"><label>uid / pwd</label><code>${escapeHtml(a.appKey)} / ${escapeHtml(a.secretKey === '(请求头值)' ? '' : a.secretKey)}</code></div>
          </div>`).join('<hr class="acct-sep">');
        html += `<div style="color:var(--text-muted);font-size:12px;margin-top:6px;">调用时在 HTTP 头加 ${escapeHtml((d.accounts[0] || {}).headerName || 'Authorization')} 即可，无需时间戳。</div>`;
      } else {
        const draw = (a) => `
          <div class="acct-card">
            <div class="acct-head">${escapeHtml(a.remark || '账号')}<span class="acct-key">${escapeHtml(a.appKey)}</span></div>
            <div class="kv"><label>AppKey（请求参数 key）</label><code>${escapeHtml(a.appKey)}</code>
              <div class="copy-row"><button class="btn btn-copy" data-copy="${escapeHtml(a.appKey)}">📋 复制</button></div></div>
            <div class="kv"><label>SecretKey（仅测试用，请勿外泄）</label>
              <code class="secret-text" data-secret="${escapeHtml(a.secretKey)}">${escapeHtml(a.secretKey)}</code>
              <p class="secret-warn">⚠️ 截图/共享前请先点「隐藏」</p>
              <div class="copy-row">
                <button class="btn btn-eye" data-target="secret">🙈 隐藏</button>
                <button class="btn btn-copy" data-copy="${escapeHtml(a.secretKey)}">📋 复制</button>
              </div></div>
            <div class="kv"><label>Timespan（秒级时间戳）</label><code>${escapeHtml(a.Timespan)}</code>
              <div class="copy-row"><button class="btn btn-copy" data-copy="${escapeHtml(a.Timespan)}">📋 复制</button></div></div>
            <div class="kv"><label>Token（MD5(key + Timespan + SecretKey) 大写）</label><code>${escapeHtml(a.Token)}</code>
              <div class="copy-row"><button class="btn btn-copy" data-copy="${escapeHtml(a.Token)}">📋 复制</button></div></div>
          </div>`;
        if (Array.isArray(d.accounts) && d.accounts.length) {
          html = d.accounts.map(draw).join('<hr class="acct-sep">');
          html += `<div style="color:var(--text-muted);font-size:12px;margin-top:6px;">算法：${escapeHtml(d.algorithm || '')}；服务端容差 ${d.tolerance || 300} 秒内有效，复制后请尽快使用。</div>`;
        } else {
          html = draw({ appKey: d.key, secretKey: '', remark: '当前账号', Timespan: d.Timespan, Token: d.Token });
          html += `<div style="color:var(--text-muted);font-size:12px;margin-top:6px;">${escapeHtml(d.algorithm || '')}；服务端容差 ${d.tolerance || 0} 秒内有效。</div>`;
        }
      }
      $('modalBody').innerHTML = html;
      $('modalBody').querySelectorAll('.btn-copy').forEach(btn => {
        btn.onclick = () => copyText(btn.dataset.copy, '已复制');
      });
      $('modalBody').querySelectorAll('.btn-eye').forEach(btn => {
        btn.onclick = () => {
          const code = btn.closest('.kv').querySelector('.secret-text');
          const hidden = code.dataset.hidden === '1';
          if (hidden) {
            code.textContent = code.dataset.secret;
            code.dataset.hidden = '0';
            btn.textContent = '🙈 隐藏';
          } else {
            code.textContent = '••••••••••••••••••••';
            code.dataset.hidden = '1';
            btn.textContent = '👁 显示';
          }
        };
      });
      showModal('modalMask');
    }

    async function copyCurl() {
      if (!state.currentApi || !state.currentFile) { toast('请先选择文件', 'error'); return; }
      const r = await fetchJSON(`/admin/api/curl?source=${encodeURIComponent(state.source)}&api=${encodeURIComponent(state.currentApi)}&name=${encodeURIComponent(state.currentFile)}`);
      if (!r.ok) { toast(r.data.Message || '生成失败', 'error'); return; }
      copyText(r.data.Result, 'curl 命令已复制，可粘贴到终端执行');
    }

    $('btnSave').onclick = saveFile;
    $('btnFormat').onclick = formatJSON;
    $('btnAdd').onclick = addFile;
    $('btnDelete').onclick = deleteFile;
    $('btnPreview').onclick = previewResponse;
    $('btnCopyCurl').onclick = copyCurl;
    $('btnReload').onclick = reloadConfig;
    $('btnConfig').onclick = openConfig;
    $('btnToken').onclick = openToken;
    $('btnCalls').onclick = showCalls;
    $('configSave').onclick = saveConfig;
    $('configFormat').onclick = formatConfig;
    $('configClose').onclick = () => hideModal('configModal');
    $('modalClose').onclick = () => hideModal('modalMask');
    $('configModal').onclick = (e) => { if (e.target === $('configModal')) hideModal('configModal'); };
    $('modalMask').onclick = (e) => { if (e.target === $('modalMask')) hideModal('modalMask'); };
    $('editor').oninput = () => { state.dirty = true; };
    $('apiSearch').oninput = () => { state.keyword = $('apiSearch').value; renderApiList(); };
    $('fileSearch').oninput = () => { state.fileKeyword = $('fileSearch').value; renderFiles(); };
    $('sourceSelect').onchange = async () => {
      state.source = $('sourceSelect').value;
      state.currentApi = null; state.currentFile = null;
      $('currentTitle').textContent = '请选择接口';
      $('editor').value = ''; $('editorInfo').innerHTML = '';
      $('btnPreview').disabled = true; $('btnCopyCurl').disabled = true;
      hideCalls();
      await loadApis();
    };
    $('callRefresh').onclick = loadCalls;
    $('callClear').onclick = clearCalls;
    $('callBack').onclick = hideCalls;
    $('callSource').onchange = loadCalls;
    $('callStatus').onchange = loadCalls;
    $('callQuery').oninput = debounce(loadCalls, 300);

    window.onbeforeunload = () => state.dirty ? '当前文件未保存，确定要离开吗？' : undefined;

    function debounce(fn, ms) {
      let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
    }
    function showCalls() {
      $('workspace').style.display = 'none';
      $('callsPanel').style.display = 'flex';
      loadCalls();
    }
    function hideCalls() {
      $('callsPanel').style.display = 'none';
      $('workspace').style.display = 'flex';
    }
    async function loadCalls() {
      const src = $('callSource').value;
      const st = $('callStatus').value;
      const q = $('callQuery').value;
      const u = '/admin/calls?limit=500' + (src ? '&source=' + encodeURIComponent(src) : '') +
        (st ? '&status=' + encodeURIComponent(st) : '') + (q ? '&q=' + encodeURIComponent(q) : '');
      const r = await fetchJSON(u);
      if (!r.ok) { toast('加载调用记录失败', 'error'); return; }
      const calls = (r.data.Result || {}).calls || [];
      $('callMeta').textContent = '共 ' + calls.length + ' 条（内存保存，重启清空）';
      const body = $('callsBody');
      if (!calls.length) { body.innerHTML = '<tr><td colspan="11" style="padding:20px;text-align:center;color:var(--text-muted);">暂无调用记录</td></tr>'; return; }
      const bizColor = (s) => ({ '200': '#67c23a', '201': '#909399', '404': '#e6a23c', '405': '#e6a23c' }.hasOwnProperty(s) ? ({ '200': '#67c23a', '201': '#909399', '404': '#e6a23c', '405': '#e6a23c' }[s]) : '#f56c6c');
      body.innerHTML = calls.map(c => {
        const biz = String(c.bizStatus);
        return `<tr style="border-bottom:1px solid #f0f0f0;">
          <td style="padding:6px;">${c.time}</td>
          <td style="padding:6px;">${escapeHtml(c.source)}</td>
          <td style="padding:6px;">${escapeHtml(c.method)}</td>
          <td style="padding:6px;max-width:340px;word-break:break-all;">${escapeHtml(c.path)}<br><span style="color:var(--text-muted);">${escapeHtml(c.apiCode || '')}</span></td>
          <td style="padding:6px;text-align:center;">${c.httpStatus}</td>
          <td style="padding:6px;text-align:center;color:${bizColor(biz)};font-weight:bold;">${biz}</td>
          <td style="padding:6px;text-align:center;color:${c.authOk ? '#67c23a' : '#f56c6c'};">${c.authOk ? '✓' : '✗'}</td>
          <td style="padding:6px;">${escapeHtml(c.matchedValue || '')}</td>
          <td style="padding:6px;text-align:center;">${c.responseBody ? `<button class="btn" style="padding:2px 8px;font-size:11px;" onclick="showResponseBody(this.dataset.body)" data-body="${escapeHtml(c.responseBody)}">查看</button>` : '-'}</td>
          <td style="padding:6px;text-align:right;">${c.costMs}ms</td>
          <td style="padding:6px;">${escapeHtml(c.client)}</td>
        </tr>`;
      }).join('');
    }
    async function clearCalls() {
      if (!confirm('确定清空内存中的调用记录吗？')) return;
      const r = await fetchJSON('/admin/calls/clear', { method: 'POST' });
      if (!r.ok) { toast('清空失败', 'error'); return; }
      toast('调用记录已清空');
      loadCalls();
    }

    function showResponseBody(text) {
      $('modalTitle').textContent = '出参报文';
      let pretty = '';
      try {
        const obj = JSON.parse(text);
        pretty = JSON.stringify(obj, null, 2);
      } catch (e) {
        pretty = text;
      }
      $('modalBody').innerHTML = '<pre style="margin:0;white-space:pre-wrap;word-break:break-all;font-family:Menlo,Consolas,monospace;font-size:12px;line-height:1.5;background:#f5f7fa;padding:12px;border-radius:var(--radius);max-height:70vh;overflow:auto;">' + escapeHtml(pretty) + '</pre>';
      showModal('modalMask');
    }

    (async () => {
      await loadSources();
      await loadApis();
    })();

    // 运行信息：启动时间 + 运行时长（纯前端定时刷新，不触发服务端请求/日志）
    (function () {
      const start = (__SERVER_STARTED_AT__ || 0) * 1000;
      const pad = n => String(n).padStart(2, '0');
      const elStart = $('startTime');
      const elUp = $('uptime');
      if (start) {
        const d = new Date(start);
        elStart.textContent = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) +
          ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
      } else {
        elStart.textContent = '未知';
      }
      function fmt(sec) {
        sec = Math.max(0, Math.floor(sec));
        const days = Math.floor(sec / 86400); sec -= days * 86400;
        const h = Math.floor(sec / 3600); sec -= h * 3600;
        const m = Math.floor(sec / 60); const s = sec - m * 60;
        return (days > 0 ? days + '天 ' : '') + pad(h) + ':' + pad(m) + ':' + pad(s);
      }
      function tick() {
        if (!start) { elUp.textContent = '未知'; return; }
        elUp.textContent = fmt((Date.now() - start) / 1000);
      }
      tick();
      setInterval(tick, 1000);
    })();

    // 运行信息徽章：悬浮由 CSS 处理，点击可固定显示（兼容触屏）
    (function () {
      const badge = $('serverInfoBadge');
      if (!badge) return;
      badge.addEventListener('click', function (e) { e.stopPropagation(); badge.classList.toggle('show'); });
      document.addEventListener('click', function () { badge.classList.remove('show'); });
    })();
  </script>
</body>
</html>
'''


def _safe_name(name):
    """校验文件名：必须以 .json 结尾，禁止隐藏文件/路径穿越，允许常见中英文与特殊符号。"""
    if not name or not isinstance(name, str):
        return None
    name = name.strip()
    if name.startswith("."):          # 禁止隐藏文件 / AppleDouble（如 ._xxx）
        return None
    if ".." in name or "/" in name or "\\" in name:
        return None
    if not name.endswith(".json"):
        return None
    if not _SAFE_NAME_RE.match(name):
        return None
    return name


class AdminUIHandler(object):
    """管理后台请求处理器（不含 HTTP 传输层）。"""

    def __init__(self, base_dir, registry_manager, config=None, engine=None,
                 authenticator=None, started_at=None):
        self.base_dir = base_dir
        self.registry_manager = registry_manager
        self.config = config or getattr(registry_manager, "config", None) or {}
        self.engine = engine
        self.authenticator = authenticator
        self.started_at = started_at
        self.responses_dir = self._resolve_responses_dir()

    def _resolve_responses_dir(self):
        """从配置中解析响应报文根目录（默认源兜底用）。"""
        mock_conf = (self.config or {}).get("mock") or {}
        path = mock_conf.get("responsesDir", "responses")
        return path if os.path.isabs(path) else os.path.join(self.base_dir, path)

    def _resolve_source(self, source):
        registry = self.registry_manager.registry
        if not source:
            return registry.sources[0] if registry.sources else None
        return registry.find_source(source)

    def _find_api(self, source, api_code):
        src = self._resolve_source(source)
        if src is None:
            return None
        for api in src.apis:
            if api.api_code == api_code:
                return api
        return None

    def _api_dir(self, source, api_code):
        src = self._resolve_source(source)
        if src is None:
            return os.path.join(self.responses_dir, api_code)
        return os.path.join(src.response_store.dir, api_code)

    def _file_path(self, source, api_code, name):
        return os.path.join(self._api_dir(source, api_code), name)

    def _error(self, message, status="400"):
        return {"Status": status, "Message": message, "Result": None}

    def _ok(self, result=None, message="ok"):
        return {"Status": "200", "Message": message, "Result": result}

    # ------------------------------------------------------------- API 方法
    def list_sources(self):
        sources = []
        for s in self.registry_manager.registry.sources:
            sources.append({
                "code": s.code,
                "name": s.name,
                "basePath": s.base_path,
                "envelope": s.envelope,
                "authType": s.signer.auth_type,
                "apiCount": len(s.apis),
            })
        return self._ok(sources)

    def list_apis(self, source=None):
        apis = []
        for api in self.registry_manager.registry.apis:
            if source and (api.source.code if api.source else "") != source:
                continue
            apis.append({
                "apiCode": api.api_code,
                "name": api.name,
                "path": api.path,
                "match": api.match,
                "matchJsonPath": api.match_json_path,
                "paging": api.paging_enabled,
                "listKey": api.list_key,
                "envelope": api.envelope,
                "orderPrefix": api.order_prefix,
            })
        return self._ok(apis)

    def list_files(self, source, api_code):
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        api_dir = self._api_dir(source, api_code)
        files = []
        if os.path.isdir(api_dir):
            for name in sorted(os.listdir(api_dir)):
                if not name.endswith(".json"):
                    continue
                files.append({
                    "name": name,
                    "isDefault": name == "_default.json",
                    "size": os.path.getsize(os.path.join(api_dir, name)),
                    "mtime": os.path.getmtime(os.path.join(api_dir, name)),
                })
        return self._ok(files)

    def read_file(self, source, api_code, name):
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        safe_name = _safe_name(name)
        if safe_name is None:
            return self._error("非法文件名: %s" % name)
        path = self._file_path(source, api_code, safe_name)
        if not os.path.isfile(path):
            return self._error("文件不存在: %s" % safe_name, "404")
        try:
            with open(path, "r", encoding="utf-8") as fp:
                content = fp.read()
            # 校验是否为合法 JSON
            json.loads(content)
            return self._ok(content)
        except ValueError as exc:
            return self._error("文件内容不是合法 JSON: %s" % exc)
        except Exception as exc:
            logger.exception("读取文件失败: %s", path)
            return self._error("读取文件失败: %s" % exc, "500")

    def save_file(self, source, api_code, name, content_text):
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        safe_name = _safe_name(name)
        if safe_name is None:
            return self._error("非法文件名: %s（须以 .json 结尾，且不含 .. / \\ 等特殊字符）" % name)
        try:
            parsed = json.loads(content_text)
        except ValueError as exc:
            return self._error("内容不是合法 JSON: %s" % exc)

        api_dir = self._api_dir(source, api_code)
        if not os.path.isdir(api_dir):
            os.makedirs(api_dir, exist_ok=True)

        path = self._file_path(source, api_code, safe_name)
        try:
            # 简单备份：旧文件改名 .bak
            if os.path.isfile(path):
                backup_path = path + ".bak"
                try:
                    with open(path, "r", encoding="utf-8") as src:
                        old = src.read()
                    with open(backup_path, "w", encoding="utf-8") as dst:
                        dst.write(old)
                except Exception:
                    pass
            # 原子写入：先写临时文件再重命名
            tmp_path = path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as fp:
                json.dump(parsed, fp, ensure_ascii=False, indent=2)
                fp.write("\n")
            os.replace(tmp_path, path)
            return self._ok({"name": safe_name, "path": path}, "保存成功")
        except Exception as exc:
            logger.exception("保存文件失败: %s", path)
            return self._error("保存文件失败: %s" % exc, "500")

    def delete_file(self, source, api_code, name):
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        safe_name = _safe_name(name)
        if safe_name is None:
            return self._error("非法文件名: %s" % name)
        if safe_name == "_default.json":
            return self._error("不允许删除默认报文 _default.json")
        path = self._file_path(source, api_code, safe_name)
        if not os.path.isfile(path):
            return self._error("文件不存在: %s" % safe_name, "404")
        try:
            os.remove(path)
            return self._ok({"name": safe_name}, "删除成功")
        except Exception as exc:
            logger.exception("删除文件失败: %s", path)
            return self._error("删除文件失败: %s" % exc, "500")

    def rename_file(self, source, api_code, old_name, new_name):
        """重命名报文文件。_default.json 不允许改名，目标名不可与已有文件重复。"""
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        safe_old = _safe_name(old_name)
        safe_new = _safe_name(new_name)
        if safe_old is None:
            return self._error("非法源文件名: %s" % old_name)
        if safe_new is None:
            return self._error("非法目标文件名: %s（须以 .json 结尾，且不含 .. / \\ 等特殊字符）" % new_name)
        if safe_old == "_default.json":
            return self._error("不允许重命名默认报文 _default.json")
        if safe_new == "_default.json":
            return self._error("不能改名为保留名 _default.json")
        if safe_old == safe_new:
            return self._ok({"name": safe_new}, "文件名未变化")

        src_path = self._file_path(source, api_code, safe_old)
        dst_path = self._file_path(source, api_code, safe_new)
        if not os.path.isfile(src_path):
            return self._error("文件不存在: %s" % safe_old, "404")
        if os.path.exists(dst_path):
            return self._error("目标文件已存在: %s" % safe_new)
        try:
            os.rename(src_path, dst_path)
            # 同步清理旧文件的 .bak，避免残留误导
            old_bak = src_path + ".bak"
            if os.path.isfile(old_bak):
                try:
                    os.remove(old_bak)
                except Exception:
                    pass
            return self._ok({"name": safe_new, "oldName": safe_old}, "已重命名为 %s" % safe_new)
        except Exception as exc:
            logger.exception("重命名文件失败: %s -> %s", src_path, dst_path)
            return self._error("重命名失败: %s" % exc, "500")

    def clone_file(self, source, api_code, from_name, to_name):
        """复制报文文件为一个新文件（源文件可以是 _default.json）。"""
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        safe_from = _safe_name(from_name)
        safe_to = _safe_name(to_name)
        if safe_from is None:
            return self._error("非法源文件名: %s" % from_name)
        if safe_to is None:
            return self._error("非法目标文件名: %s（须以 .json 结尾，且不含 .. / \\ 等特殊字符）" % to_name)
        if safe_to == "_default.json":
            return self._error("不能复制为保留名 _default.json")

        src_path = self._file_path(source, api_code, safe_from)
        dst_path = self._file_path(source, api_code, safe_to)
        if not os.path.isfile(src_path):
            return self._error("源文件不存在: %s" % safe_from, "404")
        if os.path.exists(dst_path):
            return self._error("目标文件已存在: %s" % safe_to)
        try:
            with open(src_path, "r", encoding="utf-8") as fp:
                content = fp.read()
            tmp_path = dst_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as fp:
                fp.write(content)
            os.replace(tmp_path, dst_path)
            return self._ok({"name": safe_to, "fromName": safe_from}, "已复制为 %s" % safe_to)
        except Exception as exc:
            logger.exception("复制文件失败: %s -> %s", src_path, dst_path)
            return self._error("复制失败: %s" % exc, "500")

    def preview(self, source, api_code, name, request_params):
        """预览当前文件经引擎组装后的最终响应报文（无需签名）。"""
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        safe_name = _safe_name(name)
        if safe_name is None:
            return self._error("非法文件名: %s" % name)
        path = self._file_path(source, api_code, safe_name)
        if not os.path.isfile(path):
            return self._error("文件不存在: %s" % safe_name, "404")

        try:
            with open(path, "r", encoding="utf-8") as fp:
                content = json.load(fp)
        except Exception as exc:
            return self._error("读取文件失败: %s" % exc, "500")

        if self.engine is None:
            return self._error("引擎未初始化，无法预览", "500")

        # 构造一份请求参数：让文件名（不含扩展名）作为 match 参数命中当前文件
        params = dict(request_params or {})
        params[api.match] = safe_name[:-5]  # 去掉 .json
        outcome = self.engine._file_to_outcome(content)
        _http, payload, _delay = self.engine._build_from_outcome(api, outcome, params)
        return self._ok(payload, "预览成功")

    # --------------------------------------------------- 配置与联调工具
    def _source_config_path(self, source):
        src = self._resolve_source(source)
        if src is None:
            return None
        return src.config_file or None

    def get_config(self, source):
        """读取 config/sources/<code>.json 全文，供后台编辑。"""
        path = self._source_config_path(source)
        if not path or not os.path.isfile(path):
            return self._error("未找到数据源配置文件: %s" % (source or "(默认)"))
        try:
            with open(path, "r", encoding="utf-8") as fp:
                text = fp.read()
            data = json.loads(text)
            return self._ok(data, "读取成功")
        except Exception as exc:
            logger.exception("读取数据源配置失败: %s", path)
            return self._error("读取失败: %s" % exc, "500")

    def save_config(self, source, content_text):
        """校验并写入 config/sources/<code>.json，随后立即热重载注册表。"""
        try:
            data = json.loads(content_text)
        except ValueError as exc:
            return self._error("内容不是合法 JSON: %s" % exc)
        if not isinstance(data, dict):
            return self._error("数据源配置顶层必须是对象（键值对）")
        if not data.get("code") or not data.get("apis"):
            return self._error("数据源配置缺少 code 或 apis 字段")
        for code, raw in (data.get("apis") or {}).items():
            if code.startswith("_"):  # 跳过 _comment 等元信息
                continue
            if not isinstance(raw, dict) or not raw.get("path"):
                return self._error("接口 %s 缺少 path 字段" % code)

        path = self._source_config_path(source)
        if not path:
            return self._error("未找到数据源配置文件: %s" % (source or "(默认)"))
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fp:
                json.dump(data, fp, ensure_ascii=False, indent=2)
                fp.write("\n")
            os.replace(tmp, path)
            # 立即热重载（后台 watch 线程 2s 内也会再触发一次，无害）
            registry = self.registry_manager.reload()
            return self._ok({"apiCount": len(registry.apis)},
                            "保存成功，配置已热重载（%d 个接口）" % len(registry.apis))
        except Exception as exc:
            logger.exception("保存数据源配置失败: %s", path)
            return self._error("保存失败: %s" % exc, "500")

    def gen_curl(self, source, api_code, name):
        """生成可直接在命令行执行的 curl 联调请求（含动态鉴权头）。"""
        api = self._find_api(source, api_code)
        if api is None:
            return self._error("接口 %s 不存在" % api_code, "404")
        safe_name = _safe_name(name)
        if safe_name is None:
            return self._error("非法文件名: %s" % name)
        src = self._resolve_source(source)
        if src is None:
            return self._error("数据源 %s 不存在" % source)
        creds = src.auth_conf.get("credentials") or []
        timespan = str(int(time.time()))

        server = self.config.get("server") or {}
        scheme = "https" if server.get("https", True) else "http"
        host = server.get("host", "127.0.0.1")
        if host in ("0.0.0.0", "::"):
            host = "127.0.0.1"
        port = int(server.get("port", 8443))
        ctx = server.get("contextPath") or ""
        if ctx and not ctx.startswith("/"):
            ctx = "/" + ctx
        base = "%s://%s:%s%s%s" % (scheme, host, port, ctx, api.path)

        use_post = bool(api.methods) and "POST" in api.methods and "GET" not in api.methods
        match_value = safe_name[:-5]  # 文件名去掉 .json 作为命中关键词
        params = [[api.match, match_value]]
        if api.paging_enabled:
            pg_size = api.max_page_size if not api.accept_page_size else api.default_page_size
            params.append(["pageIndex", "1"])
            params.append(["pageSize", str(pg_size)])

        # 由数据源签名策略决定鉴权头/参数
        qp, hd = src.signer.curl_auth(timespan, creds)
        for k, v in qp.items():
            params = [[k, v]] + params

        lines = ["curl -k"]
        lines.append("  -X POST '%s'" % base if use_post else "  '%s'" % base)
        for k, v in params:
            if use_post:
                lines.append("  --data-urlencode '%s=%s'" % (k, v))
            else:
                lines.append("  --get --data-urlencode '%s=%s'" % (k, v))
        for k, v in hd.items():
            lines.append("  -H '%s: %s'" % (k, v))
        curl = " \\\n".join(lines)
        return self._ok(curl, "生成成功")

    def index_html(self):
        ts = int(self.started_at) if self.started_at else 0
        return INDEX_HTML.replace("__SERVER_STARTED_AT__", str(ts))
