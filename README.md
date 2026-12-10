# Photo Drop

Take a photo on your phone and it lands on your computer. No phone app needed, no cable, no cloud, no account.

## Download

| | |
|---|---|
| **Windows** 10 / 11 | [PhotoDrop-Windows.exe](https://github.com/AlienWeb-cloud/photo-drop/releases/latest/download/PhotoDrop-Windows.exe) |
| **Mac** (Apple silicon: M1 and newer) | [PhotoDrop-Mac.zip](https://github.com/AlienWeb-cloud/photo-drop/releases/latest/download/PhotoDrop-Mac.zip) |

All versions: [Releases](https://github.com/AlienWeb-cloud/photo-drop/releases)

## How it works

1. Open Photo Drop on your computer. A window shows a QR code.
2. Scan the QR code with your phone camera. Phone and computer must be on the same Wi-Fi. Add the page to your home screen for next time.
3. Tap **Take photo** or **From gallery**. Each photo shows a progress bar, then ✓ when it is on the computer.

The window shows **✓ Phone connected** as soon as your phone opens the page. It also lets you:

- **Change folder…** to choose where photos are saved (your Downloads folder at first). Your choice is remembered.
- **Open folder** to see what has arrived. Double-click a photo in the Received list to open it.
- **Pause** to stop receiving for a while. **Resume** turns it back on.
- **Copy link** to send the link to your phone another way.
- **New link** to make a new private link. The old one stops working.

On a Mac there is a 📷 in the menu bar while Photo Drop is running. It shows the link and lets you copy it, pause, open the folder or quit. Closing the window keeps Photo Drop running in the menu bar.

Files are saved as `20261210-003513-IMG_2865.jpeg`: the date and time, then the phone's file name. Originals are kept exactly as sent, never re-compressed. A name clash gets `-1`, `-2`, never an overwrite. Photos and videos up to 200 MB each.

## iPhone app

The web page works in any phone browser. The iPhone app adds:

- **Share → Photo Drop** from Photos, Camera, Files or any app that shares photos and videos. Pick up to 100 at a time.
- **Open in Photo Drop** for photos and videos in Files and Mail.
- Scan the QR code once in the app; every share after that goes straight to your computer.

Source: [`ios/`](ios). Open it with [XcodeGen](https://github.com/yonaskolb/XcodeGen) (`cd ios && xcodegen generate`), set your Team ID, and run it on your iPhone from Xcode.

## First run

The downloads are not signed with a paid developer certificate yet, so the computer asks once.

**Windows**
1. "Windows protected your PC" → **More info** → **Run anyway**.
2. When Windows Firewall asks, tick **both** boxes (Private and Public) and click **Allow**. Home Wi-Fi is often set to "Public", and then the phone can't connect if only Private is ticked.

**Mac**
1. Unzip and drag **Photo Drop** to Applications. Open it.
2. macOS says it can't check the app. Click **Done**, then open **System Settings → Privacy & Security**, scroll down, and click **Open Anyway** next to Photo Drop. Confirm with your password.
3. When asked *"Allow Photo Drop to find devices on local networks?"* click **Allow**. Without this the phone can't reach it.
4. When the first photo arrives, allow Photo Drop to use your Downloads folder.

## If the phone can't load the page

- **Same network.** Phone and computer must be on the same Wi-Fi or home network. Guest Wi-Fi usually blocks this. If the computer is not on a network, the window says so instead of showing a QR code.
- **Firewall.** Allow Photo Drop through the computer's firewall (see First run). On a Mac set to "Block all incoming connections", nothing gets through until that is turned off.
- **Type `http://`, not `https://`.** Photo Drop speaks plain http on your own network. If the phone tries https first, Photo Drop closes that attempt at once so the browser falls back. If Chrome shows "Connection is not secure", tap **Continue**.
- **Wi-Fi changed?** The window updates the QR code by itself. Scan it again.

## Security

- **Your network only.** Photo Drop answers only devices on your own network (home Wi-Fi, local network, or your Tailscale network). Requests from the internet are refused.
- **A private link.** The link holds a random 16-character key. Without it, every address is "not found". A device that tries 20 wrong links in 10 minutes is blocked. Use **New link** if a link got out, and **Pause** when you don't need it.
- **Upload only.** Nobody can list, download, change or delete files through Photo Drop.
- **Photos and videos only.** Each file is checked by its content, not just its name: jpg, png, heic, heif, avif, webp, gif, bmp, tiff, dng, jxl, mp4, m4v, mov, 3gp, webm, mkv, avi.
- **Safe names.** File names from the phone are cleaned, so an upload can't write outside the folder you chose.
- **Limits.** Up to 200 MB per file, 3 uploads at a time, 32 connections at a time. Idle connections are closed after 20 seconds.
- **Plain http.** Traffic on your network is not encrypted. Use Photo Drop on a network you trust (home or office), not on public Wi-Fi.
- If saving fails half-way (for example the disk is full), the unfinished file is left as `<name>.part`, so it is never mistaken for a finished photo.

## Run from source

Python 3.8 or newer. No other packages are needed. Install `segno` to see the QR code, and `pyobjc-framework-Cocoa` for the Mac menu-bar icon.

```bash
python3 app.py
```

Or without a window:

```bash
python3 server.py --dest ~/Pictures/Phone --port 8790
```

Self check: `python3 server.py --selftest`

## Licence

MIT
