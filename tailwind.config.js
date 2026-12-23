// Builds assets/site.css: python tools/build_css.py (also run by the daily workflow).
module.exports = {
  darkMode: 'class',
  content: ['./index.html', './app.js', './assets/transfer.js', './privacy/index.html', './over/index.html', './tools/build_pages.py'],
  theme: {
    extend: {
      // A step larger than Tailwind's 12 and 14 px: most of the site is set in these two.
      fontSize: { xs: ['.8125rem', '1.125rem'], sm: ['.9375rem', '1.375rem'] },
      fontFamily: { sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'] },
      colors: {
        cinema: { 950: '#09090b', 900: '#121216', 850: '#18181f', 800: '#22222b', 700: '#32323e' },
      },
    },
  },
};
