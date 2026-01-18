"""
Markdown file writer with YAML frontmatter support.
"""

import re
from pathlib import Path
from typing import Optional

import frontmatter
from bs4 import BeautifulSoup
from rich.console import Console

from .parser import ParsedArticle

console = Console()


class MarkdownWriter:
    """
    Converts parsed articles to Markdown files with frontmatter.
    """
    
    def __init__(self, output_dir: str | Path):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def write_article(self, article: ParsedArticle, filename: Optional[str] = None) -> Path:
        """
        Write a parsed article to a Markdown file.
        
        Args:
            article: ParsedArticle to write.
            filename: Optional custom filename (without extension).
            
        Returns:
            Path to the written file.
        """
        # Generate filename from title if not provided
        if not filename:
            filename = self._slugify(article.title)
        
        # Ensure .md extension
        if not filename.endswith(".md"):
            filename = f"{filename}.md"
        
        filepath = self.output_dir / filename
        
        # Build frontmatter metadata
        metadata = {
            "title": article.title,
            "url": article.url,
        }
        
        if article.author:
            metadata["author"] = article.author
        
        if article.date:
            metadata["date"] = article.date
        elif article.date_parsed:
            metadata["date"] = article.date_parsed.strftime("%Y-%m-%d")
        
        if article.tags:
            metadata["tags"] = article.tags
        
        if article.images:
            metadata["images"] = [img.get("local_path") or img.get("src") for img in article.images]
        
        # Convert HTML body to Markdown
        markdown_body = self._html_to_markdown(article.body, article.images)
        
        # Create frontmatter post
        post = frontmatter.Post(markdown_body, **metadata)
        
        # Write to file
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(frontmatter.dumps(post))
        
        console.print(f"[green]Written:[/green] {filepath}")
        return filepath
    
    def _html_to_markdown(self, html: str, images: list[dict]) -> str:
        """
        Convert HTML content to Markdown.
        
        Args:
            html: HTML content string.
            images: List of image dicts with src and local_path.
            
        Returns:
            Markdown formatted string.
        """
        if not html:
            return ""
        
        soup = BeautifulSoup(html, "lxml")
        
        # Build image URL mapping for local paths
        image_map = {}
        for img in images:
            if img.get("local_path"):
                image_map[img["src"]] = img["local_path"]
        
        # Process the HTML
        markdown_parts = []
        
        for elem in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "blockquote", "img", "a", "pre", "code"]):
            md = self._element_to_markdown(elem, image_map)
            if md:
                markdown_parts.append(md)
        
        # If no structured elements found, fall back to text extraction
        if not markdown_parts:
            body = soup.find("body") or soup
            text = body.get_text(separator="\n\n", strip=True)
            return text
        
        return "\n\n".join(markdown_parts)
    
    def _element_to_markdown(self, elem, image_map: dict) -> Optional[str]:
        """Convert a single HTML element to Markdown."""
        tag = elem.name
        
        # Skip nested elements that will be processed by parent
        if elem.find_parent(["ul", "ol", "blockquote"]) and tag not in ["ul", "ol", "blockquote"]:
            return None
        
        # Headings
        if tag in ["h1", "h2", "h3", "h4", "h5", "h6"]:
            level = int(tag[1])
            text = elem.get_text(strip=True)
            if text:
                return f"{'#' * level} {text}"
        
        # Paragraphs
        elif tag == "p":
            text = self._process_inline_elements(elem, image_map)
            if text.strip():
                return text
        
        # Unordered lists
        elif tag == "ul":
            items = []
            for li in elem.find_all("li", recursive=False):
                text = self._process_inline_elements(li, image_map)
                if text.strip():
                    items.append(f"- {text}")
            if items:
                return "\n".join(items)
        
        # Ordered lists
        elif tag == "ol":
            items = []
            for i, li in enumerate(elem.find_all("li", recursive=False), 1):
                text = self._process_inline_elements(li, image_map)
                if text.strip():
                    items.append(f"{i}. {text}")
            if items:
                return "\n".join(items)
        
        # Blockquotes
        elif tag == "blockquote":
            text = elem.get_text(strip=True)
            if text:
                lines = text.split("\n")
                return "\n".join(f"> {line}" for line in lines)
        
        # Images (standalone)
        elif tag == "img":
            src = elem.get("src") or elem.get("data-src")
            alt = elem.get("alt", "")
            if src:
                # Use local path if available
                local_src = image_map.get(src, src)
                return f"![{alt}]({local_src})"
        
        # Code blocks
        elif tag == "pre":
            code = elem.find("code")
            if code:
                return f"```\n{code.get_text()}\n```"
            return f"```\n{elem.get_text()}\n```"
        
        return None
    
    def _process_inline_elements(self, elem, image_map: dict) -> str:
        """Process inline elements like bold, italic, links within a block."""
        result = []
        
        for child in elem.children:
            if isinstance(child, str):
                result.append(child)
            elif child.name == "strong" or child.name == "b":
                text = child.get_text()
                result.append(f"**{text}**")
            elif child.name == "em" or child.name == "i":
                text = child.get_text()
                result.append(f"*{text}*")
            elif child.name == "a":
                text = child.get_text()
                href = child.get("href", "")
                if href and text:
                    result.append(f"[{text}]({href})")
                else:
                    result.append(text)
            elif child.name == "code":
                result.append(f"`{child.get_text()}`")
            elif child.name == "img":
                src = child.get("src") or child.get("data-src")
                alt = child.get("alt", "")
                if src:
                    local_src = image_map.get(src, src)
                    result.append(f"![{alt}]({local_src})")
            elif child.name == "br":
                result.append("\n")
            else:
                # Recursively process other elements
                result.append(child.get_text())
        
        text = "".join(result)
        # Clean up whitespace
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    
    def _slugify(self, text: str) -> str:
        """
        Convert text to a URL-friendly slug.
        
        Args:
            text: Text to slugify.
            
        Returns:
            Slugified string.
        """
        if not text:
            return "untitled"
        
        # Convert to lowercase
        slug = text.lower()
        
        # Replace spaces and special chars with hyphens
        slug = re.sub(r'[^\w\s-]', '', slug)
        slug = re.sub(r'[\s_]+', '-', slug)
        
        # Remove leading/trailing hyphens
        slug = slug.strip('-')
        
        # Limit length
        if len(slug) > 100:
            slug = slug[:100].rsplit('-', 1)[0]
        
        return slug or "untitled"


def write_articles_to_markdown(
    articles: list[ParsedArticle],
    output_dir: str | Path
) -> list[Path]:
    """
    Convenience function to write multiple articles.
    
    Args:
        articles: List of ParsedArticle objects.
        output_dir: Directory to write files to.
        
    Returns:
        List of paths to written files.
    """
    writer = MarkdownWriter(output_dir)
    paths = []
    
    for article in articles:
        path = writer.write_article(article)
        paths.append(path)
    
    return paths
