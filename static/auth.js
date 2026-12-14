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

