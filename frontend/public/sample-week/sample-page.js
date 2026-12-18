/**
 * Shared by every sample page in this folder. Adds the way back to the front page and, on a screen
 * narrower than a sheet, scales each `.page` to fit. A sample page needs these lines in its <head>:
 *
 *   <meta name="viewport" content="width=device-width, initial-scale=1">
 *   <link rel="stylesheet" href="/sample-week/sample-page.css">
 *   <script src="/sample-week/sample-page.js" defer></script>
 */
(() => {
  const SHEET = 720; // 7.5in, the width of .page
  const GUTTER = 8; // each side, the body padding in sample-page.css
  const root = document.documentElement;

  const nav = document.createElement('nav');
  nav.className = 'sample-back';
  const link = document.createElement('a');
  link.href = '/';
  link.textContent = 'Back to the front page';
  nav.append(link);
  document.body.prepend(nav);

  const fit = () => {
    const scale = (root.clientWidth - 2 * GUTTER) / SHEET;
    root.classList.toggle('sample-narrow', scale < 1);
    root.style.setProperty('--sheet-scale', String(Math.min(scale, 1)));
  };
  fit();
  window.addEventListener('resize', fit);
})();
