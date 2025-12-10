# Deployment Guide - Cheatsheet Generator

This guide covers deploying the Cheatsheet Generator web application for remote access.

## Quick Deployment Options

### Option 1: Docker (Recommended)

The easiest way to deploy with all dependencies included.

#### Build and Run

```bash
# Build the Docker image
docker build -t cheatsheet-generator .

# Run the container
docker run -d -p 8000:8000 --name cheatsheet-app cheatsheet-generator
```

#### Using Docker Compose

```bash
docker-compose up -d
```

The app will be available at `http://your-server-ip:8000`

### Option 2: Cloud Platforms

#### Heroku

1. **Create `Procfile`:**
```
web: python start_web_server.py
```

2. **Deploy:**
```bash
heroku create your-app-name
git push heroku main
```

#### Railway

1. Connect your repository
2. Railway will auto-detect and deploy
3. Add buildpack if needed

#### Render

1. Create new Web Service
2. Connect repository
3. Build command: `pip install -r cheatsheet_generator/requirements.txt`
4. Start command: `python start_web_server.py`

#### DigitalOcean App Platform

1. Create new app from GitHub
2. Configure build and run commands
3. Deploy

### Option 3: VPS/Cloud Server

#### Requirements
- Ubuntu/Debian server
- Python 3.11+
- Tesseract OCR (for image support)

#### Setup Script

```bash
#!/bin/bash
# Install dependencies
sudo apt-get update
sudo apt-get install -y python3-pip tesseract-ocr tesseract-ocr-eng

# Install Python packages
pip3 install -r cheatsheet_generator/requirements.txt

# Run with Gunicorn (production)
pip3 install gunicorn
gunicorn cheatsheet_generator.web_app:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

#### With Nginx Reverse Proxy

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

## Environment Variables

Set these for production:

```bash
PRODUCTION=true
HOST=0.0.0.0
PORT=8000
MAX_UPLOAD_SIZE=52428800  # 50MB
ALLOWED_ORIGINS=https://your-domain.com,https://www.your-domain.com
TESSERACT_CMD=/usr/bin/tesseract  # For Docker/containers
```

## Production Considerations

### 1. File Cleanup

The app creates temporary files. Set up cleanup:

```python
# Add to web_app.py or use cron job
# Cleanup files older than 24 hours
```

### 2. Rate Limiting

Add rate limiting to prevent abuse:

```python
from slowapi import Limiter
limiter = Limiter(key_func=get_remote_address)
```

### 3. Authentication (Optional)

Add authentication for private deployments:

```python
from fastapi.security import HTTPBearer
security = HTTPBearer()
```

### 4. HTTPS

Use a reverse proxy (Nginx, Caddy) with SSL certificates (Let's Encrypt).

### 5. Monitoring

- Add health check endpoint (already included)
- Set up logging
- Monitor disk space for uploads/outputs

## Docker Deployment (Full Example)

```bash
# 1. Build image
docker build -t cheatsheet-generator .

# 2. Run with environment variables
docker run -d \
  -p 8000:8000 \
  -e PRODUCTION=true \
  -e ALLOWED_ORIGINS=https://your-domain.com \
  -v $(pwd)/uploads:/app/uploads \
  -v $(pwd)/outputs:/app/outputs \
  --name cheatsheet-app \
  --restart unless-stopped \
  cheatsheet-generator

# 3. View logs
docker logs -f cheatsheet-app
```

## Cloud-Specific Notes

### Heroku
- Add `tesseract-ocr` buildpack: `heroku buildpacks:add https://github.com/heroku/heroku-buildpack-tesseract`
- Set config vars in dashboard

### Railway
- Add Tesseract in Dockerfile (already included)
- Set environment variables in dashboard

### Render
- Use Dockerfile deployment
- Set environment variables

## Testing Remote Access

After deployment:

1. **Health Check:**
   ```bash
   curl https://your-domain.com/api/health
   ```

2. **Test Upload:**
   - Open web interface
   - Upload a test file
   - Generate cheatsheet

## Troubleshooting

### Tesseract Not Found
- In Docker: Already included in Dockerfile
- On VPS: `sudo apt-get install tesseract-ocr`
- Check PATH: `which tesseract`

### Port Already in Use
- Change PORT environment variable
- Or use: `docker run -p 8080:8000 ...`

### File Upload Fails
- Check MAX_UPLOAD_SIZE setting
- Check disk space
- Check file permissions

## Security Checklist

- [ ] Set ALLOWED_ORIGINS (not "*")
- [ ] Use HTTPS
- [ ] Add rate limiting
- [ ] Set up file cleanup
- [ ] Monitor disk usage
- [ ] Add authentication (if needed)
- [ ] Keep dependencies updated

## Support

For issues, check:
- Logs: `docker logs cheatsheet-app`
- Health endpoint: `/api/health`
- API docs: `/docs`



