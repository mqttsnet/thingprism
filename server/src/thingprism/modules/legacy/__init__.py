"""Import from the previous desktop app (内容工作台 / ContentStudio): ``thingprism import-legacy``.

The old data folder is only read. Materials, platform accounts, drafts and the publish history are
brought into one workspace; a ledger makes running it again skip what is already here. Nothing is
published: unfinished old jobs are recorded as cancelled, or as waiting for a person to check the
platform when they may already have gone out. Login state, browser profiles, AI conversations and
API keys are left behind.
"""
