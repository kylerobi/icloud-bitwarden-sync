#!/usr/bin/env python3
"""Generate the app icon (original art: padlock + sync arrows on a gradient
squircle). Writes icon_1024.png. Supersampled 2x for clean antialiasing."""
import math
import sys
from PIL import Image, ImageDraw

OUT = sys.argv[1] if len(sys.argv) > 1 else "icon_1024.png"
N = 1024
SS = 2
S = N * SS  # work size

def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))

TOP = (59, 130, 246)     # blue  #3B82F6
BOT = (67, 56, 202)      # indigo #4338CA
MID = lerp(TOP, BOT, 0.55)

img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

# --- gradient squircle background ---
grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
gd = ImageDraw.Draw(grad)
for y in range(S):
    gd.line([(0, y), (S, y)], fill=lerp(TOP, BOT, y / S) + (255,))
mask = Image.new("L", (S, S), 0)
md = ImageDraw.Draw(mask)
inset = int(0.085 * S)
md.rounded_rectangle([inset, inset, S - inset, S - inset],
                     radius=int(0.225 * S), fill=255)
img.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(img)
cx = cy = S / 2
WHITE = (255, 255, 255, 255)

# --- sync ring (two arcs with arrowheads), behind the lock ---
r = 0.315 * S
sw = int(0.052 * S)
ring = (255, 255, 255, 235)
box = [cx - r, cy - r, cx + r, cy + r]
# two opposing arcs, leaving gaps where the arrowheads go
d.arc(box, start=25, end=150, fill=ring, width=sw)
d.arc(box, start=205, end=330, fill=ring, width=sw)

def arrowhead(angle_deg, outward):
    a = math.radians(angle_deg)
    px, py = cx + r * math.cos(a), cy + r * math.sin(a)
    # tangent (direction of travel) and radial unit vectors
    tx, ty = -math.sin(a), math.cos(a)
    nx, ny = math.cos(a), math.sin(a)
    if not outward:
        tx, ty = -tx, -ty
    hl, hw = 0.085 * S, 0.062 * S
    tip = (px + tx * hl, py + ty * hl)
    b1 = (px + nx * hw, py + ny * hw)
    b2 = (px - nx * hw, py - ny * hw)
    d.polygon([tip, b1, b2], fill=ring)

arrowhead(150, outward=True)
arrowhead(330, outward=True)

# --- padlock (hero, white) ---
bw2 = 0.115 * S          # body half-width
body = [cx - bw2, cy - 0.02 * S, cx + bw2, cy + 0.20 * S]
# shackle: rounded arc + two legs
sh_r = 0.085 * S
sh_w = int(0.046 * S)
sh_cy = cy - 0.045 * S
d.arc([cx - sh_r, sh_cy - sh_r, cx + sh_r, sh_cy + sh_r],
      start=180, end=360, fill=WHITE, width=sh_w)
legtop = sh_cy
for lx in (cx - sh_r, cx + sh_r):
    d.line([(lx, legtop), (lx, body[1] + 0.02 * S)], fill=WHITE, width=sh_w)
d.rounded_rectangle(body, radius=int(0.035 * S), fill=WHITE)
# keyhole (cut-out look): circle + tapered stem in the gradient mid color
kh = MID + (255,)
kcy = cy + 0.07 * S
kr = 0.028 * S
d.ellipse([cx - kr, kcy - kr, cx + kr, kcy + kr], fill=kh)
d.polygon([(cx - 0.014 * S, kcy), (cx + 0.014 * S, kcy),
           (cx + 0.026 * S, kcy + 0.085 * S),
           (cx - 0.026 * S, kcy + 0.085 * S)], fill=kh)

img = img.resize((N, N), Image.LANCZOS)
img.save(OUT)
print("wrote", OUT)
