"""
File parsers for extracting content from various file formats.
Supports: PDF, DOCX, PPTX, images (OCR), text, markdown, and more.
"""

import os
import re
from typing import List, Dict, Optional
from pathlib import Path

try:
    import PyPDF2
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False

try:
    from docx import Document
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    from pptx import Presentation
    PPTX_AVAILABLE = True
except ImportError:
    PPTX_AVAILABLE = False

try:
    from PIL import Image
    import pytesseract
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

# Import production config at module level to avoid circular imports
try:
    from .production_config import OPENAI_API_KEY, OPENAI_MODEL, OPENAI_DETAIL, USE_OPENAI_OCR
except ImportError:
    OPENAI_API_KEY = None
    OPENAI_MODEL = "gpt-4o-mini"
    OPENAI_DETAIL = "low"
    USE_OPENAI_OCR = False


class BaseParser:
    """Base class for all file parsers."""
    
    def parse(self, file_path: str) -> Dict[str, any]:
        """
        Parse file and return structured content.
        Returns: {
            'text': str,
            'metadata': dict,
            'sections': list,
            'images': list (optional)
        }
        """
        raise NotImplementedError


class PDFParser(BaseParser):
    """Parser for PDF files."""
    
    def parse(self, file_path: str) -> Dict[str, any]:
        if not PDF_AVAILABLE:
            raise ImportError("PyPDF2 is required for PDF parsing. Install with: pip install PyPDF2")
        
        content = {
            'text': '',
            'metadata': {},
            'sections': [],
            'pages': []
        }
        
        with open(file_path, 'rb') as file:
            pdf_reader = PyPDF2.PdfReader(file)
            content['metadata'] = {
                'num_pages': len(pdf_reader.pages),
                'title': pdf_reader.metadata.get('/Title', '') if pdf_reader.metadata else '',
                'author': pdf_reader.metadata.get('/Author', '') if pdf_reader.metadata else ''
            }
            
            full_text = []
            for i, page in enumerate(pdf_reader.pages):
                page_text = page.extract_text()
                full_text.append(page_text)
                content['pages'].append({
                    'page_num': i + 1,
                    'text': page_text
                })
            
            content['text'] = '\n\n'.join(full_text)
            content['sections'] = self._extract_sections(content['text'])
        
        return content
    
    def _extract_sections(self, text: str) -> List[Dict]:
        """Extract sections from text based on headers."""
        sections = []
        lines = text.split('\n')
        current_section = None
        
        for line in lines:
            stripped = line.strip()
            # Detect headers (all caps, numbered, or markdown-style)
            if (stripped.isupper() and len(stripped) > 3) or \
               re.match(r'^\d+\.?\s+[A-Z]', stripped) or \
               re.match(r'^#{1,3}\s+', stripped):
                if current_section:
                    sections.append(current_section)
                current_section = {
                    'title': stripped,
                    'content': ''
                }
            elif current_section:
                current_section['content'] += line + '\n'
        
        if current_section:
            sections.append(current_section)
        
        return sections


class DOCXParser(BaseParser):
    """Parser for DOCX files."""
    
    def parse(self, file_path: str) -> Dict[str, any]:
        if not DOCX_AVAILABLE:
            raise ImportError("python-docx is required for DOCX parsing. Install with: pip install python-docx")
        
        doc = Document(file_path)
        content = {
            'text': '',
            'metadata': {},
            'sections': [],
            'paragraphs': []
        }
        
        # Extract metadata
        core_props = doc.core_properties
        content['metadata'] = {
            'title': core_props.title or '',
            'author': core_props.author or '',
            'created': str(core_props.created) if core_props.created else ''
        }
        
        # Extract paragraphs
        paragraphs = []
        current_section = None
        
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            
            paragraphs.append({
                'text': text,
                'style': para.style.name if para.style else 'Normal'
            })
            
            # Detect headers
            if para.style.name.startswith('Heading'):
                if current_section:
                    content['sections'].append(current_section)
                current_section = {
                    'title': text,
                    'content': '',
                    'level': int(para.style.name.replace('Heading ', '')) if para.style.name.replace('Heading ', '').isdigit() else 1
                }
            elif current_section:
                current_section['content'] += text + '\n'
            else:
                # Create default section if none exists
                current_section = {
                    'title': 'Introduction',
                    'content': text + '\n',
                    'level': 1
                }
        
        if current_section:
            content['sections'].append(current_section)
        
        content['paragraphs'] = paragraphs
        content['text'] = '\n'.join([p['text'] for p in paragraphs])
        
        return content


class PPTXParser(BaseParser):
    """Parser for PPTX files."""
    
    def parse(self, file_path: str) -> Dict[str, any]:
        if not PPTX_AVAILABLE:
            raise ImportError("python-pptx is required for PPTX parsing. Install with: pip install python-pptx")
        
        prs = Presentation(file_path)
        content = {
            'text': '',
            'metadata': {},
            'sections': [],
            'slides': []
        }
        
        # Extract metadata
        core_props = prs.core_properties
        content['metadata'] = {
            'title': core_props.title or '',
            'author': core_props.author or '',
            'num_slides': len(prs.slides)
        }
        
        # Extract slide content
        for i, slide in enumerate(prs.slides):
            slide_text = []
            for shape in slide.shapes:
                if hasattr(shape, "text"):
                    slide_text.append(shape.text)
            
            slide_content = '\n'.join(slide_text)
            content['slides'].append({
                'slide_num': i + 1,
                'title': slide_text[0] if slide_text else f'Slide {i + 1}',
                'content': slide_content
            })
            
            # Create section for each slide
            content['sections'].append({
                'title': slide_text[0] if slide_text else f'Slide {i + 1}',
                'content': slide_content,
                'level': 2
            })
        
        content['text'] = '\n\n'.join([s['content'] for s in content['slides']])
        
        return content


class ImageParser(BaseParser):
    """Parser for images using OCR (OpenAI Vision API or Tesseract)."""
    
    def __init__(self):
        """Initialize with OpenAI client if available."""
        self.openai_client = None
        if OPENAI_AVAILABLE and OPENAI_API_KEY and USE_OPENAI_OCR:
            try:
                self.openai_client = OpenAI(api_key=OPENAI_API_KEY)
                self.openai_model = OPENAI_MODEL
                self.openai_detail = OPENAI_DETAIL
                print(f"✓ OpenAI Vision API enabled (model: {OPENAI_MODEL}, detail: {OPENAI_DETAIL})")
            except Exception as e:
                print(f"⚠ Warning: Failed to initialize OpenAI client: {e}")
                self.openai_client = None
    
    def _parse_with_openai(self, file_path: str) -> str:
        """Parse image using OpenAI Vision API (GPT-4o-mini, cheapest option)."""
        if not self.openai_client:
            return None
        
        try:
            import base64
            
            # Read and encode image
            with open(file_path, 'rb') as image_file:
                image_data = base64.b64encode(image_file.read()).decode('utf-8')
            
            # Call OpenAI Vision API
            response = self.openai_client.chat.completions.create(
                model=self.openai_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Extract all text from this image. Preserve the structure, formatting, and layout as much as possible. Include all text content including headers, body text, equations, and any other visible text."
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{image_data}",
                                    "detail": self.openai_detail  # "low" for cheapest option
                                }
                            }
                        ]
                    }
                ],
                max_tokens=4096  # Enough for most images
            )
            
            text = response.choices[0].message.content
            return text if text else None
            
        except Exception as e:
            print(f"⚠ OpenAI Vision API error: {e}")
            return None
    
    def _parse_with_tesseract(self, image: Image.Image) -> str:
        """Parse image using Tesseract OCR (fallback)."""
        if not OCR_AVAILABLE:
            raise ImportError(
                "pytesseract and PIL are required for image parsing. "
                "Install with: pip install pytesseract pillow. "
                "Also install Tesseract OCR from: https://github.com/tesseract-ocr/tesseract"
            )
        
        # Try OCR with optimized settings for speed
        try:
            # Use faster OCR config: --psm 6 (uniform block of text)
            custom_config = r'--oem 3 --psm 6'
            text = pytesseract.image_to_string(image, config=custom_config)
        except Exception as ocr_error:
            error_msg = str(ocr_error).lower()
            if 'tesseract' in error_msg or 'not found' in error_msg or 'path' in error_msg:
                raise ValueError(
                    "Tesseract OCR is not installed or not in your PATH. "
                    "Image parsing requires Tesseract OCR. "
                    "Please install it:\n"
                    "  Windows: https://github.com/UB-Mannheim/tesseract/wiki\n"
                    "  macOS: brew install tesseract\n"
                    "  Linux: sudo apt-get install tesseract-ocr\n\n"
                    "Alternatively, convert your images to PDF or text files first."
                )
            else:
                raise ValueError(f"OCR failed: {str(ocr_error)}")
        
        # Check if OCR returned meaningful text
        text_stripped = text.strip()
        if not text_stripped or len(text_stripped) < 10:
            # OCR might have failed silently - try with different PSM mode
            print(f"Warning: OCR returned minimal text ({len(text_stripped)} chars), trying alternative PSM mode...")
            try:
                # Try PSM 3 (fully automatic page segmentation) as fallback
                text = pytesseract.image_to_string(image, config=r'--oem 3 --psm 3')
            except:
                pass
        
        return text
    
    def parse(self, file_path: str) -> Dict[str, any]:
        """Parse image using OpenAI Vision API (preferred) or Tesseract (fallback)."""
        try:
            image = Image.open(file_path)
            
            # Try OpenAI Vision API first (if available)
            text = None
            ocr_method = "unknown"
            
            if self.openai_client:
                text = self._parse_with_openai(file_path)
                if text:
                    ocr_method = "openai"
                    print(f"✓ Parsed {Path(file_path).name} with OpenAI Vision API ({len(text)} chars)")
            
            # Fallback to Tesseract if OpenAI failed or not available
            if not text:
                # Optimize image for Tesseract OCR
                # Resize if too large (max 2000px on longest side)
                max_size = 2000
                if max(image.size) > max_size:
                    ratio = max_size / max(image.size)
                    new_size = (int(image.size[0] * ratio), int(image.size[1] * ratio))
                    image = image.resize(new_size, Image.Resampling.LANCZOS)
                
                # Convert to grayscale for faster OCR (if not already)
                if image.mode != 'L':
                    image = image.convert('L')
                
                text = self._parse_with_tesseract(image)
                ocr_method = "tesseract"
                print(f"✓ Parsed {Path(file_path).name} with Tesseract OCR ({len(text)} chars)")
            
            if not text or len(text.strip()) < 10:
                raise ValueError(f"Failed to extract meaningful text from image (got {len(text.strip()) if text else 0} chars)")
            
            content = {
                'text': text,
                'metadata': {
                    'format': image.format,
                    'size': image.size,
                    'mode': image.mode,
                    'ocr_text_length': len(text.strip()),
                    'ocr_method': ocr_method
                },
                'sections': []
            }
            
            # Try to extract sections from OCR text
            content['sections'] = self._extract_sections(text)
            
            return content
        except ValueError:
            # Re-raise ValueError (our custom error messages)
            raise
        except Exception as e:
            raise ValueError(f"Failed to parse image: {str(e)}")
    
    def _extract_sections(self, text: str) -> List[Dict]:
        """Extract sections from OCR text."""
        sections = []
        lines = text.split('\n')
        current_section = None
        
        for line in lines:
            stripped = line.strip()
            if len(stripped) > 3 and (stripped.isupper() or re.match(r'^\d+\.', stripped)):
                if current_section:
                    sections.append(current_section)
                current_section = {
                    'title': stripped,
                    'content': ''
                }
            elif current_section and stripped:
                current_section['content'] += line + '\n'
        
        if current_section:
            sections.append(current_section)
        
        return sections


class TextParser(BaseParser):
    """Parser for plain text files."""
    
    def parse(self, file_path: str) -> Dict[str, any]:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            text = file.read()
        
        content = {
            'text': text,
            'metadata': {
                'file_name': os.path.basename(file_path),
                'size': len(text)
            },
            'sections': self._extract_sections(text)
        }
        
        return content
    
    def _extract_sections(self, text: str) -> List[Dict]:
        """Extract sections from text."""
        sections = []
        lines = text.split('\n')
        current_section = None
        
        for line in lines:
            stripped = line.strip()
            # Detect headers
            if (stripped.isupper() and len(stripped) > 3) or \
               re.match(r'^\d+\.?\s+[A-Z]', stripped) or \
               re.match(r'^#{1,3}\s+', stripped) or \
               (len(stripped) > 0 and len(stripped) < 100 and not stripped.endswith('.') and not stripped.endswith(',')):
                if current_section:
                    sections.append(current_section)
                current_section = {
                    'title': stripped,
                    'content': ''
                }
            elif current_section:
                current_section['content'] += line + '\n'
            else:
                # Create default section
                current_section = {
                    'title': 'Content',
                    'content': line + '\n',
                    'level': 1
                }
        
        if current_section:
            sections.append(current_section)
        
        return sections


class MarkdownParser(BaseParser):
    """Parser for Markdown files."""
    
    def parse(self, file_path: str) -> Dict[str, any]:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            text = file.read()
        
        content = {
            'text': text,
            'metadata': {
                'file_name': os.path.basename(file_path)
            },
            'sections': self._extract_sections(text)
        }
        
        return content
    
    def _extract_sections(self, text: str) -> List[Dict]:
        """Extract sections from markdown."""
        sections = []
        lines = text.split('\n')
        current_section = None
        
        for line in lines:
            stripped = line.strip()
            # Markdown headers
            if stripped.startswith('#'):
                if current_section:
                    sections.append(current_section)
                level = len(stripped) - len(stripped.lstrip('#'))
                title = stripped.lstrip('#').strip()
                # Remove markdown links
                title = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', title)
                current_section = {
                    'title': title,
                    'content': '',
                    'level': level
                }
            elif current_section:
                current_section['content'] += line + '\n'
            else:
                # Create default section
                current_section = {
                    'title': 'Content',
                    'content': line + '\n',
                    'level': 1
                }
        
        if current_section:
            sections.append(current_section)
        
        return sections


def get_parser(file_path: str) -> BaseParser:
    """Get appropriate parser for file type."""
    ext = Path(file_path).suffix.lower()
    
    parser_map = {
        '.pdf': PDFParser,
        '.docx': DOCXParser,
        '.pptx': PPTXParser,
        '.md': MarkdownParser,
        '.markdown': MarkdownParser,
        '.txt': TextParser,
        '.text': TextParser,
    }
    
    # Image formats
    image_exts = ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif']
    if ext in image_exts:
        return ImageParser()
    
    parser_class = parser_map.get(ext)
    if parser_class:
        return parser_class()
    
    # Default to text parser
    return TextParser()


def parse_file(file_path: str) -> Dict[str, any]:
    """Parse a file and return structured content."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")
    
    parser = get_parser(file_path)
    return parser.parse(file_path)

