# Photo Drop

Take a photo on your phone and it lands on your computer. No phone app, no cable, no cloud, no account.

## Download

| | |
|---|---|
| **Windows** | [PhotoDrop-Windows.exe](https://github.com/AlienWeb-cloud/photo-drop/releases/latest/download/PhotoDrop-Windows.exe) |
| **Mac** (Apple silicon) | [PhotoDrop-Mac.zip](https://github.com/AlienWeb-cloud/photo-drop/releases/latest/download/PhotoDrop-Mac.zip) |

All versions: [Releases](https://github.com/AlienWeb-cloud/photo-drop/releases)

## How it works

1. Open Photo Drop on your computer. A window shows a QR code.
2. Scan the QR code with your phone camera (phone and computer on the same Wi-Fi). Add the page to your home screen for next time.
3. Tap **Take photo** or **From gallery**. Each photo shows a ✓ when it is on the computer.

In the window you can:

- **Change folder…** to choose where photos are saved (Downloads at first). Your choice is remembered.
- **Open folder** to see what has arrived.
- **Copy link** to send the link to your phone another way.
- **New link** to make a new private link. The old one stops working.
- See a live list of photos as they arrive.

Files are saved as `20261210-003513-IMG_2865.jpeg` (date, time, then the phone's file name). Originals are kept exactly as sent, never re-compressed. A name clash gets `-1`, `-2`, never an overwrite. Photos and videos up to 200 MB each.

## First run

The downloads are not signed with a paid developer certificate yet, so the computer asks once:

- **Windows:** "Windows protected your PC" → **More info** → **Run anyway**. Then, when the firewall asks, tick **Private networks** and **Allow**.
- **Mac:** unzip, move **Photo Drop** to Applications, then **right-click → Open → Open**. When it asks *"Allow Photo Drop to find devices on local networks?"* click **Allow**, or the phone can't reach it. If the Mac firewall is on, click **Allow** when it asks about incoming connections. When the first photo arrives the Mac asks to let Photo Drop use your Downloads folder: click **Allow**.

## If the phone can't load the page

- **Same network.** Phone and computer must be on the same Wi-Fi or LAN. Guest Wi-Fi often blocks this.
- **Firewall.** Allow Photo Drop through the computer's firewall (see First run). On a Mac set to "Block all incoming connections" nothing gets through until that is turned off.
- **Type `http://`, not `https://`.** It speaks plain http on your own network. If the phone tries https first, Photo Drop closes that attempt at once so the browser falls back. If Chrome shows "Connection is not secure", tap **Continue**.
- **Wi-Fi changed?** The window updates the QR code by itself. Scan it again.

## Safety

- The random key in the link is the only lock. Anyone with the link on your network can upload; nobody can list, download or delete files. Use **New link** if a link got out.
- Only photo and video types are accepted (jpg, jpeg, png, heic, heif, webp, gif, dng, mp4, mov, 3gp, webm).
- File names from the phone are cleaned, so an upload can't write outside the folder you chose.
- Plain http: use it on a network you trust, not on public Wi-Fi.

## Run from source

Python 3.8 or newer, no other packages needed (install `segno` to see the QR code).

```bash
python3 app.py
```

Or without a window:

```bash
python3 server.py --dest ~/Pictures/Phone --port 8790
```

## Licence

MIT
