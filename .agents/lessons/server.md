# Lessons: the server

- **An error after the first byte.** A route that told its progress line by line checked its input inside the stream. What was wrong broke the answer off instead of being refused. Everything that can be refused is checked before the `StreamingResponse` is made.
- **A vendor's list is not everybody's.** An account of one vendor can have the address of a relay, and then lists the models of all makers. A filter that let through only the vendor's own names hid the others. Filter what is known not to fit, not what is unknown.
- **A thing that waits for nothing.** A command that asks a background program which is not running waits for its whole time. Look first whether anybody is there.
