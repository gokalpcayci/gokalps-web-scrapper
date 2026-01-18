#!/usr/bin/env python3
"""
Scrape content from a single webpage and save as structured Markdown.
"""

import argparse
import asyncio
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright
from rich.console import Console

console = Console()


async def scrape_page(url: str, output_path: str, wait_time: int = 3):
    """
    Scrape content from a single page.
    
    Args:
        url: URL of the page to scrape.
        output_path: Path to save the markdown file.
        wait_time: Seconds to wait for dynamic content.
    """
    console.print(f"[blue]Scraping:[/blue] {url}")
    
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
        await page.wait_for_timeout(wait_time * 1000)
        
        # Extract page content
        content = await page.evaluate("""
            () => {
                const result = {
                    title: '',
                    sections: [],
                    metadata: {}
                };
                
                // Get page title
                const h1 = document.querySelector('h1');
                result.title = h1?.textContent?.trim() || document.title;
                
                // Get meta description
                const metaDesc = document.querySelector('meta[name="description"]');
                if (metaDesc) {
                    result.metadata.description = metaDesc.content;
                }
                
                // Extract main content sections
                // Look for headings and their following content
                const mainContent = document.querySelector('main, article, .content, .main-content') || document.body;
                
                // Get all headings and content
                const elements = mainContent.querySelectorAll('h1, h2, h3, h4, h5, h6, p, ul, ol, blockquote');
                
                let currentSection = { heading: '', level: 0, content: [] };
                
                elements.forEach(el => {
                    const tag = el.tagName.toLowerCase();
                    const text = el.textContent?.trim() || '';
                    
                    // Skip empty, navigation, footer content
                    if (!text || text.length < 10) return;
                    if (text.includes('©') || text.includes('Securities offered')) return;
                    if (text.includes('cookie') || text.includes('Privacy')) return;
                    
                    if (tag.match(/^h[1-6]$/)) {
                        // Save previous section if it has content
                        if (currentSection.content.length > 0) {
                            result.sections.push({...currentSection});
                        }
                        // Start new section
                        currentSection = {
                            heading: text,
                            level: parseInt(tag[1]),
                            content: []
                        };
                    } else if (tag === 'p') {
                        if (text.length > 20) {  // Skip short paragraphs
                            currentSection.content.push({
                                type: 'paragraph',
                                text: text
                            });
                        }
                    } else if (tag === 'ul' || tag === 'ol') {
                        const items = Array.from(el.querySelectorAll('li'))
                            .map(li => li.textContent?.trim())
                            .filter(t => t && t.length > 5);
                        if (items.length > 0) {
                            currentSection.content.push({
                                type: tag === 'ul' ? 'unordered_list' : 'ordered_list',
                                items: items
                            });
                        }
                    } else if (tag === 'blockquote') {
                        currentSection.content.push({
                            type: 'quote',
                            text: text
                        });
                    }
                });
                
                // Don't forget the last section
                if (currentSection.content.length > 0) {
                    result.sections.push(currentSection);
                }
                
                return result;
            }
        """)
        
        await browser.close()
    
    # Convert to Markdown
    md_lines = []
    md_lines.append("---")
    md_lines.append(f'title: "{content["title"]}"')
    md_lines.append(f'url: "{url}"')
    if content.get("metadata", {}).get("description"):
        md_lines.append(f'description: "{content["metadata"]["description"]}"')
    md_lines.append("---")
    md_lines.append("")
    md_lines.append(f"# {content['title']}")
    md_lines.append("")
    
    for section in content["sections"]:
        if section["heading"]:
            prefix = "#" * section["level"]
            md_lines.append(f"{prefix} {section['heading']}")
            md_lines.append("")
        
        for item in section["content"]:
            if item["type"] == "paragraph":
                md_lines.append(item["text"])
                md_lines.append("")
            elif item["type"] == "unordered_list":
                for li in item["items"]:
                    md_lines.append(f"- {li}")
                md_lines.append("")
            elif item["type"] == "ordered_list":
                for i, li in enumerate(item["items"], 1):
                    md_lines.append(f"{i}. {li}")
                md_lines.append("")
            elif item["type"] == "quote":
                md_lines.append(f"> {item['text']}")
                md_lines.append("")
    
    # Write to file
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md_lines))
    
    console.print(f"[green]Saved to:[/green] {output_file}")
    console.print(f"[dim]Extracted {len(content['sections'])} sections[/dim]")
    
    return content


def main():
    parser = argparse.ArgumentParser(
        description="Scrape content from a single webpage"
    )
    parser.add_argument(
        "url",
        help="URL of the page to scrape"
    )
    parser.add_argument(
        "-o", "--output",
        help="Output file path (default: auto-generated from URL)"
    )
    parser.add_argument(
        "-w", "--wait",
        type=int,
        default=3,
        help="Seconds to wait for dynamic content (default: 3)"
    )
    
    args = parser.parse_args()
    
    # Auto-generate output path if not provided
    if not args.output:
        parsed = urlparse(args.url)
        filename = parsed.path.strip('/').replace('/', '-').replace('.html', '') or 'index'
        args.output = f"output/{filename}.md"
    
    asyncio.run(scrape_page(args.url, args.output, args.wait))


if __name__ == "__main__":
    main()
