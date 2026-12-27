"""Windows whose terminal is ThingPrism itself: seen and used in the app, from any computer.

A terminal of the system shows a window only where it runs. For a computer in another room, and for one
without any screen (a server, a container), the window's terminal is a small process of our own instead.
Like the relay it outlives ThingPrism, so an update ends nobody's work.

::

    page (xterm.js)  ──  server  ──  runner  ──  screen process  ──  pseudo terminal  ──  official tool

What is on the screen is somebody's work and stays in memory: the last half megabyte, to show the
window to whoever opens it, and nothing of it on disk or in a log.
"""
