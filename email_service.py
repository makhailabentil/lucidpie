"""
Email service for sending transactional emails using Resend.
"""

import os
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# Resend configuration from environment variables
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL", "onboarding@resend.dev")  # For automatic transactional emails
RESEND_FROM_NAME = os.getenv("RESEND_FROM_NAME", "LucidPie")
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "contact@lucidpie.com")  # For customer service/contact links

# Base URL for links
BASE_URL = os.getenv("BASE_URL", "https://www.lucidpie.com")


def _get_resend_client():
    """Get Resend client instance."""
    if not RESEND_API_KEY:
        print("[Email] ❌ RESEND_API_KEY not set in environment variables")
        return None
    
    # Try to import resend package with detailed diagnostics
    try:
        import resend
        print(f"[Email] ✓ Resend package imported successfully")
        try:
            version = resend.__version__
            print(f"[Email] ✓ Resend version: {version}")
        except:
            pass
    except ImportError as e:
        print(f"[Email] ❌ Resend package not installed. Import error: {str(e)}")
        print("[Email] Run: pip install resend")
        print("[Email] Checking installed packages...")
        try:
            import subprocess
            result = subprocess.run(['pip', 'list'], capture_output=True, text=True, timeout=5)
            if 'resend' in result.stdout.lower():
                print("[Email] ⚠️ Resend appears in pip list but import failed - possible version conflict")
            else:
                print("[Email] ❌ Resend not found in installed packages")
                print("[Email] This means the Docker image needs to be rebuilt on Render")
        except Exception as check_error:
            print(f"[Email] Could not check installed packages: {check_error}")
        return None
    
    try:
        # Resend SDK v2.x uses a different import pattern
        # The module is imported, now we need to check the correct way to create a client
        import resend
        
        # Debug: Print available attributes
        print(f"[Email] Resend module attributes: {[attr for attr in dir(resend) if not attr.startswith('_')]}")
        
        # Try different client creation methods
        # Method 1: resend.Resend (if it exists as an attribute)
        if hasattr(resend, 'Resend'):
            try:
                client = resend.Resend(api_key=RESEND_API_KEY)
                print(f"[Email] ✓ Resend client created (resend.Resend)")
                return client
            except Exception as e:
                print(f"[Email] ⚠️ resend.Resend() failed: {e}")
        
        # Method 2: Check if there's a Client class
        if hasattr(resend, 'Client'):
            try:
                client = resend.Client(api_key=RESEND_API_KEY)
                print(f"[Email] ✓ Resend client created (resend.Client)")
                return client
            except Exception as e:
                print(f"[Email] ⚠️ resend.Client() failed: {e}")
        
        # Method 3: Try setting api_key on module and using it directly
        if hasattr(resend, 'api_key'):
            resend.api_key = RESEND_API_KEY
            print(f"[Email] ✓ Resend configured (module-level api_key)")
            return resend
        
        # Method 4: Try using resend module directly (v2.x might work this way)
        # Some SDKs allow setting api_key and using the module directly
        try:
            # Try setting api_key attribute
            resend.api_key = RESEND_API_KEY
            # Check if emails attribute exists and is callable
            if hasattr(resend, 'emails'):
                print(f"[Email] ✓ Using resend module directly with api_key set")
                return resend
        except Exception as e:
            print(f"[Email] ⚠️ Direct module configuration failed: {e}")
        
        # Method 5: Try resend.configure() if it exists
        if hasattr(resend, 'configure'):
            try:
                resend.configure(api_key=RESEND_API_KEY)
                print(f"[Email] ✓ Resend configured via configure() method")
                return resend
            except Exception as e:
                print(f"[Email] ⚠️ resend.configure() failed: {e}")
        
        # If all else fails, try the old import one more time with full path
        try:
            from resend.resend import Resend
            client = Resend(api_key=RESEND_API_KEY)
            print(f"[Email] ✓ Resend client created (resend.resend.Resend)")
            return client
        except ImportError:
            pass
        
        # Last resort: raise error with helpful message
        raise ImportError(f"Could not create Resend client. Available attributes: {[attr for attr in dir(resend) if not attr.startswith('_')]}")
        
    except Exception as e:
        print(f"[Email] ❌ Error creating Resend client: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


def _send_email(to_email: str, subject: str, html_body: str, text_body: str) -> bool:
    """Internal function to send email via Resend."""
    if not RESEND_API_KEY:
        print(f"[Email] ❌ Resend not configured. Missing RESEND_API_KEY")
        print(f"[Email] Check that RESEND_API_KEY is set in Render environment variables")
        return False
    
    client = _get_resend_client()
    if not client:
        print(f"[Email] ❌ Failed to create Resend client")
        return False
    
    try:
        print(f"[Email] Attempting to send email to {to_email}")
        print(f"[Email] From: {RESEND_FROM_NAME} <{RESEND_FROM_EMAIL}>")
        print(f"[Email] Subject: {subject}")
        
        # Resend SDK v2.x API: Set api_key on module, then create Emails instance
        import resend
        
        # Set the API key on the module first
        resend.api_key = RESEND_API_KEY
        print(f"[Email] Set resend.api_key on module")
        
        # Create Emails instance without arguments (it uses resend.api_key)
        emails_client = resend.Emails()
        print(f"[Email] Created Emails client: {type(emails_client)}")
        
        # Send email using the Emails instance
        result = emails_client.send({
            "from": f"{RESEND_FROM_NAME} <{RESEND_FROM_EMAIL}>",
            "to": [to_email],
            "subject": subject,
            "html": html_body,
            "text": text_body,
        })
        
        print(f"[Email] Resend API response: {result}")
        print(f"[Email] Response type: {type(result)}")
        
        # Handle different response formats from Resend SDK
        if result:
            # Check if result is a dict with 'id' key
            if isinstance(result, dict):
                email_id = result.get('id')
                if email_id:
                    print(f"[Email] ✓ Email sent to {to_email} (ID: {email_id})")
                    logger.info(f"Email sent to {to_email} (ID: {email_id})")
                    return True
                else:
                    print(f"[Email] ❌ Response missing 'id': {result}")
                    return False
            # Check if result has 'id' attribute
            elif hasattr(result, 'id'):
                print(f"[Email] ✓ Email sent to {to_email} (ID: {result.id})")
                logger.info(f"Email sent to {to_email} (ID: {result.id})")
                return True
            else:
                print(f"[Email] ❌ Unexpected response format: {result}")
                return False
        else:
            print(f"[Email] ❌ Empty response from Resend API")
            return False
            
    except Exception as e:
        logger.error(f"Error sending email to {to_email}: {str(e)}")
        print(f"[Email] ❌ Exception sending email: {str(e)}")
        print(f"[Email] Exception type: {type(e).__name__}")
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


def send_upgrade_confirmation_email(to_email: str, user_name: str, plan_name: str, plan_price: float, credits_added: int, order_id: str) -> bool:
    """Send email when user upgrades subscription."""
    dashboard_url = f"{BASE_URL}/dashboard"
    pricing_url = f"{BASE_URL}/pricing"
    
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
            .success-box {{ background: #d4edda; border: 1px solid #c3e6cb; padding: 15px; border-radius: 6px; margin: 15px 0; }}
            .receipt-box {{ background: #f5f5f5; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Upgrade Successful! 🎉</h1>
            <p>Hello {user_name},</p>
            
            <div class="success-box">
                <p><strong>✓ Your account has been upgraded to {plan_name}!</strong></p>
            </div>
            
            <div class="receipt-box">
                <p><strong>Receipt Details:</strong></p>
                <ul>
                    <li>Plan: {plan_name}</li>
                    <li>Amount: ${plan_price:.2f}</li>
                    <li>Credits Added: {credits_added if credits_added != 1000 else 'Unlimited'}</li>
                    <li>Order ID: {order_id}</li>
                </ul>
            </div>
            
            <p>You now have access to all premium features. Start generating cheatsheets with your new credits!</p>
            
            <p style="text-align: center;">
                <a href="{dashboard_url}" class="button">Go to Dashboard</a>
            </p>
            
            <p>Thank you for choosing LucidPie!</p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
                <p>Questions? Contact us at support@lucidpie.com</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Upgrade Successful!

Hello {user_name},

Your account has been upgraded to {plan_name}!

Receipt Details:
- Plan: {plan_name}
- Amount: ${plan_price:.2f}
- Credits Added: {credits_added if credits_added != 1000 else 'Unlimited'}
- Order ID: {order_id}

You now have access to all premium features.

Dashboard: {dashboard_url}

Thank you for choosing LucidPie!

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, f"Upgrade Confirmation - {plan_name} Plan", html_body, text_body)


def send_subscription_cancelled_email(to_email: str, user_name: str, plan_name: str, access_until: str) -> bool:
    """Send email when user cancels subscription."""
    dashboard_url = f"{BASE_URL}/dashboard"
    pricing_url = f"{BASE_URL}/pricing"
    support_email = "support@lucidpie.com"
    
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
            .info-box {{ background: #fff3cd; border: 1px solid #ffc107; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Subscription Cancelled</h1>
            <p>Hello {user_name},</p>
            <p>Your {plan_name} subscription has been cancelled.</p>
            
            <div class="info-box">
                <p><strong>Important:</strong> You will continue to have access to premium features until {access_until}.</p>
                <p>After this date, your account will revert to the Free plan.</p>
            </div>
            
            <p>We're sorry to see you go! If you change your mind, you can reactivate your subscription anytime.</p>
            
            <p style="text-align: center;">
                <a href="{pricing_url}" class="button">View Plans</a>
            </p>
            
            <p>We'd love to hear your feedback. What could we have done better? Reply to this email or contact us at <a href="mailto:{support_email}">{support_email}</a>.</p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""Subscription Cancelled

Hello {user_name},

Your {plan_name} subscription has been cancelled.

Important: You will continue to have access to premium features until {access_until}.
After this date, your account will revert to the Free plan.

We're sorry to see you go! If you change your mind, you can reactivate anytime.

View plans: {pricing_url}

We'd love to hear your feedback. Contact us at {support_email}.

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, "Your LucidPie Subscription Has Been Cancelled", html_body, text_body)


def send_inactive_user_reminder_email(to_email: str, user_name: str, days_inactive: int) -> bool:
    """Send email to re-engage inactive users."""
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
            .button {{ display: inline-block; padding: 12px 24px; background-color: #000000; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; margin: 20px 0; }}
            .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #666; }}
            .reminder-box {{ background: #e7f3ff; border: 1px solid #b3d9ff; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>We Miss You! 👋</h1>
            <p>Hello {user_name},</p>
            <p>It's been {days_inactive} days since you last visited LucidPie. We wanted to check in and see how you're doing!</p>
            
            <div class="reminder-box">
                <p><strong>Ready to create your next cheatsheet?</strong></p>
                <p>We've been working hard to improve the platform and make it even easier to generate study guides.</p>
            </div>
            
            <p style="text-align: center;">
                <a href="{generate_url}" class="button">Generate a Cheatsheet</a>
                <a href="{dashboard_url}" class="button">View Dashboard</a>
            </p>
            
            <p>If you have any questions or feedback, we'd love to hear from you!</p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
                <p>P.S. Don't want these reminders? You can manage your email preferences in your account settings.</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""We Miss You!

Hello {user_name},

It's been {days_inactive} days since you last visited LucidPie. We wanted to check in!

Ready to create your next cheatsheet? We've been working hard to improve the platform.

Generate a cheatsheet: {generate_url}
View dashboard: {dashboard_url}

If you have any questions or feedback, we'd love to hear from you!

Best regards,
The LucidPie Team"""
    
    return _send_email(to_email, f"We Miss You - It's Been {days_inactive} Days!", html_body, text_body)


def _get_location_from_ip(ip_address: Optional[str]) -> Optional[str]:
    """Get location information from IP address using free geolocation API."""
    if not ip_address or ip_address == "Unknown":
        return None
    
    try:
        import urllib.request
        import json
        
        # Use ip-api.com free service (no API key required, 45 requests/minute limit)
        url = f"http://ip-api.com/json/{ip_address}?fields=status,message,country,regionName,city"
        
        with urllib.request.urlopen(url, timeout=3) as response:
            data = json.loads(response.read().decode())
            
            if data.get('status') == 'success':
                location_parts = []
                if data.get('city'):
                    location_parts.append(data['city'])
                if data.get('regionName'):
                    location_parts.append(data['regionName'])
                if data.get('country'):
                    location_parts.append(data['country'])
                
                if location_parts:
                    return ", ".join(location_parts)
    except Exception as e:
        print(f"[Email] Could not get location from IP {ip_address}: {e}")
    
    return None


def send_login_notification_email(to_email: str, user_name: str, login_time: str, ip_address: Optional[str] = None) -> bool:
    """Send email notification when user logs into their account."""
    dashboard_url = f"{BASE_URL}/dashboard"
    security_url = f"{BASE_URL}/dashboard"
    support_email = "support@lucidpie.com"
    
    # Format login time nicely
    from datetime import datetime
    try:
        login_dt = datetime.fromisoformat(login_time.replace('Z', '+00:00'))
        formatted_time = login_dt.strftime("%B %d, %Y at %I:%M %p %Z")
    except:
        formatted_time = login_time
    
    # Get location from IP address
    location = _get_location_from_ip(ip_address)
    location_info = f"<p><strong>Location:</strong> {location}</p>" if location else ""
    location_text = f"Location: {location}\n" if location else ""
    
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
            .security-box {{ background: #d1ecf1; border: 1px solid #bee5eb; padding: 15px; border-radius: 6px; margin: 15px 0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>New Login Detected</h1>
            <p>Hello {user_name},</p>
            <p>We detected a new login to your LucidPie account.</p>
            
            <div class="info-box">
                <p><strong>Login Details:</strong></p>
                <p><strong>Time:</strong> {formatted_time}</p>
                {location_info}
            </div>
            
            <div class="security-box">
                <p><strong>🔒 Security Notice:</strong></p>
                <p>If this wasn't you, please secure your account immediately:</p>
                <ul>
                    <li>Change your password right away</li>
                    <li>Review your account activity</li>
                    <li>Contact our support team if you notice any suspicious activity</li>
                </ul>
            </div>
            
            <p style="text-align: center;">
                <a href="{dashboard_url}" class="button">View Dashboard</a>
            </p>
            
            <p>If you have any security concerns, please contact us immediately at <a href="mailto:{support_email}">{support_email}</a>.</p>
            
            <div class="footer">
                <p>Best regards,<br>The LucidPie Team</p>
                <p style="font-size: 11px; color: #999;">This is an automated security notification. If you didn't log in, please secure your account immediately.</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    text_body = f"""New Login Detected

Hello {user_name},

We detected a new login to your LucidPie account.

Login Details:
Time: {formatted_time}
{location_text}
Security Notice:
If this wasn't you, please secure your account immediately:
- Change your password right away
- Review your account activity
- Contact our support team if you notice any suspicious activity

View Dashboard: {dashboard_url}

If you have any security concerns, please contact us immediately at {support_email}.

Best regards,
The LucidPie Team

This is an automated security notification. If you didn't log in, please secure your account immediately."""
    
    return _send_email(to_email, "New Login to Your LucidPie Account", html_body, text_body)
