#!/usr/bin/env bash
# Smoke-test the Android app on a running emulator, the way a user first meets it:
#
#   1. the app starts on the connect page;
#   2. an address typed there is checked through the native HTTP probe (/api/health) and the server's
#      phone app (/m/) opened;
#   3. the server's page runs inside the app (its user agent says ThingPrismApp);
#   4. the server's page leads back to the app's own connect page, which lists the server as recent;
#   5. a pairing link (thingprism://pair?server=…&code=…, what the system camera opens from the QR
#      code) reaches the running app, which opens <server>/m/pair?code=… there.
#
# A small stand-in server on this machine plays ThingPrism; the emulator reaches it at 10.0.2.2.
# Usage: bash scripts/android-smoke.sh <apk> <out-dir>. The out-dir receives a screenshot and the UI
# tree of each step, and the log.
set -euo pipefail

apk=$1
out=$2
pkg=com.mqttsnet.thingprism
label=ThingPrism # app_name in android/app/src/main/res/values/strings.xml
port=18736
mkdir -p "$out"

python3 - "$port" <<'PY' &
import http.server, json, sys

PAGE = """<!doctype html>
<meta name="viewport" content="width=device-width">
<title>stand-in</title>
<p id="ua">loading</p>
<p id="where"></p>
<script>
  document.getElementById('ua').textContent =
    'SERVER PAGE ' + (navigator.userAgent.includes('ThingPrismApp') ? 'IN APP' : 'NOT IN APP')
  document.getElementById('where').textContent = 'AT ' + location.pathname + location.search
  // The phone app's start page goes back to the connect page; the pairing page stays.
  if (location.pathname === '/m/') setTimeout(() => { location.href = 'https://localhost/index.html?switch=1' }, 6000)
</script>
"""

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/health'):
            body, kind = json.dumps({'status': 'ok', 'version': 'stand-in'}).encode(), 'application/json'
        else:
            body, kind = PAGE.encode(), 'text/html; charset=utf-8'
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

http.server.ThreadingHTTPServer(('0.0.0.0', int(sys.argv[1])), Handler).serve_forever()
PY
server=$!
trap 'kill $server 2>/dev/null || true; adb logcat -d > "$out/logcat.txt" 2>/dev/null || true' EXIT

# Dump the screen's UI tree into $out/<name>.xml until it contains every given text.
wait_for() {
  local name=$1
  shift
  for _ in $(seq 1 45); do
    if adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 && adb pull /sdcard/ui.xml "$out/$name.xml" >/dev/null 2>&1; then
      local missing=
      for text in "$@"; do grep -qF -- "$text" "$out/$name.xml" || missing=1; done
      if [ -z "$missing" ]; then
        adb exec-out screencap -p > "$out/$name.png"
        echo "ok: $name"
        return 0
      fi
      if ! answer_not_responding "$out/$name.xml"; then
        adb exec-out screencap -p > "$out/$name.png" || true
        return 1
      fi
    fi
    sleep 2
  done
  adb exec-out screencap -p > "$out/$name.png" || true
  echo "::error::$name: the screen never showed: $*"
  return 1
}

# On a freshly booted emulator another app, often the launcher, can stop responding. Android then
# covers the screen with its "<app> isn't responding" dialog, and the UI tree holds only that dialog.
# Answer it with Wait and look again. If the app that stopped responding is this one, fail.
answer_not_responding() {
  local wait
  wait=$(grep -o 'resource-id="android:id/aerr_wait"[^>]*bounds="[^"]*"' "$1" | head -1 || true)
  [[ $wait =~ bounds=\"\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]\" ]] || return 0
  local title
  title=$(grep -o 'text="[^"]*" resource-id="android:id/alertTitle"' "$1" | head -1 || true)
  if [[ $title == "text=\"$label "* ]]; then
    echo "::error::the app stopped responding: $title"
    return 1
  fi
  echo "answering Wait to a system dialog: $title"
  adb shell input tap $(((BASH_REMATCH[1] + BASH_REMATCH[3]) / 2)) $(((BASH_REMATCH[2] + BASH_REMATCH[4]) / 2))
}

adb wait-for-device
adb install -r "$apk"
adb logcat -c
adb shell am start -W -n "$pkg/.MainActivity"

wait_for 1-connect '连接你的 ThingPrism 服务器'

# Tap the address field (the page's only text field), type the stand-in's address and press Enter.
# The UI tree gives its bounds as bounds="[x1,y1][x2,y2]".
field=$(grep -o 'class="android.widget.EditText"[^>]*bounds="[^"]*"' "$out/1-connect.xml" | head -1 || true)
if ! [[ $field =~ bounds=\"\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]\" ]]; then
  echo "::error::1-connect: no address field in the UI tree"
  exit 1
fi
adb shell input tap $(((BASH_REMATCH[1] + BASH_REMATCH[3]) / 2)) $(((BASH_REMATCH[2] + BASH_REMATCH[4]) / 2))
sleep 1
adb shell input text "10.0.2.2:$port"
adb shell input keyevent 66

wait_for 2-server 'SERVER PAGE IN APP' 'AT /m/'
wait_for 3-switch '最近连接' "10.0.2.2:$port"

# The system camera opens a scanned pairing link with the app (here: an intent, as the camera sends).
link="thingprism://pair?server=http%3A%2F%2F10.0.2.2%3A$port&code=smoke-code"
adb shell "am start -W -a android.intent.action.VIEW -d '$link' $pkg"
wait_for 4-pair 'SERVER PAGE IN APP' 'AT /m/pair?code=smoke-code'

# Only this app's crashes count. uiautomator, which reads the screen above, runs as a process of
# its own and can die on the emulator ("FATAL EXCEPTION: UiAutomation") with nothing wrong in the app.
if grep -q "AndroidRuntime: Process: ${pkg}[,:]" <(adb logcat -d); then
  echo "::error::the app crashed"
  exit 1
fi
echo "Android smoke test passed"
