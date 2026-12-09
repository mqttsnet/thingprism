"""The runner: holds account environments and drives their browsers.

It talks to the server only through ``protocol`` messages over a ``ServerLink``: over HTTP with a
token for a remote runner (``thingprism runner``), or in-process for the runner embedded in a
personal server. Nothing here imports ``thingprism.modules``.
"""
