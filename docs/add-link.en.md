# Add an API key to ThingPrism with a link

[简体中文](add-link.md)

For sites that give out API keys. Somebody clicks a link on your page, and the ThingPrism desktop app opens “Add account” with the name, the address and the key filled in. **The link only fills in the form**: people see which host the key would go to, and nothing is saved before they press “Test and add”.

It needs the desktop app (macOS, Windows, and the `.deb` and `.rpm` for Linux; an AppImage does not register the link).

## Format

```text
thingprism://add?name=ThingRoute&url=https%3A%2F%2Fthingroute.com&format=auto#key=sk-xxxx
```

| Parameter | Required | Meaning |
| --- | --- | --- |
| `url` | yes | The address of the service: `https://` with a host name on the internet. No IP or private address, and no user name, `?` or `#` in it. At most 300 characters |
| `#key` | yes | The API key, **behind the `#`** and never as a `?` parameter. At most 500 characters |
| `name` | no | What it is called in the list, at most 80 characters |
| `format` | no | The interface: `chat` (OpenAI Chat Completions), `responses` (OpenAI Responses), `messages` (Anthropic Messages), `generate` (Google generateContent), or `auto` for the first three. `auto` when left out |
| `model` | no | The name of a model; may be repeated, at most 20 times. Only needed when your service does not list its models |

Encode every value with `encodeURIComponent`. A link has at most 4000 characters. Unknown or repeated parameters and invisible characters are refused, and the person is told why.

A link can do nothing else: it does not switch tools, change a proxy, run a program or replace an account. When the same key for the same address is there already, the app says what it is called.

## On your page

```html
<button id="add">Add to ThingPrism</button>
<p id="get" hidden>Nothing happens? Install the <a href="https://github.com/mqttsnet/thingprism/releases/latest">ThingPrism desktop app</a> first.</p>
<script>
  // key: this person's own API key
  document.getElementById('add').addEventListener('click', () => {
    const name = encodeURIComponent('My service')
    const url = encodeURIComponent('https://api.example.com/v1')
    location.href = `thingprism://add?name=${name}&url=${url}&format=chat#key=${encodeURIComponent(key)}`
    // A browser does not tell a page whether the app is there. Still on this page a moment later: offer the download.
    setTimeout(() => { if (!document.hidden) document.getElementById('get').hidden = false }, 1500)
  })
</script>
```

Open the link only when somebody clicks, never by itself.

## Sites made with New API

No code is needed. Add an entry to the chat settings of the admin console:

```json
{ "ThingPrism": "thingprism://add?name=MySite&url={address}&format=auto#key={key}" }
```

New API fills in `{address}` and `{key}`; put the name of your site in place of `MySite`, encoded where it has other characters. Checked against the source of New API v1.0.0-rc.52.

## Safety of the key

- The key is in no log, diagnostics package, address or history of ThingPrism. While the app is locked it is shown only after unlocking.
- Windows and Linux hand a link to a program as an argument of its start, where other programs of the same computer may see it for that moment. That is so for every link of this kind.
- Somebody may make a link that leads to an address of theirs. So ThingPrism always names the host the key would go to, and only the person can add it.
