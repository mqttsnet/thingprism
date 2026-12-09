"""Import every module's ORM models so ``Base.metadata`` is complete (used by Alembic and tests).

Add a line here when a module gains a ``models.py``.
"""

from thingprism.core.db import Base
from thingprism.modules.ai import models as ai_models
from thingprism.modules.content import models as content_models
from thingprism.modules.identity import models as identity_models
from thingprism.modules.media import models as media_models
from thingprism.modules.research import models as research_models
from thingprism.modules.workspace import models as workspace_models

__all__ = [
    "Base",
    "ai_models",
    "content_models",
    "identity_models",
    "media_models",
    "research_models",
    "workspace_models",
]
