// Runs before anything is drawn, so a dark window never flashes white (src/app/look sets the rest).
// A file of its own because the server's content security policy allows no scripts in the page.
;(function () {
  var dark = matchMedia('(prefers-color-scheme: dark)').matches
  try {
    var theme = (JSON.parse(localStorage.getItem('thingprism.look')) || {}).theme
    if (theme === 'dark' || theme === 'light') dark = theme === 'dark'
  } catch (_) {
    // Nothing saved: as the system.
  }
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
})()
