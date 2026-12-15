"""
Payment processing for Cheatsheet Generator.
Supports PayPal integration using PayPal REST API.
"""

import os
import json
import base64
from typing import Optional, Dict
from datetime import datetime, timezone
from urllib.parse import quote
import httpx

# PayPal configuration
PAYPAL_CLIENT_ID = os.getenv("PAYPAL_CLIENT_ID", "")
PAYPAL_CLIENT_SECRET = os.getenv("PAYPAL_CLIENT_SECRET", "")
PAYPAL_MODE = os.getenv("PAYPAL_MODE", "sandbox")  # sandbox or live

# PayPal API endpoints
if PAYPAL_MODE == "live":
    PAYPAL_BASE_URL = "https://api-m.paypal.com"
else:
    PAYPAL_BASE_URL = "https://api-m.sandbox.paypal.com"

PAYPAL_ACCESS_TOKEN_URL = f"{PAYPAL_BASE_URL}/v1/oauth2/token"
PAYPAL_ORDERS_URL = f"{PAYPAL_BASE_URL}/v2/checkout/orders"

# Pricing plans
PRICING_PLANS = {
    "single": {
        "name": "Single Use",
        "credits": 1,
        "price": 1.99,
        "description": "1 cheatsheet generation",
        "features": ["basic_generation"],
        "academic_resources_access": False,
        "discussion_access": False
    },
    "starter": {
        "name": "Starter",
        "credits": 5,
        "price": 4.99,
        "description": "5 cheatsheet generations",
        "features": ["basic_generation"],
        "academic_resources_access": False,
        "discussion_access": False
    },
    "pro": {
        "name": "Pro",
        "credits": 20,
        "price": 9.99,
        "description": "20 cheatsheet generations + Enhanced with textbooks",
        "features": ["basic_generation", "academic_resources_access", "enhanced_generation"],
        "academic_resources_access": True,  # Can search and use legal academic resources (OER)
        "discussion_access": False
    },
    "unlimited": {
        "name": "Unlimited",
        "credits": -1,  # -1 means unlimited (treated as 1000 credits)
        "price": 14.99,
        "description": "Unlimited generations + Textbooks + AI Discussion",
        "features": ["basic_generation", "academic_resources_access", "enhanced_generation", "discussion_access"],
        "academic_resources_access": True,  # Can search and use legal academic resources (OER)
        "discussion_access": True  # ChatGPT-style discussion with books
    }
}


def get_pricing_plans() -> Dict:
    """Get available pricing plans."""
    return PRICING_PLANS


def get_paypal_access_token() -> Optional[str]:
    """Get PayPal OAuth access token."""
    if not PAYPAL_CLIENT_ID or not PAYPAL_CLIENT_SECRET:
        print("⚠ PayPal credentials not configured")
        return None
    
    credentials = f"{PAYPAL_CLIENT_ID}:{PAYPAL_CLIENT_SECRET}"
    encoded_credentials = base64.b64encode(credentials.encode()).decode()
    
    try:
        response = httpx.post(
            PAYPAL_ACCESS_TOKEN_URL,
            headers={
                "Authorization": f"Basic {encoded_credentials}",
                "Content-Type": "application/x-www-form-urlencoded"
            },
            data={"grant_type": "client_credentials"},
            timeout=10.0
        )
        
        if response.status_code == 200:
            data = response.json()
            return data.get("access_token")
        else:
            print(f"⚠ PayPal token request failed: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"⚠ Error getting PayPal token: {e}")
        return None


def create_paypal_order(plan_id: str, user_id: str, return_url: str, cancel_url: str) -> Optional[Dict]:
    """
    Create a PayPal order using PayPal Orders API.
    
    Args:
        plan_id: Pricing plan ID
        user_id: User ID making the purchase
        return_url: URL to redirect after successful payment
        cancel_url: URL to redirect if payment is cancelled
    
    Returns:
        Dict with order_id and approval_url, or None if failed
    """
    if plan_id not in PRICING_PLANS:
        return None
    
    plan = PRICING_PLANS[plan_id]
    access_token = get_paypal_access_token()
    
    if not access_token:
        return None
    
    # Build application context
    application_context = {
        "brand_name": "LucidPie",
        "landing_page": "BILLING",
        "user_action": "PAY_NOW",
        "return_url": return_url,
        "cancel_url": cancel_url
    }
    
    # Create order payload with enhanced description
    order_data = {
        "intent": "CAPTURE",
        "purchase_units": [{
            "reference_id": f"plan_{plan_id}_{user_id}",
            "description": f"{plan['name']} Plan - {plan['description']}",
            "amount": {
                "currency_code": "USD",
                "value": f"{plan['price']:.2f}"
            }
        }],
        "application_context": application_context
    }
    
    try:
        response = httpx.post(
            PAYPAL_ORDERS_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "Prefer": "return=representation"
            },
            json=order_data,
            timeout=10.0
        )
        
        if response.status_code == 201:
            order = response.json()
            order_id = order["id"]
            
            # Find approval URL
            approval_url = None
            for link in order.get("links", []):
                if link.get("rel") == "approve":
                    approval_url = link.get("href")
                    break
            
            return {
                "order_id": order_id,
                "plan_id": plan_id,
                "approval_url": approval_url,
                "status": order.get("status", "CREATED")
            }
        else:
            print(f"⚠ PayPal order creation failed: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"⚠ Error creating PayPal order: {e}")
        return None


def capture_paypal_order(order_id: str) -> Optional[Dict]:
    """
    Capture a PayPal order after user approval.
    
    Args:
        order_id: PayPal order ID
    
    Returns:
        Dict with payment details if successful, None if failed
    """
    access_token = get_paypal_access_token()
    if not access_token:
        return None
    
    try:
        response = httpx.post(
            f"{PAYPAL_ORDERS_URL}/{order_id}/capture",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "Prefer": "return=representation"
            },
            timeout=10.0
        )
        
        if response.status_code == 201:
            return response.json()
        else:
            print(f"⚠ PayPal capture failed: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"⚠ Error capturing PayPal order: {e}")
        return None


def verify_paypal_payment(order_id: str) -> bool:
    """
    Verify a PayPal payment by checking order status.
    
    Args:
        order_id: PayPal order ID
    
    Returns:
        True if payment is verified and completed, False otherwise
    """
    access_token = get_paypal_access_token()
    if not access_token:
        return False
    
    try:
        response = httpx.get(
            f"{PAYPAL_ORDERS_URL}/{order_id}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json"
            },
            timeout=10.0
        )
        
        if response.status_code == 200:
            order = response.json()
            status = order.get("status", "")
            
            # Check if order is completed
            if status == "COMPLETED":
                return True
            
            # Check if order has captured payment
            purchase_units = order.get("purchase_units", [])
            if purchase_units:
                payments = purchase_units[0].get("payments", {})
                captures = payments.get("captures", [])
                if captures:
                    capture_status = captures[0].get("status", "")
                    return capture_status == "COMPLETED"
            
            return False
        else:
            print(f"⚠ PayPal verification failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"⚠ Error verifying PayPal payment: {e}")
        return False


def process_payment(user_id: str, plan_id: str, order_id: str) -> bool:
    """
    Process a completed payment and add credits to user.
    
    Args:
        user_id: User ID making the purchase
        plan_id: Pricing plan ID
        order_id: PayPal order ID
    
    Returns:
        True if payment processed successfully, False otherwise
    """
    from .auth import add_credits
    
    if plan_id not in PRICING_PLANS:
        print(f"⚠ Invalid plan_id: {plan_id}")
        return False
    
    plan = PRICING_PLANS[plan_id]
    
    # First, capture the order if not already captured
    capture_result = capture_paypal_order(order_id)
    if not capture_result:
        print(f"⚠ Failed to capture PayPal order: {order_id}")
        return False
    
    # Verify payment status
    status = capture_result.get("status", "")
    if status != "COMPLETED":
        print(f"⚠ PayPal order not completed. Status: {status}")
        return False
    
    # Verify payment amount matches plan
    purchase_units = capture_result.get("purchase_units", [])
    if purchase_units:
        amount = purchase_units[0].get("payments", {}).get("captures", [{}])[0].get("amount", {})
        paid_amount = float(amount.get("value", 0))
        expected_amount = plan["price"]
        
        if abs(paid_amount - expected_amount) > 0.01:  # Allow small floating point differences
            print(f"⚠ Payment amount mismatch. Expected: ${expected_amount}, Paid: ${paid_amount}")
            return False
    
    # Add credits to user
    if plan["credits"] == -1:
        # Unlimited plan - add 1000 credits as "unlimited"
        add_credits(user_id, 1000)
        print(f"✓ Added unlimited credits (1000) to user {user_id}")
    else:
        add_credits(user_id, plan["credits"])
        print(f"✓ Added {plan['credits']} credits to user {user_id}")
    
    # Update user's subscription tier
    from .auth import load_users, save_users, find_user_by_email
    users = load_users()
    user_email = None
    for email, user in users.items():
        if user.get("user_id") == user_id:
            user["subscription"] = plan_id  # Set subscription to plan_id (e.g., "pro", "unlimited")
            user_email = email
            save_users(users)
            print(f"✓ Updated user {user_id} subscription to {plan_id}")
            break
    
    # Send upgrade confirmation email
    if user_email:
        try:
            from .email_service import send_upgrade_confirmation_email
            user = find_user_by_email(user_email)
            if user:
                credits_to_add = 1000 if plan["credits"] == -1 else plan["credits"]
                send_upgrade_confirmation_email(
                    user_email,
                    user.get("name", "User"),
                    plan["name"],
                    plan["price"],
                    credits_to_add,
                    order_id
                )
        except Exception as e:
            print(f"[Payment] Warning: Could not send upgrade email: {str(e)}")
    
    return True



# ============================================================================ Plans (Free / Plus / Pro) + top-ups
# One-time PayPal orders that buy a month or a year of a plan (no auto-renew yet), or a pack of extra questions.
# reference_id format: "lp|<purchase_id>|<user_id>" (purchase ids contain underscores, so "|" separates).

def create_plan_order(purchase_id: str, user_id: str, return_url: str, cancel_url: str) -> Optional[Dict]:
    try:
        from lucidpie.plans import PURCHASES, PURCHASE_LABELS
    except ImportError:  # pragma: no cover
        from plans import PURCHASES, PURCHASE_LABELS  # type: ignore
    if purchase_id not in PURCHASES:
        return None
    p = PURCHASES[purchase_id]
    access_token = get_paypal_access_token()
    if not access_token:
        return None
    order_data = {
        "intent": "CAPTURE",
        "purchase_units": [{
            "reference_id": f"lp|{purchase_id}|{user_id}",
            "custom_id": f"lp|{purchase_id}|{user_id}",
            "description": PURCHASE_LABELS.get(purchase_id, "LucidPie"),
            "amount": {"currency_code": "USD", "value": f"{p['price']:.2f}"},
        }],
        "application_context": {
            "brand_name": "LucidPie",
            "landing_page": "BILLING",
            "user_action": "PAY_NOW",
            "shipping_preference": "NO_SHIPPING",
            "return_url": return_url,
            "cancel_url": cancel_url,
        },
    }
    try:
        response = httpx.post(
            PAYPAL_ORDERS_URL,
            headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json",
                     "Prefer": "return=representation"},
            json=order_data,
            timeout=10.0,
        )
        if response.status_code != 201:
            print(f"⚠ PayPal order creation failed: {response.status_code} - {response.text}")
            return None
        order = response.json()
        approval_url = next((l.get("href") for l in order.get("links", []) if l.get("rel") in ("approve", "payer-action")), None)
        return {"order_id": order["id"], "purchase_id": purchase_id, "approval_url": approval_url,
                "status": order.get("status", "CREATED")}
    except Exception as e:  # noqa: BLE001
        print(f"⚠ Error creating PayPal order: {e}")
        return None


def get_paypal_order(order_id: str) -> Optional[Dict]:
    access_token = get_paypal_access_token()
    if not access_token:
        return None
    try:
        r = httpx.get(f"{PAYPAL_ORDERS_URL}/{order_id}", headers={"Authorization": f"Bearer {access_token}"}, timeout=10.0)
        return r.json() if r.status_code == 200 else None
    except Exception as e:  # noqa: BLE001
        print(f"⚠ Error reading PayPal order: {e}")
        return None


def parse_plan_reference(order: Dict) -> Optional[tuple]:
    """(purchase_id, user_id) from a captured / fetched order, or None if it is not a plan order."""
    units = (order or {}).get("purchase_units") or []
    if not units:
        return None
    ref = units[0].get("reference_id") or units[0].get("custom_id") or ""
    parts = str(ref).split("|")
    if len(parts) == 3 and parts[0] == "lp":
        return parts[1], parts[2]
    return None


def _captured_amount(order: Dict) -> Optional[float]:
    try:
        cap = order["purchase_units"][0]["payments"]["captures"][0]
        if cap.get("status") not in (None, "COMPLETED"):
            return None
        return float(cap["amount"]["value"])
    except Exception:  # noqa: BLE001
        try:
            return float(order["purchase_units"][0]["amount"]["value"]) if order.get("status") == "COMPLETED" else None
        except Exception:  # noqa: BLE001
            return None


def apply_plan_order(user_id: str, order_id: str, order: Dict) -> Dict:
    """Give the buyer what they paid for, once. `order` is the capture result (or the order fetched after it
    was captured). Returns {"ok": bool, "message": str, ...}. Safe to call again for the same order."""
    try:
        from lucidpie.plans import PURCHASES, PLANS, extend_plan, plan_for_user_record
        from lucidpie import usage_meter
        from lucidpie.auth import load_users, save_users
    except ImportError:  # pragma: no cover
        from plans import PURCHASES, PLANS, extend_plan, plan_for_user_record  # type: ignore
        import usage_meter  # type: ignore
        from auth import load_users, save_users  # type: ignore

    ref = parse_plan_reference(order)
    if not ref:
        return {"ok": False, "message": "This order is not a LucidPie plan order."}
    purchase_id, ref_user = ref
    if ref_user != user_id:
        return {"ok": False, "message": "This order belongs to a different account."}
    if purchase_id not in PURCHASES:
        return {"ok": False, "message": "Unknown purchase."}
    if order.get("status") != "COMPLETED":
        return {"ok": False, "message": "The payment has not completed yet."}
    p = PURCHASES[purchase_id]
    paid = _captured_amount(order)
    if paid is None or abs(paid - float(p["price"])) > 0.01:
        return {"ok": False, "message": "The amount paid does not match the plan."}

    users = load_users()
    email, user = next(((e, u) for e, u in users.items() if u.get("user_id") == user_id), (None, None))
    if user is None:
        return {"ok": False, "message": "Account not found."}
    applied = user.setdefault("orders_applied", [])
    if order_id in applied:
        plan = plan_for_user_record(user)
        return {"ok": True, "already": True, "plan": plan["id"], "expires_at": plan.get("expires_at"),
                "message": "This payment was already applied."}
    if "topup" in p:
        left = usage_meter.add_bonus(user_id, int(p["topup"]), int(p["days"]), order_id=order_id)
        usage_meter.flush()
        result = {"ok": True, "topup": p["topup"], "bonus_left": left, "message": f"{p['topup']} extra questions added."}
    else:
        extend_plan(user, purchase_id)
        result = {"ok": True, "plan": p["plan"], "expires_at": user["plan_expires_at"],
                  "message": f"You're on {PLANS[p['plan']]['name']}."}
    applied.append(order_id)
    user.setdefault("payments", []).append({"order_id": order_id, "purchase": purchase_id, "amount": paid,
                                             "at": datetime.now(timezone.utc).isoformat()})
    save_users(users)
    try:
        from lucidpie.email_service import send_upgrade_confirmation_email
        label = PLANS[p["plan"]]["name"] if "plan" in p else "Extra questions"
        send_upgrade_confirmation_email(email, user.get("name", "there"), label, float(p["price"]), 0, order_id)
    except Exception as e:  # noqa: BLE001
        print(f"[Payment] Warning: could not send confirmation email: {e}")
    return result
