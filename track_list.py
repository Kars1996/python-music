"""
the app generally isn't very performant however this was a huge bottleneck locally
with more than 150 songs. this file now has pagination to help lessen the load and
not render hundreds of widgets with multiple listeners attached to each one.
in prod this really should be split into even more files but again this isn't a
prod app
"""

import customtkinter as ctk
import theme
import tkinter.font as tkfont


PAGE_SIZE = 50

# Fixed column widths
COL_INDEX = 36
COL_TITLE = 260
COL_ARTIST = 170
COL_ALBUM = 170
COL_DURATION = 60
COL_REMOVE = 28
COL_GAP = 10


def format_duration(seconds):
    seconds = int(seconds or 0)
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def _truncate_to_fit(text, pixel_width, font):
    #   same as the css truncate thing
    if not text:
        return ""
    try:
        # tkfont measures things easily
        f = tkfont.Font(family=font[0], size=font[1])
        if f.measure(text) <= pixel_width:
            return text
        ell = "…"
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(text[:mid] + ell) <= pixel_width:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo] + ell if lo > 0 else ell
    except Exception:
        return text


class TrackRow(ctk.CTkFrame):
    # rows are recylced not destroyed improving perf slightly
    def __init__(
        self,
        master,
        show_album=True,
        show_remove=False,
        on_click=None,
        on_double_click=None,
        on_remove=None,
        on_drag_start=None,
        on_drag_motion=None,
        on_drag_drop=None,
        on_context_menu=None,
        **kwargs,
    ):
        super().__init__(master, fg_color=theme.BG, height=theme.ROW_HEIGHT, **kwargs)
        self.grid_propagate(False)
        self.pack_propagate(False)

        self.track = None
        self.index = -1  # position on the current page
        self.row_id = None  # the row_id_key value (id / pt_id / q_id) for track
        self._selected = False
        self._playing = False
        self._alive = True  # guards against stale callbacks after recycling

        self.on_click = on_click
        self.on_double_click = on_double_click
        self.on_drag_start = on_drag_start
        self.on_drag_motion = on_drag_motion
        self.on_drag_drop = on_drag_drop
        self.on_context_menu = on_context_menu

        self.show_album = show_album
        self.show_remove = show_remove

        x = COL_GAP
        self.idx_label = ctk.CTkLabel(
            self,
            text="",
            font=theme.FONT_SMALL,
            text_color=theme.TEXT_MUTED,
            width=COL_INDEX,
            anchor="center",
        )
        self.idx_label.place(
            x=x,
            y=0,
            relheight=1,
        )
        x += COL_INDEX + COL_GAP

        self.title_label = ctk.CTkLabel(
            self,
            text="",
            font=theme.FONT_BODY_BOLD,
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            width=COL_TITLE,
        )
        self.title_label.place(
            x=x,
            y=0,
            relheight=1,
        )
        x += COL_TITLE + COL_GAP

        self.artist_label = ctk.CTkLabel(
            self,
            text="",
            font=theme.FONT_BODY,
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
            width=COL_ARTIST,
        )
        self.artist_label.place(
            x=x,
            y=0,
            relheight=1,
        )
        x += COL_ARTIST + COL_GAP

        if show_album:
            self.album_label = ctk.CTkLabel(
                self,
                text="",
                font=theme.FONT_BODY,
                text_color=theme.TEXT_SECONDARY,
                anchor="w",
                width=COL_ALBUM,
            )
            self.album_label.place(
                x=x,
                y=0,
                relheight=1,
            )
            x += COL_ALBUM + COL_GAP
        else:
            self.album_label = None

        self.dur_label = ctk.CTkLabel(
            self,
            text="",
            font=theme.FONT_SMALL,
            text_color=theme.TEXT_MUTED,
            width=COL_DURATION,
            anchor="e",
        )
        self.dur_label.place(
            x=x,
            y=0,
            relheight=1,
        )
        x += COL_DURATION + COL_GAP

        if show_remove:
            self.remove_btn = ctk.CTkButton(
                self,
                text="✕",
                width=COL_REMOVE,
                height=24,
                fg_color="transparent",
                hover_color=theme.CARD_HOVER,
                text_color=theme.TEXT_MUTED,
                font=theme.FONT_SMALL,
                command=self._handle_remove_click,
            )
            self.remove_btn.place(
                x=x,
                y=(theme.ROW_HEIGHT - 24) // 2,
            )
        else:
            self.remove_btn = None

        self.widgets = [
            w
            for w in [
                self,
                self.idx_label,
                self.title_label,
                self.artist_label,
                self.album_label,
                self.dur_label,
            ]
            if w is not None
        ]

        for w in self.widgets:
            w.bind("<Button-1>", self._handle_click)
            w.bind("<Double-Button-1>", self._handle_double_click)
            w.bind("<B1-Motion>", self._handle_motion)
            w.bind("<ButtonRelease-1>", self._handle_release)
            w.bind("<Button-3>", self._handle_context)

    def destroy(self):
        self._alive = False
        super().destroy()

    def bind_track(self, track, index, row_id):
        # repurpose for another track
        self.track = track
        self.index = index
        self.row_id = row_id
        self._selected = False
        self._playing = False

        missing = bool(track.get("file_missing"))
        text_color = (
            theme.TEXT_MUTED if missing else theme.TEXT_SECONDARY
        )  # gray out if missing
        title_color = theme.TEXT_MUTED if missing else theme.TEXT_PRIMARY

        title_text = track["title"] + ("  (missing)" if missing else "")
        self.idx_label.configure(text=str(index + 1), text_color=theme.TEXT_MUTED)
        self.title_label.configure(
            text=_truncate_to_fit(title_text, COL_TITLE - 4, theme.FONT_BODY_BOLD),
            text_color=title_color,
        )
        self.artist_label.configure(
            text=_truncate_to_fit(
                track.get("artist", ""), COL_ARTIST - 4, theme.FONT_BODY
            ),
            text_color=text_color,
        )
        if self.album_label is not None:
            self.album_label.configure(
                text=_truncate_to_fit(
                    track.get("album", ""), COL_ALBUM - 4, theme.FONT_BODY
                ),
                text_color=text_color,
            )
        self.dur_label.configure(text=format_duration(track.get("duration", 0)))
        self._refresh_visual()

    def _set_bg(self, color):
        if not self._alive:
            return
        self.configure(fg_color=color)
        for w in self.widgets:
            if w is not self:
                try:
                    w.configure(fg_color=color)
                except Exception:
                    pass

    def set_selected(self, selected):
        if not self._alive:
            return
        self._selected = selected
        self._refresh_visual()

    def set_playing(self, playing):
        if not self._alive:
            return
        self._playing = playing
        if playing:
            self.idx_label.configure(text="♪", text_color=theme.ACCENT)
            self.title_label.configure(text_color=theme.ACCENT)
        else:
            self.idx_label.configure(
                text=str(self.index + 1), text_color=theme.TEXT_MUTED
            )
            missing = self.track and self.track.get("file_missing")
            self.title_label.configure(
                text_color=theme.TEXT_MUTED if missing else theme.TEXT_PRIMARY
            )
        self._refresh_visual()

    def _refresh_visual(self):
        self._set_bg(theme.CARD_HOVER if self._selected else theme.BG)

    def _handle_remove_click(self):
        if self.on_remove and self._alive:
            self.on_remove(self)

    def _handle_click(self, event):
        if not self._alive:
            return
        if self.on_click:
            self.on_click(self)
        if self.on_drag_start:
            self.on_drag_start(self, event)

    def _handle_double_click(self, event):
        if self._alive and self.on_double_click:
            self.on_double_click(self)

    def _handle_motion(self, event):
        if self._alive and self.on_drag_motion:
            self.on_drag_motion(self, event)

    def _handle_release(self, event):
        if self._alive and self.on_drag_drop:
            self.on_drag_drop(self, event)

    def _handle_context(self, event):
        if self._alive and self.on_context_menu:
            self.on_context_menu(self, event)


class TrackListView(ctk.CTkFrame):
    # paginated with tracks in list of dics
    def __init__(
        self,
        master,
        show_album=True,
        show_remove=False,
        reorderable=True,
        on_play=None,
        on_remove=None,
        on_reorder=None,
        on_context_menu=None,
        row_id_key="id",
        empty_text="No tracks yet.",
        **kwargs,
    ):
        super().__init__(master, fg_color=theme.BG, **kwargs)
        self.show_album = show_album
        self.show_remove = show_remove
        self.reorderable = reorderable
        self.on_play = on_play
        self.on_remove = on_remove
        self.on_reorder = on_reorder
        self.on_context_menu = on_context_menu
        self.row_id_key = row_id_key
        self.empty_text = empty_text

        self.tracks = []  # full data set 
        self.page = 0
        self.now_playing_id = None
        self.selected_row_id = None  # selection outside of recycling

        self._row_pool = []  # len is current page size
        self._drag_row = None
        self._drag_from_index = None
        self._suppress_click_after_drag = False

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_header()

        self.rows_container = ctk.CTkScrollableFrame(self, fg_color=theme.BG)
        self.rows_container.grid(row=1, column=0, sticky="nsew")
        self.rows_container.grid_columnconfigure(0, weight=1)

        self.empty_label = ctk.CTkLabel(
            self.rows_container,
            text=empty_text,
            font=theme.FONT_BODY,
            text_color=theme.TEXT_MUTED,
        )

        self._build_pager()

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent", height=theme.ROW_HEIGHT - 6)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 2))
        header.grid_propagate(False)

        x = COL_GAP
        ctk.CTkLabel(
            header,
            text="#",
            font=theme.FONT_TINY,
            text_color=theme.TEXT_MUTED,
            width=COL_INDEX,
            anchor="center",
        ).place(x=x, y=0, relheight=1)
        x += COL_INDEX + COL_GAP
        ctk.CTkLabel(
            header,
            text="TITLE",
            font=theme.FONT_TINY,
            text_color=theme.TEXT_MUTED,
            width=COL_TITLE,
            anchor="w",
        ).place(x=x, y=0, relheight=1)
        x += COL_TITLE + COL_GAP
        ctk.CTkLabel(
            header,
            text="ARTIST",
            font=theme.FONT_TINY,
            text_color=theme.TEXT_MUTED,
            width=COL_ARTIST,
            anchor="w",
        ).place(x=x, y=0, relheight=1)
        x += COL_ARTIST + COL_GAP
        if self.show_album:
            ctk.CTkLabel(
                header,
                text="ALBUM",
                font=theme.FONT_TINY,
                text_color=theme.TEXT_MUTED,
                width=COL_ALBUM,
                anchor="w",
            ).place(x=x, y=0, relheight=1)
            x += COL_ALBUM + COL_GAP
        ctk.CTkLabel(
            header,
            text="TIME",
            font=theme.FONT_TINY,
            text_color=theme.TEXT_MUTED,
            width=COL_DURATION,
            anchor="e",
        ).place(x=x, y=0, relheight=1)

        divider = ctk.CTkFrame(self, fg_color=theme.DIVIDER, height=1)
        divider.grid(row=0, column=0, sticky="ews")

    def _build_pager(self):
        pager = ctk.CTkFrame(self, fg_color="transparent", height=36)
        pager.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        pager.grid_columnconfigure(0, weight=1)
        pager.grid_columnconfigure(2, weight=1)

        self.prev_page_btn = ctk.CTkButton(
            pager,
            text="◀ Prev",
            width=80,
            height=28,
            corner_radius=6,
            fg_color=theme.CARD,
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_SECONDARY,
            font=theme.FONT_SMALL,
            command=self._go_prev_page,
        )
        self.prev_page_btn.grid(row=0, column=0, sticky="w", padx=4)

        self.page_label = ctk.CTkLabel(
            pager, text="", font=theme.FONT_SMALL, text_color=theme.TEXT_MUTED
        )
        self.page_label.grid(row=0, column=1)

        self.next_page_btn = ctk.CTkButton(
            pager,
            text="Next ▶",
            width=80,
            height=28,
            corner_radius=6,
            fg_color=theme.CARD,
            hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT_SECONDARY,
            font=theme.FONT_SMALL,
            command=self._go_next_page,
        )
        self.next_page_btn.grid(row=0, column=2, sticky="e", padx=4)

    def set_tracks(self, tracks, keep_page=False):
        self.tracks = tracks
        if not keep_page:
            self.page = 0
        max_page = max(0, (len(self.tracks) - 1) // PAGE_SIZE)
        self.page = min(self.page, max_page)
        self._render_page()

    @property
    def page_count(self):
        return max(1, (len(self.tracks) + PAGE_SIZE - 1) // PAGE_SIZE)

    def _go_prev_page(self):
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _go_next_page(self):
        if self.page < self.page_count - 1:
            self.page += 1
            self._render_page()

    def _current_page_tracks(self):
        start = self.page * PAGE_SIZE
        return self.tracks[start : start + PAGE_SIZE]

    def _render_page(self):
        # recyncels tracks, Creates/destroyes when diff in count
        page_tracks = self._current_page_tracks()

        self.empty_label.grid_forget()
        if not self.tracks:
            for r in self._row_pool:
                r.grid_forget()
            self.page_label.configure(text="No tracks")
            self.prev_page_btn.configure(state="disabled")
            self.next_page_btn.configure(state="disabled")
            self.empty_label.grid(row=0, column=0, pady=40)
            return

        needed = len(page_tracks)

        # grow if need more than built
        while len(self._row_pool) < needed:
            row = TrackRow(
                self.rows_container,
                show_album=self.show_album,
                show_remove=self.show_remove,
                on_click=self._on_row_click,
                on_double_click=self._on_row_double_click,
                on_remove=self._on_row_remove,
                on_drag_start=self._on_drag_start if self.reorderable else None,
                on_drag_motion=self._on_drag_motion if self.reorderable else None,
                on_drag_drop=self._on_drag_drop if self.reorderable else None,
                on_context_menu=self._on_row_context,
            )
            self._row_pool.append(row)

        # Hide extra rows
        for r in self._row_pool[needed:]:
            r.grid_forget()

        for i, track in enumerate(page_tracks):
            row = self._row_pool[i]
            row_id = track[self.row_id_key]
            row.bind_track(track, i, row_id)
            row.grid(row=i, column=0, sticky="ew", pady=(0, 1))
            row.set_playing(track["id"] == self.now_playing_id)
            row.set_selected(row_id == self.selected_row_id)

        self.rows_container.grid_columnconfigure(0, weight=1)

        start_num = self.page * PAGE_SIZE + 1
        end_num = self.page * PAGE_SIZE + len(page_tracks)
        self.page_label.configure(
            text=f"{start_num}-{end_num} of {len(self.tracks)}  ·  page {self.page + 1}/{self.page_count}"
        )
        self.prev_page_btn.configure(state="normal" if self.page > 0 else "disabled")
        self.next_page_btn.configure(
            state="normal" if self.page < self.page_count - 1 else "disabled"
        )

        # scroll to top
        try:
            self.rows_container._parent_canvas.yview_moveto(0)
        except Exception:
            pass

    @property
    def rows(self):
        return self._row_pool[: len(self._current_page_tracks())]

    def set_now_playing(self, track_id):
        self.now_playing_id = track_id
        for row in self.rows:
            row.set_playing(row.track is not None and row.track["id"] == track_id)

    #region events
    def _on_row_click(self, row):
        self.selected_row_id = row.row_id
        for r in self.rows:
            r.set_selected(r.row_id == row.row_id)

    def _on_row_double_click(self, row):
        if self._suppress_click_after_drag:
            return
        if self.on_play:
            # translate page-local index to an absolute index in self.tracks (this is for playing the song eventually)
            absolute_index = self.page * PAGE_SIZE + row.index
            self.on_play(row.track, absolute_index)

    def _on_row_remove(self, row):
        if self.on_remove:
            absolute_index = self.page * PAGE_SIZE + row.index
            self.on_remove(row.track, absolute_index)

    def _on_row_context(self, row, event):
        self._on_row_click(row)
        if self.on_context_menu:
            absolute_index = self.page * PAGE_SIZE + row.index
            self.on_context_menu(row.track, absolute_index, event)
    # reordering only exists across one page at a time
    # could probably be implemented better with chunk loading instead of pagination but
    # live laugh larp
    def _on_drag_start(self, row, event):
        if not self.reorderable:
            return
        self._drag_row = row
        self._drag_from_index = row.index
        self._suppress_click_after_drag = False

    def _on_drag_motion(self, row, event):
        if self._drag_row is None:
            return
        self._suppress_click_after_drag = True
        abs_y = row.winfo_rooty() + event.y
        target_index = self._drag_row.index
        for r in self.rows:
            try:
                top = r.winfo_rooty()
                bottom = top + r.winfo_height()
            except Exception:
                continue
            if top <= abs_y <= bottom:
                target_index = r.index
                break
        if target_index != self._drag_row.index:
            self._reposition(self._drag_row.index, target_index)

    def _reposition(self, from_index, to_index):
        # uses recycling for reodering
        start = self.page * PAGE_SIZE
        page_tracks = self.tracks[start : start + PAGE_SIZE]
        track = page_tracks.pop(from_index)
        page_tracks.insert(to_index, track)
        self.tracks[start : start + len(page_tracks)] = page_tracks

        lo, hi = min(from_index, to_index), max(from_index, to_index)
        for i in range(lo, hi + 1):
            row = self._row_pool[i]
            row.bind_track(page_tracks[i], i, page_tracks[i][self.row_id_key])
            row.grid(row=i, column=0, sticky="ew", pady=(0, 1))
            row.set_selected(True)
            if page_tracks[i][self.row_id_key] == (
                self._drag_row.row_id if self._drag_row else None
            ):
                self._drag_row = row

    def _on_drag_drop(self, row, event):
        if self._drag_row is not None and self.on_reorder:
            ordered_ids = [t[self.row_id_key] for t in self.tracks]
            self.on_reorder(ordered_ids)
        self._drag_row = None
        self.after(50, lambda: setattr(self, "_suppress_click_after_drag", False))
