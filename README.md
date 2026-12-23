# FPS Clipper Studio

![The My style page](docs/my-style.png)

Finds your knocks in Apex Legends recordings and turns them into a finished montage. Windows only.

Press **Make my edit** and you get:

- the full video, 1440p at 60 fps
- a vertical version for TikTok
- a timeline for DaVinci Resolve
- a widescreen and a vertical CapCut project

## How it cuts

- Starts 0.25s or less before the first bullet, and holds about half a second after the knock.
- Uses kills with 120+ damage that took under 3 seconds and one magazine. Repeats and assists are skipped.
- Shows the logo after 3 clips, ending on the drop. Knocks land on the beat.
- Blurs your name and the kill feed, and adds the colour look.

You can change the timing, damage, song, logo and look under **My style**.

## CapCut

Open **Finished edits** and press **Open in CapCut**. The project is added next to your other CapCut projects, and none of them are changed. Every clip, the logo and the song stay separate, so you can keep editing.

CapCut for Windows has to be installed and opened once first. If its projects are somewhere unusual, choose that folder under **Settings**. Keep the edit's folder in `Videos\FPS Clipper Edits`, because the project uses the clips inside it.

## DaVinci Resolve

Press **Copy Resolve path**, then use File > Import > Timeline in Resolve and paste it.

## Run it from source

Needs Python 3.12. An NVIDIA card makes it much faster.

```powershell
pip install -r requirements.txt
python src/portable_entry.py
```

Build the app:

```powershell
pyinstaller "FPS Clipper Studio.spec" --noconfirm
```

Check the CapCut projects:

```powershell
python tests/test_capcut.py
```

## Good to know

- **Make my edit** reads the 2560x1440 Apex HUD. Other 16:9 sizes are scaled. A big HUD update could make it miss kills.
- For other games, mark your kill icon once, then export a timeline.
- Everything runs on your PC. Recordings, scans and settings stay out of this repository.
- Popular songs can get copyright claims. No songs are included.

Other people's work used here is listed in [THIRD-PARTY.txt](THIRD-PARTY.txt).
