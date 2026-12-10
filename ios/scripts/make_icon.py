"""Draw the Photo Drop iPhone icon (1024 px, no transparency): a photo frame with a down arrow.

    python3 scripts/make_icon.py App/Assets.xcassets/AppIcon.appiconset/icon-1024.png
"""
import sys
from PIL import Image, ImageDraw

out = sys.argv[1]
S = 1024
img = Image.new("RGB", (S, S))
d = ImageDraw.Draw(img)
top, bottom = (0x2F, 0x80, 0xED), (0x1A, 0x4F, 0xB8)
for y in range(S):
    t = y / (S - 1)
    d.line([(0, y), (S, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))

W = (255, 255, 255)
# photo frame
d.rounded_rectangle([200, 250, 824, 720], radius=70, outline=W, width=44)
# mountains + sun inside the frame
d.polygon([(250, 680), (420, 480), (530, 600), (610, 520), (774, 680)], fill=W)
d.ellipse([620, 320, 720, 420], fill=W)
# down arrow under the frame
d.polygon([(392, 760), (632, 760), (512, 900)], fill=W)
d.rectangle([487, 640, 537, 770], fill=W)
img.save(out, "PNG")
print("wrote", out, img.size, img.mode)
