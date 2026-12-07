# -*- coding: utf-8 -*-
"""
Web 管理后台：对 responses/<api>/<场景>.json 进行可视化 CRUD。

- 前端：原生 HTML/JS，无外部依赖
- 后端：标准库 JSON/文件操作
- 路径安全：仅允许操作已注册接口目录下的 *.json 文件
"""

from __future__ import unicode_literals

import io
import json
import os
import re
import shutil
import time
import uuid
import zipfile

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
    .ctx-menu.wide { min-width: 300px; }
    .ctx-menu div .dl-sub {
      margin-left: auto; font-size: 11px; color: var(--text-muted);
      max-width: 175px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }
    .ctx-menu div.disabled .dl-sub { color: var(--text-muted); }
    .ctx-menu .dl-tip {
      font-size: 11px; color: var(--text-muted); padding: 5px 14px 7px;
      border-top: 1px solid var(--border); margin-top: 4px; cursor: default;
    }
    .ctx-menu .dl-tip:hover { background: transparent; }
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

    .batch-card { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px; margin-bottom: 12px; }
    .batch-card-title { font-size: 13px; font-weight: bold; margin-bottom: 10px; }
    .scope-tabs { display: flex; gap: 6px; flex-wrap: wrap; }
    .scope-tabs button {
      padding: 5px 12px; font-size: 12px; border: 1px solid var(--border); background: var(--panel);
      border-radius: var(--radius); cursor: pointer; color: var(--text); font-family: inherit;
    }
    .scope-tabs button.on { border-color: var(--primary); color: var(--primary); background: #ecf5ff; }
    .dropzone {
      flex: 1; min-width: 250px; border: 1.5px dashed var(--border); border-radius: var(--radius);
      padding: 14px; text-align: center; transition: border-color .15s, background .15s;
    }
    .dropzone.over { border-color: var(--primary); background: #ecf5ff; }
    .radio-row { display: flex; align-items: center; gap: 6px; font-size: 13px; margin-bottom: 4px; cursor: pointer; }
    .radio-row input { width: auto; }
    .batch-rows { max-height: 320px; overflow: auto; border: 1px solid var(--border); border-radius: var(--radius); background: #fff; }
    .batch-row { display: flex; align-items: center; gap: 10px; padding: 6px 10px; font-size: 12px; border-bottom: 1px solid #f0f2f5; }
    .batch-row:last-child { border-bottom: none; }
    .batch-row .bn { font-family: monospace; font-size: 11.5px; max-width: 40%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .batch-row .bp { font-family: monospace; font-size: 11px; color: var(--text-muted); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .batch-row .bs { font-size: 11px; color: var(--text-muted); white-space: nowrap; }
    .b-badge { font-size: 11px; padding: 1px 7px; border-radius: 9px; white-space: nowrap; }
    .b-badge.new { background: #e8f5e9; color: #1b7f3b; }
    .b-badge.overwrite { background: #fff4e5; color: #a05a00; }
    .b-badge.same { background: #f0f2f5; color: #666; }
    .b-badge.skip { background: #fdecea; color: #b3261e; }
    .b-badge.warn { background: #fffbe6; color: #8a6d00; }
    .batch-log {
      font-family: monospace; font-size: 12.5px; line-height: 1.75; white-space: pre-wrap;
      background: #1f2430; color: #dfe6f3; padding: 12px 14px; border-radius: var(--radius);
      min-height: 64px; max-height: 300px; overflow: auto;
    }
    .batch-banner {
      display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
      padding: 12px 14px; border-radius: var(--radius); margin-bottom: 12px; font-size: 13px;
    }
    .batch-banner.ok { background: #f0f9eb; border: 1px solid #c2e7b0; color: #3f6b28; }
    .batch-banner.warn { background: #fdf6ec; border: 1px solid #f5dab1; color: #96601a; }
    .batch-banner.err { background: #fef0f0; border: 1px solid #fbc4c4; color: #b23c3c; }
    .batch-banner .bb-title { font-size: 15px; font-weight: bold; }
    .batch-banner .bb-stat { font-size: 13px; }
    .batch-banner .bb-backup {
      font-family: monospace; font-size: 12.5px; background: rgba(255,255,255,.8);
      padding: 3px 8px; border-radius: 4px; border: 1px solid rgba(0,0,0,.08);
    }
    .batch-banner .bb-sub { font-size: 11.5px; opacity: .85; width: 100%; }
    .pick-info { font-size: 11.5px; margin-top: 10px; line-height: 1.75; text-align: left; }
    .pick-info .pi-path {
      font-family: monospace; background: #f5f7fa; padding: 2px 6px;
      border-radius: 4px; word-break: break-all; border: 1px solid var(--border);
    }
    .pick-info .pi-ok { color: #3f6b28; font-weight: bold; }
    .dropzone.has-files { border-color: #7ec050; border-style: solid; background: #f7fdf2; }
    .stat-grid { display: grid; grid-template-columns: 104px 1fr; gap: 9px 12px; font-size: 12.5px; align-items: start; }
    .stat-grid .sk { color: var(--text-muted); }
    .stat-grid .sv { word-break: break-all; line-height: 1.6; }
    .stat-grid .sv code { background: #f5f7fa; padding: 2px 6px; border-radius: 4px; font-size: 12px; }
    .badge-num {
      display: inline-block; min-width: 16px; padding: 0 5px; margin-left: 5px;
      background: var(--primary); color: #fff; border-radius: 9px;
      font-size: 10.5px; line-height: 16px; text-align: center; vertical-align: 1px;
    }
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
        <button class="btn" id="btnBatch" title="从本地文件夹批量上传/覆盖报文">⬆ 批量导入</button>
        <button class="btn" id="btnPack" title="打包下载报文：当前接口 / 当前数据源 / 全部数据源">⬇ 打包下载 ▾</button>
        <button class="btn btn-success" id="btnReload" title="重新加载配置">🔄 重载</button>
      </div>
      <div class="workspace" id="workspace">
        <div class="file-panel">
          <h4 style="display:flex; align-items:center; gap:8px;">报文文件<span style="flex:1;"></span><button class="btn" id="btnPackApi" disabled style="padding:3px 8px; font-size:11px; font-weight:normal;" title="把当前接口的全部报文打包为 zip 下载">⬇ 打包下载本接口</button></h4>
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
              <button class="btn" id="btnStat" disabled title="查看当前报文的文件属性（大小 / 时间 / 数据结构）">ℹ️ 属性</button>
              <button class="btn" id="btnDownload" disabled title="下载当前报文文件">⬇ 下载</button>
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
          <input id="callQuery" type="search" placeholder="关键字：路径/接口/命中值/报文文件/客户端IP" style="padding:6px 10px;font-size:13px;border:1px solid var(--border);border-radius:var(--radius);min-width:240px;outline:none;">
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
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">命中文件</th>
                <th style="padding:8px; text-align:center; border-bottom:1px solid var(--border);">出参报文</th>
                <th style="padding:8px; text-align:right; border-bottom:1px solid var(--border);">耗时</th>
                <th style="padding:8px; text-align:left; border-bottom:1px solid var(--border);">客户端</th>
              </tr>
            </thead>
            <tbody id="callsBody"></tbody>
          </table>
        </div>
      </div>
      <div class="workspace" id="batchPanel" style="display:none; flex-direction:column; padding:16px; overflow:auto;">
        <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:12px;">
          <strong style="font-size:15px;">⬆ 报文批量导入</strong>
          <span style="font-size:12px; color:var(--text-muted);">本地文件夹 → 服务器 responses 目录（先预演，确认后再执行）</span>
          <span style="flex:1;"></span>
          <button class="btn" id="batchBackupsTop" title="查看历史导入备份，可回滚任意一次">🕘 历史备份<span class="badge-num" id="batchBackupBadge" style="display:none;">0</span></button>
          <button class="btn" id="batchRollbackTop" title="回滚最近一次导入">↩ 回滚上次导入</button>
          <button class="btn" id="batchBack">← 返回报文管理</button>
        </div>

        <div class="batch-card">
          <div class="batch-card-title">1. 选择导入范围</div>
          <div class="scope-tabs" id="batchScopeTabs">
            <button type="button" data-scope="all">全部数据源</button>
            <button type="button" data-scope="source">指定数据源</button>
            <button type="button" data-scope="api">指定接口</button>
          </div>
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-top:10px;">
            <select id="batchSource" style="padding:6px 10px; font-size:13px; border:1px solid var(--border); border-radius:var(--radius);"></select>
            <select id="batchApi" style="padding:6px 10px; font-size:13px; border:1px solid var(--border); border-radius:var(--radius);"></select>
            <span style="font-size:12px; color:var(--text-muted);">映射到</span>
            <code id="batchTarget" style="font-size:12px; background:#f5f7fa; padding:4px 8px; border-radius:var(--radius);">responses/</code>
          </div>
          <div id="batchScopeHint" style="font-size:11px; color:var(--text-muted); margin-top:8px;"></div>
        </div>

        <div class="batch-card">
          <div class="batch-card-title">2. 选择本地文件夹</div>
          <div style="display:flex; gap:12px; flex-wrap:wrap;">
            <div class="dropzone" id="batchDrop">
              <div style="font-size:13px;">把文件夹拖到这里</div>
              <div style="font-size:11px; color:var(--text-muted); margin:6px 0;">或</div>
              <div style="display:flex; gap:8px; justify-content:center;">
                <button class="btn btn-outline" id="batchPickDir">选择文件夹</button>
                <button class="btn" id="batchPickFiles">选择文件</button>
              </div>
              <div style="font-size:11px; color:var(--text-muted); margin-top:8px;">自动跳过 ._* / .DS_Store / 非 .json</div>
              <div class="pick-info" id="batchPicked"><span style="color:var(--text-muted);">尚未选择文件</span></div>
            </div>
            <div style="flex:1; min-width:250px;">
              <div class="batch-card-title" style="margin-bottom:8px;">覆盖策略</div>
              <label class="radio-row"><input type="radio" name="batchPolicy" value="overwrite" checked>覆盖已存在（内容相同则跳过）</label>
              <label class="radio-row"><input type="radio" name="batchPolicy" value="addonly">仅新增（已存在的跳过）</label>
              <label class="radio-row"><input type="radio" name="batchPolicy" value="mirror">镜像同步（删除本地没有的）<span style="color:var(--danger); font-size:11px;">危险</span></label>
              <div style="font-size:11px; color:var(--text-muted); margin-top:6px;">_default.json 永不删除</div>
              <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-top:12px;">
                <button class="btn btn-primary" id="batchPlan" disabled>🔍 开始预演</button>
                <button class="btn" id="batchClear" disabled title="清空已选文件，重新选择">✕ 清空选择</button>
              </div>
            </div>
          </div>
        </div>

        <div class="batch-card" id="batchResultCard" style="display:none;">
          <div id="batchBanner" class="batch-banner ok" style="display:none;"></div>
          <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:10px;">
            <div class="batch-card-title" style="margin:0;">3. 预演结果</div>
            <span id="batchSummary" style="font-size:12px; color:var(--text-muted);"></span>
            <span style="flex:1;"></span>
            <label style="font-size:12px; display:flex; align-items:center; gap:4px; color:var(--text-muted);">
              <input type="checkbox" id="batchOnlyChange" style="width:auto;">只看有变化的
            </label>
          </div>
          <div class="batch-rows" id="batchRows"></div>
          <div id="batchIssues" style="font-size:11.5px; color:var(--text-muted); margin-top:8px;"></div>
          <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-top:12px; padding-top:12px; border-top:1px solid var(--border);">
            <span style="font-size:11.5px; color:var(--text-muted);">历史备份与回滚在右上角，随时可用</span>
            <span style="flex:1;"></span>
            <button class="btn" id="batchReplan">重新预演</button>
            <button class="btn btn-danger" id="batchApply">执行导入</button>
          </div>
        </div>

        <div id="batchLog" class="batch-log" style="display:none;"></div>
      </div>
      <input type="file" id="batchPickerDir" webkitdirectory directory multiple style="display:none;">
      <input type="file" id="batchPickerFiles" multiple style="display:none;">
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
      $('btnPackApi').disabled = !state.currentFiles.length;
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
        <div data-act="stat">ℹ️ 查看属性</div>
        <div data-act="download">⬇ 下载此文件</div>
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
          else if (act === 'stat') showStatDialog(name);
          else if (act === 'download') downloadFile(name);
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
        $('btnStat').disabled = true;
        $('btnDownload').disabled = true;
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
      $('btnStat').disabled = false;
      $('btnDownload').disabled = false;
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
    $('btnStat').onclick = () => { if (state.currentFile) showStatDialog(state.currentFile); };
    $('btnDownload').onclick = () => { if (state.currentFile) downloadFile(state.currentFile); };
    $('btnPackApi').onclick = () => downloadZip('api');
    $('btnPack').onclick = (e) => showPackMenu(e, $('btnPack'));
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
      $('btnStat').disabled = true; $('btnDownload').disabled = true;
      $('btnPackApi').disabled = true;
      hideCalls();
      hideBatch();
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
      if (!calls.length) { body.innerHTML = '<tr><td colspan="12" style="padding:20px;text-align:center;color:var(--text-muted);">暂无调用记录</td></tr>'; return; }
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
          <td style="padding:6px;max-width:240px;word-break:break-all;">${(() => {
            const f = c.matchedFile || '';
            if (!f) return '<span style="color:var(--text-muted);">-</span>';
            const isDefault = f === '_default.json';
            return `<span title="命中报文文件：${escapeHtml(f)}" style="font-family:Menlo,Consolas,monospace;font-size:11px;color:${isDefault ? '#e6a23c' : 'var(--text)'};">${escapeHtml(f)}</span>` +
              (isDefault ? ' <span style="display:inline-block;padding:0 4px;border-radius:3px;background:#fdf6ec;color:#e6a23c;font-size:10px;">兜底</span>' : '');
          })()}</td>
          <td style="padding:6px;text-align:center;">${c.responseBody ? `<button class="btn" style="padding:2px 8px;font-size:11px;" onclick="showResponseBody(this.dataset.body, this.dataset.file)" data-body="${escapeHtml(c.responseBody)}" data-file="${escapeHtml(c.matchedFile || '')}">查看</button>` : '-'}</td>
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

    function showResponseBody(text, fileName) {
      $('modalTitle').textContent = fileName ? '出参报文 · ' + fileName : '出参报文';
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

    // ------------------------------------------------------ 文件属性 & 下载
    function fmtTime(sec) {
      if (!sec) return '—';
      const d = new Date(sec * 1000);
      const p = (n) => String(n).padStart(2, '0');
      return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
        + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
    }

    async function showStatDialog(name) {
      if (!state.currentApi || !name) return;
      setStatus('正在读取文件属性…');
      const r = await fetchJSON('/admin/api/stat?source=' + encodeURIComponent(state.source)
        + '&api=' + encodeURIComponent(state.currentApi) + '&name=' + encodeURIComponent(name));
      if (!r.ok) {
        toast((r.data && r.data.Message) || '读取属性失败', 'error');
        setStatus('就绪');
        return;
      }
      const d = r.data.Result || {};
      const row = (k, v) => `<div class="sk">${k}</div><div class="sv">${v}</div>`;
      const bornLabel = d.birthtimeReal ? '创建时间' : '创建/变更时间';
      const bornNote = d.birthtimeReal ? ''
        : ' <span style="color:var(--text-muted);">（本平台无独立创建时间，此处为 inode 变更时间）</span>';
      const recNote = (d.records === null || d.records === undefined) ? '' : `（${d.records} 个顶层键/条）`;
      $('modalTitle').textContent = 'ℹ️ 报文文件属性';
      $('modalBody').innerHTML = '<div class="stat-grid">'
        + row('文件名', '<b>' + escapeHtml(d.name || '') + '</b>')
        + row('所在接口', `<code>${escapeHtml(d.apiCode || '')}</code> ${escapeHtml(d.apiName || '')}`)
        + row('完整路径', `<code>${escapeHtml(d.relPath || '')}</code>`)
        + row('大小', `<b>${escapeHtml(d.sizeText || '—')}</b>（${d.size || 0} 字节）`)
        + row('修改时间', fmtTime(d.mtime))
        + row(bornLabel, fmtTime(d.btime) + bornNote)
        + row('JSON 状态', d.validJson
          ? '<span style="color:#3f6b28;">✅ 合法</span>'
          : '<span style="color:var(--danger);">❌ ' + escapeHtml(d.jsonError || '非法 JSON') + '</span>')
        + row('数据结构', escapeHtml(d.shape || '—') + recNote)
        + row('匹配关键词', d.isDefault
          ? '<span style="color:var(--text-muted);">兜底文件，不参与关键词匹配</span>'
          : `<code>${escapeHtml(d.keyword || '')}</code>（请求参数 ${escapeHtml(d.matchParam || '?')} 包含该值即命中，不区分大小写）`)
        + row('开放平台路径', `<code>${escapeHtml(d.path || '')}</code>`)
        + row('分页配置', d.pagingLabel
          ? escapeHtml(d.pagingLabel)
          : '<span style="color:var(--text-muted);">无（不分页）</span>')
        + '</div>'
        + '<div style="margin-top:14px; display:flex; gap:8px; flex-wrap:wrap;">'
        + '<button class="btn btn-primary" id="statDownload">⬇ 下载此文件</button>'
        + '<button class="btn" id="statCopyPath">📋 复制路径</button>'
        + '</div>';
      $('statDownload').onclick = () => downloadFile(d.name);
      $('statCopyPath').onclick = () => copyText(d.relPath || '', '已复制完整路径');
      showModal('modalMask');
      setStatus('就绪');
    }

    function saveBlob(blob, filename) {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    }

    async function readError(res) {
      try {
        const j = await res.json();
        if (j && j.Message) return j.Message;
      } catch (e) { /* 非 JSON 响应 */ }
      return 'HTTP ' + res.status;
    }

    async function downloadFile(name) {
      if (!state.currentApi || !name) { toast('请先选择一个报文文件', 'error'); return; }
      setStatus('正在下载 ' + name + ' …');
      try {
        const qs = 'scope=file&source=' + encodeURIComponent(state.source)
          + '&api=' + encodeURIComponent(state.currentApi) + '&name=' + encodeURIComponent(name);
        const res = await fetch('/admin/api/download?' + qs);
        if (!res.ok) { toast(await readError(res), 'error'); setStatus('下载失败'); return; }
        saveBlob(await res.blob(), name);
        toast('已开始下载 ' + name);
        setStatus('下载完成');
      } catch (e) {
        toast('下载异常：' + e.message, 'error');
        setStatus('下载失败');
      }
    }

    async function downloadZip(scope) {
      if (scope !== 'all' && !state.source) { toast('请先选择数据源', 'error'); return; }
      if (scope === 'api' && !state.currentApi) { toast('请先选择接口', 'error'); return; }
      const label = scope === 'api' ? (state.source + '/' + state.currentApi)
        : scope === 'source' ? state.source : '全部数据源';
      setStatus('正在打包 ' + label + ' …');
      try {
        const qs = 'scope=' + encodeURIComponent(scope)
          + '&source=' + encodeURIComponent(state.source || '')
          + '&api=' + encodeURIComponent(state.currentApi || '');
        const res = await fetch('/admin/api/download?' + qs);
        if (!res.ok) { toast(await readError(res), 'error'); setStatus('打包失败'); return; }
        const cd = res.headers.get('Content-Disposition') || '';
        const m = /filename\*=UTF-8''([^;]+)/i.exec(cd);
        const filename = m ? decodeURIComponent(m[1]) : (scope + '.zip');
        const blob = await res.blob();
        saveBlob(blob, filename);
        toast('已开始下载 ' + filename + '（' + fmtSize(blob.size) + '）');
        setStatus('打包完成');
      } catch (e) {
        toast('打包异常：' + e.message, 'error');
        setStatus('打包失败');
      }
    }

    // 打包下载面板：三档粒度（当前接口 / 当前数据源 / 全部数据源）
    function packMenuItems() {
      const src = state.source || '';
      const api = state.currentApi || '';
      const nSrc = (state.sources || []).length;
      const nApi = (state.apis || []).length;
      const nFile = (state.currentFiles || []).length;
      return [
        {
          scope: 'api', enabled: !!(src && api),
          label: '⬇ 当前接口',
          sub: (src && api) ? (src + '/' + api + ' · ' + nFile + ' 个文件') : '请先选择接口'
        },
        {
          scope: 'source', enabled: !!src,
          label: '⬇ 当前数据源',
          sub: src ? (src + ' · ' + nApi + ' 个接口') : '请先选择数据源'
        },
        {
          scope: 'all', enabled: true,
          label: '⬇ 全部数据源',
          sub: nSrc ? ('responses 全量 · ' + nSrc + ' 个数据源') : 'responses 全量'
        }
      ];
    }

    function showPackMenu(e, btn) {
      closeCtxMenu();
      const menu = document.createElement('div');
      menu.className = 'ctx-menu wide';
      menu.innerHTML = packMenuItems().map(it =>
        `<div class="${it.enabled ? '' : 'disabled'}" data-scope="${it.scope}">`
        + `<span>${escapeHtml(it.label)}</span>`
        + `<span class="dl-sub">${escapeHtml(it.sub)}</span></div>`
      ).join('') + '<div class="dl-tip">包内结构：&lt;数据源&gt;/&lt;接口&gt;/&lt;文件&gt;.json</div>';
      const r = btn.getBoundingClientRect();
      menu.style.left = (r.left + window.scrollX) + 'px';
      menu.style.top = (r.bottom + window.scrollY + 4) + 'px';
      document.body.appendChild(menu);
      const mr = menu.getBoundingClientRect();
      if (mr.right > window.innerWidth - 6) {
        menu.style.left = Math.max(6, window.innerWidth - mr.width - 6 + window.scrollX) + 'px';
      }
      if (mr.bottom > window.innerHeight - 6) {
        menu.style.top = (r.top + window.scrollY - mr.height - 4) + 'px';
      }
      menu.querySelectorAll('div[data-scope]').forEach(item => {
        item.onclick = () => {
          if (item.classList.contains('disabled')) return;
          const scope = item.dataset.scope;
          closeCtxMenu();
          downloadZip(scope);
        };
      });
      e.stopPropagation();
    }

    // -------------------------------------------------------- 报文批量导入
    state.batch = { scope: 'api', files: [], plan: null, lastBackup: '', pickRoot: '' };

    function batchPolicy() {
      const el = document.querySelector('input[name="batchPolicy"]:checked');
      return el ? el.value : 'overwrite';
    }

    function batchScopeLabel() {
      const s = state.batch.scope;
      if (s === 'all') return 'ALL';
      if (s === 'source') return $('batchSource').value;
      return $('batchSource').value + '/' + $('batchApi').value;
    }

    function updateBatchTarget() {
      const s = state.batch.scope;
      const src = $('batchSource').value || '';
      const api = $('batchApi').value || '';
      let text = 'responses/';
      let hint = '本地文件夹里直接放 <数据源>/<接口>/<文件>.json 三层结构（选中 responses 目录即可）';
      if (s === 'source') {
        text = 'responses/' + src + '/';
        hint = '本地文件夹里直接放 <接口>/<文件>.json（选中 ' + src + ' 的报文目录即可）';
      } else if (s === 'api') {
        text = 'responses/' + src + '/' + api + '/';
        hint = '本地文件夹里的 .json 全部导入接口 ' + api + '，平铺即可，无需再套目录';
      }
      $('batchTarget').textContent = text;
      $('batchScopeHint').textContent = hint;
      $('batchSource').disabled = (s === 'all');
      $('batchApi').disabled = (s !== 'api');
      document.querySelectorAll('#batchScopeTabs button').forEach(b => {
        b.classList.toggle('on', b.dataset.scope === s);
      });
    }

    async function refreshBatchApis() {
      const code = $('batchSource').value;
      const r = await fetchJSON('/admin/api/apis?source=' + encodeURIComponent(code));
      const apis = (r.ok && r.data.Result) || [];
      $('batchApi').innerHTML = apis.map(a =>
        `<option value="${escapeHtml(a.apiCode)}">${escapeHtml(a.apiCode)} ${escapeHtml(a.name || '')}</option>`).join('');
      updateBatchTarget();
    }

    function showBatch() {
      $('workspace').style.display = 'none';
      $('callsPanel').style.display = 'none';
      $('batchPanel').style.display = 'flex';
      const sel = $('batchSource');
      sel.innerHTML = state.sources.map(s =>
        `<option value="${escapeHtml(s.code)}">${escapeHtml(s.name)}（${escapeHtml(s.code)}）</option>`).join('');
      sel.value = state.source || (state.sources[0] ? state.sources[0].code : '');
      refreshBatchApis();
      refreshBackupBadge();
      setStatus('批量导入：先选范围与本地文件夹，预演不影响任何文件');
    }

    function hideBatch() {
      $('batchPanel').style.display = 'none';
      $('workspace').style.display = 'flex';
    }

    async function collectEntry(entry, prefix, out) {
      if (entry.isFile) {
        const f = await new Promise((res) => entry.file(res, () => res(null)));
        if (!f) return;
        try { Object.defineProperty(f, 'webkitRelativePath', { value: prefix + entry.name }); }
        catch (err) { /* 部分浏览器不可定义，退回 f.name */ }
        out.push(f);
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        const entries = await new Promise((res) => {
          const acc = [];
          const read = () => reader.readEntries(batch => {
            if (!batch.length) { res(acc); return; }
            for (const e of batch) acc.push(e);
            read();
          }, () => res(acc));
          read();
        });
        for (const en of entries) await collectEntry(en, prefix + entry.name + '/', out);
      }
    }

    async function readBatchFileObjects(list) {
      const picked = [];
      const skipped = [];
      for (const f of list) {
        const rel = f.webkitRelativePath || f.name;
        const base = rel.split('/').pop();
        if (base.startsWith('.')) { skipped.push(rel + '（隐藏文件）'); continue; }
        if (!/\.json$/i.test(base)) { skipped.push(rel + '（非 .json）'); continue; }
        picked.push({ file: f, rel: rel, size: f.size });
      }
      const out = new Array(picked.length);
      let idx = 0;
      async function worker() {
        while (idx < picked.length) {
          const i = idx++;
          const p = picked[i];
          let text = null;
          try { text = await p.file.text(); } catch (e) { text = null; }
          if (typeof text === 'string') out[i] = { path: p.rel, size: p.size, content: text };
          else skipped.push(p.rel + '（读取失败）');
        }
      }
      const n = Math.max(1, Math.min(6, picked.length));
      await Promise.all(Array.from({ length: n }, worker));
      return { files: out.filter(Boolean), skipped: skipped };
    }

    function renderBatchPicked(skippedCount) {
      const el = $('batchPicked');
      const dz = $('batchDrop');
      const files = state.batch.files || [];
      if (!files.length) {
        el.innerHTML = '<span style="color:var(--text-muted);">尚未选择文件</span>';
        dz.classList.remove('has-files');
        $('batchPlan').disabled = true;
        $('batchClear').disabled = true;
        return;
      }
      const totalBytes = files.reduce((a, f) => a + (f.size || 0), 0);
      const roots = Array.from(new Set(files.map(f => {
        const parts = String(f.path || '').split('/');
        return parts.length > 1 ? parts[0] : '';
      }).filter(Boolean)));
      const relSample = files[0].path || '';
      const names = files.slice(0, 3).map(f => escapeHtml(String(f.path || '').split('/').pop()));
      const more = files.length > 3 ? ` 等 ${files.length} 个文件` : '';
      el.innerHTML = [
        '<div style="margin-top:4px;"><span class="pi-ok">✅ 已选中</span> ',
        roots.length === 1 ? `文件夹 <span class="pi-path">${escapeHtml(roots[0])}</span>` : '本地文件',
        ` &nbsp;·&nbsp; <b>${files.length}</b> 个 .json &nbsp;·&nbsp; 合计 ${fmtSize(totalBytes)}</div>`,
        '<div style="color:var(--text-muted);">相对路径示例：<span class="pi-path">' + escapeHtml(relSample) + '</span></div>',
        '<div style="color:var(--text-muted);">包含：' + names.join('、') + more + '</div>',
        skippedCount ? `<div style="color:#a5732a;">已自动过滤 ${skippedCount} 个（隐藏文件 / 非 .json / 读取失败）</div>` : '',
        '<div style="color:var(--text-muted); font-size:11px;">浏览器安全限制：无法获取绝对路径，此处显示相对目录名</div>',
      ].join('');
      dz.classList.add('has-files');
      $('batchPlan').disabled = false;
      $('batchClear').disabled = false;
    }

    function clearBatchPick() {
      state.batch.files = [];
      state.batch.plan = null;
      $('batchResultCard').style.display = 'none';
      $('batchLog').style.display = 'none';
      $('batchBanner').style.display = 'none';
      $('batchPickerDir').value = '';
      $('batchPickerFiles').value = '';
      renderBatchPicked(0);
      setStatus('已清空本地选择，可重新选择文件夹');
    }

    async function acceptBatchFiles(list) {
      if (!list || !list.length) { toast('没有取到文件', 'error'); return; }
      setStatus('正在读取本地文件…');
      const res = await readBatchFileObjects(Array.from(list));
      state.batch.files = res.files;
      state.batch.plan = null;
      $('batchResultCard').style.display = 'none';
      $('batchLog').style.display = 'none';
      $('batchBanner').style.display = 'none';
      renderBatchPicked(res.skipped.length);
      const total = res.files.length;
      setStatus(total ? '已读取 ' + total + ' 个文件，点「开始预演」' : '未读取到可导入文件');
      if (res.skipped.length) toast('已过滤 ' + res.skipped.length + ' 个文件（隐藏文件 / 非 .json）', 'error');
    }

    function batchPayload(extra) {
      const p = {
        scope: state.batch.scope,
        source: $('batchSource').value,
        api: $('batchApi').value,
        policy: batchPolicy(),
        files: state.batch.files
      };
      return Object.assign(p, extra || {});
    }

    function fmtSize(n) {
      if (!n) return '—';
      if (n < 1024) return n + ' B';
      return (n / 1024).toFixed(1) + ' KB';
    }

    function badgeText(action) {
      return { new: '新增', overwrite: '覆盖', same: '无变化', skip: '跳过' }[action] || action;
    }

    function batchLogLine(text) {
      const el = $('batchLog');
      el.style.display = 'block';
      el.textContent += text + '\n';
      el.scrollTop = el.scrollHeight;
    }

    function renderBatchBanner(res, message) {
      const el = $('batchBanner');
      const written = res.written || 0;
      const deleted = res.deleted || 0;
      const failed = (res.failed || []).length;
      const warns = (res.warnings || []).length;
      el.className = 'batch-banner ' + (failed ? 'err' : (warns ? 'warn' : 'ok'));
      const parts = [];
      if (written) parts.push('写入 ' + written);
      if (deleted) parts.push('删除 ' + deleted);
      if (failed) parts.push('失败 ' + failed);
      if (warns) parts.push('警告 ' + warns);
      const bits = [
        '<span class="bb-title">' + (failed ? '⚠️' : '✅') + ' ' + escapeHtml(message || '导入完成') + '</span>',
        '<span class="bb-stat">' + (parts.join(' · ') || '无变更') + '</span>',
      ];
      if (res.backupId) {
        bits.push('<span class="bb-backup" title="点击复制备份编号">备份 ' + escapeHtml(res.backupId) + '</span>');
        bits.push('<button class="btn" id="bannerRollback">↩ 回滚这次导入</button>');
      }
      bits.push('<span class="bb-sub">服务端已自动热重载，报文即刻生效'
        + (res.backupId ? '。如需撤销，点「回滚这次导入」，或随时用右上角「历史备份」找回更早的版本。' : '。')
        + '</span>');
      el.innerHTML = bits.join('');
      el.style.display = 'flex';
      const roll = $('bannerRollback');
      if (roll) {
        roll.onclick = async () => {
          state.batch.lastBackup = res.backupId || '';
          await rollbackBatch();
        };
      }
      const bk = el.querySelector('.bb-backup');
      if (bk) bk.onclick = () => copyText(res.backupId || '', '已复制备份编号');
    }

    async function refreshBackupBadge() {
      const r = await fetchJSON('/admin/api/batch/backups');
      const list = (r.ok && r.data.Result) || [];
      const usable = list.filter(b => !b.rolledBack);
      const badge = $('batchBackupBadge');
      if (usable.length) {
        badge.textContent = usable.length;
        badge.style.display = 'inline-block';
      } else {
        badge.style.display = 'none';
      }
      $('batchRollbackTop').disabled = !usable.length;
      return usable;
    }

    async function runBatchPlan() {
      if (!state.batch.files.length) { toast('请先选择本地文件夹', 'error'); return; }
      $('batchPlan').disabled = true;
      $('batchReplan').disabled = true;
      if (!state.batch.plan) $('batchLog').style.display = 'none';
      setStatus('正在预演（不会修改任何文件）…');
      const r = await fetchJSON('/admin/api/batch/plan', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(batchPayload())
      });
      $('batchPlan').disabled = false;
      $('batchReplan').disabled = false;
      if (!r.ok) {
        toast((r.data && r.data.Message) || '预演失败', 'error');
        batchLogLine('✕ 预演失败：' + ((r.data && r.data.Message) || '未知错误'));
        setStatus('预演失败');
        return;
      }
      state.batch.plan = r.data.Result;
      renderBatchPlan();
      setStatus('预演完成，未修改任何文件');
    }

    function renderBatchPlan() {
      const plan = state.batch.plan;
      if (!plan) return;
      const s = plan.summary || {};
      $('batchResultCard').style.display = 'block';
      $('batchSummary').textContent = `共 ${s.total || 0} 个文件 · 新增 ${s.new || 0} · 覆盖 ${s.overwrite || 0}`
        + ` · 无变化 ${s.same || 0} · 跳过 ${s.skip || 0}` + (s.delete ? ' · 待删除 ' + s.delete : '');
      const onlyChange = $('batchOnlyChange').checked;
      const rows = (plan.items || [])
        .filter(it => !onlyChange || it.action !== 'same')
        .map(it => `
          <div class="batch-row">
            <span class="bn" title="${escapeHtml(it.name)}">${escapeHtml(it.name)}</span>
            <span class="bp">${escapeHtml(it.rel)}</span>
            <span class="bs">${it.action === 'new' ? '' : fmtSize(it.oldSize) + ' → '}${fmtSize(it.newSize)}</span>
            <span class="b-badge ${it.action}">${badgeText(it.action)}</span>
          </div>`).join('');
      const delRows = (plan.toDelete || []).map(d => `
        <div class="batch-row">
          <span class="bn">${escapeHtml(d.rel.split('/').pop())}</span>
          <span class="bp">${escapeHtml(d.rel)}</span>
          <span class="bs">${fmtSize(d.size)}</span>
          <span class="b-badge skip">将删除</span>
        </div>`).join('');
      $('batchRows').innerHTML = (rows + delRows)
        || '<div class="empty" style="padding:14px;">没有需要处理的文件</div>';

      const issues = [];
      (plan.warnings || []).forEach(w => issues.push('⚠ ' + w.path + '：' + w.reason));
      (plan.skipped || []).forEach(w => issues.push('✕ ' + w.path + '：' + w.reason));
      $('batchIssues').innerHTML = issues.length
        ? `<div style="margin-bottom:4px;">${issues.length} 条提示（不影响其余文件执行）</div>`
          + issues.slice(0, 20).map(x => '<div>' + escapeHtml(x) + '</div>').join('')
          + (issues.length > 20 ? `<div>… 其余 ${issues.length - 20} 条见执行日志</div>` : '')
        : '';

      const changes = (s.new || 0) + (s.overwrite || 0);
      $('batchApply').textContent = s.delete
        ? `执行导入（${changes} 个变更 + 删除 ${s.delete} 个）`
        : `执行导入（${changes} 个变更）`;
      $('batchApply').disabled = !(changes + (s.delete || 0));
    }

    async function applyBatch() {
      if (!state.batch.plan) { toast('请先预演', 'error'); return; }
      const policy = batchPolicy();
      const extra = { confirm: true };
      if (policy === 'mirror') {
        const label = batchScopeLabel();
        const v = prompt('镜像同步会删除服务器上「' + label + '」范围内、本地没有的报文（_default.json 除外）。\n\n请输入 ' + label + ' 以确认：');
        if (v === null) return;
        if (v.trim() !== label) { toast('确认标识不匹配，已取消', 'error'); return; }
        extra.mirrorConfirm = v.trim();
      }
      $('batchApply').disabled = true;
      $('batchLog').textContent = '';
      batchLogLine('[' + new Date().toLocaleTimeString() + '] 开始导入 · 范围 ' + batchScopeLabel() + ' · 策略 ' + policy);
      setStatus('正在导入…');
      const r = await fetchJSON('/admin/api/batch/apply', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(batchPayload(extra))
      });
      $('batchApply').disabled = false;
      if (!r.ok) {
        const msg = (r.data && r.data.Message) || '导入失败';
        batchLogLine('✕ ' + msg);
        const bn = $('batchBanner');
        bn.className = 'batch-banner err';
        bn.innerHTML = '<span class="bb-title">⚠️ 导入失败</span>'
          + '<span class="bb-stat">' + escapeHtml(msg) + '</span>'
          + '<span class="bb-sub">没有任何文件被修改。请检查上方预演结果与下方日志后重试。</span>';
        bn.style.display = 'flex';
        $('batchResultCard').style.display = 'block';
        toast(msg, 'error');
        setStatus('导入失败');
        return;
      }
      const res = r.data.Result || {};
      state.batch.lastBackup = res.backupId || '';
      const applied = (res.written || 0) + (res.deleted || 0);
      batchLogLine('✓ 写入 ' + (res.written || 0) + ' 个，删除 ' + (res.deleted || 0) + ' 个');
      if (res.backupId) batchLogLine('备份编号：' + res.backupId + '（可一键回滚）');
      (res.failed || []).forEach(f => batchLogLine('✕ ' + f.rel + '：' + f.error));
      (res.warnings || []).forEach(w => batchLogLine('⚠ ' + w.path + '：' + w.reason));
      (res.skipped || []).forEach(w => batchLogLine('- 跳过 ' + w.path + '：' + w.reason));
      batchLogLine('服务端已自动热重载，报文即刻生效。');
      renderBatchBanner(res, applied ? '导入完成' : '导入完成（无实际变更）');
      toast((r.data && r.data.Message) || '导入完成');
      setStatus('导入完成');
      if (state.currentApi) await loadFiles(state.currentApi);
      await refreshBackupBadge();
      await runBatchPlan();
    }

    async function rollbackBatch() {
      let id = state.batch.lastBackup;
      if (!id) {
        const rb = await fetchJSON('/admin/api/batch/backups');
        const usable = ((rb.ok && rb.data.Result) || []).filter(b => !b.rolledBack);
        if (!usable.length) { toast('没有可回滚的备份', 'error'); return; }
        id = usable[0].backupId;
      }
      if (!confirm('确定回滚备份 ' + id + ' 吗？\n覆盖的文件会还原，本次新增的文件会被删除。')) return;
      setStatus('正在回滚…');
      const r = await fetchJSON('/admin/api/batch/rollback?backupId=' + encodeURIComponent(id), { method: 'POST' });
      if (!r.ok) {
        toast((r.data && r.data.Message) || '回滚失败', 'error');
        setStatus('回滚失败');
        return;
      }
      const res = r.data.Result || {};
      batchLogLine('↩ 回滚 ' + id + '：还原 ' + (res.restored || 0) + ' 个，移除 ' + (res.removed || 0) + ' 个');
      const bn = $('batchBanner');
      bn.className = 'batch-banner warn';
      bn.innerHTML = '<span class="bb-title">↩ 回滚完成</span>'
        + '<span class="bb-stat">还原 ' + (res.restored || 0) + ' · 移除 ' + (res.removed || 0) + '</span>'
        + '<span class="bb-sub">备份 ' + escapeHtml(id) + ' 已回滚，同一份备份不能重复回滚；更早的版本可在右上角「历史备份」里找回。</span>';
      bn.style.display = 'flex';
      $('batchResultCard').style.display = 'block';
      toast((r.data && r.data.Message) || '回滚完成');
      setStatus('回滚完成');
      state.batch.lastBackup = '';
      if (state.currentApi) await loadFiles(state.currentApi);
      await refreshBackupBadge();
      await runBatchPlan();
    }

    async function showBatchBackups() {
      const r = await fetchJSON('/admin/api/batch/backups');
      const list = (r.ok && r.data.Result) || [];
      $('modalTitle').textContent = '🕘 批量导入历史备份';
      const rows = list.length ? list.map(b => {
        const c = b.counts || {};
        const parts = [];
        if (c.new) parts.push('新增 ' + c.new);
        if (c.overwrite) parts.push('覆盖 ' + c.overwrite);
        if (c.delete) parts.push('删除 ' + c.delete);
        const title = b.backupId + (b.rolledBack ? '（已回滚）' : '');
        const detail = [b.time, b.api, parts.join(' / ') || '无变更'].filter(Boolean).join(' · ');
        return `<div class="kv"><label>${escapeHtml(title)}</label><code>${escapeHtml(detail)}</code>`
          + (b.rolledBack ? '' : `<div class="copy-row"><button class="btn" data-rollback="${escapeHtml(b.backupId)}">↩ 回滚这一批</button></div>`)
          + '</div>';
      }).join('') : '<div class="kv">暂无备份记录</div>';
      $('modalBody').innerHTML = '<div style="font-size:12px;color:var(--text-muted);margin-bottom:10px;">'
        + '仅保留最近 10 次，存于服务器 logs/backup/ 下；免费云实例重启后备份会丢失。</div>' + rows;
      $('modalBody').querySelectorAll('button[data-rollback]').forEach(btn => {
        btn.onclick = async () => {
          state.batch.lastBackup = btn.dataset.rollback;
          hideModal('modalMask');
          await rollbackBatch();
        };
      });
      showModal('modalMask');
    }

    $('btnBatch').onclick = showBatch;
    $('batchBack').onclick = hideBatch;
    $('batchScopeTabs').addEventListener('click', e => {
      const b = e.target.closest('button[data-scope]');
      if (!b) return;
      state.batch.scope = b.dataset.scope;
      updateBatchTarget();
    });
    $('batchSource').onchange = refreshBatchApis;
    $('batchApi').onchange = updateBatchTarget;
    $('batchPickDir').onclick = () => $('batchPickerDir').click();
    $('batchPickFiles').onclick = () => $('batchPickerFiles').click();
    $('batchPickerDir').onchange = (e) => { acceptBatchFiles(e.target.files); e.target.value = ''; };
    $('batchPickerFiles').onchange = (e) => { acceptBatchFiles(e.target.files); e.target.value = ''; };
    $('batchPlan').onclick = runBatchPlan;
    $('batchReplan').onclick = runBatchPlan;
    $('batchApply').onclick = applyBatch;
    $('batchOnlyChange').onchange = renderBatchPlan;
    $('batchClear').onclick = clearBatchPick;
    $('batchRollbackTop').onclick = rollbackBatch;
    $('batchBackupsTop').onclick = showBatchBackups;
    document.querySelectorAll('input[name="batchPolicy"]').forEach(el => {
      el.onchange = () => { if (state.batch.plan) renderBatchPlan(); };
    });
    (function bindBatchDrop() {
      const dz = $('batchDrop');
      const stop = e => { e.preventDefault(); e.stopPropagation(); };
      ['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, e => { stop(e); dz.classList.add('over'); }));
      ['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => { stop(e); dz.classList.remove('over'); }));
      dz.addEventListener('drop', async e => {
        const dt = e.dataTransfer;
        const picked = [];
        if (dt && dt.items && dt.items.length && dt.items[0].webkitGetAsEntry) {
          const entries = [];
          for (const it of dt.items) {
            const en = it.webkitGetAsEntry && it.webkitGetAsEntry();
            if (en) entries.push(en);
          }
          for (const en of entries) await collectEntry(en, '', picked);
        } else if (dt && dt.files) {
          for (const f of dt.files) picked.push(f);
        }
        acceptBatchFiles(picked);
      });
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


# --------------------------------------------------------------- 批量导入限制
BATCH_MAX_FILES = 800                      # 单次最多文件数
BATCH_MAX_FILE_BYTES = 2 * 1024 * 1024     # 单文件最大 2MB
BATCH_MAX_BODY_BYTES = 12 * 1024 * 1024    # 请求体最大 12MB（含全部文件内容）
BATCH_KEEP_BACKUPS = 10                    # 备份目录保留份数
BATCH_POLICIES = ("overwrite", "addonly", "mirror")
BATCH_SCOPES = ("all", "source", "api")
BATCH_PROTECTED_NAME = "_default.json"     # 任何情况下都不删除
_BATCH_ID_RE = re.compile(r'^[0-9A-Za-z_\-]+$')


def _json_same(text_a, text_b):
    """语义比较两段 JSON 文本（键顺序无关）。任一方非法则视为不同。"""
    try:
        return json.loads(text_a) == json.loads(text_b)
    except Exception:
        return False


_SEGMENT_BAD_RE = re.compile(r'[\x00-\x1f]')


def _safe_segment(seg):
    """校验单个目录层级（如接口编号）：禁止空值、.. 、路径分隔符、隐藏目录。

    批量导入的「接口编号」可能直接来自请求参数，必须单独校验，
    否则 os.path.join(base, api) 会被 ../.. 越出 responses 目录。
    """
    if not seg or not isinstance(seg, str):
        return None
    seg = seg.strip()
    if not seg or seg in (".", "..") or seg.startswith("."):
        return None
    if "/" in seg or "\\" in seg or ".." in seg:
        return None
    if _SEGMENT_BAD_RE.search(seg):
        return None
    return seg


# --------------------------------------------------------------- 下载 / 属性
EXPORT_MAX_FILES = 5000                             # 单次打包最多文件数
EXPORT_MAX_BYTES = 300 * 1024 * 1024                # 单次打包最大原始体积 300MB
EXPORT_SCOPES = ("file", "api", "source", "all")


def _birthtime(st):
    """取「创建时间」（秒）。

    macOS 有 st_birthtime（真正的创建时间）；Linux 无该字段，回退 st_ctime
    （inode 变更时间，语义不同，前端会据平台标注）。
    """
    bt = getattr(st, "st_birthtime", None)
    if bt:
        return bt
    return st.st_ctime


def _has_birthtime():
    """当前平台是否提供真正的创建时间。"""
    try:
        return hasattr(os.stat("."), "st_birthtime")
    except Exception:
        return False


def _paging_label(paging):
    """把接口的 paging 配置转成中文说明，无配置返回空串。"""
    if not paging or not isinstance(paging, dict):
        return ""
    if paging.get("fixedSize"):
        return "固定每页 %s 条" % paging.get("fixedSize")
    parts = []
    if paging.get("defaultPageSize"):
        parts.append("默认每页 %s" % paging.get("defaultPageSize"))
    if paging.get("maxPageSize"):
        parts.append("上限 %s" % paging.get("maxPageSize"))
    if paging.get("listKey"):
        parts.append("取列表字段 %s" % paging.get("listKey"))
    return "，".join(parts)


def _human_size(n):
    """把字节数格式化为易读文本。"""
    try:
        n = float(n)
    except Exception:
        return "-"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            if unit == "B":
                return "%d B" % int(n)
            return "%.1f %s" % (n, unit)
        n /= 1024.0
    return "-"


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
                "matchFields": api.match_fields,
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
                path = os.path.join(api_dir, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                files.append({
                    "name": name,
                    "isDefault": name == "_default.json",
                    "size": st.st_size,
                    "mtime": st.st_mtime,
                    "btime": _birthtime(st),
                })
        return self._ok(files)

    def stat_file(self, source, api_code, name):
        """返回单个报文的详细属性，供管理后台「属性」弹窗展示。"""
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
            st = os.stat(path)
        except OSError as exc:
            return self._error("读取文件属性失败: %s" % exc, "500")

        # api 是 rules.ApiDef 对象，必须按属性访问（不是 dict）
        paging = None
        if getattr(api, "paging_enabled", False):
            accept_size = getattr(api, "accept_page_size", True)
            paging = {
                "fixedSize": None if accept_size else api.default_page_size,
                "defaultPageSize": api.default_page_size,
                "maxPageSize": api.max_page_size,
                "listKey": api.list_key or None,
            }
        info = {
            "name": safe_name,
            "source": source,
            "apiCode": api.api_code,
            "apiName": api.name or "",
            "relPath": "responses/%s/%s/%s" % (source, api_code, safe_name),
            "side": "服务器 responses 目录",
            "size": st.st_size,
            "sizeText": _human_size(st.st_size),
            "mtime": st.st_mtime,
            "btime": _birthtime(st),
            "birthtimeReal": _has_birthtime(),
            "isDefault": safe_name == "_default.json",
            "keyword": "" if safe_name == "_default.json" else os.path.splitext(safe_name)[0],
            "matchParam": api.match or "",
            "minMatchLength": getattr(api, "min_match_length", 0),
            "path": api.path or "",
            "paging": paging,
            "pagingLabel": _paging_label(paging),
            "validJson": True,
            "shape": "",
            "records": None,
            "jsonError": "",
        }
        try:
            with open(path, "r", encoding="utf-8") as fp:
                text = fp.read()
            data = json.loads(text)
            if isinstance(data, list):
                info["shape"] = "数组（引擎按 paging 切片后放入 Result）"
                info["records"] = len(data)
            elif isinstance(data, dict):
                info["shape"] = "对象（原样作为 Result，不产生 Paging）"
                info["records"] = len(data)
            else:
                info["shape"] = "标量值"
        except ValueError as exc:
            info["validJson"] = False
            info["shape"] = "非法 JSON"
            info["jsonError"] = str(exc)
        except Exception as exc:
            info["validJson"] = False
            info["shape"] = "读取失败"
            info["jsonError"] = str(exc)
        return self._ok(info)

    def export_payload(self, scope, source, api_code, name):
        """生成下载载荷，返回 dict：

        {'Status': '200', 'Result': {'filename', 'contentType', 'data'(bytes), 'count', 'size'}}
        或 {'Status': '4xx'/'5xx', 'Message': ...}

        scope=file   单文件，返回原始 JSON
        scope=api    整个接口目录，打包 zip
        scope=source 整个数据源，打包 zip
        scope=all    全部 responses，打包 zip
        """
        if scope not in EXPORT_SCOPES:
            return self._error("非法 scope: %s（可选 %s）" % (scope, "/".join(EXPORT_SCOPES)))

        if scope == "file":
            if not source or not api_code:
                return self._error("下载单文件需要指定 source 与 api")
            safe_name = _safe_name(name)
            if safe_name is None:
                return self._error("非法文件名: %s" % name)
            path = self._file_path(source, api_code, safe_name)
            if not os.path.isfile(path):
                return self._error("文件不存在: %s" % safe_name, "404")
            try:
                with open(path, "rb") as fp:
                    data = fp.read()
            except Exception as exc:
                return self._error("读取文件失败: %s" % exc, "500")
            return self._ok({
                "filename": safe_name,
                "contentType": "application/json;charset=UTF-8",
                "data": data,
                "count": 1,
                "size": len(data),
            })

        entries, stem = self._collect_export_entries(scope, source, api_code)
        if entries is None:
            return stem  # 已是 error dict
        if not entries:
            return self._error("没有可下载的报文文件", "404")
        if len(entries) > EXPORT_MAX_FILES:
            return self._error("文件数 %d 超过上限 %d，请缩小范围" % (len(entries), EXPORT_MAX_FILES))
        total = 0
        for _arc, ap in entries:
            try:
                total += os.path.getsize(ap)
            except OSError:
                pass
        if total > EXPORT_MAX_BYTES:
            return self._error("原始体积 %s 超过上限 %s，请缩小范围"
                               % (_human_size(total), _human_size(EXPORT_MAX_BYTES)))
        try:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for arc, ap in entries:
                    zf.write(ap, arc)
            data = buf.getvalue()
        except Exception as exc:
            logger.exception("打包失败: %s", stem)
            return self._error("打包失败: %s" % exc, "500")
        return self._ok({
            "filename": "%s.zip" % stem,
            "contentType": "application/zip",
            "data": data,
            "count": len(entries),
            "size": len(data),
        })

    def _collect_export_entries(self, scope, source, api_code):
        """收集待打包文件，返回 ([(arcname, abs_path)], stem)。

        出错时返回 (None, error_dict)。
        """
        root = self.responses_dir
        entries = []
        if scope == "api":
            src = _safe_segment(source)
            api = _safe_segment(api_code)
            if not src or not api:
                return None, self._error("非法的数据源或接口编号")
            api_dir = os.path.join(root, src, api)
            if not os.path.isdir(api_dir):
                return None, self._error("目录不存在: responses/%s/%s" % (src, api), "404")
            for fn in sorted(os.listdir(api_dir)):
                if fn.endswith(".json") and os.path.isfile(os.path.join(api_dir, fn)):
                    entries.append(("%s/%s" % (api, fn), os.path.join(api_dir, fn)))
            return entries, "%s_%s" % (src, api)
        if scope == "source":
            src = _safe_segment(source)
            if not src:
                return None, self._error("非法的数据源编号")
            src_dir = os.path.join(root, src)
            if not os.path.isdir(src_dir):
                return None, self._error("目录不存在: responses/%s" % src, "404")
            for api in sorted(os.listdir(src_dir)):
                api_dir = os.path.join(src_dir, api)
                if not os.path.isdir(api_dir):
                    continue
                for fn in sorted(os.listdir(api_dir)):
                    if fn.endswith(".json") and os.path.isfile(os.path.join(api_dir, fn)):
                        entries.append(("%s/%s/%s" % (src, api, fn), os.path.join(api_dir, fn)))
            return entries, "%s_responses" % src
        # scope == all
        if not os.path.isdir(root):
            return None, self._error("responses 目录不存在", "404")
        for src in sorted(os.listdir(root)):
            src_dir = os.path.join(root, src)
            if not os.path.isdir(src_dir):
                continue
            for api in sorted(os.listdir(src_dir)):
                api_dir = os.path.join(src_dir, api)
                if not os.path.isdir(api_dir):
                    continue
                for fn in sorted(os.listdir(api_dir)):
                    if fn.endswith(".json") and os.path.isfile(os.path.join(api_dir, fn)):
                        entries.append(("%s/%s/%s" % (src, api, fn), os.path.join(api_dir, fn)))
        return entries, "responses_all"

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

    # ------------------------------------------------------------ 批量导入
    def _backup_root(self):
        """备份根目录（logs/backup），与日志目录同源。"""
        log_conf = (self.config or {}).get("log") or {}
        d = log_conf.get("dir", "logs")
        if not os.path.isabs(d):
            d = os.path.join(self.base_dir, d)
        return os.path.join(d, "backup")

    def _source_dir_map(self):
        """{数据源 code: 报文根目录}"""
        result = {}
        for src in self.registry_manager.registry.sources:
            result[src.code] = src.response_store.dir
        return result

    def _api_dir_abs(self, source_code, api_code):
        """按数据源 code 解析接口目录（不依赖 _resolve_source 的默认兜底）。"""
        dir_map = self._source_dir_map()
        base = dir_map.get(source_code)
        if base is None:
            return None
        return os.path.join(base, api_code)

    def _registered_api_codes(self, source_code):
        src = self.registry_manager.registry.find_source(source_code)
        if src is None:
            return None
        return set(a.api_code for a in src.apis)

    def _resolve_batch_targets(self, scope, source, api_code, files):
        """把上传的相对路径解析为目标三元组。

        返回 (targets, skipped, warnings)：
        - targets: [{source, api, name, rel, content, size}]
        - skipped: [{path, reason}]
        - warnings: [{path, reason}]
        """
        targets, skipped, warnings = [], [], []
        dir_map = self._source_dir_map()
        root_name = os.path.basename(self.responses_dir.rstrip(os.sep)) or "responses"
        seen = {}

        for item in files:
            if not isinstance(item, dict):
                skipped.append({"path": "", "reason": "非法条目（非对象）"})
                continue
            raw_path = item.get("path") or item.get("name") or ""
            rel = str(raw_path).replace("\\", "/").lstrip("/")
            parts = [p for p in rel.split("/") if p not in ("", ".")]
            if not parts:
                skipped.append({"path": rel, "reason": "空路径"})
                continue
            if any(p == ".." for p in parts):
                skipped.append({"path": rel, "reason": "路径含 ..，已拒绝"})
                continue
            hidden = [p for p in parts if p.startswith(".")]
            if hidden:
                skipped.append({"path": rel, "reason": "隐藏文件/目录（%s），已跳过" % hidden[0]})
                continue
            # 用户在本地可能直接选中 responses 目录，最外层同名则剥离
            if len(parts) > 1 and parts[0].lower() == root_name.lower():
                parts = parts[1:]
            if not parts:
                skipped.append({"path": rel, "reason": "仅有目录层级，缺少文件名"})
                continue

            name = parts[-1]
            rest = parts[:-1]
            src_code, api = source, api_code
            if scope == "all":
                if len(rest) < 2:
                    skipped.append({
                        "path": rel,
                        "reason": "路径层级不足，需 <数据源>/<接口>/<文件>.json"})
                    continue
                src_code, api = rest[-2], rest[-1]
                if len(rest) > 2:
                    warnings.append({"path": rel, "reason": "多余的上级目录已忽略，按最后两层解析"})
            elif scope == "source":
                if not rest:
                    skipped.append({"path": rel, "reason": "路径层级不足，需 <接口>/<文件>.json"})
                    continue
                api = rest[-1]
                if len(rest) > 1:
                    warnings.append({"path": rel, "reason": "多余的上级目录已忽略，按最后两层解析"})
            else:  # api：整目录平铺导入指定接口
                if rest:
                    warnings.append({"path": rel, "reason": "冗余目录前缀已剥离"})

            # 接口编号同样要过安全校验（可能来自上传路径，禁止 ../.. 越权）
            safe_api = _safe_segment(api)
            if safe_api is None:
                skipped.append({"path": rel, "reason": "接口编号不合法：%s" % (api or "(空)")})
                continue
            api = safe_api

            safe = _safe_name(name)
            if safe is None:
                if name.startswith("."):
                    reason = "隐藏文件（如 ._xxx / .DS_Store），已跳过"
                elif not name.lower().endswith(".json"):
                    reason = "非 .json 文件，已跳过"
                else:
                    reason = "文件名不合法（含路径分隔符或保留字符），已跳过"
                skipped.append({"path": rel, "reason": reason})
                continue

            content = item.get("content")
            if not isinstance(content, str):
                skipped.append({"path": rel, "reason": "缺少文件内容"})
                continue
            size = len(content.encode("utf-8"))
            if size > BATCH_MAX_FILE_BYTES:
                skipped.append({"path": rel, "reason": "单文件超过 %d MB 上限" % (BATCH_MAX_FILE_BYTES // 1048576)})
                continue
            try:
                json.loads(content)
            except ValueError as exc:
                skipped.append({"path": rel, "reason": "内容不是合法 JSON：%s" % exc})
                continue

            if src_code not in dir_map:
                skipped.append({"path": rel, "reason": "未知数据源：%s" % (src_code or "(空)")})
                continue
            full_rel = "%s/%s/%s" % (src_code, api, safe)
            if full_rel in seen:
                warnings.append({"path": rel, "reason": "同一目标重复出现，以前者为准"})
                continue
            seen[full_rel] = True
            targets.append({
                "source": src_code, "api": api, "name": safe,
                "rel": full_rel, "content": content, "size": size,
            })
        return targets, skipped, warnings

    def _existing_names(self, target, dir_map):
        """接口目录下已有的 .json 文件名集合（排除备份/临时文件）。"""
        api_dir = os.path.join(dir_map[target["source"]], target["api"])
        names = {}
        if os.path.isdir(api_dir):
            for fn in os.listdir(api_dir):
                if not fn.endswith(".json") or fn.startswith("."):
                    continue
                path = os.path.join(api_dir, fn)
                if os.path.isfile(path):
                    names[fn] = path
        return api_dir, names

    def _compute_batch(self, scope, source, api_code, policy, files):
        """计算每个文件的动作。返回 (items, skipped, warnings, toDelete, unregistered, dir_map)"""
        dir_map = self._source_dir_map()
        targets, skipped, warnings = self._resolve_batch_targets(scope, source, api_code, files)
        items, to_delete, unregistered = [], [], []

        for target in targets:
            api_dir, names = self._existing_names(target, dir_map)
            dest = os.path.join(api_dir, target["name"])
            exists = target["name"] in names
            codes = self._registered_api_codes(target["source"])
            if codes is not None and target["api"] not in codes:
                unregistered.append({"path": target["rel"], "reason": "接口 %s 未在注册表中登记，将自动创建目录" % target["api"]})
            action, reason = "new", "服务器上不存在"
            if exists:
                try:
                    with open(dest, "r", encoding="utf-8") as fp:
                        old_text = fp.read()
                except Exception:
                    old_text = ""
                if _json_same(old_text, target["content"]):
                    action, reason = "same", "内容一致，跳过"
                elif policy == "addonly":
                    action, reason = "skip", "已存在（仅新增策略）"
                else:
                    action, reason = "overwrite", "内容不同，覆盖"
            items.append({
                "source": target["source"], "api": target["api"], "name": target["name"],
                "rel": target["rel"], "action": action, "reason": reason,
                "oldSize": os.path.getsize(dest) if exists else 0, "newSize": target["size"],
                "_content": target["content"],
            })

        if policy == "mirror":
            upload_set = set((i["source"], i["api"], i["name"]) for i in items)
            for source_code, api, name, path in self._scope_existing_files(scope, source, api_code):
                if name == BATCH_PROTECTED_NAME:
                    continue
                if (source_code, api, name) in upload_set:
                    continue
                to_delete.append({
                    "source": source_code, "api": api, "name": name,
                    "rel": "%s/%s/%s" % (source_code, api, name),
                    "size": os.path.getsize(path), "path": path,
                })
        return items, skipped, warnings, to_delete, unregistered, dir_map

    def _scope_existing_files(self, scope, source, api_code):
        """枚举范围内磁盘上已有的报文文件，返回 [(source, api, name, path)]。"""
        dir_map = self._source_dir_map()
        found = []
        if scope == "api":
            source_codes = [source] if source in dir_map else []
            api_filter = [api_code]
        elif scope == "source":
            source_codes = [source] if source in dir_map else []
            api_filter = None
        else:
            source_codes = list(dir_map.keys())
            api_filter = None
        for code in source_codes:
            base = dir_map[code]
            if not os.path.isdir(base):
                continue
            for api_dir_name in sorted(os.listdir(base)):
                if api_dir_name.startswith("."):
                    continue
                if api_filter is not None and api_dir_name not in api_filter:
                    continue
                api_dir = os.path.join(base, api_dir_name)
                if not os.path.isdir(api_dir):
                    continue
                for fn in sorted(os.listdir(api_dir)):
                    if not fn.endswith(".json") or fn.startswith("."):
                        continue
                    path = os.path.join(api_dir, fn)
                    if os.path.isfile(path):
                        found.append((code, api_dir_name, fn, path))
        return found

    def batch_plan(self, scope, source, api_code, policy, files):
        """只读预演：不写任何文件，返回将要执行的动作明细。"""
        scope = (scope or "api").strip()
        policy = (policy or "overwrite").strip()
        if scope not in BATCH_SCOPES:
            return self._error("非法范围: %s（可选 %s）" % (scope, "/".join(BATCH_SCOPES)))
        if policy not in BATCH_POLICIES:
            return self._error("非法策略: %s（可选 %s）" % (policy, "/".join(BATCH_POLICIES)))
        if scope == "api":
            api_code = _safe_segment(api_code)
            if api_code is None:
                return self._error("非法接口编号: %s" % (api_code or "(空)"))
        if not isinstance(files, list) or not files:
            return self._error("files 不能为空")
        if len(files) > BATCH_MAX_FILES:
            return self._error("单次最多 %d 个文件，当前 %d 个，请分批上传" % (BATCH_MAX_FILES, len(files)))

        items, skipped, warnings, to_delete, unregistered, _ = self._compute_batch(
            scope, source, api_code, policy, files)
        summary = {"total": len(files), "new": 0, "overwrite": 0, "same": 0, "skip": 0,
                   "delete": len(to_delete), "rejected": len(skipped),
                   "warning": len(warnings) + len(unregistered)}
        for it in items:
            summary[it["action"]] = summary.get(it["action"], 0) + 1
        for it in items:
            it.pop("_content", None)
        return self._ok({
            "scope": scope, "policy": policy,
            "summary": summary,
            "items": items,
            "skipped": skipped,
            "warnings": warnings + unregistered,
            "toDelete": [{"rel": d["rel"], "size": d["size"]} for d in to_delete],
        }, "预演完成，未修改任何文件")

    def _write_backup(self, backup_dir, rel, text):
        path = os.path.join(backup_dir, rel)
        parent = os.path.dirname(path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fp:
            fp.write(text)

    def _prune_backups(self):
        """只保留最近 BATCH_KEEP_BACKUPS 份备份。"""
        root = self._backup_root()
        if not os.path.isdir(root):
            return
        dirs = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
        stale = dirs[:-BATCH_KEEP_BACKUPS] if len(dirs) > BATCH_KEEP_BACKUPS else []
        for old in stale:
            try:
                shutil.rmtree(os.path.join(root, old))
            except Exception:
                logger.exception("清理旧备份失败: %s", old)

    def batch_apply(self, scope, source, api_code, policy, files, confirm=False, mirror_confirm=""):
        """执行批量导入：写盘前先备份，返回 backupId 供回滚。"""
        if not confirm:
            return self._error("缺少确认标记（confirm=true），已拒绝执行")
        scope = (scope or "api").strip()
        policy = (policy or "overwrite").strip()
        if scope not in BATCH_SCOPES:
            return self._error("非法范围: %s" % scope)
        if policy not in BATCH_POLICIES:
            return self._error("非法策略: %s" % policy)
        if scope == "api":
            api_code = _safe_segment(api_code)
            if api_code is None:
                return self._error("非法接口编号: %s" % (api_code or "(空)"))
        if not isinstance(files, list) or not files:
            return self._error("files 不能为空")
        if len(files) > BATCH_MAX_FILES:
            return self._error("单次最多 %d 个文件，当前 %d 个" % (BATCH_MAX_FILES, len(files)))

        items, skipped, warnings, to_delete, unregistered, dir_map = self._compute_batch(
            scope, source, api_code, policy, files)

        if to_delete:
            expect = self._mirror_label(scope, source, api_code)
            if (mirror_confirm or "").strip() != expect:
                return self._error(
                    "镜像同步将删除 %d 个文件，请输入确认标识「%s」后重试" % (len(to_delete), expect))

        todo = [it for it in items if it["action"] in ("new", "overwrite")]
        if not todo and not to_delete:
            return self._ok({"written": 0, "deleted": 0, "failed": [], "backupId": "",
                             "summary": {"new": 0, "overwrite": 0, "same": len(items)},
                             "skipped": skipped, "warnings": warnings + unregistered},
                            "没有需要变更的文件")

        backup_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        backup_dir = os.path.join(self._backup_root(), backup_id)
        manifest = {"backupId": backup_id, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "scope": scope, "source": source, "api": api_code, "policy": policy,
                    "entries": [], "rolledBack": False}
        written, deleted, failed = 0, 0, []

        for it in todo:
            api_dir = os.path.join(dir_map[it["source"]], it["api"])
            dest = os.path.join(api_dir, it["name"])
            rel = "responses/%s" % it["rel"]
            try:
                if not os.path.isdir(api_dir):
                    os.makedirs(api_dir, exist_ok=True)
                old_exists = os.path.isfile(dest)
                if old_exists:
                    with open(dest, "r", encoding="utf-8") as fp:
                        self._write_backup(backup_dir, rel, fp.read())
                parsed = json.loads(it["_content"])
                tmp_path = dest + ".tmp"
                with open(tmp_path, "w", encoding="utf-8") as fp:
                    json.dump(parsed, fp, ensure_ascii=False, indent=2)
                    fp.write("\n")
                os.replace(tmp_path, dest)
                written += 1
                manifest["entries"].append({
                    "rel": rel, "action": "new" if not old_exists else "overwrite",
                    "api": it["api"], "name": it["name"], "backup": rel if old_exists else "",
                })
            except Exception as exc:
                logger.exception("批量导入写入失败: %s", dest)
                failed.append({"rel": it["rel"], "error": str(exc)})

        for d in to_delete:
            try:
                if os.path.isfile(d["path"]):
                    with open(d["path"], "r", encoding="utf-8") as fp:
                        self._write_backup(backup_dir, "responses/%s" % d["rel"], fp.read())
                    os.remove(d["path"])
                    deleted += 1
                    manifest["entries"].append({
                        "rel": "responses/%s" % d["rel"], "action": "delete",
                        "api": d["api"], "name": d["name"], "backup": "responses/%s" % d["rel"],
                    })
            except Exception as exc:
                logger.exception("批量导入删除失败: %s", d["path"])
                failed.append({"rel": d["rel"], "error": str(exc)})

        try:
            if not os.path.isdir(backup_dir):
                os.makedirs(backup_dir, exist_ok=True)
            with open(os.path.join(backup_dir, "manifest.json"), "w", encoding="utf-8") as fp:
                json.dump(manifest, fp, ensure_ascii=False, indent=2)
            self._prune_backups()
        except Exception:
            logger.exception("写入批量备份清单失败: %s", backup_dir)

        try:
            self.registry_manager.reload()
        except Exception:
            logger.exception("批量导入后热重载失败")

        summary = {"new": 0, "overwrite": 0, "same": 0, "skip": 0}
        for it in items:
            summary[it["action"]] = summary.get(it["action"], 0) + 1
        summary["rejected"] = len(skipped)
        return self._ok({
            "backupId": backup_id, "written": written, "deleted": deleted,
            "failed": failed, "summary": summary,
            "skipped": skipped, "warnings": warnings + unregistered,
        }, "已导入 %d 个文件%s" % (written, "，删除 %d 个" % deleted if deleted else ""))

    def _mirror_label(self, scope, source, api_code):
        if scope == "all":
            return "ALL"
        if scope == "source":
            return source
        return "%s/%s" % (source, api_code)

    def list_backups(self):
        root = self._backup_root()
        out = []
        if os.path.isdir(root):
            for name in sorted(os.listdir(root), reverse=True):
                d = os.path.join(root, name)
                if not os.path.isdir(d):
                    continue
                info = {"backupId": name, "time": "", "counts": {}, "rolledBack": False, "files": 0}
                mpath = os.path.join(d, "manifest.json")
                if os.path.isfile(mpath):
                    try:
                        with open(mpath, "r", encoding="utf-8") as fp:
                            m = json.load(fp)
                        info["time"] = m.get("time", "")
                        info["rolledBack"] = bool(m.get("rolledBack"))
                        info["api"] = "%s/%s" % (m.get("source", ""), m.get("api", ""))
                        for e in m.get("entries", []):
                            key = e.get("action", "?")
                            info["counts"][key] = info["counts"].get(key, 0) + 1
                        info["files"] = len(m.get("entries", []))
                    except Exception:
                        info["time"] = "(清单损坏)"
                out.append(info)
        return self._ok(out)

    def batch_rollback(self, backup_id):
        """回滚某次批量导入：覆盖/删除的还原，本次新增的移除。"""
        if not backup_id or not _BATCH_ID_RE.match(backup_id):
            return self._error("非法 backupId: %s" % backup_id)
        backup_dir = os.path.join(self._backup_root(), backup_id)
        mpath = os.path.join(backup_dir, "manifest.json")
        if not os.path.isfile(mpath):
            return self._error("备份不存在或已清理: %s" % backup_id, "404")
        try:
            with open(mpath, "r", encoding="utf-8") as fp:
                manifest = json.load(fp)
        except Exception as exc:
            return self._error("读取备份清单失败: %s" % exc)
        if manifest.get("rolledBack"):
            return self._error("该批次已回滚过，请勿重复执行")

        dir_map = self._source_dir_map()
        restored, removed, failed = 0, 0, []
        for entry in manifest.get("entries", []):
            rel = entry.get("rel", "")
            action = entry.get("action")
            source_code = (rel.split("/") or [""])[1] if rel.startswith("responses/") else ""
            dest = os.path.join(dir_map.get(source_code, self.responses_dir), entry.get("api", ""), entry.get("name", ""))
            try:
                if action == "new":
                    if os.path.isfile(dest):
                        os.remove(dest)
                        removed += 1
                else:
                    src = os.path.join(backup_dir, entry.get("backup", ""))
                    if not os.path.isfile(src):
                        failed.append({"rel": rel, "error": "备份文件缺失"})
                        continue
                    with open(src, "r", encoding="utf-8") as fp:
                        text = fp.read()
                    parent = os.path.dirname(dest)
                    if parent and not os.path.isdir(parent):
                        os.makedirs(parent, exist_ok=True)
                    tmp_path = dest + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as fp:
                        fp.write(text)
                    os.replace(tmp_path, dest)
                    restored += 1
            except Exception as exc:
                logger.exception("回滚失败: %s", rel)
                failed.append({"rel": rel, "error": str(exc)})

        manifest["rolledBack"] = True
        manifest["rolledBackAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(mpath, "w", encoding="utf-8") as fp:
                json.dump(manifest, fp, ensure_ascii=False, indent=2)
        except Exception:
            logger.exception("标记回滚状态失败: %s", mpath)
        try:
            self.registry_manager.reload()
        except Exception:
            logger.exception("回滚后热重载失败")
        return self._ok({"backupId": backup_id, "restored": restored, "removed": removed, "failed": failed},
                        "回滚完成：还原 %d 个，移除 %d 个" % (restored, removed))

    def index_html(self):
        ts = int(self.started_at) if self.started_at else 0
        return INDEX_HTML.replace("__SERVER_STARTED_AT__", str(ts))
