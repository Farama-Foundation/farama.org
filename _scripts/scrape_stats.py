import datetime
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests
import yaml
from bs4 import BeautifulSoup


DATA_DIR = Path(__file__).resolve().parent.parent / "_data"
DOWNLOADS_URL = "https://pepy.tech/projects/{pip_project}"
REPO_URL = "https://api.github.com/repos/Farama-Foundation/{repo}"
DEPENDENTS_URL = "https://github.com/Farama-Foundation/{repo}/network/dependents"
GYM_DEPENDENTS_URL = "https://github.com/openai/gym/network/dependents"


def get(url, **kwargs):
    response = requests.get(url, timeout=15, **kwargs)
    response.raise_for_status()
    return response


def github_api(repo, suffix="", **kwargs):
    token = os.environ.get("GH_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return get(REPO_URL.format(repo=repo) + suffix, headers=headers, **kwargs).json()


def scrape_project_downloads(project):
    response = get(DOWNLOADS_URL.format(pip_project=project))
    match = re.search(r'\\"totalDownloads\\":(\d+)(?=[,}])', response.text)
    if not match:
        raise ValueError(f"Missing download count for {project}")
    return int(match[1])


def scrape_downloads(projects):
    # Use the same legacy packages the site includes in its breakdowns.
    metrics = yaml.safe_load((DATA_DIR / "metrics.yml").read_text())
    packages = {project["repo"]: project["pip"] for project in projects}
    for legacy in metrics["downloads"]["legacy"].values():
        for name in legacy:
            packages[name] = name

    counts = {repo: scrape_project_downloads(name) for repo, name in packages.items()}
    return counts, sum(counts.values())


def scrape_stars(projects):
    counts = {}
    for project in projects:
        repo = project["repo"]
        counts[repo] = github_api(repo)["stargazers_count"]
    return counts, sum(counts.values())


def scrape_contributors(projects):
    counts = {}
    usernames = set()
    for project in projects:
        repo = project["repo"]
        contributors = set()
        page = 1
        while True:
            batch = github_api(
                repo, "/contributors", params={"per_page": 100, "page": page}
            )
            if not isinstance(batch, list):
                raise ValueError(f"Unexpected contributors response for {repo}")
            contributors.update(user["login"] for user in batch)
            if len(batch) < 100:
                break
            page += 1
        counts[repo] = len(contributors)
        usernames.update(contributors)
    return counts, len(usernames)


def retrieve_dependents_from_html(html):
    soup = BeautifulSoup(html, "html.parser")
    selected = soup.select_one("#dependents a.btn-link.selected")
    if selected:
        match = re.fullmatch(
            r"([\d,]+)\s+(?:Repository|Repositories)", selected.get_text(" ", strip=True)
        )
        if match:
            return int(match[1].replace(",", ""))
    raise ValueError("Missing dependent repository count")


def find_package_id(html, pip_name):
    """Return the GitHub dependents package_id whose dropdown label matches the
    given PyPI package name, or None if there is no dropdown / no match.

    GitHub's "Used by" page can track several packages per repo (the PyPI
    package plus GitHub-repository packages, often inherited from a pre-fork
    history). Without a package_id GitHub shows a default that is sometimes the
    wrong one with 0 dependents. The PyPI package appears in the selector as a
    bare name (e.g. "highway-env"), while repository packages are prefixed with
    "github.com/", so matching the bare name against the pip name selects the
    correct package.
    """
    soup = BeautifulSoup(html, "html.parser")
    for item in soup.select("a.select-menu-item"):
        text_el = item.select_one(".select-menu-item-text")
        if text_el is None:
            continue
        if text_el.text.strip().lower() == pip_name.lower():
            query = parse_qs(urlsplit(item.get("href", "")).query)
            if query.get("package_id"):
                return query["package_id"][0]
    return None


def scrape_dependents(repo, package):
    url = GYM_DEPENDENTS_URL if repo == "gym" else DEPENDENTS_URL.format(repo=repo)
    response = get(url)
    package_id = find_package_id(response.content, package)
    if package_id:
        response = get(url, params={"package_id": package_id})
    try:
        return retrieve_dependents_from_html(response.content)
    except ValueError as error:
        raise ValueError(f"{repo}: {error}") from error


def scrape_repos_use(projects):
    counts = {p["repo"]: scrape_dependents(p["repo"], p["pip"]) for p in projects}
    counts["gym"] = scrape_dependents("gym", "gym")
    return counts, sum(counts.values())


def parse_project(project):
    repo = project["github"].rstrip("/").split("/")[-1]
    return {"repo": repo, "pip": project.get("pip", repo)}


def scrape_stats():
    month = datetime.date.today().strftime("%Y-%m")
    stats_file = DATA_DIR / "stats.yml"
    history_file = DATA_DIR / "complete_stats.yml"
    stats = yaml.safe_load(stats_file.read_text()) or {}
    history = yaml.safe_load(history_file.read_text()) or {}
    projects = yaml.safe_load((DATA_DIR / "projects.yml").read_text())
    projects = [parse_project(project) for project in projects]

    # Keep the existing data keys, including the historical spelling of "colaborators".
    scrapers = {
        "downloads": scrape_downloads,
        "colaborators": scrape_contributors,
        "repos_use": scrape_repos_use,
        "stars": scrape_stars,
    }
    for key, scrape in scrapers.items():
        try:
            counts, total = scrape(projects)
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            # A partial set would publish a false drop in the total and the history.
            print(f"::warning::Keeping previous {key} data: {error}")
            continue

        stats[key] = total
        for repo, value in counts.items():
            history.setdefault(repo, {}).setdefault(key, {})[month] = value

    stats_file.write_text(yaml.safe_dump(stats))
    history_file.write_text(yaml.safe_dump(history))


if __name__ == "__main__":
    scrape_stats()
