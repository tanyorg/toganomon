// toganomon's version, shown in the console's header. A release sets it
// (0.8.0) and the commit after it adds "+dev" (0.8.0+dev): a checkout
// between releases says so. The Docker image has no .git to ask.
(function (root) {
    'use strict';
    const VERSION = '0.12.0+dev';
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = VERSION;
        return;
    }
    root.TOGANOMON_VERSION = VERSION;
})(typeof window !== 'undefined' ? window : globalThis);
