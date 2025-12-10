# Deploy Now - Step by Step

## 🚀 Quick Cloud Deployment (5 minutes)

### Option 1: Railway (Easiest - Recommended)

1. **Go to Railway:**
   - Visit: https://railway.app
   - Sign up with GitHub (free)

2. **Deploy:**
   - Click "New Project"
   - Select "Deploy from GitHub repo"
   - Choose this repository
   - Railway auto-detects the Dockerfile and deploys!

3. **Get Your URL:**
   - Railway gives you a public URL automatically
   - Example: `https://your-app-name.up.railway.app`
   - Share this URL - users can access it!

**That's it!** No configuration needed.

### Option 2: Render (Also Easy)

1. **Go to Render:**
   - Visit: https://render.com
   - Sign up (free)

2. **Deploy:**
   - Click "New +" → "Web Service"
   - Connect your GitHub repository
   - Render will detect the Dockerfile
   - Click "Create Web Service"

3. **Get Your URL:**
   - Render provides: `https://your-app-name.onrender.com`
   - Share with users!

### Option 3: Fly.io (Free Tier)

```bash
# Install flyctl
# Windows: https://fly.io/docs/getting-started/installing-flyctl/

# Login
fly auth login

# Launch
fly launch

# Deploy
fly deploy
```

### Option 4: Local Docker (For Testing)

If you want to test locally first:

```bash
# Make sure Docker Desktop is running
# Then:
docker-compose up -d

# Access at: http://localhost:8000
```

## 📋 What You Need

- **GitHub account** (for Railway/Render)
- **Repository pushed to GitHub** (if not already)
- **5 minutes** of your time

## ✅ After Deployment

1. **Test the URL:**
   - Open the provided URL in browser
   - Should see the Cheatsheet Generator interface

2. **Share with users:**
   - They can access from any device
   - No downloads required
   - Works on phone, tablet, computer

3. **Monitor:**
   - Check logs in Railway/Render dashboard
   - Health check: `your-url/api/health`

## 🔧 Custom Domain (Optional)

After deployment, you can add a custom domain:
- Railway: Settings → Domains
- Render: Settings → Custom Domains

## 💡 Pro Tips

- **Railway** gives you $5 free credit monthly
- **Render** has free tier (spins down after inactivity)
- Both auto-deploy on git push
- Both include SSL/HTTPS automatically

## 🆘 Troubleshooting

**Deployment fails?**
- Check Dockerfile is in root
- Check logs in dashboard
- Make sure repository is public (or connect private repo)

**App not accessible?**
- Wait 2-3 minutes for first deploy
- Check health endpoint: `/api/health`
- Check logs for errors

---

**Ready?** Go to https://railway.app and deploy in 2 clicks! 🚀



