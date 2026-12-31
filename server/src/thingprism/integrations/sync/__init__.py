"""One list on several computers, by way of a server that cannot read it.

Each computer has the whole list. It is written into a ``Book``, locked into one box and left with a
server; another computer fetches the box, merges what is in it with its own, and puts the result back.

- ``stamps``: when something was changed, in an order that does not depend on clocks being right.
- ``book``: what is in the box, and how two of them become one.
- ``boxes``: how it is locked, who gets the key, and how a new key is told from a false one.
- ``codes``: the recovery code.

Pure: no database, no network. ``modules/sync`` turns the list into a book and back, ``modules/vault`` is
the server that keeps the boxes, ``runner/keeping.py`` the way between them.
"""
