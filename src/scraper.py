"""
Playwright-based web scraper for dynamic content.
"""

import asyncio
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin

from playwright.async_api import async_playwright, Browser, Page, Playwright
from rich.console import Console

from .config_loader import SiteConfig, PageConfig

console = Console()


@dataclass
class ScrapedPage:
    """Represents a scraped page with its HTML content."""
    url: str
    html: str
    page_number: int


class PlaywrightScraper:
    """
    Scraper using Playwright for JavaScript-rendered pages.
    """
    
    def __init__(self, config: SiteConfig):
        self.config = config
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
    
    async def __aenter__(self):
        """Start browser session."""
        await self.start()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Close browser session."""
        await self.close()
    
    async def start(self):
        """Initialize Playwright and launch browser."""
        self._playwright = await async_playwright().start()
        
        launch_options = {
            "headless": True,
        }
        
        self._browser = await self._playwright.chromium.launch(**launch_options)
        console.print("[green]Browser started[/green]")
    
    async def close(self):
        """Close browser and cleanup."""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        console.print("[yellow]Browser closed[/yellow]")
    
    async def _create_page(self) -> Page:
        """Create a new browser page with configured settings."""
        context = await self._browser.new_context(
            user_agent=self.config.user_agent or (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080}
        )
        return await context.new_page()
    
    async def scrape_list_page(self, page_config: PageConfig, page_num: int = 1) -> ScrapedPage:
        """
        Scrape a listing page (e.g., news index with multiple articles).
        
        Args:
            page_config: Configuration for the page type.
            page_num: Page number for pagination.
            
        Returns:
            ScrapedPage with the HTML content.
        """
        page = await self._create_page()
        
        try:
            # Build the URL
            url = urljoin(self.config.base_url, page_config.url)
            if page_num > 1:
                # Append page parameter - adjust based on site's pagination scheme
                separator = "&" if "?" in url else "?"
                url = f"{url}{separator}page={page_num}"
            
            console.print(f"[blue]Navigating to:[/blue] {url}")
            
            # Navigate and wait for content
            await page.goto(url, wait_until="networkidle", timeout=30000)
            
            # Wait for dynamic content if specified
            if page_config.wait_for:
                try:
                    await page.wait_for_selector(
                        page_config.wait_for, 
                        timeout=15000,
                        state="visible"
                    )
                except Exception:
                    console.print(f"[yellow]Warning: wait_for selector not found, continuing...[/yellow]")
            
            # Additional wait for any lazy-loaded content (important for JS-heavy sites)
            await page.wait_for_timeout(3000)
            
            html = await page.content()
            
            return ScrapedPage(url=url, html=html, page_number=page_num)
            
        finally:
            await page.context.close()
    
    async def scrape_article_page(self, article_url: str, page_config: PageConfig) -> ScrapedPage:
        """
        Scrape an individual article page.
        
        Args:
            article_url: Full URL of the article.
            page_config: Configuration for content selectors.
            
        Returns:
            ScrapedPage with the HTML content.
        """
        page = await self._create_page()
        
        try:
            # Ensure absolute URL
            if not article_url.startswith("http"):
                article_url = urljoin(self.config.base_url, article_url)
            
            console.print(f"[blue]Scraping article:[/blue] {article_url}")
            
            await page.goto(article_url, wait_until="networkidle", timeout=30000)
            
            # Wait for article content
            try:
                await page.wait_for_selector(
                    page_config.article.body,
                    timeout=10000,
                    state="visible"
                )
            except Exception:
                console.print(f"[yellow]Warning: article body selector not found[/yellow]")
            
            await page.wait_for_timeout(500)
            
            html = await page.content()
            
            return ScrapedPage(url=article_url, html=html, page_number=0)
            
        finally:
            await page.context.close()
    
    async def scrape_all_pages(
        self, 
        page_config: PageConfig,
        max_pages: Optional[int] = None
    ) -> list[ScrapedPage]:
        """
        Scrape all listing pages with pagination.
        
        Args:
            page_config: Configuration for the page type.
            max_pages: Maximum number of pages to scrape (overrides config).
            
        Returns:
            List of ScrapedPage objects.
        """
        pages = []
        max_pages = max_pages or page_config.pagination.max_pages
        
        for page_num in range(1, max_pages + 1):
            # Rate limiting
            if page_num > 1:
                delay = self.config.rate_limit.delay_seconds
                console.print(f"[dim]Waiting {delay}s before next request...[/dim]")
                await asyncio.sleep(delay)
            
            scraped = await self.scrape_list_page(page_config, page_num)
            pages.append(scraped)
            
            # Check if there's more content (basic check)
            if not self._has_more_pages(scraped, page_config):
                console.print(f"[green]Reached last page at page {page_num}[/green]")
                break
        
        return pages
    
    def _has_more_pages(self, scraped: ScrapedPage, page_config: PageConfig) -> bool:
        """
        Check if there are more pages to scrape.
        
        This is a basic check - can be enhanced based on site structure.
        """
        from bs4 import BeautifulSoup
        
        soup = BeautifulSoup(scraped.html, "lxml")
        
        # Check for next page link/button
        if page_config.pagination.next_selector:
            next_elem = soup.select_one(page_config.pagination.next_selector)
            if next_elem:
                # Check if it has href or is a clickable element
                if next_elem.get("href") or next_elem.get("aria-label"):
                    return True
        
        # Check for pagination links/elements
        if page_config.pagination.selector:
            pagination_elems = soup.select(page_config.pagination.selector)
            current_page = scraped.page_number
            
            for elem in pagination_elems:
                text = elem.get_text(strip=True)
                # Also check aria-label for page number
                aria_label = elem.get("aria-label", "")
                
                # Check if there's a link to a higher page number
                try:
                    link_page = int(text)
                    if link_page > current_page:
                        return True
                except ValueError:
                    # Try to extract page number from aria-label like "Go to page 2"
                    import re
                    match = re.search(r'page\s*(\d+)', aria_label, re.IGNORECASE)
                    if match:
                        link_page = int(match.group(1))
                        if link_page > current_page:
                            return True
        
        # Check if list selector found any items (if empty, no more pages)
        items = soup.select(page_config.list_selector)
        if not items:
            return False
        
        return False  # Conservative: assume no more pages unless proven otherwise


async def run_scraper(config: SiteConfig, page_name: str, max_pages: Optional[int] = None) -> list[ScrapedPage]:
    """
    Convenience function to run the scraper.
    
    Args:
        config: Site configuration.
        page_name: Name of the page type to scrape.
        max_pages: Maximum pages to scrape.
        
    Returns:
        List of scraped pages.
    """
    page_config = config.get_page_config(page_name)
    
    async with PlaywrightScraper(config) as scraper:
        return await scraper.scrape_all_pages(page_config, max_pages)
