# Installing Tesseract OCR on Windows

## Quick Installation Guide

### Option 1: Direct Download (Recommended)

1. **Download Tesseract for Windows:**
   - Go to: https://github.com/UB-Mannheim/tesseract/wiki
   - Download the latest installer (e.g., `tesseract-ocr-w64-setup-5.x.x.exe`)

2. **Run the Installer:**
   - Run the downloaded `.exe` file
   - **IMPORTANT**: During installation, check the box to "Add to PATH" or note the installation path (usually `C:\Program Files\Tesseract-OCR`)

3. **Verify Installation:**
   - Open a new PowerShell/Command Prompt
   - Run: `tesseract --version`
   - If you see version info, it's installed correctly!

4. **If Not in PATH:**
   - Find where Tesseract was installed (usually `C:\Program Files\Tesseract-OCR`)
   - Add it to your system PATH:
     - Right-click "This PC" → Properties → Advanced system settings
     - Click "Environment Variables"
     - Under "System variables", find "Path" and click "Edit"
     - Click "New" and add: `C:\Program Files\Tesseract-OCR`
     - Click OK on all dialogs
   - Restart your terminal/PowerShell

### Option 2: Using Chocolatey (If you have it)

```powershell
choco install tesseract
```

### Option 3: Using Scoop (If you have it)

```powershell
scoop install tesseract
```

## After Installation

1. **Restart the web server** if it's running
2. **Test with an image file** - it should now work!

## Alternative: Work Without Tesseract

You don't need Tesseract if you:
- Use PDF files (recommended - they work great!)
- Use DOCX/PPTX files
- Use text/markdown files
- Convert images to PDF first

## Troubleshooting

### "tesseract is not installed or it's not in your PATH"

1. Make sure Tesseract is installed
2. Check if it's in PATH: Open PowerShell and run `tesseract --version`
3. If not found, add it to PATH (see step 4 above)
4. Restart your terminal and web server

### Still Not Working?

You can manually set the path in Python code:
```python
import pytesseract
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
```

But for the web app, make sure it's in your system PATH.



