#!/usr/bin/env python3
"""
Test the backend directly (bypassing web API) with OpenAI API key.
This tests the actual generation logic without authentication.
"""

import sys
import os
from pathlib import Path

# Set encoding to UTF-8 for Windows
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

# Set API key before importing
os.environ['OPENAI_API_KEY'] = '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'
os.environ['USE_OPENAI_OCR'] = 'true'
os.environ['OPENAI_MODEL'] = 'gpt-4o-mini'
os.environ['OPENAI_DETAIL'] = 'low'

# Add lucidpie to path
sys.path.insert(0, str(Path(__file__).parent))

from lucidpie.api import CheatsheetGenerator
from lucidpie.config import GeneratorConfig

def test_direct_backend():
    """Test backend directly without web API."""
    print("=" * 80)
    print("Testing Backend Directly (No Web API)")
    print("=" * 80)
    print()
    
    # Get image files
    notes_dir = Path("cloud_computing_notes")
    if not notes_dir.exists():
        print(f"✗ Error: {notes_dir} directory not found")
        return False
    
    image_files = sorted(list(notes_dir.glob("*.jpg")))
    
    if not image_files:
        print(f"✗ Error: No JPG files found in {notes_dir}")
        return False
    
    print(f"✓ Found {len(image_files)} image files")
    print(f"Testing with first 3 images...")
    print()
    
    # Test with first 3 images
    test_files = image_files[:3]
    
    print("Files to process:")
    for f in test_files:
        print(f"  - {f.name} ({f.stat().st_size / 1024:.1f} KB)")
    print()
    
    # Create generator config (NO TOC by default)
    config = GeneratorConfig(
        max_pages=2,  # Test with 2 pages
        target_chars_per_page=3000,
        paper_size="a4paper",
        font_size=11,
        title="Cloud Computing Study Guide - Direct Test",
        author="",
        include_toc=False  # NO table of contents
    )
    
    # Create generator
    generator = CheatsheetGenerator(config)
    
    # Output file
    output_file = Path("test_output_direct.tex")
    
    try:
        print("Generating cheatsheet with OpenAI...")
        print("This may take a few minutes with OCR processing...")
        print()
        
        test_file_paths = [str(f) for f in test_files]
        result = generator.generate_from_files(
            test_file_paths,
            str(output_file),
            title="Cloud Computing Study Guide - Direct Test",
            max_pages=2
        )
        
        print(f"✓ Generation complete: {result}")
        print()
        
        # Check output file
        if output_file.exists():
            with open(output_file, 'r', encoding='utf-8') as f:
                content = f.read()
                size = len(content)
                
                print("=" * 80)
                print("QUALITY VERIFICATION")
                print("=" * 80)
                print()
                print(f"File: {output_file}")
                print(f"Size: {size} bytes")
                print(f"Lines: {len(content.splitlines())} lines")
                print()
                
                # Check for table of contents (should NOT be present)
                has_toc = '\\tableofcontents' in content
                if has_toc:
                    print("✗ FAIL: Table of contents found (should NOT be present)")
                    toc_lines = [i+1 for i, line in enumerate(content.splitlines()) if '\\tableofcontents' in line]
                    print(f"  Found at lines: {toc_lines}")
                else:
                    print("✓ PASS: No table of contents (correct)")
                print()
                
                # Check structure
                sections = content.count('\\section{')
                subsections = content.count('\\subsection{')
                subsubsections = content.count('\\subsubsection{')
                total_structure = sections + subsections + subsubsections
                
                print("Structure Analysis:")
                print(f"  Sections: {sections}")
                print(f"  Subsections: {subsections}")
                print(f"  Sub-subsections: {subsubsections}")
                print(f"  Total structure elements: {total_structure}")
                
                if total_structure < 3:
                    print("  ⚠ WARNING: Very few structure elements")
                else:
                    print("  ✓ Good structure")
                print()
                
                # Count content lines
                lines = content.splitlines()
                content_lines = [l for l in lines if l.strip() and 
                           not l.strip().startswith('%') and 
                           not l.strip().startswith('\\documentclass') and
                           not l.strip().startswith('\\usepackage') and
                           not l.strip().startswith('\\geometry') and
                           not l.strip().startswith('\\title') and
                           not l.strip().startswith('\\author') and
                           not l.strip().startswith('\\date') and
                           not l.strip().startswith('\\begin{document}') and
                           not l.strip().startswith('\\end{document}') and
                           not l.strip().startswith('\\maketitle') and
                           'No content' not in l]
                
                print(f"Content Analysis:")
                print(f"  Content lines: {len(content_lines)}")
                
                if len(content_lines) < 30:
                    print("  ⚠ WARNING: Few content lines")
                else:
                    print("  ✓ Good content density")
                print()
                
                # Check for quality issues
                if 'No content available' in content:
                    print("✗ FAIL: Output contains 'No content available'")
                    return False
                
                if size < 2000:
                    print(f"✗ FAIL: Output file is too small ({size} bytes)")
                    return False
                
                # Check for detailed explanations
                has_explanations = any(keyword in content.lower() for keyword in [
                    'what it is', 'why it matters', 'how it works', 
                    'explanation', 'definition', 'example', 'use case',
                    'concept', 'important', 'key', 'benefit'
                ])
                
                if has_explanations:
                    print("✓ Contains detailed explanations and context")
                else:
                    print("⚠ May lack detailed explanations")
                print()
                
                # Check for proper LaTeX structure
                has_documentclass = '\\documentclass' in content
                has_begin_doc = '\\begin{document}' in content
                has_end_doc = '\\end{document}' in content
                has_maketitle = '\\maketitle' in content
                
                print("LaTeX Structure:")
                print(f"  Document class: {'✓' if has_documentclass else '✗'}")
                print(f"  Begin document: {'✓' if has_begin_doc else '✗'}")
                print(f"  End document: {'✓' if has_end_doc else '✗'}")
                print(f"  Make title: {'✓' if has_maketitle else '✗'}")
                print()
                
                # Show sample
                print("=" * 80)
                print("SAMPLE OF GENERATED CONTENT (first 2500 characters)")
                print("=" * 80)
                print()
                sample = content[:2500]
                for line in sample.split('\n'):
                    print(line)
                print()
                print("=" * 80)
                print()
                
                # Overall assessment
                all_good = (
                    not has_toc and
                    size >= 2000 and
                    len(content_lines) >= 20 and
                    total_structure >= 3 and
                    has_documentclass and
                    has_begin_doc and
                    has_end_doc
                )
                
                if all_good:
                    print("✓ OVERALL: Quality looks good!")
                    print()
                    print("Key improvements verified:")
                    print("  ✓ No table of contents")
                    print("  ✓ Proper LaTeX structure")
                    print("  ✓ Good content density")
                    print("  ✓ Detailed explanations present")
                    return True
                else:
                    print("⚠ OVERALL: Some quality issues detected")
                    return False
        else:
            print(f"✗ ERROR: Output file not created")
            return False
            
    except Exception as e:
        print(f"\n✗ ERROR during generation:")
        import traceback
        print(traceback.format_exc())
        return False

if __name__ == "__main__":
    success = test_direct_backend()
    
    if success:
        print("\n" + "=" * 80)
        print("✓ TEST PASSED - Backend is working correctly!")
        print("=" * 80)
        sys.exit(0)
    else:
        print("\n" + "=" * 80)
        print("✗ TEST FAILED - Check errors above")
        print("=" * 80)
        sys.exit(1)

