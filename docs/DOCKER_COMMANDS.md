# Docker Commands for Cheatsheet Generator

## Start Docker Container
```bash
docker-compose up -d
```

## View Changes (Static Files)
Since static files are mounted as volumes, changes to `cheatsheet_generator/static/` are visible immediately. Just refresh your browser (Ctrl+F5 for hard refresh).

## Restart Container (if changes don't show)
```bash
docker-compose restart cheatsheet-generator
```

## Rebuild Container (after code changes)
```bash
docker-compose up -d --build
```

## View Logs
```bash
docker-compose logs -f cheatsheet-generator
```

## Stop Container
```bash
docker-compose down
```

## Check Container Status
```bash
docker-compose ps
```

## Notes
- Static files (`cheatsheet_generator/static/`) are mounted as volumes, so HTML/CSS/JS changes appear immediately
- Python code changes require container restart or rebuild
- Environment variables are loaded from `.env` file
- The container runs on port 8000


