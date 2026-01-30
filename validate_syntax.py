#!/usr/bin/env python3
"""Validate Python syntax for web_app.py"""
import ast
import sys

def validate_syntax(filepath):
    """Check if a Python file has valid syntax."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            source = f.read()
        ast.parse(source)
        # Avoid non-ASCII checkmarks (can crash on Windows cp1252 consoles)
        print(f"OK: {filepath} has valid syntax")
        return True
    except SyntaxError as e:
        print(f"ERROR: Syntax error in {filepath}:")
        print(f"  Line {e.lineno}: {e.text}")
        print(f"  Error: {e.msg}")
        return False
    except Exception as e:
        print(f"ERROR: Error reading {filepath}: {e}")
        return False

if __name__ == "__main__":
    filepath = "web_app.py"
    if len(sys.argv) > 1:
        filepath = sys.argv[1]
    
    success = validate_syntax(filepath)
    sys.exit(0 if success else 1)






