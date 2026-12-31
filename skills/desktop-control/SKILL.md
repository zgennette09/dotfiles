---
name: desktop-control
description: Inspect or control this CachyOS Hyprland desktop, windows, workspaces, monitors and application launching.
---
Use `hyprctl -j clients`, `hyprctl -j monitors`, `hyprctl -j workspaces` and `hyprctl -j binds` for discovery. Use Caelestia's CLI for application launch, wallpaper, clipboard, and special workspaces; check `caelestia --help` or subcommand help. Confirm the target window or workspace before dispatching. Hyprland uses Lua, with custom additions in `~/.config/caelestia/hypr-user.lua`. Preserve existing bindings and verify configuration with `hyprctl configerrors`.
