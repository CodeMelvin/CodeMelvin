"""Draws the GitHub numbers and the ninja game of this README from live data.

Runs once a day in GitHub Actions. It only needs the Python standard library.
"""
import datetime as dt
import json
import math
import os
import random
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONT = json.loads((ROOT / "scripts" / "glyphs.json").read_text(encoding="utf-8"))

BG, BROWN, RED, YELLOW, CREAM, INK, GREY = (
    "#161212", "#2a1512", "#dc2515", "#ffdf57", "#fff8e9", "#1b1919", "#cbbda9")
MAX_FRUIT = 32  # more than this and the days are grouped, so the loop stays short


# ---------------------------------------------------------------- data
def ask_github(query, variables):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": variables}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "readme-art"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        body = json.load(answer)
    if body.get("errors"):
        raise SystemExit(body["errors"])
    return body["data"]["user"]


def load_profile(login):
    """Every day with a contribution since the account was made, and the public repo count."""
    user = ask_github(
        "query($u:String!){user(login:$u){createdAt repositories(privacy:PUBLIC,ownerAffiliations:OWNER){totalCount}}}",
        {"u": login})
    days = {}
    for year in range(int(user["createdAt"][:4]), dt.datetime.now(dt.timezone.utc).year + 1):
        calendar = ask_github(
            "query($u:String!,$a:DateTime!,$b:DateTime!){user(login:$u){contributionsCollection(from:$a,to:$b)"
            "{contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}",
            {"u": login, "a": f"{year}-01-01T00:00:00Z", "b": f"{year}-12-31T23:59:59Z"})
        for week in calendar["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                if day["contributionCount"]:
                    days[dt.date.fromisoformat(day["date"])] = day["contributionCount"]
    return days, user["repositories"]["totalCount"]


def best_streak(days):
    best = run = 0
    previous = None
    for day in sorted(days):
        run = run + 1 if previous and (day - previous).days == 1 else 1
        best, previous = max(best, run), day
    return best


def make_fruit(days):
    """One fruit per active day. With many days, one per week, month or quarter."""
    keys = (lambda d: d, lambda d: d - dt.timedelta(d.weekday()),
            lambda d: (d.year, d.month), lambda d: (d.year, (d.month - 1) // 3), lambda d: d.year)
    for key in keys:
        groups = {}
        for day in sorted(days):
            last, count = groups.get(key(day), (day, 0))
            groups[key(day)] = (day, count + days[day])
        if len(groups) <= MAX_FRUIT:
            break
    fruit = list(groups.values())
    ranked = sorted(count for _, count in fruit)
    size = lambda c: 1 + min(3, 4 * sum(r < c for r in ranked) // len(ranked))
    return [(day, count, size(count)) for day, count in fruit]


# ---------------------------------------------------------------- drawing helpers
def text(words, size, x, y, colour, font="display", anchor="start"):
    """Letters as shapes, so they look the same on every computer."""
    face = FONT[font]
    scale = size / face["em"]
    width = sum(face["glyphs"][c][0] for c in words) * scale
    x -= {"start": 0, "middle": width / 2, "end": width}[anchor]
    out = ""
    for c in words:
        advance, path = face["glyphs"][c]
        if path:
            out += f'<path transform="translate({x:.1f} {y}) scale({scale:.4f} {-scale:.4f})" fill="{colour}" d="{path}"/>'
        x += advance * scale
    return out


def save(name, width, height, body, title):
    (ASSETS / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
        f'<title>{title}</title>{body}</svg>\n', encoding="utf-8")


# ---------------------------------------------------------------- number tiles
def draw_stats(days, repos):
    tiles = ((sum(days.values()), "Contributions", RED, CREAM), (best_streak(days), "Best streak (days)", CREAM, INK),
             (max(days.values(), default=0), "Best single day", YELLOW, INK), (repos, "Public repositories", BROWN, CREAM))
    title = ", ".join(f"{label}: {number}" for number, label, *_ in tiles)
    for name, columns, w, h, gap, label_size in (("stats.svg", 4, 222, 170, 24, 20), ("stats-mobile.svg", 2, 230, 150, 20, 23)):
        body = ""
        for i, (number, label, back, front) in enumerate(tiles):
            x, y = i % columns * (w + gap), i // columns * (h + gap)
            size = 66 if len(str(number)) < 4 else 50 if len(str(number)) < 5 else 40
            body += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="{back}"/>'
            body += text(str(number), size, x + w / 2, y + h * .56, front, anchor="middle")
            body += text(label, label_size, x + w / 2, y + h * .83, front, "label", "middle")
        rows = len(tiles) // columns
        save(name, columns * w + (columns - 1) * gap, rows * h + (rows - 1) * gap, body, title)


# ---------------------------------------------------------------- ninja
W, H, GROUND = 960, 440, 386
RISE, FALL = ".15 .7 .4 1", ".6 0 .9 .5"


def jump(t):
    """Point on the ninja's arc, t from 0 (left) to 1 (right)."""
    return ((1 - t) ** 2 * 110 + 2 * t * (1 - t) * 480 + t * t * 850,
            (1 - t) ** 2 * (GROUND - 34) - 120 * t * (1 - t) + t * t * (GROUND - 34))


def animate(attribute, frames, loop, kind="", mode="linear", begin=""):
    frames = sorted(frames, key=lambda f: f[0])
    frames = [(0, frames[0][1])] + [f for f in frames if 0 < f[0] < loop] + [(loop, frames[-1][1])]
    times = [f[0] / loop for f in frames]
    for i in range(1, len(times)):
        times[i] = max(times[i], times[i - 1] + .00002)
    times[-1] = 1
    how = {"linear": "", "discrete": ' calcMode="discrete"',
           "spline": ' calcMode="spline" keySplines="' + ";".join(f[2] if len(f) > 2 else "0 0 1 1" for f in frames[1:]) + '"'}[mode]
    tag, extra = ("animateTransform", f' type="{kind}"') if kind else ("animate", "")
    return (f'<{tag} attributeName="{attribute}"{extra} values="{";".join(str(f[1]) for f in frames)}" '
            f'keyTimes="{";".join(f"{t:.5f}" if 0 < t < 1 else str(int(t)) for t in times)}"{how} '
            f'dur="{loop}s" repeatCount="indefinite"{begin}/>')


# radius, skin, flesh, seeds: small days to big days
KINDS = {1: (25, YELLOW, CREAM, YELLOW), 2: (31, RED, CREAM, INK), 3: (38, "#8f160b", RED, INK), 4: (46, CREAM, "#f0a51f", "#8f160b")}


def whole_fruit(kind):
    r, skin, _, _ = KINDS[kind]
    out = f'<circle r="{r}" fill="{skin}"/>'
    if kind == 3:
        out += "".join(f'<path d="M{s * r * .36:.0f} {-r * .92:.0f}Q{s * r * .8:.0f} 0 {s * r * .36:.0f} {r * .92:.0f}" fill="none" stroke="{RED}" stroke-width="5"/>' for s in (-1, 1))
    if kind == 4:
        a, b = round(r * .55), round(r * .16)
        out += (f'<circle r="{r - 4}" fill="none" stroke="{YELLOW}" stroke-width="5"/>'
                f'<path d="M0 {-a}L{b} {-b}L{a} 0L{b} {b}L0 {a}L{-b} {b}L{-a} 0L{-b} {-b}Z" fill="{RED}"/>')
    else:
        out += f'<path d="M{-r * .55:.0f} {-r * .35:.0f}A{r * .66:.0f} {r * .66:.0f} 0 0 1 {-r * .1:.0f} {-r * .66:.0f}" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="{r * .14:.1f}" stroke-linecap="round"/>'
    leaf = YELLOW if kind == 4 else CREAM
    return out + (f'<path d="M0 {-r}q2 -9 9 -12" stroke="#c9a27a" stroke-width="5" fill="none" stroke-linecap="round"/>'
                  f'<path d="M4 {-r - 5}q12 -14 24 -4q-11 11 -24 4Z" fill="{leaf}"/>')


def half_fruit(kind, upper):
    r, skin, flesh, seed = KINDS[kind]
    inner, sweep, side = r * .8, int(upper), -1 if upper else 1
    out = (f'<path d="M{-r} 0A{r} {r} 0 0 {sweep} {r} 0Z" fill="{skin}"/>'
           f'<path d="M{-inner:.1f} 0A{inner:.1f} {inner:.1f} 0 0 {sweep} {inner:.1f} 0Z" fill="{flesh}"/>')
    if kind == 1:
        return out + "".join(f'<path d="M0 0L{inner * .8 * math.cos(a):.1f} {side * inner * .8 * math.sin(a):.1f}" stroke="{seed}" stroke-width="3"/>' for a in (.5, 1.05, 1.57, 2.1, 2.64))
    return out + "".join(f'<ellipse cx="{r * x:.1f}" cy="{side * r * y:.1f}" rx="{r * .07:.1f}" ry="{r * .11:.1f}" fill="{seed}"/>'
                         for x, y in ((-.42, .2), (0, .24), (.42, .2), (-.2, .5), (.2, .5)))


NINJA = f'''<path d="M-16 -30Q-40 -44 -58 -34M-16 -26Q-38 -28 -52 -14" stroke="{YELLOW}" stroke-width="8" stroke-linecap="round" fill="none"/>
<path d="M-8 14L-14 32M9 14L16 32" stroke="#8f160b" stroke-width="12" stroke-linecap="round"/><rect x="-17" y="-14" width="34" height="34" rx="11" fill="#b81d10"/><path d="M-17 5H17" stroke="{YELLOW}" stroke-width="6"/>
<path d="M12 -4L30 -12" stroke="{RED}" stroke-width="11" stroke-linecap="round"/><path d="M34 -16L74 -46" stroke="#fff" stroke-width="7" stroke-linecap="round"/><path d="M22 -7L34 -16" stroke="{INK}" stroke-width="8" stroke-linecap="round"/><path d="M29 -22L39 -10" stroke="{YELLOW}" stroke-width="6" stroke-linecap="round"/>
<circle cy="-32" r="25" fill="{RED}"/><rect x="-15" y="-42" width="38" height="16" rx="8" fill="{CREAM}"/><circle cx="-2" cy="-34" r="4.4" fill="{INK}"/><circle cx="13" cy="-34" r="4.4" fill="{INK}"/><path d="M-10 -45L1 -40M21 -45L11 -40" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>'''


def draw_ninja(days):
    # up to four fruit of the same month are thrown together
    waves = []
    for fruit in make_fruit(days):
        month = (fruit[0].year, fruit[0].month)
        if waves and len(waves[-1]) < 4 and (waves[-1][0][0].year, waves[-1][0][0].month) == month:
            waves[-1].append(fruit)
        else:
            waves.append([fruit])
    wave_time, dash = 2.5, .42
    loop = round(max(1, len(waves)) * wave_time + 2.2, 2)
    move = lambda *a, **k: animate(*a[:2], loop, *a[2:], **k)
    point = lambda t: "%.0f %.0f" % jump(t)
    fruits = juice = plus = trail = ""
    total, scores, months = 0, [(0, 0)], []
    steps, spins, sides = [(0, point(0))], [(0, 0)], []

    for w, wave in enumerate(waves):
        start, right = w * wave_time + .35, w % 2 == 0
        cut = start + .95
        a, b = (0, 1) if right else (1, 0)
        for i, (day, count, kind) in enumerate(wave):
            along = .5 + (i - (len(wave) - 1) / 2) * .17
            t = along if right else 1 - along
            (x, y), hit, up = jump(t), cut + along * dash, start + i * .07
            before, after = jump(t - .01), jump(t + .01)
            angle = math.degrees(math.atan2(after[1] - before[1], after[0] - before[0]))
            r, _, flesh, _ = KINDS[kind]
            spin = 150 if i % 2 else -150
            fruits += (f'<g opacity="0">{move("opacity", [(0, 0), (up, 1), (hit, 0)], mode="discrete")}<g>'
                       + move("transform", [(0, f"{x + (480 - x) * .35:.0f} {H + 70}"), (up, f"{x + (480 - x) * .35:.0f} {H + 70}"), (hit, f"{x:.0f} {y:.0f}", RISE)], "translate", mode="spline")
                       + f'<g>{move("transform", [(0, spin), (up, spin), (hit, round(angle))], "rotate")}{whole_fruit(kind)}</g></g></g>')
            for upper in (True, False):
                push = (-46 if upper else 40) * (1 if right else -1)
                fruits += (f'<g opacity="0">{move("opacity", [(0, 0), (hit, 1), (hit + 1, 0)], mode="discrete")}<g>'
                           + move("transform", [(0, f"{x:.0f} {y:.0f}"), (hit, f"{x:.0f} {y:.0f}"),
                                                (hit + .22, f"{x + push * .45:.0f} {y + (-26 if upper else 10):.0f}", ".2 .8 .5 1"),
                                                (hit + 1, f"{x + push * 1.7:.0f} {H + 80}", FALL)], "translate", mode="spline")
                           + f'<g>{move("transform", [(0, round(angle)), (hit, round(angle)), (hit + 1, round(angle) + (-120 if upper else 130))], "rotate")}{half_fruit(kind, upper)}</g></g></g>')
            dice = random.Random(day.toordinal())
            for _ in range(6 + kind):
                turn, far = dice.uniform(0, 6.28), dice.uniform(.9, 2.1) * r
                juice += (f'<circle r="{dice.uniform(3, 7):.1f}" fill="{RED if kind == 2 else flesh}" opacity="0">'
                          + move("opacity", [(0, 0), (hit - .01, 0), (hit, 1), (hit + .35, 1), (hit + .6, 0)])
                          + move("cx", [(0, round(x)), (hit, round(x)), (hit + .6, round(x + math.cos(turn) * far))])
                          + move("cy", [(0, round(y)), (hit, round(y)), (hit + .6, round(y + math.sin(turn) * far + 18))]) + "</circle>")
            total += count
            scores.append((hit, total))
            plus += (f'<g opacity="0">{move("opacity", [(0, 0), (hit, 0), (hit + .05, 1), (hit + .7, 1), (hit + .95, 0)])}<g>'
                     + move("transform", [(0, f"{x:.0f} {y - r + 4:.0f}"), (hit, f"{x:.0f} {y - r + 4:.0f}"), (hit + .5, f"{x:.0f} {y - r - 16:.0f}")], "translate")
                     + text(f"+{count}", 24 + kind * 4, 0, 0, CREAM, anchor="middle") + "</g></g>")
        months.append((w * wave_time, wave[-1][0].strftime("%b %Y")))
        steps.append((cut - .02, point(a)))
        steps += [(cut + dash * k / 12, point(a + (b - a) * k / 12)) for k in range(1, 13)]
        sides += [(cut - .02 if w else 0, "1 1" if right else "-1 1"), (cut + dash + .55, "-1 1" if right else "1 1")]
        whirl = 360 if right else -360
        spins += [(cut - .02, 0), (cut + dash * .5, whirl), (cut + dash, 2 * whirl), (cut + dash + .001, 0)]
        blade = f"M{point(a)}Q480 -60 {point(b)}"
        for colour, thick, late in ((RED, 26, .05), (YELLOW, 13, .02), ("#ffffff", 5, 0)):
            trail += (f'<path d="{blade}" pathLength="100" fill="none" stroke="{colour}" stroke-width="{thick}" stroke-linecap="round" stroke-dasharray="0 200" opacity="0">'
                      + move("opacity", [(0, 0), (cut, 1), (cut + dash + .3, 0)], mode="discrete")
                      + move("stroke-dasharray", [(0, "0 200"), (cut + late, "0 200"), (cut + dash + late, "100 200")])
                      + move("stroke-width", [(0, thick), (cut + dash, thick), (cut + dash + .3, 0)]) + "</path>")
    steps += [(loop - 1, steps[-1][1]), (loop, point(0))]

    def ninja(opacity, late=0):
        begin = f' begin="{late - loop:.3f}s"' if late else ""
        return (f'<g opacity="{opacity}"><g transform="translate(110 352)">{move("transform", steps, "translate", begin=begin)}'
                f'<g>{move("transform", spins, "rotate", begin=begin)}'
                f'<g>{move("transform", sides or [(0, "1 1")], "scale", mode="discrete", begin=begin)}{NINJA}</g></g></g></g>')

    def one_at_a_time(items, draw):
        """Show each value from its own moment until the next one."""
        items = [v for i, v in enumerate(items) if not i or v[1] != items[i - 1][1]]
        out = ""
        for i, (when, value) in enumerate(items):
            last = i == len(items) - 1
            frames = ([(0, 1)] if not i else [(0, 0), (when, 1)]) + ([] if last else [(items[i + 1][0], 0)])
            out += f'<g opacity="{int(last)}">{move("opacity", frames, mode="discrete")}{draw(value)}</g>'
        return out

    bamboo = "".join(
        f'<rect x="{x - w / 2:.0f}" width="{w}" height="{H}" fill="#251816"/>'
        + "".join(f'<rect x="{x - w / 2 - 3:.0f}" y="{y}" width="{w + 6}" height="5" rx="2" fill="{BG}"/>' for y in range(20 + x % 50, H, 74))
        for x, w in ((44, 20), (92, 14), (884, 14), (926, 20)))
    body = (f'<clipPath id="card"><rect width="{W}" height="{H}" rx="18"/></clipPath><g clip-path="url(#card)">'
            f'<rect width="{W}" height="{H}" fill="{BG}"/><circle cx="480" cy="196" r="150" fill="#33150f"/>{bamboo}'
            f'<path d="M0 {GROUND}H{W}V{H}H0Z" fill="{BROWN}"/><path d="M0 {GROUND}H{W}" stroke="{RED}" stroke-width="5"/>'
            + one_at_a_time(months, lambda m: text(m, 34, 810, 66, YELLOW, anchor="end")) + text("all time", 18, 810, 94, GREY, "label", "end")
            + one_at_a_time(scores, lambda s: text(str(s), 58, 150, 78, CREAM)) + text("contributions", 20, 152, 104, GREY, "label")
            + trail + fruits + juice + ninja(.18, .07) + ninja(.35, .035) + ninja(1) + plus + "</g>")
    save("ninja.svg", W, H, body, f"A ninja slicing fruit, one for every day I contributed on GitHub. {total} contributions in all")


if __name__ == "__main__":
    contributions, repositories = load_profile(os.environ["GITHUB_REPOSITORY_OWNER"])
    draw_stats(contributions, repositories)
    draw_ninja(contributions)
    print(f"{sum(contributions.values())} contributions on {len(contributions)} days, {repositories} public repositories")
