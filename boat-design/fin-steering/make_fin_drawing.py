"""Draw the twin air-fin steering for Nirmal Dhara Jalyan (top view, side view,
linkage detail, parts and steps) as an HTML page; render it to PNG with a browser.

Shown for 8-inch props on motors 300 mm apart. Every number is in mm.
"""
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))

S = 300            # motor shaft spacing
PROP_D = 203       # 8-inch prop
HUB = 250          # motor shaft height above the deck
PROP_GAP = 35      # tower back face to prop plane
HINGE_BACK = 50    # prop plane to fin hinge
HORN = 20          # horn and servo-arm length
FIN_W, FIN_H = 100, 180
FIN_LEAD = 10      # hinge sits 10 mm behind the fin's front edge
PLATE_DROP = 120   # plate top below the motor shaft
FIN_BOTTOM = 100   # fin bottom below the motor shaft

INK, MUTED, FIN, LINK, AIR, WOOD = "#1b2530", "#6b7785", "#2f6fd6", "#e0452b", "#18a5c4", "#d9b98c"


def line(x1, y1, x2, y2, c=INK, w=2, dash=None, cap="round"):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{c}" stroke-width="{w}" stroke-linecap="{cap}"{d}/>'


def rect(x, y, w, h, fill="none", c=INK, sw=2, dash=None, rx=0):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{c}" stroke-width="{sw}"{d}/>'


def text(x, y, s, size=17, c=INK, anchor="middle", weight=400, rot=0):
    r = f' transform="rotate({rot} {x:.1f} {y:.1f})"' if rot else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{c}" text-anchor="{anchor}" '
            f'font-weight="{weight}" font-family="Arial, Helvetica, sans-serif"{r}>{s}</text>')


def arrow(x1, y1, x2, y2, c=AIR, w=3):
    a = math.atan2(y2 - y1, x2 - x1)
    h = [(x2 - 12 * math.cos(a - 0.45), y2 - 12 * math.sin(a - 0.45)),
         (x2 - 12 * math.cos(a + 0.45), y2 - 12 * math.sin(a + 0.45))]
    return line(x1, y1, x2, y2, c, w) + f'<polygon points="{x2:.1f},{y2:.1f} {h[0][0]:.1f},{h[0][1]:.1f} {h[1][0]:.1f},{h[1][1]:.1f}" fill="{c}"/>'


def dim(x1, y1, x2, y2, label, off=0, c="#0b7a8c", size=16, side=-1):
    """Dimension line with end ticks; label above (horizontal) or left (vertical)."""
    out = line(x1, y1, x2, y2, c, 1.5)
    a = math.atan2(y2 - y1, x2 - x1)
    nx, ny = -math.sin(a) * 7, math.cos(a) * 7
    for px, py in ((x1, y1), (x2, y2)):
        out += line(px - nx, py - ny, px + nx, py + ny, c, 1.5)
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    if abs(x2 - x1) >= abs(y2 - y1):
        out += text(mx, my - 8 if side < 0 else my + 22, label, size, c, weight=700)
    else:
        out += text(mx - 10 if side < 0 else mx + 10, my + 5, label, size, c, anchor="end" if side < 0 else "start", weight=700)
    return out


def top_view():
    k, x0, yt = 1.4, 560, 250
    W, H = 1120, 700
    s = []
    # hull (rear part)
    hl, hr, ytop = x0 - 200 * k, x0 + 200 * k, 70
    s.append(f'<path d="M{hl},{ytop} L{hl},{yt - 56} Q{hl},{yt} {hl + 56},{yt} L{hr - 56},{yt} Q{hr},{yt} {hr},{yt - 56} L{hr},{ytop}" '
             f'fill="#fbe3d1" stroke="{INK}" stroke-width="2.5"/>')
    s.append(line(hl - 10, ytop, hr + 10, ytop, MUTED, 2, "10 7"))
    s.append(text(x0, ytop + 40, "HULL (stern part)", 18, MUTED, weight=700))
    s.append(text(x0, ytop - 18, "▲ BOW this way", 17, MUTED, weight=700))
    yp = yt + PROP_GAP * k
    yh = yp + HINGE_BACK * k
    # fin plate (under the props)
    px0, px1 = x0 - (S / 2 + 30) * k, x0 + (S / 2 + 30) * k
    s.append(rect(px0, yt, px1 - px0, yh + 20 * k - yt, WOOD + "99", "#8a6a3c", 2, "8 5"))
    s.append(text(x0, yt + PROP_GAP * k + 30, "FIN PLATE: 6 mm plywood, under the props", 15, "#7a5a2c", weight=700))
    for sx in (-1, 1):
        xm = x0 + sx * S / 2 * k
        s.append(rect(xm - 22.5 * k, yt - 6 * k, 45 * k, 6 * k, WOOD, "#8a6a3c", 2))           # tower
        s.append(rect(xm - 14 * k, yt, 28 * k, 30 * k, "#9aa3ad", INK, 2, rx=4))               # motor
        s.append(rect(xm - PROP_D / 2 * k, yp - 3, PROP_D * k, 6, "#33404d", INK, 1, rx=3))   # prop seen edge-on
        # fin
        s.append(rect(xm - 3.5, yh - FIN_LEAD * k, 7, FIN_W * k, FIN, FIN, 1, rx=2))
        s.append(f'<circle cx="{xm}" cy="{yh}" r="6" fill="#fff" stroke="{INK}" stroke-width="2.5"/>')  # hinge rod
        s.append(line(xm, yh, xm + HORN * k, yh, INK, 6))                                      # horn
        s.append(arrow(xm, yh + FIN_W * k + 10, xm, yh + FIN_W * k + 70))
    # servo + arm
    s.append(rect(x0 - 8 * k, yh - 10 * k, 40 * k, 20 * k, "#2c3440", INK, 2, rx=4))
    s.append(f'<circle cx="{x0}" cy="{yh}" r="6" fill="#fff" stroke="{INK}" stroke-width="2.5"/>')
    s.append(line(x0, yh, x0 + HORN * k, yh, "#ffffff", 6))
    s.append(line(x0, yh, x0 + HORN * k, yh, INK, 2))
    # tie rods
    xl, xr = x0 - S / 2 * k + HORN * k, x0 + S / 2 * k + HORN * k
    s.append(line(xl, yh, x0 + HORN * k, yh, LINK, 4))
    s.append(line(x0 + HORN * k, yh, xr, yh, LINK, 4))
    for xx in (xl, x0 + HORN * k, xr):
        s.append(f'<circle cx="{xx}" cy="{yh}" r="4.5" fill="{LINK}"/>')
    # labels
    s.append(text(x0 - S / 2 * k, yt - 24, "Tower", 16, "#7a5a2c", weight=700))
    s.append(text(x0 + S / 2 * k, yt - 24, "Tower", 16, "#7a5a2c", weight=700))
    s.append(text(x0 - S / 2 * k - PROP_D / 2 * k - 8, yp + 6, "8\" prop", 16, INK, "end", 700))
    s.append(text(x0, yh + 50, "SERVO", 16, "#fff" if False else INK, weight=700))
    s.append(text(x0, yh + 70, "shaft exactly on the hinge line", 14, MUTED))
    s.append(text((xl + x0 + HORN * k) / 2, yh - 14, "tie rod", 15, LINK, weight=700))
    s.append(text((x0 + HORN * k + xr) / 2, yh - 14, "tie rod", 15, LINK, weight=700))
    s.append(text(x0 - S / 2 * k - 20, yh + 75, "FIN", 17, FIN, "end", 700))
    s.append(text(x0 + S / 2 * k + 20, yh + 75, "FIN", 17, FIN, "start", 700))
    s.append(text(x0 - S / 2 * k, yh + FIN_W * k + 95, "air out", 15, AIR, weight=700))
    s.append(text(x0 + S / 2 * k, yh + FIN_W * k + 95, "air out", 15, AIR, weight=700))
    # dimensions
    yd = yh + FIN_W * k + 128
    s.append(line(x0 - S / 2 * k, yh + 8, x0 - S / 2 * k, yd + 6, MUTED, 1, "4 4"))
    s.append(line(x0 + S / 2 * k, yh + 8, x0 + S / 2 * k, yd + 6, MUTED, 1, "4 4"))
    s.append(dim(x0 - S / 2 * k, yd, x0 + S / 2 * k, yd, f"{S} mm = motor spacing = total tie-rod length"))
    xr2 = hr + 40
    s.append(line(x0 + S / 2 * k + PROP_D / 2 * k, yp, xr2 + 8, yp, MUTED, 1, "4 4"))
    s.append(line(x0 + S / 2 * k + 30, yh, xr2 + 8, yh, MUTED, 1, "4 4"))
    s.append(dim(xr2, yp, xr2, yh, f"{HINGE_BACK} mm", side=1))
    s.append(text(xr2 + 10, yp - 10, "prop to hinge", 14, MUTED, "start"))
    s.append(dim(x0 + S / 2 * k, yh + 30, x0 + S / 2 * k + HORN * k, yh + 30, f"{HORN}", size=14, side=1))
    gx0, gx1 = x0 - S / 2 * k + PROP_D / 2 * k, x0 + S / 2 * k - PROP_D / 2 * k
    s.append(dim(gx0, yp - 22, gx1, yp - 22, f"~{S - PROP_D} mm tip gap", size=14))
    return W, H, "".join(s)


def side_view():
    k = 1.4
    W, H = 1120, 640
    s = []
    yd, xt = 560, 420          # deck line, tower back face (= stern edge)
    s.append(rect(60, yd, xt - 60, 60, "#fbe3d1", INK, 2.5))
    s.append(line(60, yd + 60, 60, yd, MUTED, 2, "10 7"))
    s.append(text(240, yd + 38, "HULL (stern part)", 17, MUTED, weight=700))
    s.append(text(80, yd - 14, "◄ BOW", 16, MUTED, "start", 700))
    ytop = yd - 300 * k
    s.append(rect(xt - 6 * k, ytop, 6 * k, yd - ytop, WOOD, "#8a6a3c", 2))
    s.append(text(xt - 16, ytop + 30, "Tower", 16, "#7a5a2c", "end", 700))
    yh = yd - HUB * k
    s.append(rect(xt, yh - 14 * k, 30 * k, 28 * k, "#9aa3ad", INK, 2, rx=4))
    s.append(text(xt + 15 * k, yh - 26, "motor", 15, INK, weight=700))
    xp = xt + PROP_GAP * k
    s.append(f'<ellipse cx="{xp}" cy="{yh}" rx="5" ry="{PROP_D / 2 * k}" fill="#33404d" opacity="0.85"/>')
    xh = xp + HINGE_BACK * k
    # plate, support strip, brace
    yplate = yh + PLATE_DROP * k
    s.append(rect(xt, yplate, xh + 20 * k - xt, 6 * k, WOOD, "#8a6a3c", 2))
    s.append(rect(xt, yplate + 6 * k, 20 * k, 20 * k, WOOD, "#8a6a3c", 2))
    s.append(line(xh + 14 * k, yplate + 6 * k, xt, yd - 40, "#8a6a3c", 6))
    s.append(text(xt + 40 * k, yd - 22, "brace", 15, "#7a5a2c", weight=700))
    # bearing block, servo (hidden, in the middle)
    s.append(rect(xh - 10 * k, yplate + 6 * k, 20 * k, 25 * k, WOOD, "#8a6a3c", 2))
    s.append(rect(xh - 20 * k, yplate + 6 * k, 40 * k, 38 * k, "none", MUTED, 1.5, "6 5"))
    # fin + rod + horn
    yfb, yft = yh + FIN_BOTTOM * k, yh + FIN_BOTTOM * k - FIN_H * k
    s.append(rect(xh - FIN_LEAD * k, yft, FIN_W * k, FIN_H * k, FIN + "33", FIN, 2.5, rx=4))
    s.append(line(xh, yplate + 31 * k + 10, xh, yft + 8, INK, 4))
    s.append(rect(xh - 5 * k, yplate + 31 * k + 6, 10 * k, 4, INK, INK, 1))
    s.append(rect(xh - 9, yplate - 10, 18, 7, LINK, LINK, 1, rx=2))
    s.append(arrow(xp + 14, yh - 40, xh + FIN_W * k + 70, yh - 40))
    s.append(arrow(xp + 14, yh + 30, xh + FIN_W * k + 70, yh + 30))
    # labels
    lx = xh + FIN_W * k + 90
    s.append(text(lx, yft + 30, "FIN 100 x 180 mm", 17, FIN, "start", 700))
    s.append(text(lx, yft + 52, "5 mm sunboard; the 3 mm rod", 15, INK, "start"))
    s.append(text(lx, yft + 72, "slides into its foam core", 15, INK, "start"))
    s.append(text(lx, yplate - 26, "horn + tie rod (red)", 15, LINK, "start", 700))
    s.append(text(lx, yplate - 6, "just above the plate", 15, INK, "start"))
    s.append(text(lx, yplate + 26, "fin plate + bearing block", 15, "#7a5a2c", "start", 700))
    s.append(text(lx, yplate + 46, "(servo hidden behind, dashed)", 14, MUTED, "start"))
    s.append(text(lx, yplate + 88, "rod collar: washer + glue", 14, MUTED, "start"))
    s.append(text(xp - 14, yh - PROP_D / 2 * k + 10, "8\" prop", 15, INK, "end", 700))
    # dimensions
    s.append(dim(xt - 200, yd, xt - 200, yh, f"{HUB} mm", side=-1))
    s.append(text(xt - 200, yh - 12, "shaft height above deck", 13, MUTED))
    s.append(line(xt - 206, yh, xt, yh, MUTED, 1, "4 4"))
    s.append(dim(xt - 60, yh, xt - 60, yplate, f"{PLATE_DROP}", side=-1))
    s.append(text(xt - 68, yplate + 22, "shaft to plate top", 13, MUTED, "end"))
    s.append(line(xp, yh + PROP_D / 2 * k, xt - 10, yh + PROP_D / 2 * k, MUTED, 1, "4 4"))
    s.append(dim(xp + 12, yh + PROP_D / 2 * k, xp + 12, yplate, "~20", size=13, side=1))
    s.append(dim(xp, yft - 22, xh - FIN_LEAD * k, yft - 22, "40", size=14))
    s.append(dim(xh - FIN_LEAD * k, yfb + 14, xh - FIN_LEAD * k + FIN_W * k, yfb + 14, "", size=14))
    s.append(line(xp, yft - 30, xp, yh - PROP_D / 2 * k, MUTED, 1, "4 4"))
    s.append(line(xh - FIN_LEAD * k, yft - 30, xh - FIN_LEAD * k, yft, MUTED, 1, "4 4"))
    return W, H, "".join(s)


def linkage(theta, title, sub):
    """Schematic close-up of the three-arm linkage at a given fin angle (degrees)."""
    W, H = 540, 330
    k = 2.0
    t = math.radians(theta)
    pivots = [(110, 110), (270, 110), (430, 110)]
    s = [text(W / 2, 30, title, 20, INK, weight=700), text(W / 2, 54, sub, 15, MUTED)]
    tips = []
    for i, (x, y) in enumerate(pivots):
        hx, hy = x + HORN * k * math.cos(t), y - HORN * k * math.sin(t)
        tips.append((hx, hy))
        if i != 1:
            fx, fy = math.sin(t), math.cos(t)
            s.append(line(x - fx * 10 * k * 0.5, y - fy * 10 * k * 0.5, x + fx * 75 * k, y + fy * 75 * k, FIN, 9))
            s.append(arrow(x + fx * 80 * k, y + fy * 80 * k, x + fx * 80 * k + 26, y + fy * 80 * k + 30, AIR, 2.5) if theta else "")
        else:
            s.append(rect(x - 16, y - 22, 80, 44, "#2c3440", INK, 1.5, rx=5))
        s.append(line(x, y, hx, hy, INK if i != 1 else "#ffffff", 7))
        s.append(f'<circle cx="{x}" cy="{y}" r="7" fill="#fff" stroke="{INK}" stroke-width="2.5"/>')
    s.append(line(*tips[0], *tips[1], LINK, 4))
    s.append(line(*tips[1], *tips[2], LINK, 4))
    for hx, hy in tips:
        s.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="5" fill="{LINK}"/>')
    s.append(text(110, H - 16, "left fin", 15, FIN, weight=700))
    s.append(text(270, H - 16, "servo", 15, INK, weight=700))
    s.append(text(430, H - 16, "right fin", 15, FIN, weight=700))
    return W, H, "".join(s)


def svg(view):
    w, h, body = view
    return f'<svg viewBox="0 0 {w} {h}" width="100%" xmlns="http://www.w3.org/2000/svg">{body}</svg>'


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Twin air-fin steering</title>
<style>
body{{margin:0;background:#fff;color:#1b2530;font-family:Arial,Helvetica,sans-serif}}
.page{{width:1200px;margin:0 auto;padding:36px 40px 40px;box-sizing:border-box}}
h1{{font-size:34px;margin:0}} .sub{{color:#6b7785;font-size:17px;margin:6px 0 22px}}
h2{{font-size:21px;margin:26px 0 8px;border-bottom:3px solid #e0452b;display:inline-block;padding-bottom:3px}}
.panel{{border:1.5px solid #d4dae0;border-radius:14px;padding:12px 14px;margin-top:8px}}
.row{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.cols{{display:grid;grid-template-columns:1fr 1.25fr;gap:24px;font-size:16.5px;line-height:1.45}}
ol,ul{{margin:6px 0 0;padding-left:22px}} li{{margin-bottom:6px}}
.key{{display:flex;gap:18px;flex-wrap:wrap;font-size:15px;margin-top:10px}}
.key span::before{{content:'';display:inline-block;width:22px;height:6px;border-radius:3px;margin-right:7px;vertical-align:middle;background:var(--c)}}
.note{{background:#fff4ec;border-left:4px solid #e0452b;padding:10px 14px;border-radius:6px;font-size:16px;margin-top:14px}}
table{{border-collapse:collapse;font-size:15px;margin-top:6px}} td,th{{border:1px solid #d4dae0;padding:5px 9px;text-align:left}} th{{background:#f2f5f7}}
</style></head><body><div class="page">
<h1>Twin air-fin steering · Nirmal Dhara Jalyan</h1>
<div class="sub">One servo moves both fins together. Shown for 8-inch props on motors 300 mm apart. All sizes in mm.</div>
<div class="key"><span style="--c:#2f6fd6">fins</span><span style="--c:#e0452b">horns and tie rods (the joint)</span>
<span style="--c:#d9b98c">plywood</span><span style="--c:#18a5c4">air from the props</span></div>
<h2>1 · Top view (looking down)</h2><div class="panel">{top}</div>
<h2>2 · Side view (how it fixes to the boat)</h2><div class="panel">{side}</div>
<h2>3 · The joint: all three arms parallel, so both fins always match</h2>
<div class="row"><div class="panel">{straight}</div><div class="panel">{turn}</div></div>
<div class="note"><b>The rule that makes it work:</b> the two fin horns and the servo arm are the <b>same length (20 mm)</b>,
point the <b>same way</b> when the fins are straight, and their pivots sit on <b>one straight line</b>.
Then the tie rods form a parallelogram and both fins always turn by exactly the same angle.</div>
<h2>4 · Parts</h2>
<div class="cols"><div><ul>
<li><b>Fin plate:</b> 6 mm plywood, {plate_w} x 120</li>
<li><b>2 fins:</b> 5 mm sunboard (or 3 mm plywood), 100 x 180</li>
<li><b>2 hinge rods:</b> 3 mm steel rod, 220 long</li>
<li><b>2 bearing blocks:</b> wood 20 x 20 x 25, 3.2 mm hole</li>
<li><b>2 fin horns:</b> servo horns or 2 mm plywood, hole 20 from the rod</li>
<li><b>2 tie rods:</b> 1.5–2 mm steel wire (bicycle spoke), {half} between holes, Z-bend each end</li>
<li><b>Servo:</b> your fin servo (MG996R or MG90S), arm 20 long</li>
<li>20 x 20 wood strip, 2 plywood braces, small screws, washers, glue</li>
</ul>
<table><tr><th>Your props</th><th>Motor spacing</th><th>Fin</th><th>Shaft to plate</th></tr>
<tr><td>8 inch (towers moved out)</td><td>300</td><td>100 x 180</td><td>120</td></tr>
<tr><td>5 inch (towers as now)</td><td>180</td><td>80 x 130</td><td>85</td></tr></table>
<div style="font-size:14px;color:#6b7785;margin-top:6px">For 5-inch props keep every other size the same; tie rods = half the spacing each.</div>
</div><div><ol>
<li>Cut the fin plate. Mark its centreline, then the two hinge holes {half} each side of it, 85 behind the towers' back faces.</li>
<li>Screw a 20 x 20 strip across the back of both towers, {drop} below the motor shafts, and screw the plate on top. Add the two braces down to the towers.</li>
<li>Glue a bearing block under each hinge hole and drill 3.2 mm through plate and block.</li>
<li>Push a hinge rod into each fin's foam core, 10 behind its front edge, and glue it. Fix a horn on the rod just above the plate, at 90° to the fin.</li>
<li>Drop the rods through the plate and blocks; a washer and a blob of glue under each block stops them pulling out.</li>
<li>Cut a slot in the plate's centre for the servo so its shaft lands exactly on the line between the two hinges.</li>
<li>Centre the servo (1500 µs) and fit its 20 mm arm pointing the same way as the two fin horns.</li>
<li>Hook the two tie rods: left horn to servo arm, servo arm to right horn. Both fins must sit straight, behind their props.</li>
<li>Move the servo by hand: both fins must swing together, about ±30°, with nothing rubbing.</li>
<li>Plug the servo into <b>Pixhawk MAIN OUT 1</b> (steering, SERVO1_FUNCTION 26), powered from a 5–6 V BEC on the servo rail.</li>
<li>Test on the stand: stick right, fins' back edges go right, boat turns right. If backwards, set <b>SERVO1_REVERSED = 1</b>. Limit the swing with SERVO1_MIN / MAX (about 1200 / 1800).</li>
</ol></div></div>
</div></body></html>"""


def main():
    html = PAGE.format(top=svg(top_view()), side=svg(side_view()),
                       straight=svg(linkage(0, "STRAIGHT", "servo centred, fins straight")),
                       turn=svg(linkage(28, "TURN RIGHT", "back edges of both fins swing right")),
                       plate_w=S + 60, half=S // 2, drop=PLATE_DROP)
    out = os.path.join(HERE, "fin-steering.html")
    with open(out, "w") as f:
        f.write(html)
    print(out)


if __name__ == "__main__":
    main()
