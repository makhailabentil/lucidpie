"""
Content processor for optimizing and structuring content for cheatsheets.
Handles summarization, page limit optimization, and content prioritization.
"""

import re
from typing import List, Dict, Optional
from collections import Counter


class ContentProcessor:
    """Processes and optimizes content for cheatsheet generation."""
    
    def __init__(self, max_pages: int = 1, target_chars_per_page: int = 3000):
        """
        Initialize processor.
        
        Args:
            max_pages: Maximum number of pages for the cheatsheet
            target_chars_per_page: Target characters per page (approximate)
        """
        self.max_pages = max_pages
        self.target_chars_per_page = target_chars_per_page
        self.max_total_chars = max_pages * target_chars_per_page
    
    def process_content(self, parsed_content: Dict) -> Dict:
        """
        Process parsed content and optimize for page limits.
        
        Returns:
            Processed content dictionary with optimized sections
        """
        sections = parsed_content.get('sections', [])
        if not sections:
            # Create sections from raw text
            sections = self._create_sections_from_text(parsed_content.get('text', ''))
        
        # Calculate current size
        total_chars = sum(len(s.get('content', '')) for s in sections)
        
        # Optimize if needed
        if total_chars > self.max_total_chars:
            sections = self._optimize_for_pages(sections)
        
        return {
            'title': parsed_content.get('metadata', {}).get('title', 'Cheatsheet'),
            'sections': sections,
            'metadata': parsed_content.get('metadata', {})
        }
    
    def _create_sections_from_text(self, text: str) -> List[Dict]:
        """Create sections from raw text."""
        if not text or not text.strip():
            return []
        
        sections = []
        paragraphs = text.split('\n\n')
        current_section = None
        
        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            
            # Check if paragraph looks like a header
            lines = para.split('\n')
            first_line = lines[0].strip()
            
            if self._is_header(first_line):
                if current_section:
                    sections.append(current_section)
                current_section = {
                    'title': first_line,
                    'content': '\n'.join(lines[1:]) if len(lines) > 1 else '',
                    'level': self._get_header_level(first_line)
                }
            else:
                if current_section:
                    current_section['content'] += '\n' + para
                else:
                    current_section = {
                        'title': 'Content',
                        'content': para,
                        'level': 1
                    }
        
        if current_section:
            sections.append(current_section)
        
        # If still no sections (text might be single line or weird format), create one
        if not sections and text.strip():
            # Split by newlines and create sections from chunks
            lines = [l.strip() for l in text.split('\n') if l.strip()]
            if lines:
                # Group lines into sections (max 50 lines per section)
                chunk_size = 50
                for i in range(0, len(lines), chunk_size):
                    chunk = lines[i:i+chunk_size]
                    sections.append({
                        'title': f'Content Part {len(sections) + 1}',
                        'content': '\n'.join(chunk),
                        'level': 1
                    })
        
        return sections
    
    def _is_header(self, line: str) -> bool:
        """Check if a line looks like a header."""
        stripped = line.strip()
        if not stripped:
            return False
        
        # All caps and short
        if stripped.isupper() and 3 < len(stripped) < 80:
            return True
        
        # Numbered headers
        if re.match(r'^\d+\.?\s+[A-Z]', stripped):
            return True
        
        # Markdown headers
        if stripped.startswith('#'):
            return True
        
        # Short lines that don't end with punctuation
        if len(stripped) < 80 and not stripped.endswith(('.', ',', ';', ':')):
            return True
        
        return False
    
    def _get_header_level(self, line: str) -> int:
        """Get header level (1-3)."""
        if line.startswith('#'):
            return min(len(line) - len(line.lstrip('#')), 3)
        elif re.match(r'^\d+\.', line):
            return 2
        elif line.isupper():
            return 1
        return 2
    
    def _optimize_for_pages(self, sections: List[Dict]) -> List[Dict]:
        """Optimize sections to fit within page limits."""
        # Calculate importance scores
        scored_sections = []
        for section in sections:
            score = self._calculate_importance(section)
            scored_sections.append((score, section))
        
        # Sort by importance
        scored_sections.sort(key=lambda x: x[0], reverse=True)
        
        # Select sections that fit
        selected = []
        total_chars = 0
        
        for score, section in scored_sections:
            section_chars = len(section.get('content', ''))
            if total_chars + section_chars <= self.max_total_chars:
                selected.append(section)
                total_chars += section_chars
            else:
                # Try to truncate section
                truncated = self._truncate_section(section, self.max_total_chars - total_chars)
                if truncated:
                    selected.append(truncated)
                    total_chars += len(truncated.get('content', ''))
                break
        
        # Maintain original order
        selected_titles = {s['title'] for s in selected}
        ordered_selected = []
        for section in sections:
            if section['title'] in selected_titles:
                # Find matching selected section
                for sel in selected:
                    if sel['title'] == section['title']:
                        ordered_selected.append(sel)
                        break
        
        return ordered_selected
    
    def _calculate_importance(self, section: Dict) -> float:
        """Calculate importance score for a section."""
        title = section.get('title', '').lower()
        content = section.get('content', '').lower()
        
        score = 1.0
        
        # Boost keywords
        important_keywords = [
            'definition', 'concept', 'algorithm', 'protocol', 'important',
            'key', 'summary', 'overview', 'example', 'formula', 'equation'
        ]
        
        for keyword in important_keywords:
            if keyword in title or keyword in content[:200]:
                score += 0.5
        
        # Boost shorter sections (more concise)
        content_len = len(section.get('content', ''))
        if content_len < 500:
            score += 0.3
        elif content_len > 2000:
            score -= 0.2
        
        # Boost sections with formulas/equations
        if '$' in content or '=' in content[:100]:
            score += 0.3
        
        # Boost numbered sections (often main topics)
        if re.match(r'^\d+\.', section.get('title', '')):
            score += 0.2
        
        return score
    
    def _truncate_section(self, section: Dict, max_chars: int) -> Optional[Dict]:
        """Truncate section content to fit within character limit."""
        if max_chars < 100:  # Too small to be useful
            return None
        
        content = section.get('content', '')
        if len(content) <= max_chars:
            return section
        
        # Try to truncate at sentence boundaries
        truncated = content[:max_chars]
        last_period = truncated.rfind('.')
        last_newline = truncated.rfind('\n')
        
        # Prefer truncating at paragraph boundary
        if last_newline > max_chars * 0.7:
            truncated = content[:last_newline]
        elif last_period > max_chars * 0.7:
            truncated = content[:last_period + 1]
        else:
            truncated = content[:max_chars] + '...'
        
        return {
            'title': section.get('title', ''),
            'content': truncated,
            'level': section.get('level', 2),
            'truncated': True
        }
    
    def merge_multiple_files(self, parsed_contents: List[Dict]) -> Dict:
        """Merge content from multiple files."""
        all_sections = []
        all_text = []
        seen_titles = set()
        
        for content in parsed_contents:
            sections = content.get('sections', [])
            text = content.get('text', '')
            
            # If sections exist, use them
            if sections:
                for section in sections:
                    title = section.get('title', '')
                    # Avoid duplicates
                    if title not in seen_titles:
                        all_sections.append(section)
                        seen_titles.add(title)
                    else:
                        # Merge content if duplicate title
                        for existing in all_sections:
                            if existing.get('title') == title:
                                existing['content'] += '\n\n' + section.get('content', '')
                                break
            # If no sections but we have text, collect it
            elif text.strip():
                all_text.append(text.strip())
        
        # If we have sections, use them
        if all_sections:
            merged = {
                'title': 'Combined Cheatsheet',
                'sections': all_sections,
                'metadata': {
                    'source_files': len(parsed_contents)
                }
            }
            return self.process_content(merged)
        # Otherwise, combine all text and create sections from it
        elif all_text:
            combined_text = '\n\n'.join(all_text)
            merged = {
                'title': 'Combined Cheatsheet',
                'text': combined_text,
                'sections': [],
                'metadata': {
                    'source_files': len(parsed_contents)
                }
            }
            return self.process_content(merged)
        else:
            # No content at all
            return {
                'title': 'Combined Cheatsheet',
                'sections': [],
                'metadata': {
                    'source_files': len(parsed_contents)
                }
            }


