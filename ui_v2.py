import tkinter as tk

import customtkinter as ctk


PALETTE = {
    "bg": "#0E1015",
    "card": "#161922",
    "card_border": "#262B38",
    "panel": "#10131A",
    "panel_border": "#2B3140",
    "btn": "#212633",
    "btn_hover": "#2B3242",
    "btn_border": "#343C4F",
    "primary": "#2F81F7",
    "primary_hover": "#1F6FEB",
    "primary_border": "#4493F8",
    "danger_disabled": "#1C2029",
    "text": "#F0F3F8",
    "muted": "#8E98AC",
    "dim": "#6B7488",
}


def build_ui_v2(app, app_name, video_task_options):
    """ACAN Studio Pro Dark Workspace UI.

    Clean two-column studio layout:
    - Compact top header bar with live status badge & quick shortcuts
    - Left scrollable workspace grouped by: Link Input -> Online Tasks -> Local Tools -> Environment
    - Right adaptive log console that scales with window height
    """
    app.grid_columnconfigure(0, weight=1)
    app.grid_rowconfigure(0, weight=1)

    app.content_frame = ctk.CTkFrame(app, fg_color=PALETTE["bg"], corner_radius=0)
    app.content_frame.grid(row=0, column=0, sticky="nsew")
    app.content_frame.grid_columnconfigure(0, weight=1)
    app.content_frame.grid_rowconfigure(1, weight=1)

    _build_header(app, app_name)
    _build_body(app, video_task_options)
    app._bind_main_scroll_widgets()


def _build_header(app, app_name):
    app.hero_frame = ctk.CTkFrame(
        app.content_frame,
        corner_radius=16,
        fg_color=PALETTE["card"],
        border_width=1,
        border_color=PALETTE["card_border"],
    )
    app.hero_frame.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 12))
    app.hero_frame.grid_columnconfigure(0, weight=1)

    left_info = ctk.CTkFrame(app.hero_frame, fg_color="transparent")
    left_info.grid(row=0, column=0, sticky="w", padx=18, pady=12)

    title_row = ctk.CTkFrame(left_info, fg_color="transparent")
    title_row.grid(row=0, column=0, sticky="w")

    app.hero_title_label = ctk.CTkLabel(
        title_row,
        text=app_name,
        font=ctk.CTkFont(size=22, weight="bold"),
        text_color="#FFFFFF",
        anchor="w",
    )
    app.hero_title_label.grid(row=0, column=0, sticky="w")

    app.hero_subtitle_label = ctk.CTkLabel(
        title_row,
        text="视频创作者素材工作台",
        font=ctk.CTkFont(size=13),
        text_color=PALETTE["muted"],
        anchor="w",
    )
    app.hero_subtitle_label.grid(row=0, column=1, sticky="w", padx=(12, 0), pady=(2, 0))

    app.hero_library_label = ctk.CTkLabel(
        left_info,
        text=f"素材库：{app._download_root()}",
        font=ctk.CTkFont(size=12),
        text_color=PALETTE["dim"],
        anchor="w",
    )
    app.hero_library_label.grid(row=1, column=0, sticky="w", pady=(2, 0))

    right_controls = ctk.CTkFrame(app.hero_frame, fg_color="transparent")
    right_controls.grid(row=0, column=1, sticky="e", padx=18, pady=12)

    app.status_label = ctk.CTkLabel(
        right_controls,
        text="准备就绪",
        font=ctk.CTkFont(size=12, weight="bold"),
        text_color="#C9D1D9",
        fg_color="#212633",
        corner_radius=10,
        padx=12,
        pady=5,
    )
    app.status_label.grid(row=0, column=0, padx=(0, 10))

    app.library_button = _button(right_controls, "打开素材库", app.open_library, width=102, height=32)
    app.library_button.grid(row=0, column=1, padx=(0, 8))

    app.settings_button = _button(right_controls, "设置", app.open_settings, width=76, height=32)
    app.settings_button.grid(row=0, column=2)


def _build_body(app, video_task_options):
    app.body_frame = ctk.CTkFrame(app.content_frame, fg_color="transparent")
    app.body_frame.grid(row=1, column=0, sticky="nsew", padx=20, pady=(0, 16))
    app.body_frame.grid_columnconfigure(0, weight=13, uniform="body")
    app.body_frame.grid_columnconfigure(1, weight=10, uniform="body")
    app.body_frame.grid_rowconfigure(0, weight=1)

    # Left column uses an internal canvas so small screens stay scrollable
    # while keeping the right-hand log console pinned to full window height.
    left_outer = ctk.CTkFrame(app.body_frame, fg_color="transparent")
    left_outer.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
    left_outer.grid_columnconfigure(0, weight=1)
    left_outer.grid_rowconfigure(0, weight=1)

    app.scroll_canvas = tk.Canvas(
        left_outer,
        highlightthickness=0,
        borderwidth=0,
        bg=PALETTE["bg"],
    )
    app.scroll_canvas.grid(row=0, column=0, sticky="nsew")

    app.scrollbar = ctk.CTkScrollbar(
        left_outer,
        orientation="vertical",
        command=app._scroll_canvas_yview,
        width=12,
    )
    app.scrollbar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
    app.scroll_canvas.configure(yscrollcommand=app.scrollbar.set)

    app.scrollable_frame = ctk.CTkFrame(app.scroll_canvas, fg_color=PALETTE["bg"])
    app.left_column = app.scrollable_frame
    app.content_window = app.scroll_canvas.create_window((0, 0), window=app.scrollable_frame, anchor="nw")
    app.left_column.grid_columnconfigure(0, weight=1)

    app.scroll_canvas.bind("<Configure>", app._on_scroll_canvas_configure)
    app.scrollable_frame.bind("<Configure>", app._on_scrollable_frame_configure)

    app.right_column = ctk.CTkFrame(app.body_frame, fg_color="transparent")
    app.right_column.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
    app.right_column.grid_columnconfigure(0, weight=1)
    app.right_column.grid_rowconfigure(0, weight=1)

    _build_link_card(app, video_task_options)
    _build_actions_card(app)
    _build_settings_card(app)
    _build_log_card(app)


def _build_link_card(app, video_task_options):
    app.main_frame = _card(app.left_column)
    app.main_frame.grid(row=0, column=0, sticky="ew", pady=(0, 12))
    app.main_frame.grid_columnconfigure(0, weight=1)

    header = ctk.CTkFrame(app.main_frame, fg_color="transparent")
    header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=16, pady=(14, 8))
    header.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        header,
        text="在线视频链接",
        font=ctk.CTkFont(size=15, weight="bold"),
        text_color=PALETTE["text"],
        anchor="w",
    ).grid(row=0, column=0, sticky="w")

    meta_row = ctk.CTkFrame(header, fg_color="transparent")
    meta_row.grid(row=0, column=1, sticky="e")

    app.platform_label = _badge_label(meta_row, "识别平台：等待粘贴链接")
    app.platform_label.grid(row=0, column=0, padx=(0, 6))

    app.content_type_label = _badge_label(meta_row, "类型：等待识别")
    app.content_type_label.grid(row=0, column=1)

    app.url_entry = ctk.CTkTextbox(
        app.main_frame,
        height=88,
        corner_radius=12,
        font=ctk.CTkFont(size=14),
        wrap="word",
        fg_color=PALETTE["panel"],
        border_width=1,
        border_color=PALETTE["panel_border"],
        text_color=PALETTE["text"],
    )
    app.url_entry.grid(row=1, column=0, sticky="ew", padx=(16, 10), pady=(0, 10))
    app.url_entry.bind("<KeyRelease>", app._update_platform_preview)

    btn_col = ctk.CTkFrame(app.main_frame, fg_color="transparent")
    btn_col.grid(row=1, column=1, sticky="ns", padx=(0, 16), pady=(0, 10))
    btn_col.grid_rowconfigure(0, weight=1)

    app.download_button = _primary_button(btn_col, "开始执行", app.download_video, width=124, height=48)
    app.download_button.grid(row=0, column=0, sticky="new", pady=(0, 6))

    app.clear_input_button = _button(btn_col, "清空链接", app.clear_input, width=124, height=32)
    app.clear_input_button.grid(row=1, column=0, sticky="sew")

    app.task_frame = ctk.CTkFrame(app.main_frame, fg_color="transparent")
    app.task_frame.grid(row=2, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))
    app.task_frame.grid_columnconfigure(1, weight=1)

    _muted_label(app.task_frame, "执行方式").grid(row=0, column=0, sticky="w", padx=(0, 10))
    app.task_menu = ctk.CTkOptionMenu(
        app.task_frame,
        values=video_task_options,
        variable=app.task_mode_var,
        height=32,
        fg_color=PALETTE["btn"],
        button_color="#2C3344",
        button_hover_color="#384156",
        dropdown_fg_color=PALETTE["card"],
        text_color=PALETTE["text"],
    )
    app.task_menu.grid(row=0, column=1, sticky="ew")

    app.progress_frame = _panel(app.main_frame)
    app.progress_frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 14))
    app.progress_frame.grid_columnconfigure(0, weight=1)

    app.progress_bar = ctk.CTkProgressBar(
        app.progress_frame,
        height=10,
        corner_radius=5,
        fg_color="#1D2230",
        progress_color=PALETTE["primary"],
    )
    app.progress_bar.grid(row=0, column=0, sticky="ew", padx=(12, 10), pady=(10, 4))
    app.progress_bar.set(0)

    app.cancel_button = _button(app.progress_frame, "停止任务", app.cancel_current_task, width=88, height=28)
    app.cancel_button.configure(state="disabled", fg_color=PALETTE["danger_disabled"], border_color="#2D3342")
    app.cancel_button.grid(row=0, column=1, rowspan=2, sticky="e", padx=(0, 10), pady=8)

    app.progress_label = _muted_label(app.progress_frame, "任务进度：等待开始")
    app.progress_label.grid(row=1, column=0, sticky="w", padx=(12, 10), pady=(0, 8))


def _build_actions_card(app):
    app.button_frame = _card(app.left_column)
    app.button_frame.grid(row=1, column=0, sticky="ew", pady=(0, 12))
    app.button_frame.grid_columnconfigure((0, 1, 2), weight=1, uniform="actions")

    # Group 1: Online link quick actions
    _section_title(app.button_frame, "在线链接快捷执行").grid(
        row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(14, 8)
    )

    app.download_shortcut_button = _task_button(app, "下载视频", "下载视频")
    app.download_shortcut_button.grid(row=1, column=0, sticky="ew", padx=(16, 5), pady=4)

    app.fix_shortcut_button = _task_button(app, "剪映兼容 MP4", "下载并修复")
    app.fix_shortcut_button.grid(row=1, column=1, sticky="ew", padx=5, pady=4)

    app.subtitle_shortcut_button = _task_button(app, "提取字幕", "提取字幕")
    app.subtitle_shortcut_button.grid(row=1, column=2, sticky="ew", padx=(5, 16), pady=4)

    app.ocr_shortcut_button = _task_button(app, "画面文字 OCR", "画面文字 OCR")
    app.ocr_shortcut_button.grid(row=2, column=0, sticky="ew", padx=(16, 5), pady=4)

    app.transcript_shortcut_button = _task_button(app, "音频转文字", "音频转文字")
    app.transcript_shortcut_button.grid(row=2, column=1, sticky="ew", padx=5, pady=4)

    app.full_shortcut_button = _primary_button(
        app.button_frame,
        "一键全流程（下载+修复+字幕+OCR+转写）",
        lambda: _run_task_mode(app, "下载 + 修复 + 字幕 + OCR + 音频转文字"),
        height=38,
    )
    app.full_shortcut_button.grid(row=3, column=0, columnspan=3, sticky="ew", padx=16, pady=(6, 12))

    # Divider
    ctk.CTkFrame(app.button_frame, height=1, fg_color=PALETTE["card_border"]).grid(
        row=4, column=0, columnspan=3, sticky="ew", padx=16, pady=(2, 10)
    )

    # Group 2: Local media tools
    _section_title(app.button_frame, "本地视频 / 音频处理").grid(
        row=5, column=0, columnspan=3, sticky="w", padx=16, pady=(0, 8)
    )

    app.action_enhance_video_button = _button(
        app.button_frame,
        "修复画质 4K",
        app.enhance_video_4k,
        height=38,
    )
    app.action_enhance_video_button.grid(row=6, column=0, sticky="ew", padx=(16, 5), pady=4)

    app.compress_video_button = _button(app.button_frame, "压缩视频", app.compress_video, height=38)
    app.compress_video_button.grid(row=6, column=1, sticky="ew", padx=5, pady=4)

    app.local_transcript_button = _button(app.button_frame, "本地音频转文字", app.transcribe_local_video, height=38)
    app.local_transcript_button.grid(row=6, column=2, sticky="ew", padx=(5, 16), pady=4)

    app.mp3_button = _button(app.button_frame, "提取 MP3", app.extract_mp3, height=36)
    app.mp3_button.grid(row=7, column=0, sticky="ew", padx=(16, 5), pady=(4, 14))

    app.mp3_to_wav_button = _button(app.button_frame, "MP3 转 WAV", app.convert_mp3_to_wav, height=36)
    app.mp3_to_wav_button.grid(row=7, column=1, sticky="ew", padx=5, pady=(4, 14))

    app.action_check_tools_button = _button(app.button_frame, "环境检测", app.check_backend_tools, height=36)
    app.action_check_tools_button.grid(row=7, column=2, sticky="ew", padx=(5, 16), pady=(4, 14))


def _build_settings_card(app):
    app.settings_card = _card(app.left_column)
    app.settings_card.grid(row=2, column=0, sticky="ew")
    app.settings_card.grid_columnconfigure(0, weight=1)

    top_row = ctk.CTkFrame(app.settings_card, fg_color="transparent")
    top_row.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 8))
    top_row.grid_columnconfigure(0, weight=1)

    app.library_path_label = _muted_label(top_row, f"素材库路径：{app._download_root()}")
    app.library_path_label.grid(row=0, column=0, sticky="ew", padx=(0, 10))

    app.open_settings_card_button = _button(top_row, "更多设置", app.open_settings, width=96, height=30)
    app.open_settings_card_button.grid(row=0, column=1, sticky="e")

    app.env_frame = _panel(app.settings_card)
    app.env_frame.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 14))
    app.env_frame.grid_columnconfigure(0, weight=1)

    app.env_label = _muted_label(app.env_frame, "环境检查：准备检测")
    app.env_label.configure(wraplength=520)
    app.env_label.grid(row=0, column=0, sticky="ew", padx=12, pady=10)
    app.env_frame.bind(
        "<Configure>",
        lambda e: app.env_label.configure(wraplength=max(260, e.width - 28)),
    )


def _build_log_card(app):
    app.log_card = _card(app.right_column)
    app.log_card.grid(row=0, column=0, sticky="nsew")
    app.log_card.grid_columnconfigure(0, weight=1)
    app.log_card.grid_rowconfigure(1, weight=1)

    app.log_header = ctk.CTkFrame(app.log_card, fg_color="transparent")
    app.log_header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
    app.log_header.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        app.log_header,
        text="运行日志",
        font=ctk.CTkFont(size=15, weight="bold"),
        text_color=PALETTE["text"],
        anchor="w",
    ).grid(row=0, column=0, sticky="w")

    app.copy_log_button = _button(app.log_header, "复制日志", app.copy_logs, width=80, height=30)
    app.copy_log_button.grid(row=0, column=1, sticky="e")

    app.copy_command_button = _button(app.log_header, "复制命令", app.copy_command, width=80, height=30)
    app.copy_command_button.grid(row=0, column=2, sticky="e", padx=(6, 0))

    app.check_tools_button = _button(app.log_header, "环境检测", app.check_backend_tools, width=80, height=30)
    app.check_tools_button.grid(row=0, column=3, sticky="e", padx=(6, 0))

    if hasattr(app, "clear_logs"):
        app.clear_log_button = _button(app.log_header, "清空", app.clear_logs, width=56, height=30)
        app.clear_log_button.grid(row=0, column=4, sticky="e", padx=(6, 0))

    app.log_text = ctk.CTkTextbox(
        app.log_card,
        corner_radius=12,
        font=ctk.CTkFont(size=13),
        wrap="word",
        fg_color=PALETTE["panel"],
        border_width=1,
        border_color=PALETTE["panel_border"],
        text_color="#D9E0EE",
    )
    app.log_text.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 10))

    app.log_tools_frame = ctk.CTkFrame(app.log_card, fg_color="transparent")
    app.log_tools_frame.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 14))
    app.log_tools_frame.grid_columnconfigure((0, 1, 2), weight=1)

    app.refresh_cookie_button = _button(app.log_tools_frame, "重新读取 Cookie", app.refresh_cookie_status, height=32)
    app.refresh_cookie_button.grid(row=0, column=0, sticky="ew", padx=(0, 5))

    app.open_platform_button = _button(app.log_tools_frame, "打开平台官网", app.open_current_platform_site, height=32)
    app.open_platform_button.grid(row=0, column=1, sticky="ew", padx=5)

    app.detail_log_button = _button(app.log_tools_frame, "复制详细日志", app.show_detailed_logs, height=32)
    app.detail_log_button.grid(row=0, column=2, sticky="ew", padx=(5, 0))


def _task_button(app, title, mode):
    return _button(app.button_frame, title, lambda selected_mode=mode: _run_task_mode(app, selected_mode), height=38)


def _run_task_mode(app, mode):
    app.task_mode_var.set(mode)
    app.download_video()


def _section_title(parent, text):
    return ctk.CTkLabel(
        parent,
        text=text,
        font=ctk.CTkFont(size=13, weight="bold"),
        text_color=PALETTE["muted"],
        anchor="w",
    )


def _primary_button(parent, title, command, width=None, height=40):
    return ctk.CTkButton(
        parent,
        text=title,
        width=width or 120,
        height=height,
        corner_radius=10,
        fg_color=PALETTE["primary"],
        hover_color=PALETTE["primary_hover"],
        border_width=1,
        border_color=PALETTE["primary_border"],
        text_color="#FFFFFF",
        font=ctk.CTkFont(size=13, weight="bold"),
        command=command,
    )


def _button(parent, title, command, width=None, height=36):
    return ctk.CTkButton(
        parent,
        text=title,
        width=width or 100,
        height=height,
        corner_radius=10,
        fg_color=PALETTE["btn"],
        hover_color=PALETTE["btn_hover"],
        border_width=1,
        border_color=PALETTE["btn_border"],
        text_color=PALETTE["text"],
        font=ctk.CTkFont(size=13),
        command=command,
    )


def _card(parent):
    return ctk.CTkFrame(
        parent,
        corner_radius=16,
        fg_color=PALETTE["card"],
        border_width=1,
        border_color=PALETTE["card_border"],
    )


def _panel(parent):
    return ctk.CTkFrame(
        parent,
        corner_radius=12,
        fg_color=PALETTE["panel"],
        border_width=1,
        border_color=PALETTE["panel_border"],
    )


def _badge_label(parent, text):
    return ctk.CTkLabel(
        parent,
        text=text,
        font=ctk.CTkFont(size=12),
        text_color=PALETTE["muted"],
        fg_color=PALETTE["panel"],
        corner_radius=8,
        padx=8,
        pady=3,
    )


def _muted_label(parent, text):
    return ctk.CTkLabel(
        parent,
        text=text,
        font=ctk.CTkFont(size=12),
        text_color=PALETTE["muted"],
        anchor="w",
        justify="left",
    )
