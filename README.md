# FPS Clipper Studio

Finds your knocks in Apex Legends recordings and turns the ones you pick into a finished video. Windows only.

## Download

**[Download the latest version](https://github.com/cooperwwwwww/fps-clipper-studio/releases/latest)** for Windows 10 or 11, 64-bit.

1. Download the zip and unzip the whole folder.
2. Open `FPS Clipper Studio.exe`. Windows may say it doesn't know the app, because it isn't signed. If you trust it, choose **More info**, then **Run anyway**.
3. In **Settings**, choose the folder your Apex recordings are in, and your own logo if you want one.

![The export page](docs/export.png)

## How to use it

1. **Pick clips.** Click a clip to watch it, and click its box to put it in your video. **Pick the best for me** does it for you. Narrow the list to your best kills, a day or a damage, and use **Undo** if you change your mind.
2. **Export.** Choose any of: YouTube video, TikTok video, CapCut project, DaVinci Resolve timeline. Change the song if you want.
3. **Done.** Watch it, or open it in CapCut or Resolve. Everything you made is under **My exports**.

Every clip you tick is used. Only the TikTok is shortened, to the best ones, if you picked more than fit.

## How it cuts

- Starts 0.25s before the first bullet and holds about half a second after the knock. What you see in the preview is what gets exported.
- Shows the logo after 3 clips, ending on the drop when the song allows it. Knocks land on the beat.
- Blurs your name and the kill feed, and adds the colour look.
- **Pick the best for me** takes kills with 120+ damage, under 3 seconds, from one magazine.

You can change all of this in **Settings**.

## CapCut and Resolve

**Open in CapCut** adds the project next to your other CapCut projects and changes none of them. Every clip, the logo and the song stay separate. CapCut for Windows has to be installed and opened once first.

**Use in Resolve** copies the timeline's path. In Resolve, use File > Import > Timeline and paste it.

Keep the export's folder in `Videos\FPS Clipper Edits`, because both use the clips inside it.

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

Run the tests:

```powershell
python tests/test_picks.py
python tests/test_capcut.py
```

## Good to know

- It reads the 2560x1440 Apex HUD. Other 16:9 sizes are scaled. A big HUD update could make it miss kills.
- For other games, you show the app your kill icon once.
- Everything runs on your PC. Recordings, scans and settings stay out of this repository.
- Popular songs can get copyright claims. No songs are included.

Other people's work used here is listed in [THIRD-PARTY.txt](THIRD-PARTY.txt).
