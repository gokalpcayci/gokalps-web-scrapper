#!/usr/bin/env python3
"""
Scrape team/people profile pages from a website.
Extracts name, title, bio, and headshot for each person.
"""

import argparse
import asyncio
import json
import re
from pathlib import Path
from urllib.parse import urljoin

import httpx
from playwright.async_api import async_playwright
from rich.console import Console
from rich.progress import Progress

console = Console()


async def scrape_team_profiles(
    team_page_url: str,
    output_dir: str,
    wait_time: int = 3
):
    """
    Scrape all team member profiles from a team listing page.
    
    Args:
        team_page_url: URL of the team listing page.
        output_dir: Directory to save profile data.
        wait_time: Seconds to wait for dynamic content.
    """
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    images_path = output_path / "images"
    images_path.mkdir(exist_ok=True)
    
    console.print(f"[blue]Step 1: Finding team member links...[/blue]")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )
        
        # Get team member links from the listing page
        await page.goto(team_page_url, wait_until="networkidle", timeout=30000)
        await page.wait_for_timeout(wait_time * 1000)
        
        # Extract links to individual profile pages
        profile_links = await page.evaluate("""
            () => {
                const links = [];
                const seen = new Set();
                
                // Find all links that look like profile pages
                document.querySelectorAll('a[href]').forEach(a => {
                    const href = a.href;
                    const text = a.textContent.trim();
                    
                    // Skip navigation, footer links, etc.
                    if (href.includes('contact') || href.includes('careers') ||
                        href.includes('partner') || href.includes('solutions') ||
                        href.includes('insights') || href.includes('news') ||
                        href.includes('legal') || href.includes('privacy') ||
                        href.includes('linkedin') || href.includes('mailto') ||
                        href.includes('tel:') || href.includes('#') ||
                        href.includes('find-an-advisor') || href.includes('about-us.html') ||
                        href.includes('meet-the-team.html')) {
                        return;
                    }
                    
                    // Look for person name links (usually have names or are near headings)
                    const parent = a.closest('div, section, article');
                    const hasHeadshot = parent?.querySelector('img') !== null;
                    const nearHeading = parent?.querySelector('h2, h3, h4') !== null;
                    
                    // Check if this looks like a profile link
                    if ((hasHeadshot || nearHeading) && !seen.has(href)) {
                        // Check if URL pattern looks like a person page
                        const urlPath = new URL(href).pathname;
                        if (urlPath.match(/\/[a-z]+-[a-z]+/) || 
                            urlPath.includes('team') ||
                            text.split(' ').length >= 2) {
                            seen.add(href);
                            links.push({
                                url: href,
                                name: text
                            });
                        }
                    }
                });
                
                return links;
            }
        """)
        
        console.print(f"[green]Found {len(profile_links)} potential profile links[/green]")
        
        # Filter to likely profile pages
        valid_profiles = []
        base_domain = team_page_url.split('/')[2]
        
        for link in profile_links:
            url = link['url']
            # Must be on same domain and look like a person page
            if base_domain in url and '.html' in url:
                # Skip known non-profile pages
                if any(skip in url.lower() for skip in ['index', 'about', 'contact', 'career', 'solution', 'insight', 'resource']):
                    continue
                valid_profiles.append(link)
        
        console.print(f"[green]Filtered to {len(valid_profiles)} profile pages[/green]")
        
        if not valid_profiles:
            console.print("[yellow]No profile pages found. Try specifying URLs manually.[/yellow]")
            await browser.close()
            return
        
        # Scrape each profile page
        console.print(f"\n[blue]Step 2: Scraping {len(valid_profiles)} profiles...[/blue]")
        
        profiles = []
        
        with Progress() as progress:
            task = progress.add_task("[cyan]Scraping profiles...", total=len(valid_profiles))
            
            for link in valid_profiles:
                try:
                    profile = await scrape_single_profile(page, link['url'], wait_time)
                    if profile:
                        profiles.append(profile)
                        console.print(f"[dim]Scraped: {profile['name']}[/dim]")
                except Exception as e:
                    console.print(f"[yellow]Error scraping {link['url']}: {e}[/yellow]")
                
                progress.update(task, advance=1)
                await asyncio.sleep(1)  # Rate limiting
        
        await browser.close()
    
    console.print(f"\n[blue]Step 3: Downloading headshots and saving data...[/blue]")
    
    # Download images and save profiles
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        for profile in profiles:
            # Download headshot
            if profile.get('image_url'):
                try:
                    response = await client.get(profile['image_url'])
                    response.raise_for_status()
                    
                    ext = get_extension(profile['image_url'], response.headers.get('content-type', ''))
                    filename = slugify(profile['name']) + ext
                    image_path = images_path / filename
                    
                    with open(image_path, 'wb') as f:
                        f.write(response.content)
                    
                    profile['local_image'] = f"./images/{filename}"
                    console.print(f"[dim]Downloaded: {filename}[/dim]")
                except Exception as e:
                    console.print(f"[yellow]Failed to download image for {profile['name']}: {e}[/yellow]")
            
            # Save as Markdown
            md_filename = slugify(profile['name']) + '.md'
            md_path = output_path / md_filename
            
            with open(md_path, 'w', encoding='utf-8') as f:
                f.write("---\n")
                f.write(f"name: \"{profile['name']}\"\n")
                f.write(f"title: \"{profile.get('title', '')}\"\n")
                f.write(f"url: \"{profile['url']}\"\n")
                if profile.get('local_image'):
                    f.write(f"image: \"{profile['local_image']}\"\n")
                f.write("---\n\n")
                f.write(f"# {profile['name']}\n\n")
                f.write(f"**{profile.get('title', '')}**\n\n")
                if profile.get('local_image'):
                    f.write(f"![{profile['name']}]({profile['local_image']})\n\n")
                f.write(profile.get('bio', ''))
            
            await asyncio.sleep(0.2)
    
    # Save JSON summary
    json_path = output_path / "profiles.json"
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(profiles, f, indent=2)
    
    console.print(f"\n[green]Successfully scraped {len(profiles)} profiles![/green]")
    console.print(f"[dim]Output directory: {output_path}[/dim]")
    console.print(f"[dim]JSON summary: {json_path}[/dim]")


async def scrape_single_profile(page, url: str, wait_time: int) -> dict:
    """Scrape a single profile page."""
    await page.goto(url, wait_until="networkidle", timeout=30000)
    await page.wait_for_timeout(wait_time * 1000)
    
    profile = await page.evaluate("""
        () => {
            // Get name from h1
            const h1 = document.querySelector('h1');
            const name = h1?.textContent?.trim() || '';
            
            // Get title from h2 or subtitle
            const h2 = document.querySelector('h2');
            let title = h2?.textContent?.trim() || '';
            
            // Get headshot image
            let imageUrl = '';
            const images = document.querySelectorAll('img');
            for (const img of images) {
                const src = img.src || '';
                const alt = (img.alt || '').toLowerCase();
                // Look for headshot - usually has person's name or "headshot" in alt/src
                if ((alt.includes('headshot') || alt.includes(name.toLowerCase().split(' ')[0]) ||
                    src.includes('headshot')) && !src.includes('logo')) {
                    imageUrl = src;
                    break;
                }
            }
            
            // If no headshot found, get the largest non-logo image
            if (!imageUrl) {
                let maxSize = 0;
                for (const img of images) {
                    const src = img.src || '';
                    if (src.includes('logo') || src.includes('icon')) continue;
                    const size = (img.naturalWidth || 0) * (img.naturalHeight || 0);
                    if (size > maxSize) {
                        maxSize = size;
                        imageUrl = src;
                    }
                }
            }
            
            // Get bio - paragraphs after the heading/image
            let bio = '';
            const paragraphs = document.querySelectorAll('p');
            for (const p of paragraphs) {
                const text = p.textContent?.trim() || '';
                // Skip short paragraphs, navigation text, footer text
                if (text.length > 100 && 
                    !text.includes('©') && 
                    !text.includes('Securities offered') &&
                    !text.includes('Contact Us') &&
                    !text.includes('cookie')) {
                    bio += text + '\\n\\n';
                }
            }
            
            return {
                name,
                title,
                image_url: imageUrl,
                bio: bio.trim()
            };
        }
    """)
    
    profile['url'] = url
    return profile


def get_extension(url: str, content_type: str) -> str:
    """Get file extension from URL or content type."""
    from urllib.parse import urlparse
    path = urlparse(url).path.lower()
    for ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg']:
        if path.endswith(ext):
            return ext
    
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
    return slug.strip('-') or 'profile'


def main():
    parser = argparse.ArgumentParser(
        description="Scrape team member profiles from a website"
    )
    parser.add_argument(
        "url",
        help="URL of the team listing page (e.g., meet-the-team.html)"
    )
    parser.add_argument(
        "-o", "--output",
        default="./scraped_profiles",
        help="Output directory (default: ./scraped_profiles)"
    )
    parser.add_argument(
        "-w", "--wait",
        type=int,
        default=3,
        help="Seconds to wait for dynamic content (default: 3)"
    )
    
    args = parser.parse_args()
    
    asyncio.run(scrape_team_profiles(args.url, args.output, args.wait))


if __name__ == "__main__":
    main()
