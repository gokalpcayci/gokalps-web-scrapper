"""
Configuration loader for site-specific scraping settings.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml


@dataclass
class ArticleSelectors:
    """CSS selectors for extracting article content."""
    title: str = "h1"
    body: str = "article"
    author: Optional[str] = None
    date: Optional[str] = None
    tags: Optional[str] = None
    images: Optional[str] = "img"


@dataclass
class PaginationConfig:
    """Configuration for handling pagination."""
    type: str = "numbered"  # numbered, load_more, infinite_scroll
    selector: Optional[str] = None
    next_selector: Optional[str] = None
    max_pages: int = 100


@dataclass
class PageConfig:
    """Configuration for a specific page type (e.g., news, insights)."""
    url: str
    list_selector: str
    article: ArticleSelectors = field(default_factory=ArticleSelectors)
    pagination: PaginationConfig = field(default_factory=PaginationConfig)
    wait_for: Optional[str] = None  # Selector to wait for before scraping


@dataclass
class RateLimitConfig:
    """Rate limiting configuration."""
    delay_seconds: float = 2.0
    max_concurrent: int = 1


@dataclass
class SiteConfig:
    """Complete configuration for a website."""
    name: str
    base_url: str
    pages: dict[str, PageConfig]
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)
    user_agent: Optional[str] = None
    
    def get_page_config(self, page_name: str) -> PageConfig:
        """Get configuration for a specific page type."""
        if page_name not in self.pages:
            available = ", ".join(self.pages.keys())
            raise ValueError(f"Unknown page '{page_name}'. Available: {available}")
        return self.pages[page_name]


def load_config(config_path: str | Path) -> SiteConfig:
    """
    Load site configuration from a YAML file.
    
    Args:
        config_path: Path to the YAML configuration file.
        
    Returns:
        SiteConfig object with all settings.
    """
    config_path = Path(config_path)
    
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    
    with open(config_path, "r", encoding="utf-8") as f:
        raw_config = yaml.safe_load(f)
    
    return _parse_config(raw_config)


def _parse_config(raw: dict) -> SiteConfig:
    """Parse raw YAML dict into typed config objects."""
    
    # Parse rate limit
    rate_limit_raw = raw.get("rate_limit", {})
    rate_limit = RateLimitConfig(
        delay_seconds=rate_limit_raw.get("delay_seconds", 2.0),
        max_concurrent=rate_limit_raw.get("max_concurrent", 1)
    )
    
    # Parse pages
    pages = {}
    for page_name, page_raw in raw.get("pages", {}).items():
        # Parse article selectors
        article_raw = page_raw.get("article", {})
        article = ArticleSelectors(
            title=article_raw.get("title", "h1"),
            body=article_raw.get("body", "article"),
            author=article_raw.get("author"),
            date=article_raw.get("date"),
            tags=article_raw.get("tags"),
            images=article_raw.get("images", "img")
        )
        
        # Parse pagination
        pagination_raw = page_raw.get("pagination", {})
        pagination = PaginationConfig(
            type=pagination_raw.get("type", "numbered"),
            selector=pagination_raw.get("selector"),
            next_selector=pagination_raw.get("next_selector"),
            max_pages=pagination_raw.get("max_pages", 100)
        )
        
        pages[page_name] = PageConfig(
            url=page_raw["url"],
            list_selector=page_raw["list_selector"],
            article=article,
            pagination=pagination,
            wait_for=page_raw.get("wait_for")
        )
    
    return SiteConfig(
        name=raw["name"],
        base_url=raw["base_url"].rstrip("/"),
        pages=pages,
        rate_limit=rate_limit,
        user_agent=raw.get("user_agent")
    )
