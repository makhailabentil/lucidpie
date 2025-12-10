"""
Configuration settings for Cheatsheet Generator.
"""

from dataclasses import dataclass
from typing import Dict, Any


@dataclass
class GeneratorConfig:
    """Configuration for cheatsheet generation."""
    
    # Page settings
    max_pages: int = 1
    target_chars_per_page: int = 3000
    paper_size: str = "a4paper"
    font_size: int = 11
    
    # Document settings
    title: str = "Cheatsheet"
    author: str = ""
    include_toc: bool = True
    
    # Processing settings
    enable_summarization: bool = True
    preserve_structure: bool = True
    min_section_length: int = 50
    
    # LaTeX settings
    margin: str = "1in"
    code_style: str = "ttfamily\\small"
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert config to dictionary."""
        return {
            'max_pages': self.max_pages,
            'target_chars_per_page': self.target_chars_per_page,
            'paper_size': self.paper_size,
            'font_size': self.font_size,
            'title': self.title,
            'author': self.author,
            'include_toc': self.include_toc,
            'enable_summarization': self.enable_summarization,
            'preserve_structure': self.preserve_structure,
            'min_section_length': self.min_section_length,
            'margin': self.margin,
            'code_style': self.code_style
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'GeneratorConfig':
        """Create config from dictionary."""
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


# Default configuration
DEFAULT_CONFIG = GeneratorConfig()


