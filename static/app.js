// Main application JavaScript

function checkAuth() {
    const token = localStorage.getItem('token');
    const loginLink = document.getElementById('loginLink');
    const signupLink = document.getElementById('signupLink');
    const profileContainer = document.getElementById('profileContainer');
    
    console.log('[Auth] Checking auth state, token exists:', !!token);
    
    if (token) {
        // User is logged in - hide login/signup, show profile
        if (loginLink) {
            loginLink.style.display = 'none';
            loginLink.style.visibility = 'hidden';
        }
        if (signupLink) {
            signupLink.style.display = 'none';
            signupLink.style.visibility = 'hidden';
        }
        if (profileContainer) {
            profileContainer.style.display = 'flex';
            profileContainer.style.visibility = 'visible';
            profileContainer.removeAttribute('hidden');
        }
        
        // Update profile circle with user initial
        const user = JSON.parse(localStorage.getItem('user') || '{}');
        const profileCircle = document.getElementById('profileCircle');
        if (profileCircle && user.name) {
            const initial = user.name.charAt(0).toUpperCase();
            profileCircle.textContent = initial;
        } else if (profileCircle && user.email) {
            const initial = user.email.charAt(0).toUpperCase();
            profileCircle.textContent = initial;
        }
        console.log('[Auth] User logged in:', user.email || user.name || 'unknown');
    } else {
        // User is not logged in - show login/signup, hide profile
        if (loginLink) {
            loginLink.style.display = 'inline-block';
            loginLink.style.visibility = 'visible';
        }
        if (signupLink) {
            signupLink.style.display = 'inline-block';
            signupLink.style.visibility = 'visible';
        }
        if (profileContainer) {
            profileContainer.style.display = 'none';
            profileContainer.style.visibility = 'hidden';
        }
        console.log('[Auth] User not logged in');
    }
}

// Profile dropdown toggle
function toggleProfileDropdown(event) {
    if (event) {
        event.stopPropagation();
        event.preventDefault();
    }
    const dropdown = document.getElementById('profileDropdown');
    const profileCircle = document.getElementById('profileCircle');
    
    if (dropdown && profileCircle) {
        const isOpen = dropdown.classList.contains('show');
        dropdown.classList.toggle('show');
        
        // Update aria-expanded for accessibility
        profileCircle.setAttribute('aria-expanded', !isOpen ? 'true' : 'false');
    }
}

// Keyboard navigation for profile dropdown
document.addEventListener('keydown', function(event) {
    const profileContainer = document.getElementById('profileContainer');
    const profileCircle = document.getElementById('profileCircle');
    const profileDropdown = document.getElementById('profileDropdown');
    
    if (!profileContainer || !profileCircle || !profileDropdown) return;
    
    // Close dropdown on Escape key
    if (event.key === 'Escape' && profileDropdown.classList.contains('show')) {
        profileDropdown.classList.remove('show');
        profileCircle.focus();
    }
    
    // Open dropdown on Enter/Space when profile circle is focused
    if ((event.key === 'Enter' || event.key === ' ') && 
        document.activeElement === profileCircle && 
        !profileDropdown.classList.contains('show')) {
        event.preventDefault();
        profileDropdown.classList.add('show');
    }
});

// Close dropdown when clicking outside
document.addEventListener('click', function(event) {
    const profileContainer = document.getElementById('profileContainer');
    const profileCircle = document.getElementById('profileCircle');
    const profileDropdown = document.getElementById('profileDropdown');
    
    if (profileContainer && profileDropdown && !profileContainer.contains(event.target)) {
        profileDropdown.classList.remove('show');
        if (profileCircle) {
            profileCircle.setAttribute('aria-expanded', 'false');
        }
    }
});

function logout() {
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    window.location.href = '/';
}

// Handle OAuth callback - check for token in URL
async function handleOAuthCallback() {
    const urlParams = new URLSearchParams(window.location.search);
    const token = urlParams.get('token');
    const userParam = urlParams.get('user');
    
    if (token) {
        // Save token to localStorage
        localStorage.setItem('token', token);
        
        // If user info is in URL, save it
        if (userParam) {
            try {
                const user = JSON.parse(decodeURIComponent(userParam));
                localStorage.setItem('user', JSON.stringify(user));
            } catch (e) {
                // If parsing fails, fetch from API
                await fetchUserInfo(token);
            }
        } else {
            // Fetch user info from API
            await fetchUserInfo(token);
        }
        
        // Redirect to dashboard
        window.location.href = '/dashboard';
    }
}

// Fetch user info from API
async function fetchUserInfo(token) {
    try {
        const response = await fetch('/api/user/me', {
            headers: {
                'Authorization': `Bearer ${token}`
            }
        });
        
        if (response.ok) {
            const user = await response.json();
            localStorage.setItem('user', JSON.stringify(user));
        }
    } catch (error) {
        console.error('Error fetching user info:', error);
    }
}

// Setup generation history link
function setupGenerationHistory() {
    const historyLinks = document.querySelectorAll('#generationHistoryLink');
    historyLinks.forEach(link => {
        link.addEventListener('click', function(e) {
            e.preventDefault();
            // For now, redirect to dashboard where history can be shown
            // In the future, this could open a modal or navigate to a dedicated history page
            window.location.href = '/dashboard#history';
        });
    });
}

// Disable browser's automatic scroll restoration
if ('scrollRestoration' in history) {
    history.scrollRestoration = 'manual';
}

// Scroll to top on page load/refresh
function scrollToTop() {
    // Force scroll to top immediately - use multiple methods for reliability
    window.scrollTo(0, 0);
    document.documentElement.scrollTop = 0;
    document.body.scrollTop = 0;
    
    // Also use scrollIntoView as a fallback
    if (document.body) {
        document.body.scrollIntoView({ behavior: 'instant', block: 'start' });
    }
    if (document.documentElement) {
        document.documentElement.scrollIntoView({ behavior: 'instant', block: 'start' });
    }
    
    // Handle hash navigation - if there's a hash, scroll to it after a brief delay
    if (window.location.hash) {
        setTimeout(() => {
            const element = document.querySelector(window.location.hash);
            if (element) {
                element.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        }, 100);
    }
}

// Validate token on page load to ensure user stays logged in
async function validateTokenOnLoad() {
    const token = localStorage.getItem('token');
    if (!token) {
        return;
    }
    
    try {
        const response = await fetch('/api/user/me', {
            headers: {
                'Authorization': `Bearer ${token}`
            }
        });
        
        if (response.ok) {
            const user = await response.json();
            // Update user info in localStorage
            localStorage.setItem('user', JSON.stringify(user));
            console.log('[Auth] Token validated, user remains logged in');
        } else {
            // Token is invalid or expired, clear it
            console.log('[Auth] Token invalid or expired, logging out');
            localStorage.removeItem('token');
            localStorage.removeItem('user');
            checkAuth(); // Update UI
        }
    } catch (error) {
        console.error('[Auth] Error validating token:', error);
        // On network error, keep the token but don't update user info
    }
}

// Scroll to top immediately - before DOM is ready
scrollToTop();

// Check auth on page load - ensure DOM is ready
async function initAuth() {
    console.log('[Auth] Initializing auth...');
    handleOAuthCallback();
    await validateTokenOnLoad(); // Validate token first
    checkAuth();
    setupGenerationHistory();
    scrollToTop(); // Scroll to top on page load
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAuth);
} else {
    // DOM already loaded, run immediately
    initAuth();
}

// Also run on window load as a fallback
window.addEventListener('load', function() {
    // Re-check auth after all resources are loaded
    setTimeout(checkAuth, 100);
    scrollToTop(); // Also scroll to top on window load
});

// Scroll to top on page refresh - use pageshow for better control
window.addEventListener('pageshow', function(event) {
    // Always scroll to top on refresh, but allow hash navigation
    if (!window.location.hash) {
        scrollToTop();
    }
});

// Also scroll to top when page becomes visible (handles tab switching)
document.addEventListener('visibilitychange', function() {
    if (!document.hidden && !window.location.hash) {
        scrollToTop();
    }
});

// Get auth token for API calls
function getAuthHeaders() {
    const token = localStorage.getItem('token');
    const headers = {
        'Content-Type': 'application/json'
    };
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }
    return headers;
}

