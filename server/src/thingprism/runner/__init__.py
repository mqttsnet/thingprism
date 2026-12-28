"""The runner: official tools on this computer, on behalf of a server.

``Host`` does the work, once per computer. An ``Agent`` connects it to one server (or to one
workspace of the server in the same process) over a ``ServerLink``: over HTTP with a token for
``thingprism runner``, in-process for the server's own computer. Nothing here imports
``thingprism.modules``.
"""
