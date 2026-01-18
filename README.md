# Gokalp's Web Scraper

A configurable Python web scraper for extracting blog content from dynamic websites. Uses Playwright for JavaScript-rendered pages and outputs structured Markdown files.

## Features

- **Dynamic Content Support**: Uses Playwright to handle JavaScript-rendered pages
- **Configurable Selectors**: YAML configuration files for site-specific CSS/XPath selectors
- **Structured Output**: Markdown files with YAML frontmatter (title, author, date, tags, etc.)
- **Image Handling**: Downloads images and updates references to local paths
- **Pagination Support**: Handles numbered pages, "Load More" buttons, and infinite scroll
- **Rate Limiting**: Configurable delays to ensure polite scraping

## Installation

```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browsers
playwright install chromium
```

## Usage

```bash
# Scrape a specific page type
python main.py --config configs/hightower.yaml --page news

# Scrape with custom output directory
python main.py --config configs/hightower.yaml --page news --output ./my-output

# Scrape multiple page types
python main.py --config configs/hightower.yaml --page news,insights

# Show help
python main.py --help
```

## Configuration

Create a YAML config file for each website you want to scrape:

```yaml
name: example-site
base_url: https://example.com

pages:
  news:
    url: /news
    list_selector: ".article-card"
    pagination:
      type: numbered  # or "load_more" or "infinite_scroll"
      selector: ".pagination a"
      next_selector: ".next-page"
    article:
      title: "h1.title"
      body: ".content"
      author: ".author"
      date: ".date"
      tags: ".tags a"
      images: ".content img"

rate_limit:
  delay_seconds: 2
  max_concurrent: 1
```

## Output Structure

```
output/
├── news/
│   ├── images/
│   │   ├── article-1-img-1.png
│   │   └── article-1-img-2.jpg
│   ├── article-title-1.md
│   └── article-title-2.md
└── insights/
    └── ...
```

Each Markdown file includes frontmatter:

```markdown
---
title: "Article Title"
author: "Author Name"
date: "2026-01-15"
url: "https://example.com/article"
tags: ["tag1", "tag2"]
---

# Article Title

Article content here...

![Image description](./images/article-1-img-1.png)
```

## Adding New Sites

1. Create a new YAML config in `configs/`
2. Inspect the target website's DOM structure
3. Add CSS selectors for content elements
4. Run the scraper with your new config

## License

MIT
