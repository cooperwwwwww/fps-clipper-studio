# FPS Clipper Studio

Give it a folder of Apex Legends videos, press **Edit**, and get a finished montage. Windows only.

![The app: drop your videos, choose a song, press Edit](docs/home.png)

## Download

**[Download the latest version](https://github.com/cooperwwwwww/fps-clipper-studio/releases/latest)** for Windows 10 or 11, 64-bit.

1. Download the zip and unzip the whole folder.
2. Open `FPS Clipper Studio.exe`. Windows may say it doesn't know the app, because it isn't signed. If you trust it, choose **More info**, then **Run anyway**.
3. Choose your own logo in **Settings** if you want one.

## How to use it

1. Put your Apex videos in a folder. Folders inside it are searched too.
2. Drop the folder on the app, or click to choose it.
3. Press **Edit**.

It finds your kills, picks the best, cuts them to the song and makes a YouTube video and a TikTok. You can also get a CapCut project or a DaVinci Resolve timeline. Everything you made is under **My videos**.

Don't like a clip? Press **Change the clips** when the video is done, click the clips you don't want, and press **Export**. **Edit** leaves them out from then on. To choose before you edit, press **I want to choose the clips myself**.

## How it cuts

- Starts 0.25s before the first bullet and holds about half a second after the knock. What you see in the preview is what gets exported.
- Shows the logo after 3 clips, ending on the drop when the song allows it. Knocks land on the beat.
- Blurs your name and the kill feed, and adds the colour look.
- **Edit** takes the best kills, up to about 3 minutes: the ones with 120+ damage, under 3 seconds, from one magazine.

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
python tests/test_saving.py
python tests/test_folders.py
python tests/test_capcut.py
```

## Good to know

- It finds kills by the "Knocked down" message, so Control and other respawn modes don't work. Videos of other games and finished edits are skipped.
- It reads the 2560x1440 Apex HUD. Other 16:9 sizes are scaled. A big HUD update could make it miss kills.
- For other games, you show the app your kill icon once.
- Everything runs on your PC. Recordings, scans and settings stay out of this repository.
- Popular songs can get copyright claims. No songs are included.

Other people's work used here is listed in [THIRD-PARTY.txt](THIRD-PARTY.txt).
