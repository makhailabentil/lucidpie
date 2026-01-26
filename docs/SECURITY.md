# Security Implementation for LucidPie

This document describes the security measures implemented to ensure the website passes security scanners like McAfee WebAdvisor, OWASP security checks, and other industry-standard security tools.

## Security Headers

The application implements comprehensive security headers via the `SecurityHeadersMiddleware` class. These headers are automatically added to all HTTP responses.

### Implemented Security Headers

1. **Content-Security-Policy (CSP)**
   - Restricts resource loading to trusted sources
   - Allows necessary external services (Google OAuth, OpenAI, Anthropic, PayPal)
   - Prevents XSS attacks by controlling script execution
   - Policy includes:
     - `default-src 'self'` - Default to same origin
     - `script-src` - Allows scripts from self, Google services, PayPal
     - `style-src` - Allows styles from self and Google Fonts
     - `font-src` - Allows fonts from self, Google Fonts, and data URIs
     - `img-src` - Allows images from any HTTPS/HTTP source
     - `connect-src` - Allows API connections to trusted services
     - `frame-src` - Allows iframes from self and Google/PayPal
     - `object-src 'none'` - Blocks plugins
     - `upgrade-insecure-requests` - Forces HTTPS

2. **X-Content-Type-Options: nosniff**
   - Prevents MIME type sniffing
   - Forces browsers to respect declared content types

3. **X-Frame-Options: SAMEORIGIN**
   - Prevents clickjacking attacks
   - Allows framing only from same origin

4. **X-XSS-Protection: 1; mode=block**
   - Enables browser XSS filtering
   - Blocks pages when XSS is detected

5. **Referrer-Policy: strict-origin-when-cross-origin**
   - Controls referrer information sent with requests
   - Balances privacy and functionality

6. **Permissions-Policy**
   - Disables unnecessary browser features (geolocation, microphone, camera, etc.)
   - Reduces attack surface

7. **X-Permitted-Cross-Domain-Policies: none**
   - Prevents Flash/PDF cross-domain policies
   - Blocks cross-domain data loading

8. **Strict-Transport-Security (HSTS)**
   - Forces HTTPS connections
   - Prevents protocol downgrade attacks
   - Only enabled in production/HTTPS environments
   - Max-age: 1 year, includes subdomains, preload enabled

9. **Server Header Removal**
   - Removes server identification header
   - Prevents information disclosure

## Additional Security Measures

### robots.txt
- Serves `/robots.txt` endpoint for search engine crawlers
- Allows general crawling but blocks `/api/` and `/admin/` paths
- Includes sitemap reference

### HTTPS Enforcement
- All external resources use HTTPS
- CSP includes `upgrade-insecure-requests` directive
- HSTS header enforces HTTPS in production

### CORS Configuration
- CORS middleware configured with allowed origins from environment
- Credentials allowed only for trusted origins
- Methods and headers restricted appropriately

## McAfee WebAdvisor Compliance

To ensure your website passes McAfee WebAdvisor:

1. **Submit Your Site for Review**
   - Visit: https://www.siteadvisor.com/sitereview.html
   - Enter your website URL: `https://www.lucidpie.com`
   - Click "Request a Review"
   - McAfee will scan your site for security issues

2. **Common Issues to Avoid**
   - ✅ No malware or malicious content
   - ✅ Valid SSL certificate (HTTPS)
   - ✅ Security headers properly configured (implemented)
   - ✅ No suspicious redirects
   - ✅ Clean reputation (no blacklisting)
   - ✅ No phishing content
   - ✅ Proper content security policy (implemented)

3. **Verification Steps**
   - After submitting, wait 24-48 hours for review
   - Check status at: https://www.siteadvisor.com/sitereview.html
   - If flagged, review and fix any security issues
   - Resubmit after fixes are deployed

## Testing Security Headers

You can verify security headers are working using:

1. **Browser Developer Tools**
   - Open Network tab
   - Check Response Headers for security headers

2. **Online Security Scanners**
   - https://securityheaders.com/
   - https://observatory.mozilla.org/
   - https://www.ssllabs.com/ssltest/

3. **Command Line**
   ```bash
   curl -I https://www.lucidpie.com
   ```

## Maintenance

- Review CSP policy periodically as external services are added
- Update HSTS max-age if needed
- Monitor security scanner reports
- Keep dependencies updated for security patches

## Environment Variables

The security middleware uses these environment variables:

- `BASE_URL` - Base URL for CSP policy (default: `https://www.lucidpie.com`)
- `PRODUCTION` - Enables HSTS when set to `true`

## Notes

- CSP policy may need adjustment if new external services are integrated
- Some inline scripts are allowed (`unsafe-inline`) for compatibility - consider migrating to nonces in the future
- `unsafe-eval` is allowed for certain JavaScript frameworks - review if this can be removed






