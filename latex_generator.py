"""
LaTeX generator for creating formatted cheatsheets.
Consolidates methods from convert_to_latex.py and convert_equations_to_latex.py
"""

import re
from typing import List, Dict


class LaTeXGenerator:
    """Generates LaTeX documents from processed content."""
    
    def __init__(self, title: str = "Cheatsheet", author: str = "", 
                 font_size: int = 11, paper_size: str = "a4paper"):
        """
        Initialize LaTeX generator.
        
        Args:
            title: Document title
            author: Document author
            font_size: Font size (default 11pt)
            paper_size: Paper size (default a4paper)
        """
        self.title = title
        self.author = author
        self.font_size = font_size
        self.paper_size = paper_size
    
    def generate(self, processed_content: Dict, include_toc: bool = True) -> str:
        """
        Generate complete LaTeX document.
        
        Args:
            processed_content: Processed content dictionary
            include_toc: Whether to include table of contents
        
        Returns:
            Complete LaTeX document as string
        """
        # Generate header
        header = self._generate_header()
        
        # Generate body
        body = self._generate_body(processed_content)
        
        # Combine
        latex_doc = header + body + r"\end{document}"
        
        return latex_doc
    
    def _generate_header(self) -> str:
        """Generate LaTeX document header."""
        return f"""\\documentclass[{self.font_size}pt,{self.paper_size}]{{article}}
\\usepackage[utf8]{{inputenc}}
\\usepackage[T1]{{fontenc}}
\\usepackage{{amsmath}}
\\usepackage{{amssymb}}
\\usepackage{{geometry}}
\\usepackage{{enumitem}}
\\usepackage{{hyperref}}
\\usepackage{{listings}}
\\usepackage{{xcolor}}

\\geometry{{margin=1in}}

% Configure listings for code
\\lstset{{
    basicstyle=\\ttfamily\\small,
    breaklines=true,
    breakatwhitespace=true,
    frame=none,
    numbers=none
}}

% Configure hyperref
\\hypersetup{{
    colorlinks=true,
    linkcolor=blue,
    filecolor=magenta,      
    urlcolor=cyan,
}}

\\title{{{self._escape_latex(self.title)}}}
\\author{{{self._escape_latex(self.author)}}}
\\date{{}}

\\begin{{document}}

\\maketitle

"""
    
    def _generate_body(self, processed_content: Dict) -> str:
        """Generate LaTeX document body."""
        sections = processed_content.get('sections', [])
        
        if not sections:
            return "\\section{Content}\n\nNo content available.\n\n"
        
        latex_lines = []
        
        # Add table of contents if requested
        if len(sections) > 3:
            latex_lines.append("\\tableofcontents")
            latex_lines.append("\\newpage")
            latex_lines.append("")
        
        # Generate sections
        for section in sections:
            section_latex = self._generate_section(section)
            latex_lines.append(section_latex)
            latex_lines.append("")
        
        return '\n'.join(latex_lines)
    
    def _generate_section(self, section: Dict) -> str:
        """Generate LaTeX for a single section."""
        title = section.get('title', 'Untitled')
        content = section.get('content', '')
        level = section.get('level', 2)
        
        # Convert content to LaTeX
        latex_content = self._markdown_to_latex(content)
        
        # Generate section command based on level
        if level == 1:
            section_cmd = f"\\section{{{self._escape_latex(title)}}}"
        elif level == 2:
            section_cmd = f"\\subsection{{{self._escape_latex(title)}}}"
        elif level == 3:
            section_cmd = f"\\subsubsection{{{self._escape_latex(title)}}}"
        else:
            section_cmd = f"\\paragraph{{{self._escape_latex(title)}}}"
        
        return f"{section_cmd}\n\n{latex_content}"
    
    def _markdown_to_latex(self, md_content: str) -> str:
        """Convert markdown content to LaTeX (consolidated from convert_to_latex.py)."""
        lines = md_content.split('\n')
        latex_lines = []
        in_list = False
        in_paragraph = False
        
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            
            # Empty line
            if not stripped:
                if in_list:
                    latex_lines.append('\\end{itemize}')
                    in_list = False
                if in_paragraph:
                    latex_lines.append('')
                    latex_lines.append('')
                    in_paragraph = False
                else:
                    latex_lines.append('')
                i += 1
                continue
            
            # Horizontal rule
            if stripped == '---' or stripped == '***':
                if in_list:
                    latex_lines.append('\\end{itemize}')
                    in_list = False
                if in_paragraph:
                    latex_lines.append('')
                    in_paragraph = False
                latex_lines.append('\\hrule')
                latex_lines.append('')
                i += 1
                continue
            
            # Headers (shouldn't appear in content, but handle just in case)
            if stripped.startswith('#'):
                if in_list:
                    latex_lines.append('\\end{itemize}')
                    in_list = False
                if in_paragraph:
                    latex_lines.append('')
                    in_paragraph = False
                
                level = len(stripped) - len(stripped.lstrip('#'))
                header_text = stripped.lstrip('#').strip()
                header_text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', header_text)
                header_text = re.sub(r'\*\*([^\*]+)\*\*', r'\\textbf{\1}', header_text)
                header_text = self._escape_latex(header_text, preserve_math=True)
                
                if level == 1:
                    latex_lines.append(f'\\section{{{header_text}}}')
                elif level == 2:
                    latex_lines.append(f'\\subsection{{{header_text}}}')
                elif level == 3:
                    latex_lines.append(f'\\subsubsection{{{header_text}}}')
                else:
                    latex_lines.append(f'\\paragraph{{{header_text}}}')
                latex_lines.append('')
                i += 1
                continue
            
            # Bullet lists
            is_list_item = stripped.startswith('-') or \
                          (stripped and stripped[0].isdigit() and '. ' in stripped[:5])
            
            if is_list_item:
                if not in_list:
                    latex_lines.append('\\begin{itemize}')
                    in_list = True
                if in_paragraph:
                    latex_lines.append('')
                    in_paragraph = False
                
                # Remove bullet or number
                if stripped.startswith('-'):
                    item_text = stripped[1:].strip()
                else:
                    item_text = re.sub(r'^\d+\.\s*', '', stripped)
                
                # Process item text
                item_text = self._process_text(item_text)
                latex_lines.append(f'\\item {item_text}')
                i += 1
                continue
            
            # Regular paragraph text
            if in_list:
                latex_lines.append('\\end{itemize}')
                in_list = False
            
            processed_line = self._process_text(line)
            if processed_line.strip():
                latex_lines.append(processed_line)
                in_paragraph = True
            else:
                latex_lines.append('')
            
            i += 1
        
        if in_list:
            latex_lines.append('\\end{itemize}')
        
        return '\n'.join(latex_lines)
    
    def _process_text(self, text: str) -> str:
        """Process text with all conversions (equations, formatting, etc.)."""
        # Convert equations first (from convert_equations_to_latex.py)
        text = self._convert_equations(text)
        
        # Handle bold text **text** -> \textbf{text}
        text = re.sub(r'\*\*([^\*]+)\*\*', r'\\textbf{\1}', text)
        
        # Handle code `text` -> \texttt{text}
        text = re.sub(r'`([^`]+)`', r'\\texttt{\1}', text)
        
        # Handle arrows
        text = text.replace('→', r'$\rightarrow$')
        text = text.replace('←', r'$\leftarrow$')
        text = text.replace('↔', r'$\leftrightarrow$')
        
        # Handle emojis
        text = text.replace('😊', '(good)')
        text = text.replace('😐', '(moderate)')
        text = text.replace('☹️', '(challenging)')
        text = text.replace('❌', r'$\times$')
        
        # Escape LaTeX special characters (preserve math and LaTeX commands)
        text = self._escape_latex(text, preserve_math=True)
        
        return text
    
    def _convert_equations(self, text: str) -> str:
        """Convert mathematical expressions to LaTeX (from convert_equations_to_latex.py)."""
        # Greek letters - use lambda function to avoid regex replacement string issues
        greek_replacements = {
            'β': '\\beta',
            'α': '\\alpha',
            'γ': '\\gamma',
            'δ': '\\delta',
            'θ': '\\theta',
            'λ': '\\lambda',
            'μ': '\\mu',
            'π': '\\pi',
            'σ': '\\sigma',
            'φ': '\\phi',
            'ω': '\\omega'
        }
        for greek, latex_cmd in greek_replacements.items():
            # Simple replacement - check if not already in math mode
            # Split by $ to avoid replacing inside math mode
            parts = text.split('$')
            result = []
            for i, part in enumerate(parts):
                if i % 2 == 0:  # Outside math mode
                    # Replace Greek letters with word boundaries using lambda
                    part = re.sub(
                        f'(?<!\\w){re.escape(greek)}(?!\\w)',
                        lambda m: f'${latex_cmd}$',
                        part
                    )
                result.append(part)
            text = '$'.join(result)
        
        # Big O notation: O(n), O(1), O(log(n))
        text = re.sub(r'\bO\(([^)]+)\)(?!\$)', lambda m: f'$\\mathcal{{O}}({m.group(1)})$', text)
        
        # Log expressions: log(n), log₂
        text = re.sub(r'\blog\(([^)]+)\)(?!\$)', lambda m: f'$\\log({m.group(1)})$', text)
        text = re.sub(r'Log₂\(', r'$\\log_2($', text)
        
        # Subscripts: x_i, n_i (but not if already in math mode)
        text = re.sub(r'\b([a-zA-Z])_([a-zA-Z0-9]+)\b(?!\$)', lambda m: f'${m.group(1)}_{{{m.group(2)}}}$', text)
        
        # Exponents: n^2, 2^m
        text = re.sub(r'\b([a-zA-Z0-9]+)\^([0-9]+)\b(?!\$)', lambda m: f'${m.group(1)}^{{{m.group(2)}}}$', text)
        
        # Multiplication: ×
        text = re.sub(r'([a-zA-Z0-9()]+)\s*×\s*([a-zA-Z0-9()]+)(?!\$)', 
                     lambda m: f'${m.group(1)} \\times {m.group(2)}$' if '$' not in m.group(0) else m.group(0), text)
        
        # Approximation: ≈
        text = re.sub(r'([a-zA-Z0-9()]+)\s*≈\s*([a-zA-Z0-9()]+)(?!\$)', 
                     lambda m: f'${m.group(1)} \\approx {m.group(2)}$' if '$' not in m.group(0) else m.group(0), text)
        
        # Inequalities: ≤, ≥
        text = re.sub(r'([0-9])\s*≤\s*([a-zA-Z])(?!\$)', lambda m: f'${m.group(1)} \\leq {m.group(2)}$', text)
        text = re.sub(r'([0-9])\s*≥\s*([a-zA-Z])(?!\$)', lambda m: f'${m.group(1)} \\geq {m.group(2)}$', text)
        
        # Fractions: a/b, e/(e-1)
        text = re.sub(r'\b([a-zA-Z])/\(([^)]+)\)(?!\$)', lambda m: f'${m.group(1)}/({m.group(2)})$', text)
        text = re.sub(r'\b([a-zA-Z])/([A-Z0-9]+)(?!\$)', lambda m: f'${m.group(1)}/{m.group(2)}$', text)
        
        # Complex expressions
        text = re.sub(r'x_i\(t\+1\)\s*=\s*a\s*\+\s*b\s*×\s*x_i\(t\)', 
                     r'$x_i(t+1) = a + b \\times x_i(t)$', text)
        
        # Fix double dollar signs
        text = re.sub(r'\$\$([^$]+)\$\$', lambda m: f'${m.group(1)}$', text)
        text = re.sub(r'\$\$\$+', r'$$', text)
        
        return text
    
    def _escape_latex(self, text: str, preserve_math: bool = False) -> str:
        """Escape LaTeX special characters (from convert_to_latex.py)."""
        if preserve_math:
            # Protect LaTeX commands first (use unique placeholder without special chars)
            protected_commands = []
            command_pattern = r'\\([a-zA-Z]+\*?)(?:\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\})?'
            
            def protect_cmd(m):
                cmd = m.group(0)
                idx = len(protected_commands)
                protected_commands.append(cmd)
                # Use a placeholder that won't conflict with LaTeX
                return f'LATEXCMDPROTECT{idx}LATEXCMDPROTECT'
            
            # Protect commands
            text = re.sub(command_pattern, protect_cmd, text)
            
            # Split by $ to preserve math mode
            parts = text.split('$')
            result = []
            for i, part in enumerate(parts):
                if i % 2 == 0:  # Outside math mode
                    result.append(self._escape_latex(part, preserve_math=False))
                else:  # Inside math mode - don't escape
                    result.append('$' + part + '$')
            
            # Restore commands
            text = ''.join(result)
            for idx, cmd in enumerate(protected_commands):
                text = text.replace(f'LATEXCMDPROTECT{idx}LATEXCMDPROTECT', cmd)
            
            return text
        else:
            # Protect LaTeX commands (use unique placeholder without special chars)
            protected_commands = []
            command_pattern = r'\\([a-zA-Z]+\*?)(?:\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\})?'
            
            def protect_cmd(m):
                cmd = m.group(0)
                idx = len(protected_commands)
                protected_commands.append(cmd)
                # Use a placeholder that won't conflict with LaTeX
                return f'LATEXCMDPROTECT{idx}LATEXCMDPROTECT'
            
            text = re.sub(command_pattern, protect_cmd, text)
            
            # Now escape special characters
            text = text.replace('\\', r'\textbackslash{}')
            text = text.replace('&', r'\&')
            text = text.replace('%', r'\%')
            text = text.replace('#', r'\#')
            text = text.replace('^', r'\textasciicircum{}')
            text = text.replace('_', r'\_')
            text = text.replace('{', r'\{')
            text = text.replace('}', r'\}')
            text = text.replace('~', r'\textasciitilde{}')
            
            # Restore commands
            for idx, cmd in enumerate(protected_commands):
                text = text.replace(f'LATEXCMDPROTECT{idx}LATEXCMDPROTECT', cmd)
            
            return text

