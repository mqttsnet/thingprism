import enum

from pydantic import BaseModel


class Automation(enum.StrEnum):
    AUTO = "auto"
    """ThingPrism fills in the form and submits it."""
    ASSISTED = "assisted"
    """ThingPrism fills in the form; a person checks it and submits on the platform."""
    MANUAL = "manual"
    """Export the post and publish it by hand."""
    API = "api"
    """Published through the platform's official API, without a browser."""


class Channel(enum.StrEnum):
    BROWSER = "browser"
    """Published by filling in the platform's website in the account's own browser."""
    OFFICIAL = "official"
    """Published through the platform's official API with an authorization (OAuth or app password)."""


class FormatKind(enum.StrEnum):
    GALLERY = "gallery"
    """Pictures with text (图文)."""
    VIDEO = "video"
    GOODS = "goods"
    """A second-hand listing: pictures, description and price."""


class PostOption(enum.StrEnum):
    VISIBILITY = "visibility"
    ALLOW_DOWNLOAD = "allow_download"
    DECLARATION = "declaration"


class IssueLevel(enum.StrEnum):
    ERROR = "error"
    """The platform would refuse or cut the post."""
    WARNING = "warning"
    """Allowed, but worth a look."""


class Choice(BaseModel):
    value: str
    label: str


class OptionOut(BaseModel):
    key: PostOption
    label: str
    choices: list[Choice]


class FormatOut(BaseModel):
    kind: FormatKind
    label: str
    automation: Automation
    automation_label: str
    images_min: int
    images_max: int
    video: bool
    """A video is required."""


class PlatformOut(BaseModel):
    id: str
    name: str
    short: str
    """One character for badges."""
    description: str
    formats: list[FormatOut]
    title_max: int | None
    """None: the platform has no separate title; the title opens the text."""
    text_max: int
    tags_max: int
    cover_ratios: list[str]
    """Cover aspect ratios the platform shows, e.g. ``3:4``; the first one is preferred."""
    options: list[OptionOut]
    price: bool
    """Posts carry a price."""
    tips: list[str]
    """Writing advice, also given to the AI when it adapts a post."""
    preview: str
    """Layout for the phone preview: ``note``, ``video`` or ``goods``."""
    channel: Channel
    region: str
    """``cn`` (mainland China) or ``global``."""
    automation_note: str
    """What the platform's rules say about publishing through a tool; empty for official APIs."""
    semi_recommended: bool
    """Semi-automatic publishing is suggested: a member clicks 发布 on the platform."""


class Issue(BaseModel):
    code: str
    level: IssueLevel
    field: str
    """What it is about: title, text, tags, images, video, cover, price or declaration."""
    message: str
    confirm: bool = False
    """A compliance warning a member has to confirm before the post is published."""
