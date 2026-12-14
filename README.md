# StreamDesk 2.0 for Fedora

A compact dark CustomTkinter frontend for yt-dlp.

## Features
- Compact desktop interface with eased progress-bar animation.
- Paste a URL and press Enter (or Load qualities); formats are fetched and listed.
- Optional clipboard URL detection (enabled by default; disable with its checkbox).
- Displays available format IDs, resolutions, extensions, estimated sizes, stream types and codecs.
- Best-available automatic format or manual format selection.
- Single video or playlist downloads.
- Progress, speed, ETA and transferred size.
- Retry and fragment retry settings; resumable partial downloads where supported.
- Cancel button (yt-dlp may finish the current internal operation before stopping).
- Optional metadata JSON, thumbnail and description.
- Download history.
- Diagnostics report with Python, yt-dlp, FFmpeg, download-folder and DNS checks.
- Friendly explanations for common DNS, HTTP 403/429, FFmpeg, format and storage errors.

## Install / upgrade
Extract this ZIP, open a terminal in the `StreamDesk` folder and run:

```bash
chmod +x install.sh
./install.sh
```

If an installation already exists, the installer asks before replacing it.
- Yes: replaces only `~/.local/share/streamdesk`, `~/.local/bin/streamdesk`, and the StreamDesk desktop launcher.
- No: exits without changing the existing installation.
- Downloaded videos in `~/Downloads` are not removed.

## Launch
```bash
~/.local/bin/streamdesk
```

## Notes
- The website controls which formats are available; StreamDesk can show all formats yt-dlp receives, not invent unavailable qualities.
- Playlist inspection displays the first item's formats; individual entries can differ.
- Some sites do not provide file-size estimates.
- DRM-protected streams are not supported.
- Site access restrictions, bot checks and server-side failures cannot always be fixed automatically.
- The app does not export browser cookies or passwords in diagnostic reports.
# StreamDesk-Video-Downloader-
# StreamDesk-Video-Downloader-
