# LucidPie

**Understanding, Without the Struggle**

<div align="center">
  <img src="static/lucidpie (5).png" alt="LucidPie Character" width="300" />
</div>

AI-powered study cheatsheet generator that transforms your notes into exam-ready summaries. Upload PDFs, docs, images, or text files and get beautifully formatted study guides in minutes.

## Features

- 🌐 **Web Interface**: Beautiful, modern UI with drag-and-drop file upload
- 📁 **Multi-format Support**: PDF, DOCX, PPTX, Images (OCR), Text, Markdown
- 🤖 **AI-Powered**: Uses OpenAI and Anthropic Claude for intelligent content processing
- ✍️ **Live Handwritten Tutor**: Ask any question and watch Graham or Ginger (talking pie mascots) explain it stroke-by-stroke on an immersive notebook whiteboard (`/live-tutor`); streaming API documented in `docs/LIVE_TUTOR_API.md`. Optional Kokoro-82M voice via `LUCIDPIE_TTS_BACKEND=kokoro`.
- ⚙️ **Customizable**: Adjust pages, font size, paper size, title, and author
- 📄 **Multiple Outputs**: Generate LaTeX (.tex), PDF, or DOCX files
- 🔐 **User Authentication**: Secure login/signup with JWT tokens
- 💳 **Payment Integration**: PayPal integration for credit-based usage
- 🚀 **Fast API**: Built with FastAPI for high performance

## Quick Start

### Using Docker (Recommended)

```bash
docker-compose up
```

The app will be available at `http://localhost:8000`

### Manual Installation

1. **Install Dependencies**
```bash
pip install -r lucidpie/requirements.txt
```

2. **Install Tesseract OCR** (for image parsing)
- Windows: Download from https://github.com/UB-Mannheim/tesseract/wiki
- macOS: `brew install tesseract`
- Linux: `sudo apt-get install tesseract-ocr`

3. **Set Environment Variables**
Create a `.env` file in the project root:
```env
OPENAI_API_KEY=your_key_here
ANTHROPIC_API_KEY=your_key_here
PAYPAL_CLIENT_ID=your_client_id
PAYPAL_CLIENT_SECRET=your_secret
PRODUCTION=false
```

4. **Run the Server**
```bash
python start_web_server.py
```

## Usage

### Web Interface

1. Navigate to `http://localhost:8000`
2. Sign up or log in
3. Upload your files (PDF, DOCX, PPTX, images, text, markdown)
4. Configure settings (title, pages, format)
5. Generate and download your cheatsheet

### Command Line Interface

```bash
# Generate 1-page cheatsheet from a PDF
python -m lucidpie.main input.pdf -o output.tex

# Generate 2-page cheatsheet from multiple files
python -m lucidpie.main file1.pdf file2.docx -p 2 -o output.tex

# Generate from images (with OCR)
python -m lucidpie.main image1.png image2.jpg -o output.tex
```

### Python API

```python
from lucidpie import CheatsheetGenerator

generator = CheatsheetGenerator()
generator.generate_cheatsheet(
    ['input.pdf'],
    'output.tex',
    title='My Cheatsheet',
    max_pages=1
)
```

## Project Structure

```
lucidpie/
├── web_app.py              # FastAPI application
├── api.py                  # Core API
├── auth.py                 # Authentication
├── database.py             # Database operations
├── payments.py             # PayPal integration
├── parsers.py              # File parsers
├── openai_processor.py     # AI processing
├── latex_generator.py      # LaTeX generation
├── static/                 # Frontend files
│   ├── index.html
│   ├── generate.html
│   ├── dashboard.html
│   └── ...
├── uploads/                # User uploads
├── outputs/                # Generated files
└── data/                   # Database files
    ├── users.json
    ├── credits.json
    └── generations.json
```

## Configuration

All configuration is done via environment variables in `.env`:

- `OPENAI_API_KEY`: OpenAI API key for parsing
- `ANTHROPIC_API_KEY`: Anthropic API key for generation
- `PAYPAL_CLIENT_ID`: PayPal client ID
- `PAYPAL_CLIENT_SECRET`: PayPal client secret
- `PRODUCTION`: Set to `true` for production mode
- `PORT`: Server port (default: 8000)
- `HOST`: Server host (default: 0.0.0.0)

## Deployment

### Railway

1. Connect your GitHub repository
2. Railway will auto-detect the Dockerfile
3. Add environment variables
4. Deploy!

### Docker

```bash
docker build -t lucidpie .
docker run -p 8000:8000 lucidpie
```

## License

Proprietary - All rights reserved
