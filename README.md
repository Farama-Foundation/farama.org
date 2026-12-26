# The Farama Foundation website

This repository powers [farama.org](https://farama.org/), including the [project directory](https://farama.org/projects) and the shared navigation on Farama documentation sites.

## Setup

Install [mise](https://mise.jdx.dev/), then from the repo root:

```
mise install
bundle install
```

This installs Ruby, `just`, and `bundler` (via the `mise postinstall` hook), then the Jekyll gems.

## Serving locally

Serve on the local network (accessible from phone):
```
just serve
```

Find your IP:
```
just find-local-ip
```
Then open `http://<your-ip>:4000` on the other device.

## Shared docs header

Every Farama documentation site loads [`assets/docs/shared.js`](assets/docs/shared.js) from farama.org on each page view, including on archived docs versions. It builds the Farama project menu from [`api/projects.json`](api/projects.json) (generated from [`_data/projects.yml`](_data/projects.yml)) and loads the December fundraising banner in [`assets/fundraising`](assets/fundraising).

A change to any of these is live on all docs sites as soon as this site deploys, with no docs rebuild. Keep the script dependency free and tolerant of old page markup, since it also runs on docs built years ago.

## Analytics consent

Production builds use the `google_analytics` measurement ID in `_config.yml`.
A bottom banner asks visitors to Allow or Deny analytics before loading Google's
script. The choice is saved for this site in `acceptedCookieAlert`; when browser
storage is unavailable, it applies only to the current page. Development builds
do not include analytics. Verify the production build with Tag Assistant after
deployment and after accepting analytics.

## Stats and regression checks

The daily job reads the active repositories from `_data/projects.yml`. The homepage,
stats pages and download scraper share the legacy package mappings in `_data/metrics.yml`.
A failed lookup keeps the previous summary and history for that metric. Other
metrics can still update. Contributors are counted once across repositories.

To run the offline checks, use a Python environment with the same dependencies
as the stats job. From the repo root, run

```sh
python -m pip install requests pyyaml beautifulsoup4
bundle exec jekyll build
python -B -m unittest discover -s _scripts
```

## Built with

* Jekyll
* Bootstrap 5
* Font Awesome
