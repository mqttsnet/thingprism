"""Import every module's ORM models so ``Base.metadata`` is complete (used by Alembic and tests).

Add a line here when a module gains a ``models.py``. Two tables belong to ``core``: the scheduler
lease (``core/lease.py``) and the rate limit counts (``core/ratelimit.py``).
"""

from thingprism.core import lease as lease_models
from thingprism.core import ratelimit as ratelimit_models
from thingprism.core.db import Base
from thingprism.modules.accounts import models as accounts_models
from thingprism.modules.agent import models as agent_models
from thingprism.modules.ai import models as ai_models
from thingprism.modules.audit import models as audit_models
from thingprism.modules.channels import models as channels_models
from thingprism.modules.content import models as content_models
from thingprism.modules.identity import models as identity_models
from thingprism.modules.legacy import models as legacy_models
from thingprism.modules.mcp import models as mcp_models
from thingprism.modules.media import models as media_models
from thingprism.modules.metrics import models as metrics_models
from thingprism.modules.notifications import models as notifications_models
from thingprism.modules.publishing import models as publishing_models
from thingprism.modules.research import models as research_models
from thingprism.modules.updates import models as updates_models
from thingprism.modules.workspace import models as workspace_models

__all__ = [
    "Base",
    "accounts_models",
    "agent_models",
    "ai_models",
    "audit_models",
    "channels_models",
    "content_models",
    "identity_models",
    "lease_models",
    "legacy_models",
    "mcp_models",
    "media_models",
    "metrics_models",
    "notifications_models",
    "publishing_models",
    "ratelimit_models",
    "research_models",
    "updates_models",
    "workspace_models",
]
