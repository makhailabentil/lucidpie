# Quick Admin Setup Guide

## 1. Set Admin Email

Add your email to the `ADMIN_EMAILS` environment variable in Render:

1. Go to Render Dashboard → Your Service → Environment
2. Add new environment variable:
   - **Key**: `ADMIN_EMAILS`
   - **Value**: `your-email@example.com` (or multiple emails separated by commas)
3. Save and redeploy

## 2. Get Your Token

1. Log in to https://www.lucidpie.com
2. Open browser console (F12)
3. Go to Application → Local Storage
4. Copy the `token` value

Or use curl:
```bash
curl -X POST https://www.lucidpie.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "your-email@example.com", "password": "your-password"}' \
  | jq -r '.token'
```

## 3. Test Export

```bash
# Get statistics
curl -X GET "https://www.lucidpie.com/api/admin/analytics/upload-stats" \
  -H "Authorization: Bearer YOUR_TOKEN"

# Export all data as ZIP
curl -X GET "https://www.lucidpie.com/api/admin/export/all" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -o data_export.zip
```

## 4. Access Your Data

- **Statistics**: `/api/admin/analytics/upload-stats`
- **Full Export**: `/api/admin/export/all` (ZIP file)
- **JSON Export**: `/api/admin/export/generations?format=json`
- **CSV Export**: `/api/admin/export/generations?format=csv`
- **File Types**: `/api/admin/analytics/file-types`

See `docs/ADMIN_DATA_EXPORT.md` for full documentation.






