"""
pygame.mixer.music does not natively support arbitrary seek for MP3/FLAC in a
sample-accurate way across formats, so i implemented seek via stop+play(start=offset)
track elapsed time manually since pygame doesn't expose absolute position anywhere :c
"""

import pygame
import threading
import time


class PlaybackEngine:
    """
    Callbacks (set these attributes to functions):
        on_track_end()       -- called when a track finishes naturally (not on manual stop/skip)
        on_position_tick(pos_seconds) -- called ~4x/sec while playing
    """

    def __init__(self):
        if not pygame.display.get_init():
            pygame.display.init()
        pygame.mixer.init()
        self.on_track_end = None
        self.on_position_tick = None

        self._current_path = None
        self._duration = 0.0
        self._offset = (
            0.0  # seconds into the track where current playback segment started
        )
        self._segment_start_clock = None  # time.time() when current segment started
        self._paused = False
        self._volume = 0.7
        pygame.mixer.music.set_volume(self._volume)

        self._lock = threading.Lock()
        self._watch_thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._stop_watch = False
        self._suppress_end_event = False
        self._playback_generation = 0

        pygame.mixer.music.set_endevent(pygame.USEREVENT + 1)
        self._watch_thread.start()

    #region lifecycle
    def load_and_play(self, path, duration, start_offset=0.0):
        with self._lock:
            self._suppress_end_event = True
            try:
                pygame.mixer.music.load(path)
                pygame.mixer.music.play(start=start_offset)
            except pygame.error:
                # FLAC files reject a start offset on load retry from 0
                pygame.mixer.music.play(start=0.0)
                start_offset = 0.0
            self._current_path = path
            self._duration = duration
            self._offset = start_offset
            self._segment_start_clock = time.time()
            self._paused = False
            self._suppress_end_event = False
            self._playback_generation += 1

    def pause(self):
        with self._lock:
            if not self._paused:
                pygame.mixer.music.pause()
                self._offset = self._current_position_unlocked()
                self._paused = True

    def resume(self):
        with self._lock:
            if self._paused:
                pygame.mixer.music.unpause()
                self._segment_start_clock = time.time()
                self._paused = False

    def stop(self):
        with self._lock:
            self._suppress_end_event = True
            pygame.mixer.music.stop()
            self._current_path = None
            self._offset = 0.0
            self._segment_start_clock = None
            self._suppress_end_event = False

    def seek(self, position_seconds):
        if self._current_path is None:
            return
        position_seconds = max(0.0, min(position_seconds, self._duration))
        was_paused = self._paused
        self.load_and_play(
            self._current_path, self._duration, start_offset=position_seconds
        )
        if was_paused:
            self.pause()

    def set_volume(self, volume_0_to_1):
        self._volume = max(0.0, min(1.0, volume_0_to_1))
        pygame.mixer.music.set_volume(self._volume)

    def get_volume(self):
        return self._volume

    #region status
    def _current_position_unlocked(self):
        if self._current_path is None:
            return 0.0
        if self._paused or self._segment_start_clock is None:
            return self._offset
        elapsed = time.time() - self._segment_start_clock
        return min(self._offset + elapsed, self._duration)

    def current_position(self):
        with self._lock:
            return self._current_position_unlocked()

    def is_playing(self):
        return self._current_path is not None and not self._paused

    def is_paused(self):
        return self._paused

    def is_loaded(self):
        return self._current_path is not None

    #region internals
    def _watch_loop(self):
        # poll for music end events and duration based fallback.
        ended_generation = -1
        while not self._stop_watch:
            try:
                for event in pygame.event.get():
                    if event.type == pygame.USEREVENT + 1:
                        with self._lock:
                            suppressed = self._suppress_end_event
                            had_track = self._current_path is not None
                            gen = self._playback_generation
                        if not suppressed and had_track and gen != ended_generation:
                            ended_generation = gen
                            if self.on_track_end:
                                self.on_track_end()
            except pygame.error:
                pass

            with self._lock:
                had_track = self._current_path is not None
                suppressed = self._suppress_end_event
                pos = self._current_position_unlocked()
                duration = self._duration
                paused = self._paused
                gen = self._playback_generation

            if had_track and not paused and not suppressed and gen != ended_generation:
                if duration > 0 and pos >= duration - 0.05:
                    ended_generation = gen
                    if self.on_track_end:
                        self.on_track_end()

            if self.on_position_tick and had_track:
                self.on_position_tick(pos)

            time.sleep(0.2)

    def shutdown(self):
        self._stop_watch = True
        try:
            pygame.mixer.music.stop()
        except pygame.error:
            pass
