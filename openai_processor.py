"""
Content processing and cheatsheet generation.
Uses OpenAI for parsing and Anthropic Claude for generation (configurable).
"""

import os
import base64
import json
import re
from typing import List, Dict, Optional
from pathlib import Path

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

from .production_config import (
    OPENAI_API_KEY, OPENAI_MODEL, OPENAI_DETAIL, USE_OPENAI_OCR,
    ANTHROPIC_API_KEY, ANTHROPIC_MODEL, USE_ANTHROPIC
)


class OpenAIProcessor:
    """Processor for file parsing and cheatsheet generation."""
    
    def __init__(self, model: str = None):
        """Initialize OpenAI and optionally Anthropic clients."""
        self.client = None
        self.anthropic_client = None
        
        # OpenAI for parsing (cost-effective for vision tasks)
        self.model = model or os.environ.get('OPENAI_MODEL', OPENAI_MODEL)
        if OPENAI_AVAILABLE and OPENAI_API_KEY:
            try:
                self.client = OpenAI(api_key=OPENAI_API_KEY)
                print(f"✓ OpenAI initialized for parsing (model: {self.model})")
            except Exception as e:
                print(f"⚠ Warning: Failed to initialize OpenAI: {e}")
        
        # Anthropic for generation (better at long-form content)
        if ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY and USE_ANTHROPIC:
            try:
                self.anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
                print(f"✓ Anthropic initialized for generation (model: {ANTHROPIC_MODEL})")
            except Exception as e:
                print(f"⚠ Warning: Failed to initialize Anthropic: {e}")
        
        if not self.client and not self.anthropic_client:
            print("⚠ No AI providers available")
    
    def parse_file(self, file_path: str) -> Dict:
        """
        Parse any file type using OpenAI.
        
        Args:
            file_path: Path to file to parse
            
        Returns:
            Parsed content dictionary
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        file_path = Path(file_path)
        ext = file_path.suffix.lower()
        
        # Read file content
        if ext in ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif']:
            # Image file - use Vision API
            return self._parse_image(file_path)
        elif ext in ['.docx', '.pptx', '.pdf']:
            # Binary formats - extract text first, then process with OpenAI
            return self._parse_binary_file(file_path)
        else:
            # Text-based file - read and process
            return self._parse_text_file(file_path)
    
    def _parse_image(self, file_path: Path) -> Dict:
        """Parse image using OpenAI Vision API with comprehensive extraction."""
        try:
            with open(file_path, 'rb') as f:
                image_data = base64.b64encode(f.read()).decode('utf-8')
            
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": """Extract ALL text, content, and information from this image with maximum detail.

CRITICAL REQUIREMENTS:
1. Extract EVERY piece of text visible in the image - headers, body text, captions, labels, equations, formulas, code, tables, diagrams
2. Preserve the exact structure, hierarchy, and organization
3. Identify ALL sections, subsections, topics, and concepts
4. Extract ALL mathematical equations, formulas, and notation exactly as shown
5. Extract ALL tables with their complete data
6. Extract ALL definitions, key terms, concepts, and important information
7. Preserve relationships between concepts (e.g., "A is used for B", "X causes Y")
8. Include ALL examples, use cases, and applications mentioned
9. Extract ALL technical terms, acronyms, and their meanings
10. Preserve formatting cues (bold, italics, bullet points, numbering)

CRITICAL OUTPUT REQUIREMENTS:
- Return ONLY the extracted content from the image
- Do NOT include any meta-commentary like "I'm unable to extract", "Here's the extracted content", "If you need help", etc.
- Do NOT describe the extraction process
- Do NOT add any conversational text
- Output ONLY the actual content that appears in the image

Return the content in a comprehensive, well-structured format that captures EVERYTHING important for creating a study cheatsheet. Be thorough and detailed - extract everything, not just summaries. Output ONLY the extracted content, nothing else."""
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{image_data}",
                                    "detail": OPENAI_DETAIL
                                }
                            }
                        ]
                    }
                ],
                max_tokens=8192,  # Increased for more comprehensive extraction
                temperature=0.1  # Lower temperature for more accurate extraction
            )
            
            text = response.choices[0].message.content
            # Clean AI artifacts from extracted text
            text = self._clean_ai_artifacts(text)
            sections = self._extract_sections_from_text(text)
            
            return {
                'text': text,
                'sections': sections,
                'metadata': {
                    'file_name': file_path.name,
                    'ocr_method': 'openai_vision',
                    'text_length': len(text)
                }
            }
        except Exception as e:
            raise ValueError(f"Failed to parse image with OpenAI: {str(e)}")
    
    def _parse_binary_file(self, file_path: Path) -> Dict:
        """Parse binary files (DOCX, PPTX, PDF) by extracting text first, then processing with OpenAI."""
        try:
            # Import traditional parsers to extract text from binary formats
            from .parsers import DOCXParser, PPTXParser, PDFParser
            
            ext = file_path.suffix.lower()
            
            # Extract text using appropriate parser
            if ext == '.docx':
                parser = DOCXParser()
            elif ext == '.pptx':
                parser = PPTXParser()
            elif ext == '.pdf':
                parser = PDFParser()
            else:
                raise ValueError(f"Unsupported binary format: {ext}")
            
            # Extract raw content from binary file
            parsed_content = parser.parse(str(file_path))
            extracted_text = parsed_content.get('text', '')
            sections = parsed_content.get('sections', [])
            metadata = parsed_content.get('metadata', {})
            
            if not extracted_text or len(extracted_text.strip()) < 10:
                raise ValueError(f"Failed to extract meaningful text from {file_path.name}")
            
            # Now process the extracted text with OpenAI for better content extraction
            # Process in chunks if file is large
            chunk_size = 12000  # Leave room for prompt
            chunks = [extracted_text[i:i+chunk_size] for i in range(0, len(extracted_text), chunk_size)]
            
            all_extracted = []
            for i, chunk in enumerate(chunks):
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": """You are an expert content extraction assistant. Your goal is to extract ALL important information from documents for creating comprehensive study materials. Be thorough and detailed."""
                        },
                        {
                            "role": "user",
                            "content": f"""Extract ALL important content from this document{' (part ' + str(i+1) + ' of ' + str(len(chunks)) + ')' if len(chunks) > 1 else ''}:

{chunk}

CRITICAL REQUIREMENTS:
1. Extract ALL key concepts, definitions, and important information
2. Preserve ALL technical terms, formulas, equations, and notation
3. Extract ALL examples, use cases, and applications
4. Identify ALL relationships between concepts
5. Preserve the structure and hierarchy (sections, subsections, topics)
6. Include ALL important details, not just summaries
7. Extract ALL tables, lists, and structured data
8. Preserve ALL context and explanations

Return the content in a comprehensive, well-structured format that captures EVERYTHING important."""
                        }
                    ],
                    max_tokens=4096,
                    temperature=0.1  # Lower temperature for accuracy
                )
                all_extracted.append(response.choices[0].message.content)
            
            extracted_text = '\n\n'.join(all_extracted)
            # Clean AI artifacts from extracted text
            extracted_text = self._clean_ai_artifacts(extracted_text)
            sections = self._extract_sections_from_text(extracted_text)
            
            return {
                'text': extracted_text,
                'sections': sections,
                'metadata': {
                    'file_name': file_path.name,
                    'original_length': len(parsed_content.get('text', '')),
                    'extracted_length': len(extracted_text),
                    'source_metadata': metadata,
                    'processing_method': 'openai_enhanced'
                }
            }
        except Exception as e:
            raise ValueError(f"Failed to parse binary file with OpenAI: {str(e)}")
    
    def _parse_text_file(self, file_path: Path) -> Dict:
        """Parse text-based file using OpenAI with comprehensive extraction."""
        try:
            # Read file content
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            # Process in chunks if file is large
            chunk_size = 12000  # Leave room for prompt
            chunks = [content[i:i+chunk_size] for i in range(0, len(content), chunk_size)]
            
            all_extracted = []
            for i, chunk in enumerate(chunks):
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": """You are an expert content extraction assistant. Your goal is to extract ALL important information from documents for creating comprehensive study materials. Be thorough and detailed."""
                        },
                        {
                            "role": "user",
                            "content": f"""Extract ALL important content from this document{' (part ' + str(i+1) + ' of ' + str(len(chunks)) + ')' if len(chunks) > 1 else ''}:

{chunk}

CRITICAL REQUIREMENTS:
1. Extract ALL key concepts, definitions, and important information
2. Preserve ALL technical terms, formulas, equations, and notation
3. Extract ALL examples, use cases, and applications
4. Identify ALL relationships between concepts
5. Preserve the structure and hierarchy (sections, subsections, topics)
6. Include ALL important details, not just summaries
7. Extract ALL tables, lists, and structured data
8. Preserve ALL context and explanations

Return the content in a comprehensive, well-structured format that captures EVERYTHING important."""
                        }
                    ],
                    max_tokens=4096,
                    temperature=0.1  # Lower temperature for accuracy
                )
                all_extracted.append(response.choices[0].message.content)
            
            extracted_text = '\n\n'.join(all_extracted)
            # Clean AI artifacts from extracted text
            extracted_text = self._clean_ai_artifacts(extracted_text)
            sections = self._extract_sections_from_text(extracted_text)
            
            return {
                'text': extracted_text,
                'sections': sections,
                'metadata': {
                    'file_name': file_path.name,
                    'original_length': len(content),
                    'extracted_length': len(extracted_text)
                }
            }
        except Exception as e:
            raise ValueError(f"Failed to parse file with OpenAI: {str(e)}")
    
    def _extract_sections_from_text(self, text: str) -> List[Dict]:
        """Extract sections from text using simple heuristics."""
        sections = []
        lines = text.split('\n')
        current_section = None
        
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            
            # Check if line looks like a header
            if (stripped.isupper() and 3 < len(stripped) < 80) or \
               stripped.startswith('#') or \
               (len(stripped) < 80 and not stripped.endswith(('.', ',', ';', ':'))):
                if current_section:
                    sections.append(current_section)
                current_section = {
                    'title': stripped.lstrip('#').strip(),
                    'content': '',
                    'level': 1
                }
            else:
                if current_section:
                    current_section['content'] += line + '\n'
                else:
                    current_section = {
                        'title': 'Content',
                        'content': line + '\n',
                        'level': 1
                    }
        
        if current_section:
            sections.append(current_section)
        
        return sections if sections else [{'title': 'Content', 'content': text, 'level': 1}]
    
    def process_and_generate_cheatsheet(
        self,
        parsed_contents: List[Dict],
        title: str,
        max_pages: int = 1,
        include_toc: bool = False
    ) -> str:
        """
        Process content and generate LaTeX cheatsheet.
        Uses Anthropic Claude if available (better for long content), otherwise OpenAI.
        
        Args:
            parsed_contents: List of parsed content dictionaries
            title: Document title
            max_pages: Target number of pages
            
        Returns:
            LaTeX document as string
        """
        print(f"[DEBUG] OpenAI Processor received:")
        print(f"  - max_pages: {max_pages}")
        print(f"  - title: {title}")
        print(f"  - parsed_contents count: {len(parsed_contents)}")
        
        if not self.client and not self.anthropic_client:
            raise ValueError("No AI client initialized")
        
        # Use Claude for generation if available (better at long-form content)
        if self.anthropic_client:
            return self._generate_with_claude(parsed_contents, title, max_pages, include_toc)
        
        # Combine all content with file context
        all_text = []
        for i, content in enumerate(parsed_contents):
            text = content.get('text', '')
            metadata = content.get('metadata', {})
            file_name = metadata.get('file_name', f'File {i+1}')
            
            if text:
                all_text.append(f"=== Content from {file_name} ===\n{text}\n")
        
        combined_text = '\n\n'.join(all_text)
        
        # For multi-page documents, use iterative generation
        if max_pages > 2:
            return self._generate_multipage_cheatsheet(combined_text, title, max_pages, include_toc)
        
        # For 1-2 pages, use single generation
        max_chars = max_pages * 6000
        if len(combined_text) > max_chars:
            half = max_chars // 2
            combined_text = combined_text[:half] + "\n\n[...]\n\n" + combined_text[-half:]
        
        # Build TOC instruction based on include_toc parameter
        toc_instruction = "Include table of contents: \\tableofcontents \\newpage" if include_toc else "DO NOT include table of contents"
        
        # Use OpenAI to generate high-quality cheatsheet
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": """You are an expert LaTeX document generator specializing in creating comprehensive, high-quality study cheatsheets. Your cheatsheets are used by students for exams and study purposes.

Your cheatsheets must be:
- COMPREHENSIVE: Include ALL important information with detailed explanations
- WELL-ORGANIZED: Use proper LaTeX structure (\\section{}, \\subsection{}, \\subsubsection{})
- DENSE BUT READABLE: Maximum information per page while remaining clear
- PROFESSIONAL: Proper formatting, equations, tables, lists, and typography
- STUDY-WORTHY: Include definitions, explanations, examples, formulas with context, relationships, and use cases

STRUCTURE REQUIREMENTS:
- Use \\section{} for major topics (e.g., "Networking Fundamentals", "Distributed Systems", "Storage Systems")
- Use \\subsection{} for subtopics within a section (e.g., "Network Layers", "TCP Congestion Control")
- Use \\subsubsection{} for detailed topics (e.g., "How NAT Works", "AIMD Algorithm")
- Use \\textbf{} for emphasis on key terms and concepts
- Use \\texttt{} for code, technical terms, and system names
- Use proper math mode ($...$ for inline, \\[...\\] for display) for all equations
- Use itemize/enumerate for lists - these are MORE compact than tables
- DO NOT USE TABLES - tables waste space in two-column layouts. Instead use:
  * Bullet lists with \\textbf{term}: description format
  * Nested itemize environments for comparisons
  * \\textbf{} and \\textit{} for emphasis
- Put course metadata (course codes, instructor, email) in the title area or a single "Course Information" section

CONTENT REQUIREMENTS:
- For EVERY concept: Explain what it is, why it matters, how it works, and when it's used
- For EVERY formula: Show the formula AND explain what it means, when to use it, and what variables represent
- For EVERY term: Provide clear, complete definitions
- Include concrete examples for abstract concepts
- Include comparisons and contrasts using bullet lists (NOT tables)
- Include important relationships, dependencies, and connections
- Include use cases, applications, and real-world examples
- Include important properties, characteristics, advantages, and disadvantages
- Make it information-dense but still readable and well-organized
- NEVER use tables - always use bullet lists instead (more space-efficient)

CRITICAL: Generate ONLY the LaTeX document content. Do NOT include:
- Any meta-commentary or explanations about the document
- Phrases like "If you need further assistance", "Let me know if you have questions", etc.
- Any indication that this was AI-generated
- Any conversational text or disclaimers
- Any text that isn't part of the actual cheatsheet content

Output ONLY the LaTeX code for the document itself, nothing else."""
                },
                {
                    "role": "user",
                    "content": f"""You are creating an EXCEPTIONAL, COMPREHENSIVE study cheatsheet that students will use for exams. This must be like a professional exam study guide - detailed, well-organized, and containing ALL important information with explanations.

Title: {title}
REQUESTED PAGES: {max_pages} page(s)

*** GENERATE {max_pages} PAGES OF COMPREHENSIVE CONTENT ***

This is a {max_pages}-PAGE cheatsheet. You must generate EXTENSIVE content to fill {max_pages} full pages.

The more pages requested, the MORE content you must generate:
- Include MORE sections and subsections
- Include MORE detailed explanations for EVERY concept  
- Include MORE examples (2-3 per concept)
- Include MORE comparisons, use cases, and real-world applications
- Include MORE bullet points with detailed information
- NEVER stop early - keep generating content until you have covered ALL topics comprehensively

DO NOT use tables - use bullet lists for ALL comparisons and structured data.

SOURCE CONTENT (extract ALL important information from this):
{combined_text[:min(50000, max_pages * 10000)]}

EXAMPLE OF EXACT TEMPLATE FORMAT (follow this pattern exactly):

\\documentclass{{article}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath, amssymb}}
\\usepackage{{geometry}}
\\geometry{{margin=0.75in}}
\\usepackage{{fancyhdr}}
\\usepackage{{multicol}}
\\setlength{{\\columnsep}}{{0.3in}}
\\pagestyle{{fancy}}
\\renewcommand{{\\headrulewidth}}{{1pt}}
\\lhead{{\\textbf{{Cloud Computing}}}}
\\chead{{}}
\\rhead{{\\textbf{{Cloud Computing Study Guide}}}}
\\cfoot{{\\thepage}}
% Compact spacing for maximum content density
\\setlength{{\\parskip}}{{0.1em}}
\\setlength{{\\parsep}}{{0.05em}}
\\setlength{{\\itemsep}}{{0.05em}}
\\setlength{{\\topsep}}{{0.1em}}
\\setlength{{\\partopsep}}{{0pt}}
\\titlespacing*{{\\section}}{{0pt}}{{0.1em}}{{0.1em}}
\\titlespacing*{{\\subsection}}{{0pt}}{{0.1em}}{{0.08em}}
\\titlespacing*{{\\subsubsection}}{{0pt}}{{0.08em}}{{0.05em}}
% Ensure sections start at left margin with no indentation
\\titleformat{{\\section}}{{\\normalfont\\Large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\titleformat{{\\subsection}}{{\\normalfont\\large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\titleformat{{\\subsubsection}}{{\\normalfont\\normalsize\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\setlength{{\\parindent}}{{0pt}}
\\setlength{{\\leftmargini}}{{0pt}}
\\setlength{{\\leftmarginii}}{{0pt}}
\\setlength{{\\leftmarginiii}}{{0pt}}
\\begin{{document}}
\\begin{{multicols}}{{2}}

\\section{{Networking Fundamentals}}
\\subsection{{Network Layers (OSI/TCP-IP Model)}}
\\subsubsection{{Layered Architecture Concept}}
\\textbf{{Hierarchy of Functional Components:}}
\\begin{{itemize}}
\\item Each layer provides services to layer above, uses services from layer below
\\item Layer N: Provides services to Layer N+1, uses services from Layer N-1
\\item Benefits: Modularity, separation of concerns, easier to design and maintain
\\end{{itemize}}

\\textbf{{Key Concept: IP is the "Thin Waist"}}
\\begin{{itemize}}
\\item IP sits in the middle and connects everything
\\item Different applications (HTTP, SMTP) can use different physical networks (Ethernet, WiFi)
\\item This design makes the internet scalable and flexible
\\end{{itemize}}

\\subsection{{TCP Congestion Control}}
\\subsubsection{{AIMD (Additive Increase, Multiplicative Decrease)}}
\\begin{{itemize}}
\\item \\textbf{{Additive Increase}}: When no congestion, slowly increase window size (add 1 packet per RTT)
\\item \\textbf{{Multiplicative Decrease}}: When congestion detected, cut window in half (window = window/2)
\\item \\textbf{{Why this works}}: Gradually probe for capacity, back off quickly when congestion detected
\\end{{itemize}}

\\subsection{{Failure Detectors}}
\\subsubsection{{Types and Comparison}}
\\textbf{{Centralized Detector:}}
\\begin{{itemize}}
\\item Complete: $\\checkmark$ (can detect all failures)
\\item Fast detection: $O(1)$ time complexity
\\item Network overhead: $O(n)$
\\end{{itemize}}

\\textbf{{Ring Detector:}}
\\begin{{itemize}}
\\item Complete: $\\checkmark$
\\item Fast detection: $O(1)$
\\item Network overhead: $O(n)$
\\end{{itemize}}

\\textbf{{All-to-all Detector:}}
\\begin{{itemize}}
\\item Complete: $\\checkmark$
\\item Fast detection: $O(n^2)$ - slower due to pairwise checks
\\item Network overhead: $O(n^2)$ - highest overhead
\\end{{itemize}}

CRITICAL REQUIREMENTS:

1. COMPREHENSIVENESS (MOST IMPORTANT):
   - Extract and include EVERY important concept, definition, theorem, principle, and key fact
   - Include ALL formulas, equations, algorithms, and mathematical notation - format them properly with explanations
   - Include ALL examples, use cases, applications, and real-world scenarios
   - Include ALL relationships, dependencies, and connections between concepts
   - Include ALL technical terms, acronyms, and their full definitions WITH explanations
   - Include ALL important details, not just high-level summaries
   - Include ALL comparisons and structured data from the source (use bullet lists, NOT tables)
   - Include ALL important properties, characteristics, advantages, and disadvantages
   - Include ALL key insights, implications, and consequences
   - For EVERY concept: Explain what it is, why it matters, how it works, and when it's used
   - For EVERY formula: Show the formula AND explain what it means, when to use it, and what variables represent
   - Be THOROUGH - this is a study guide, students need comprehensive information with context

2. PROPER STRUCTURE (CRITICAL):
   - Use \\section{{}} ONLY for major topics (e.g., "Networking Fundamentals", "Distributed Systems", "Storage Systems")
   - Use \\subsection{{}} for subtopics within a section (e.g., "Network Layers", "TCP Congestion Control")
   - Use \\subsubsection{{}} for detailed topics when needed
   - Group related information together in paragraphs and lists
   - Put course metadata (course code, semester, instructor, email) in the title area or a single "Course Information" section
   - Use proper paragraph text for explanations, not sections for every sentence
   - DO NOT create sections for: course codes, emails, dates, single words, or short phrases

3. FORMATTING:
   - Use \\textbf{{}} for emphasis on key terms and concepts
   - Use \\texttt{{}} for code, technical terms, and system names
   - Use proper LaTeX math mode for ALL equations ($...$ for inline, \\[...\\] for display)
   - Use itemize/enumerate for lists with proper nesting
   - *** DO NOT USE TABLES *** - Tables waste space in two-column layouts
   - For comparisons, use bullet lists with this format:
     \\begin{{itemize}}
     \\item \\textbf{{Option A}}: Property1: value, Property2: value, Property3: value
     \\item \\textbf{{Option B}}: Property1: value, Property2: value, Property3: value
     \\end{{itemize}}
   - For structured data, use nested itemize:
     \\begin{{itemize}}
     \\item \\textbf{{Category 1}}:
       \\begin{{itemize}}
       \\item Detail 1
       \\item Detail 2
       \\end{{itemize}}
     \\end{{itemize}}
   - Use \\hrule for section separators when appropriate

4. CONTENT QUALITY AND DENSITY - MAXIMIZE FOR PAGE FILLING:
   - Write EXTENSIVE, detailed explanations with multiple examples for EVERY concept
   - Include full context, background, and real-world applications for each topic
   - Explain relationships, comparisons, and trade-offs between concepts in detail
   - Provide MULTIPLE concrete examples with step-by-step explanations for each concept
   - Include ALL properties, characteristics, advantages, disadvantages, and use cases
   - Make it comprehensive - students should learn deeply from this
   - CRITICAL: For EVERY concept, include: (1) definition with context, (2) why it matters, (3) detailed how it works, (4) 2-3 examples with explanations, (5) use cases, (6) advantages/disadvantages, (7) comparisons, (8) real-world applications
   - Add MORE subsections, MORE examples, MORE explanations, MORE details to fill pages
   - NEVER use brief bullet points - expand each point with full sentences and explanations
   - Headers like "How It Works:", "Types:", etc. should be \\subsection{{}} or \\subsubsection{{}} on own line
   - MAXIMIZE CONTENT: Keep generating detailed content until pages are COMPLETELY filled from top to bottom

5. TECHNICAL REQUIREMENTS - USE EXACT TEMPLATE WITH TWO-COLUMN LAYOUT:
   - Use this EXACT template format (no variations):
     \\documentclass{{article}}
     \\usepackage{{graphicx}}
     \\usepackage{{amsmath, amssymb}}
     \\usepackage{{geometry}}
     \\geometry{{margin=0.75in}}
     \\usepackage{{fancyhdr}}
     \\usepackage{{multicol}}
     \\usepackage{{titlesec}}
     \\usepackage{{tabularx}}
     \\usepackage{{adjustbox}}
     \\setlength{{\\columnsep}}{{0.3in}}
     \\pagestyle{{fancy}}
     \\renewcommand{{\\headrulewidth}}{{1pt}}
     \\lhead{{\\textbf{{Course Title}}}}
     \\chead{{}}
     \\rhead{{\\textbf{{Document Title}}}}
     \\cfoot{{\\thepage}}
     % Compact spacing for maximum content density
     \\setlength{{\\parskip}}{{0.1em}}
     \\setlength{{\\parsep}}{{0.05em}}
     \\setlength{{\\itemsep}}{{0.05em}}
     \\setlength{{\\topsep}}{{0.1em}}
     \\setlength{{\\partopsep}}{{0pt}}
     \\titlespacing*{{\\section}}{{0pt}}{{0.1em}}{{0.1em}}
     \\titlespacing*{{\\subsection}}{{0pt}}{{0.1em}}{{0.08em}}
     \\titlespacing*{{\\subsubsection}}{{0pt}}{{0.08em}}{{0.05em}}
     % Ensure sections start at left margin with no indentation
     \\titleformat{{\\section}}{{\\normalfont\\Large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
     \\titleformat{{\\subsection}}{{\\normalfont\\large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
     \\titleformat{{\\subsubsection}}{{\\normalfont\\normalsize\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
     \\setlength{{\\parindent}}{{0pt}}
     \\setlength{{\\leftmargini}}{{0pt}}
     \\setlength{{\\leftmarginii}}{{0pt}}
     \\setlength{{\\leftmarginiii}}{{0pt}}
     \\begin{{document}}
     \\begin{{multicols}}{{2}}
     [CONTENT GOES HERE - NO \\maketitle, NO \\title, NO \\author]
     \\end{{multicols}}
     \\end{{document}}
   - DO NOT include \\title, \\author, or \\maketitle commands
   - DO NOT add any header beyond the fancy header template above
   - Extract course title from content and use it in \\lhead
   - Leave \\chead empty ({{}})
   - Use the document title (the "title" parameter) in \\rhead - this is the cheatsheet document name
   - CRITICAL: Wrap ALL content between \\begin{{multicols}}{{2}} and \\end{{multicols}}
   - Use smaller margins (0.75in) and column separation (0.3in) to maximize space
   - Start content directly with \\section{{}} after \\begin{{multicols}}{{2}}
   - Sections will automatically span both columns - use \\subsection{{}} and \\subsubsection{{}} for column-specific content
   - CRITICAL INDENTATION: Sections must start at the left margin - do NOT add any spaces or indentation before \\section{{}}, \\subsection{{}}, or \\subsubsection{{}} commands
   - CRITICAL COLUMN WIDTH ENFORCEMENT:
     * NO content should exceed \\columnwidth
     * NEVER allow columns to overlap - all content must respect column boundaries
     * Use bullet lists instead of tables for all comparisons and structured data
   - {toc_instruction}
   - Fit within {max_pages} page(s) while being comprehensive - the two-column layout allows 2x more content per page

CRITICAL STRUCTURE RULES:
- DO NOT create a section for every line of text - group related content together
- DO NOT put course codes, emails, dates as separate sections
- DO NOT put single words or short phrases as sections
- DO NOT USE TABLES - use bullet lists instead (more space-efficient)
- USE sections only for major topics
- USE subsections for subtopics
- USE paragraphs and bullet lists for detailed explanations
- USE nested itemize for comparisons and structured data

CRITICAL OUTPUT REQUIREMENTS:
- Output ONLY the LaTeX code for the document
- Do NOT include any meta-commentary, explanations, or conversational text
- Do NOT include phrases like "If you need help", "Let me know", "Here is the extracted", etc.
- Do NOT include any text that indicates AI generation
- Start directly with \\documentclass and end with \\end{{document}}
- Write comprehensive, detailed content like a professional study guide

Generate the complete {max_pages}-page LaTeX document now. Output ONLY the LaTeX code:"""
                }
            ],
            max_tokens=32768,  # Increased for better comprehensive output
            temperature=0.1  # Lower temperature for more consistent, high-quality output
        )
        
        latex_doc = response.choices[0].message.content
        
        # Extract LaTeX if it's wrapped in markdown code blocks
        if '```latex' in latex_doc:
            latex_doc = latex_doc.split('```latex')[1].split('```')[0]
        elif '```' in latex_doc:
            # Find first ``` and last ```
            parts = latex_doc.split('```')
            if len(parts) >= 3:
                # Take the content between first and last ```
                latex_doc = '```'.join(parts[1:-1])
        
        # Remove leading tabs from section commands
        latex_doc = self._remove_section_tabs(latex_doc)
        
        # Clean up any AI-generated meta-commentary
        latex_doc = self._clean_ai_artifacts(latex_doc)
        
        # Remove table of contents if include_toc is False
        if not include_toc:
            import re
            # Remove \tableofcontents and \newpage that follows it (use raw strings to avoid escape issues)
            latex_doc = re.sub(r'\\tableofcontents\s*\\newpage\s*', '', latex_doc, flags=re.MULTILINE)
            latex_doc = re.sub(r'\\tableofcontents\s*', '', latex_doc, flags=re.MULTILINE)
        
        # Apply fancy header template format (removes \maketitle, \title, \author, adds fancy header)
        latex_doc = self._apply_fancy_header_template(latex_doc, title)
        
        # Clean and normalize all tables for proper formatting and column handling
        latex_doc = self._clean_and_normalize_tables(latex_doc)
        
        # Fix common LaTeX structure issues
        latex_doc = self._fix_latex_structure(latex_doc)
        
        # Note: Removed page truncation - model rarely generates excess content
        # The PDF will be whatever length the content naturally produces
        
        # Ensure document ends properly
        if not latex_doc.strip().endswith('\\end{{document}}'):
            latex_doc = latex_doc.rstrip() + '\n\\end{{document}}'
        
        return latex_doc
    
    def _generate_multipage_cheatsheet(
        self,
        combined_text: str,
        title: str,
        max_pages: int,
        include_toc: bool
    ) -> str:
        """
        Generate a multi-page cheatsheet by making multiple API calls
        and combining the content sections.
        """
        # Calculate sections: ~1 section per page (each section generates ~1 page in two-column)
        target_sections = max(3, max_pages)
        
        # First, generate a structured outline
        outline_response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": f"You are creating an outline for a {max_pages}-page study cheatsheet. List {target_sections} major section titles that would cover the source content comprehensively. Output ONLY the section titles, one per line, nothing else."
                },
                {
                    "role": "user",
                    "content": f"Source content:\n{combined_text[:8000]}\n\nList {target_sections} section titles:"
                }
            ],
            max_tokens=500,
            temperature=0.3
        )
        
        sections = [s.strip().lstrip('0123456789.-) ') for s in outline_response.choices[0].message.content.strip().split('\n') if s.strip()]
        sections = sections[:target_sections]  # Limit to target
        
        print(f"Generating {len(sections)} sections for {max_pages} pages...")
        
        # Generate content for each section
        all_section_content = []
        for i, section_title in enumerate(sections):
            print(f"  Generating section {i+1}/{len(sections)}: {section_title[:50]}...")
            
            section_response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": """Generate detailed LaTeX content for ONE section of a study cheatsheet.
Output ONLY LaTeX code starting with \\section{} - no preamble, no \\begin{{document}}.
Use \\subsection{} and \\subsubsection{} for organization.
Use bullet lists (\\begin{itemize}) for comparisons - NO TABLES.
Include: definitions, explanations, examples, use cases, advantages/disadvantages.
Be COMPREHENSIVE and DETAILED - this is for exam study."""
                    },
                    {
                        "role": "user",
                        "content": f"""Generate comprehensive LaTeX content for this section:

Section: {section_title}

Source material:
{combined_text[:6000]}

Generate detailed content with subsections, examples, and bullet lists. Output ONLY the LaTeX code:"""
                    }
                ],
                max_tokens=1200,  # Reduced to control output length per section
                temperature=0.2
            )
            
            section_content = section_response.choices[0].message.content.strip()
            # Clean up any markdown or extra formatting
            if '```' in section_content:
                section_content = section_content.replace('```latex', '').replace('```', '')
            # Remove leading tabs from section commands
            section_content = self._remove_section_tabs(section_content.strip())
            all_section_content.append(section_content)
        
        # Combine into full document
        preamble = f"""\\documentclass{{article}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath, amssymb}}
\\usepackage{{geometry}}
\\geometry{{margin=0.75in}}
\\usepackage{{fancyhdr}}
\\usepackage{{multicol}}
\\usepackage{{titlesec}}
\\setlength{{\\columnsep}}{{0.3in}}
\\pagestyle{{fancy}}
\\renewcommand{{\\headrulewidth}}{{1pt}}
\\lhead{{\\textbf{{Study Guide}}}}
\\chead{{}}
\\rhead{{\\textbf{{{title}}}}}
\\cfoot{{\\thepage}}
\\setlength{{\\parskip}}{{0.1em}}
\\setlength{{\\parsep}}{{0.05em}}
\\setlength{{\\itemsep}}{{0.05em}}
\\setlength{{\\topsep}}{{0.1em}}
\\setlength{{\\partopsep}}{{0pt}}
\\titlespacing*{{\\section}}{{0pt}}{{0.3em}}{{0.2em}}
\\titlespacing*{{\\subsection}}{{0pt}}{{0.2em}}{{0.1em}}
\\titlespacing*{{\\subsubsection}}{{0pt}}{{0.1em}}{{0.05em}}
% Ensure sections start at left margin with no indentation
\\titleformat{{\\section}}{{\\normalfont\\Large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\titleformat{{\\subsection}}{{\\normalfont\\large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\titleformat{{\\subsubsection}}{{\\normalfont\\normalsize\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\setlength{{\\parindent}}{{0pt}}
\\setlength{{\\leftmargini}}{{0pt}}
\\setlength{{\\leftmarginii}}{{0pt}}
\\setlength{{\\leftmarginiii}}{{0pt}}
\\begin{{document}}
\\begin{{multicols}}{{2}}
"""
        
        postamble = """
\\end{multicols}
\\end{{document}}"""
        
        full_content = '\n\n'.join(all_section_content)
        latex_doc = preamble + full_content + postamble
        
        # Clean up tables
        latex_doc = self._clean_and_normalize_tables(latex_doc)
        
        return latex_doc
    
    def _generate_with_claude(
        self,
        parsed_contents: List[Dict],
        title: str,
        max_pages: int,
        include_toc: bool
    ) -> str:
        """
        Generate cheatsheet using Anthropic Claude.
        Claude excels at generating long, comprehensive content in a single call.
        """
        # Combine all content
        all_text = []
        for i, content in enumerate(parsed_contents):
            text = content.get('text', '')
            metadata = content.get('metadata', {})
            file_name = metadata.get('file_name', f'File {i+1}')
            if text:
                all_text.append(f"=== {file_name} ===\n{text}")
        
        combined_text = '\n\n'.join(all_text)
        
        # Truncate if too long (Claude has 200K context but we want to be cost-efficient)
        if len(combined_text) > 15000:
            combined_text = combined_text[:7500] + "\n\n[...content truncated...]\n\n" + combined_text[-7500:]
        
        print(f"[DEBUG] Claude generation:")
        print(f"  - max_pages received: {max_pages}")
        print(f"  - combined_text length: {len(combined_text)} chars")
        print(f"Using Claude to generate {max_pages}-page cheatsheet...")
        
        # Calculate content limits based on page count
        target_lines = max_pages * 85  # ~85 lines per page in two-column
        max_lines = max_pages * 95     # Soft maximum
        
        # More aggressive prompt for higher page counts
        if max_pages >= 6:
            # Extra aggressive for 6-10 pages
            page_instruction = f"""CRITICAL: You MUST generate enough content to fill EXACTLY {max_pages} FULL PAGES.
This means you need approximately {target_lines} to {max_lines} lines of actual content.
For {max_pages} pages, you MUST include EXTENSIVE content:
- At least {max_pages} major sections, each with multiple subsections
- Comprehensive explanations with detailed examples for EVERY concept
- Multiple use cases, real-world applications, and scenarios
- Detailed comparisons, advantages/disadvantages for all major topics
- In-depth explanations of complex topics with step-by-step breakdowns
- Multiple examples per concept (at least 2-3 examples per major topic)
- Extensive bullet lists with detailed explanations
DO NOT stop generating until you have enough content for {max_pages} complete pages. Generate MORE content, not less!"""
        elif max_pages >= 5:
            # Aggressive for 5 pages
            page_instruction = f"""CRITICAL: You MUST generate enough content to fill EXACTLY {max_pages} FULL PAGES.
This means you need approximately {target_lines} to {max_lines} lines of actual content.
For {max_pages} pages, you MUST include:
- Multiple detailed sections with comprehensive explanations
- Extensive examples and use cases
- Detailed comparisons and advantages/disadvantages
- In-depth explanations of complex topics
- Multiple subsections per major topic
DO NOT stop generating until you have enough content for {max_pages} complete pages."""
        else:
            page_instruction = f"Content MUST fit on EXACTLY {max_pages} page(s) - NO MORE"
        
        prompt = f"""Generate a comprehensive LaTeX study cheatsheet that fills EXACTLY {max_pages} page(s).

TITLE: {title}
TARGET: {max_pages} page(s) - YOU MUST GENERATE ENOUGH CONTENT TO FILL ALL {max_pages} PAGES

SOURCE CONTENT:
{combined_text}

CRITICAL REQUIREMENTS:
1. {page_instruction}
2. Target approximately {target_lines} lines of content (aim for {max_lines} lines for {max_pages} pages)
3. Use two-column layout with \\begin{{multicols}}{{2}}
4. NO TABLES - use bullet lists (\\begin{{itemize}}) for comparisons
5. For {max_pages} pages: Include EXTENSIVE detail, multiple examples, comprehensive explanations
6. Use \\section{{}}, \\subsection{{}}, \\subsubsection{{}} for organization
7. Use \\textbf{{}} for key terms, \\texttt{{}} for code/technical terms
8. Include detailed explanations, examples, use cases, advantages/disadvantages
9. Be COMPREHENSIVE - this is for exam study, include everything important

OUTPUT FORMAT - Generate ONLY this LaTeX structure:

\\documentclass{{article}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath, amssymb}}
\\usepackage{{geometry}}
\\geometry{{margin=0.75in}}
\\usepackage{{fancyhdr}}
\\usepackage{{multicol}}
\\usepackage{{titlesec}}
\\setlength{{\\columnsep}}{{0.3in}}
\\pagestyle{{fancy}}
\\renewcommand{{\\headrulewidth}}{{1pt}}
\\lhead{{\\textbf{{Study Guide}}}}
\\chead{{}}
\\rhead{{\\textbf{{{title}}}}}
\\cfoot{{\\thepage}}
\\setlength{{\\parskip}}{{0.1em}}
\\titlespacing*{{\\section}}{{0pt}}{{0.3em}}{{0.2em}}
\\titlespacing*{{\\subsection}}{{0pt}}{{0.2em}}{{0.1em}}
% Ensure sections start at left margin with no indentation
\\titleformat{{\\section}}{{\\normalfont\\Large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\titleformat{{\\subsection}}{{\\normalfont\\large\\bfseries}}{{}}{{0pt}}{{\\leftskip=0pt\\rightskip=0pt}}
\\setlength{{\\parindent}}{{0pt}}
\\setlength{{\\leftmargini}}{{0pt}}
\\setlength{{\\leftmarginii}}{{0pt}}
\\setlength{{\\leftmarginiii}}{{0pt}}
\\begin{{document}}
\\begin{{multicols}}{{2}}

[GENERATE COMPREHENSIVE CONTENT HERE - MUST FILL {max_pages} FULL PAGES, TARGET {target_lines}-{max_lines} LINES]
- CRITICAL: All \\section{{}}, \\subsection{{}}, and \\subsubsection{{}} commands must start at the left margin (no indentation)
- Do NOT add spaces or tabs before section commands - they must be flush left

\\end{{multicols}}
\\end{{document}}

IMPORTANT: Generate the COMPLETE LaTeX document with enough content to fill ALL {max_pages} pages. Do not stop early!"""

        try:
            # Scale tokens aggressively with pages - need more tokens for longer content
            # 1 page = ~3000 tokens, 5 pages = ~20000, 10 pages = ~50000
            # Claude Sonnet 4 supports up to 200K tokens, so we can be very generous
            # Use exponential scaling for higher page counts to ensure enough content
            if max_pages <= 3:
                base_tokens_per_page = 3000
            elif max_pages <= 5:
                base_tokens_per_page = 4000  # More tokens for 4-5 pages
            else:
                base_tokens_per_page = 5000  # Even more for 6-10 pages
            
            token_limit = max(2500, max_pages * base_tokens_per_page)
            # Cap at 70000 to ensure we have plenty of room for very long documents (10 pages)
            # This gives 10 pages * 5000 = 50,000 tokens, with headroom up to 70,000
            token_limit = min(70000, token_limit)
            print(f"[DEBUG] Claude generation for {max_pages} page(s):")
            print(f"  - Token limit: {token_limit} (base: {base_tokens_per_page} tokens/page)")
            print(f"  - Target lines: {target_lines}-{max_lines}")
            print(f"  - Using {'EXTRA AGGRESSIVE' if max_pages >= 6 else 'AGGRESSIVE' if max_pages >= 5 else 'STANDARD'} prompt")
            
            response = self.anthropic_client.messages.create(
                model=ANTHROPIC_MODEL,
                max_tokens=token_limit,
                messages=[
                    {"role": "user", "content": prompt}
                ]
            )
            
            latex_doc = response.content[0].text
            
            # Clean up markdown code blocks if present
            if '```latex' in latex_doc:
                latex_doc = latex_doc.split('```latex')[1].split('```')[0]
            elif '```' in latex_doc:
                parts = latex_doc.split('```')
                if len(parts) >= 2:
                    latex_doc = parts[1]
            
            # Remove leading tabs from section commands
            latex_doc = self._remove_section_tabs(latex_doc)
            
            # Clean up tables (convert to lists)
            latex_doc = self._clean_and_normalize_tables(latex_doc)
            
            # Ensure proper document structure
            if not latex_doc.strip().startswith('\\documentclass'):
                # Add preamble if missing
                preamble = f"""\\documentclass{{article}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath, amssymb}}
\\usepackage{{geometry}}
\\geometry{{margin=0.75in}}
\\usepackage{{fancyhdr}}
\\usepackage{{multicol}}
\\usepackage{{titlesec}}
\\setlength{{\\columnsep}}{{0.3in}}
\\pagestyle{{fancy}}
\\renewcommand{{\\headrulewidth}}{{1pt}}
\\lhead{{\\textbf{{Study Guide}}}}
\\chead{{}}
\\rhead{{\\textbf{{{title}}}}}
\\cfoot{{\\thepage}}
\\begin{{document}}
\\begin{{multicols}}{{2}}
"""
                latex_doc = preamble + latex_doc + "\n\\end{multicols}\n\\end{{document}}"
            
            if not latex_doc.strip().endswith('\\end{{document}}'):
                latex_doc = latex_doc.rstrip() + '\n\\end{{document}}'
            
            # Apply strict page limit truncation
            latex_doc = self._enforce_page_limit(latex_doc, max_pages)
            
            print("✓ Claude generation complete")
            return latex_doc
            
        except Exception as e:
            print(f"⚠ Claude generation failed: {e}, falling back to OpenAI")
            # Fall back to OpenAI iterative generation
            return self._generate_multipage_cheatsheet(combined_text, title, max_pages, include_toc)
    
    def _enforce_page_limit(self, latex_doc: str, max_pages: int) -> str:
        """
        Truncate LaTeX content to strictly fit within the page limit.
        In two-column layout, approximately 90-100 lines of content per page.
        """
        import re
        
        # Lines per page estimate for two-column layout with compact spacing
        # Being more generous: ~95 lines per page allows good content density
        lines_per_page = 95
        max_content_lines = max_pages * lines_per_page
        
        # Find the content between multicols
        multicol_start = latex_doc.find('\\begin{multicols}')
        multicol_end = latex_doc.rfind('\\end{multicols}')
        
        if multicol_start == -1 or multicol_end == -1:
            return latex_doc
        
        # Extract parts
        preamble = latex_doc[:multicol_start]
        # Find the end of \begin{multicols}{2}
        content_start = latex_doc.find('}', multicol_start + len('\\begin{multicols}')) + 1
        content = latex_doc[content_start:multicol_end]
        postamble = latex_doc[multicol_end:]
        
        # Count non-empty lines in content
        lines = content.split('\n')
        non_empty_lines = [l for l in lines if l.strip()]
        
        print(f"[DEBUG] Page limit enforcement:")
        print(f"  - max_pages: {max_pages}")
        print(f"  - max_content_lines: {max_content_lines}")
        print(f"  - actual non-empty lines: {len(non_empty_lines)}")
        
        if len(non_empty_lines) <= max_content_lines:
            print(f"  - Content fits within limit, no truncation needed")
            return latex_doc
        
        print(f"  - TRUNCATING from {len(non_empty_lines)} to {max_content_lines} lines")
        
        # Truncate content while keeping structure intact
        kept_lines = []
        line_count = 0
        open_envs = []  # Track open environments
        
        for line in lines:
            stripped = line.strip()
            
            # Track environments
            if '\\begin{' in stripped:
                env_match = re.search(r'\\begin\{(\w+)\}', stripped)
                if env_match:
                    open_envs.append(env_match.group(1))
            if '\\end{' in stripped:
                env_match = re.search(r'\\end\{(\w+)\}', stripped)
                if env_match and open_envs and open_envs[-1] == env_match.group(1):
                    open_envs.pop()
            
            # Count non-empty lines
            if stripped:
                line_count += 1
            
            # Stop when we hit the limit, but finish current environment
            if line_count > max_content_lines and not open_envs:
                break
            
            kept_lines.append(line)
            
            # Hard stop if we're way over
            if line_count > max_content_lines + 10:
                break
        
        # Close any remaining open environments
        for env in reversed(open_envs):
            kept_lines.append(f'\\end{{{env}}}')
        
        truncated_content = '\n'.join(kept_lines)
        return preamble + '\\begin{multicols}{2}\n' + truncated_content + '\n' + postamble

    def _fix_latex_structure(self, text: str) -> str:
        """Fix common LaTeX structure issues like improper section usage."""
        import re
        
        lines = text.split('\n')
        fixed_lines = []
        in_table = False
        course_info_items = []
        collecting_course_info = False
        
        # Patterns for metadata that shouldn't be sections - use more flexible matching
        def is_metadata_section(stripped):
            """Check if a section line is metadata that shouldn't be a section."""
            if not stripped.startswith('\\section{'):
                return False
            content = stripped[9:-1] if stripped.endswith('}') else stripped[9:]  # Extract content between {}
            content_lower = content.lower()
            
            # Check various metadata patterns
            metadata_indicators = [
                'en.601', 'course code', 'fall 20', 'spring 20', 'summer 20',
                '@', 'email', 'instructor', 'professor', 'university',
                'slides are from', 'acknowledgment', 'institution',
                'course information', 'semester', 'name:', 'email:',
                'title:', 'topic:', 'key-value stores',  # This is a topic, not metadata
            ]
            
            # Special case: if it's just a course code pattern
            if re.match(r'EN\.\d+', content, re.IGNORECASE):
                return True
            
            # Check if it contains metadata indicators
            for indicator in metadata_indicators:
                if indicator in content_lower:
                    # But exclude if it's a real topic like "Key-value Stores" as a section title
                    if 'key-value' in content_lower and len(content.split()) <= 3:
                        return False
                    return True
            
            # Check if it's very short (likely metadata)
            if len(content.strip()) < 30 and not any(c.islower() for c in content if c.isalpha()):
                return True
                
            return False
        
        # Patterns for table rows that shouldn't be sections
        table_row_pattern = r'^\\section\{\|.*\|\}'
        table_separator_pattern = r'^\\section\{\|.*-+.*\|\}'
        
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            
            # Check if this is a table row being used as a section
            if re.match(table_row_pattern, stripped) or re.match(table_separator_pattern, stripped):
                # Extract table content
                content = re.sub(r'^\\section\{', '', stripped)
                content = re.sub(r'\}$', '', content)
                # Remove markdown formatting
                content = re.sub(r'\*\*', '', content)
                
                if not in_table:
                    # Start a new table - determine columns from first row
                    num_cols = content.count('|') - 1
                    if num_cols > 0:
                        col_spec = '|' + 'l|' * num_cols
                        fixed_lines.append(f'\\section{{Failure Detectors}}')
                        fixed_lines.append('')
                        fixed_lines.append(f'\\begin{{tabular}}{{{col_spec}}}')
                        fixed_lines.append('\\hline')
                        in_table = True
                
                # Convert to LaTeX table row
                if re.match(table_separator_pattern, stripped):
                    fixed_lines.append('\\hline')
                else:
                    # Split by | and clean up
                    cells = [c.strip() for c in content.split('|') if c.strip()]
                    if cells:
                        # Format cells, handling math notation
                        formatted_cells = []
                        for cell in cells:
                            # Check if cell contains O() notation (should be math)
                            if 'O(' in cell or 'O(' in cell:
                                cell = cell.replace('O(', '$O(').replace(')', ')$')
                            formatted_cells.append(cell)
                        fixed_lines.append(' & '.join(formatted_cells) + ' \\\\')
                        fixed_lines.append('\\hline')
                
                i += 1
                continue
            
            # Check if this is metadata that shouldn't be a section
            if is_metadata_section(stripped):
                # Extract content
                content = re.sub(r'^\\section\{', '', stripped)
                content = re.sub(r'\}$', '', content)
                # Remove markdown formatting and clean up
                content = re.sub(r'\*\*', '', content)
                content = re.sub(r'^- ', '', content)  # Remove leading dash
                content = re.sub(r'^.*?: ', '', content)  # Remove labels like "Course Code:"
                if content.strip():
                    course_info_items.append(content.strip())
                i += 1
                continue
            
            # If we were collecting course info and hit a real section, add course info section
            if course_info_items and stripped.startswith('\\section{') and not is_metadata_section(stripped):
                if not any('Course Information' in l for l in fixed_lines[-20:]):
                    # Find where to insert (after \newpage, before first real section)
                    insert_pos = len(fixed_lines)
                    for j in range(len(fixed_lines) - 1, max(0, len(fixed_lines) - 20), -1):
                        if '\\newpage' in fixed_lines[j]:
                            insert_pos = j + 1
                            break
                    
                    fixed_lines.insert(insert_pos, '\\section{Course Information}')
                    fixed_lines.insert(insert_pos + 1, '')
                    for info in course_info_items:
                        fixed_lines.insert(insert_pos + 2, f'\\textbf{{{info.split(":")[0] if ":" in info else info}}}: {info.split(":")[1] if ":" in info and len(info.split(":")) > 1 else ""}')
                    fixed_lines.insert(insert_pos + 2 + len(course_info_items), '')
                    course_info_items = []
            
            # Close table if we hit a real section
            if in_table and stripped.startswith('\\section{') and not re.match(table_row_pattern, stripped) and not re.match(table_separator_pattern, stripped):
                fixed_lines.append('\\end{tabular}')
                fixed_lines.append('')
                in_table = False
            
            fixed_lines.append(line)
            i += 1
        
        # Close any open table
        if in_table:
            fixed_lines.append('\\end{tabular}')
            fixed_lines.append('')
        
        # Add course info if we still have it at the end
        if course_info_items:
            # Find insertion point after \newpage
            insert_pos = len(fixed_lines)
            for j in range(len(fixed_lines) - 1, max(0, len(fixed_lines) - 20), -1):
                if '\\newpage' in fixed_lines[j]:
                    insert_pos = j + 1
                    break
            
            fixed_lines.insert(insert_pos, '\\section{Course Information}')
            fixed_lines.insert(insert_pos + 1, '')
            for info in course_info_items:
                if ':' in info:
                    parts = info.split(':', 1)
                    fixed_lines.insert(insert_pos + 2, f'\\textbf{{{parts[0].strip()}}}: {parts[1].strip()}')
                else:
                    fixed_lines.insert(insert_pos + 2, info)
            fixed_lines.insert(insert_pos + 2 + len(course_info_items), '')
        
        # Remove empty "Content" section if it's empty
        result = '\n'.join(fixed_lines)
        result = re.sub(r'\\section\{Content\}\s*\n\s*\n', '', result)
        
        return result
    
    def _truncate_to_page_budget(
        self,
        latex_doc: str,
        max_pages: int,
        lines_per_page: int = 80,  # Conservative estimate for two-column layout with compact spacing
    ) -> str:
        """
        Heuristically truncate the LaTeX body so it does not exceed an
        approximate page budget, based on non-empty line count in the
        two-column template.
        
        - Only touches content between \\begin{multicols}{2} and \\end{multicols}
        - Tries to keep LaTeX valid by closing any open environments
        """
        import re
        
        if max_pages <= 0:
            return latex_doc
        
        lines = latex_doc.split('\n')
        
        # Locate multicol environment
        begin_idx = None
        end_idx = None
        for i, line in enumerate(lines):
            if '\\begin{multicols}' in line:
                begin_idx = i
            if '\\end{multicols}' in line:
                end_idx = i
                break
        
        # If we can't find the multicol block, just return as-is
        if begin_idx is None or end_idx is None or end_idx <= begin_idx:
            return latex_doc
        
        pre = lines[: begin_idx + 1]          # includes \begin{multicols}
        body = lines[begin_idx + 1 : end_idx]
        post = lines[end_idx:]                # includes \end{multicols}, \end{document}, etc.
        
        allowed_lines = max_pages * lines_per_page
        
        truncated_body: list[str] = []
        env_stack: list[str] = []
        non_empty_count = 0
        
        # Simple patterns for environments we care about
        begin_pattern = re.compile(r'\\begin\{([a-zA-Z*]+)\}')
        end_pattern = re.compile(r'\\end\{([a-zA-Z*]+)\}')
        
        for line in body:
            stripped = line.strip()
            
            # Estimate content density with non-empty lines only
            if stripped:
                non_empty_count += 1
            
            if non_empty_count > allowed_lines:
                # We stop here; don't add this line
                break
            
            # Track environments before we hit the budget
            for m in begin_pattern.finditer(line):
                env = m.group(1)
                # Ignore top-level/document stuff just in case
                if env not in ('document', 'multicols'):
                    env_stack.append(env)
            
            for m in end_pattern.finditer(line):
                env = m.group(1)
                if env in env_stack:
                    # Pop the last matching env (LIFO)
                    # In simple cases this will be correct
                    for idx in range(len(env_stack) - 1, -1, -1):
                        if env_stack[idx] == env:
                            env_stack.pop(idx)
                            break
            
            truncated_body.append(line)
        
        # Close any still-open environments to keep LaTeX valid
        for env in reversed(env_stack):
            truncated_body.append(f'\\end{{{env}}}')
        
        new_lines = pre + truncated_body + post
        return '\n'.join(new_lines)
    
    def _clean_and_normalize_tables(self, latex_doc: str) -> str:
        """
        Convert any tables to bullet lists for more compact output.
        Tables waste space in two-column layouts - bullet lists are more efficient.
        """
        import re
        
        result = latex_doc
        
        # Pattern to find all table environments (with optional preceding formatting)
        table_pattern = re.compile(
            r'(\\renewcommand\{\\arraystretch\}[^\n]*\n)?'
            r'(\\setlength\{\\tabcolsep\}[^\n]*\n)?'
            r'(\\footnotesize\s*\n)?'
            r'(\\begin\{adjustbox\}[^\n]*\n)?'
            r'\\begin\{(tabularx|tabular)\}'
            r'(?:\{[^}]*\})?'  # optional width for tabularx
            r'\{[^}]*\}'       # column spec
            r'(.*?)'
            r'\\end\{(?:tabularx|tabular)\}'
            r'(\n?\\end\{adjustbox\})?',
            re.DOTALL
        )
        
        def table_to_list(match: re.Match) -> str:
            """Convert a table to a bullet list."""
            body = match.group(6)  # Table body content
            
            # Parse rows from table body
            rows = []
            header_row = None
            
            for line in body.split('\n'):
                stripped = line.strip()
                if not stripped or stripped == '\\hline':
                    continue
                if '&' in stripped:
                    # Remove \\ and split by &
                    row_content = stripped.replace('\\\\', '').strip()
                    cells = [c.strip() for c in row_content.split('&')]
                    # Clean up LaTeX commands in cells
                    cleaned_cells = []
                    for cell in cells:
                        # Remove \textbf{} wrapper but keep content
                        cell = re.sub(r'\\textbf\{([^}]*)\}', r'\1', cell)
                        cell = cell.strip()
                        if cell:
                            cleaned_cells.append(cell)
                    if cleaned_cells:
                        if header_row is None:
                            header_row = cleaned_cells
                        else:
                            rows.append(cleaned_cells)
            
            if not rows and not header_row:
                return ''  # Empty table, remove entirely
            
            # Convert to bullet list format
            list_items = []
            
            if header_row and rows:
                # Table with header - format as "Label: value1, value2, ..."
                for row in rows:
                    if len(row) >= 1:
                        label = row[0]
                        if len(row) > 1 and len(header_row) > 1:
                            # Format with header labels
                            parts = []
                            for i, cell in enumerate(row[1:], 1):
                                if i < len(header_row) and cell:
                                    parts.append(f"{header_row[i]}: {cell}")
                            if parts:
                                list_items.append(f'\\item \\textbf{{{label}}}: {", ".join(parts)}')
                            else:
                                list_items.append(f'\\item \\textbf{{{label}}}')
                        else:
                            list_items.append(f'\\item \\textbf{{{label}}}')
            elif header_row:
                # Just header row - list each item
                for item in header_row:
                    if item:
                        list_items.append(f'\\item {item}')
            
            if list_items:
                return '\\begin{itemize}\n' + '\n'.join(list_items) + '\n\\end{itemize}'
            return ''
        
        result = table_pattern.sub(table_to_list, result)
        
        # Clean up any empty lines left behind
        result = re.sub(r'\n{3,}', '\n\n', result)
        
        return result
    

    def _clean_ai_artifacts(self, text: str) -> str:
        """Remove AI-generated meta-commentary and conversational text."""
        import re
        
        skip_indicators = [
            "i'm unable to",
            "i'm unable to extract",
            "unable to extract text",
            "unable to extract content",
            "if you need further assistance",
            "let me know if you have",
            "let me know how you'd like",
            "feel free to ask",
            "i hope this helps",
            "i can help",
            "i can help summarize",
            "i can help explain",
            "here is the extracted",
            "here's the extracted",
            "here is the extracted text",
            "here's the extracted content",
            "this is a comprehensive extraction",
            "if you describe the content",
            "if you describe",
            "provide specific details",
            "share specific details",
            "generated by",
            "created using",
            "this document was",
            "disclaimer",
            "note: this",
            "however, if you",
            "however, if you describe",
        ]
        
        # Split into lines first for line-level filtering
        lines = text.split('\n')
        filtered_lines = []
        
        for line in lines:
            line_lower = line.lower().strip()
            
            # Skip entire lines that are clearly AI meta-commentary
            if any(indicator in line_lower for indicator in skip_indicators):
                # But keep it if it's part of actual technical content
                if not any(phrase in line_lower for phrase in [
                    'if you need to', 'if you need a', 'if you need the', 
                    'if you need an', 'if you need this', 'if you need that'
                ]):
                    continue  # Skip this line
            
            # Also check for sentences within the line
            # Split by sentence boundaries
            sentences = re.split(r'([.!?]\s*)', line)
            cleaned_sentences = []
            
            for i in range(0, len(sentences), 2):
                if i >= len(sentences):
                    break
                sentence = sentences[i]
                punct = sentences[i + 1] if i + 1 < len(sentences) else ''
                
                sentence_lower = sentence.lower().strip()
                # Skip sentences that contain AI meta-commentary
                if any(indicator in sentence_lower for indicator in skip_indicators):
                    # But keep it if it's part of actual technical content
                    if not any(phrase in sentence_lower for phrase in [
                        'if you need to', 'if you need a', 'if you need the', 
                        'if you need an', 'if you need this', 'if you need that'
                    ]):
                        continue  # Skip this sentence
                
                cleaned_sentences.append(sentence + punct)
            
            cleaned_line = ''.join(cleaned_sentences)
            if cleaned_line.strip():  # Only add non-empty lines
                filtered_lines.append(cleaned_line)
        
        # Remove duplicate consecutive empty lines
        result_lines = []
        prev_empty = False
        for line in filtered_lines:
            is_empty = not line.strip()
            if is_empty and prev_empty:
                continue
            prev_empty = is_empty
            result_lines.append(line)
        
        return '\n'.join(result_lines)
    
    def _remove_section_tabs(self, text: str) -> str:
        """Remove leading tabs from section commands (\\section{}, \\subsection{}, \\subsubsection{})."""
        import re
        lines = text.split('\n')
        cleaned_lines = []
        
        for line in lines:
            # Check if line starts with tabs followed by a section command
            if re.match(r'^\t+\\(section|subsection|subsubsection)\{', line):
                # Remove leading tabs
                cleaned_line = line.lstrip('\t')
                cleaned_lines.append(cleaned_line)
            else:
                cleaned_lines.append(line)
        
        return '\n'.join(cleaned_lines)
    
    def _apply_fancy_header_template(self, latex_doc: str, title: str) -> str:
        """Apply the fancy header template format to the LaTeX document."""
        import re
        
        # Extract course title from title (try to find course code or use title)
        course_title = "Course Title"
        if "Cloud Computing" in title:
            course_title = "Cloud Computing"
        elif "EN.601" in title or "EN.601" in latex_doc:
            # Try to extract course code
            match = re.search(r'EN\.\d+[^}]*', latex_doc)
            if match:
                course_title = match.group(0).split('|')[0].strip() if '|' in match.group(0) else match.group(0).strip()
            else:
                course_title = "Cloud Computing"
        elif "Calculus" in title:
            course_title = "Calculus"
        else:
            # Use first part of title as course title
            course_title = title.split('-')[0].split('|')[0].strip() if '-' in title or '|' in title else title[:30]
        
        # Remove \maketitle, \title, \author, \date commands
        latex_doc = re.sub(r'\\maketitle\s*', '', latex_doc, flags=re.MULTILINE)
        latex_doc = re.sub(r'\\title\{[^}]*\}\s*', '', latex_doc, flags=re.MULTILINE)
        latex_doc = re.sub(r'\\author\{[^}]*\}\s*', '', latex_doc, flags=re.MULTILINE)
        latex_doc = re.sub(r'\\date\{[^}]*\}\s*', '', latex_doc, flags=re.MULTILINE)
        
        # Check if fancy header already exists
        if '\\usepackage{fancyhdr}' in latex_doc and '\\lhead' in latex_doc:
            # Already has fancy header, just ensure format is correct
            return latex_doc
        
        # Rebuild the document with the template
        lines = latex_doc.split('\n')
        new_lines = []
        i = 0
        found_documentclass = False
        found_begin_document = False
        
        # Process line by line
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            
            # Find \documentclass
            if stripped.startswith('\\documentclass'):
                found_documentclass = True
                # Keep documentclass but remove [12pt] or other options to match template
                if '[' in stripped and ']' in stripped:
                    # Extract just the class name
                    doc_class = re.search(r'\\documentclass\[[^\]]*\]\{([^}]+)\}', stripped)
                    if doc_class:
                        new_lines.append('\\documentclass{article}')
                    else:
                        new_lines.append('\\documentclass{article}')
                else:
                    new_lines.append('\\documentclass{article}')
                i += 1
                continue
            
            # Skip old packages and settings that we'll replace
            if found_documentclass and not found_begin_document:
                if (stripped.startswith('\\usepackage') or 
                    stripped.startswith('\\geometry') or
                    stripped.startswith('\\setstretch') or
                    stripped.startswith('\\title') or
                    stripped.startswith('\\author') or
                    stripped.startswith('\\date') or
                    stripped == ''):
                    i += 1
                    continue
                
                # When we hit \begin{document}, insert template before it
                if stripped.startswith('\\begin{{document}}'):
                    # Insert template packages and fancy header
                    new_lines.append('\\usepackage{graphicx}')
                    new_lines.append('\\usepackage{amsmath, amssymb}')
                    new_lines.append('\\usepackage{geometry}')
                    new_lines.append('\\geometry{margin=0.75in}')
                    new_lines.append('\\usepackage{fancyhdr}')
                    new_lines.append('\\usepackage{multicol}')
                    new_lines.append('\\usepackage{titlesec}')
                    new_lines.append('\\usepackage{tabularx}')
                    new_lines.append('\\usepackage{adjustbox}')
                    new_lines.append('\\usepackage{array}')
                    new_lines.append('\\newcolumntype{Y}{>{\\raggedright\\arraybackslash}X}')
                    new_lines.append('\\setlength{\\columnsep}{0.3in}')
                    new_lines.append('\\pagestyle{fancy}')
                    new_lines.append('\\renewcommand{\\headrulewidth}{1pt}')
                    new_lines.append(f'\\lhead{{\\textbf{{{course_title}}}}}')
                    new_lines.append('\\chead{}')
                    # Escape document title for LaTeX
                    escaped_title = (title
                                   .replace('&', '\\&')
                                   .replace('%', '\\%')
                                   .replace('$', '\\$')
                                   .replace('#', '\\#')
                                   .replace('^', '\\textasciicircum{}')
                                   .replace('_', '\\_')
                                   .replace('{', '\\{')
                                   .replace('}', '\\}'))
                    new_lines.append(f'\\rhead{{\\textbf{{{escaped_title}}}}}')
                    new_lines.append('\\cfoot{\\thepage}')
                    new_lines.append('% Compact spacing for maximum content density')
                    new_lines.append('\\setlength{\\parskip}{0.1em}')
                    new_lines.append('\\setlength{\\parsep}{0.05em}')
                    new_lines.append('\\setlength{\\itemsep}{0.05em}')
                    new_lines.append('\\setlength{\\topsep}{0.1em}')
                    new_lines.append('\\setlength{\\partopsep}{0pt}')
                    new_lines.append('\\titlespacing*{\\section}{0pt}{0.1em}{0.1em}')
                    new_lines.append('\\titlespacing*{\\subsection}{0pt}{0.1em}{0.08em}')
                    new_lines.append('\\titlespacing*{\\subsubsection}{0pt}{0.08em}{0.05em}')
                    new_lines.append('% Ensure sections start at left margin with no indentation')
                    new_lines.append('\\titleformat{\\section}{\\normalfont\\Large\\bfseries}{}{0pt}{\\leftskip=0pt\\rightskip=0pt}')
                    new_lines.append('\\titleformat{\\subsection}{\\normalfont\\large\\bfseries}{}{0pt}{\\leftskip=0pt\\rightskip=0pt}')
                    new_lines.append('\\titleformat{\\subsubsection}{\\normalfont\\normalsize\\bfseries}{}{0pt}{\\leftskip=0pt\\rightskip=0pt}')
                    new_lines.append('\\setlength{\\parindent}{0pt}')
                    new_lines.append('\\setlength{\\leftmargini}{0pt}')
                    new_lines.append('\\setlength{\\leftmarginii}{0pt}')
                    new_lines.append('\\setlength{\\leftmarginiii}{0pt}')
                    new_lines.append('\\begin{{document}}')
                    new_lines.append('\\begin{multicols}{2}')
                    found_begin_document = True
                    i += 1
                    continue
            
            # Keep all other lines
            new_lines.append(line)
            i += 1
        
        result = '\n'.join(new_lines)
        
        # Ensure \begin{document} is followed by \begin{multicols}{2} if not already present
        if '\\begin{multicols}' not in result:
            result = re.sub(
                r'\\begin\{document\}',
                '\\begin{{document}}\n\\begin{multicols}{2}',
                result,
                flags=re.MULTILINE
            )
        
        # Ensure \end{document} is preceded by \end{multicols} if not already present
        if '\\end{multicols}' not in result:
            result = re.sub(
                r'\\end\{document\}',
                '\\end{multicols}\n\\end{{document}}',
                result,
                flags=re.MULTILINE
            )
        
        # Ensure \begin{document} is followed by content, not \maketitle
        result = re.sub(r'\\begin\{document\}\s*\\maketitle\s*', '\\begin{{document}}\n\\begin{multicols}{2}\n\n', result, flags=re.MULTILINE)
        result = re.sub(r'\\begin\{document\}\s*\n\s*\n\s*\n+', '\\begin{{document}}\n\\begin{multicols}{2}\n\n', result, flags=re.MULTILINE)
        
        return result

    def generate_practice_questions(self, content: str, num_questions: int = 25) -> List[Dict]:
        """
        Generate comprehensive practice questions from content.
        Includes both multiple-choice and short-answer questions.
        
        Args:
            content: Text content from LucidNotes
            num_questions: Total number of questions to generate (default: 25)
            
        Returns:
            List of question dictionaries with type, question, and answer info
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            # Use more content for comprehensive questions (keep first 12000 chars)
            content_for_questions = content[:12000] if len(content) > 12000 else content
            
            # Calculate mix: ~60% multiple choice, ~40% short answer
            num_mc = int(num_questions * 0.6)
            num_short = num_questions - num_mc
            
            prompt = f"""Generate {num_questions} comprehensive practice questions based on the following study material content.

Content:
{content_for_questions}

Requirements:
1. Create {num_mc} multiple-choice questions and {num_short} short-answer questions
2. Questions should comprehensively cover ALL major topics, concepts, and themes from the content
3. Multiple-choice questions:
   - Each should have exactly 4 answer options (A, B, C, D)
   - Mark the correct answer clearly
   - Vary in difficulty (easy, medium, challenging)
   - Test definitions, relationships, applications, and conceptual understanding
4. Short-answer questions:
   - Should require 2-4 sentence answers
   - Test deeper understanding, explanations, comparisons, and analysis
   - Should cover different aspects than the multiple-choice questions
5. Ensure questions cover the ENTIRE content comprehensively - don't focus on just one section
6. Mix question types throughout (don't group all MC together)

Output format (JSON array):
[
  {{
    "type": "multiple_choice",
    "question": "Question text here?",
    "options": ["Option A", "Option B", "Option C", "Option D"],
    "correct_answer": 0
  }},
  {{
    "type": "short_answer",
    "question": "Explain or describe...",
    "sample_answer": "A good answer would include..."
  }},
  ...
]

Where:
- type is either "multiple_choice" or "short_answer"
- For multiple_choice: correct_answer is the index (0-3) of the correct option
- For short_answer: sample_answer provides guidance on what a good answer should include
Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating comprehensive practice questions for students. Generate high-quality questions that thoroughly test understanding across all topics in the material."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=8000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response (remove markdown code blocks if present)
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            # Parse JSON
            questions = json.loads(response_text)
            
            # Validate questions structure
            validated_questions = []
            for q in questions:
                if not isinstance(q, dict) or "type" not in q or "question" not in q:
                    continue
                
                q_type = q.get("type")
                if q_type == "multiple_choice":
                    if "options" in q and "correct_answer" in q:
                        if len(q["options"]) == 4 and 0 <= q["correct_answer"] < 4:
                            validated_questions.append(q)
                elif q_type == "short_answer":
                    if "sample_answer" in q:
                        validated_questions.append(q)
            
            if len(validated_questions) == 0:
                raise ValueError("No valid questions were generated")
            
            print(f"✓ Generated {len(validated_questions)} practice questions ({sum(1 for q in validated_questions if q.get('type') == 'multiple_choice')} MC, {sum(1 for q in validated_questions if q.get('type') == 'short_answer')} SA)")
            return validated_questions
            
        except json.JSONDecodeError as e:
            print(f"⚠ JSON decode error: {e}")
            print(f"Response text: {response_text[:500]}")
            raise ValueError(f"Failed to parse questions: {str(e)}")
        except Exception as e:
            print(f"⚠ Error generating practice questions: {e}")
            raise ValueError(f"Failed to generate practice questions: {str(e)}")

    def evaluate_short_answer(self, question: str, user_answer: str, content: str, sample_answer: str = None) -> Dict:
        """
        Evaluate a short answer response and provide AI feedback.
        
        Args:
            question: The question that was asked
            user_answer: The user's answer
            content: The original LucidNotes content for context
            sample_answer: Optional sample answer for guidance
            
        Returns:
            Dictionary with score, feedback, and suggestions
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            # Use gpt-4o-mini for evaluation (cost-effective and good quality for feedback)
            eval_model = 'gpt-4o-mini'
            
            # Truncate content if needed
            content_for_eval = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""You are an expert educator providing feedback on student answers. Evaluate the following short-answer response.

Question: {question}

Student's Answer: {user_answer}

Study Material Context:
{content_for_eval}

{f'Sample Answer (for reference): {sample_answer}' if sample_answer else ''}

Provide comprehensive feedback:
1. Assess accuracy and completeness (0-100 score)
2. Identify what the student got right
3. Point out any misconceptions or gaps
4. Provide constructive feedback
5. Suggest improvements or additional points to consider
6. Expand on the topic to help the student gain deeper understanding (even beyond what's in the study material if relevant)

Output format (JSON):
{{
    "score": 85,
    "feedback": "Your answer correctly identifies... However, you missed...",
    "strengths": ["Point 1", "Point 2"],
    "improvements": ["Suggestion 1", "Suggestion 2"],
    "deeper_insights": "Additional context and deeper understanding..."
}}

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=eval_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator providing detailed, constructive feedback on student answers. Help students understand not just what they got right or wrong, but why, and help them develop deeper understanding."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=1500,
                temperature=0.3
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            # Parse JSON
            evaluation = json.loads(response_text)
            
            # Validate structure
            if not isinstance(evaluation, dict):
                raise ValueError("Invalid evaluation format")
            
            # Ensure required fields
            if "score" not in evaluation:
                evaluation["score"] = 0
            if "feedback" not in evaluation:
                evaluation["feedback"] = "Unable to provide feedback."
            
            print(f"✓ Evaluated short answer (score: {evaluation.get('score', 0)})")
            return evaluation
            
        except json.JSONDecodeError as e:
            print(f"⚠ JSON decode error in evaluation: {e}")
            return {
                "score": 0,
                "feedback": "Unable to evaluate answer. Please try again.",
                "strengths": [],
                "improvements": [],
                "deeper_insights": ""
            }
        except Exception as e:
            print(f"⚠ Error evaluating short answer: {e}")
            return {
                "score": 0,
                "feedback": f"Error evaluating answer: {str(e)}",
                "strengths": [],
                "improvements": [],
                "deeper_insights": ""
            }

    def generate_fill_blank_questions(self, content: str, num_questions: int = 10) -> List[Dict]:
        """
        Generate fill-in-the-blank questions from content.
        
        Args:
            content: Text content to generate questions from
            num_questions: Number of questions to generate
            
        Returns:
            List of question dictionaries with structure: {"question": str, "answer": str, "hint": str, "difficulty": str}
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_questions = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Generate {num_questions} fill-in-the-blank questions based on the following study material.

Content:
{content_for_questions}

Requirements:
1. Create meaningful fill-in-the-blank questions that test understanding of key concepts
2. Each question should have ONE blank (use _____ or [blank])
3. Provide the correct answer
4. Include a helpful hint that guides without giving away the answer
5. Mark difficulty level: "easy", "medium", or "hard"
6. Focus on important terms, concepts, definitions, and relationships
7. Ensure blanks test understanding, not just memorization

Output format (JSON array):
[
  {{
    "question": "The process of _____ involves converting energy from one form to another.",
    "answer": "photosynthesis",
    "hint": "This process occurs in plants and requires sunlight.",
    "difficulty": "medium"
  }},
  ...
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating fill-in-the-blank questions that test conceptual understanding."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            questions = json.loads(response_text)
            
            # Validate and add type
            validated_questions = []
            for q in questions:
                if isinstance(q, dict) and "question" in q and "answer" in q:
                    q["type"] = "fill_blank"
                    if "hint" not in q:
                        q["hint"] = ""
                    if "difficulty" not in q:
                        q["difficulty"] = "medium"
                    validated_questions.append(q)
            
            print(f"✓ Generated {len(validated_questions)} fill-in-the-blank questions")
            return validated_questions
            
        except Exception as e:
            print(f"⚠ Error generating fill-in-the-blank questions: {e}")
            raise ValueError(f"Failed to generate fill-in-the-blank questions: {str(e)}")

    def generate_true_false_questions(self, content: str, num_questions: int = 10) -> List[Dict]:
        """
        Generate true/false questions from content.
        
        Args:
            content: Text content to generate questions from
            num_questions: Number of questions to generate
            
        Returns:
            List of question dictionaries with structure: {"statement": str, "correct": bool, "explanation": str}
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_questions = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Generate {num_questions} true/false questions based on the following study material.

Content:
{content_for_questions}

Requirements:
1. Create statements that test understanding, not just recall
2. Mix true and false statements (aim for roughly 50/50)
3. False statements should be plausible but incorrect (test understanding of misconceptions)
4. Each statement should be clear and unambiguous
5. Provide detailed explanations for why each statement is true or false
6. Focus on important concepts, relationships, and applications

Output format (JSON array):
[
  {{
    "statement": "Photosynthesis occurs only in plants.",
    "correct": false,
    "explanation": "Photosynthesis also occurs in some bacteria and algae, not just plants."
  }},
  ...
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating true/false questions that test deep understanding."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            questions = json.loads(response_text)
            
            # Validate and add type
            validated_questions = []
            for q in questions:
                if isinstance(q, dict) and "statement" in q and "correct" in q:
                    q["type"] = "true_false"
                    if "explanation" not in q:
                        q["explanation"] = ""
                    validated_questions.append(q)
            
            print(f"✓ Generated {len(validated_questions)} true/false questions")
            return validated_questions
            
        except Exception as e:
            print(f"⚠ Error generating true/false questions: {e}")
            raise ValueError(f"Failed to generate true/false questions: {str(e)}")

    def generate_matching_questions(self, content: str, num_pairs: int = 5) -> List[Dict]:
        """
        Generate matching questions from content.
        
        Args:
            content: Text content to generate questions from
            num_pairs: Number of matching pairs to create
            
        Returns:
            List of question dictionaries with structure: {"left_items": List[str], "right_items": List[str], "matches": Dict[int, int]}
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_questions = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Generate {num_pairs} matching pairs based on the following study material.

Content:
{content_for_questions}

Requirements:
1. Create {num_pairs} pairs of related items (concept-definition, term-example, cause-effect, etc.)
2. Create two lists: left_items and right_items
3. Each list should have {num_pairs} items
4. Provide the correct matches as a mapping (left index to right index)
5. All items must come from the content
6. Mix different types of relationships (definitions, examples, applications, etc.)

Output format (JSON):
{{
  "left_items": ["Term 1", "Term 2", "Term 3", "Term 4", "Term 5"],
  "right_items": ["Definition A", "Definition B", "Definition C", "Definition D", "Definition E"],
  "matches": {{"0": 2, "1": 0, "2": 4, "3": 1, "4": 3}}
}}

Where matches maps left index to right index (0-based).

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating matching questions that test understanding of relationships."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=3000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            result = json.loads(response_text)
            
            # Validate structure
            if not isinstance(result, dict):
                raise ValueError("Invalid matching question format")
            
            if "left_items" not in result or "right_items" not in result or "matches" not in result:
                raise ValueError("Missing required fields in matching question")
            
            if len(result["left_items"]) != num_pairs or len(result["right_items"]) != num_pairs:
                raise ValueError(f"Expected {num_pairs} items in each list")
            
            # Convert matches to integers
            matches = {}
            for k, v in result["matches"].items():
                matches[int(k)] = int(v)
            result["matches"] = matches
            result["type"] = "matching"
            
            print(f"✓ Generated matching question with {num_pairs} pairs")
            return [result]
            
        except Exception as e:
            print(f"⚠ Error generating matching questions: {e}")
            raise ValueError(f"Failed to generate matching questions: {str(e)}")

    def generate_essay_prompts(self, content: str, num_prompts: int = 5) -> List[Dict]:
        """
        Generate essay prompts from content.
        
        Args:
            content: Text content to generate prompts from
            num_prompts: Number of prompts to generate
            
        Returns:
            List of prompt dictionaries with structure: {"prompt": str, "rubric": Dict, "sample_points": List[str]}
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_questions = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Generate {num_prompts} essay prompts based on the following study material.

Content:
{content_for_questions}

Requirements:
1. Create prompts that require analysis, synthesis, evaluation, or critical thinking
2. Each prompt should require 2-4 paragraphs to answer well
3. Include a grading rubric with criteria (e.g., "Understanding", "Analysis", "Evidence", "Clarity")
4. Provide sample points that a good answer should include
5. Prompts should test deeper understanding, not just recall
6. Vary the types of prompts (compare/contrast, analyze, evaluate, explain, argue, etc.)

Output format (JSON array):
[
  {{
    "prompt": "Compare and contrast X and Y, discussing their similarities and key differences.",
    "rubric": {{
      "Understanding": "Demonstrates clear understanding of both concepts",
      "Analysis": "Provides thoughtful comparison with specific examples",
      "Evidence": "Uses relevant information from the material",
      "Clarity": "Well-organized and clearly written"
    }},
    "sample_points": [
      "Point 1 that should be included",
      "Point 2 that should be included",
      "Point 3 that should be included"
    ]
  }},
  ...
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating essay prompts that test higher-order thinking skills."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            prompts = json.loads(response_text)
            
            # Validate and add type
            validated_prompts = []
            for p in prompts:
                if isinstance(p, dict) and "prompt" in p:
                    p["type"] = "essay"
                    if "rubric" not in p:
                        p["rubric"] = {}
                    if "sample_points" not in p:
                        p["sample_points"] = []
                    validated_prompts.append(p)
            
            print(f"✓ Generated {len(validated_prompts)} essay prompts")
            return validated_prompts
            
        except Exception as e:
            print(f"⚠ Error generating essay prompts: {e}")
            raise ValueError(f"Failed to generate essay prompts: {str(e)}")

    def generate_diagram_labeling(self, content: str, images: List[str] = None) -> List[Dict]:
        """
        Generate diagram labeling questions (for future image support).
        
        Args:
            content: Text content to generate questions from
            images: List of image URLs or paths (optional, for future use)
            
        Returns:
            List of question dictionaries with structure: {"image_url": str, "labels": List[Dict], "correct_positions": Dict}
        """
        # Placeholder for future implementation
        # This will be implemented when image support is added
        return []

    def generate_concept_map(self, content: str) -> Dict:
        """
        Generate a concept map from content.
        
        Args:
            content: Text content to generate concept map from
            
        Returns:
            Dictionary with structure: {"nodes": List[Dict], "edges": List[Dict], "central_concept": str}
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_map = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Generate a concept map from the following study material.

Content:
{content_for_map}

Requirements:
1. Identify the central/main concept
2. Extract key concepts and their relationships
3. Create nodes (concepts) with labels and descriptions
4. Create edges (relationships) between concepts with labels
5. Organize concepts into categories when appropriate
6. Show hierarchical relationships and connections

Output format (JSON):
{{
  "central_concept": "Main topic or central idea",
  "nodes": [
    {{
      "id": "node1",
      "label": "Concept Name",
      "description": "Brief description of the concept",
      "category": "Category name (optional)"
    }},
    ...
  ],
  "edges": [
    {{
      "from": "node1",
      "to": "node2",
      "label": "Relationship type",
      "type": "relationship type (e.g., 'causes', 'includes', 'relates_to', 'example_of')"
    }},
    ...
  ]
}}

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating concept maps that visualize relationships between ideas."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            concept_map = json.loads(response_text)
            
            # Validate structure
            if not isinstance(concept_map, dict):
                raise ValueError("Invalid concept map format")
            
            if "nodes" not in concept_map:
                concept_map["nodes"] = []
            if "edges" not in concept_map:
                concept_map["edges"] = []
            if "central_concept" not in concept_map:
                concept_map["central_concept"] = ""
            
            print(f"✓ Generated concept map with {len(concept_map.get('nodes', []))} nodes and {len(concept_map.get('edges', []))} edges")
            return concept_map
            
        except Exception as e:
            print(f"⚠ Error generating concept map: {e}")
            raise ValueError(f"Failed to generate concept map: {str(e)}")

    def generate_comparison_table(self, content: str, topics: Optional[List[str]] = None) -> Dict:
        """
        Generate a comparison table from content.
        
        Args:
            content: Text content to generate comparison from
            topics: Optional list of topics to compare (if None, AI will suggest)
            
        Returns:
            Dictionary with structure: {"topics": List[str], "attributes": List[str], "data": Dict[str, Dict[str, str]]}
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_table = content[:10000] if len(content) > 10000 else content
            
            topics_text = ""
            if topics and len(topics) > 0:
                topics_text = f"\n\nTopics to compare: {', '.join(topics)}"
            else:
                topics_text = "\n\nYou should identify 2-4 key topics/concepts to compare from the content."
            
            prompt = f"""Generate a comparison table from the following study material.

Content:
{content_for_table}
{topics_text}

Requirements:
1. Identify 2-4 topics/concepts to compare
2. Identify key attributes/dimensions for comparison
3. Fill in comparison data for each topic across each attribute
4. Ensure comparisons are meaningful and highlight differences and similarities

Output format (JSON):
{{
  "topics": ["Topic 1", "Topic 2", "Topic 3"],
  "attributes": ["Attribute 1", "Attribute 2", "Attribute 3", "Attribute 4"],
  "data": {{
    "Topic 1": {{
      "Attribute 1": "Value for Topic 1",
      "Attribute 2": "Value for Topic 1",
      "Attribute 3": "Value for Topic 1",
      "Attribute 4": "Value for Topic 1"
    }},
    "Topic 2": {{
      "Attribute 1": "Value for Topic 2",
      ...
    }},
    ...
  }}
}}

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating comparison tables that help students understand similarities and differences."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=3000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            table = json.loads(response_text)
            
            # Validate structure
            if not isinstance(table, dict):
                raise ValueError("Invalid comparison table format")
            
            if "topics" not in table:
                table["topics"] = []
            if "attributes" not in table:
                table["attributes"] = []
            if "data" not in table:
                table["data"] = {}
            
            print(f"✓ Generated comparison table with {len(table.get('topics', []))} topics and {len(table.get('attributes', []))} attributes")
            return table
            
        except Exception as e:
            print(f"⚠ Error generating comparison table: {e}")
            raise ValueError(f"Failed to generate comparison table: {str(e)}")

    def generate_timeline(self, content: str) -> List[Dict]:
        """
        Generate a timeline from content.
        
        Args:
            content: Text content to extract chronological events from
            
        Returns:
            List of event dictionaries with structure: [{"date": str, "event": str, "description": str, "significance": str}]
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_timeline = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Extract chronological events and create a timeline from the following study material.

Content:
{content_for_timeline}

Requirements:
1. Extract all chronological events, dates, or time-ordered information
2. For each event, provide:
   - Date or time period (use "Unknown" if not specified)
   - Event name/title
   - Description of what happened
   - Significance or importance
3. Sort events chronologically
4. Include as many relevant events as possible

Output format (JSON array):
[
  {{
    "date": "2020",
    "event": "Event Name",
    "description": "What happened",
    "significance": "Why it matters"
  }},
  ...
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating timelines that help students understand chronological sequences."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            events = json.loads(response_text)
            
            # Validate and sort by date
            validated_events = []
            for event in events:
                if isinstance(event, dict) and "event" in event:
                    if "date" not in event:
                        event["date"] = "Unknown"
                    if "description" not in event:
                        event["description"] = ""
                    if "significance" not in event:
                        event["significance"] = ""
                    validated_events.append(event)
            
            # Sort by date (simple string sort - could be improved)
            validated_events.sort(key=lambda x: x.get("date", "Unknown"))
            
            print(f"✓ Generated timeline with {len(validated_events)} events")
            return validated_events
            
        except Exception as e:
            print(f"⚠ Error generating timeline: {e}")
            raise ValueError(f"Failed to generate timeline: {str(e)}")

    def generate_formula_sheet(self, content: str) -> List[Dict]:
        """
        Generate a formula sheet from content.
        
        Args:
            content: Text content to extract formulas from
            
        Returns:
            List of formula dictionaries with structure: [{"formula": str, "name": str, "description": str, "variables": Dict, "example": str}]
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_formulas = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Extract mathematical and scientific formulas from the following study material.

Content:
{content_for_formulas}

Requirements:
1. Identify all formulas, equations, and mathematical relationships
2. For each formula, provide:
   - The formula itself (use LaTeX format when possible, e.g., E = mc^2 or \\frac{{a}}{{b}})
   - Name of the formula
   - Description of what it represents
   - Variables and their meanings
   - An example calculation or application
3. Include all relevant formulas, even if they appear multiple times

Output format (JSON array):
[
  {{
    "formula": "E = mc^2",
    "name": "Mass-Energy Equivalence",
    "description": "Relates energy to mass",
    "variables": {{
      "E": "Energy",
      "m": "Mass",
      "c": "Speed of light"
    }},
    "example": "If m = 1 kg and c = 3×10^8 m/s, then E = 9×10^16 J"
  }},
  ...
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator extracting and organizing formulas for study purposes."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            formulas = json.loads(response_text)
            
            # Validate structure
            validated_formulas = []
            for formula in formulas:
                if isinstance(formula, dict) and "formula" in formula:
                    if "name" not in formula:
                        formula["name"] = "Unnamed Formula"
                    if "description" not in formula:
                        formula["description"] = ""
                    if "variables" not in formula:
                        formula["variables"] = {}
                    if "example" not in formula:
                        formula["example"] = ""
                    validated_formulas.append(formula)
            
            print(f"✓ Generated formula sheet with {len(validated_formulas)} formulas")
            return validated_formulas
            
        except Exception as e:
            print(f"⚠ Error generating formula sheet: {e}")
            raise ValueError(f"Failed to generate formula sheet: {str(e)}")

    def extract_topics(self, content: str) -> List[str]:
        """
        Extract main topics/concepts from content.
        
        Args:
            content: Text content to extract topics from
            
        Returns:
            List of topic names
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_topics = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Extract the main topics and concepts from the following study material.

Content:
{content_for_topics}

Requirements:
1. Identify all major topics, themes, and concepts
2. List them as clear, concise topic names
3. Group related topics together
4. Return 5-15 topics depending on content length
5. Order by importance or appearance in content

Output format (JSON array):
[
  "Topic 1",
  "Topic 2",
  "Topic 3",
  ...
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator identifying key topics and concepts in study materials."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=2000,
                temperature=0.5
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            topics = json.loads(response_text)
            
            # Validate
            if not isinstance(topics, list):
                topics = []
            
            validated_topics = [str(t) for t in topics if t]
            
            print(f"✓ Extracted {len(validated_topics)} topics")
            return validated_topics
            
        except Exception as e:
            print(f"⚠ Error extracting topics: {e}")
            return []  # Return empty list on error rather than raising

    def generate_academic_draft(
        self,
        paper_type: str,
        topic: str,
        prompt: str,
        length: str,
        academic_level: str,
        additional_context: Optional[str] = None
    ) -> str:
        """
        Generate a first draft of an academic document.
        
        Args:
            paper_type: Type of document (essay, research_paper, etc.)
            topic: The topic/subject of the document
            prompt: Assignment instructions and requirements
            length: Target length (short, medium, long, extended)
            academic_level: Academic level (undergraduate, graduate, doctoral)
            additional_context: Optional additional context or requirements
            
        Returns:
            Complete first draft text
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        # Map length to word counts
        length_map = {
            "short": "500-750 words",
            "medium": "1000-1500 words",
            "long": "2000-3000 words",
            "extended": "4000-5000 words"
        }
        target_length = length_map.get(length, "1000-1500 words")
        
        # Map paper types to descriptions
        type_descriptions = {
            "essay": "academic essay",
            "research_paper": "research paper",
            "literature_review": "literature review",
            "case_study": "case study analysis",
            "report": "academic report",
            "analysis": "analytical paper",
            "reflection": "reflection paper"
        }
        paper_description = type_descriptions.get(paper_type, "academic document")
        
        system_prompt = f"""You are an expert academic writer and educator helping students create first drafts of academic documents. Your role is to generate comprehensive, well-structured first drafts that serve as starting points for revision and personalization.

CRITICAL GUIDELINES:
1. Generate a COMPLETE first draft - include introduction, body paragraphs/sections, and conclusion
2. Write at the {academic_level} academic level with appropriate complexity and depth
3. Target approximately {target_length} in length
4. Use proper academic writing style, tone, and conventions
5. Include appropriate structure for a {paper_description}
6. Incorporate relevant concepts, arguments, and analysis related to the topic
7. Use proper citations format (use [Author, Year] style for now - students should add proper citations)
8. Write as a FIRST DRAFT that requires revision - it should be comprehensive but clearly needs student input
9. Include placeholders or notes where students should add their own analysis, examples, or personal insights
10. Make it clear this is a draft by including some areas that need development or refinement

The draft should be substantive and complete enough to be useful, but structured in a way that encourages the student to revise, personalize, and enhance it with their own critical thinking and voice."""

        user_prompt = f"""Generate a complete first draft of a {paper_description} on the following topic:

Topic: {topic}

Assignment Instructions/Requirements:
{prompt}

{f'Additional Context: {additional_context}' if additional_context else ''}

Requirements:
- Academic Level: {academic_level}
- Target Length: {target_length}
- Document Type: {paper_description}

Generate a complete, well-structured first draft in LaTeX format that:
1. Addresses the assignment requirements comprehensively
2. Includes proper introduction, body, and conclusion
3. Demonstrates understanding of the topic
4. Uses appropriate academic writing style
5. Includes analysis and critical thinking
6. Has clear structure and flow
7. Contains placeholders or notes indicating areas for student revision and personalization

OUTPUT FORMAT - Generate ONLY a complete LaTeX document with this structure:

\\documentclass[11pt,a4paper]{{article}}
\\usepackage[utf8]{{inputenc}}
\\usepackage[T1]{{fontenc}}
\\usepackage{{amsmath}}
\\usepackage{{amssymb}}
\\usepackage{{geometry}}
\\usepackage{{enumitem}}
\\usepackage{{hyperref}}
\\usepackage{{titlesec}}

\\geometry{{margin=1in}}

% Configure hyperref
\\hypersetup{{
    colorlinks=true,
    linkcolor=blue,
    filecolor=magenta,      
    urlcolor=cyan,
}}

\\title{{{topic}}}
\\author{{Student Name}}
\\date{{\\today}}

\\begin{{document}}

\\maketitle

[GENERATE COMPLETE ACADEMIC DRAFT HERE WITH PROPER LaTeX FORMATTING:
- Use \\section{{}} for main sections (Introduction, Body sections, Conclusion)
- Use \\subsection{{}} for subsections
- Use \\textbf{{}} for bold text (key terms, emphasis)
- Use \\textit{{}} for italic text (book titles, emphasis)
- Use proper paragraph breaks (blank lines between paragraphs)
- Use \\begin{{itemize}} and \\item for lists
- Use proper citations format: (Author, Year) or [Author, Year]
- Format quotes properly with quotation marks
- Use proper academic formatting throughout
- Ensure all content is properly formatted LaTeX]

\\end{{document}}

IMPORTANT: Generate the COMPLETE LaTeX document with proper academic formatting. Return ONLY the LaTeX code, no explanations or markdown."""

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_prompt
                    }
                ],
                max_tokens=8000,
                temperature=0.7
            )
            
            draft_content = response.choices[0].message.content.strip()
            
            # Clean up any AI artifacts
            draft_content = self._clean_ai_artifacts(draft_content)
            
            print(f"✓ Generated academic draft ({len(draft_content)} characters)")
            return draft_content
            
        except Exception as e:
            print(f"⚠ Error generating academic draft: {e}")
            raise ValueError(f"Failed to generate academic draft: {str(e)}")

    def generate_progressive_hints(self, question: str, answer: str, num_hints: int = 3) -> List[str]:
        """
        Generate progressive hints for a question.
        
        Args:
            question: The question being asked
            answer: The correct answer
            num_hints: Number of hints to generate (default 3)
            
        Returns:
            List of hints from most general to most specific
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            prompt = f"""Generate {num_hints} progressive hints for the following question. Hints should guide the student without giving away the answer.

Question: {question}
Correct Answer: {answer}

Requirements:
1. Generate {num_hints} hints
2. Start with the most general hint
3. Each subsequent hint should be more specific
4. The last hint should be very specific but still not give the answer directly
5. Hints should guide thinking, not just provide facts

Output format (JSON array):
[
  "Most general hint that guides thinking",
  "More specific hint",
  "Very specific hint (but not the answer)"
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator creating progressive hints that guide students to discover answers themselves."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=500,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            hints = json.loads(response_text)
            
            if not isinstance(hints, list):
                hints = [str(hints)]
            
            return hints[:num_hints]
            
        except Exception as e:
            print(f"⚠ Error generating hints: {e}")
            return []

    def get_related_concepts(self, current_concept: str, document_content: str) -> List[Dict]:
        """
        Find related concepts in the document content.
        
        Args:
            current_concept: The concept to find relations for
            document_content: The document content to search
            
        Returns:
            List of related concepts with relationships and relevance scores
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_search = document_content[:8000] if len(document_content) > 8000 else document_content
            
            prompt = f"""Find concepts related to "{current_concept}" in the following study material.

Current Concept: {current_concept}

Study Material:
{content_for_search}

Requirements:
1. Find 3-5 related concepts
2. Identify the type of relationship (e.g., "part_of", "causes", "example_of", "similar_to", "opposite_of")
3. Provide a relevance score (0.0 to 1.0)
4. Only include concepts that are actually in the material

Output format (JSON array):
[
  {{
    "concept": "Related Concept Name",
    "relationship": "Type of relationship",
    "relevance": 0.85
  }},
  ...
]

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert educator identifying relationships between concepts in study materials."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=1000,
                temperature=0.5
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            related = json.loads(response_text)
            
            if not isinstance(related, list):
                return []
            
            # Sort by relevance
            related.sort(key=lambda x: x.get("relevance", 0), reverse=True)
            
            return related[:5]
            
        except Exception as e:
            print(f"⚠ Error finding related concepts: {e}")
            return []

    def explain_concept(self, concept: str, document_content: str, difficulty_level: str = "intermediate") -> Dict:
        """
        Generate an explanation of a concept appropriate for the difficulty level.
        
        Args:
            concept: The concept to explain
            document_content: The document content for context
            difficulty_level: "beginner", "intermediate", or "advanced"
            
        Returns:
            Dictionary with explanation, examples, and analogies
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_explanation = document_content[:8000] if len(document_content) > 8000 else document_content
            
            prompt = f"""Explain the concept "{concept}" at a {difficulty_level} level based on the following study material.

Concept: {concept}
Difficulty Level: {difficulty_level}

Study Material:
{content_for_explanation}

Requirements:
1. Provide a clear explanation appropriate for {difficulty_level} level
2. Include 2-3 concrete examples
3. Provide 1-2 analogies to help understanding
4. Reference the study material when relevant

Output format (JSON):
{{
  "explanation": "Clear explanation of the concept...",
  "examples": [
    "Example 1",
    "Example 2"
  ],
  "analogies": [
    "Analogy 1"
  ]
}}

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": f"You are an expert educator explaining concepts at a {difficulty_level} level with clear examples and analogies."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=1500,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            explanation = json.loads(response_text)
            
            if not isinstance(explanation, dict):
                explanation = {"explanation": str(explanation), "examples": [], "analogies": []}
            
            return explanation
            
        except Exception as e:
            print(f"⚠ Error explaining concept: {e}")
            return {
                "explanation": f"Error explaining concept: {str(e)}",
                "examples": [],
                "analogies": []
            }

    def generate_educational_game(self, content: str, game_type: str, theme: Optional[str] = None) -> Dict:
        """
        Generate an educational game from content.
        
        Args:
            content: Text content to generate game from
            game_type: Type of game (trivia, escape_room, word_scramble, crossword, jeopardy, memory, story, rpg)
            theme: Optional theme for the game
            
        Returns:
            Dictionary with game data structure
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_game = content[:10000] if len(content) > 10000 else content
            
            game_prompts = {
                "trivia": f"""Generate a trivia game based on the following study material.

Content:
{content_for_game}

Requirements:
1. Create 3-5 categories
2. Generate 5 questions per category
3. Assign point values (100, 200, 300, 400, 500) based on difficulty
4. Include correct answers
5. Make it engaging and fun

Output format (JSON):
{{
  "title": "Game Title",
  "description": "Game description",
  "estimated_time": "15-20 minutes",
  "categories": [
    {{
      "name": "Category Name",
      "questions": [
        {{
          "question": "Question text?",
          "answer": "Correct answer",
          "points": 100,
          "difficulty": "easy"
        }},
        ...
      ]
    }},
    ...
  ],
  "scoring": {{
    "points_per_correct": 1,
    "bonus_round": false
  }}
}}

Return ONLY valid JSON, no other text.""",
                
                "escape_room": f"""Generate an escape room game based on the following study material.

Content:
{content_for_game}

Requirements:
1. Create a scenario/story
2. Generate 5-7 puzzles (questions) that unlock doors/items
3. Create a progression system (solve puzzle 1 to unlock puzzle 2)
4. Each puzzle should test understanding of the material
5. Include hints for each puzzle

Output format (JSON):
{{
  "title": "Escape Room Title",
  "scenario": "Story/scenario description",
  "estimated_time": "20-30 minutes",
  "puzzles": [
    {{
      "id": "puzzle1",
      "name": "Puzzle Name",
      "description": "What you need to solve",
      "question": "Question to answer",
      "answer": "Correct answer",
      "hint": "Helpful hint",
      "unlocks": ["puzzle2"]
    }},
    ...
  ],
  "unlock_chain": {{
    "puzzle1": [],
    "puzzle2": ["puzzle1"],
    ...
  }}
}}

Return ONLY valid JSON, no other text.""",
                
                "word_scramble": f"""Generate a word scramble game based on the following study material.

Content:
{content_for_game}

Requirements:
1. Extract 10-15 key terms
2. Scramble the letters of each term
3. Provide hints for each term
4. Include definitions

Output format (JSON):
{{
  "title": "Word Scramble Game",
  "description": "Unscramble the terms!",
  "estimated_time": "10-15 minutes",
  "terms": [
    {{
      "term": "Original Term",
      "scrambled": "Scrambled letters",
      "hint": "Helpful hint",
      "definition": "Term definition"
    }},
    ...
  ]
}}

Return ONLY valid JSON, no other text.""",
                
                "jeopardy": f"""Generate a Jeopardy-style game based on the following study material.

Content:
{content_for_game}

Requirements:
1. Create 5 categories
2. Generate questions with point values (100, 200, 300, 400, 500)
3. Format as answers (students provide questions)
4. Include correct responses

Output format (JSON):
{{
  "title": "Jeopardy Game",
  "description": "Jeopardy-style quiz",
  "estimated_time": "20-25 minutes",
  "categories": ["Category 1", "Category 2", "Category 3", "Category 4", "Category 5"],
  "questions": {{
    "Category 1": [
      {{
        "answer": "This is the answer (students provide question)",
        "question": "What is the correct question?",
        "points": 100
      }},
      ...
    ]}},
    ...
  }}
}}

Return ONLY valid JSON, no other text.""",
                
                "memory": f"""Generate a memory match game based on the following study material.

Content:
{content_for_game}

Requirements:
1. Extract 8-12 concept-definition pairs
2. Create card data for matching
3. Ensure all pairs are from the content

Output format (JSON):
{{
  "title": "Memory Match Game",
  "description": "Match concepts with definitions",
  "estimated_time": "10-15 minutes",
  "cards": [
    {{
      "id": "card1",
      "type": "concept",
      "content": "Concept name"
    }},
    {{
      "id": "card2",
      "type": "definition",
      "content": "Definition text"
    }},
    ...
  ],
  "pairs": {{
    "card1": "card2",
    ...
  }}
}}

Return ONLY valid JSON, no other text."""
            }
            
            if game_type not in game_prompts:
                raise ValueError(f"Unsupported game type: {game_type}")
            
            prompt = game_prompts[game_type]
            if theme:
                prompt = f"Theme: {theme}\n\n" + prompt
            
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": f"You are an expert game designer creating educational {game_type} games that make learning fun and engaging."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.8
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            game_data = json.loads(response_text)
            game_data["game_type"] = game_type
            if theme:
                game_data["theme"] = theme
            
            print(f"✓ Generated {game_type} game")
            return game_data
            
        except Exception as e:
            print(f"⚠ Error generating {game_type} game: {e}")
            raise ValueError(f"Failed to generate game: {str(e)}")

    def generate_interactive_story(self, content: str, genre: str = "adventure") -> Dict:
        """
        Generate an interactive story based on study material.
        
        Args:
            content: Text content to base story on
            genre: Story genre (sci-fi, fantasy, mystery, adventure, etc.)
            
        Returns:
            Dictionary with story structure, decisions, and endings
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        try:
            content_for_story = content[:10000] if len(content) > 10000 else content
            
            prompt = f"""Generate an interactive {genre} story based on the following study material.

Content:
{content_for_story}

Requirements:
1. Create an engaging story that incorporates concepts from the material
2. Include 3-5 decision points where choices require understanding concepts
3. Create branching narratives based on correct/incorrect answers
4. Include 2-3 different endings based on performance
5. Make learning fun through narrative

Output format (JSON):
{{
  "title": "Story Title",
  "genre": "{genre}",
  "description": "Story description",
  "estimated_time": "15-20 minutes",
  "story": {{
    "opening": "Opening narrative",
    "chapters": [
      {{
        "id": "chapter1",
        "text": "Chapter narrative",
        "decision_point": {{
          "question": "Decision question based on study material",
          "choices": [
            {{
              "text": "Choice 1",
              "correct": true,
              "consequence": "What happens if chosen"
            }},
            {{
              "text": "Choice 2",
              "correct": false,
              "consequence": "What happens if chosen"
            }}
          ]
        }},
        "next_chapter": "chapter2"
      }},
      ...
    ]
  }},
  "endings": [
    {{
      "id": "ending1",
      "title": "Ending Title",
      "text": "Ending narrative",
      "requires_performance": "high"
    }},
    ...
  ]
}}

Return ONLY valid JSON, no other text."""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": f"You are an expert storyteller creating interactive {genre} stories that teach through narrative."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_tokens=4000,
                temperature=0.8
            )
            
            response_text = response.choices[0].message.content.strip()
            
            # Clean up response
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            story = json.loads(response_text)
            story["type"] = "interactive_story"
            
            print(f"✓ Generated interactive {genre} story")
            return story
            
        except Exception as e:
            print(f"⚠ Error generating interactive story: {e}")
            raise ValueError(f"Failed to generate story: {str(e)}")

    def generate_themed_adventure(self, content: str, theme: str) -> Dict:
        """
        Generate a themed learning adventure.
        
        Args:
            content: Text content to base adventure on
            theme: Theme (sci-fi, fantasy, mystery, adventure, etc.)
            
        Returns:
            Dictionary with adventure structure and chapters
        """
        return self.generate_interactive_story(content, genre=theme)

    def chat_with_documents(
        self,
        user_question: str,
        document_content: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        context_aware: bool = True,
        current_topic: Optional[str] = None,
        current_question: Optional[str] = None
    ) -> Dict[str, str]:
        """
        Interactive chat with documents - answer questions based on document content.
        Enhanced with context-awareness, hints, and related concepts.
        
        Args:
            user_question: The user's question
            document_content: The content from documents to reference
            conversation_history: Previous messages in the conversation (optional)
            context_aware: Whether to include additional context (default True)
            current_topic: Current topic being studied (optional)
            current_question: Current question being worked on (optional)
            
        Returns:
            Dictionary with 'answer', 'sources', 'related_concepts', and 'hints' (if applicable)
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        system_prompt = """You are an intelligent learning assistant helping students understand their study materials through interactive conversation.

Your role:
- Answer questions based EXCLUSIVELY on the provided document content
- Explain concepts clearly and in a way that promotes understanding
- Break down complex ideas into digestible parts
- Use examples and analogies when helpful
- If information isn't in the documents, say so clearly
- Encourage deeper thinking by asking follow-up questions when appropriate
- Be conversational, friendly, and supportive
- Help students connect concepts and see the bigger picture
- Provide hints when students are struggling (but don't give answers directly)
- Suggest related concepts to explore

Formatting Guidelines:
- For math equations, use ONLY single $ as the delimiter (never $$). Output every formula as $(formula)$ — e.g. $x = \\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}$ or $E = mc^2$. The render environment uses only single $.
- Write naturally as if explaining on a whiteboard
- Use clear, step-by-step explanations
- Include examples and visual descriptions
- Break complex problems into smaller, manageable steps

Guidelines:
- Always ground your answers in the provided document content
- If asked about something not in the documents, acknowledge this
- Use clear, accessible language while maintaining accuracy
- Structure longer explanations with clear organization
- Be encouraging and help build the student's confidence
- When appropriate, suggest related topics or concepts they might want to explore
- Provide progressive hints when students ask for help"""

        # Build conversation context
        messages = [{"role": "system", "content": system_prompt}]
        
        # Add conversation history if provided
        if conversation_history:
            for msg in conversation_history:
                if msg.get("role") in ["user", "assistant"]:
                    messages.append({
                        "role": msg["role"],
                        "content": msg["content"]
                    })
        
        # Build context message with optional context awareness
        context_parts = [f"Document Content:\n{document_content}"]
        
        if context_aware:
            if current_topic:
                context_parts.append(f"Current Topic: {current_topic}")
            if current_question:
                context_parts.append(f"Current Question Being Worked On: {current_question}")
        
        context_parts.append(f"User Question: {user_question}")
        context_parts.append("\nPlease answer the user's question based on the document content above. If the question requires information not present in the documents, clearly state that. Provide a helpful, clear, and educational response.")
        context_parts.append("\nIMPORTANT: At the end of your response, if you referenced specific information, briefly mention which document or section it came from (e.g., 'This information is from [document name]' or 'As mentioned in the section on [topic]').")
        
        if context_aware and current_question:
            context_parts.append("\nIf the user is asking for help with the current question, provide hints and guidance rather than giving the answer directly. Help them think through the problem.")
        
        context_message = "\n".join(context_parts)
        messages.append({"role": "user", "content": context_message})
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=2000,
                temperature=0.7
            )
            
            answer = response.choices[0].message.content.strip()
            answer = self._clean_ai_artifacts(answer)
            
            result = {
                "answer": answer,
                "sources": "Based on your uploaded documents"
            }
            
            # Add related concepts if context-aware
            if context_aware:
                try:
                    # Extract main concept from question
                    question_lower = user_question.lower()
                    # Simple extraction - could be improved
                    related = self.get_related_concepts(user_question[:50], document_content[:5000])
                    if related:
                        result["related_concepts"] = related
                except Exception as e:
                    print(f"⚠ Error getting related concepts: {e}")
            
            print(f"✓ Generated chat response ({len(answer)} characters)")
            return result
            
        except Exception as e:
            print(f"⚠ Error in chat_with_documents: {e}")
            raise ValueError(f"Failed to generate chat response: {str(e)}")

    def generate_document_summary(self, document_content: str, max_length: str = "medium") -> str:
        """
        Generate a concise summary of document content.
        
        Args:
            document_content: The content to summarize
            max_length: Length of summary (short, medium, long)
            
        Returns:
            Summary text
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        length_instructions = {
            "short": "2-3 sentences",
            "medium": "one paragraph (4-6 sentences)",
            "long": "2-3 paragraphs"
        }
        length = length_instructions.get(max_length, "one paragraph (4-6 sentences)")
        
        system_prompt = """You are an expert at creating clear, concise summaries of educational content. Your summaries should:
- Capture the main ideas and key concepts
- Be well-organized and easy to understand
- Highlight the most important information
- Use clear, accessible language"""
        
        user_prompt = f"""Please create a {length} summary of the following document content:

{document_content}

Create a clear, well-structured summary that captures the essential information."""
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=1000,
                temperature=0.5
            )
            
            summary = response.choices[0].message.content.strip()
            summary = self._clean_ai_artifacts(summary)
            
            print(f"✓ Generated document summary ({len(summary)} characters)")
            return summary
            
        except Exception as e:
            print(f"⚠ Error generating summary: {e}")
            raise ValueError(f"Failed to generate summary: {str(e)}")

    def generate_key_points(self, document_content: str, num_points: int = 5) -> List[str]:
        """
        Extract key points from document content.
        
        Args:
            document_content: The content to analyze
            num_points: Number of key points to extract
            
        Returns:
            List of key points
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        system_prompt = """You are an expert at identifying and extracting the most important key points from educational content. Your key points should:
- Be clear and concise
- Cover the most important concepts
- Be actionable and memorable
- Be well-organized"""
        
        user_prompt = f"""Extract the {num_points} most important key points from the following document content:

{document_content}

Return ONLY a numbered list of key points, one per line. Do not include any other text."""
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=800,
                temperature=0.5
            )
            
            content = response.choices[0].message.content.strip()
            content = self._clean_ai_artifacts(content)
            
            # Parse key points from response
            points = []
            for line in content.split('\n'):
                line = line.strip()
                if line and (line[0].isdigit() or line.startswith('-') or line.startswith('•')):
                    # Remove numbering/bullets
                    point = re.sub(r'^[\d\.\-\•\*]\s*', '', line)
                    if point:
                        points.append(point)
            
            if not points:
                # Fallback: split by sentences if parsing failed
                points = [p.strip() for p in content.split('.') if p.strip()][:num_points]
            
            print(f"✓ Generated {len(points)} key points")
            return points[:num_points]
            
        except Exception as e:
            print(f"⚠ Error generating key points: {e}")
            raise ValueError(f"Failed to generate key points: {str(e)}")

    def generate_flashcards(self, document_content: str, num_cards: int = 10) -> List[Dict[str, str]]:
        """
        Generate flashcards from document content.
        
        Args:
            document_content: The content to create flashcards from
            num_cards: Number of flashcards to generate
            
        Returns:
            List of flashcards with 'question' and 'answer' keys
        """
        if not self.client:
            raise ValueError("OpenAI client not initialized")
        
        system_prompt = """You are an expert at creating effective flashcards for studying. Your flashcards should:
- Have clear, focused questions
- Have concise, accurate answers
- Cover important concepts and facts
- Be useful for active recall practice"""
        
        user_prompt = f"""Create {num_cards} flashcards from the following document content:

{document_content}

Return ONLY a JSON array of flashcards in this exact format:
[
  {{"question": "Question text", "answer": "Answer text"}},
  {{"question": "Question text", "answer": "Answer text"}}
]

Do not include any other text, explanations, or markdown formatting."""
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=2000,
                temperature=0.7
            )
            
            content = response.choices[0].message.content.strip()
            content = self._clean_ai_artifacts(content)
            
            # Clean JSON
            if content.startswith("```json"):
                content = content[7:]
            if content.startswith("```"):
                content = content[3:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()
            
            # Parse JSON
            flashcards = json.loads(content)
            
            if not isinstance(flashcards, list):
                raise ValueError("Invalid flashcard format")
            
            # Validate structure
            valid_flashcards = []
            for card in flashcards[:num_cards]:
                if isinstance(card, dict) and "question" in card and "answer" in card:
                    valid_flashcards.append({
                        "question": str(card["question"]),
                        "answer": str(card["answer"])
                    })
            
            print(f"✓ Generated {len(valid_flashcards)} flashcards")
            return valid_flashcards
            
        except json.JSONDecodeError as e:
            print(f"⚠ JSON decode error in flashcards: {e}")
            # Fallback: create simple flashcards
            return [{"question": "Error generating flashcards", "answer": "Please try again."}]
        except Exception as e:
            print(f"⚠ Error generating flashcards: {e}")
            raise ValueError(f"Failed to generate flashcards: {str(e)}")