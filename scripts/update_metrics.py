import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "nguyentung164")
TOKEN = os.environ.get("GITHUB_TOKEN", "")

QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    repositories(first: 100, privacy: PUBLIC, isFork: false) {
      nodes {
        releases { totalCount }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name }
          }
        }
      }
    }
    contributionsCollection {
      contributionCalendar { totalContributions }
    }
  }
}
"""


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
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))["data"]["user"]

    repos = data["repositories"]["nodes"]
    releases = sum(r["releases"]["totalCount"] for r in repos)
    contributions = data["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    since_year = int(data["createdAt"][:4])
    years = max(1, datetime.now(timezone.utc).year - since_year)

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

    return {
        "releases": releases,
        "contributions": contributions,
        "since_year": since_year,
        "years": years,
        "segments": segments,
    }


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
            f'      <text x="{lx + 14}" y="0" class="lang">{name} <tspan class="pct">{pct:.1f}%</tspan></text>'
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
    .eyebrow {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 9.5px; font-weight: 600; letter-spacing: 0.16em; fill: {lbl_color}; }}
    .num {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 36px; font-weight: 800; letter-spacing: -1.2px; fill: url(#kpi-{sfx}); }}
    .lbl {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 9.8px; font-weight: 600; letter-spacing: 0.12em; fill: {lbl_color}; }}
    .sub {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 11px; fill: {sub_color}; }}
    .lang {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 12px; font-weight: 600; fill: {lang_color}; }}
    .pct {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 11.2px; font-weight: 400; fill: {sub_color}; }}
    .tick {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 8.5px; fill: {tick_color}; }}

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
    (assets / "metrics-dark.svg").write_text(render_metrics_svg(stats, dark=True), encoding="utf-8")
    (assets / "metrics-light.svg").write_text(render_metrics_svg(stats, dark=False), encoding="utf-8")


if __name__ == "__main__":
    main()
