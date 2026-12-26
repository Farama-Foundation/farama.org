"""Offline regression checks for the stats job and generated project pages."""

import datetime
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests
import yaml
from bs4 import BeautifulSoup

import scrape_stats as stats


class ScraperTests(unittest.TestCase):
    @patch.object(stats.requests, "get")
    def test_missing_downloads_are_not_zero(self, get):
        get.return_value.text = r'{\"totalDownloads\":0,\"downloads\":[]}'
        self.assertEqual(stats.scrape_project_downloads("example"), 0)
        get.return_value.text = "<html>Unavailable</html>"
        with self.assertRaises(ValueError):
            stats.scrape_project_downloads("example")
        get.return_value.raise_for_status.side_effect = requests.HTTPError("404")
        with self.assertRaises(requests.HTTPError):
            stats.scrape_project_downloads("example")

    @patch.object(stats, "get")
    def test_package_selection_and_zero_dependents(self, get):
        menu = b"""
            <a class="select-menu-item" href="?package_id=abc%3D&amp;page=1">
                <span class="select-menu-item-text">test-package</span>
            </a>"""
        body = b'<div id="dependents"><a class="btn-link selected">0 Repositories</a></div>'
        get.side_effect = [Mock(content=menu), Mock(content=body)]
        self.assertEqual(stats.scrape_dependents("Example", "test-package"), 0)
        self.assertEqual(get.call_args.kwargs["params"]["package_id"], "abc=")
        with self.assertRaises(ValueError):
            stats.retrieve_dependents_from_html(menu)

    @patch.object(stats, "github_api")
    def test_contributors_are_paginated_and_deduplicated(self, api):
        api.side_effect = [
            [{"login": str(i)} for i in range(100)],
            [{"login": "last"}],
            [{"login": "last"}, {"login": "new"}],
        ]
        counts, total = stats.scrape_contributors([{"repo": "A"}, {"repo": "B"}])
        self.assertEqual(counts, {"A": 101, "B": 2})
        self.assertEqual(total, 102)

    def test_failed_metric_keeps_summary_and_history(self):
        month = datetime.date.today().strftime("%Y-%m")
        history = {"A": {"downloads": {month: 3}}, "B": {"downloads": {month: 7}}}
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            (data / "stats.yml").write_text("downloads: 10\nstars: 5\n")
            (data / "complete_stats.yml").write_text(yaml.safe_dump(history))
            (data / "metrics.yml").write_text("downloads: {legacy: {}}\n")
            (data / "projects.yml").write_text(
                "- github: https://github.com/org/A\n- github: https://github.com/org/B\n"
            )
            with patch.multiple(
                stats,
                DATA_DIR=data,
                scrape_project_downloads=Mock(side_effect=[8, requests.Timeout("timeout")]),
                scrape_contributors=Mock(return_value=({}, 0)),
                scrape_repos_use=Mock(return_value=({}, 0)),
                scrape_stars=Mock(return_value=({"A": 0, "B": 0}, 0)),
            ), patch("builtins.print") as log:
                stats.scrape_stats()
                self.assertIn("Keeping previous downloads", log.call_args.args[0])
            summary = yaml.safe_load((data / "stats.yml").read_text())
            saved = yaml.safe_load((data / "complete_stats.yml").read_text())
            self.assertEqual(summary["downloads"], 10)
            self.assertEqual(summary["stars"], 0)
            for repo in history:
                self.assertEqual(saved[repo]["downloads"], history[repo]["downloads"])
                self.assertEqual(saved[repo]["stars"][month], 0)


class SiteTests(unittest.TestCase):
    def test_home_overview_and_detail_pages_agree(self):
        site = Path(os.getenv("SITE_DIR", "_site"))
        if not (site / "index.html").exists():
            self.skipTest("Build the site first with bundle exec jekyll build")

        def page(path):
            return BeautifulSoup((site / path).read_text(), "html.parser")

        cards = page("stats.html").select(".stats > details")
        links = page("index.html").select(".farama-stats a")
        projects = yaml.safe_load((stats.DATA_DIR / "projects.yml").read_text())
        metrics = yaml.safe_load((stats.DATA_DIR / "metrics.yml").read_text())
        self.assertEqual(len(cards), len(metrics))
        self.assertEqual(len(links), len(metrics))
        for key, link, card in zip(metrics, links, cards):
            with self.subTest(metric=key):
                self.assertEqual(link["href"], metrics[key]["path"])
                detail = page(link["href"].lstrip("/") + ".html").select_one(".stats > details")
                self.assertEqual(card.get_text(strip=True), detail.get_text(strip=True))
                total = card.strong.get_text(strip=True)
                self.assertEqual(total, link.select_one(".farama-stats__number").text)
                rows = card.select(".project-stat")
                names = [row.span.text for row in rows]
                self.assertEqual(names, [p["name"] for p in projects])
                if key != "colaborators":
                    values = [int(row.select("span")[1].text.replace(",", "")) for row in rows]
                    self.assertEqual(sum(values), int(total.replace(",", "")))
