"""Zero-dependency local Web UI for converting a single public Zeta URL to RisuAI formats."""

from __future__ import annotations

import json
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import LEGAL_NOTICE_KO, __version__
from .converter import ConvertOptions
from .exporter import (
    ExportOptions,
    export_charx_bytes,
    export_json_bytes,
    export_lorebook_bytes,
    export_png_bytes,
    sanitize_filename,
)
from .parser import ZetaParseError, fetch_and_parse_zeta_url

INDEX_HTML = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>zeta-to-risu v{__version__} — 공개 제타 URL → RisuAI / RisuNest 변환기</title>
  <style>
    :root {{
      --bg: #0f1117;
      --card: #171a23;
      --border: #2a3040;
      --text: #e8ecf4;
      --muted: #98a2b8;
      --accent: #6c8cff;
      --accent-hover: #8aa4ff;
      --warn-bg: #2a1d14;
      --warn-border: #b86a2a;
      --warn-text: #ffd6a5;
      --ok: #3ddc97;
      --off: #8a94a6;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans KR", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
    }}
    .wrap {{
      max-width: 880px;
      margin: 0 auto;
      padding: 24px 16px 64px;
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 1.55rem;
    }}
    .subtitle {{
      color: var(--muted);
      margin: 0 0 18px;
      font-size: 0.95rem;
    }}
    .notice {{
      background: var(--warn-bg);
      border: 1px solid var(--warn-border);
      color: var(--warn-text);
      border-radius: 12px;
      padding: 14px 16px;
      margin-bottom: 18px;
      font-size: 0.9rem;
    }}
    .notice strong {{ display: block; margin-bottom: 6px; font-size: 0.95rem; }}
    .notice ul {{ margin: 6px 0 0 18px; padding: 0; }}
    .panel {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px;
      margin-bottom: 16px;
    }}
    .row {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }}
    input[type="url"] {{
      flex: 1 1 360px;
      background: #0c0e14;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 11px 13px;
      font-size: 0.95rem;
    }}
    input[type="url"]:focus {{
      outline: none;
      border-color: var(--accent);
    }}
    button {{
      background: var(--accent);
      color: #0b0e17;
      font-weight: 700;
      border: none;
      border-radius: 8px;
      padding: 11px 16px;
      cursor: pointer;
      font-size: 0.92rem;
    }}
    button:hover:not(:disabled) {{ background: var(--accent-hover); }}
    button:disabled {{ opacity: 0.45; cursor: not-allowed; }}
    button.secondary {{
      background: #232838;
      color: var(--text);
      border: 1px solid var(--border);
    }}
    button.secondary:hover:not(:disabled) {{ background: #2d3449; }}
    .status {{
      margin-top: 10px;
      font-size: 0.9rem;
      color: var(--muted);
    }}
    .status.error {{ color: #ff7b7b; }}
    .hidden {{ display: none; }}
    .profile-head {{
      display: flex;
      gap: 16px;
      align-items: flex-start;
      flex-wrap: wrap;
    }}
    .cover {{
      width: 110px;
      height: 110px;
      border-radius: 10px;
      object-fit: cover;
      background: #0c0e14;
      border: 1px solid var(--border);
    }}
    .badges {{
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
      margin-top: 8px;
    }}
    .badge {{
      font-size: 0.78rem;
      padding: 3px 8px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: #10131c;
      color: var(--muted);
    }}
    .badge.ok {{ border-color: #236b4d; color: var(--ok); }}
    .badge.off {{ color: var(--off); }}
    .tags {{
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
      margin-top: 8px;
    }}
    .tag {{
      font-size: 0.78rem;
      color: #b7c5ff;
      background: #1d243b;
      padding: 2px 8px;
      border-radius: 6px;
    }}
    .section-title {{
      font-size: 0.95rem;
      font-weight: 700;
      margin: 16px 0 8px;
    }}
    .lb-item {{
      display: flex;
      gap: 10px;
      align-items: flex-start;
      padding: 10px 12px;
      border: 1px solid var(--border);
      border-radius: 8px;
      margin-bottom: 8px;
      background: #12151e;
    }}
    .lb-meta {{ font-size: 0.82rem; color: var(--muted); }}
    .checks {{
      display: flex;
      flex-direction: column;
      gap: 8px;
      margin: 10px 0 14px;
      font-size: 0.9rem;
    }}
    .ack-box {{
      display: flex;
      gap: 10px;
      align-items: flex-start;
      background: #1e1913;
      border: 1px solid var(--warn-border);
      border-radius: 8px;
      padding: 12px;
      margin: 14px 0;
      font-size: 0.88rem;
      color: var(--warn-text);
    }}
    .export-grid {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }}
    pre.preview-box {{
      background: #0c0e14;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      max-height: 220px;
      overflow: auto;
      white-space: pre-wrap;
      font-size: 0.84rem;
      color: #cfd6e6;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>zeta-to-risu <small style="font-weight:400;color:var(--muted)">v{__version__}</small></h1>
    <p class="subtitle">공개된 제타(zeta-ai.io) 캐릭터 URL의 공개 정보만 RisuAI · RisuNest 호환 포맷(.charx / .png / .json / 로어북)으로 변환합니다.</p>

    <div class="notice">
      <strong>저작권 준수 및 법적 책임 고지</strong>
      본 도구는 인증·비공개 설정·보안 조치를 우회하지 않으며, 일반 방문자에게 이미 공개 노출된 정보만 단일 URL 단위로 로컬 변환합니다.
      <ul>
        <li>본인이 제작한 캐릭터의 개인 백업·이전 또는 저작권법상 허용되는 범위 내에서만 사용하시기 바랍니다.</li>
        <li>타인의 캐릭터 설정·로어북·이미지를 원작자 허락 없이 재배포하거나 영리적으로 이용하지 마십시오.</li>
        <li>본 도구의 사용 및 변환 결과물의 보관·활용에 따른 모든 법적 책임은 사용자 본인에게 있습니다.</li>
      </ul>
    </div>

    <div class="panel">
      <div class="row">
        <input id="urlInput" type="url" placeholder="https://zeta-ai.io/ko/plots/<UUID>/profile" />
        <button id="fetchBtn">공개 정보 불러오기</button>
      </div>
      <div id="status" class="status">제타 캐릭터 공개 프로필 URL을 붙여넣어 주세요.</div>
    </div>

    <div id="resultPanel" class="panel hidden">
      <div class="profile-head">
        <img id="coverImg" class="cover hidden" alt="cover" />
        <div style="flex:1;min-width:220px;">
          <h2 id="plotName" style="margin:0 0 4px;font-size:1.25rem;"></h2>
          <div id="creatorLine" style="font-size:0.88rem;color:var(--muted);"></div>
          <p id="shortDesc" style="margin:8px 0 0;font-size:0.92rem;"></p>
          <div id="badges" class="badges"></div>
          <div id="tags" class="tags"></div>
        </div>
      </div>

      <div class="section-title">공개 텍스트 미리보기</div>
      <pre id="descPreview" class="preview-box"></pre>

      <div class="section-title">연결된 공개 로어북 선택</div>
      <div id="lorebookList"></div>

      <div class="section-title">변환 옵션</div>
      <div class="checks">
        <label><input type="checkbox" id="optChatProfiles" checked /> 추천 유저 페르소나(chatProfiles) 설명 포함</label>
        <label><input type="checkbox" id="optFolderLbs" checked /> 여러 로어북을 RisuAI/RisuNest 네이티브 폴더로 정리</label>
        <label><input type="checkbox" id="optReplaceGuest" /> 본문 내 <code>Guest</code> 표기를 <code>{{{{user}}}}</code>로 치환</label>
        <label><input type="checkbox" id="optIncludeImage" checked /> 공개 대표 이미지 포함 (.charx / .png)</label>
        <label><input type="checkbox" id="optExtraImages" /> 등장인물 추가 공개 이미지 포함 (.charx — x-risu-asset 에셋 갤러리)</label>
      </div>

      <label class="ack-box">
        <input type="checkbox" id="legalAck" />
        <span>원작자의 저작권을 준수하며, 변환된 파일의 사용·보관·배포에 따른 모든 법적 책임은 사용자 본인에게 있음을 확인합니다.</span>
      </label>

      <div class="export-grid">
        <button class="expBtn" data-fmt="charx" disabled>.charx 다운로드 (RisuAI·RisuNest 권장)</button>
        <button class="expBtn secondary" data-fmt="png" disabled>.png 카드 다운로드 (CCv3+V2)</button>
        <button class="expBtn secondary" data-fmt="json" disabled>.json 다운로드 (CCv3)</button>
        <button class="expBtn secondary" data-fmt="lorebook" disabled>로어북 단독 .json (Risu 네이티브)</button>
      </div>
    </div>
  </div>

  <script>
    const urlInput = document.getElementById('urlInput');
    const fetchBtn = document.getElementById('fetchBtn');
    const statusEl = document.getElementById('status');
    const resultPanel = document.getElementById('resultPanel');
    const legalAck = document.getElementById('legalAck');
    const expBtns = Array.from(document.querySelectorAll('.expBtn'));
    let currentUrl = '';

    function setStatus(msg, isError = false) {{
      statusEl.textContent = msg;
      statusEl.className = isError ? 'status error' : 'status';
    }}

    function syncExportButtons() {{
      const enabled = Boolean(currentUrl) && legalAck.checked;
      expBtns.forEach(b => b.disabled = !enabled);
    }}
    legalAck.addEventListener('change', syncExportButtons);

    function addBadge(parent, label, ok) {{
      const s = document.createElement('span');
      s.className = 'badge ' + (ok ? 'ok' : 'off');
      s.textContent = label;
      parent.appendChild(s);
    }}

    fetchBtn.addEventListener('click', async () => {{
      const url = urlInput.value.trim();
      if (!url) {{
        setStatus('URL을 입력해 주세요.', true);
        return;
      }}
      fetchBtn.disabled = true;
      setStatus('공개 페이지 정보를 불러오는 중...');
      resultPanel.classList.add('hidden');
      try {{
        const res = await fetch('/api/preview', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify({{ url }})
        }});
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || '불러오기 실패');

        currentUrl = data.source_url;
        document.getElementById('plotName').textContent = data.name;
        const creatorBits = [];
        if (data.creator_name) creatorBits.push(data.creator_name);
        if (data.creator_username) creatorBits.push('@' + data.creator_username);
        document.getElementById('creatorLine').textContent =
          (creatorBits.length ? '제작자: ' + creatorBits.join(' ') + ' · ' : '') +
          '인트로 ' + data.intro_count + '개 · 등장인물 ' + data.characters.length + '명';
        document.getElementById('shortDesc').textContent = data.short_description || '';

        const cover = document.getElementById('coverImg');
        if (data.cover_image_url) {{
          cover.src = data.cover_image_url;
          cover.classList.remove('hidden');
        }} else {{
          cover.classList.add('hidden');
        }}

        const badges = document.getElementById('badges');
        badges.innerHTML = '';
        const f = data.public_flags || {{}};
        addBadge(badges, f.isAboutPublic ? '소개글 공개' : '소개글 없음/비공개', f.isAboutPublic);
        addBadge(badges, f.isLongDescriptionPublic ? '상세설명 공개' : '상세설명 비공개', f.isLongDescriptionPublic);
        addBadge(badges, f.isExampleConversationPublic ? '예시대화 공개' : '예시대화 비공개', f.isExampleConversationPublic);

        const tags = document.getElementById('tags');
        tags.innerHTML = '';
        (data.hashtags || []).forEach(t => {{
          const el = document.createElement('span');
          el.className = 'tag';
          el.textContent = '#' + t;
          tags.appendChild(el);
        }});

        const previewParts = [];
        if (data.about_texts && data.about_texts.length) {{
          previewParts.push('[공개 소개글]\\n' + data.about_texts.join('\\n\\n'));
        }} else if (data.long_description) {{
          previewParts.push('[공개 상세설명]\\n' + data.long_description);
        }}
        if (data.characters && data.characters.length) {{
          previewParts.push(
            '[공개 등장인물]\\n' +
            data.characters.map(c => '- ' + c.name + (c.description ? ': ' + c.description : ' (설명 비공개)')).join('\\n')
          );
        }}
        document.getElementById('descPreview').textContent =
          previewParts.join('\\n\\n') || '(공개된 상세 설명이 없습니다)';

        const lbList = document.getElementById('lorebookList');
        lbList.innerHTML = '';
        if (!data.lorebooks || !data.lorebooks.length) {{
          const p = document.createElement('div');
          p.className = 'lb-meta';
          p.textContent = '연결된 공개 로어북이 없습니다.';
          lbList.appendChild(p);
        }} else {{
          data.lorebooks.forEach(lb => {{
            const label = document.createElement('label');
            label.className = 'lb-item';
            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.className = 'lbCheck';
            cb.value = lb.id;
            cb.checked = !lb.blacklisted;
            const info = document.createElement('div');
            const title = document.createElement('div');
            title.style.fontWeight = '600';
            title.textContent = lb.title + ' (' + lb.item_count + '개 항목)';
            const meta = document.createElement('div');
            meta.className = 'lb-meta';
            meta.textContent =
              (lb.is_sharing_enabled ? '[공유 허용]' : '[플롯 전용]') +
              (lb.creator_username ? ' @' + lb.creator_username : '') +
              (lb.description ? ' — ' + lb.description : '');
            info.appendChild(title);
            info.appendChild(meta);
            label.appendChild(cb);
            label.appendChild(info);
            lbList.appendChild(label);
          }});
        }}

        resultPanel.classList.remove('hidden');
        syncExportButtons();
        setStatus('공개 정보를 불러왔습니다. 아래 고지 확인 후 원하는 포맷으로 다운로드하세요.');
      }} catch (err) {{
        setStatus(err.message || String(err), true);
      }} finally {{
        fetchBtn.disabled = false;
      }}
    }});

    expBtns.forEach(btn => {{
      btn.addEventListener('click', async () => {{
        if (!legalAck.checked) return;
        const fmt = btn.dataset.fmt;
        const selectedIds = Array.from(document.querySelectorAll('.lbCheck:checked')).map(c => c.value);
        setStatus(fmt.toUpperCase() + ' 파일을 생성하는 중...');
        expBtns.forEach(b => b.disabled = true);
        try {{
          const res = await fetch('/api/export', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{
              url: currentUrl,
              format: fmt,
              selected_lorebook_ids: selectedIds,
              include_chat_profiles: document.getElementById('optChatProfiles').checked,
              group_lorebooks_in_folders: document.getElementById('optFolderLbs').checked,
              replace_guest_placeholder: document.getElementById('optReplaceGuest').checked,
              include_image: document.getElementById('optIncludeImage').checked,
              include_extra_images: document.getElementById('optExtraImages').checked
            }})
          }});
          if (!res.ok) {{
            const err = await res.json().catch(() => ({{}}));
            throw new Error(err.error || '내보내기 실패');
          }}
          const blob = await res.blob();
          const disp = res.headers.get('Content-Disposition') || '';
          const match = disp.match(/filename\\*=UTF-8''([^;]+)/i);
          const filename = match ? decodeURIComponent(match[1]) : ('zeta_export.' + fmt);
          const a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = filename;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(a.href), 5000);
          setStatus('다운로드 완료: ' + filename);
        }} catch (err) {{
          setStatus(err.message || String(err), true);
        }} finally {{
          syncExportButtons();
        }}
      }});
    }});
  </script>
</body>
</html>
"""


class _RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0 or length > 1024 * 1024:
            raise ValueError("요청 본문이 비어 있거나 너무 큽니다.")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON 객체 요청이 필요합니다.")
        return data

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            body = INDEX_HTML.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if self.path == "/api/preview":
            url = str(body.get("url") or "")
            try:
                plot = fetch_and_parse_zeta_url(url)
            except ZetaParseError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, plot.to_summary_dict())
            return

        if self.path == "/api/export":
            url = str(body.get("url") or "")
            fmt = str(body.get("format") or "charx").lower()
            raw_ids = body.get("selected_lorebook_ids")
            selected_ids = set(str(x) for x in raw_ids) if isinstance(raw_ids, list) else None

            try:
                plot = fetch_and_parse_zeta_url(url)
                opts = ExportOptions(
                    convert=ConvertOptions(
                        include_lorebooks=(selected_ids is None or len(selected_ids) > 0),
                        selected_lorebook_ids=selected_ids,
                        include_chat_profiles=bool(body.get("include_chat_profiles", True)),
                        group_lorebooks_in_folders=bool(body.get("group_lorebooks_in_folders", True)),
                        replace_guest_placeholder=bool(body.get("replace_guest_placeholder", False)),
                    ),
                    include_image=bool(body.get("include_image", True)),
                    include_extra_images=bool(body.get("include_extra_images", False)),
                )
                stem = sanitize_filename(plot.name, fallback=plot.plot_id or "zeta_character")
                if fmt == "charx":
                    blob = export_charx_bytes(plot, opts)
                    filename = f"{stem}.charx"
                    ctype = "application/octet-stream"
                elif fmt == "png":
                    blob, _ = export_png_bytes(plot, opts)
                    filename = f"{stem}.png"
                    ctype = "image/png"
                elif fmt == "json":
                    blob = export_json_bytes(plot, opts)
                    filename = f"{stem}.card.v3.json"
                    ctype = "application/json; charset=utf-8"
                elif fmt == "lorebook":
                    blob = export_lorebook_bytes(plot, opts)
                    filename = f"{stem}.lorebook.json"
                    ctype = "application/json; charset=utf-8"
                else:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"지원하지 않는 포맷: {fmt}"})
                    return
            except ZetaParseError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return

            encoded_name = urllib.parse.quote(filename)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{encoded_name}")
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def serve_web_ui(host: str = "127.0.0.1", port: int = 8080) -> None:
    """Launch the local Web UI server bound to localhost."""
    print(LEGAL_NOTICE_KO)
    print(f"\n[zeta-to-risu] 로컬 웹 UI 시작: http://{host}:{port}")
    print("종료하려면 Ctrl+C를 누르세요.")
    server = ThreadingHTTPServer((host, port), _RequestHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 종료합니다.")
    finally:
        server.server_close()
