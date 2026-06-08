# Integration Recipes

tagarela is most effective when bound to system hotkeys, wired into your screen reader or browser, or integrated into your document viewers.

## Screen Readers & Browsers: Speech Dispatcher

[Speech Dispatcher](https://freebsoft.org/speechd) is the standard speech layer on Linux desktops. Registering tagarela as a Speech Dispatcher output module makes it available as a system voice to every Speech Dispatcher client, including:

- **Firefox** Reader Mode &rarr; **Narrate** ("Listen to this page")
- **Orca** screen reader (GNOME)
- **KDE** "Read Text" / Plasma accessibility
- `spd-say` on the command line

Because tagarela detects the language of each sentence and switches voice automatically, a single tagarela voice reads mixed-language pages correctly &mdash; no per-voice language juggling in the client.

Voice switching covers the languages configured in `[voices]` (Portuguese, English, French, Spanish, and Italian by default). Text in any other language &mdash; German, for instance &mdash; is read with the closest configured voice and will be mispronounced; see [Adding Languages](configuration.md#adding-languages).

### Setup

1. Install the module config (included in `integrations/speech-dispatcher/`):
   ```bash
   mkdir -p ~/.config/speech-dispatcher/modules/
   cp integrations/speech-dispatcher/tagarela-generic.conf \
      ~/.config/speech-dispatcher/modules/
   ```
2. Register the module. Edit `~/.config/speech-dispatcher/speechd.conf` (copy it from `/etc/speech-dispatcher/speechd.conf` if it does not exist yet) and add:
   ```conf
   AddModule "tagarela" "sd_generic" "tagarela-generic.conf"
   ```
   To make tagarela the default voice for every client, also set:
   ```conf
   DefaultModule tagarela
   ```
3. Make sure the server is running (see [Systemd User Service](#systemd-user-service) to start it automatically on login):
   ```bash
   tagarela serve
   ```
4. Restart Speech Dispatcher so it picks up the new module:
   ```bash
   pkill speech-dispatch    # daemon respawns on the next request
   # systemd users: systemctl --user restart speech-dispatcher.service
   # (or simply log out and back in)
   ```
5. Test it:
   ```bash
   spd-say -w -o tagarela "Hello from tagarela"   # -w: wait for the whole phrase
   ```

### Firefox Narrate

With `DefaultModule tagarela` set (or after selecting it in your desktop's text-to-speech settings), open any article in Firefox, click the Reader Mode icon in the address bar, then press the **Narrate** (headphones) button. The speed slider maps to tagarela's playback speed; voice selection is handled automatically per language.

### Requirements & notes

- `tagarela` must be on your `PATH` (the installer symlinks it into `~/.local/bin`). The module will not load if it is missing.
- Audio is played by `aplay` (from `alsa-utils`). To use PulseAudio/PipeWire or sox instead, edit the `GenericExecuteSynth` line in the config &mdash; alternative commands are documented inline.
- The client rate slider is mapped to a 0.5x&ndash;1.5x speed range; see the comments in `tagarela-generic.conf` for the exact mapping.

### Troubleshooting

- **You hear "This is the dummy output module".** Speech Dispatcher could not load the `tagarela` module and fell back to its built-in dummy. List the loaded modules:
  ```bash
  spd-say -O    # the output must include: tagarela
  ```
  The module name is **`tagarela`** &mdash; the file is called `tagarela-generic.conf` only because it uses the `sd_generic` driver. The name in `AddModule`, `DefaultModule`, and `spd-say -o` must all be `tagarela`. After any config change, restart Speech Dispatcher (step 4 above).
- **It works in a terminal but not in Firefox/Orca.** Desktop apps spawn Speech Dispatcher from your graphical session, which may not have `~/.local/bin` on `PATH`; the module then fails its `GenericCmdDependency` check and is skipped. Confirm with `spd-say -O` run from a normal desktop terminal, or hard-code an absolute path to `tagarela` in the `GenericExecuteSynth` and `GenericCmdDependency` lines of `tagarela-generic.conf`.
- **The last sentence is cut off with `spd-say` (but not in Orca, Firefox, or KDE).** A fire-and-forget `spd-say -o tagarela "..."` disconnects the moment the text is sent, and Speech Dispatcher's generic module then kills the playback process group &mdash; cutting off whatever audio was still draining (typically the final sentence). This is Speech Dispatcher behaviour, not a tagarela bug; the same instant teardown is what lets assistive clients stop speech immediately on navigation. Keep the connection open until playback finishes by adding `-w`:
  ```bash
  spd-say -w -o tagarela "Testando, 1, 2, 3... Como diria Lafaiete: je m'apelle Lafayette"
  ```
  Persistent clients (Orca, Firefox Narrate, KDE) hold the connection open for the whole utterance and are unaffected.

## Systemd User Service

To run the tagarela server automatically on login:

1. Install the service file (included in `integrations/systemd/`):
   ```bash
   mkdir -p ~/.config/systemd/user/
   cp integrations/systemd/tagarela-server.service ~/.config/systemd/user/
   ```
2. Reload and enable:
   ```bash
   systemctl --user daemon-reload
   systemctl --user enable --now tagarela-server
   ```

## Document Viewer: Zathura

Zathura can be configured to send the current selection to tagarela.

Add the following to your `~/.config/zathura/zathurarc`:

```conf
map <C-s> exec "tagarela speak --source primary"
map <C-p> exec "tagarela pause"
map <C-r> exec "tagarela resume"
map <C-q> exec "tagarela stop"
```

*Note: The `tagarela` CLI must be on your `PATH` (the installer symlinks it into `~/.local/bin`). A ready-to-use config is in `integrations/zathurarc.example`.*

## Window Manager Hotkeys

You can map keys to read the current primary selection (highlighted text) or control playback globally.

### Hyprland (Wayland)

Add to `hyprland.conf`:

```conf
bind = SUPER, S, exec, tagarela speak --source primary
bind = SUPER, P, exec, tagarela pause
bind = SUPER SHIFT, P, exec, tagarela resume
bind = SUPER SHIFT, S, exec, tagarela stop
```

### i3 (X11)

Add to your i3 `config`:

```conf
bindsym $mod+s exec tagarela speak --source primary
bindsym $mod+p exec tagarela pause
bindsym $mod+Shift+p exec tagarela resume
bindsym $mod+Shift+s exec tagarela stop
```

### sxhkd (X11)

Add to `sxhkdrc`:

```conf
super + s
    tagarela speak --source primary

super + p
    tagarela pause

super + shift + p
    tagarela resume

super + shift + s
    tagarela stop
```

## Desktop Clipboard

tagarela uses `xclip` for X11 and `wl-clipboard` for Wayland.

- To speak the contents of the primary selection (highlighted text):
  ```bash
  tagarela speak --source primary
  ```
- To speak the contents of the clipboard (Ctrl+C):
  ```bash
  tagarela speak --source clipboard
  ```
