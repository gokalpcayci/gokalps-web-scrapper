#!/usr/bin/env python3
"""
Simple script to scrape all images from a single webpage.
Handles lazy-loaded images and CSS background images.
"""

import argparse
import asyncio
import re
from pathlib import Path
from urllib.parse import urlparse, urljoin

import httpx
from playwright.async_api import async_playwright
from rich.console import Console
from rich.progress import Progress

console = Console()


async def scrape_images_from_url(url: str, output_dir: str, wait_time: int = 3):
    """
    Scrape all images from a single URL.
    
    Args:
        url: The webpage URL to scrape images from.
        output_dir: Directory to save images.
        wait_time: Seconds to wait for dynamic content.
    """
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    console.print(f"[blue]Navigating to:[/blue] {url}")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )
        
        await page.goto(url, wait_until="networkidle", timeout=30000)
        
        # Scroll down the page to trigger lazy loading
        console.print("[dim]Scrolling page to load lazy images...[/dim]")
        await page.evaluate("""
            async () => {
                await new Promise((resolve) => {
                    let totalHeight = 0;
                    const distance = 300;
                    const timer = setInterval(() => {
                        const scrollHeight = document.body.scrollHeight;
                        window.scrollBy(0, distance);
                        totalHeight += distance;
                        if (totalHeight >= scrollHeight) {
                            clearInterval(timer);
                            resolve();
                        }
                    }, 100);
                });
            }
        """)
        
        # Wait for lazy-loaded content
        await page.wait_for_timeout(wait_time * 1000)
        
        # Scroll back to top
        await page.evaluate("window.scrollTo(0, 0)")
        await page.wait_for_timeout(1000)
        
        # Get all image URLs from the page (including lazy-loaded and background images)
        images = await page.evaluate("""
            () => {
                const results = [];
                const seen = new Set();
                
                // Get regular <img> elements
                document.querySelectorAll('img').forEach(img => {
                    const src = img.src || img.dataset.src || img.dataset.lazySrc || 
                               img.getAttribute('data-original') || img.getAttribute('data-lazy');
                    if (src && !seen.has(src)) {
                        seen.add(src);
                        results.push({
                            src: src,
                            alt: img.alt || '',
                            type: 'img',
                            width: img.naturalWidth || img.width || 0
                        });
                    }
                });
                
                // Get CSS background images
                document.querySelectorAll('*').forEach(el => {
                    const style = window.getComputedStyle(el);
                    const bgImage = style.backgroundImage;
                    if (bgImage && bgImage !== 'none') {
                        const matches = bgImage.match(/url\(["']?([^"')]+)["']?\)/g);
                        if (matches) {
                            matches.forEach(match => {
                                const urlMatch = match.match(/url\(["']?([^"')]+)["']?\)/);
                                if (urlMatch && urlMatch[1]) {
                                    let src = urlMatch[1];
                                    // Skip data URIs and gradients
                                    if (!src.startsWith('data:') && !seen.has(src)) {
                                        seen.add(src);
                                        results.push({
                                            src: src,
                                            alt: el.getAttribute('aria-label') || el.title || '',
                                            type: 'background',
                                            width: el.offsetWidth || 0
                                        });
                                    }
                                }
                            });
                        }
                    }
                });
                
                // Get <picture> and <source> elements
                document.querySelectorAll('source').forEach(source => {
                    const srcset = source.srcset;
                    if (srcset) {
                        // Get the largest image from srcset
                        const urls = srcset.split(',').map(s => s.trim().split(' ')[0]);
                        urls.forEach(src => {
                            if (src && !seen.has(src)) {
                                seen.add(src);
                                results.push({
                                    src: src,
                                    alt: '',
                                    type: 'source',
                                    width: 0
                                });
                            }
                        });
                    }
                });
                
                return results;
            }
        """)
        
        await browser.close()
    
    console.print(f"[green]Found {len(images)} total images[/green]")
    
    # Filter images
    filtered_images = []
    for img in images:
        src = img['src'].lower()
        # Skip logos, icons, and tiny images (but keep background images which might not have width)
        if 'logo' in src or 'icon' in src or 'favicon' in src:
            continue
        if img['type'] == 'img' and img['width'] > 0 and img['width'] < 50:
            continue
        filtered_images.append(img)
    
    console.print(f"[green]After filtering: {len(filtered_images)} images to download[/green]")
    
    # Show what we found
    for img in filtered_images:
        console.print(f"[dim]  - {img['type']}: {img['src'][:80]}...[/dim]")
    
    # Download images
    downloaded = []
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        with Progress() as progress:
            task = progress.add_task("[cyan]Downloading images...", total=len(filtered_images))
            
            for i, img in enumerate(filtered_images, 1):
                try:
                    response = await client.get(img['src'])
                    response.raise_for_status()
                    
                    # Determine filename
                    ext = get_extension(img['src'], response.headers.get('content-type', ''))
                    
                    # Create filename from alt text or index
                    if img['alt']:
                        filename = slugify(img['alt'])[:50] + ext
                    else:
                        filename = f"image-{i}{ext}"
                    
                    filepath = output_path / filename
                    
                    # Handle duplicates
                    counter = 1
                    while filepath.exists():
                        name = filepath.stem.rstrip('-0123456789')
                        filepath = output_path / f"{name}-{counter}{ext}"
                        counter += 1
                    
                    with open(filepath, 'wb') as f:
                        f.write(response.content)
                    
                    downloaded.append({
                        'url': img['src'],
                        'alt': img['alt'],
                        'type': img['type'],
                        'saved_as': str(filepath)
                    })
                    
                    console.print(f"[dim]Downloaded: {filepath.name}[/dim]")
                    
                except Exception as e:
                    console.print(f"[yellow]Failed to download {img['src'][:60]}...: {e}[/yellow]")
                
                progress.update(task, advance=1)
                await asyncio.sleep(0.2)  # Be polite
    
    # Write manifest
    manifest_path = output_path / "manifest.txt"
    with open(manifest_path, 'w') as f:
        f.write(f"Images scraped from: {url}\n\n")
        for img in downloaded:
            f.write(f"File: {img['saved_as']}\n")
            f.write(f"  URL: {img['url']}\n")
            f.write(f"  Alt: {img['alt']}\n")
            f.write(f"  Type: {img['type']}\n\n")
    
    console.print(f"\n[green]Downloaded {len(downloaded)} images to {output_path}[/green]")
    console.print(f"[dim]Manifest saved to {manifest_path}[/dim]")
    
    return downloaded


def get_extension(url: str, content_type: str) -> str:
    """Get file extension from URL or content type."""
    # Try URL first
    path = urlparse(url).path.lower()
    for ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.bmp']:
        if path.endswith(ext):
            return ext
    
    # Try content type
    ct_map = {
        'image/jpeg': '.jpg',
        'image/png': '.png',
        'image/gif': '.gif',
        'image/webp': '.webp',
        'image/svg+xml': '.svg',
    }
    for ct, ext in ct_map.items():
        if ct in content_type.lower():
            return ext
    
    return '.jpg'


def slugify(text: str) -> str:
    """Convert text to a filename-safe slug."""
    slug = text.lower()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[\s_]+', '-', slug)
    return slug.strip('-') or 'image'


def main():
    parser = argparse.ArgumentParser(
        description="Download all images from a webpage"
    )
    parser.add_argument(
        "url",
        help="URL of the webpage to scrape images from"
    )
    parser.add_argument(
        "-o", "--output",
        default="./scraped_images",
        help="Output directory (default: ./scraped_images)"
    )
    parser.add_argument(
        "-w", "--wait",
        type=int,
        default=5,
        help="Seconds to wait for dynamic content (default: 5)"
    )
    
    args = parser.parse_args()
    
    asyncio.run(scrape_images_from_url(args.url, args.output, args.wait))


if __name__ == "__main__":
    main()
