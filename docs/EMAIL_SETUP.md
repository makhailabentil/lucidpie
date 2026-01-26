# Email Setup Guide

This guide explains how to configure email sending for password reset functionality.

## Environment Variables

Add the following environment variables to your Render service (or `.env` file for local development):

### Required for Email Sending

```bash
# SMTP Server Configuration
SMTP_HOST=smtp.gmail.com          # Your SMTP server hostname
SMTP_PORT=587                     # SMTP port (587 for TLS, 465 for SSL)
SMTP_USER=your-email@gmail.com    # Your SMTP username/email
SMTP_PASSWORD=your-app-password   # Your SMTP password or app password
SMTP_FROM_EMAIL=your-email@gmail.com  # Email address to send from
SMTP_FROM_NAME=LucidPie           # Display name for emails
SMTP_USE_TLS=true                 # Use TLS encryption (true/false)
SMTP_USE_SSL=false                # Use SSL encryption (true/false)

# Base URL for reset links
BASE_URL=https://www.lucidpie.com
```

## Common SMTP Providers

### Gmail

1. **Enable 2-Step Verification** on your Google account
2. **Generate an App Password**:
   - Go to https://myaccount.google.com/apppasswords
   - Select "Mail" and "Other (Custom name)"
   - Enter "LucidPie" as the name
   - Copy the generated 16-character password

3. **Configuration**:
```bash
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-16-char-app-password
SMTP_FROM_EMAIL=your-email@gmail.com
SMTP_FROM_NAME=LucidPie
SMTP_USE_TLS=true
SMTP_USE_SSL=false
```

### SendGrid

1. **Create a SendGrid account** at https://sendgrid.com
2. **Create an API Key** with "Mail Send" permissions
3. **Configuration**:
```bash
SMTP_HOST=smtp.sendgrid.net
SMTP_PORT=587
SMTP_USER=apikey
SMTP_PASSWORD=your-sendgrid-api-key
SMTP_FROM_EMAIL=noreply@lucidpie.com
SMTP_FROM_NAME=LucidPie
SMTP_USE_TLS=true
SMTP_USE_SSL=false
```

### Mailgun

1. **Create a Mailgun account** at https://www.mailgun.com
2. **Get your SMTP credentials** from the Mailgun dashboard
3. **Configuration**:
```bash
SMTP_HOST=smtp.mailgun.org
SMTP_PORT=587
SMTP_USER=your-mailgun-smtp-username
SMTP_PASSWORD=your-mailgun-smtp-password
SMTP_FROM_EMAIL=noreply@your-domain.com
SMTP_FROM_NAME=LucidPie
SMTP_USE_TLS=true
SMTP_USE_SSL=false
```

### Outlook/Hotmail

```bash
SMTP_HOST=smtp-mail.outlook.com
SMTP_PORT=587
SMTP_USER=your-email@outlook.com
SMTP_PASSWORD=your-password
SMTP_FROM_EMAIL=your-email@outlook.com
SMTP_FROM_NAME=LucidPie
SMTP_USE_TLS=true
SMTP_USE_SSL=false
```

## Testing Email Configuration

### Local Testing

1. Set up your `.env` file with SMTP credentials
2. Test the forgot password functionality
3. Check your email inbox for the reset link

### Production Testing

1. Add environment variables to Render
2. Test the forgot password flow
3. Check email delivery and spam folder if needed

## Troubleshooting

### Email Not Sending

1. **Check SMTP credentials**: Verify all environment variables are set correctly
2. **Check logs**: Look for `[Email]` messages in Render logs
3. **Test SMTP connection**: Try connecting manually using a mail client
4. **Check firewall**: Ensure SMTP ports (587, 465) are not blocked

### Common Errors

- **"Authentication failed"**: Check username/password
- **"Connection refused"**: Check SMTP_HOST and SMTP_PORT
- **"TLS/SSL error"**: Try switching between TLS and SSL
- **"Email not received"**: Check spam folder, verify FROM email is valid

### Fallback Behavior

If SMTP is not configured, the system will:
- Log the reset link to console (for development)
- Still return success to prevent email enumeration
- Not actually send emails

## Security Notes

- **Never commit SMTP passwords** to version control
- **Use app passwords** instead of main account passwords when possible
- **Rotate credentials** periodically
- **Use environment variables** for all sensitive configuration
- **Enable 2FA** on email accounts used for SMTP

## Email Template

The password reset email includes:
- Professional HTML formatting
- Clear call-to-action button
- Plain text fallback
- Security information (expiration time)
- Branding (LucidPie)

You can customize the email template in `lucidpie/email_service.py`.






