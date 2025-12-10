"""
Main application for LucidPie.
Provides CLI interface for generating cheatsheets from various file formats.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import List, Optional

from .parsers import parse_file, get_parser
from .processor import ContentProcessor
from .latex_generator import LaTeXGenerator


def main():
    """Main entry point for the application."""
    parser = argparse.ArgumentParser(
        description='Generate LaTeX cheatsheets from various file formats',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate 1-page cheatsheet from a PDF
  python -m lucidpie.main input.pdf -o output.tex

  # Generate 2-page cheatsheet from multiple files
  python -m lucidpie.main file1.pdf file2.docx -p 2 -o output.tex

  # Generate cheatsheet from images (with OCR)
  python -m lucidpie.main image1.png image2.jpg -o output.tex

  # Generate from markdown with custom title
  python -m lucidpie.main notes.md -t "My Cheatsheet" -o output.tex
        """
    )
    
    parser.add_argument(
        'inputs',
        nargs='+',
        help='Input files (PDF, DOCX, PPTX, images, text, markdown, etc.)'
    )
    
    parser.add_argument(
        '-o', '--output',
        required=True,
        help='Output LaTeX file path'
    )
    
    parser.add_argument(
        '-p', '--pages',
        type=int,
        default=1,
        help='Maximum number of pages (default: 1)'
    )
    
    parser.add_argument(
        '-t', '--title',
        default='Cheatsheet',
        help='Document title (default: "Cheatsheet")'
    )
    
    parser.add_argument(
        '-a', '--author',
        default='',
        help='Document author'
    )
    
    parser.add_argument(
        '--font-size',
        type=int,
        default=11,
        help='Font size in points (default: 11)'
    )
    
    parser.add_argument(
        '--paper-size',
        default='a4paper',
        choices=['a4paper', 'letterpaper', 'a3paper'],
        help='Paper size (default: a4paper)'
    )
    
    parser.add_argument(
        '--chars-per-page',
        type=int,
        default=3000,
        help='Target characters per page (default: 3000)'
    )
    
    parser.add_argument(
        '--no-toc',
        action='store_true',
        help='Do not include table of contents'
    )
    
    parser.add_argument(
        '-v', '--verbose',
        action='store_true',
        help='Verbose output'
    )
    
    args = parser.parse_args()
    
    # Validate input files
    for input_file in args.inputs:
        if not os.path.exists(input_file):
            print(f"Error: File not found: {input_file}", file=sys.stderr)
            sys.exit(1)
    
    # Create output directory if needed
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        # Parse all input files
        if args.verbose:
            print(f"Parsing {len(args.inputs)} file(s)...")
        
        parsed_contents = []
        for input_file in args.inputs:
            if args.verbose:
                print(f"  Parsing: {input_file}")
            try:
                parsed = parse_file(input_file)
                parsed_contents.append(parsed)
            except Exception as e:
                print(f"Warning: Failed to parse {input_file}: {str(e)}", file=sys.stderr)
                continue
        
        if not parsed_contents:
            print("Error: No files were successfully parsed.", file=sys.stderr)
            sys.exit(1)
        
        # Process content
        if args.verbose:
            print(f"Processing content for {args.pages} page(s)...")
        
        processor = ContentProcessor(
            max_pages=args.pages,
            target_chars_per_page=args.chars_per_page
        )
        
        if len(parsed_contents) == 1:
            processed_content = processor.process_content(parsed_contents[0])
        else:
            processed_content = processor.merge_multiple_files(parsed_contents)
        
        # Override title if provided
        if args.title:
            processed_content['title'] = args.title
        
        # Generate LaTeX
        if args.verbose:
            print("Generating LaTeX document...")
        
        generator = LaTeXGenerator(
            title=processed_content['title'],
            author=args.author,
            font_size=args.font_size,
            paper_size=args.paper_size
        )
        
        latex_doc = generator.generate(
            processed_content,
            include_toc=not args.no_toc
        )
        
        # Write output
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(latex_doc)
        
        print(f"✓ Cheatsheet generated successfully: {args.output}")
        print(f"  Pages: {args.pages}")
        print(f"  Sections: {len(processed_content.get('sections', []))}")
        
        # Compile suggestion
        print(f"\nTo compile to PDF, run:")
        print(f"  pdflatex {args.output}")
        
    except Exception as e:
        print(f"Error: {str(e)}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()


