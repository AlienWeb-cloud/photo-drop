# Photo Drop

Take a photo on your phone and it lands in your computer's Downloads folder. No app, no cable, no cloud, no account.

One Python file, one HTML page, no dependencies. The page is two big buttons: **Take photo** and **From gallery**.

## Use it

```bash
python3 server.py
```

It prints a link like `http://192.168.1.20:8790/Ab3xYz9Qk2Lm/`. Open that link on your phone (same Wi-Fi as the computer) and add it to your home screen.

- **Take photo** opens the camera. Take the shot and it is saved.
- **From gallery** picks one or many photos or videos and sends them all.
- Each one shows a ✓ when it is on the computer.

Files are saved as `20261210-003513-IMG_2865.jpeg`: the date and time, then the phone's file name. Originals are kept as sent, never re-compressed. A name clash gets `-1`, `-2`, never an overwrite.

Options:

```bash
python3 server.py --dest ~/Pictures/Phone --port 8790
```

## If the phone can't load the page

- **macOS firewall.** If it is set to block all incoming connections, the phone gets nothing. Allow Python in System Settings → Network → Firewall, or:
  ```bash
  sudo /usr/libexec/ApplicationFirewall/socketfilterfw --setblockall off
  ```
- **Type `http://`, not `https://`.** The server speaks plain http on your home network. If the phone tries https first, the server closes that attempt at once so the browser falls back to http. If Chrome shows "Connection is not secure", tap Continue.
- **Same network.** The phone and the computer must be on the same Wi-Fi or LAN, or the same Tailscale network.

## Safety

- The random key in the link is the only lock. Anyone with the link on your network can upload; nobody can list, download or delete files. Delete `key.txt` to make a new link.
- Only photo and video file types are accepted (jpg, jpeg, png, heic, heif, webp, gif, dng, mp4, mov, 3gp, webm), up to 200 MB each.
- File names from the phone are cleaned, so an upload can't write outside the folder you chose.
- Plain http: use it on a network you trust, not on public Wi-Fi.

## Requirements

Python 3.8 or newer. Tested with Python 3.14 on macOS and with Safari on iPhone.

## Licence

MIT
