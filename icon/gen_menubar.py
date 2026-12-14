#!/usr/bin/env python3
"""Monochrome menu-bar template icon: a black padlock silhouette on transparent.
macOS renders template images correctly in light/dark menu bars."""
import sys
from PIL import Image, ImageDraw

OUT = sys.argv[1] if len(sys.argv) > 1 else "menubar.png"
SS = 8
N = 44
S = N * SS
cx = S / 2

mask = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(mask)
# body
bw = 0.30 * S
top = 0.42 * S
d.rounded_rectangle([cx - bw, top, cx + bw, 0.86 * S],
                    radius=int(0.07 * S), fill=255)
# shackle (arc + legs)
sh_r = 0.22 * S
sh_cy = 0.40 * S
sw = int(0.12 * S)
d.arc([cx - sh_r, sh_cy - sh_r, cx + sh_r, sh_cy + sh_r],
      start=180, end=360, fill=255, width=sw)
for lx in (cx - sh_r, cx + sh_r):
    d.line([(lx, sh_cy), (lx, top + 0.03 * S)], fill=255, width=sw)
# keyhole punched out
kcy = 0.60 * S
kr = 0.06 * S
d.ellipse([cx - kr, kcy - kr, cx + kr, kcy + kr], fill=0)
d.polygon([(cx - 0.035 * S, kcy), (cx + 0.035 * S, kcy),
           (cx + 0.055 * S, 0.76 * S), (cx - 0.055 * S, 0.76 * S)], fill=0)

mask = mask.resize((N, N), Image.LANCZOS)
out = Image.new("RGBA", (N, N), (0, 0, 0, 0))
out.putalpha(mask)  # black with the silhouette as alpha
out.save(OUT)
# also a @2x for retina menu bars
mask2 = Image.new("L", (S, S), 0)  # regenerate at 2x target
out2 = Image.new("RGBA", (N * 2, N * 2), (0, 0, 0, 0))
m2 = mask.resize((N * 2, N * 2), Image.LANCZOS)
out2.putalpha(m2)
out2.save(OUT.replace(".png", "@2x.png"))
print("wrote", OUT)
