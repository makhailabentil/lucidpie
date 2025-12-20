"""
Email service for sending password reset emails and other notifications using Resend.
"""

import os
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# Resend configuration from environment variables
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL", "onboarding@resend.dev")
RESEND_FROM_NAME = os.getenv("RESEND_FROM_NAME", "LucidPie")

# Base URL for reset links
BASE_URL = os.getenv("BASE_URL", "https://www.lucidpie.com")


def send_password_reset_email(to_email: str, reset_token: str) -> bool:
    """
    Send password reset email to user using Resend.
    
    Args:
        to_email: User's email address
        reset_token: Password reset token
        
    Returns:
        True if email was sent successfully, False otherwise
    """
    # Check Resend configuration
    print(f"[Email] Attempting to send password reset email to {to_email}")
    print(f"[Email] RESEND_API_KEY configured: {'Yes' if RESEND_API_KEY else 'No'}")
    print(f"[Email] RESEND_FROM_EMAIL: {RESEND_FROM_EMAIL}")
    print(f"[Email] BASE_URL: {BASE_URL}")
    
    if not RESEND_API_KEY:
        logger.warning("Resend API key not configured. Email sending disabled.")
        print(f"[Email] ❌ Resend not configured. Missing RESEND_API_KEY environment variable.")
        print(f"[Email] To enable email sending, add RESEND_API_KEY to Render environment variables.")
        print(f"[Email] Get your API key from: https://resend.com/api-keys")
        print(f"[Email] Would send reset link to {to_email}: {BASE_URL}/reset-password?token={reset_token}")
        return False
    
    try:
        from resend import Resend
        
        reset_url = f"{BASE_URL}/reset-password?token={reset_token}"
        
        # Initialize Resend client
        resend = Resend(api_key=RESEND_API_KEY)
        
        # Email HTML body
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
        
        # Email plain text body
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
        
        # Send email via Resend
        print(f"[Email] Sending email via Resend to {to_email}...")
        result = resend.emails.send({
            "from": f"{RESEND_FROM_NAME} <{RESEND_FROM_EMAIL}>",
            "to": [to_email],
            "subject": "Reset Your LucidPie Password",
            "html": html_body,
            "text": text_body,
        })
        
        if result and hasattr(result, 'id'):
            print(f"[Email] ✓ Email sent successfully to {to_email} (ID: {result.id})")
            logger.info(f"Password reset email sent successfully to {to_email} (ID: {result.id})")
            return True
        else:
            print(f"[Email] ❌ Unexpected response from Resend: {result}")
            logger.error(f"Unexpected response from Resend: {result}")
            return False
        
    except ImportError:
        logger.error("Resend package not installed. Install with: pip install resend")
        print(f"[Email] ❌ Resend package not installed. Run: pip install resend")
        return False
    except Exception as e:
        logger.error(f"Error sending password reset email to {to_email}: {str(e)}")
        print(f"[Email] ❌ Error sending email to {to_email}: {str(e)}")
        import traceback
        traceback.print_exc()
        return False
