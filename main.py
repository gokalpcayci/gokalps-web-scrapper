#!/usr/bin/env python3
"""
Gokalp's Web Scraper - CLI Entry Point

A configurable web scraper for extracting blog content from dynamic websites.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from src.config_loader import load_config, SiteConfig
from src.scraper import PlaywrightScraper
from src.parser import ContentParser, ParsedArticle
from src.image_handler import download_images_for_articles
from src.markdown_writer import MarkdownWriter

console = Console()


async def scrape_page_type(
    config: SiteConfig,
    page_name: str,
    output_dir: Path,
    max_pages: int | None = None,
    start_page: int = 1,
    download_images: bool = True
) -> list[Path]:
    """
    Scrape all articles for a specific page type.
    
    Args:
        config: Site configuration.
        page_name: Name of the page type (e.g., 'news').
        output_dir: Base output directory.
        max_pages: Maximum listing pages to scrape.
        start_page: Page number to start from.
        download_images: Whether to download images.
        
    Returns:
        List of paths to created Markdown files.
    """
    page_config = config.get_page_config(page_name)
    page_output_dir = output_dir / page_name
    page_output_dir.mkdir(parents=True, exist_ok=True)
    
    parser = ContentParser(config.base_url)
    articles: list[ParsedArticle] = []
    
    console.print(Panel(f"[bold cyan]Scraping: {page_name}[/bold cyan]"))
    
    async with PlaywrightScraper(config) as scraper:
        # Step 1: Scrape listing pages to find article links
        console.print("\n[bold]Step 1:[/bold] Discovering articles...")
        
        all_article_links = []
        page_num = start_page
        # Calculate end page based on start_page and max_pages
        end_page = (start_page + max_pages - 1) if max_pages else page_config.pagination.max_pages
        
        while page_num <= end_page:
            scraped_page = await scraper.scrape_list_page(page_config, page_num)
            
            # Extract article links from this page
            links = parser.extract_article_links(scraped_page.html, page_config)
            
            if not links:
                console.print(f"[yellow]No articles found on page {page_num}, stopping.[/yellow]")
                break
            
            all_article_links.extend(links)
            console.print(f"[dim]Page {page_num}: Found {len(links)} articles[/dim]")
            
            # Check for more pages
            if not scraper._has_more_pages(scraped_page, page_config):
                break
            
            page_num += 1
            
            # Rate limit between pages
            if page_num <= end_page:
                await asyncio.sleep(config.rate_limit.delay_seconds)
        
        console.print(f"\n[green]Total articles discovered: {len(all_article_links)}[/green]")
        
        # Remove duplicates
        seen_urls = set()
        unique_links = []
        for link in all_article_links:
            if link.url not in seen_urls:
                seen_urls.add(link.url)
                unique_links.append(link)
        
        if len(unique_links) < len(all_article_links):
            console.print(f"[dim]Removed {len(all_article_links) - len(unique_links)} duplicates[/dim]")
        
        # Step 2: Scrape each article
        console.print(f"\n[bold]Step 2:[/bold] Scraping {len(unique_links)} articles...")
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:
            task = progress.add_task("Scraping articles...", total=len(unique_links))
            
            for i, link in enumerate(unique_links, 1):
                progress.update(task, description=f"Article {i}/{len(unique_links)}: {link.title or link.url[:50]}...")
                
                try:
                    scraped_article = await scraper.scrape_article_page(link.url, page_config)
                    parsed = parser.parse_article(
                        scraped_article.html,
                        scraped_article.url,
                        page_config.article
                    )
                    articles.append(parsed)
                except Exception as e:
                    console.print(f"[red]Error scraping {link.url}: {e}[/red]")
                
                progress.update(task, advance=1)
                
                # Rate limit between articles
                await asyncio.sleep(config.rate_limit.delay_seconds)
    
    console.print(f"\n[green]Successfully scraped {len(articles)} articles[/green]")
    
    # Step 3: Download images (if enabled)
    if download_images and articles:
        console.print(f"\n[bold]Step 3:[/bold] Downloading images...")
        articles = await download_images_for_articles(
            articles,
            page_output_dir,
            delay_between=0.5
        )
    
    # Step 4: Write Markdown files
    console.print(f"\n[bold]Step 4:[/bold] Writing Markdown files...")
    
    writer = MarkdownWriter(page_output_dir)
    written_files = []
    
    for article in articles:
        try:
            path = writer.write_article(article)
            written_files.append(path)
        except Exception as e:
            console.print(f"[red]Error writing {article.title}: {e}[/red]")
    
    return written_files


async def main_async(args: argparse.Namespace) -> int:
    """Async main function."""
    
    # Load configuration
    try:
        config = load_config(args.config)
        console.print(f"[green]Loaded config:[/green] {config.name}")
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1
    except Exception as e:
        console.print(f"[red]Error loading config:[/red] {e}")
        return 1
    
    # Set up output directory
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Parse page types to scrape
    page_types = [p.strip() for p in args.page.split(",")]
    
    # Validate page types
    for page_type in page_types:
        if page_type not in config.pages:
            available = ", ".join(config.pages.keys())
            console.print(f"[red]Unknown page type:[/red] {page_type}")
            console.print(f"[dim]Available: {available}[/dim]")
            return 1
    
    # Scrape each page type
    all_files = []
    
    for page_type in page_types:
        try:
            files = await scrape_page_type(
                config,
                page_type,
                output_dir,
                max_pages=args.max_pages,
                start_page=args.start_page,
                download_images=not args.no_images
            )
            all_files.extend(files)
        except Exception as e:
            console.print(f"[red]Error scraping {page_type}:[/red] {e}")
            if args.verbose:
                import traceback
                traceback.print_exc()
    
    # Summary
    console.print("\n" + "=" * 50)
    console.print(Panel(
        f"[bold green]Scraping Complete![/bold green]\n\n"
        f"Files created: {len(all_files)}\n"
        f"Output directory: {output_dir.absolute()}",
        title="Summary"
    ))
    
    return 0


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Gokalp's Web Scraper - Extract blog content from websites",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --config configs/hightower.yaml --page news
  %(prog)s --config configs/hightower.yaml --page news,insights --output ./scraped
  %(prog)s --config configs/hightower.yaml --page news --max-pages 5
  %(prog)s --config configs/hightower.yaml --page news --start-page 2 --max-pages 1
        """
    )
    
    parser.add_argument(
        "-c", "--config",
        required=True,
        help="Path to the YAML configuration file"
    )
    
    parser.add_argument(
        "-p", "--page",
        required=True,
        help="Page type(s) to scrape (comma-separated, e.g., 'news' or 'news,insights')"
    )
    
    parser.add_argument(
        "-o", "--output",
        default="./output",
        help="Output directory (default: ./output)"
    )
    
    parser.add_argument(
        "-m", "--max-pages",
        type=int,
        default=None,
        help="Maximum number of listing pages to scrape (overrides config)"
    )
    
    parser.add_argument(
        "-s", "--start-page",
        type=int,
        default=1,
        help="Page number to start from (default: 1)"
    )
    
    parser.add_argument(
        "--no-images",
        action="store_true",
        help="Skip downloading images"
    )
    
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose output"
    )
    
    args = parser.parse_args()
    
    # Run async main
    try:
        exit_code = asyncio.run(main_async(args))
        sys.exit(exit_code)
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted by user[/yellow]")
        sys.exit(130)


if __name__ == "__main__":
    main()
