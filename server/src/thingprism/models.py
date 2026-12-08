"""Import every module's ORM models so ``Base.metadata`` is complete (used by Alembic and tests).

Add a line here when a module gains a ``models.py``.
"""

from thingprism.core.db import Base
from thingprism.modules.identity import models as identity_models
from thingprism.modules.workspace import models as workspace_models

__all__ = ["Base", "identity_models", "workspace_models"]
