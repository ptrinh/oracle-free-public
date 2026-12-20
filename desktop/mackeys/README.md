# Mac-style keyboard for the Linux desktop

For when you open the desktop from a Mac (browser or RDP client). Installed per user, in the home directory
(a volume), so it survives recreating the container.

| Press on the Mac | Effect |
|---|---|
| Cmd+C / V / A / X / Z … | same as Ctrl+… (Cmd reaches Linux as the Win key, which is remapped to Ctrl) |
| Cmd+← / Cmd+→ | Home / End |
| Cmd+↑ / Cmd+↓ | Ctrl+Home / Ctrl+End |
| Option+← / Option+→ | Ctrl+← / Ctrl+→ (jump by word) |
| Option+Backspace | Ctrl+Backspace (delete word) |
| Cmd+Backspace | delete to start of line (`mac-killline`) |

## How it works

- `xkb/` — XKB keymap: option `altwin:ctrl_win` plus a `MACNAV` type that uses `RedirectKey` for the arrow keys and Backspace.
  Cmd+Backspace becomes F13.
- `mackeys` — loads the keymap. `mackeys watch` reloads it whenever xrdp clears it (which happens **on every reconnect**);
  `mackeys off` turns it off. `mackeys.desktop` makes XFCE run `mackeys watch` at login.
- `mac-killline` — run by XFCE on F13: sends Ctrl+U to terminals, Shift+Home then Backspace to other apps.
  It must `xdotool keyup BackSpace` first: while the key is held XFCE has the keyboard grabbed, so synthetic keys do not reach the app.
- Log: `~/.cache/mackeys.log`.

## Install for one user (inside the container, as that user, in the desktop session)

```sh
install -D mackeys mac-killline -t ~/.local/bin/
install -D -m644 xkb/types/maclike ~/.xkb/types/maclike
install -D -m644 xkb/symbols/maclike ~/.xkb/symbols/maclike
install -D -m644 mackeys.desktop ~/.config/autostart/mackeys.desktop
xfconf-query -c xfce4-keyboard-shortcuts -p /commands/custom/F13 -n -t string -s "$HOME/.local/bin/mac-killline"
~/.local/bin/mackeys watch &
# Tilix: Cmd+V pastes, selecting copies, Cmd+A selects all
gsettings set com.gexperts.Tilix.Keybindings terminal-paste '<Primary>v'
gsettings set com.gexperts.Tilix.Keybindings terminal-select-all '<Primary>a'
gsettings set com.gexperts.Tilix.Settings copy-on-select true
```

## Trade-offs / not finished

- Cmd and Ctrl are the same key: real Ctrl + ←/→ also becomes Home/End; in a terminal Cmd+C interrupts (Ctrl+C).
- The Win key no longer opens the XFCE menu; from a Windows RDP client the Win key becomes Ctrl too.
- Cmd+W/Q/T are taken by the browser on the Mac (Cmd+W closes the desktop tab).
- Option+←/→: verified on the Linux side with synthetic keys, but reported as not working through the web client on a Mac —
  unclear whether the web client sends Option as Alt. To test: `cat -v` in Tilix, press Option+←, expect `^[[1;5D`.
