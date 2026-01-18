"""
Content parser for extracting structured data from HTML.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag
from rich.console import Console

from .config_loader import PageConfig, ArticleSelectors

console = Console()


@dataclass
class ArticleLink:
    """A link to an article found on a listing page."""
    url: str
    title: Optional[str] = None


@dataclass
class ParsedArticle:
    """Structured article content."""
    url: str
    title: str
    body: str  # HTML content
    body_text: str  # Plain text content
    author: Optional[str] = None
    date: Optional[str] = None
    date_parsed: Optional[datetime] = None
    tags: list[str] = field(default_factory=list)
    images: list[dict] = field(default_factory=list)  # [{src, alt, local_path}]
    
    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "url": self.url,
            "title": self.title,
            "author": self.author,
            "date": self.date,
            "tags": self.tags,
            "images": self.images,
            "body": self.body,
            "body_text": self.body_text,
        }


class ContentParser:
    """
    Parser for extracting content using configurable CSS selectors.
    """
    
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
    
    def extract_article_links(self, html: str, page_config: PageConfig) -> list[ArticleLink]:
        """
        Extract links to individual articles from a listing page.
        
        Args:
            html: HTML content of the listing page.
            page_config: Configuration with selectors.
            
        Returns:
            List of ArticleLink objects.
        """
        soup = BeautifulSoup(html, "lxml")
        links = []
        
        # Find all article cards/items
        items = soup.select(page_config.list_selector)
        console.print(f"[dim]Found {len(items)} items with selector '{page_config.list_selector}'[/dim]")
        
        for item in items:
            # Find the link within the item
            link_elem = item.find("a", href=True)
            if not link_elem:
                # The item itself might be a link
                if item.name == "a" and item.get("href"):
                    link_elem = item
                else:
                    continue
            
            href = link_elem.get("href", "")
            if not href or href == "#":
                continue
            
            # Make absolute URL
            url = urljoin(self.base_url, href)
            
            # Try to extract title
            title = None
            title_elem = item.select_one("h2, h3, h4, .title, .headline")
            if title_elem:
                title = self._clean_text(title_elem.get_text())
            elif link_elem:
                title = self._clean_text(link_elem.get_text())
            
            # Avoid duplicates
            if not any(l.url == url for l in links):
                links.append(ArticleLink(url=url, title=title))
        
        console.print(f"[green]Extracted {len(links)} article links[/green]")
        return links
    
    def parse_article(self, html: str, url: str, selectors: ArticleSelectors) -> ParsedArticle:
        """
        Parse an article page and extract structured content.
        
        Args:
            html: HTML content of the article page.
            url: URL of the article.
            selectors: CSS selectors for content elements.
            
        Returns:
            ParsedArticle with extracted content.
        """
        soup = BeautifulSoup(html, "lxml")
        
        # Extract title
        title = self._extract_text(soup, selectors.title) or "Untitled"
        
        # Extract body
        body_elem = self._select_first(soup, selectors.body)
        body_html = ""
        body_text = ""
        
        if body_elem:
            # Clean up the body
            body_html = self._clean_body_html(body_elem)
            body_text = self._clean_text(body_elem.get_text())
        
        # Extract author and date
        # Handle byline format like "By Author Name / Date"
        author = None
        date_str = None
        date_parsed = None
        
        if selectors.author:
            byline = self._extract_text(soup, selectors.author)
            if byline:
                # Try to parse "By Author / Date" format
                if "/" in byline:
                    parts = byline.split("/")
                    author_part = parts[0].strip()
                    date_part = parts[-1].strip()
                    
                    # Remove "By " prefix if present
                    if author_part.lower().startswith("by "):
                        author_part = author_part[3:].strip()
                    
                    author = author_part
                    date_str = date_part
                    date_parsed = self._parse_date(date_part)
                else:
                    # No separator, try to extract author only
                    author = byline
                    if author.lower().startswith("by "):
                        author = author[3:].strip()
        
        # If date not found in byline, try dedicated date selector
        if not date_str and selectors.date and selectors.date != selectors.author:
            date_str = self._extract_text(soup, selectors.date)
            if date_str:
                date_parsed = self._parse_date(date_str)
        
        # Extract tags
        tags = []
        if selectors.tags:
            tag_elems = soup.select(selectors.tags)
            tags = [self._clean_text(t.get_text()) for t in tag_elems if t.get_text(strip=True)]
        
        # Extract images - search the whole page, not just body
        images = []
        if selectors.images:
            # Search in the whole document for images matching the selector
            img_elems = soup.select(selectors.images)
            for img in img_elems:
                src = img.get("src") or img.get("data-src")
                if src:
                    # Skip tiny images (likely icons) and logos
                    if "logo" in src.lower() or "icon" in src.lower():
                        continue
                    images.append({
                        "src": urljoin(self.base_url, src),
                        "alt": img.get("alt", ""),
                        "local_path": None  # Will be set by image handler
                    })
        
        return ParsedArticle(
            url=url,
            title=title,
            body=body_html,
            body_text=body_text,
            author=author,
            date=date_str,
            date_parsed=date_parsed,
            tags=tags,
            images=images
        )
    
    def _select_first(self, soup: BeautifulSoup, selector: str) -> Optional[Tag]:
        """Select the first matching element from comma-separated selectors."""
        for sel in selector.split(","):
            sel = sel.strip()
            elem = soup.select_one(sel)
            if elem:
                return elem
        return None
    
    def _extract_text(self, soup: BeautifulSoup, selector: str) -> Optional[str]:
        """Extract text from the first matching selector."""
        elem = self._select_first(soup, selector)
        if elem:
            return self._clean_text(elem.get_text())
        return None
    
    def _clean_text(self, text: str) -> str:
        """Clean and normalize text content."""
        if not text:
            return ""
        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    
    def _clean_body_html(self, elem: Tag) -> str:
        """Clean body HTML, removing scripts and unwanted elements."""
        # Create a copy to avoid modifying original
        elem_copy = BeautifulSoup(str(elem), "lxml").body
        if not elem_copy:
            return str(elem)
        
        # Remove unwanted elements
        for unwanted in elem_copy.select("script, style, nav, footer, .advertisement, .ad, .social-share"):
            unwanted.decompose()
        
        return str(elem_copy)
    
    def _parse_date(self, date_str: str) -> Optional[datetime]:
        """Attempt to parse various date formats."""
        date_formats = [
            "%Y-%m-%d",
            "%B %d, %Y",
            "%b %d, %Y",
            "%m/%d/%Y",
            "%d/%m/%Y",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%SZ",
        ]
        
        # Clean the date string
        date_str = self._clean_text(date_str)
        
        for fmt in date_formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        
        return None


def parse_listing_page(html: str, base_url: str, page_config: PageConfig) -> list[ArticleLink]:
    """
    Convenience function to parse a listing page.
    """
    parser = ContentParser(base_url)
    return parser.extract_article_links(html, page_config)


def parse_article_page(html: str, url: str, base_url: str, selectors: ArticleSelectors) -> ParsedArticle:
    """
    Convenience function to parse an article page.
    """
    parser = ContentParser(base_url)
    return parser.parse_article(html, url, selectors)
