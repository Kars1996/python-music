import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
import io
import random
import threading
import os

from PIL import Image

import theme
from database import Database
from scanner import scan_folder
from player import PlaybackEngine
from track_list import TrackListView, format_duration

ctk.set_appearance_mode("dark")


class MusicApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Sonder — Music Player")
        self.geometry("1180x740")
        self.minsize(920, 600)
        self.configure(fg_color=theme.BG)

        self.db = Database()
        self.engine = PlaybackEngine()
        self.engine.on_track_end = self._on_track_finished_threadsafe
        self.engine.on_position_tick = self._on_position_tick_threadsafe

        self.current_view = "library"        # library | playlist | queue
        self.current_playlist_id = None
        self.current_playing_track = None      # track dict
        self.current_queue_pos = None          # index into self.queue_tracks
        self.queue_tracks = []                # cached queue rows from db
        self.shuffle_on = False
        self.repeat_mode = "off"# off | all | one
        self._seek_dragging = False
        self._cover_cache = {}

        self._build_layout()
        self._load_playlists()
        self._refresh_library_view()
        self._refresh_queue_from_db()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self):
        self.grid_columnconfigure(0, minsize=theme.SIDEBAR_WIDTH)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, minsize=theme.PLAYER_BAR_HEIGHT)

        self._build_sidebar()
        self._build_main_panel()
        self._build_player_bar()

    # region sidebar
    def _build_sidebar(self):
        sidebar = ctk.CTkFrame(self, fg_color=theme.SURFACE, corner_radius=0)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.grid_rowconfigure(4, weight=1)

        brand = ctk.CTkLabel(
            sidebar, text="Sonder", font=theme.FONT_H1, text_color=theme.TEXT_PRIMARY
        )
        brand.grid(
            row=0,
            column=0,
            sticky="w",
            padx=theme.PAD_MD,
            pady=(theme.PAD_LG, theme.PAD_MD),
        )

        self.nav_library_btn = self._nav_button(
            sidebar, "Library", self._show_library, row=1
        )
        self.nav_queue_btn = self._nav_button(sidebar, "Queue", self._show_queue, row=2)

        divider = ctk.CTkFrame(sidebar, fg_color=theme.DIVIDER, height=1)
        divider.grid(row=3, column=0, sticky="ew", padx=theme.PAD_MD, pady=theme.PAD_SM)

        playlists_header_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        playlists_header_frame.grid(row=4, column=0, sticky="new", padx=0)
        playlists_header_frame.grid_columnconfigure(0, weight=1)

        header_row = ctk.CTkFrame(playlists_header_frame, fg_color="transparent")
        header_row.grid(row=0, column=0, sticky="ew", padx=theme.PAD_MD, pady=(0, 4))
        header_row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header_row,
            text="PLAYLISTS",
            font=theme.FONT_TINY,
            text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=0, sticky="w")
        add_btn = ctk.CTkButton( 
            header_row,
            text="+",
            width=24,
            height=24,
            font=theme.FONT_BODY_BOLD,
            fg_color="transparent",
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_SECONDARY,
            command=self._create_playlist_dialog, # open modal 
        )
        add_btn.grid(row=0, column=1, sticky="e")

        self.playlist_scroll = ctk.CTkScrollableFrame(
            playlists_header_frame, fg_color="transparent"
        )
        self.playlist_scroll.grid(row=1, column=0, sticky="nsew", padx=theme.PAD_SM)
        playlists_header_frame.grid_rowconfigure(1, weight=1)

        self.playlist_buttons = {}  # playlist_id to button

        scan_btn = ctk.CTkButton(
            sidebar,
            text="Scan Folder",
            height=40,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            font=theme.FONT_BODY_BOLD,
            command=self._scan_folder_dialog,
        )
        scan_btn.grid(
            row=5, column=0, sticky="ew", padx=theme.PAD_MD, pady=theme.PAD_MD
        )

    def _nav_button(self, parent, text, command, row): # sidebar button thing
        btn = ctk.CTkButton(
            parent,
            text=text,
            anchor="w",
            height=36,
            corner_radius=8,
            fg_color="transparent",
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_SECONDARY,
            font=theme.FONT_BODY_BOLD,
            command=command,
        )
        btn.grid(row=row, column=0, sticky="ew", padx=theme.PAD_SM, pady=2)
        return btn

    def _set_active_nav(self, active_btn):
        for btn in [self.nav_library_btn, self.nav_queue_btn] + list(
            self.playlist_buttons.values()
        ):
            btn.configure(fg_color="transparent", text_color=theme.TEXT_SECONDARY)
        active_btn.configure(fg_color=theme.CARD, text_color=theme.TEXT_PRIMARY)

    def _load_playlists(self):
        for b in self.playlist_buttons.values(): # refresh
            b.destroy()
        self.playlist_buttons = {}
        playlists = self.db.get_playlists()
        for i, pl in enumerate(playlists):
            btn = ctk.CTkButton(
                self.playlist_scroll,
                text=pl["name"],
                anchor="w",
                height=32,
                corner_radius=8,
                fg_color="transparent",
                hover_color=theme.CARD_HOVER,
                text_color=theme.TEXT_SECONDARY,
                font=theme.FONT_BODY,
                command=lambda pid=pl["id"]: self._show_playlist(pid),
            )
            btn.grid(row=i, column=0, sticky="ew", pady=1)
            btn.bind(
                "<Button-3>",
                lambda e, pid=pl["id"], name=pl["name"]: self._playlist_context_menu(
                    e, pid, name
                ),
            )
            self.playlist_buttons[pl["id"]] = btn

    def _playlist_context_menu(self, event, playlist_id, name):
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=theme.CARD,
            fg=theme.TEXT_PRIMARY,
            activebackground=theme.ACCENT,
            activeforeground="white",
            bd=0,
        )
        menu.add_command(
            label="Rename",
            command=lambda: self._rename_playlist_dialog(playlist_id, name),
        )
        menu.add_command(
            label="Delete", command=lambda: self._delete_playlist(playlist_id)
        )
        menu.tk_popup(event.x_root, event.y_root)

    #region main area
    def _build_main_panel(self):
        main = ctk.CTkFrame(self, fg_color=theme.BG, corner_radius=0)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(main, fg_color="transparent")
        header.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=theme.PAD_LG,
            pady=(theme.PAD_LG, theme.PAD_SM),
        )
        header.grid_columnconfigure(1, weight=1)

        self.view_title = ctk.CTkLabel(
            header, text="Library", font=theme.FONT_H1, text_color=theme.TEXT_PRIMARY
        )
        self.view_title.grid(row=0, column=0, sticky="w")

        self.view_subtitle = ctk.CTkLabel(
            header, text="0 tracks", font=theme.FONT_SMALL, text_color=theme.TEXT_MUTED
        )
        self.view_subtitle.grid(row=1, column=0, sticky="w")

        self.search_entry = ctk.CTkEntry( #todo: has perf issues should fix eventually
            header,
            placeholder_text="Search your library",
            width=260,
            height=34,
            corner_radius=8,
            fg_color=theme.CARD,
            border_width=0,
            font=theme.FONT_BODY,
        )
        self.search_entry.grid(row=0, column=2, sticky="e", rowspan=2)
        self.search_entry.bind("<KeyRelease>", self._on_search)

        self.action_button = ctk.CTkButton(
            header,
            text="Play All",
            height=34,
            width=110,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            font=theme.FONT_BODY_BOLD,
            command=self._play_all_current_view,
        )
        self.action_button.grid(row=0, column=3, rowspan=2, padx=(theme.PAD_SM, 0))

        self.list_container = ctk.CTkFrame(main, fg_color="transparent")
        self.list_container.grid(
            row=1, column=0, sticky="nsew", padx=theme.PAD_LG, pady=(0, theme.PAD_SM)
        )
        self.list_container.grid_rowconfigure(0, weight=1)
        self.list_container.grid_columnconfigure(0, weight=1)

        self.library_list = TrackListView(
            self.list_container,
            show_album=True,
            show_remove=False,
            reorderable=False,
            on_play=self._play_from_library,
            on_context_menu=self._track_context_menu,
            row_id_key="id",
            empty_text='No tracks yet. Click "Scan Folder" to add your music.',
        )

        self.playlist_list = TrackListView(
            self.list_container,
            show_album=True,
            show_remove=True,
            reorderable=True,
            on_play=self._play_from_playlist,
            on_remove=self._remove_from_playlist,
            on_reorder=self._reorder_playlist,
            on_context_menu=self._track_context_menu,
            row_id_key="pt_id",
            empty_text="This playlist is empty. Add tracks from your library.",
        )

        self.queue_list = TrackListView(
            self.list_container,
            show_album=True,
            show_remove=True,
            reorderable=True,
            on_play=self._play_from_queue,
            on_remove=self._remove_from_queue,
            on_reorder=self._reorder_queue,
            on_context_menu=self._track_context_menu,
            row_id_key="q_id",
            empty_text="Queue is empty. Add tracks to start listening.",
        )

        self.library_list.grid(row=0, column=0, sticky="nsew")


    def _build_player_bar(self):
        bar = ctk.CTkFrame(self, fg_color=theme.SURFACE, corner_radius=0)
        bar.grid(row=1, column=1, sticky="nsew")
        bar.grid_columnconfigure(1, weight=1)

        # playing info (art + text)
        info_frame = ctk.CTkFrame(bar, fg_color="transparent")
        info_frame.grid(
            row=0, column=0, sticky="w", padx=theme.PAD_MD, pady=theme.PAD_SM
        )

        self.art_label = ctk.CTkLabel(
            info_frame,
            text="",
            width=64,
            height=64,
            fg_color=theme.CARD,
            corner_radius=8,
        )
        self.art_label.grid(row=0, column=0, rowspan=2, padx=(0, theme.PAD_SM))

        self.now_title = ctk.CTkLabel(
            info_frame,
            text="Nothing playing",
            font=theme.FONT_BODY_BOLD,
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            width=220,
        )
        self.now_title.grid(row=0, column=1, sticky="w")
        self.now_artist = ctk.CTkLabel(
            info_frame,
            text="Pick a track from your library",
            font=theme.FONT_SMALL,
            text_color=theme.TEXT_MUTED,
            anchor="w",
            width=220,
        )
        self.now_artist.grid(row=1, column=1, sticky="w")

        # transport + scrub button
        center_frame = ctk.CTkFrame(bar, fg_color="transparent")
        center_frame.grid(row=0, column=1, sticky="nsew", pady=theme.PAD_SM)
        center_frame.grid_columnconfigure(0, weight=1)

        controls_row = ctk.CTkFrame(center_frame, fg_color="transparent")
        controls_row.grid(row=0, column=0)

        self.shuffle_btn = ctk.CTkButton(
            controls_row,
            text="⤨", #i ddidn't even know this unicode char existed bfore this
            width=32,
            height=32,
            corner_radius=16,
            fg_color="transparent",
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_SECONDARY,
            font=theme.FONT_BODY,
            command=self._toggle_shuffle,
        )
        self.shuffle_btn.grid(row=0, column=0, padx=4)

        self.prev_btn = ctk.CTkButton(
            controls_row,
            text="⏮",
            width=36,
            height=36,
            corner_radius=18,
            fg_color="transparent",
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_PRIMARY,
            font=("Segoe UI", 15),
            command=self._play_previous,
        )
        self.prev_btn.grid(row=0, column=1, padx=4)

        self.play_btn = ctk.CTkButton(
            controls_row,
            text="▶",
            width=44,
            height=44,
            corner_radius=22,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color="white",
            font=("Segoe UI", 16),
            command=self._toggle_play_pause,
        )
        self.play_btn.grid(row=0, column=2, padx=6)

        self.next_btn = ctk.CTkButton(
            controls_row,
            text="⏭",
            width=36,
            height=36,
            corner_radius=18,
            fg_color="transparent",
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_PRIMARY,
            font=("Segoe UI", 15),
            command=self._play_next,
        )
        self.next_btn.grid(row=0, column=3, padx=4)

        self.repeat_btn = ctk.CTkButton(
            controls_row,
            text="⟳",
            width=32,
            height=32,
            corner_radius=16,
            fg_color="transparent",
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_SECONDARY,
            font=theme.FONT_BODY,
            command=self._cycle_repeat,
        )
        self.repeat_btn.grid(row=0, column=4, padx=4)

        scrub_row = ctk.CTkFrame(center_frame, fg_color="transparent")
        scrub_row.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        scrub_row.grid_columnconfigure(1, weight=1)
        center_frame.grid_columnconfigure(0, weight=1)

        self.elapsed_label = ctk.CTkLabel(
            scrub_row,
            text="0:00",
            font=theme.FONT_TINY,
            text_color=theme.TEXT_MUTED,
            width=40,
        )
        self.elapsed_label.grid(row=0, column=0)

        self.seek_slider = ctk.CTkSlider(
            scrub_row,
            from_=0,
            to=100,
            number_of_steps=1000,
            progress_color=theme.ACCENT,
            button_color=theme.ACCENT,
            button_hover_color=theme.ACCENT_HOVER,
            fg_color=theme.CARD,
            height=14,
            command=self._on_seek_drag,
        )
        self.seek_slider.set(0)
        self.seek_slider.grid(row=0, column=1, sticky="ew", padx=8)
        self.seek_slider.bind(
            "<ButtonPress-1>", lambda e: setattr(self, "_seek_dragging", True) # right click
        )
        self.seek_slider.bind("<ButtonRelease-1>", self._on_seek_release)

        self.total_label = ctk.CTkLabel(
            scrub_row,
            text="0:00",
            font=theme.FONT_TINY,
            text_color=theme.TEXT_MUTED,
            width=40,
        )
        self.total_label.grid(row=0, column=2)

        vol_frame = ctk.CTkFrame(bar, fg_color="transparent")
        vol_frame.grid(row=0, column=2, sticky="e", padx=theme.PAD_MD)
        ctk.CTkLabel(
            vol_frame, text="🔊", font=theme.FONT_BODY, text_color=theme.TEXT_SECONDARY # doesn't render as colorful emoji
        ).grid(row=0, column=0, padx=(0, 6))
        self.volume_slider = ctk.CTkSlider(
            vol_frame,
            from_=0,
            to=100,
            width=110,
            progress_color=theme.ACCENT,
            button_color=theme.ACCENT,
            button_hover_color=theme.ACCENT_HOVER,
            fg_color=theme.CARD,
            height=14,
            command=self._on_volume_change,
        )
        self.volume_slider.set(70)
        self.volume_slider.grid(row=0, column=1)

        self._tick_ui_loop()

    #region pages / navigation
    def _show_library(self):
        self.current_view = "library"
        self.current_playlist_id = None
        self._set_active_nav(self.nav_library_btn)
        self._swap_list(self.library_list)
        self.view_title.configure(text="Library")
        self.action_button.configure(text="Play All", state="normal")
        self._refresh_library_view()

    def _show_queue(self):
        self.current_view = "queue"
        self._set_active_nav(self.nav_queue_btn)
        self._swap_list(self.queue_list)
        self.view_title.configure(text="Queue")
        self.action_button.configure(text="Clear Queue", state="normal")
        self._refresh_queue_from_db()

    def _show_playlist(self, playlist_id):
        self.current_view = "playlist"
        self.current_playlist_id = playlist_id
        self._set_active_nav(self.playlist_buttons[playlist_id])
        self._swap_list(self.playlist_list)
        playlists = {p["id"]: p for p in self.db.get_playlists()}
        pl = playlists.get(playlist_id)
        self.view_title.configure(text=pl["name"] if pl else "Playlist")
        self.action_button.configure(text="Play All", state="normal")
        self._refresh_playlist_view()

    def _swap_list(self, list_widget):
        for w in (self.library_list, self.playlist_list, self.queue_list):
            w.grid_forget()
        list_widget.grid(row=0, column=0, sticky="nsew")

    #region bg refresh
    def _refresh_library_view(self):
        tracks = self.db.get_all_tracks()
        self.library_list.set_tracks(tracks)
        self.library_list.set_now_playing(
            self.current_playing_track["id"] if self.current_playing_track else None
        )
        self.view_subtitle.configure(
            text=f"{len(tracks)} track{'s' if len(tracks) != 1 else ''}"
        )

    def _refresh_playlist_view(self):
        if self.current_playlist_id is None:
            return
        tracks = self.db.get_playlist_tracks(self.current_playlist_id)
        self.playlist_list.set_tracks(tracks)
        self.playlist_list.set_now_playing(
            self.current_playing_track["id"] if self.current_playing_track else None
        )
        self.view_subtitle.configure(
            text=f"{len(tracks)} track{'s' if len(tracks) != 1 else ''}"
        )

    def _refresh_queue_from_db(self):
        rows = self.db.get_queue()
        self.queue_tracks = rows
        self.queue_list.set_tracks(rows)
        self.queue_list.set_now_playing(
            self.current_playing_track["id"] if self.current_playing_track else None
        )
        if self.current_view == "queue":
            self.view_subtitle.configure(
                text=f"{len(rows)} track{'s' if len(rows) != 1 else ''}"
            )
        # figure out current position in queue if the currently playing track is in it
        if self.current_playing_track:
            for i, r in enumerate(rows):
                if r["id"] == self.current_playing_track["id"]:
                    self.current_queue_pos = i
                    break

    def _on_search(self, event=None):
        query = self.search_entry.get().strip()
        if self.current_view != "library":
            self._show_library()
        if query:
            tracks = self.db.search_tracks(query) # this operation is very expencive on bigger playlists
            self.library_list.set_tracks(tracks)
            self.view_subtitle.configure(
                text=f"{len(tracks)} result{'s' if len(tracks) != 1 else ''}"
            )
        else:
            self._refresh_library_view()

    #region scanning
    def _scan_folder_dialog(self):
        folder = filedialog.askdirectory(title="Select a folder to scan for music")
        if not folder:
            return
        self._run_scan(folder)

    def _run_scan(self, folder):
        progress_win = ctk.CTkToplevel(self)
        progress_win.title("Scanning...")
        progress_win.geometry("380x120")
        progress_win.configure(fg_color=theme.SURFACE)
        progress_win.transient(self)
        progress_win.grab_set()

        label = ctk.CTkLabel(
            progress_win,
            text="Scanning folder for music...",
            font=theme.FONT_BODY,
            text_color=theme.TEXT_PRIMARY,
        )
        label.pack(pady=(20, 10), padx=20)
        bar = ctk.CTkProgressBar(
            progress_win, progress_color=theme.ACCENT, fg_color=theme.CARD
        )
        bar.pack(fill="x", padx=20, pady=10)
        bar.set(0)
        status = ctk.CTkLabel(
            progress_win, text="", font=theme.FONT_SMALL, text_color=theme.TEXT_MUTED
        )
        status.pack(pady=(0, 10))

        result_holder = {"metas": None, "error": None}

        def progress_cb(i, total, filename):
            def update():
                if total > 0:
                    bar.set(i / total)
                status.configure(text=f"{i}/{total} - {filename}")

            self.after(0, update)

        def worker():
            try:
                metas = scan_folder(folder, progress_callback=progress_cb)
                result_holder["metas"] = metas
            except Exception as e:
                result_holder["error"] = str(e)
            self.after(0, lambda: finish())

        def finish():
            progress_win.destroy()
            if result_holder["error"]:
                messagebox.showerror("Scan failed", result_holder["error"])
                return
            metas = result_holder["metas"] or []
            for meta in metas:
                self.db.upsert_track(meta)
            self._refresh_library_view()
            if self.current_view == "playlist":
                self._refresh_playlist_view()
            messagebox.showinfo(
                "Scan complete", f"Added or updated {len(metas)} track(s)."
            )

        threading.Thread(target=worker, daemon=True).start() # multithreading is useful asf

    #region playlists
    def _create_playlist_dialog(self):
        self._text_input_dialog("New Playlist", "Playlist name", self._create_playlist)

    def _create_playlist(self, name):
        name = name.strip()
        if not name:
            return
        try:
            self.db.create_playlist(name)
        except Exception:
            messagebox.showerror("Error", "A playlist with that name already exists.")
            return
        self._load_playlists()

    def _rename_playlist_dialog(self, playlist_id, current_name):
        self._text_input_dialog(
            "Rename Playlist",
            "New name",
            lambda n: self._rename_playlist(playlist_id, n),
            default=current_name,
        )

    def _rename_playlist(self, playlist_id, name):
        name = name.strip()
        if not name:
            return
        self.db.rename_playlist(playlist_id, name)
        self._load_playlists()
        if self.current_playlist_id == playlist_id:
            self.view_title.configure(text=name)

    def _delete_playlist(self, playlist_id):
        if messagebox.askyesno(
            "Delete Playlist", "Delete this playlist? This cannot be undone."
        ):
            self.db.delete_playlist(playlist_id)
            self._load_playlists()
            if self.current_playlist_id == playlist_id:
                self._show_library()

    def _text_input_dialog(self, title, placeholder, on_submit, default=""):
        dialog = ctk.CTkToplevel(self)
        dialog.title(title)
        dialog.geometry("340x150")
        dialog.configure(fg_color=theme.SURFACE)
        dialog.transient(self)
        dialog.grab_set()

        ctk.CTkLabel(
            dialog, text=title, font=theme.FONT_H2, text_color=theme.TEXT_PRIMARY
        ).pack(pady=(20, 10))
        entry = ctk.CTkEntry(
            dialog,
            placeholder_text=placeholder,
            width=280,
            fg_color=theme.CARD,
            border_width=0,
        )
        entry.pack(pady=5)
        if default:
            entry.insert(0, default)
        entry.focus()

        def submit():
            on_submit(entry.get())
            dialog.destroy()

        entry.bind("<Return>", lambda e: submit())
        btn = ctk.CTkButton(
            dialog,
            text="Save",
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            command=submit,
        )
        btn.pack(pady=15)

    def _reorder_playlist(self, ordered_pt_ids):
        self.db.reorder_playlist(self.current_playlist_id, ordered_pt_ids)

    def _remove_from_playlist(self, track, index):
        self.db.remove_from_playlist(track["pt_id"])
        self._refresh_playlist_view()

    #region ctx menu
    def _track_context_menu(self, track, index, event):
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=theme.CARD,
            fg=theme.TEXT_PRIMARY,
            activebackground=theme.ACCENT,
            activeforeground="white",
            bd=0,
        )
        menu.add_command(
            label="Play Now", command=lambda: self._play_track_immediately(track)
        )
        menu.add_command(
            label="Add to Queue", command=lambda: self._add_to_queue([track["id"]])
        )
        playlists = self.db.get_playlists()
        if playlists:
            submenu = tk.Menu(
                menu,
                tearoff=0,
                bg=theme.CARD,
                fg=theme.TEXT_PRIMARY,
                activebackground=theme.ACCENT,
                activeforeground="white",
                bd=0,
            )
            for pl in playlists:
                submenu.add_command(
                    label=pl["name"],
                    command=lambda pid=pl["id"]: self.db.add_tracks_to_playlist(
                        pid, [track["id"]]
                    ),
                )
            menu.add_cascade(label="Add to Playlist", menu=submenu)
        menu.add_separator()
        if self.current_view == "library":
            menu.add_command(
                label="Remove from Library",
                command=lambda: self._remove_from_library(track),
            )
        menu.tk_popup(event.x_root, event.y_root)

    def _remove_from_library(self, track):
        if messagebox.askyesno(
            "Remove Track",
            f'Remove "{track["title"]}" from your library?\n(The file itself won\'t be deleted.)',
        ):
            self.db.delete_track(track["id"])
            self._refresh_library_view()

    # queue stuff no region
    def _add_to_queue(self, track_ids):
        self.db.append_to_queue(track_ids)
        self._refresh_queue_from_db()

    def _remove_from_queue(self, track, index):
        self.db.remove_from_queue(track["q_id"])
        self._refresh_queue_from_db()

    def _reorder_queue(self, ordered_q_ids):
        self.db.reorder_queue(ordered_q_ids)
        self._refresh_queue_from_db()

    def _play_all_current_view(self):
        if self.current_view == "library":
            tracks = self.db.get_all_tracks()
            if not tracks:
                return
            self.db.set_queue([t["id"] for t in tracks])
            self._refresh_queue_from_db()
            self._play_queue_index(0)
        elif self.current_view == "playlist":
            tracks = self.db.get_playlist_tracks(self.current_playlist_id)
            if not tracks:
                return
            self.db.set_queue([t["id"] for t in tracks])
            self._refresh_queue_from_db()
            self._play_queue_index(0)
        elif self.current_view == "queue":
            self.db.clear_queue()
            self._refresh_queue_from_db()

    #region playback
    def _play_from_library(self, track, index):
        tracks = self.library_list.tracks
        self.db.set_queue([t["id"] for t in tracks])
        self._refresh_queue_from_db()
        self._play_queue_index(index)

    def _play_from_playlist(self, track, index):
        tracks = self.playlist_list.tracks
        self.db.set_queue([t["id"] for t in tracks])
        self._refresh_queue_from_db()
        self._play_queue_index(index)

    def _play_from_queue(self, track, index):
        self._play_queue_index(index)

    def _play_track_immediately(self, track):
        self.db.append_to_queue([track["id"]])
        self._refresh_queue_from_db()
        self._play_queue_index(len(self.queue_tracks) - 1)

    def _play_queue_index(self, index):
        if not (0 <= index < len(self.queue_tracks)):
            return
        row = self.queue_tracks[index]
        full_track = self.db.get_track(row["id"])
        if not full_track:
            return
        if full_track.get("file_missing") or not self._path_exists(full_track["path"]):
            self.db.mark_missing(full_track["id"])
            messagebox.showwarning(
                "File Missing",
                f'Couldn\'t find the file for "{full_track["title"]}". Skipping.',
            )
            self._refresh_queue_from_db()
            self._play_next()
            return

        self.current_queue_pos = index
        self.current_playing_track = full_track
        self.engine.load_and_play(full_track["path"], full_track["duration"])
        self._update_now_playing_ui(full_track)
        self.play_btn.configure(text="⏸")
        self.library_list.set_now_playing(full_track["id"])
        self.playlist_list.set_now_playing(full_track["id"])
        self.queue_list.set_now_playing(full_track["id"])

    def _path_exists(self, path):
        return os.path.isfile(path)

    def _update_now_playing_ui(self, track):
        self.now_title.configure(text=track["title"])
        self.now_artist.configure(text=f"{track['artist']} — {track['album']}")
        self.total_label.configure(text=format_duration(track["duration"]))
        self.seek_slider.configure(to=max(track["duration"], 1))
        self._set_cover_art(track["id"])

    def _set_cover_art(self, track_id):
        if track_id in self._cover_cache:
            img = self._cover_cache[track_id]
        else:
            blob = self.db.get_cover_art(track_id)
            img = None
            if blob:
                try:
                    pil_img = (
                        Image.open(io.BytesIO(blob)).convert("RGB").resize((64, 64))
                    )
                    img = ctk.CTkImage(
                        light_image=pil_img, dark_image=pil_img, size=(64, 64)
                    )
                except Exception:
                    img = None
            self._cover_cache[track_id] = img
        if img:
            self.art_label.configure(image=img, text="")
        else:
            self.art_label.configure(
                image=None, text="♪", font=theme.FONT_H1, text_color=theme.ACCENT
            )

    def _toggle_play_pause(self):
        if self.current_playing_track is None:
            if self.queue_tracks:
                self._play_queue_index(0)
            return
        if self.engine.is_playing():
            self.engine.pause()
            self.play_btn.configure(text="▶")
        elif self.engine.is_paused():
            self.engine.resume()
            self.play_btn.configure(text="⏸")
        else:
            self._play_queue_index(self.current_queue_pos or 0)

    def _play_next(self):
        if not self.queue_tracks:
            return
        if self.repeat_mode == "one":
            self._play_queue_index(self.current_queue_pos)
            return
        if self.shuffle_on:
            next_index = random.randrange(len(self.queue_tracks))
        else:
            next_index = (self.current_queue_pos or 0) + 1
            if next_index >= len(self.queue_tracks):
                if self.repeat_mode == "all":
                    next_index = 0
                else:
                    self.engine.stop()
                    self.play_btn.configure(text="▶")
                    return
        self._play_queue_index(next_index)

    def _play_previous(self):
        if not self.queue_tracks:
            return
        # more than 3 seconds into the track, restart it instead of going back
        if self.engine.current_position() > 3:
            self.engine.seek(0)
            return
        prev_index = (self.current_queue_pos or 0) - 1
        if prev_index < 0:
            prev_index = 0 if self.repeat_mode != "all" else len(self.queue_tracks) - 1
        self._play_queue_index(prev_index)

    def _toggle_shuffle(self):
        self.shuffle_on = not self.shuffle_on
        self.shuffle_btn.configure(
            text_color=theme.ACCENT if self.shuffle_on else theme.TEXT_SECONDARY
        )

    def _cycle_repeat(self):
        order = ["off", "all", "one"]
        self.repeat_mode = order[(order.index(self.repeat_mode) + 1) % 3]
        label_map = {
            "off": ("⟳", theme.TEXT_SECONDARY),
            "all": ("⟳", theme.ACCENT),
            "one": ("⟳¹", theme.ACCENT),
        }
        text, color = label_map[self.repeat_mode]
        self.repeat_btn.configure(text=text, text_color=color)

    def _on_track_finished_threadsafe(self):
        self.after(0, self._play_next)

    def _on_position_tick_threadsafe(self, pos):
        self.after(0, lambda: self._update_position_ui(pos))

    def _update_position_ui(self, pos):
        if self._seek_dragging:
            return
        self.elapsed_label.configure(text=format_duration(pos))
        self.seek_slider.set(pos)

    def _on_seek_drag(self, value):
        self.elapsed_label.configure(text=format_duration(value))

    def _on_seek_release(self, event):
        value = self.seek_slider.get()
        self.engine.seek(value)
        self._seek_dragging = False

    def _on_volume_change(self, value):
        self.engine.set_volume(value / 100.0)

    def _tick_ui_loop(self): # i was reccomended to add this
        if (
            self.current_playing_track
            and not self.engine.is_playing()
            and not self.engine.is_paused()
        ):
            pass
        self.after(500, self._tick_ui_loop)

    def _on_close(self):
        try:
            self.engine.shutdown()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    app = MusicApp()
    app.mainloop()
