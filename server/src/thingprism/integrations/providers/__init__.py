"""AI vendors: one folder per vendor, found by the registry on its own.

A folder ``providers/<id>/`` holds everything particular to that vendor and exports one
``PROVIDER`` from its ``__init__.py``. It may import ``providers.base`` and ``providers.common``,
never another vendor's folder; nothing outside the folder names the vendor. So adding, changing or
removing a vendor touches that folder only (``tests/test_provider_rules.py`` enforces it).
"""
