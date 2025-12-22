"""
Email service for sending transactional emails using Resend.
"""

import os
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# Resend configuration from environment variables
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL", "onboarding@resend.dev")
RESEND_FROM_NAME = os.getenv("RESEND_FROM_NAME", "LucidPie")

# Base URL for links
BASE_URL = os.getenv("BASE_URL", "https://www.lucidpie.com")


def _get_resend_client():
    """Get Resend client instance."""
    if not RESEND_API_KEY:
        return None
    try:
        from resend import Resend
        return Resend(api_key=RESEND_API_KEY)
    except ImportError:
        print("[Email] ❌ Resend package not installed. Run: pip install resend")
        return None


def _send_email(to_email: str, subject: str, html_body: str, text_body: str) -> bool:
    """Internal function to send email via Resend."""
    if not RESEND_API_KEY:
        print(f"[Email] ❌ Resend not configured. Missing RESEND_API_KEY")
        return False
    
    client = _get_resend_client()
    if not client:
        return False
    
    try:
        result = client.emails.send({
            "from": f"{RESEND_FROM_NAME} <{RESEND_FROM_EMAIL}>",
            "to": [to_email],
            "subject": subject,
            "html": html_body,
            "text": text_body,
        })
        
        if result and hasattr(result, 'id'):
            print(f"[Email] ✓ Email sent to {to_email} (ID: {result.id})")
            logger.info(f"Email sent to {to_email} (ID: {result.id})")
            return True
        else:
            print(f"[Email] ❌ Unexpected response: {result}")
            return False
    except Exception as e:
        logger.error(f"Error sending email to {to_email}: {str(e)}")
        print(f"[Email] ❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


def send_password_reset_email(to_email: str, reset_token: str) -> bool:
    """Send password reset email."""
    reset_url = f"{BASE_URL}/reset-password?token={reset_token}"
    
    html_body = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
            .button {{ display: inline-block; padding: 12px 24px; background-color: #000000; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; margin: 20px 0; }}
            .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #666; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Reset Your Password</h1>
            <p>Hello,</p>
            <p>We received a request to reset your password for your LucidPie account. Click the button below to reset your password:</p>
            <p style="text-align: center;"><a href="{reset_url}" class="button">Reset Password</a></p>
            <p>Or copy and paste this link: <span style="word-break: break-all; color: #0066cc;">{reset_url}</span></p>
            <p>This link will expire in 1 hour.</p>
            <p>If you didn't request this, you can safely ignore this email.</p>
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Reset Your Password

Hello,

We received a request to reset your password for your LucidPie account.

Click this link to reset your password:
{reset_url}

This link will expire in 1 hour.

If you didn't request this, you can safely ignore this email.

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, "Reset Your LucidPie Password", html_body, text_body)


def send_welcome_email(to_email: str, user_name: str) -> bool:
    """Send welcome email to new users."""
    dashboard_url = f"{BASE_URL}/dashboard"
    generate_url = f"{BASE_URL}/generate"
    
    html_body = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
            .button {{ display: inline-block; padding: 12px 24px; background-color: #000000; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; margin: 10px 5px; }}
            .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #666; }}
            .tip {{ background: #f5f5f5; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Welcome to LucidPie, {user_name}!</h1>
            <p>We're excited to have you on board. You now have access to AI-powered cheatsheet generation that transforms your notes into exam-ready summaries.</p>
            
            <p style="text-align: center;">
                <a href="{generate_url}" class="button">Generate Your First Cheatsheet</a>
                <a href="{dashboard_url}" class="button">Go to Dashboard</a>
            </p>
            
            <div class="tip">
                <strong>💡 Quick Tips:</strong>
                <ul>
                    <li>Upload PDFs, DOCX, PPTX, images, or text files</li>
                    <li>Use "Optimal Pages" to let AI determine the best length</li>
                    <li>Download in LaTeX, PDF, or DOCX format</li>
                    <li>You have 3 free credits to get started!</li>
                </ul>
            </div>
            
            <p>If you have any questions, feel free to reach out to our support team.</p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Welcome to LucidPie, {user_name}!

We're excited to have you on board. You now have access to AI-powered cheatsheet generation.

Get started:
- Generate your first cheatsheet: {generate_url}
- View your dashboard: {dashboard_url}

Quick Tips:
- Upload PDFs, DOCX, PPTX, images, or text files
- Use "Optimal Pages" to let AI determine the best length
- Download in LaTeX, PDF, or DOCX format
- You have 3 free credits to get started!

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, f"Welcome to LucidPie, {user_name}!", html_body, text_body)


def send_email_verification_email(to_email: str, user_name: str, verification_token: str) -> bool:
    """Send email verification email."""
    verify_url = f"{BASE_URL}/verify-email?token={verification_token}"
    
    html_body = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
            .button {{ display: inline-block; padding: 12px 24px; background-color: #000000; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; margin: 20px 0; }}
            .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #666; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Verify Your Email Address</h1>
            <p>Hello {user_name},</p>
            <p>Please verify your email address to complete your LucidPie account setup.</p>
            <p style="text-align: center;"><a href="{verify_url}" class="button">Verify Email</a></p>
            <p>Or copy and paste this link: <span style="word-break: break-all; color: #0066cc;">{verify_url}</span></p>
            <p>This link will expire in 24 hours.</p>
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Verify Your Email Address

Hello {user_name},

Please verify your email address to complete your LucidPie account setup.

Click this link: {verify_url}

This link will expire in 24 hours.

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, "Verify Your LucidPie Email Address", html_body, text_body)


def send_cheatsheet_complete_email(to_email: str, user_name: str, cheatsheet_title: str, session_id: str, page_count: int) -> bool:
    """Send email when cheatsheet generation is complete."""
    dashboard_url = f"{BASE_URL}/dashboard"
    download_url = f"{BASE_URL}/api/download/{session_id}"
    
    html_body = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
            .button {{ display: inline-block; padding: 12px 24px; background-color: #000000; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; margin: 10px 5px; }}
            .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #666; }}
            .info-box {{ background: #f5f5f5; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Your Cheatsheet is Ready! 🎉</h1>
            <p>Hello {user_name},</p>
            <p>Your cheatsheet "<strong>{cheatsheet_title}</strong>" has been generated successfully!</p>
            
            <div class="info-box">
                <p><strong>Details:</strong></p>
                <ul>
                    <li>Title: {cheatsheet_title}</li>
                    <li>Pages: {page_count}</li>
                </ul>
            </div>
            
            <p style="text-align: center;">
                <a href="{dashboard_url}" class="button">View in Dashboard</a>
            </p>
            
            <p>You can download your cheatsheet in LaTeX, PDF, or DOCX format from your dashboard.</p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Your Cheatsheet is Ready!

Hello {user_name},

Your cheatsheet "{cheatsheet_title}" has been generated successfully!

Details:
- Title: {cheatsheet_title}
- Pages: {page_count}

View and download: {dashboard_url}

You can download in LaTeX, PDF, or DOCX format.

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, f"Your Cheatsheet '{cheatsheet_title}' is Ready!", html_body, text_body)


def send_credit_low_warning_email(to_email: str, user_name: str, remaining_credits: int) -> bool:
    """Send email when user has low credits."""
    pricing_url = f"{BASE_URL}/pricing"
    dashboard_url = f"{BASE_URL}/dashboard"
    
    html_body = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
            .button {{ display: inline-block; padding: 12px 24px; background-color: #000000; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; margin: 20px 0; }}
            .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #666; }}
            .warning-box {{ background: #fff3cd; border: 1px solid #ffc107; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Low Credits Remaining</h1>
            <p>Hello {user_name},</p>
            
            <div class="warning-box">
                <p><strong>⚠️ You have {remaining_credits} credit{'s' if remaining_credits != 1 else ''} remaining.</strong></p>
            </div>
            
            <p>Don't let your cheatsheet generation stop! Upgrade to a paid plan to get unlimited credits and access to premium features.</p>
            
            <p style="text-align: center;">
                <a href="{pricing_url}" class="button">View Plans & Upgrade</a>
            </p>
            
            <p>Or check your current usage: <a href="{dashboard_url}">View Dashboard</a></p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Low Credits Remaining

Hello {user_name},

You have {remaining_credits} credit{'s' if remaining_credits != 1 else ''} remaining.

Don't let your cheatsheet generation stop! Upgrade to a paid plan to get unlimited credits.

View plans: {pricing_url}
Dashboard: {dashboard_url}

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, f"Low Credits Remaining - {remaining_credits} Left", html_body, text_body)


def send_password_changed_email(to_email: str, user_name: str) -> bool:
    """Send email when password is changed."""
    dashboard_url = f"{BASE_URL}/dashboard"
    support_url = f"{BASE_URL}"
    
    html_body = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
            .button {{ display: inline-block; padding: 12px 24px; background-color: #000000; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; margin: 20px 0; }}
            .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #666; }}
            .security-box {{ background: #d1ecf1; border: 1px solid #bee5eb; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Password Changed Successfully</h1>
            <p>Hello {user_name},</p>
            <p>Your LucidPie account password has been changed successfully.</p>
            
            <div class="security-box">
                <p><strong>🔒 Security Notice:</strong></p>
                <p>If you didn't make this change, please contact our support team immediately to secure your account.</p>
            </div>
            
            <p style="text-align: center;">
                <a href="{dashboard_url}" class="button">Go to Dashboard</a>
            </p>
            
            <p>If you have any concerns, please contact us at <a href="mailto:support@lucidpie.com">support@lucidpie.com</a></p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Password Changed Successfully

Hello {user_name},

Your LucidPie account password has been changed successfully.

Security Notice:
If you didn't make this change, please contact our support team immediately.

Dashboard: {dashboard_url}
Support: support@lucidpie.com

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, "Your LucidPie Password Has Been Changed", html_body, text_body)
