# TTS Web App - Render Deployment Guide

Follow these steps to deploy your TTS app to Render:

## Prerequisites
1. GitHub account
2. Render account (sign up at https://render.com)

## Step 1: Prepare GitHub Repository

### Option A: Using Git Command Line
```bash
cd c:\workspace\tts
git init
git add .
git commit -m "Initial commit - TTS Web App"
```

Then create a new repository on GitHub and push:
```bash
git remote add origin https://github.com/YOUR_USERNAME/tts-web-app.git
git branch -M main
git push -u origin main
```

### Option B: Using GitHub Desktop
1. Download GitHub Desktop: https://desktop.github.com/
2. Open GitHub Desktop
3. File → Add Local Repository → Select `c:\workspace\tts`
4. Publish repository to GitHub

## Step 2: Sign Up for Render
1. Go to https://render.com
2. Click "Get Started for Free"
3. Sign up with GitHub (recommended)
4. Authorize Render to access your GitHub

## Step 3: Deploy to Render
1. Click "New +" → "Web Service"
2. Connect your GitHub repository (`tts-web-app`)
3. Configure:
   - **Name**: `tts-web-app` (or any name you like)
   - **Region**: Choose closest to you
   - **Branch**: `main`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn server:app --host 0.0.0.0 --port $PORT`
4. Select **Free** plan
5. Click "Create Web Service"

## Step 4: Wait for Deployment
- Render will automatically install dependencies and start your app
- This takes about 5-10 minutes
- You'll see build logs in real-time

## Step 5: Access Your App
- Once deployed, you'll get a URL like: `https://tts-web-app-xxxx.onrender.com`
- Open this URL on any device (PC, phone, tablet)
- No need to keep your PC running!

## Important Notes
- **Free tier limitations**:
  - App goes to sleep after 15 minutes of inactivity
  - First request after sleep takes ~30 seconds to wake up
  - 750 hours/month of runtime (plenty for personal use)

## Troubleshooting
If deployment fails:
1. Check build logs in Render dashboard
2. Verify `requirements.txt` has all dependencies
3. Make sure `server.py` is in the root directory

## Files Created for Deployment
- `requirements.txt` - Python dependencies
- `Procfile` - Tells Render how to start the app
- `DEPLOYMENT.md` - This guide
