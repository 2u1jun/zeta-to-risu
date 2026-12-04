"""Desktop GUI application for zeta-to-risu (Windows .exe & cross-platform Tkinter UI)."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from . import __version__
from .converter import ConvertOptions, build_character_card_v3
from .exporter import (
    ExportOptions,
    download_public_image,
    export_charx_bytes,
    export_json_bytes,
    export_lorebook_bytes,
    export_png_bytes,
    sanitize_filename,
    write_exports,
)
from .parser import ZetaParseError, ZetaPlot, fetch_and_parse_zeta_url

# Color palette (modern dark slate theme matching web UI)
BG_MAIN = "#0f1117"
BG_CARD = "#171a23"
BG_INPUT = "#0c0e14"
BG_WARN = "#2a1d14"
BORDER = "#2a3040"
BORDER_WARN = "#b86a2a"
TEXT_MAIN = "#e8ecf4"
TEXT_MUTED = "#98a2b8"
TEXT_WARN = "#ffd6a5"
ACCENT = "#6c8cff"
ACCENT_HOVER = "#8aa4ff"
OK_COLOR = "#3ddc97"
ERR_COLOR = "#ff7b7b"


def resolve_resource_path(relative_path: str) -> Path:
    """Resolve bundled asset path both from source tree and inside PyInstaller onefile."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative_path
    return Path(__file__).resolve().parents[2] / relative_path


def build_preview_text(plot: ZetaPlot, replace_guest: bool = False) -> str:
    """Build a readable preview of public character description and intro greeting."""
    card = build_character_card_v3(
        plot,
        ConvertOptions(
            include_lorebooks=False,
            include_chat_profiles=True,
            replace_guest_placeholder=replace_guest,
        ),
    )
    data = card["data"]
    parts: list[str] = []
    if data.get("description"):
        parts.append(data["description"])
    if data.get("first_mes"):
        parts.append("========== 첫 인트로 (first_mes) ==========\n" + data["first_mes"])
    if data.get("alternate_greetings"):
        parts.append(f"(추가 대체 인트로 {len(data['alternate_greetings'])}개 포함)")
    return "\n\n".join(parts).strip() or "(공개된 상세 설명이 없습니다)"


def default_selected_lorebook_ids(plot: ZetaPlot) -> set[str]:
    """Return IDs of non-blacklisted public lorebooks selected by default."""
    return {lb.id for lb in plot.lorebooks if not lb.blacklisted}


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _open_folder_in_explorer(path: Path) -> None:
    target = path if path.is_dir() else path.parent
    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
    except Exception:
        pass


def launch_gui(initial_url: str = "") -> None:
    """Launch the standalone desktop Tkinter GUI."""
    _enable_windows_dpi_awareness()

    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    font_family = "Malgun Gothic" if sys.platform == "win32" else "TkDefaultFont"

    root = tk.Tk()
    root.title(f"zeta-to-risu v{__version__} — 제타 공개 URL → RisuAI / RisuNest 변환기")
    root.geometry("940x800")
    root.minsize(840, 720)
    root.configure(bg=BG_MAIN)

    ico_path = resolve_resource_path("assets/icon.ico")
    if ico_path.exists() and sys.platform == "win32":
        try:
            root.iconbitmap(default=str(ico_path))
        except Exception:
            pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(".", background=BG_MAIN, foreground=TEXT_MAIN, font=(font_family, 10))
    style.configure("TFrame", background=BG_MAIN)
    style.configure("Card.TFrame", background=BG_CARD)
    style.configure("TLabel", background=BG_MAIN, foreground=TEXT_MAIN, font=(font_family, 10))
    style.configure("Card.TLabel", background=BG_CARD, foreground=TEXT_MAIN, font=(font_family, 10))
    style.configure("Muted.TLabel", background=BG_CARD, foreground=TEXT_MUTED, font=(font_family, 9))
    style.configure("Title.TLabel", background=BG_MAIN, foreground=TEXT_MAIN, font=(font_family, 15, "bold"))
    style.configure("SubTitle.TLabel", background=BG_MAIN, foreground=TEXT_MUTED, font=(font_family, 9))
    style.configure("CardTitle.TLabel", background=BG_CARD, foreground=TEXT_MAIN, font=(font_family, 12, "bold"))

    style.configure(
        "Accent.TButton",
        background=ACCENT,
        foreground="#0b0e17",
        bordercolor=ACCENT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        focuscolor=ACCENT,
        font=(font_family, 10, "bold"),
        padding=(14, 7),
        borderwidth=0,
    )
    style.map(
        "Accent.TButton",
        background=[("active", ACCENT_HOVER), ("disabled", "#2b3248")],
        bordercolor=[("active", ACCENT_HOVER), ("disabled", "#2b3248")],
        foreground=[("disabled", "#6d7691")],
    )

    style.configure(
        "Secondary.TButton",
        background="#232838",
        foreground=TEXT_MAIN,
        bordercolor=BORDER,
        lightcolor="#232838",
        darkcolor="#232838",
        focuscolor="#232838",
        font=(font_family, 9, "bold"),
        padding=(11, 6),
        borderwidth=1,
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#2f364d"), ("disabled", "#1b1f2b")],
        foreground=[("disabled", "#5e667c")],
    )

    style.configure(
        "Small.TButton",
        background="#232838",
        foreground=TEXT_MAIN,
        bordercolor=BORDER,
        lightcolor="#232838",
        darkcolor="#232838",
        focuscolor="#232838",
        font=(font_family, 8),
        padding=(8, 4),
        borderwidth=1,
    )
    style.map("Small.TButton", background=[("active", "#313952")])

    style.configure(
        "Card.TCheckbutton",
        background=BG_CARD,
        foreground=TEXT_MAIN,
        indicatorbackground=BG_INPUT,
        indicatorforeground=ACCENT,
        focuscolor=BG_CARD,
        font=(font_family, 9),
    )
    style.map("Card.TCheckbutton", background=[("active", BG_CARD)])

    style.configure(
        "TNotebook",
        background=BG_CARD,
        bordercolor=BORDER,
        lightcolor=BG_CARD,
        darkcolor=BG_CARD,
        borderwidth=1,
    )
    style.configure(
        "TNotebook.Tab",
        background="#1d2230",
        foreground=TEXT_MUTED,
        bordercolor=BORDER,
        lightcolor="#1d2230",
        darkcolor="#1d2230",
        focuscolor="#2a3247",
        padding=(14, 6),
        font=(font_family, 9, "bold"),
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", "#2a3247")],
        foreground=[("selected", TEXT_MAIN)],
    )
    style.configure(
        "Vertical.TScrollbar",
        troughcolor=BG_INPUT,
        background="#2c3347",
        bordercolor=BG_INPUT,
        lightcolor="#2c3347",
        darkcolor="#2c3347",
        arrowcolor=TEXT_MUTED,
    )
    style.configure(
        "Horizontal.TProgressbar",
        troughcolor=BG_INPUT,
        background=ACCENT,
        bordercolor=BG_INPUT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        borderwidth=0,
        thickness=6,
    )

    # Application state
    state: dict[str, Any] = {
        "plot": None,
        "busy": False,
        "lb_vars": {},  # lorebook_id -> tk.BooleanVar
        "cover_photo": None,  # keep GC reference for PhotoImage
        "last_saved_path": None,
    }

    container = ttk.Frame(root, padding=(16, 14))
    container.pack(fill="both", expand=True)

    # ── Header ──
    header = ttk.Frame(container)
    header.pack(fill="x", pady=(0, 8))
    ttk.Label(header, text=f"zeta-to-risu v{__version__}", style="Title.TLabel").pack(side="left")
    ttk.Label(
        header,
        text="  공개 제타 URL → RisuAI / RisuNest (.charx · .png · .json · 로어북) 변환기",
        style="SubTitle.TLabel",
    ).pack(side="left", pady=(4, 0))

    # ── Legal Notice Banner ──
    notice_box = tk.Frame(
        container,
        bg=BG_WARN,
        highlightbackground=BORDER_WARN,
        highlightthickness=1,
        padx=12,
        pady=9,
    )
    notice_box.pack(fill="x", pady=(0, 10))
    tk.Label(
        notice_box,
        text="저작권 준수 및 법적 책임 고지",
        bg=BG_WARN,
        fg=TEXT_WARN,
        font=(font_family, 9, "bold"),
        anchor="w",
    ).pack(fill="x")
    tk.Label(
        notice_box,
        text=(
            "• 공개된 제타 페이지에 이미 노출된 공개 정보만 보안 우회 없이 로컬 변환합니다. (비공개 설정·인증 경로 접근 불가)\n"
            "• 저작권을 준수하여 본인 캐릭터 백업·사적 이용 범위 내에서 사용하시고, 타인 저작물의 무단 재배포를 금지합니다.\n"
            "• 본 도구 사용 및 변환 결과물의 보관·활용에 따른 모든 법적 책임은 사용자 본인에게 있습니다."
        ),
        bg=BG_WARN,
        fg=TEXT_WARN,
        font=(font_family, 8),
        justify="left",
        anchor="w",
    ).pack(fill="x", pady=(2, 0))

    # ── URL Input Card ──
    url_card = tk.Frame(
        container, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=10
    )
    url_card.pack(fill="x", pady=(0, 10))

    url_row = tk.Frame(url_card, bg=BG_CARD)
    url_row.pack(fill="x")

    url_var = tk.StringVar(value=initial_url)
    url_entry = tk.Entry(
        url_row,
        textvariable=url_var,
        bg=BG_INPUT,
        fg=TEXT_MAIN,
        insertbackground=TEXT_MAIN,
        relief="flat",
        highlightbackground=BORDER,
        highlightcolor=ACCENT,
        highlightthickness=1,
        font=(font_family, 10),
    )
    url_entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))

    def on_paste() -> None:
        try:
            clip = root.clipboard_get().strip()
            if clip:
                url_var.set(clip)
        except Exception:
            pass

    paste_btn = ttk.Button(url_row, text="붙여넣기", style="Secondary.TButton", command=on_paste)
    paste_btn.pack(side="left", padx=(0, 6))

    fetch_btn = ttk.Button(url_row, text="공개 정보 불러오기", style="Accent.TButton")
    fetch_btn.pack(side="left")

    tk.Label(
        url_card,
        text="예시: https://zeta-ai.io/ko/plots/<UUID>/profile",
        bg=BG_CARD,
        fg=TEXT_MUTED,
        font=(font_family, 8),
        anchor="w",
    ).pack(fill="x", pady=(5, 0))

    # ── Status Bar & Export Footer (packed bottom-first so always visible at any height) ──
    status_row = tk.Frame(container, bg=BG_MAIN, pady=4)
    status_row.pack(side="bottom", fill="x")

    footer_card = tk.Frame(
        container, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=9
    )
    footer_card.pack(side="bottom", fill="x", pady=(8, 2))

    # ── Main Content Card (Profile + Tabs) ──
    main_card = tk.Frame(
        container, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=10
    )
    main_card.pack(side="top", fill="both", expand=True)

    # Profile header inside main_card
    profile_row = tk.Frame(main_card, bg=BG_CARD)
    profile_row.pack(fill="x", pady=(0, 8))

    cover_label = tk.Label(
        profile_row,
        text="이미지\n없음",
        bg=BG_INPUT,
        fg=TEXT_MUTED,
        width=13,
        height=6,
        font=(font_family, 8),
        highlightbackground=BORDER,
        highlightthickness=1,
    )
    cover_label.pack(side="left", padx=(0, 12))

    info_col = tk.Frame(profile_row, bg=BG_CARD)
    info_col.pack(side="left", fill="both", expand=True)

    title_label = ttk.Label(info_col, text="URL을 입력하고 [공개 정보 불러오기]를 눌러주세요.", style="CardTitle.TLabel")
    title_label.pack(anchor="w")

    meta_label = ttk.Label(info_col, text="", style="Muted.TLabel")
    meta_label.pack(anchor="w", pady=(2, 0))

    short_desc_label = tk.Label(
        info_col,
        text="",
        bg=BG_CARD,
        fg=TEXT_MAIN,
        font=(font_family, 9),
        justify="left",
        anchor="w",
        wraplength=680,
    )
    short_desc_label.pack(fill="x", pady=(4, 0))

    flags_label = tk.Label(
        info_col,
        text="",
        bg=BG_CARD,
        fg=OK_COLOR,
        font=(font_family, 8),
        anchor="w",
    )
    flags_label.pack(fill="x", pady=(4, 0))

    # Notebook (Lorebooks tab + Preview tab)
    notebook = ttk.Notebook(main_card)
    notebook.pack(fill="both", expand=True)

    # Tab 1: Lorebooks
    lb_tab = tk.Frame(notebook, bg=BG_CARD)
    notebook.add(lb_tab, text="연결된 공개 로어북 (0)")

    lb_toolbar = tk.Frame(lb_tab, bg=BG_CARD, pady=6)
    lb_toolbar.pack(fill="x")

    def select_all_lbs(mode: str) -> None:
        plot: ZetaPlot | None = state["plot"]
        if not plot:
            return
        for lb in plot.lorebooks:
            var = state["lb_vars"].get(lb.id)
            if var is None:
                continue
            if mode == "all":
                var.set(True)
            elif mode == "none":
                var.set(False)
            elif mode == "shared":
                var.set(lb.is_sharing_enabled and not lb.blacklisted)

    ttk.Button(lb_toolbar, text="전체 선택", style="Small.TButton", command=lambda: select_all_lbs("all")).pack(side="left", padx=(0, 6))
    ttk.Button(lb_toolbar, text="전체 해제", style="Small.TButton", command=lambda: select_all_lbs("none")).pack(side="left", padx=(0, 6))
    ttk.Button(lb_toolbar, text="공유 허용만 선택", style="Small.TButton", command=lambda: select_all_lbs("shared")).pack(side="left")

    lb_canvas_wrap = tk.Frame(lb_tab, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1)
    lb_canvas_wrap.pack(fill="both", expand=True)

    lb_canvas = tk.Canvas(lb_canvas_wrap, bg=BG_INPUT, highlightthickness=0, height=160)
    lb_scroll = ttk.Scrollbar(lb_canvas_wrap, orient="vertical", command=lb_canvas.yview)
    lb_inner = tk.Frame(lb_canvas, bg=BG_INPUT)
    lb_window = lb_canvas.create_window((0, 0), window=lb_inner, anchor="nw")
    lb_canvas.configure(yscrollcommand=lb_scroll.set)

    lb_scroll.pack(side="right", fill="y")
    lb_canvas.pack(side="left", fill="both", expand=True)

    def _on_lb_configure(_event: Any) -> None:
        lb_canvas.configure(scrollregion=lb_canvas.bbox("all"))

    def _on_canvas_resize(event: Any) -> None:
        lb_canvas.itemconfigure(lb_window, width=event.width)

    lb_inner.bind("<Configure>", _on_lb_configure)
    lb_canvas.bind("<Configure>", _on_canvas_resize)

    def _on_mousewheel(event: Any) -> None:
        if lb_canvas.winfo_height() > 0:
            delta = -1 * int(event.delta / 120) if event.delta else 0
            if delta:
                lb_canvas.yview_scroll(delta, "units")

    lb_canvas.bind("<Enter>", lambda _e: lb_canvas.bind_all("<MouseWheel>", _on_mousewheel))
    lb_canvas.bind("<Leave>", lambda _e: lb_canvas.unbind_all("<MouseWheel>"))

    # Tab 2: Preview text
    preview_tab = tk.Frame(notebook, bg=BG_CARD, pady=6)
    notebook.add(preview_tab, text="공개 설명·인트로 미리보기")

    preview_text = scrolledtext.ScrolledText(
        preview_tab,
        wrap="word",
        height=9,
        bg=BG_INPUT,
        fg="#cfd6e6",
        insertbackground=TEXT_MAIN,
        relief="flat",
        font=(font_family, 9),
        padx=10,
        pady=8,
    )
    preview_text.pack(fill="both", expand=True)
    preview_text.configure(state="disabled")

    # ── Options & Export Footer Contents ──
    opt_row = tk.Frame(footer_card, bg=BG_CARD)
    opt_row.pack(fill="x", pady=(0, 8))

    opt_chat_profiles = tk.BooleanVar(value=True)
    opt_folder_lbs = tk.BooleanVar(value=True)
    opt_replace_guest = tk.BooleanVar(value=False)
    opt_include_image = tk.BooleanVar(value=True)
    opt_extra_images = tk.BooleanVar(value=False)

    ttk.Checkbutton(
        opt_row, text="유저 페르소나 포함", variable=opt_chat_profiles, style="Card.TCheckbutton"
    ).pack(side="left", padx=(0, 12))
    ttk.Checkbutton(
        opt_row, text="로어북 폴더 정리", variable=opt_folder_lbs, style="Card.TCheckbutton"
    ).pack(side="left", padx=(0, 12))
    ttk.Checkbutton(
        opt_row,
        text="Guest → {{user}}",
        variable=opt_replace_guest,
        style="Card.TCheckbutton",
        command=lambda: _refresh_preview_box(),
    ).pack(side="left", padx=(0, 12))
    ttk.Checkbutton(
        opt_row, text="대표 이미지 포함", variable=opt_include_image, style="Card.TCheckbutton"
    ).pack(side="left", padx=(0, 12))
    ttk.Checkbutton(
        opt_row, text="추가 에셋 포함 (.charx)", variable=opt_extra_images, style="Card.TCheckbutton"
    ).pack(side="left")

    # Mandatory Copyright Acknowledgment
    ack_frame = tk.Frame(
        footer_card, bg="#1e1913", highlightbackground=BORDER_WARN, highlightthickness=1, padx=8, pady=6
    )
    ack_frame.pack(fill="x", pady=(0, 10))
    legal_ack = tk.BooleanVar(value=False)
    ack_cb = tk.Checkbutton(
        ack_frame,
        text="원작자의 저작권을 준수하며, 변환된 파일의 사용·보관·배포에 따른 모든 법적 책임은 사용자 본인에게 있음을 확인합니다.",
        variable=legal_ack,
        bg="#1e1913",
        fg=TEXT_WARN,
        activebackground="#1e1913",
        activeforeground=TEXT_WARN,
        selectcolor="#0f1117",
        font=(font_family, 9, "bold"),
        anchor="w",
    )
    ack_cb.pack(fill="x")

    # Export Buttons
    btn_row = tk.Frame(footer_card, bg=BG_CARD)
    btn_row.pack(fill="x")

    export_buttons: list[ttk.Button] = []

    def sync_buttons() -> None:
        has_plot = state["plot"] is not None
        busy = state["busy"]
        can_export = has_plot and bool(legal_ack.get())
        fetch_btn.configure(state="disabled" if busy else "normal")
        for b in export_buttons:
            b.configure(state="normal" if (can_export and not busy) else "disabled")
        open_dir_btn.configure(state="normal" if state["last_saved_path"] else "disabled")

    legal_ack.trace_add("write", lambda *_a: sync_buttons())

    # Status bar contents
    status_var = tk.StringVar(value="준비 완료 — 제타 캐릭터 공개 URL을 입력해 주세요.")
    status_label = tk.Label(
        status_row,
        textvariable=status_var,
        bg=BG_MAIN,
        fg=TEXT_MUTED,
        font=(font_family, 9),
        anchor="w",
    )
    status_label.pack(side="left", fill="x", expand=True)

    progress = ttk.Progressbar(status_row, mode="indeterminate", length=140)
    progress.pack(side="right", padx=(8, 0))

    open_dir_btn = ttk.Button(
        status_row,
        text="저장 폴더 열기",
        style="Small.TButton",
        state="disabled",
        command=lambda: state["last_saved_path"] and _open_folder_in_explorer(state["last_saved_path"]),
    )
    open_dir_btn.pack(side="right", padx=(8, 0))

    def set_status(msg: str, color: str = TEXT_MUTED) -> None:
        status_var.set(msg)
        status_label.configure(fg=color)

    def set_busy(busy: bool, msg: str | None = None) -> None:
        state["busy"] = busy
        if busy:
            progress.start(12)
        else:
            progress.stop()
        if msg is not None:
            set_status(msg, TEXT_MUTED)
        sync_buttons()

    def _refresh_preview_box() -> None:
        plot: ZetaPlot | None = state["plot"]
        preview_text.configure(state="normal")
        preview_text.delete("1.0", "end")
        if plot:
            preview_text.insert("1.0", build_preview_text(plot, opt_replace_guest.get()))
        preview_text.configure(state="disabled")

    def _populate_plot(plot: ZetaPlot, cover_bytes: bytes | None) -> None:
        state["plot"] = plot
        title_label.configure(text=plot.name)

        creator_parts = []
        if plot.creator_name:
            creator_parts.append(plot.creator_name)
        if plot.creator_username:
            creator_parts.append(f"@{plot.creator_username}")
        creator_str = " ".join(creator_parts) if creator_parts else "알 수 없음"
        tags_str = " ".join(f"#{t}" for t in plot.hashtags[:8])
        meta_label.configure(
            text=f"원작자: {creator_str}  ·  등장인물 {len(plot.characters)}명  ·  인트로 {len(plot.intros)}개"
            + (f"  ·  {tags_str}" if tags_str else "")
        )
        short_desc_label.configure(text=plot.short_description or "(한 줄 소개 없음)")

        f = plot.public_flags
        flags_label.configure(
            text=(
                f"공개 상태: 소개글 [{'공개' if f.get('isAboutPublic') else '없음/비공개'}] · "
                f"상세설명 [{'공개' if f.get('isLongDescriptionPublic') else '비공개'}] · "
                f"예시대화 [{'공개' if f.get('isExampleConversationPublic') else '비공개'}]"
            )
        )

        # Cover thumbnail via Pillow if available
        state["cover_photo"] = None
        if cover_bytes:
            try:
                from PIL import Image, ImageTk  # type: ignore

                with Image.open(io.BytesIO(cover_bytes)) as im:
                    im.thumbnail((104, 104))
                    photo = ImageTk.PhotoImage(im)
                    state["cover_photo"] = photo
                    cover_label.configure(image=photo, text="", width=104, height=104)
            except Exception:
                cover_label.configure(image="", text="대표 이미지\n확인됨", width=13, height=6)
        else:
            cover_label.configure(image="", text="이미지\n없음", width=13, height=6)

        # Populate lorebooks list
        for child in lb_inner.winfo_children():
            child.destroy()
        state["lb_vars"] = {}
        default_ids = default_selected_lorebook_ids(plot)
        notebook.tab(lb_tab, text=f"연결된 공개 로어북 ({len(plot.lorebooks)})")

        if not plot.lorebooks:
            tk.Label(
                lb_inner,
                text="연결된 공개 로어북이 없습니다.",
                bg=BG_INPUT,
                fg=TEXT_MUTED,
                font=(font_family, 9),
                pady=16,
            ).pack(anchor="w", padx=12)
        else:
            for lb in plot.lorebooks:
                var = tk.BooleanVar(value=(lb.id in default_ids))
                state["lb_vars"][lb.id] = var
                item_count = len([it for it in lb.items if not it.blacklisted])
                share_tag = "[공유 허용]" if lb.is_sharing_enabled else "[플롯 전용]"
                row_f = tk.Frame(
                    lb_inner,
                    bg="#141824",
                    highlightbackground=BORDER,
                    highlightthickness=1,
                    padx=8,
                    pady=6,
                )
                row_f.pack(fill="x", padx=6, pady=4)
                cb = tk.Checkbutton(
                    row_f,
                    text=f"{lb.title} ({item_count}개 항목)  {share_tag}",
                    variable=var,
                    bg="#141824",
                    fg=TEXT_MAIN,
                    activebackground="#141824",
                    activeforeground=TEXT_MAIN,
                    selectcolor=BG_INPUT,
                    font=(font_family, 9, "bold"),
                    anchor="w",
                )
                cb.pack(fill="x")
                sub = []
                if lb.creator_username:
                    sub.append(f"@{lb.creator_username}")
                if lb.description:
                    sub.append(lb.description.replace("\n", " ")[:120])
                if sub:
                    tk.Label(
                        row_f,
                        text="   " + " — ".join(sub),
                        bg="#141824",
                        fg=TEXT_MUTED,
                        font=(font_family, 8),
                        anchor="w",
                        justify="left",
                    ).pack(fill="x")

        _refresh_preview_box()
        set_status(
            f"불러오기 완료: '{plot.name}' (로어북 {len(plot.lorebooks)}개) — 아래 저작권 확인 체크 후 저장하세요.",
            OK_COLOR,
        )
        sync_buttons()

    def on_fetch(_event: Any = None) -> None:
        url = url_var.get().strip()
        if not url:
            set_status("제타 캐릭터 공개 URL을 입력해 주세요.", ERR_COLOR)
            return
        if state["busy"]:
            return
        set_busy(True, "공개 제타 페이지 정보를 불러오는 중...")

        def worker() -> None:
            try:
                plot = fetch_and_parse_zeta_url(url)
                cover_bytes = None
                if plot.cover_image_url:
                    dl = download_public_image(plot.cover_image_url, timeout=10)
                    if dl is not None:
                        cover_bytes = dl[0]
            except ZetaParseError as exc:
                root.after(0, lambda m=str(exc): (set_busy(False), set_status(m, ERR_COLOR)))
                return
            except Exception as exc:
                root.after(
                    0,
                    lambda m=f"예기치 않은 오류: {exc}": (set_busy(False), set_status(m, ERR_COLOR)),
                )
                return

            def done() -> None:
                set_busy(False)
                _populate_plot(plot, cover_bytes)

            root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    fetch_btn.configure(command=on_fetch)
    url_entry.bind("<Return>", on_fetch)

    def _current_export_options() -> ExportOptions:
        selected_ids = {lid for lid, var in state["lb_vars"].items() if var.get()}
        return ExportOptions(
            convert=ConvertOptions(
                include_lorebooks=len(selected_ids) > 0,
                selected_lorebook_ids=selected_ids,
                include_chat_profiles=opt_chat_profiles.get(),
                replace_guest_placeholder=opt_replace_guest.get(),
                group_lorebooks_in_folders=opt_folder_lbs.get(),
            ),
            include_image=opt_include_image.get(),
            include_extra_images=opt_extra_images.get(),
        )

    def on_export(fmt: str) -> None:
        plot: ZetaPlot | None = state["plot"]
        if not plot or not legal_ack.get() or state["busy"]:
            return

        stem = sanitize_filename(plot.name, fallback=plot.plot_id or "zeta_character")
        opts = _current_export_options()

        if fmt == "all":
            folder = filedialog.askdirectory(title="전체 4종 파일을 저장할 폴더 선택")
            if not folder:
                return
            out_dir = Path(folder)
            set_busy(True, "전체 4종 파일 생성 중...")

            def worker_all() -> None:
                try:
                    paths = write_exports(plot, out_dir, "all", opts)
                except Exception as exc:
                    root.after(
                        0,
                        lambda m=f"저장 실패: {exc}": (
                            set_busy(False),
                            set_status(m, ERR_COLOR),
                            messagebox.showerror("저장 오류", m),
                        ),
                    )
                    return

                def done_all() -> None:
                    state["last_saved_path"] = out_dir
                    set_busy(False)
                    set_status(f"전체 {len(paths)}개 파일 저장 완료: {out_dir}", OK_COLOR)
                    messagebox.showinfo(
                        "저장 완료",
                        "다음 파일이 생성되었습니다:\n\n" + "\n".join(p.name for p in paths),
                    )

                root.after(0, done_all)

            threading.Thread(target=worker_all, daemon=True).start()
            return

        fmt_meta = {
            "charx": (f"{stem}.charx", ".charx", [("RisuAI/RisuNest CHARX (*.charx)", "*.charx")]),
            "png": (f"{stem}.png", ".png", [("Character Card PNG (*.png)", "*.png")]),
            "json": (f"{stem}.card.v3.json", ".json", [("CCv3 JSON (*.json)", "*.json")]),
            "lorebook": (f"{stem}.lorebook.json", ".json", [("RisuAI/RisuNest Lorebook (*.json)", "*.json")]),
        }
        default_name, default_ext, filetypes = fmt_meta[fmt]
        save_path_str = filedialog.asksaveasfilename(
            title="RisuAI 파일 저장",
            initialfile=default_name,
            defaultextension=default_ext,
            filetypes=filetypes + [("모든 파일", "*.*")],
        )
        if not save_path_str:
            return
        save_path = Path(save_path_str)
        set_busy(True, f"{fmt.upper()} 파일 생성 중...")

        def worker_single() -> None:
            try:
                if fmt == "charx":
                    blob = export_charx_bytes(plot, opts)
                elif fmt == "png":
                    blob, _ = export_png_bytes(plot, opts)
                elif fmt == "json":
                    blob = export_json_bytes(plot, opts)
                else:
                    blob = export_lorebook_bytes(plot, opts)
                save_path.write_bytes(blob)
            except Exception as exc:
                root.after(
                    0,
                    lambda m=f"저장 실패: {exc}": (
                        set_busy(False),
                        set_status(m, ERR_COLOR),
                        messagebox.showerror("저장 오류", m),
                    ),
                )
                return

            def done_single() -> None:
                state["last_saved_path"] = save_path
                set_busy(False)
                set_status(f"저장 완료: {save_path.name} ({save_path.stat().st_size:,} bytes)", OK_COLOR)

            root.after(0, done_single)

        threading.Thread(target=worker_single, daemon=True).start()

    for fmt_key, label_text, btn_style in [
        ("charx", ".charx 저장 (RisuAI·RisuNest 권장)", "Accent.TButton"),
        ("png", ".png 카드 저장", "Secondary.TButton"),
        ("json", ".json 저장 (CCv3)", "Secondary.TButton"),
        ("lorebook", "로어북 단독 저장", "Secondary.TButton"),
        ("all", "전체 4종 저장", "Secondary.TButton"),
    ]:
        btn = ttk.Button(
            btn_row,
            text=label_text,
            style=btn_style,
            state="disabled",
            command=lambda k=fmt_key: on_export(k),
        )
        btn.pack(side="left", padx=(0, 8))
        export_buttons.append(btn)

    sync_buttons()
    if initial_url:
        root.after(200, on_fetch)

    root.mainloop()
