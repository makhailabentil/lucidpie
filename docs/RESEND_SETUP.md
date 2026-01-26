# Resend Email Setup Guide

This guide explains how to configure Resend for sending password reset emails.

## What is Resend?

Resend is a modern email API service that makes sending transactional emails simple and reliable. It's easier to set up than SMTP and provides better deliverability.

## Quick Setup

### Step 1: Create a Resend Account

1. Go to https://resend.com
2. Sign up for a free account
3. Verify your email address

### Step 2: Get Your API Key

1. Go to https://resend.com/api-keys
2. Click "Create API Key"
3. Give it a name (e.g., "LucidPie Production")
4. Copy the API key (starts with `re_`)

### Step 3: Add Domain (Optional but Recommended)

For production, you should add your own domain:

1. Go to https://resend.com/domains
2. Click "Add Domain"
3. Follow the DNS setup instructions
4. Once verified, you can use emails like `noreply@yourdomain.com`

**Note:** You can use `onboarding@resend.dev` for testing, but it's limited and not recommended for production.

### Step 4: Configure in Render

Add these environment variables to your Render service:

```bash
# Required
RESEND_API_KEY=re_your_api_key_here

# Optional (defaults shown)
RESEND_FROM_EMAIL=onboarding@resend.dev  # Use your verified domain in production
RESEND_FROM_NAME=LucidPie
BASE_URL=https://www.lucidpie.com
```

### Step 5: Deploy

After adding the environment variables, Render will automatically redeploy. Emails should start working!

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `RESEND_API_KEY` | Yes | - | Your Resend API key (starts with `re_`) |
| `RESEND_FROM_EMAIL` | No | `onboarding@resend.dev` | Email address to send from (must be verified domain) |
| `RESEND_FROM_NAME` | No | `LucidPie` | Display name for emails |
| `BASE_URL` | No | `https://www.lucidpie.com` | Base URL for reset links |

## Testing

1. Go to your forgot password page
2. Enter a valid user email
3. Check your email inbox (and spam folder)
4. Click the reset link

## Troubleshooting

### Email Not Sending

1. **Check API Key**: Verify `RESEND_API_KEY` is set correctly in Render
2. **Check Logs**: Look for `[Email]` messages in Render logs
3. **Verify Domain**: If using custom domain, ensure it's verified in Resend
4. **Check Resend Dashboard**: Go to https://resend.com/emails to see delivery status

### Common Errors

- **"Invalid API key"**: Check that your API key is correct and starts with `re_`
- **"Domain not verified"**: Add and verify your domain in Resend, or use `onboarding@resend.dev` for testing
- **"Email not received"**: Check spam folder, verify email address is correct

### Free Tier Limits

Resend's free tier includes:
- 3,000 emails/month
- 100 emails/day
- Perfect for getting started!

Upgrade to paid plans for higher limits.

## Benefits of Resend

- ✅ **Easy Setup**: Just an API key, no SMTP configuration
- ✅ **Better Deliverability**: Built for transactional emails
- ✅ **Analytics**: Track email opens, clicks, and bounces
- ✅ **Reliable**: Built on AWS infrastructure
- ✅ **Developer-Friendly**: Simple API, great documentation

## Resources

- [Resend Documentation](https://resend.com/docs)
- [Resend API Reference](https://resend.com/docs/api-reference/emails)
- [Resend Dashboard](https://resend.com/emails)






