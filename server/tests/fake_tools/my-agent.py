"""A program nobody has heard of, for tools added by a command: it only runs until it is told to end."""

from common import load, record, stay

record("my-agent", mode="interactive")
load()
stay(lambda: None)
