"""
Image downloader and path rewriter for scraped content.
"""

import asyncio
import hashlib
import re
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse, urljoin

import httpx
from rich.console import Console
from rich.progress import Progress, TaskID

from .parser import ParsedArticle

console = Console()

# Supported image extensions
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp"}


class ImageHandler:
    """
    Downloads images and updates article references to local paths.
    """
    
    def __init__(
        self,
        output_dir: str | Path,
        images_subdir: str = "images",
        timeout: float = 30.0
    ):
        self.output_dir = Path(output_dir)
        self.images_dir = self.output_dir / images_subdir
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self._downloaded: dict[str, str] = {}  # URL -> local path cache
    
    async def download_article_images(
        self,
        article: ParsedArticle,
        article_slug: str
    ) -> ParsedArticle:
        """
        Download all images for an article and update paths.
        
        Args:
            article: ParsedArticle with image URLs.
            article_slug: Slug for the article (used in filenames).
            
        Returns:
            Updated ParsedArticle with local image paths.
        """
        if not article.images:
            return article
        
        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            }
        ) as client:
            tasks = []
            for i, img in enumerate(article.images):
                task = self._download_image(
                    client,
                    img["src"],
                    article_slug,
                    i + 1
                )
                tasks.append(task)
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Update image paths
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    console.print(f"[yellow]Failed to download image: {article.images[i]['src']}[/yellow]")
                    console.print(f"[dim]Error: {result}[/dim]")
                elif result:
                    article.images[i]["local_path"] = result
        
        return article
    
    async def _download_image(
        self,
        client: httpx.AsyncClient,
        url: str,
        article_slug: str,
        index: int
    ) -> Optional[str]:
        """
        Download a single image.
        
        Args:
            client: HTTP client.
            url: Image URL.
            article_slug: Article slug for filename.
            index: Image index in the article.
            
        Returns:
            Relative path to the downloaded image, or None on failure.
        """
        # Check cache
        if url in self._downloaded:
            return self._downloaded[url]
        
        try:
            # Get the image
            response = await client.get(url)
            response.raise_for_status()
            
            # Determine extension
            ext = self._get_extension(url, response.headers.get("content-type", ""))
            
            # Generate filename
            filename = f"{article_slug}-img-{index}{ext}"
            filepath = self.images_dir / filename
            
            # Write to file
            with open(filepath, "wb") as f:
                f.write(response.content)
            
            # Calculate relative path from output dir
            relative_path = f"./images/{filename}"
            
            # Cache the result
            self._downloaded[url] = relative_path
            
            console.print(f"[dim]Downloaded: {filename}[/dim]")
            return relative_path
            
        except httpx.HTTPError as e:
            raise Exception(f"HTTP error downloading {url}: {e}")
        except Exception as e:
            raise Exception(f"Error downloading {url}: {e}")
    
    def _get_extension(self, url: str, content_type: str) -> str:
        """
        Determine file extension from URL or content type.
        """
        # Try to get from URL
        parsed = urlparse(url)
        path = parsed.path.lower()
        
        for ext in SUPPORTED_EXTENSIONS:
            if path.endswith(ext):
                return ext
        
        # Try to get from content type
        content_type = content_type.lower()
        content_type_map = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/gif": ".gif",
            "image/webp": ".webp",
            "image/svg+xml": ".svg",
            "image/bmp": ".bmp",
        }
        
        for ct, ext in content_type_map.items():
            if ct in content_type:
                return ext
        
        # Default to jpg
        return ".jpg"
    
    def _generate_filename(self, url: str, article_slug: str, index: int) -> str:
        """Generate a unique filename for an image."""
        # Create hash of URL for uniqueness
        url_hash = hashlib.md5(url.encode()).hexdigest()[:8]
        ext = self._get_extension(url, "")
        return f"{article_slug}-{index}-{url_hash}{ext}"


async def download_images_for_articles(
    articles: list[ParsedArticle],
    output_dir: str | Path,
    delay_between: float = 0.5
) -> list[ParsedArticle]:
    """
    Download images for multiple articles.
    
    Args:
        articles: List of ParsedArticle objects.
        output_dir: Base output directory.
        delay_between: Delay between articles to be polite.
        
    Returns:
        Updated list of ParsedArticle objects.
    """
    handler = ImageHandler(output_dir)
    updated_articles = []
    
    with Progress() as progress:
        task = progress.add_task("[cyan]Downloading images...", total=len(articles))
        
        for article in articles:
            # Generate slug for this article
            slug = _slugify(article.title)
            
            # Download images
            updated = await handler.download_article_images(article, slug)
            updated_articles.append(updated)
            
            progress.update(task, advance=1)
            
            # Small delay between articles
            if delay_between > 0:
                await asyncio.sleep(delay_between)
    
    return updated_articles


def _slugify(text: str) -> str:
    """Convert text to a URL-friendly slug."""
    if not text:
        return "article"
    
    slug = text.lower()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[\s_]+', '-', slug)
    slug = slug.strip('-')
    
    if len(slug) > 50:
        slug = slug[:50].rsplit('-', 1)[0]
    
    return slug or "article"
