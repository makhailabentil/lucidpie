"""
Simple API interface for programmatic use of LucidPie.
"""

import concurrent.futures
from typing import List, Optional, Dict, Any
from pathlib import Path

from .parsers import parse_file, get_parser
from .processor import ContentProcessor
from .latex_generator import LaTeXGenerator
from .config import GeneratorConfig, DEFAULT_CONFIG
from .openai_processor import OpenAIProcessor
from .production_config import OPENAI_API_KEY, USE_OPENAI_OCR


class CheatsheetGenerator:
    """Main API class for generating cheatsheets."""
    
    def __init__(self, config: Optional[GeneratorConfig] = None):
        """
        Initialize cheatsheet generator.
        
        Args:
            config: Configuration object (uses default if None)
        """
        self.config = config or DEFAULT_CONFIG
        # Initialize OpenAI processor if available
        self.use_openai = OPENAI_API_KEY and USE_OPENAI_OCR
        self.openai_processor = None
        if self.use_openai:
            try:
                self.openai_processor = OpenAIProcessor()
            except Exception as e:
                print(f"⚠ Warning: OpenAI processor initialization failed: {e}")
                self.use_openai = False
    
    def _parse_files_parallel(self, input_files: List[str]) -> List[Dict]:
        """
        Parse files in parallel using OpenAI (if available) or traditional parsers.
        
        Args:
            input_files: List of file paths to parse
            
        Returns:
            List of parsed content dictionaries
        """
        parsed_contents = []
        
        # Use OpenAI for all files if available
        if self.use_openai and self.openai_processor:
            print(f"Using OpenAI to parse {len(input_files)} files...")
            
            # Process files in parallel (OpenAI API calls are I/O bound)
            # Increased workers for better performance on Render
            max_workers = min(len(input_files), 32)  # Up to 32 parallel workers for faster processing
            
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_file = {executor.submit(self.openai_processor.parse_file, file_path): file_path 
                                 for file_path in input_files}
                
                completed = 0
                total = len(input_files)
                
                for future in concurrent.futures.as_completed(future_to_file):
                    file_path = future_to_file[future]
                    completed += 1
                    try:
                        parsed = future.result()
                        text = parsed.get('text', '')
                        sections = parsed.get('sections', [])
                        if text.strip() or sections:
                            parsed_contents.append(parsed)
                            if completed % 10 == 0 or completed == total:
                                print(f"Progress: {completed}/{total} files processed with OpenAI ({completed*100//total}%)")
                            else:
                                print(f"✓ Parsed {Path(file_path).name} with OpenAI ({len(text)} chars)")
                        else:
                            print(f"⚠ Warning: {Path(file_path).name} parsed but has no content")
                    except Exception as e:
                        print(f"✗ Error parsing {Path(file_path).name} with OpenAI: {str(e)}")
                        # Fallback to traditional parser
                        try:
                            parsed = parse_file(file_path)
                            text = parsed.get('text', '')
                            if text.strip() or parsed.get('sections'):
                                parsed_contents.append(parsed)
                                print(f"✓ Fallback: Parsed {Path(file_path).name} with traditional parser ({len(text)} chars)")
                        except:
                            print(f"✗ Failed to parse {Path(file_path).name} with both methods")
                            continue
                
                print(f"✓ Completed processing {completed}/{total} files with OpenAI")
        else:
            # Fallback to traditional parsing
            print(f"Using traditional parsers for {len(input_files)} files...")
            IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif'}
            
            image_files = [f for f in input_files if Path(f).suffix.lower() in IMAGE_EXTENSIONS]
            other_files = [f for f in input_files if Path(f).suffix.lower() not in IMAGE_EXTENSIONS]
            
            # Process images in parallel
            if image_files:
                max_workers = min(len(image_files), 32)  # Increased for faster processing
                with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                    future_to_file = {executor.submit(parse_file, file_path): file_path 
                                     for file_path in image_files}
                    
                    for future in concurrent.futures.as_completed(future_to_file):
                        file_path = future_to_file[future]
                        try:
                            parsed = future.result()
                            text = parsed.get('text', '')
                            if text.strip() or parsed.get('sections'):
                                parsed_contents.append(parsed)
                                print(f"✓ Parsed {Path(file_path).name} ({len(text)} chars)")
                        except Exception as e:
                            print(f"✗ Error parsing {Path(file_path).name}: {str(e)}")
                            continue
            
            # Process other files
            for file_path in other_files:
                try:
                    parsed = parse_file(file_path)
                    text = parsed.get('text', '')
                    if text.strip() or parsed.get('sections'):
                        parsed_contents.append(parsed)
                        print(f"✓ Parsed {Path(file_path).name} ({len(text)} chars)")
                except Exception as e:
                    print(f"✗ Error parsing {Path(file_path).name}: {str(e)}")
                    continue
        
        return parsed_contents
    
    def parse_files(self, input_files: List[str]) -> List[Dict]:
        """
        Parse files without generating cheatsheet.
        Useful for estimating content size for optimal page calculation.
        
        Args:
            input_files: List of input file paths
            
        Returns:
            List of parsed content dictionaries
        """
        return self._parse_files_parallel(input_files)
    
    def generate_from_files(
        self,
        input_files: List[str],
        output_file: str,
        title: Optional[str] = None,
        max_pages: Optional[int] = None,
        parsed_contents: Optional[List[Dict]] = None,
        selected_books: Optional[List[str]] = None
    ) -> str:
        """
        Generate cheatsheet from multiple input files and/or selected books.
        
        Args:
            input_files: List of input file paths (can be empty for books-only mode)
            output_file: Output LaTeX file path
            title: Document title (overrides config)
            max_pages: Maximum pages (overrides config)
            parsed_contents: Pre-parsed content (skips parsing if provided)
            selected_books: List of selected book IDs (optional, for future integration)
        
        Returns:
            Path to generated LaTeX file
        """
        # Handle books-only mode
        if not input_files and selected_books:
            print(f"Books-only mode: Generating from {len(selected_books)} selected books")
            # TODO: Fetch book content and integrate into generation
            # For now, create a placeholder cheatsheet
            parsed_contents = [{
                'text': f'Cheatsheet generated from {len(selected_books)} selected books.\n\nBook integration coming soon!',
                'sections': [],
                'source': 'books'
            }]
        elif input_files:
            # Use pre-parsed content if provided, otherwise parse files
            if parsed_contents is None:
                print(f"Parsing {len(input_files)} files...")
                parsed_contents = self._parse_files_parallel(input_files)
            else:
                print(f"Using pre-parsed content ({len(parsed_contents)} items)...")
            
            print(f"Successfully parsed {len(parsed_contents)} out of {len(input_files)} files")
            
            # If books are also selected, note that for future integration
            if selected_books:
                print(f"Note: {len(selected_books)} books selected - will be integrated in future update")
        else:
            raise ValueError("No input files or books provided")
        
        if not parsed_contents:
            raise ValueError(
                f"No content was successfully parsed from the uploaded files. "
                f"All {len(input_files)} files failed to parse. "
                f"Please check:\n"
                f"  - Files are not corrupted\n"
                f"  - Image files: Tesseract OCR is installed and working\n"
                f"  - Other files: File format is supported (PDF, DOCX, PPTX, TXT, MD)"
            )
        
        # Use OpenAI to generate cheatsheet if available
        if self.use_openai and self.openai_processor:
            print("Using OpenAI to generate cheatsheet...")
            final_title = title or self.config.title or "Cheatsheet"
            max_pages_final = max_pages or self.config.max_pages
            
            try:
                latex_doc = self.openai_processor.process_and_generate_cheatsheet(
                    parsed_contents,
                    final_title,
                    max_pages_final,
                    include_toc=self.config.include_toc
                )
                print("✓ Cheatsheet generated successfully with OpenAI")
            except Exception as e:
                print(f"⚠ OpenAI generation failed: {e}, falling back to traditional method")
                # Fallback to traditional processing
                processor = ContentProcessor(
                    max_pages=max_pages_final,
                    target_chars_per_page=self.config.target_chars_per_page
                )
                
                if len(parsed_contents) == 1:
                    processed_content = processor.process_content(parsed_contents[0])
                else:
                    processed_content = processor.merge_multiple_files(parsed_contents)
                
                processed_content['title'] = final_title
                
                generator = LaTeXGenerator(
                    title=final_title,
                    author=self.config.author,
                    font_size=self.config.font_size,
                    paper_size=self.config.paper_size
                )
                
                latex_doc = generator.generate(
                    processed_content,
                    include_toc=self.config.include_toc
                )
        else:
            # Traditional processing
            processor = ContentProcessor(
                max_pages=max_pages or self.config.max_pages,
                target_chars_per_page=self.config.target_chars_per_page
            )
            
            if len(parsed_contents) == 1:
                processed_content = processor.process_content(parsed_contents[0])
            else:
                processed_content = processor.merge_multiple_files(parsed_contents)
            
            # Validate that we have actual content
            sections = processed_content.get('sections', [])
            print(f"Processed content has {len(sections)} sections")
            
            if not sections:
                total_text = sum(len(c.get('text', '')) for c in parsed_contents)
                print(f"Debug: No sections created. Total text from parsing: {total_text} chars")
                raise ValueError("No content could be extracted from the uploaded files.")
            
            total_chars = sum(len(s.get('content', '')) for s in sections)
            print(f"Total content in sections: {total_chars} chars")
            
            if total_chars == 0:
                raise ValueError("No content could be extracted from the uploaded files.")
            
            # Override title if provided
            final_title = title or self.config.title or "Cheatsheet"
            processed_content['title'] = final_title
            
            # Generate LaTeX
            generator = LaTeXGenerator(
                title=final_title,
                author=self.config.author,
                font_size=self.config.font_size,
                paper_size=self.config.paper_size
            )
            
            latex_doc = generator.generate(
                processed_content,
                include_toc=self.config.include_toc
            )
        
        # Write output
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(latex_doc)
        
        return str(output_path)
    
    def generate_from_text(
        self,
        text: str,
        output_file: str,
        title: str = "Cheatsheet",
        max_pages: Optional[int] = None
    ) -> str:
        """
        Generate cheatsheet from raw text.
        
        Args:
            text: Raw text content
            output_file: Output LaTeX file path
            title: Document title
            max_pages: Maximum pages (overrides config)
        
        Returns:
            Path to generated LaTeX file
        """
        # Create parsed content structure
        parsed_content = {
            'text': text,
            'metadata': {},
            'sections': []
        }
        
        # Process content
        processor = ContentProcessor(
            max_pages=max_pages or self.config.max_pages,
            target_chars_per_page=self.config.target_chars_per_page
        )
        
        processed_content = processor.process_content(parsed_content)
        processed_content['title'] = title
        
        # Generate LaTeX
        generator = LaTeXGenerator(
            title=title,
            author=self.config.author,
            font_size=self.config.font_size,
            paper_size=self.config.paper_size
        )
        
        latex_doc = generator.generate(
            processed_content,
            include_toc=self.config.include_toc
        )
        
        # Write output
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(latex_doc)
        
        return str(output_path)
    
    def update_config(self, **kwargs):
        """Update configuration."""
        for key, value in kwargs.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)


# Convenience function
def generate_cheatsheet(
    input_files: List[str],
    output_file: str,
    title: str = "Cheatsheet",
    max_pages: int = 1,
    **kwargs
) -> str:
    """
    Convenience function to generate a cheatsheet.
    
    Args:
        input_files: List of input file paths
        output_file: Output LaTeX file path
        title: Document title
        max_pages: Maximum number of pages
        **kwargs: Additional configuration options
    
    Returns:
        Path to generated LaTeX file
    
    Example:
        >>> generate_cheatsheet(
        ...     ['notes.pdf', 'slides.pptx'],
        ...     'output.tex',
        ...     title='Exam Cheatsheet',
        ...     max_pages=2
        ... )
    """
    config = DEFAULT_CONFIG
    if max_pages:
        config.max_pages = max_pages
    if title:
        config.title = title
    
    # Update config with kwargs
    for key, value in kwargs.items():
        if hasattr(config, key):
            setattr(config, key, value)
    
    generator = CheatsheetGenerator(config)
    return generator.generate_from_files(input_files, output_file, title, max_pages)

