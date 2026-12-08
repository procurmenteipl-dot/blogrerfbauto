name: Auto Post Blogger to Facebook

on:
  schedule:
    - cron: "*/10 * * * *"
  workflow_dispatch:

permissions:
  contents: write

jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repo
        uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install dependencies
        run: pip install feedparser requests

      - name: Run publisher
        env:
          USA_TREND_TOKEN: ${{ secrets.USA_TREND_TOKEN }}
          GLOBAL_CAREER_TOKEN: ${{ secrets.GLOBAL_CAREER_TOKEN }}
          HNS_NEWS_TOKEN: ${{ secrets.HNS_NEWS_TOKEN }}
        run: python publish.py

      - name: Save posted history
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "github-actions[bot]@users.noreply.github.com"
          git pull --rebase origin main || true
          git add posted_links.json
          git commit -m "Update posted links" || exit 0
          git push
