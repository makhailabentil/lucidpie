# Setting Up Persistent Disk Storage on Render

## Quick Steps

1. **Go to Render Dashboard**
   - Visit: https://dashboard.render.com
   - Navigate to your `lucidpie` web service

2. **Add Persistent Disk**
   - Click on the **"Disks"** tab in the left sidebar
   - Click **"Add Disk"** button
   - Configure:
     - **Mount Path**: `/app/lucidpie/data`
     - **Disk Size**: 1 GB (minimum, increase if needed)
   - Click **"Save"**

3. **Deploy**
   - Render will automatically trigger a new deployment
   - Wait for deployment to complete

## What This Does

- Persists `/app/lucidpie/data` directory between deployments
- Saves `generations.json`, `users.json`, and `credits.json` permanently
- User data and generation history will be preserved

## Important Limitations

- ⚠️ Only **one persistent disk** per service
- ⚠️ Services with disks **cannot scale** to multiple instances
- ⚠️ Disk is only available at **runtime**, not during build

## Alternative: PostgreSQL Database

If you prefer not to use a disk, we can migrate to PostgreSQL which:
- Persists automatically
- Allows scaling
- Better for production use

Let me know if you'd like to set up PostgreSQL instead!

