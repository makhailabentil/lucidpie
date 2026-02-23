FROM python:3.11-slim

# Install system dependencies including Tesseract OCR, LaTeX, Cairo, and FFmpeg
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-eng \
    curl \
    git \
    build-essential \
    texlive-latex-base \
    texlive-latex-extra \
    libcairo2-dev \
    pkg-config \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirements first (for better caching)
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Install Chromium for Playwright (exact PDF export)
RUN python -m playwright install --with-deps chromium

# Copy application code to /app/lucidpie (maintaining package structure)
COPY . /app/lucidpie/

# Create directories for uploads, outputs, and data
RUN mkdir -p /app/lucidpie/uploads /app/lucidpie/outputs /app/lucidpie/data && \
    chmod 755 /app/lucidpie/uploads /app/lucidpie/outputs /app/lucidpie/data

# Set working directory to lucidpie for running the start script
WORKDIR /app/lucidpie

# Set environment variables
ENV PRODUCTION=true
ENV TESSERACT_CMD=/usr/bin/tesseract
ENV PYTHONUNBUFFERED=1

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/api/health || exit 1

# Run the application using the start script
CMD ["python", "start_web_server.py"]

