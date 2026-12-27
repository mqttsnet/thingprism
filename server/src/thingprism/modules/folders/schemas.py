import uuid

from pydantic import BaseModel


class FolderAccountOut(BaseModel):
    """Exactly one of the two."""

    account_id: uuid.UUID | None
    pool_id: uuid.UUID | None
