# Integration Recipes

tagarela is most effective when bound to system hotkeys or integrated into your document viewers.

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
