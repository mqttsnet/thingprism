"""Import every module's ORM models so ``Base.metadata`` is complete (used by Alembic and tests).

Add a line here when a module gains a ``models.py``.
"""

from thingprism.core import lease as lease_models
from thingprism.core.db import Base
from thingprism.modules.accounts import models as accounts_models
from thingprism.modules.audit import models as audit_models
from thingprism.modules.backups import models as backups_models
from thingprism.modules.devices import models as devices_models
from thingprism.modules.environments import models as environments_models
from thingprism.modules.folders import models as folders_models
from thingprism.modules.forwarding import models as forwarding_models
from thingprism.modules.gateway import models as gateway_models
from thingprism.modules.identity import models as identity_models
from thingprism.modules.instances import models as instances_models
from thingprism.modules.logs import models as logs_models
from thingprism.modules.notifications import models as notifications_models
from thingprism.modules.pools import models as pools_models
from thingprism.modules.proxies import models as proxies_models
from thingprism.modules.sharing import models as sharing_models
from thingprism.modules.sync import models as sync_models
from thingprism.modules.toolkit import models as toolkit_models
from thingprism.modules.transfer import models as transfer_models
from thingprism.modules.updates import models as updates_models
from thingprism.modules.usage import models as usage_models
from thingprism.modules.vault import models as vault_models
from thingprism.modules.webviews import models as webviews_models
from thingprism.modules.workspace import models as workspace_models

__all__ = [
    "Base",
    "accounts_models",
    "audit_models",
    "backups_models",
    "devices_models",
    "environments_models",
    "folders_models",
    "forwarding_models",
    "gateway_models",
    "identity_models",
    "instances_models",
    "lease_models",
    "logs_models",
    "notifications_models",
    "pools_models",
    "proxies_models",
    "sharing_models",
    "sync_models",
    "toolkit_models",
    "transfer_models",
    "updates_models",
    "usage_models",
    "vault_models",
    "webviews_models",
    "workspace_models",
]
