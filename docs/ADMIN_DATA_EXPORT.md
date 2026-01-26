# Admin Data Export and Analytics Guide

This guide explains how to access and export your generation data for analytics and potential data sales.

## Setup

### 1. Configure Admin Email

Set your admin email(s) in environment variables or `.env` file:

```bash
ADMIN_EMAILS=your-email@example.com,another-admin@example.com
```

Multiple admins can be specified, separated by commas.

### 2. Get Your Authentication Token

1. Log in to your account via the web interface
2. Open browser developer tools (F12)
3. Go to Application/Storage → Local Storage
4. Copy the `token` value

Or use the login API:
```bash
curl -X POST https://www.lucidpie.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "your-email@example.com", "password": "your-password"}'
```

## API Endpoints

All admin endpoints require authentication via Bearer token in the `Authorization` header.

### 1. Export Generations Data

**Endpoint:** `GET /api/admin/export/generations`

**Parameters:**
- `format`: `json` or `csv` (default: `json`)
- `anonymize`: `true` or `false` (default: `true`)

**Examples:**

```bash
# Export as JSON (anonymized)
curl -X GET "https://www.lucidpie.com/api/admin/export/generations?format=json&anonymize=true" \
  -H "Authorization: Bearer YOUR_TOKEN"

# Export as CSV (anonymized)
curl -X GET "https://www.lucidpie.com/api/admin/export/generations?format=csv&anonymize=true" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -o generations.csv

# Export full data (not anonymized - for internal use only)
curl -X GET "https://www.lucidpie.com/api/admin/export/generations?format=json&anonymize=false" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

### 2. Get Upload Statistics

**Endpoint:** `GET /api/admin/analytics/upload-stats`

**Parameters:**
- `anonymize`: `true` or `false` (default: `true`)

**Example:**

```bash
curl -X GET "https://www.lucidpie.com/api/admin/analytics/upload-stats?anonymize=true" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

**Returns:**
- Total generations and files
- File type distribution
- File size distribution
- Upload patterns by month
- Optimal vs manual generation stats
- Page count distribution

### 3. Export All Data (ZIP)

**Endpoint:** `GET /api/admin/export/all`

**Parameters:**
- `anonymize`: `true` or `false` (default: `true`)
- `formats`: Comma-separated list: `json,csv` (default: `json,csv`)

**Example:**

```bash
curl -X GET "https://www.lucidpie.com/api/admin/export/all?anonymize=true&formats=json,csv" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -o data_export.zip
```

**Returns:** ZIP file containing:
- `anonymized_generations_TIMESTAMP.json` - Full generation data
- `anonymized_generations_TIMESTAMP.csv` - CSV export
- `anonymized_statistics_TIMESTAMP.json` - Aggregated statistics

### 4. File Type Analytics

**Endpoint:** `GET /api/admin/analytics/file-types`

**Example:**

```bash
curl -X GET "https://www.lucidpie.com/api/admin/analytics/file-types" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

**Returns:** Detailed statistics per file type:
- Count of each file type
- Total and average file sizes
- Min/max file sizes

## Command Line Script

For automated exports and backups, use the standalone script:

```bash
# Export anonymized data (JSON + CSV + Statistics)
python lucidpie/scripts/export_data.py

# Export only statistics
python lucidpie/scripts/export_data.py --stats-only

# Export without anonymization (internal use)
python lucidpie/scripts/export_data.py --no-anonymize

# Export only JSON
python lucidpie/scripts/export_data.py --formats json

# Custom output directory
python lucidpie/scripts/export_data.py --output-dir /path/to/exports
```

## Data Anonymization

When `anonymize=true` (default), the following data is anonymized:

- **User IDs**: Hashed to 16-character hex strings
- **File Paths**: Removed (contains session IDs)
- **User Emails**: Not included in anonymized exports

**Preserved for Analytics:**
- File types and sizes
- Upload timestamps
- Generation metadata
- File counts and patterns

## Automated Backups

### Using Cron (Linux/Mac)

Add to crontab for daily exports:

```bash
# Daily export at 2 AM
0 2 * * * cd /path/to/lucidpie && python scripts/export_data.py --output-dir /backups/exports
```

### Using Render Cron Jobs

1. Go to Render Dashboard
2. Create a new Cron Job
3. Command: `cd /app/lucidpie && python scripts/export_data.py`
4. Schedule: Daily or weekly

## Data Sales Preparation

### Recommended Export Process

1. **Export Anonymized Statistics First:**
   ```bash
   curl -X GET "https://www.lucidpie.com/api/admin/analytics/upload-stats?anonymize=true" \
     -H "Authorization: Bearer YOUR_TOKEN" > market_research_stats.json
   ```

2. **Export Full Anonymized Dataset:**
   ```bash
   curl -X GET "https://www.lucidpie.com/api/admin/export/all?anonymize=true" \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -o anonymized_dataset.zip
   ```

3. **Review Data:**
   - Check statistics for market insights
   - Verify anonymization (no PII present)
   - Prepare data package for potential buyers

### Compliance Considerations

- **GDPR/CCPA**: Anonymized data is generally compliant
- **Terms of Service**: Update your ToS to mention data usage
- **Privacy Policy**: Add clause about aggregated/anonymized data sharing
- **User Consent**: Consider adding opt-in/opt-out for data sharing

## Data Structure

### Anonymized Generation Record

```json
{
  "user_id": "a1b2c3d4e5f6g7h8",  // Hashed/anonymized
  "generation_id": "uuid-here",
  "title": "Cheatsheet",
  "file_count": 1,
  "file_metadata": [
    {
      "filename": "document.pdf",
      "file_size": 1048576,
      "file_type": ".pdf",
      "content_type": "application/pdf",
      "uploaded_at": "2025-01-20T10:30:00"
    }
  ],
  "max_pages": 10,
  "is_optimal": true,
  "created_at": "2025-01-20T10:30:00",
  "status": "completed"
}
```

### Statistics Structure

```json
{
  "total_generations": 1000,
  "total_files": 1500,
  "total_file_size": 5368709120,
  "file_types": {
    ".pdf": 800,
    ".docx": 400,
    ".png": 200,
    ".pptx": 100
  },
  "file_size_distribution": {
    "small": 1200,
    "medium": 250,
    "large": 50
  },
  "generations_by_month": {
    "2025-01": 100,
    "2025-02": 150
  },
  "average_files_per_generation": 1.5,
  "average_file_size": 3579139,
  "optimal_vs_manual": {
    "optimal": 700,
    "manual": 300
  }
}
```

## Troubleshooting

### 403 Forbidden Error

- Verify your email is in `ADMIN_EMAILS` environment variable
- Check that you're using the correct Bearer token
- Ensure token hasn't expired (30 days)

### Export Fails

- Check Render logs for error messages
- Verify persistent disk has enough space
- Ensure `data/exports` directory is writable

### Data Not Appearing

- Verify data exists: Check `data/generations.json` on Render
- Check that generations have `file_metadata` (newer generations only)
- Older generations may not have detailed metadata

## Security Notes

- **Never share admin tokens** - treat them like passwords
- **Use anonymized exports** for external sharing
- **Full exports** should only be used internally
- **Rotate admin tokens** periodically by logging out/in
- **Monitor access logs** for unauthorized export attempts






