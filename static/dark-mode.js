/**
 * Site-wide dark mode. Preference stored in localStorage and applied to body.
 * Include this script on all pages. Dashboard provides the toggle UI.
 */
(function () {
    var STORAGE_KEY = 'lucidpie-dark-mode';

    function applySaved() {
        var saved = localStorage.getItem(STORAGE_KEY);
        if (saved === '1') {
            document.body.classList.add('dark-mode');
        } else {
            document.body.classList.remove('dark-mode');
        }
    }

    window.setDarkMode = function (enabled) {
        localStorage.setItem(STORAGE_KEY, enabled ? '1' : '0');
        document.body.classList.toggle('dark-mode', !!enabled);
    };

    window.isDarkMode = function () {
        return localStorage.getItem(STORAGE_KEY) === '1';
    };

    if (document.body) {
        applySaved();
    } else {
        document.addEventListener('DOMContentLoaded', applySaved);
    }
})();
