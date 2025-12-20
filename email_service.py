"""
Email service for sending password reset emails and other notifications.
"""

import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# Email configuration from environment variables
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", SMTP_USER)
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "LucidPie")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "false").lower() == "true"

# Base URL for reset links
BASE_URL = os.getenv("BASE_URL", "https://www.lucidpie.com")


def send_password_reset_email(to_email: str, reset_token: str) -> bool:
    """
    Send password reset email to user.
    
    Args:
        to_email: User's email address
        reset_token: Password reset token
        
    Returns:
        True if email was sent successfully, False otherwise
    """
    # Check SMTP configuration
    print(f"[Email] Attempting to send password reset email to {to_email}")
    print(f"[Email] SMTP_HOST: {SMTP_HOST}")
    print(f"[Email] SMTP_PORT: {SMTP_PORT}")
    print(f"[Email] SMTP_USER configured: {'Yes' if SMTP_USER else 'No'}")
    print(f"[Email] SMTP_PASSWORD configured: {'Yes' if SMTP_PASSWORD else 'No'}")
    print(f"[Email] SMTP_FROM_EMAIL: {SMTP_FROM_EMAIL}")
    print(f"[Email] BASE_URL: {BASE_URL}")
    
    if not SMTP_USER or not SMTP_PASSWORD:
        logger.warning("SMTP credentials not configured. Email sending disabled.")
        print(f"[Email] ❌ SMTP not configured. Missing SMTP_USER or SMTP_PASSWORD environment variables.")
        print(f"[Email] To enable email sending, configure SMTP credentials in Render environment variables.")
        print(f"[Email] Would send reset link to {to_email}: {BASE_URL}/reset-password?token={reset_token}")
        return False
    
    try:
        reset_url = f"{BASE_URL}/reset-password?token={reset_token}"
        
        # Create email message
        msg = MIMEMultipart('alternative')
        msg['Subject'] = "Reset Your LucidPie Password"
        msg['From'] = f"{SMTP_FROM_NAME} <{SMTP_FROM_EMAIL}>"
        msg['To'] = to_email
        
        # Email body (HTML and plain text)
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                body {{
                    font-family: Arial, sans-serif;
                    line-height: 1.6;
                    color: #333;
                }}
                .container {{
                    max-width: 600px;
                    margin: 0 auto;
                    padding: 20px;
                }}
                .button {{
                    display: inline-block;
                    padding: 12px 24px;
                    background-color: #000000;
                    color: #ffffff;
                    text-decoration: none;
                    border-radius: 6px;
                    font-weight: 600;
                    margin: 20px 0;
                }}
                .button:hover {{
                    background-color: #333333;
                }}
                .footer {{
                    margin-top: 30px;
                    padding-top: 20px;
                    border-top: 1px solid #e0e0e0;
                    font-size: 12px;
                    color: #666;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Reset Your Password</h1>
                <p>Hello,</p>
                <p>We received a request to reset your password for your LucidPie account. Click the button below to reset your password:</p>
                <p style="text-align: center;">
                    <a href="{reset_url}" class="button">Reset Password</a>
                </p>
                <p>Or copy and paste this link into your browser:</p>
                <p style="word-break: break-all; color: #0066cc;">{reset_url}</p>
                <p>This link will expire in 1 hour.</p>
                <p>If you didn't request a password reset, you can safely ignore this email.</p>
                <div class="footer">
                    <p>Best regards,<br>The LucidPie Team</p>
                    <p>This is an automated message. Please do not reply to this email.</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        text_body = f"""
        Reset Your Password
        
        Hello,
        
        We received a request to reset your password for your LucidPie account.
        
        Click the following link to reset your password:
        {reset_url}
        
        This link will expire in 1 hour.
        
        If you didn't request a password reset, you can safely ignore this email.
        
        Best regards,
        The LucidPie Team
        
        This is an automated message. Please do not reply to this email.
        """
        
        # Attach both HTML and plain text versions
        msg.attach(MIMEText(text_body, 'plain'))
        msg.attach(MIMEText(html_body, 'html'))
        
        # Send email
        if SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
            if SMTP_USE_TLS:
                server.starttls()
        
        print(f"[Email] Connecting to SMTP server {SMTP_HOST}:{SMTP_PORT}...")
        server.login(SMTP_USER, SMTP_PASSWORD)
        print(f"[Email] ✓ SMTP authentication successful")
        
        print(f"[Email] Sending email to {to_email}...")
        server.send_message(msg)
        server.quit()
        print(f"[Email] ✓ Email sent successfully to {to_email}")
        
        logger.info(f"Password reset email sent successfully to {to_email}")
        return True
        
    except smtplib.SMTPAuthenticationError as e:
        logger.error(f"SMTP authentication failed: {str(e)}")
        print(f"[Email] ❌ SMTP Authentication Error: {str(e)}")
        print(f"[Email] Check that SMTP_USER and SMTP_PASSWORD are correct")
        import traceback
        traceback.print_exc()
        return False
    except smtplib.SMTPException as e:
        logger.error(f"SMTP error: {str(e)}")
        print(f"[Email] ❌ SMTP Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return False
    except Exception as e:
        logger.error(f"Error sending password reset email to {to_email}: {str(e)}")
        print(f"[Email] ❌ Unexpected error sending email to {to_email}: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

