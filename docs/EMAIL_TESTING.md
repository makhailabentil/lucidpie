# Email Testing Guide

This guide explains how to test all automatic emails in LucidPie.

## Quick Test: Send All Emails at Once

Use the admin test endpoint to send all email types to a test email address:

```bash
curl -X GET "https://www.lucidpie.com/api/admin/test-emails?test_email=your-email@example.com" \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN"
```

This will send all 6 email types:
1. Welcome Email
2. Password Reset Email
3. Email Verification Email
4. Cheatsheet Complete Email
5. Credit Low Warning Email
6. Password Changed Email

## Individual Email Testing

### 1. Welcome Email
**Trigger:** User signs up

**Test:**
1. Go to https://www.lucidpie.com/signup
2. Create a new account with a test email
3. Check email inbox for welcome email

**Expected:** Email with welcome message, tips, and links to generate first cheatsheet

---

### 2. Password Reset Email
**Trigger:** User requests password reset

**Test:**
1. Go to https://www.lucidpie.com/forgot-password
2. Enter a valid user email
3. Check email inbox for reset link

**Expected:** Email with password reset button/link (expires in 1 hour)

---

### 3. Email Verification Email
**Trigger:** Currently manual (can be integrated into signup flow)

**Test via API:**
```bash
# This would be called during signup if email verification is enabled
# For now, test via admin endpoint above
```

**Expected:** Email with verification link (expires in 24 hours)

---

### 4. Cheatsheet Complete Email
**Trigger:** Cheatsheet generation completes

**Test:**
1. Log in to your account
2. Go to https://www.lucidpie.com/generate
3. Upload a file and generate a cheatsheet
4. Wait for generation to complete
5. Check email inbox

**Expected:** Email confirming cheatsheet is ready with title, page count, and link to dashboard

---

### 5. Credit Low Warning Email
**Trigger:** User has 1-2 credits remaining after generation

**Test:**
1. Use credits until you have 2 or fewer remaining
2. Generate another cheatsheet
3. Check email inbox after generation completes

**Expected:** Warning email about low credits with upgrade link

**Note:** Only sends if credits are between 1-2 (not 0, not unlimited)

---

### 6. Password Changed Email
**Trigger:** User successfully resets password

**Test:**
1. Go to https://www.lucidpie.com/forgot-password
2. Request password reset
3. Check email and click reset link
4. Set new password
5. Check email inbox for confirmation

**Expected:** Security notification confirming password change

---

## Testing Checklist

- [ ] Welcome email sent on signup
- [ ] Password reset email sent and link works
- [ ] Email verification email (if enabled)
- [ ] Cheatsheet complete email sent after generation
- [ ] Credit low warning sent when credits are low
- [ ] Password changed email sent after password reset
- [ ] All emails render correctly on mobile
- [ ] All links in emails work correctly
- [ ] Plain text versions are readable

## Common Issues

### Emails Not Sending

1. **Check Resend API Key:**
   - Verify `RESEND_API_KEY` is set in Render
   - Check Render logs for `[Email]` messages

2. **Check Email Address:**
   - Ensure test email is valid
   - Check spam/junk folder
   - Verify email domain isn't blocked

3. **Check Resend Dashboard:**
   - Go to https://resend.com/emails
   - See delivery status and any errors

### Emails Going to Spam

- Verify your domain in Resend (recommended for production)
- Use a verified sender email
- Avoid spam trigger words in content
- Ensure proper email formatting

### Links Not Working

- Verify `BASE_URL` environment variable is correct
- Check that links use HTTPS in production
- Test links in different email clients

## Production Testing

Before going live:

1. **Test with Real Email:**
   - Use your actual email address
   - Test on mobile and desktop
   - Test in different email clients (Gmail, Outlook, etc.)

2. **Verify All Triggers:**
   - Test each email type through actual user actions
   - Don't rely only on test endpoint

3. **Check Deliverability:**
   - Monitor Resend dashboard for bounces
   - Check spam rates
   - Verify domain reputation

4. **Monitor Logs:**
   - Watch Render logs for email sending errors
   - Set up alerts for email failures

## Email Content Customization

All email templates are in `lucidpie/email_service.py`. You can customize:
- HTML styling
- Text content
- Button colors
- Footer information
- Branding elements

## Support

If emails aren't working:
1. Check Render logs for `[Email]` messages
2. Check Resend dashboard: https://resend.com/emails
3. Verify environment variables are set correctly
4. Test with admin endpoint first to isolate issues

