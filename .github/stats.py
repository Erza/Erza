"""Build the profile cards from GitHub calendars, using only the standard library."""

import json
import os
import subprocess
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
DAY = timedelta(days=1)
START_DATE = date(2019, 1, 1)


def profile():
    # Actions supplies the repository owner. Local previews use the signed-in account.
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER")
    endpoint = f"users/{owner}" if owner else "user"
    account = json.loads(subprocess.check_output(["gh", "api", endpoint], timeout=30))
    return account["login"], date.fromisoformat(account["created_at"][:10])


def contributions(login, joined, today):
    start = max(joined, START_DATE)
    years = range(start.year, today.year + 1)
    fields = "\n".join(
        f'y{year}: contributionsCollection(from: "{year}-01-01T00:00:00Z", '
        f'to: "{year}-12-31T23:59:59Z") {{ contributionCalendar {{ '
        'totalContributions weeks { contributionDays { date contributionCount } } } }'
        for year in years
    )
    query = 'query($login: String!) { user(login: $login) { ' + fields + ' } }'
    response = subprocess.check_output(
        ["gh", "api", "graphql", "--input", "-"],
        input=json.dumps({"query": query, "variables": {"login": login}}).encode(),
        timeout=120,
    )
    user = json.loads(response)["data"]["user"]
    daily = {}
    for year in years:
        calendar = user[f"y{year}"]["contributionCalendar"]
        days = {
            date.fromisoformat(item["date"]): item["contributionCount"]
            for week in calendar["weeks"] for item in week["contributionDays"]
        }
        if sum(days.values()) != calendar["totalContributions"]:
            raise ValueError(f"Inconsistent contribution counts for {year}")
        daily.update(days)
    # Ignore any future dates returned by full-year queries. Missing days must
    # fail the refresh instead of silently shortening streaks.
    dates = (start + i * DAY for i in range((today - start).days + 1))
    return {d: daily[d] for d in dates}


def summarize(daily):
    today = max(daily)
    year = today.year
    years, months, weeks, weekdays = Counter(), Counter(), Counter(), Counter()
    longest = streak = active = prior = 0
    for d, n in sorted(daily.items()):
        years[d.year] += n
        months[d.year * 12 + d.month - 1] += n
        weeks[d - d.weekday() * DAY] += n
        weekdays[d.weekday()] += n
        if d.year == year - 1 and (d.month, d.day) <= (today.month, today.day):
            prior += n
        active += bool(n)
        # Today's unfinished day doesn't break a streak that reached yesterday.
        if n or d != today:
            streak = streak + 1 if n else 0
        longest = max(longest, streak)

    total = sum(years.values())
    best = max(years, key=years.get)
    day = max(daily, key=daily.get)
    week = max(weeks, key=weeks.get)
    month = max(months, key=months.get)
    current_month = year * 12 + today.month - 1
    return dict(
        today=today, years=years, best=best, total=total, active=active,
        growth=(years[year] / prior - 1) * 100 if prior else None,
        streak=streak, longest=longest,
        records=[
            ("Best day", daily[day], f"{day.day} {day:%b %Y}"),
            ("Best week", weeks[week], f"{week.day} {week:%b %Y}"),
            ("Best month", months[month], date(month // 12, month % 12 + 1, 1).strftime("%b %Y")),
        ],
        months=[(date(m // 12, m % 12 + 1, 1).strftime("%b"), months[m])
                for m in range(current_month - 11, current_month + 1)],
        weekdays=[(label, weekdays[i]) for i, label in enumerate("Mon Tue Wed Thu Fri Sat Sun".split())],
        goal=(total // 10000 + 1) * 10000,
    )


DARK = dict(bg="#101824", edge="#2b384b", text="#f2f6fc", muted="#abc0d5",
            line="#263548", bar="#637fa6", accent="#61eac3", end="#26b99c")
LIGHT = dict(bg="#ffffff", edge="#d5dee9", text="#162439", muted="#4c617a",
             line="#e3eaf1", bar="#8da7c4", accent="#007b69", end="#0cb89d")


def axis_ticks(peak, intervals=4):
    """Cover the highest value with evenly spaced whole-number ticks."""
    minimum = max(1, (peak + intervals - 1) // intervals)
    unit = 10 ** (len(str(minimum)) - 1)
    step = next(unit * n for n in (1, 2, 5, 10) if unit * n >= minimum)
    return range(0, max(1, peak) + step, step)


def chart(login, stats, *, mobile=False):
    # Keep theme selection inside the SVG so it cannot override the width rule.
    colors = DARK
    light_rules = "\n        ".join(
        f'[{attr}="{dark}"] {{ {attr}: {LIGHT[key]} }}'
        for key, dark in DARK.items()
        for attr in ("fill", "stroke", "stop-color")
    )
    width, pad = (420, 19) if mobile else (780, 32)
    inner = width - 2 * pad
    right = width - pad
    today = stats["today"]
    years = stats["years"]
    year = today.year
    best = stats["best"]
    total, goal = stats["total"], stats["goal"]
    size = 14 if mobile else 16
    top = 320 if mobile else 276
    lower = top + (14 if mobile else 12)
    height = lower + (616 if mobile else 398)
    parts = []
    add = parts.append

    def text(x, y, value, font=size, color="text", weight=400, anchor="start"):
        add(f'<text x="{x:.1f}" y="{y}" text-anchor="{anchor}" font-size="{font}" '
            f'font-weight="{weight}" fill="{colors[color]}">{escape(str(value))}</text>')

    def rect(x, y, w, h, color, radius=0, attrs=""):
        fill = colors.get(color, color)
        add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{radius}" fill="{fill}" {attrs}/>')

    def card(y, h, title, icon, note):
        rect(.75, y + .75, width - 1.5, h - 1.5, "bg", 17,
             f'stroke="{colors["edge"]}" stroke-width="1.5"')
        header = y + (39 if mobile else 33)
        add(f'<path d="{icon}" transform="translate({pad} {header-19})" '
            f'stroke="{colors["accent"]}" fill="none" stroke-width="2.6" '
            'stroke-linecap="round" stroke-linejoin="round"/>')
        text(pad + 33, header, title, 19 if mobile else 20, weight=650)
        text(right, header - 1, note, size - 1, "muted", anchor="end")

    def column(i):
        return pad + i * (inner + (9 if mobile else 26)) / 3

    def metric(i, y, label, value, detail="", highlight=False):
        x = column(i)
        text(x, y, label, size, "muted")
        text(x, y + 31, value, 26 if mobile else 30, weight=650)
        if detail:
            text(x, y + 52, detail, size - 1,
                 "accent" if highlight else "muted", 550 if highlight else 400)

    def bars(items, x, baseline, w, h, focus, axis_max=None):
        yearly = axis_max is not None
        peak = axis_max if yearly else max(1, max(n for _, n in items))
        step = w / len(items)
        bw = step * (.64 if yearly else .56)
        for i, (label, n) in enumerate(items):
            cx = x + (i + .5) * step
            bar_h = max(2, n * h / peak) if n else 0
            active = i == focus
            if n:
                add(f'<g class="bar"><title>{label} · {n:,}</title>')
                rect(cx - bw / 2, baseline - bar_h, bw, bar_h,
                     "url(#mint)" if active else "bar", 3)
                add('</g>')
            if yearly:
                if step >= (40 if mobile else 43) and n:
                    add(f'<g paint-order="stroke" stroke="{colors["bg"]}" stroke-width="4">')
                    text(cx, baseline - bar_h - 7, f"{n:,}", 12 if mobile else 13,
                         "accent" if active else "muted", 550, "middle")
                    add('</g>')
                if step < 39 and (len(items) - i - 1) % 2:
                    continue
            text(cx, baseline + 20, label, 12 if mobile else 14,
                 "accent" if active else "muted", 600 if active else 400, "middle")

    handle = f"@{login}"
    if mobile and len(handle) > 20:
        handle = handle[:18] + "…"
    card(0, top, "Contributions", "M3 19V12 M10 19V3 M17 19V8", handle)
    growth = stats["growth"]
    change = "No prior activity" if growth is None else f"{growth:+,.0f}% vs {year-1} YTD"
    if mobile and growth is not None:
        change = f"{growth:+,.0f}% vs ’{str(year-1)[2:]}"
    metric_y = 81 if mobile else 62
    metric(0, metric_y, "Total", f"{total:,}", f"Since {min(years)}")
    metric(1, metric_y, f"{year} to date", f"{years[year]:,}", change, growth is not None)
    metric(2, metric_y, "Best year", f"{years[best]:,}", str(best) if total else "—")
    baseline = top - (46 if mobile else 38)
    plot_h = 110 if mobile else 94
    ticks = axis_ticks(years[best])
    plot_x = pad + (42 if mobile else 52)
    for tick in ticks:
        y = baseline - plot_h * tick / ticks[-1]
        text(plot_x - 9, y + 4, f"{tick:,}", 12 if mobile else 14, "muted", anchor="end")
        rect(plot_x, y, right - plot_x, 1, "line")
    bars(list(years.items()), plot_x, baseline, right - plot_x, plot_h, len(years) - 1, ticks[-1])

    card(lower, height - lower, "Activity", "M0 12H5L9 2L14 21L18 12H23",
         f"Updated {today.day} {today:%b %Y}")
    for i, (label, key) in enumerate([("Current streak", "streak"), ("Longest streak", "longest"),
                                       ("Active days", "active")]):
        n = stats[key]
        metric(i, lower + (82 if mobile else metric_y), label, f"{n:,}" if i == 2 else f"{n} day{'s' if n != 1 else ''}")

    # The mobile layout stacks the two small charts to keep their labels readable.
    y = lower + (151 if mobile else 125)
    w = inner if mobile else inner / 2 - 20
    months = stats["months"]
    text(pad, y, "Monthly contributions", size, weight=600)
    text(pad+w, y, f'{months[-1][0]} so far · {months[-1][1]:,}', size-1, "muted", anchor="end")
    ticks = axis_ticks(max(n for _, n in months), intervals=5)
    plot_h = 100 if mobile else 80
    baseline = y + plot_h + (30 if mobile else 24)
    left = pad + (42 if ticks[-1] < 1000 else 54)
    step = (pad + w - 13 - left) / (len(months) - 1)

    def month_y(count):
        return baseline - plot_h * count / ticks[-1]

    for tick in ticks:
        text(left - 14, month_y(tick) + 4, f"{tick:,}", 12, "muted", anchor="end")
        rect(left - 5, month_y(tick), pad + w - left + 5, 1, "line")
    points = [(left + i * step, month_y(n)) for i, (_, n) in enumerate(months)]
    line = "M" + " L".join(f"{x:.1f} {v:.1f}" for x, v in points)
    add(f'<path d="{line} V{baseline} H{left}Z" fill="url(#fade)"/>')
    add(f'<path d="{line}" stroke="{colors["accent"]}" stroke-width="2.6" '
        'stroke-linecap="round" stroke-linejoin="round" fill="none"/>')
    for i, ((month, count), (cx, cy)) in enumerate(zip(months, points)):
        current = i == len(months) - 1
        color = "accent" if current else "muted"
        add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{4 if current else 2.5}" fill="{colors["accent"]}"/>')
        add(f'<g paint-order="stroke" stroke="{colors["bg"]}" stroke-width="3">')
        text(cx, cy - 9, f"{count:,}", 12 if count < 1000 else 10, color, 600, "middle")
        add('</g>')
        text(cx, baseline + 20, month, 12, color, 600 if current else 400, "middle")

    x = pad if mobile else right - w
    y += 182 if mobile else 0
    weekdays = stats["weekdays"]
    busiest = max(range(7), key=lambda i: weekdays[i][1])
    text(x, y, "By weekday", size, weight=600)
    text(right, y, f'{weekdays[busiest][0]} · {weekdays[busiest][1]:,}' if total else "—",
         size-1, "muted", anchor="end")
    bars(weekdays, x, y+80 if mobile else baseline, w, 56 if mobile else plot_h, busiest)

    y += 140 if mobile else 155
    rect(pad, y-15, inner, 1, "line")
    for i, (label, value, stamp) in enumerate(stats["records"]):
        x = column(i)
        text(x, y+13, label, size, "muted")
        text(x, y + (44 if mobile else 39), f"{value:,}", 24, weight=650)
        if i == 1 and total:
            stamp = f"Wk of {stamp[:-4]}’{stamp[-2:]}" if mobile else f"Week of {stamp}"
        text(x, y + (65 if mobile else 58), stamp if total else "—", size-1, "muted")

    y = height - (46 if mobile else 35)
    text(pad, y, f"Next milestone · {goal:,}", size, weight=600)
    text(right, y, f"{goal-total:,} to go", size, "accent", 600, "end")
    rect(pad, y+14, inner, 9, "line", 4.5)
    rect(pad, y+14, inner * total / goal, 9, "url(#mint)", 4.5)
    content = "\n  ".join(parts)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title summary">
  <title id="title">GitHub contributions for @{escape(login)}</title>
  <desc id="summary">{total:,} contributions on {stats["active"]:,} days since {min(years)}. Current streak {stats["streak"]} day{"s" if stats["streak"] != 1 else ""}. Longest streak {stats["longest"]} day{"s" if stats["longest"] != 1 else ""}.</desc>
  <defs>
    <linearGradient id="mint" x1="0" x2="0" y1="0" y2="1">
      <stop stop-color="{colors["accent"]}"/><stop offset="1" stop-color="{colors["end"]}"/>
    </linearGradient>
    <linearGradient id="fade" x1="0" x2="0" y1="0" y2="1">
      <stop stop-color="{colors["accent"]}" stop-opacity=".3"/><stop offset="1" stop-color="{colors["accent"]}" stop-opacity=".025"/>
    </linearGradient>
    <style>
      text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Liberation Sans", sans-serif }}
      @media (prefers-color-scheme: light) {{
        {light_rules}
      }}
      @media (prefers-reduced-motion: no-preference) {{
        .bar {{ transform-box: fill-box; transform-origin: center bottom; animation: grow .55s ease-out }}
        @keyframes grow {{ from {{ transform: scaleY(.1) }} to {{ transform: scaleY(1) }} }}
      }}
    </style>
  </defs>
  {content}
</svg>
'''


if __name__ == "__main__":
    login, joined = profile()
    stats = summarize(contributions(login, joined, datetime.now(timezone.utc).date()))
    for layout in ("desktop", "mobile"):
        svg = chart(login, stats, mobile=layout == "mobile")
        (ROOT / f"activity-{layout}.svg").write_bytes(svg.encode())
