"""Music and sound effects.

    audio = AudioManager(settings)
    audio.play_music("menu")    # Assets/Audio/Music/menu.ogg, looped, fades from the last track
    audio.stop_music()
    audio.play_sfx("click")     # Assets/Audio/SFX/click.wav (or .ogg), or a full path
    audio.update(dt)            # once per frame: runs fades and picks up volume changes

Volumes come straight from the settings dict, so moving a slider is heard on
the next frame. A missing audio device, file or codec never crashes the game:
it prints one warning and that sound stays silent.

(19f.1.6) Your own music: a file in UserData/music with the name of one of the game's own
tracks (menu.ogg, battle.ogg) plays instead of it, on your computer only. One that can't be
played is passed over for the game's. Worlds' own tracks aren't touched.
"""
import os
from pathlib import Path
from typing import Any

import pygame

from paths import MUSIC_DIR, SFX_DIR, USER_MUSIC_DIR

AUDIO_EXTENSIONS = (".ogg", ".wav", ".mp3")

# Slider position -> loudness. Ears hear volume on a curve, so a straight line
# makes the bottom half of a slider do almost nothing. 2 feels even; 1 is linear.
VOLUME_CURVE = 2.0

MUSIC_FADE = 0.6  # seconds to fade a track out or in


class AudioManager:
    def __init__(self, settings, music_dir=MUSIC_DIR, sfx_dir=SFX_DIR, own_music_dir=USER_MUSIC_DIR):
        self.settings = settings
        self.music_dir = Path(music_dir)
        self.sfx_dir = Path(sfx_dir)
        self.own_music_dir = Path(own_music_dir)
        self._bad_own = set()   # your own tracks that wouldn't play

        self._sounds = {}       # name -> pygame Sound, or None if it couldn't load
        self._warned = set()    # names already reported, so warnings print once

        self._wanted = None     # track the game asked for most recently
        self._loaded = None     # track actually loaded in the music player
        self._next = None       # (name, path) waiting for the current track to fade out
        self._fade = 0.0        # 0.0 silent .. 1.0 full, multiplied into the music volume
        self._fade_dir = 0      # -1 fading out, +1 fading in, 0 steady
        self._applied = None    # music volume last sent to pygame

        self.enabled = self._init_mixer()

    # --- Volume ---

    def music_volume(self):
        return self._channel_volume("music")

    def sfx_volume(self):
        return self._channel_volume("sfx")

    def _channel_volume(self, channel):
        if self.settings["muted"]:
            return 0.0
        return (self.settings["master"] * self.settings[channel]) ** VOLUME_CURVE

    # --- Sound effects ---

    def preload(self, *names):
        """Load sounds now, so their first play doesn't stutter while reading the disk."""
        for name in names:
            self._get_sound(name)

    def play_sfx(self, name):
        if not self.enabled:
            return
        volume = self.sfx_volume()
        if volume <= 0:
            return
        sound = self._get_sound(name)
        if sound is None:
            return
        sound.set_volume(volume)
        sound.play()

    def _get_sound(self, name) -> Any:
        """A cached Sound for a name in Assets/Audio/SFX, or for a full file path."""
        if not self.enabled:
            return None
        key = str(name)
        if key not in self._sounds:
            self._sounds[key] = None
            if isinstance(name, os.PathLike):
                path = Path(name) if Path(name).is_file() else None
                if path is None:
                    self._warn(f"sound:{key}", f"Sound file not found: {name}")
            else:
                path = self._find(self.sfx_dir, name, "sound")
            if path is not None:
                try:
                    self._sounds[key] = pygame.mixer.Sound(str(path))
                except (pygame.error, OSError) as err:
                    self._warn(f"sound:{key}", f"Could not load sound {path.name}: {err}")
        return self._sounds[key]

    # --- Music ---

    def play_music(self, name):
        """Switch to a looping track, fading out the current one first.

        `name` is a file name without extension (looked up in Assets/Audio/Music),
        or a full path. Asking for the track that's already playing does nothing.
        """
        if name == self._wanted:
            return
        self._wanted = name
        if not self.enabled:
            return

        if name == self._loaded:
            # Changed our mind while it was fading out: bring it back
            self._next = None
            self._fade_dir = 1
            return

        path = self._resolve_music(name)
        if path is None:
            self._next = None
            self._fade_out_current()
            return

        self._next = (name, path)
        if self._loaded is None:
            self._start_next()
        else:
            self._fade_dir = -1

    @property
    def wanted(self):
        """(19f.1.5) What was last asked to play (a name or a path), or None for silence."""
        return self._wanted

    def stop_music(self):
        self._wanted = None
        self._next = None
        if self.enabled:
            self._fade_out_current()

    def update(self, dt):
        """Call once per frame with the frame time in seconds."""
        if not self.enabled:
            return

        step = min(max(dt, 0.0), 0.25) / MUSIC_FADE  # clamp so a hitch can't skip a fade
        if self._fade_dir < 0:
            self._fade = max(0.0, self._fade - step)
            if self._fade == 0.0:
                self._stop_loaded()
                if self._next:
                    self._start_next()
        elif self._fade_dir > 0:
            self._fade = min(1.0, self._fade + step)
            if self._fade == 1.0:
                self._fade_dir = 0

        self._apply_music_volume()

    def _resolve_music(self, name):
        if isinstance(name, os.PathLike):
            path = Path(name)
            if path.is_file():
                return path
            self._warn(f"music:{name}", f"Music file not found: {path}")
            return None
        return self._own_music(name) or self._find(self.music_dir, name, "music")

    def _own_music(self, name):
        """Your own file for one of the game's tracks, or None."""
        for ext in AUDIO_EXTENSIONS:
            path = self.own_music_dir / f"{name}{ext}"
            if path not in self._bad_own and path.is_file():
                return path
        return None

    def _start_next(self):
        name, path = self._next
        self._next = None
        try:
            pygame.mixer.music.load(str(path))
            # pygame resets the music volume on load, so start silent and fade in
            pygame.mixer.music.set_volume(0.0)
            pygame.mixer.music.play(loops=-1)
        except (pygame.error, OSError) as err:
            self._warn(f"music:{path}", f"Could not play music {path.name}: {err}")
            if path.parent == self.own_music_dir:   # your own one: the game's plays instead
                self._bad_own.add(path)
                path = self._resolve_music(name)
                if path is not None:
                    self._next = (name, path)
                    return self._start_next()
            self._loaded = None
            self._fade_dir = 0
            return None
        self._loaded = name
        self._fade = 0.0
        self._fade_dir = 1
        self._applied = 0.0
        return None

    def _fade_out_current(self):
        if self._loaded is not None:
            self._fade_dir = -1

    def _stop_loaded(self):
        pygame.mixer.music.stop()
        self._loaded = None
        self._fade_dir = 0

    def _apply_music_volume(self):
        if self._loaded is None:
            return
        volume = round(self.music_volume() * self._fade, 4)
        if volume != self._applied:
            pygame.mixer.music.set_volume(volume)
            self._applied = volume

    # --- Helpers ---

    @staticmethod
    def _init_mixer():
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
        except (pygame.error, NotImplementedError) as err:
            # No sound card, no audio driver, or pygame built without the mixer
            print(f"[audio] Sound is off: {err}")
            return False
        return True

    def _find(self, folder, name, kind):
        for ext in AUDIO_EXTENSIONS:
            path = folder / f"{name}{ext}"
            if path.is_file():
                return path
        self._warn(f"{kind}:{name}",
                   f"No {kind} file named '{name}' in {folder} "
                   f"(tried {', '.join(AUDIO_EXTENSIONS)}). It will be silent.")
        return None

    def _warn(self, key, message):
        if key not in self._warned:
            self._warned.add(key)
            print(f"[audio] {message}")
