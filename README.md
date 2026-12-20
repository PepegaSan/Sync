# Sync (Robocopy GUI)

A **Robocopy** front-end for Windows: define source/target pairs, pick common switches in plain language, run sync jobs on a timer, and optionally minimize to the **system tray**.

Good for keeping a NAS, backup drive, or second folder in sync without memorizing Robocopy flags.

## Features

- Multiple **jobs** (source → target) in one profile
- **Profiles** saved as JSON under `profiles/`
- Scheduled re-runs (interval in minutes)
- Optional **tray icon** (requires `pystray` + `Pillow`)
- Dry-run style option (“show only, do not copy”)

## Requirements

- Windows
- Python 3.10+ with **tkinter**
- **Robocopy** (built into Windows)

## Install

```bat
install.bat
```

Start with `start_robocopy_gui.vbs` or `python robocopy_gui.py`.

Copy `default_profile.example.json` to `default_profile.json` and add your own profiles in `profiles/`. These files are local and not committed.

## License

This project is licensed under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE).
