// Authentication JavaScript

const API_BASE = '';

async function login(email, password) {
    try {
        const response = await fetch(`${API_BASE}/api/auth/login`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ email, password })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            localStorage.setItem('token', data.token);
            localStorage.setItem('user', JSON.stringify(data.user));
            
            // Set flag to show welcome message on dashboard
            sessionStorage.setItem('justLoggedIn', 'true');
            
            // Check if email is verified - if not, redirect to verify-email only if just signed up
            // For regular logins, allow access to dashboard even if not verified
            const justSignedUp = sessionStorage.getItem('justSignedUp');
            if (data.user && data.user.email_verified === false && justSignedUp === 'true') {
                // First-time signup, not verified - redirect to verification
                const urlParams = new URLSearchParams(window.location.search);
                const returnUrl = urlParams.get('return');
                if (returnUrl) {
                    window.location.href = `/verify-email?return=${encodeURIComponent(returnUrl)}`;
                } else {
                    window.location.href = '/verify-email';
                }
                return;
            }
            
            // Check for return URL
            const urlParams = new URLSearchParams(window.location.search);
            const returnUrl = urlParams.get('return');
            
            if (returnUrl) {
                window.location.href = decodeURIComponent(returnUrl);
            } else {
                window.location.href = '/dashboard';
            }
        } else {
            showError(data.detail || 'Login failed');
        }
    } catch (error) {
        showError('Network error. Please try again.');
    }
}

async function signup(name, email, password) {
    try {
        const response = await fetch(`${API_BASE}/api/auth/signup`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ name, email, password })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            localStorage.setItem('token', data.token);
            localStorage.setItem('user', JSON.stringify(data.user));
            
            // Set flag to show welcome message on dashboard (first-time signup)
            sessionStorage.setItem('justSignedUp', 'true');
            sessionStorage.setItem('justLoggedIn', 'true'); // Also set for consistency
            
            // Check for return URL
            const urlParams = new URLSearchParams(window.location.search);
            const returnUrl = urlParams.get('return');
            
            // Redirect to verification page first (dashboard will check and redirect if needed)
            if (returnUrl) {
                window.location.href = `/verify-email?return=${encodeURIComponent(returnUrl)}`;
            } else {
                window.location.href = '/verify-email';
            }
        } else {
            showError(data.detail || 'Signup failed');
        }
    } catch (error) {
        showError('Network error. Please try again.');
    }
}

function logout() {
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    sessionStorage.removeItem('hasVisitedDashboard');
    sessionStorage.removeItem('justLoggedIn');
    sessionStorage.removeItem('justSignedUp');
    // Drop Live Tutor / LucidNotes client caches so the next visitor cannot see this user's state.
    try {
        const doomed = [];
        for (let i = 0; i < localStorage.length; i++) {
            const k = localStorage.key(i);
            if (k && (k.indexOf('lucidpie-lt-') === 0 || k.indexOf('lucidpie-brownie') === 0 || k === 'lucidpie-lt-boot')) {
                doomed.push(k);
            }
        }
        doomed.forEach((k) => localStorage.removeItem(k));
        sessionStorage.removeItem('lucidpie-lt-active-lesson');
    } catch (_) { /* ignore */ }
    window.location.href = '/';
}

function showError(message) {
    const errorDiv = document.getElementById('error');
    if (errorDiv) {
        errorDiv.textContent = message;
        errorDiv.style.display = 'block';
        setTimeout(() => {
            errorDiv.style.display = 'none';
        }, 5000);
    } else {
        alert(message);
    }
}

// Login form handler
const loginForm = document.getElementById('loginForm');
if (loginForm) {
    loginForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const email = document.getElementById('email').value;
        const password = document.getElementById('password').value;
        await login(email, password);
    });
}

// Signup form handler
const signupForm = document.getElementById('signupForm');
if (signupForm) {
    signupForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const name = document.getElementById('name').value;
        const email = document.getElementById('email').value;
        const password = document.getElementById('password').value;
        const confirmPassword = document.getElementById('confirmPassword').value;
        
        if (password !== confirmPassword) {
            showError('Passwords do not match');
            return;
        }
        
        if (password.length < 6) {
            showError('Password must be at least 6 characters');
            return;
        }
        
        await signup(name, email, password);
    });
}

const OAUTH_ERROR_MESSAGES = {
    oauth_denied: 'Sign-in was cancelled.',
    oauth_state: 'Sign-in could not be verified. Please try again.',
    oauth_email: 'The provider did not share an email address, so we could not sign you in.',
    oauth_unverified: 'An account with this email already exists, but the provider did not confirm that you control the address. Sign in with your password instead. We did not link the accounts.',
    oauth_conflict: 'This email is already linked to a different account at that provider.',
    oauth_failed: 'Sign-in failed. Please try again.',
    oauth_unavailable: 'That sign-in option is not available right now.'
};

function setupSocialSignIn() {
    const buttons = document.querySelectorAll('a.oauth-btn[data-provider]');
    const container = document.getElementById('oauthButtons');
    const divider = document.getElementById('oauthDivider');
    if (!buttons.length || !container) {
        return;
    }

    let providers = {};
    const config = document.getElementById('oauth-providers');
    if (config) {
        try {
            providers = JSON.parse(config.textContent || '{}');
        } catch (e) {
            providers = {};
        }
    }

    const params = new URLSearchParams(window.location.search);
    const oauthError = params.get('error');
    if (oauthError && OAUTH_ERROR_MESSAGES[oauthError]) {
        showError(OAUTH_ERROR_MESSAGES[oauthError]);
        params.delete('error');
        const cleaned = params.toString();
        const nextUrl = window.location.pathname + (cleaned ? '?' + cleaned : '') + window.location.hash;
        if (window.history.replaceState) {
            window.history.replaceState({}, '', nextUrl);
        }
    }

    const returnTo = params.get('return');
    const fromSignup = !!document.getElementById('signupForm');
    let anyEnabled = false;
    buttons.forEach((button) => {
        const name = button.getAttribute('data-provider');
        if (!providers[name]) {
            button.hidden = true;
            return;
        }
        button.hidden = false;
        anyEnabled = true;
        try {
            const url = new URL(button.getAttribute('href'), window.location.origin);
            if (fromSignup) {
                url.searchParams.set('from', 'signup');
            }
            if (
                returnTo &&
                returnTo.startsWith('/') &&
                !returnTo.startsWith('//') &&
                returnTo.indexOf('\\') === -1 &&
                returnTo.indexOf('://') === -1
            ) {
                url.searchParams.set('return', returnTo);
            }
            button.setAttribute('href', url.pathname + url.search);
        } catch (e) {
            // Keep the href from the page if it cannot be rewritten.
        }
    });

    container.hidden = !anyEnabled;
    if (divider) {
        divider.hidden = !anyEnabled;
    }
}

setupSocialSignIn();

