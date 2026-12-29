"""Build the profile's stat cards as SVG files, from GitHub's own API.

Run daily by .github/workflows/profile-cards.yml. Needs GITHUB_TOKEN and PROFILE_USER.
Only public repositories are counted. Uses the standard library only.
"""
import datetime as dt
import html
import json
import os
import urllib.request

USER = os.environ.get("PROFILE_USER", "sarvanithin")
TOKEN = os.environ["GITHUB_TOKEN"]
OUT = os.environ.get("CARDS_DIR", "profile-cards")

BG, BORDER, TITLE, TEXT, MUTED = "#0d1117", "#30363d", "#58a6ff", "#c9d1d9", "#8b949e"
ACCENT = "#fe428e"
FONT = "font-family:'Segoe UI',Ubuntu,'Helvetica Neue',Arial,sans-serif"


def gql(query, variables=None):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-cards"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.loads(r.read())
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


def fetch():
    base = gql(
        """query($login:String!){ user(login:$login){
          name createdAt followers{totalCount}
          pullRequests{totalCount} issues{totalCount}
          repositoriesContributedTo(contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,REPOSITORY]){totalCount}
          repositories(ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC,first:100){totalCount nodes{
            name stargazerCount languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}
          contributionsCollection{totalCommitContributions contributionCalendar{totalContributions}}
        }}""",
        {"login": USER},
    )["user"]
    # Commits per public repository, summed over every year since the account was made.
    per_repo, lifetime = {}, 0
    start = int(base["createdAt"][:4])
    now = dt.datetime.now(dt.timezone.utc)
    for year in range(start, now.year + 1):
        frm = f"{year}-01-01T00:00:00Z"
        to = f"{year}-12-31T23:59:59Z" if year < now.year else now.strftime("%Y-%m-%dT%H:%M:%SZ")
        cc = gql(
            """query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
              contributionsCollection(from:$from,to:$to){ contributionCalendar{totalContributions}
                commitContributionsByRepository(maxRepositories:25){
                  repository{nameWithOwner isPrivate stargazerCount} contributions{totalCount}}}}}""",
            {"login": USER, "from": frm, "to": to},
        )["user"]["contributionsCollection"]
        lifetime += cc["contributionCalendar"]["totalContributions"]
        for item in cc["commitContributionsByRepository"]:
            repo = item["repository"]
            if repo["isPrivate"]:
                continue
            entry = per_repo.setdefault(repo["nameWithOwner"], {"commits": 0, "stars": repo["stargazerCount"]})
            entry["commits"] += item["contributions"]["totalCount"]
    base["per_repo"], base["lifetime"] = per_repo, lifetime
    return base


def card(width, height, title, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="6" fill="{BG}" stroke="{BORDER}"/>'
        f'<text x="25" y="35" style="{FONT};font-size:18px;font-weight:600" fill="{TITLE}">{html.escape(title)}</text>'
        f"{body}</svg>"
    )


def stats_card(d):
    repos = d["repositories"]["nodes"]
    rows = [
        ("Total stars earned", sum(r["stargazerCount"] for r in repos)),
        (f"Commits in {dt.date.today().year}", d["contributionsCollection"]["totalCommitContributions"]),
        ("Pull requests", d["pullRequests"]["totalCount"]),
        ("Issues", d["issues"]["totalCount"]),
        ("Contributed to (last year)", d["repositoriesContributedTo"]["totalCount"]),
        ("Public repositories", d["repositories"]["totalCount"]),
    ]
    body = "".join(
        f'<text x="25" y="{70 + i * 26}" style="{FONT};font-size:14px" fill="{TEXT}">{html.escape(k)}:</text>'
        f'<text x="300" y="{70 + i * 26}" style="{FONT};font-size:14px;font-weight:700" fill="{TEXT}">{v:,}</text>'
        for i, (k, v) in enumerate(rows)
    )
    name = d.get("name") or USER
    return card(450, 70 + len(rows) * 26, f"{name}'s GitHub Stats", body)


def langs_card(d):
    sizes, colors = {}, {}
    for repo in d["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            n = e["node"]["name"]
            sizes[n] = sizes.get(n, 0) + e["size"]
            colors[n] = e["node"]["color"] or MUTED
    grand = sum(sizes.values()) or 1
    top = [kv for kv in sorted(sizes.items(), key=lambda kv: -kv[1]) if kv[1] / grand >= 0.001][:8]
    total = sum(v for _, v in top) or 1
    x, bar = 25, ""
    for n, v in top:
        w = 400 * v / total
        bar += f'<rect x="{x:.1f}" y="55" width="{w:.1f}" height="8" fill="{colors[n]}"/>'
        x += w
    items = ""
    for i, (n, v) in enumerate(top):
        cx, cy = 25 + (i % 2) * 210, 90 + (i // 2) * 24
        items += (
            f'<circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{colors[n]}"/>'
            f'<text x="{cx + 16}" y="{cy}" style="{FONT};font-size:13px" fill="{TEXT}">{html.escape(n)} {100 * v / total:.1f}%</text>'
        )
    return card(450, 100 + ((len(top) + 1) // 2) * 24, "Most Used Languages", bar + items)


def trophies_card(d):
    stars = sum(r["stargazerCount"] for r in d["repositories"]["nodes"])
    metrics = [
        ("Contributions", d["lifetime"], [10, 100, 500, 1000, 2000, 5000]),
        ("Repositories", d["repositories"]["totalCount"], [1, 10, 20, 30, 50, 100]),
        ("Pull requests", d["pullRequests"]["totalCount"], [1, 10, 20, 50, 100, 200]),
        ("Stars", stars, [1, 10, 30, 50, 100, 200]),
        ("Followers", d["followers"]["totalCount"], [1, 10, 20, 50, 100, 200]),
        ("Issues", d["issues"]["totalCount"], [1, 10, 20, 50, 100, 200]),
    ]
    ranks = ["C", "B", "A", "AA", "AAA", "S"]
    body = ""
    for i, (label, value, steps) in enumerate(metrics):
        level = sum(value >= s for s in steps)
        rank = ranks[level - 1] if level else "-"
        x = 25 + i * 118
        body += (
            f'<rect x="{x}" y="52" width="106" height="106" rx="6" fill="#161b22" stroke="{BORDER}"/>'
            f'<text x="{x + 53}" y="98" text-anchor="middle" style="{FONT};font-size:30px;font-weight:700" fill="{ACCENT if level else MUTED}">{rank}</text>'
            f'<text x="{x + 53}" y="124" text-anchor="middle" style="{FONT};font-size:13px;font-weight:600" fill="{TEXT}">{label}</text>'
            f'<text x="{x + 53}" y="144" text-anchor="middle" style="{FONT};font-size:12px" fill="{MUTED}">{value:,}</text>'
        )
    return card(25 + len(metrics) * 118 + 7, 178, "GitHub Trophies", body)


def repos_card(d):
    top = sorted(d["per_repo"].items(), key=lambda kv: -kv[1]["commits"])[:5]
    if not top:
        body = f'<text x="25" y="70" style="{FONT};font-size:14px" fill="{MUTED}">No public commits yet</text>'
        return card(450, 95, "Top Contributed Repositories", body)
    peak = top[0][1]["commits"] or 1
    body = ""
    for i, (name, info) in enumerate(top):
        y = 68 + i * 30
        w = 160 * info["commits"] / peak
        body += (
            f'<text x="25" y="{y}" style="{FONT};font-size:13px" fill="{TEXT}">{html.escape(name.split("/")[-1][:28])}</text>'
            f'<rect x="230" y="{y - 10}" width="{w:.1f}" height="10" rx="2" fill="{TITLE}"/>'
            f'<text x="{236 + w:.1f}" y="{y}" style="{FONT};font-size:12px" fill="{MUTED}">{info["commits"]:,}</text>'
        )
    return card(450, 75 + len(top) * 30, "Top Contributed Repositories", body)


def main():
    d = fetch()
    os.makedirs(OUT, exist_ok=True)
    for name, svg in {
        "stats.svg": stats_card(d),
        "top-langs.svg": langs_card(d),
        "trophies.svg": trophies_card(d),
        "top-repos.svg": repos_card(d),
    }.items():
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(svg)
    print("cards written:", ", ".join(sorted(os.listdir(OUT))))


if __name__ == "__main__":
    main()
