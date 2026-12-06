import json
import math
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "nguyentung164")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
TZ_VN = timezone(timedelta(hours=7))

MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"

REPO_DISPLAY_ALIASES = {
    "multi-game-localization-tool": "localization",
}

MONTH_INITIALS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
MONTH_ABBR = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    repositories(first: 100, privacy: PUBLIC, isFork: false, orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        name
        releases { totalCount }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name }
          }
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 100) {
                nodes {
                  committedDate
                  author { name }
                }
              }
            }
          }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            weekday
            contributionCount
          }
        }
      }
    }
  }
}
"""


def short_repo_label(name: str) -> str:
    low = name.lower()
    if low in REPO_DISPLAY_ALIASES:
        return REPO_DISPLAY_ALIASES[low]
    if len(name) <= 13:
        return name
    return name[:12] + "…"


def rolling_months(now_dt: datetime, count: int = 9):
    y, m = now_dt.year, now_dt.month
    months = []
    for _ in range(count):
        months.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months.reverse()
    return months


def format_month_range(months):
    (y0, m0), (y1, m1) = months[0], months[-1]
    if y0 == y1:
        return f"{MONTH_ABBR[m0 - 1]}–{MONTH_ABBR[m1 - 1]} {y1}"
    return f"{MONTH_ABBR[m0 - 1]} {str(y0)[2:]}–{MONTH_ABBR[m1 - 1]} {str(y1)[2:]}"


def fetch_stats():
    payload = json.dumps({"query": QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "profile-metrics-updater",
        },
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))["data"]["user"]

    now_vn = datetime.now(TZ_VN)
    repos = data["repositories"]["nodes"]
    releases = sum(r["releases"]["totalCount"] for r in repos)
    cal = data["contributionsCollection"]["contributionCalendar"]
    contributions = cal["totalContributions"]
    since_year = int(data["createdAt"][:4])
    years = max(1, now_vn.year - since_year)

    # Language breakdown across all public non-fork repos
    lang_bytes = {}
    for r in repos:
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            lang_bytes[name] = lang_bytes.get(name, 0) + edge["size"]

    total_bytes = sum(lang_bytes.values()) or 1
    ordered = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    top3 = ordered[:3]
    other_bytes = sum(v for _, v in ordered[3:])
    segments = [(k, v / total_bytes * 100.0) for k, v in top3]
    if other_bytes > 0:
        segments.append(("Other", other_bytes / total_bytes * 100.0))

    # Weekday rhythm (Mon..Sun) from 1-year contribution calendar
    # GitHub weekday: 0=Sunday .. 6=Saturday -> map to 0=Monday .. 6=Sunday
    weekday_totals = [0] * 7
    for week in cal["weeks"]:
        for day in week["contributionDays"]:
            idx = (day["weekday"] - 1) % 7
            weekday_totals[idx] += day["contributionCount"]
    weekdays = list(zip(WEEKDAY_LABELS, weekday_totals))

    # Rolling 9-month project dot matrix & 24h UTC+7 coding hours (excluding profile meta-repo & bots)
    months_window = rolling_months(now_vn, count=9)
    month_to_col = {ym: idx for idx, ym in enumerate(months_window)}
    hours24 = [0] * 24
    repo_rows = []

    for r in repos:
        if r["name"].lower() == USERNAME.lower():
            continue
        hist = ((r.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        nodes = hist.get("nodes") or []
        row = [0] * len(months_window)
        for commit in nodes:
            author_name = ((commit.get("author") or {}).get("name") or "").lower()
            if "bot" in author_name:
                continue
            dt = datetime.fromisoformat(commit["committedDate"].replace("Z", "+00:00")).astimezone(TZ_VN)
            hours24[dt.hour] += 1
            col = month_to_col.get((dt.year, dt.month))
            if col is not None:
                row[col] += 1
        if sum(row) > 0:
            repo_rows.append((short_repo_label(r["name"]), row))

    # Keep top 3 most recently pushed active repos
    proj_matrix = repo_rows[:3]
    if not proj_matrix:
        proj_matrix = [(short_repo_label(r["name"]), [0] * len(months_window)) for r in repos[:3] if r["name"].lower() != USERNAME.lower()]

    return {
        "releases": releases,
        "contributions": contributions,
        "since_year": since_year,
        "years": years,
        "segments": segments,
        "weekdays": weekdays,
        "hours24": hours24,
        "proj_months": [MONTH_INITIALS[m - 1] for _, m in months_window],
        "proj_range": format_month_range(months_window),
        "proj_matrix": proj_matrix,
    }


def pal(dark=True):
    return {
        "ey": "#71717A",
        "hi": "#FAFAFA" if dark else "#09090B",
        "mid": "#A1A1AA" if dark else "#52525B",
        "en": "#D4D4D8" if dark else "#3F3F46",
        "vi": "#8B949E" if dark else "#71717A",
        "dim": "#52525B" if dark else "#A1A1AA",
        "dim2": "#3F3F46" if dark else "#D4D4D8",
        "grid": "#FFFFFF" if dark else "#09090B",
    }


def render_hero_svg(stats, dark=True):
    """H5 Viewfinder + Hairline Ghost '164' (Left) + 3x9 Project Activity Dot Matrix (Right)"""
    c = pal(dark)
    wm_op = "0.10" if dark else "0.12"

    # Left: H5 Viewfinder + Ghost 164
    left_svg = f"""  <!-- Left: H5 Viewfinder Identity + Hairline Ghost 164 -->
  <text x="412" y="88" font-family="{MONO}" font-size="82" font-weight="700" letter-spacing="-3" fill="none" stroke="{c['grid']}" stroke-opacity="{wm_op}" stroke-width="0.85">164</text>
  <text x="8" y="14" font-family="{MONO}" font-size="8.8" letter-spacing="0.16em" fill="{c['ey']}">NGUYENTUNG164 · VIETNAM · UTC+7 · SINCE {stats['since_year']}</text>
  <g stroke="{c['hi']}" stroke-opacity="0.45" stroke-width="0.9" fill="none">
    <path d="M 8 32 L 8 24 L 16 24"/>
    <path d="M 122 24 L 130 24 L 130 32"/>
    <path d="M 8 74 L 8 82 L 16 82"/>
    <path d="M 122 82 L 130 82 L 130 74"/>
  </g>
  <text x="69" y="64" text-anchor="middle" font-family="{SANS}" font-size="38" font-weight="700" letter-spacing="-1.5" fill="{c['hi']}">Tùng</text>
  <text x="148" y="47" font-family="{MONO}" font-size="10.2" font-weight="600" letter-spacing="0.12em" fill="{c['hi']}">NATIVE DESKTOP &amp; DEV TOOLING</text>
  <text x="148" y="66" font-family="{MONO}" font-size="9.5" fill="{c['ey']}">Rust (GPUI / Tauri) · TypeScript · Python</text>
  <line x1="148" y1="75" x2="365" y2="75" stroke="{c['grid']}" stroke-opacity="0.12" stroke-width="0.75"/>
  <text x="8" y="105" font-family="{SANS}" font-size="13.2" fill="{c['en']}">Building <tspan fill="{c['hi']}" font-weight="600">native desktop apps</tspan> (Win · macOS · Linux), <tspan fill="{c['hi']}" font-weight="600">SVN/Git tools</tspan> &amp; <tspan fill="{c['hi']}" font-weight="600">AI localization</tspan>.</text>
  <text x="8" y="125" font-family="{SANS}" font-size="11.5" fill="{c['vi']}">Phần mềm đa nền tảng gọn nhẹ (Windows · macOS · Linux), tối ưu tốc độ cục bộ.</text>"""

    # Right: Project x Month 3x9 Dot Matrix
    proj_months = stats["proj_months"]
    proj_matrix = stats["proj_matrix"]
    x0, w = 626, 266
    gx0, gx1 = x0 + 82, x0 + w - 6
    dx = (gx1 - gx0) / max(1, len(proj_months) - 1)
    gy0 = 48
    dy = 27
    row_count = max(1, len(proj_matrix))
    max_v = max((v for _, row in proj_matrix for v in row), default=1) or 1

    # Latest active column of top repo for live highlight halo
    top_latest_col = -1
    if proj_matrix:
        for ci in range(len(proj_months) - 1, -1, -1):
            if proj_matrix[0][1][ci] > 0:
                top_latest_col = ci
                break

    parts = [
        "  <!-- Right: Project x Month Dot Matrix -->",
        f'  <text x="{x0}" y="16" font-family="{MONO}" font-size="9" letter-spacing="0.16em" fill="{c["ey"]}">PROJECT ACTIVITY</text>',
        f'  <text x="{x0 + w}" y="16" text-anchor="end" font-family="{MONO}" font-size="9" fill="{c["hi"]}">{escape(stats["proj_range"])}</text>',
    ]
    for r_i, (name, _) in enumerate(proj_matrix):
        y = gy0 + r_i * dy
        parts.append(f'  <text x="{x0}" y="{y + 3}" font-family="{MONO}" font-size="8.2" fill="{c["hi"] if r_i == 0 else c["mid"]}">{escape(name)}</text>')
        parts.append(f'  <line x1="{gx0 - 5}" y1="{y}" x2="{gx1 + 5}" y2="{y}" stroke="{c["grid"]}" stroke-opacity="0.06" stroke-width="0.6"/>')

    last_row_y = gy0 + (row_count - 1) * dy
    for c_i, mlbl in enumerate(proj_months):
        x = gx0 + c_i * dx
        parts.append(f'  <line x1="{x:.1f}" y1="{gy0 - 6}" x2="{x:.1f}" y2="{last_row_y + 6}" stroke="{c["grid"]}" stroke-opacity="0.06" stroke-width="0.6"/>')
        parts.append(f'  <text x="{x:.1f}" y="{last_row_y + 22}" text-anchor="middle" font-family="{MONO}" font-size="7.8" fill="{c["hi"] if c_i == len(proj_months) - 1 else c["ey"]}">{mlbl}</text>')

    for r_i, (_, row) in enumerate(proj_matrix):
        y = gy0 + r_i * dy
        for c_i, v in enumerate(row):
            x = gx0 + c_i * dx
            if v == 0:
                parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="0.9" fill="{c["grid"]}" fill-opacity="0.18"/>')
            else:
                rad = 2.0 + math.sqrt(v / max_v) * 4.6
                is_top_latest = (r_i == 0 and c_i == top_latest_col)
                is_hi = (v >= max_v * 0.6 or is_top_latest)
                op = "0.95" if is_hi else "0.52"
                parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="{rad:.1f}" fill="{c["hi"]}" fill-opacity="{op}"/>')
                if is_top_latest or v == max_v:
                    parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="{rad + 2.4:.1f}" fill="none" stroke="{c["hi"]}" stroke-opacity="0.34" stroke-width="0.7"/>')

    right_svg = "\n".join(parts)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="140" viewBox="0 0 900 140" fill="none">
{left_svg}
{right_svg}
</svg>
"""


def render_charts_svg(stats, dark=True):
    """Bottom Row: L4 Weekday Lollipop (Left) + Coding Hours 24h UTC+7 (Right)"""
    c = pal(dark)
    weekdays = stats["weekdays"]
    hours24 = stats["hours24"]

    # Left: Weekday Rhythm Lollipop
    x0, y_top, w, h = 28, 36, 534, 84
    base_y = y_top + h
    total_wd = sum(v for _, v in weekdays)
    wk_sum = sum(v for _, v in weekdays[:5])
    wk_pct = round(wk_sum / total_wd * 100) if total_wd else 0
    we_pct = (100 - wk_pct) if total_wd else 0
    max_v = max((v for _, v in weekdays), default=1) or 1
    avg_v = total_wd / len(weekdays) if weekdays else 0.0
    avg_y = base_y - (avg_v / max_v) * h
    step = w / max(1, len(weekdays) - 1)

    left_parts = [
        "  <!-- Left: Weekday Rhythm Lollipop -->",
        f'  <text x="8" y="14" font-family="{MONO}" font-size="9" letter-spacing="0.16em" fill="{c["ey"]}">WEEKDAY RHYTHM · NHỊP CODE TRONG TUẦN</text>',
        f'  <text x="582" y="14" text-anchor="end" font-family="{MONO}" font-size="9" fill="{c["hi"]}">WEEKDAYS {wk_pct}% <tspan fill="{c["ey"]}">· WEEKEND {we_pct}%</tspan></text>',
        f'  <line x1="8" y1="{base_y}" x2="582" y2="{base_y}" stroke="{c["grid"]}" stroke-opacity="0.16" stroke-width="0.75"/>',
        f'  <line x1="8" y1="{avg_y:.1f}" x2="582" y2="{avg_y:.1f}" stroke="{c["mid"]}" stroke-opacity="0.32" stroke-width="0.7" stroke-dasharray="3 3"/>',
        f'  <text x="295" y="{avg_y - 5:.1f}" text-anchor="middle" font-family="{MONO}" font-size="8" fill="{c["ey"]}">AVG {avg_v:.1f} / DAY</text>',
    ]
    for i, (day, v) in enumerate(weekdays):
        x = x0 + i * step
        y = base_y - (v / max_v) * h if v > 0 else base_y - 1.5
        is_peak = (v == max_v and v > 0)
        col = c["hi"] if is_peak else (c["mid"] if v >= avg_v * 0.8 else c["dim"])
        left_parts.append(f'  <line x1="{x:.1f}" y1="{base_y}" x2="{x:.1f}" y2="{y:.1f}" stroke="{col}" stroke-width="{"1.45" if is_peak else "1.05"}"/>')
        left_parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="{"2.8" if is_peak else "2.1"}" fill="{col}"/>')
        left_parts.append(f'  <text x="{x:.1f}" y="{y - 7:.1f}" text-anchor="middle" font-family="{MONO}" font-size="8.5" fill="{c["hi"] if is_peak else c["ey"]}">{v}</text>')
        left_parts.append(f'  <text x="{x:.1f}" y="{base_y + 14}" text-anchor="middle" font-family="{MONO}" font-size="8.5" fill="{c["hi"] if is_peak else c["ey"]}">{day.upper()}</text>')

    # Right: Coding Hours 24h (UTC+7)
    hx0, hy_top, hw, hh = 628, 34, 262, 86
    hbase_y = hy_top + hh
    hmax = max(hours24) if any(hours24) else 1
    peak_hr = hours24.index(max(hours24)) if any(hours24) else 0
    hstep = hw / (len(hours24) - 1)

    right_parts = [
        "  <!-- Right: Coding Hours 24h UTC+7 -->",
        f'  <text x="626" y="14" font-family="{MONO}" font-size="9" letter-spacing="0.16em" fill="{c["ey"]}">CODING HOURS · UTC+7</text>',
        f'  <text x="892" y="14" text-anchor="end" font-family="{MONO}" font-size="9" fill="{c["hi"]}">PEAK {peak_hr:02d}:00</text>',
        f'  <line x1="{hx0}" y1="{hy_top + hh / 2:.1f}" x2="{hx0 + hw}" y2="{hy_top + hh / 2:.1f}" stroke="{c["grid"]}" stroke-opacity="0.06" stroke-width="0.6" stroke-dasharray="2 3"/>',
        f'  <line x1="{hx0}" y1="{hbase_y}" x2="{hx0 + hw}" y2="{hbase_y}" stroke="{c["grid"]}" stroke-opacity="0.16" stroke-width="0.75"/>',
    ]
    for hr, v in enumerate(hours24):
        x = hx0 + hr * hstep
        y = hbase_y - (v / hmax) * hh if v > 0 else hbase_y - 1.5
        is_peak = (hr == peak_hr and v > 0)
        col = c["hi"] if is_peak else (c["mid"] if v >= hmax * 0.25 else (c["ey"] if v > 0 else c["dim2"]))
        sw = "1.5" if is_peak else ("1.15" if v > 0 else "0.75")
        right_parts.append(f'  <line x1="{x:.1f}" y1="{hbase_y}" x2="{x:.1f}" y2="{y:.1f}" stroke="{col}" stroke-width="{sw}" stroke-linecap="round"/>')
        if is_peak:
            right_parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="2.2" fill="{c["hi"]}"/>')
            if hr >= 16:
                right_parts.append(f'  <text x="{x - 6:.1f}" y="{y + 3:.1f}" text-anchor="end" font-family="{MONO}" font-size="8.2" fill="{c["hi"]}">{hr:02d}:00 · {v}</text>')
            else:
                right_parts.append(f'  <text x="{x + 6:.1f}" y="{y + 3:.1f}" font-family="{MONO}" font-size="8.2" fill="{c["hi"]}">{hr:02d}:00 · {v}</text>')
    for hr in [0, 6, 12, 18, 23]:
        x = hx0 + hr * hstep
        right_parts.append(f'  <text x="{x:.1f}" y="{hbase_y + 14}" text-anchor="middle" font-family="{MONO}" font-size="8" fill="{c["ey"]}">{hr:02d}h</text>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="144" viewBox="0 0 900 144" fill="none">
{chr(10).join(left_parts)}
{chr(10).join(right_parts)}
</svg>
"""


def render_metrics_svg(stats, dark=True):
    colors_bar = ["#FAFAFA", "#A1A1AA", "#63636B", "#3F3F46"] if dark else ["#09090B", "#52525B", "#A1A1AA", "#D4D4D8"]
    kpi_top = "#FFFFFF" if dark else "#09090B"
    kpi_bot = "#A1A1AA" if dark else "#52525B"
    spark_col = "#FAFAFA" if dark else "#18181B"
    spark_base = "#52525B" if dark else "#D4D4D8"
    dot_fill = "#FFFFFF" if dark else "#09090B"
    area_col = "#FFFFFF" if dark else "#09090B"
    area_op = "0.22" if dark else "0.12"
    lbl_color = "#71717A"
    sub_color = "#A1A1AA" if dark else "#71717A"
    lang_color = "#F4F4F5" if dark else "#09090B"
    tick_color = "#71717A" if dark else "#A1A1AA"
    live_dot = "#FAFAFA" if dark else "#09090B"
    sfx = "d" if dark else "l"
    bloom_attr = ' filter="url(#m-bloom)"' if dark else ""

    total_w = 884
    gap = 3
    segs = stats["segments"]
    usable_w = total_w - gap * max(0, len(segs) - 1)
    rects, glow_rects, legend = [], [], []
    x, lx = 0, 0
    for i, (name, pct) in enumerate(segs):
        w = max(8, round(usable_w * pct / 100.0))
        if i == len(segs) - 1:
            w = max(8, total_w - x)
        col = colors_bar[i % len(colors_bar)]
        rects.append(f'      <rect x="{x}" y="0" width="{w}" height="6" fill="{col}"/>')
        if i < 2:
            glow_rects.append(f'      <rect x="{x}" y="1" width="{w}" height="5" fill="{col}"/>')
        x += w + gap

        b_dot = bloom_attr if i == 0 else ""
        legend.append(
            f'      <circle cx="{lx + 4}" cy="-4" r="3.2" fill="{col}"{b_dot}/>\n'
            f'      <text x="{lx + 14}" y="0" class="lang">{escape(name)} <tspan class="pct">{pct:.1f}%</tspan></text>'
        )
        lx += max(108, len(name) * 8 + 72)

    filters_def = (
        """    <filter id="m-bloom" x="-40%" y="-60%" width="180%" height="220%">
      <feGaussianBlur stdDeviation="2.8" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="bar-blur" x="-5%" y="-150%" width="110%" height="400%">
      <feGaussianBlur stdDeviation="5"/>
    </filter>\n"""
        if dark
        else ""
    )
    under_glow = (
        f'    <g filter="url(#bar-blur)" class="bar-glow">\n{chr(10).join(glow_rects)}\n    </g>\n'
        if dark
        else ""
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="164" viewBox="0 0 900 164" fill="none">
  <defs>
{filters_def}    <linearGradient id="kpi-{sfx}" x1="0" y1="0" x2="0" y2="38" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{kpi_top}"/>
      <stop offset="100%" stop-color="{kpi_bot}"/>
    </linearGradient>
    <linearGradient id="area-{sfx}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{area_col}" stop-opacity="{area_op}"/>
      <stop offset="100%" stop-color="{area_col}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="bar-sheen-{sfx}" x1="0" y1="0" x2="210" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0"/>
      <stop offset="44%" stop-color="#FFFFFF" stop-opacity="0.24"/>
      <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0.78"/>
      <stop offset="56%" stop-color="#FFFFFF" stop-opacity="0.24"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="bar-clip-{sfx}"><rect x="0" y="0" width="884" height="6" rx="3"/></clipPath>

    <path id="sp-{sfx}1" pathLength="100" d="M 0 22 C 14 22, 18 12, 30 14 C 42 16, 48 4, 62 3"/>
    <path id="sp-{sfx}2" pathLength="100" d="M 0 21 C 12 20, 20 8, 32 13 C 44 18, 50 5, 62 2"/>
    <path id="sp-{sfx}3" pathLength="100" d="M 0 18 C 16 17, 26 15, 38 10 C 48 6, 54 4, 62 3"/>
    <path id="sp-{sfx}4" pathLength="100" d="M 0 20 L 18 12 L 36 15 L 62 2"/>
  </defs>

  <style>
    .eyebrow {{ font-family: {MONO}; font-size: 9.5px; font-weight: 600; letter-spacing: 0.16em; fill: {lbl_color}; }}
    .num {{ font-family: {SANS}; font-size: 36px; font-weight: 800; letter-spacing: -1.2px; fill: url(#kpi-{sfx}); }}
    .lbl {{ font-family: {MONO}; font-size: 9.8px; font-weight: 600; letter-spacing: 0.12em; fill: {lbl_color}; }}
    .sub {{ font-family: {SANS}; font-size: 11px; fill: {sub_color}; }}
    .lang {{ font-family: {SANS}; font-size: 12px; font-weight: 600; fill: {lang_color}; }}
    .pct {{ font-family: {MONO}; font-size: 11.2px; font-weight: 400; fill: {sub_color}; }}
    .tick {{ font-family: {MONO}; font-size: 8.5px; fill: {tick_color}; }}

    .sp-base {{ fill: none; stroke: {spark_base}; stroke-width: 1.45; stroke-linecap: round; stroke-linejoin: round; opacity: 0.55; }}
    .sp-pulse {{ fill: none; stroke: {spark_col}; stroke-width: 2.1; stroke-linecap: round; stroke-linejoin: round; stroke-dasharray: 28 120; stroke-dashoffset: 28; opacity: 0; }}
    .sp-p1 {{ animation: spWave 4.8s cubic-bezier(0.45, 0, 0.25, 1) 0.0s infinite; }}
    .sp-p2 {{ animation: spWave 4.8s cubic-bezier(0.45, 0, 0.25, 1) -1.2s infinite; }}
    .sp-p3 {{ animation: spWave 4.8s cubic-bezier(0.45, 0, 0.25, 1) -2.4s infinite; }}
    .sp-p4 {{ animation: spWave 4.8s cubic-bezier(0.45, 0, 0.25, 1) -3.6s infinite; }}

    .area-b1 {{ animation: areaPulse 4.8s ease-in-out 0.0s infinite; }}
    .area-b2 {{ animation: areaPulse 4.8s ease-in-out -1.2s infinite; }}
    .area-b3 {{ animation: areaPulse 4.8s ease-in-out -2.4s infinite; }}
    .area-b4 {{ animation: areaPulse 4.8s ease-in-out -3.6s infinite; }}

    .tip-r1 {{ transform-origin: 62px 3px; animation: tipPing 4.8s cubic-bezier(0.16, 1, 0.3, 1) 0.0s infinite; }}
    .tip-r2 {{ transform-origin: 62px 2px; animation: tipPing 4.8s cubic-bezier(0.16, 1, 0.3, 1) -1.2s infinite; }}
    .tip-r3 {{ transform-origin: 62px 3px; animation: tipPing 4.8s cubic-bezier(0.16, 1, 0.3, 1) -2.4s infinite; }}
    .tip-r4 {{ transform-origin: 62px 2px; animation: tipPing 4.8s cubic-bezier(0.16, 1, 0.3, 1) -3.6s infinite; }}

    .bar-glow {{ animation: glowBreathe 4.6s ease-in-out infinite; }}
    .live-pulse {{ transform-origin: 730px -3px; animation: liveDot 2.4s ease-in-out infinite; }}

    @keyframes spWave {{ 0% {{ stroke-dashoffset: 28; opacity: 0; }} 6% {{ opacity: 1; }} 42% {{ stroke-dashoffset: -102; opacity: 1; }} 48%,100% {{ stroke-dashoffset: -120; opacity: 0; }} }}
    @keyframes areaPulse {{ 0%,100% {{ opacity: 0.72; }} 42% {{ opacity: 1; }} }}
    @keyframes tipPing {{ 0%,38% {{ transform: scale(1); opacity: 0; }} 43% {{ transform: scale(1.1); opacity: 0.85; }} 72%,100% {{ transform: scale(3.4); opacity: 0; }} }}
    @keyframes glowBreathe {{ 0%,100% {{ opacity: 0.24; }} 50% {{ opacity: 0.44; }} }}
    @keyframes liveDot {{ 0%,100% {{ opacity: 1; transform: scale(1); }} 50% {{ opacity: 0.32; transform: scale(0.85); }} }}
  </style>

  <text x="8" y="14" class="eyebrow">LIVE TELEMETRY · SỐ LIỆU TỰ CẬP NHẬT</text>

  <g transform="translate(8, 55)">
    <g>
      <text x="0" y="0" class="num">{stats["releases"]}</text>
      <g transform="translate(56, -24)">
        <path class="area-b1" d="M 0 22 C 14 22, 18 12, 30 14 C 42 16, 48 4, 62 3 L 62 24 L 0 24 Z" fill="url(#area-{sfx})"/>
        <use href="#sp-{sfx}1" class="sp-base"/>
        <use href="#sp-{sfx}1" class="sp-pulse sp-p1"{bloom_attr}/>
        <circle r="2.5" fill="{dot_fill}" opacity="0"{bloom_attr}>
          <animateMotion dur="4.8s" keyPoints="0;1;1" keyTimes="0;0.42;1" calcMode="spline" keySplines="0.45 0 0.25 1; 0 0 1 1" repeatCount="indefinite"><mpath href="#sp-{sfx}1"/></animateMotion>
          <animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;0.05;0.40;0.46;1" dur="4.8s" repeatCount="indefinite"/>
        </circle>
        <circle cx="62" cy="3" r="2.5" stroke="{spark_col}" stroke-width="1.1" class="tip-r1"/>
        <circle cx="62" cy="3" r="2.3" fill="{dot_fill}"{bloom_attr}/>
      </g>
      <text x="0" y="18" class="lbl">SHIPPED RELEASES</text>
      <text x="0" y="34" class="sub">Bản phát hành công khai</text>
    </g>

    <g>
      <text x="232" y="0" class="num">{stats["contributions"]}</text>
      <g transform="translate(288, -24)">
        <path class="area-b2" d="M 0 21 C 12 20, 20 8, 32 13 C 44 18, 50 5, 62 2 L 62 24 L 0 24 Z" fill="url(#area-{sfx})"/>
        <use href="#sp-{sfx}2" class="sp-base"/>
        <use href="#sp-{sfx}2" class="sp-pulse sp-p2"{bloom_attr}/>
        <circle r="2.5" fill="{dot_fill}" opacity="0"{bloom_attr}>
          <animateMotion dur="4.8s" begin="-1.2s" keyPoints="0;1;1" keyTimes="0;0.42;1" calcMode="spline" keySplines="0.45 0 0.25 1; 0 0 1 1" repeatCount="indefinite"><mpath href="#sp-{sfx}2"/></animateMotion>
          <animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;0.05;0.40;0.46;1" dur="4.8s" begin="-1.2s" repeatCount="indefinite"/>
        </circle>
        <circle cx="62" cy="2" r="2.5" stroke="{spark_col}" stroke-width="1.1" class="tip-r2"/>
        <circle cx="62" cy="2" r="2.3" fill="{dot_fill}"{bloom_attr}/>
      </g>
      <text x="232" y="18" class="lbl">CONTRIBUTIONS · 1Y</text>
      <text x="232" y="34" class="sub">Đóng góp trong năm qua</text>
    </g>

    <g>
      <text x="468" y="0" class="num">{stats["since_year"]}</text>
      <g transform="translate(562, -24)">
        <path class="area-b3" d="M 0 18 C 16 17, 26 15, 38 10 C 48 6, 54 4, 62 3 L 62 24 L 0 24 Z" fill="url(#area-{sfx})"/>
        <use href="#sp-{sfx}3" class="sp-base"/>
        <use href="#sp-{sfx}3" class="sp-pulse sp-p3"{bloom_attr}/>
        <circle r="2.5" fill="{dot_fill}" opacity="0"{bloom_attr}>
          <animateMotion dur="4.8s" begin="-2.4s" keyPoints="0;1;1" keyTimes="0;0.42;1" calcMode="spline" keySplines="0.45 0 0.25 1; 0 0 1 1" repeatCount="indefinite"><mpath href="#sp-{sfx}3"/></animateMotion>
          <animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;0.05;0.40;0.46;1" dur="4.8s" begin="-2.4s" repeatCount="indefinite"/>
        </circle>
        <circle cx="62" cy="3" r="2.5" stroke="{spark_col}" stroke-width="1.1" class="tip-r3"/>
        <circle cx="62" cy="3" r="2.3" fill="{dot_fill}"{bloom_attr}/>
      </g>
      <text x="468" y="18" class="lbl">ON GITHUB SINCE</text>
      <text x="468" y="34" class="sub">{stats["years"]}+ năm hoạt động</text>
    </g>

    <g>
      <text x="698" y="0" class="num">3</text>
      <g transform="translate(734, -24)">
        <path class="area-b4" d="M 0 20 L 18 12 L 36 15 L 62 2 L 62 24 L 0 24 Z" fill="url(#area-{sfx})"/>
        <use href="#sp-{sfx}4" class="sp-base"/>
        <use href="#sp-{sfx}4" class="sp-pulse sp-p4"{bloom_attr}/>
        <circle r="2.5" fill="{dot_fill}" opacity="0"{bloom_attr}>
          <animateMotion dur="4.8s" begin="-3.6s" keyPoints="0;1;1" keyTimes="0;0.42;1" calcMode="spline" keySplines="0.45 0 0.25 1; 0 0 1 1" repeatCount="indefinite"><mpath href="#sp-{sfx}4"/></animateMotion>
          <animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;0.05;0.40;0.46;1" dur="4.8s" begin="-3.6s" repeatCount="indefinite"/>
        </circle>
        <circle cx="62" cy="2" r="2.5" stroke="{spark_col}" stroke-width="1.1" class="tip-r4"/>
        <circle cx="62" cy="2" r="2.3" fill="{dot_fill}"{bloom_attr}/>
      </g>
      <text x="698" y="18" class="lbl">DESKTOP ENGINES</text>
      <text x="698" y="34" class="sub">GPUI · Tauri · Electron</text>
    </g>
  </g>

  <g transform="translate(8, 116)">
{under_glow}    <g clip-path="url(#bar-clip-{sfx})">
{chr(10).join(rects)}
      <rect x="-210" y="0" width="210" height="6" fill="url(#bar-sheen-{sfx})">
        <animate attributeName="x" values="-210;960;960" keyTimes="0;0.55;1" dur="4.6s" calcMode="spline" keySplines="0.42 0 0.22 1; 0 0 1 1" repeatCount="indefinite"/>
      </rect>
    </g>
    <g transform="translate(0, 28)">
{chr(10).join(legend)}
      <circle cx="730" cy="-3" r="2.4" fill="{live_dot}" class="live-pulse"{bloom_attr}/>
      <text x="884" y="0" text-anchor="end" class="tick">AUTO-SYNCED DAILY · GRAPHQL</text>
    </g>
  </g>
</svg>
"""


def main():
    stats = fetch_stats()
    assets = Path(__file__).resolve().parent.parent / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "hero-dark.svg").write_text(render_hero_svg(stats, dark=True), encoding="utf-8")
    (assets / "hero-light.svg").write_text(render_hero_svg(stats, dark=False), encoding="utf-8")
    (assets / "charts-dark.svg").write_text(render_charts_svg(stats, dark=True), encoding="utf-8")
    (assets / "charts-light.svg").write_text(render_charts_svg(stats, dark=False), encoding="utf-8")
    (assets / "metrics-dark.svg").write_text(render_metrics_svg(stats, dark=True), encoding="utf-8")
    (assets / "metrics-light.svg").write_text(render_metrics_svg(stats, dark=False), encoding="utf-8")


if __name__ == "__main__":
    main()
