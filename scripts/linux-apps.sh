#!/usr/bin/env bash
# Drives real Linux apps through the hush binary, the way an agent does:
# start each on Hush's display, read it, type into it, read the text back and
# take a picture. Run inside a session bus and an X server:
#
#   xvfb-run -a dbus-run-session -- scripts/linux-apps.sh target/release/hush APP...
#
# APP is one of: calculator, gtk3, gtk4, fonts, writer, qt, firefox, chrome. Append
# split_bill correct_note transfer booking in an isolated CI run only. When an
# app's outline looks wrong, these show what it reports and what Hush reads:
# scripts/atspi-tree.py, scripts/atspi-raw.sh and the hush-linux `tree` example.
set -euo pipefail

hush=$1
shift
out=${RUNNER_TEMP:-/tmp}/hush-apps
mkdir -p "$out"
failed=()

# Every command has a deadline. One that misses it is a bug in Hush, so the
# host's threads are dumped to show where it stuck.
h() {
  local code=0
  timeout 60 "$hush" "$@" || code=$?
  if ((code == 124)); then
    echo "--- hush $* took over 60 s; the host's threads:"
    if command -v gdb >/dev/null; then
      sudo gdb -p "$(pgrep -xo hush)" -batch -ex "thread apply all bt" 2>&1 | grep -E '^(Thread|#)' | head -150
    fi
  fi
  return $code
}

# Polls observe until TEXT shows. Apps answer in their own time (LibreOffice
# and Firefox take seconds to start), so this waits on what the app shows
# with a deadline, 0.2 s between looks.
shows() {
  local app=$1 text=$2 seconds=$3
  local end=$((SECONDS + seconds)) code
  while ((SECONDS < end)); do
    code=0
    h observe "$app" --full >"$out/last.txt" 2>&1 || code=$?
    ((code == 124)) && { cat "$out/last.txt"; return 1; }
    if ((code == 0)) && grep -q -- "$text" "$out/last.txt"; then
      return 0
    fi
    sleep 0.2
  done
  echo "--- $app never showed \"$text\"; last look:"
  cat "$out/last.txt"
  return 1
}

# Waits for the app to have a window with something in it: an outline
# line, not only a note ("# no window yet").
opened() {
  local app=$1 seconds=$2
  h observe "$app" | tee "$out/$app-first.txt" || return 1
  local end=$((SECONDS + seconds)) code
  while ((SECONDS < end)); do
    code=0
    h observe "$app" --full >"$out/last.txt" 2>&1 || code=$?
    ((code == 124)) && { cat "$out/last.txt"; return 1; }
    if ((code == 0)) && grep -qv '^#' "$out/last.txt"; then
      head -60 "$out/last.txt"
      return 0
    fi
    sleep 0.2
  done
  echo "--- $app has no window; last look:"
  cat "$out/last.txt"
  return 1
}

typed() {
  local app=$1 seconds=$2
  # Type into the first text area, by its ref, as an agent would.
  opened "$app" "$seconds" &&
    ref=$(grep -m1 -oE '\b[t][0-9]+ (textarea|textfield|document)' "$out/last.txt" | cut -d' ' -f1) &&
    h act "$app" "type $ref hello from hush" &&
    shows "$app" "hello from hush" 10
}

pictured() {
  local app=$1 name=$2
  h see "$app" --out "$out/$name.jpg" && test -s "$out/$name.jpg"
}

run() {
  local name=$1
  local started=$SECONDS
  echo "::group::$name"
  # errexit is off inside an if, so each check chains its steps with &&.
  if "check_$name"; then
    echo "::endgroup::"
    echo "ok   $name ($((SECONDS - started)) s)"
  else
    echo "::endgroup::"
    echo "FAIL $name"
    failed+=("$name")
  fi
}

check_calculator() {
  opened Calculator 20 &&
    h act Calculator "key 4" "key 2" &&
    shows Calculator '\b42\b' 10 &&
    pictured Calculator calculator
}
check_gtk3() { typed Mousepad 20 && pictured Mousepad gtk3; }
check_gtk4() { typed "Text Editor" 20 && pictured "Text Editor" gtk4; }
check_fonts() {
  # A GTK search entry can filter the list even while reporting empty text.
  opened Fonts 20 &&
    h act Fonts 'click button "Search"' &&
    shows Fonts 'field = ""' 10 &&
    h act Fonts 'set field[1] "DejaVu"' &&
    shows Fonts 'field = "DejaVu"' 10 &&
    h act Fonts 'set field[1] ""' &&
    shows Fonts 'field = ""' 10
}
check_writer() { typed "LibreOffice Writer" 60 && pictured "LibreOffice Writer" writer; }
check_qt() { typed FeatherPad 20 && pictured FeatherPad qt; }
# Loads a page and reads its text back.
check_firefox() {
  opened Firefox 60 && pictured Firefox firefox-start || return 1
  # A new profile asks to accept the terms first; an agent clicks Continue.
  if shows Firefox 'button "Continue"' 10; then
    h act Firefox "click $(grep -m1 -oE '\bb[0-9]+ button "Continue"' "$out/last.txt" | cut -d' ' -f1)" || return 1
  fi
  # Typed as key presses; ✓ and é aren't on the keyboard, so they go on
  # spare keys, which must come back for the second page.
  h act Firefox "key ctrl+l" "type data:text/html;charset=utf-8,<h1>hello from hush ✓</h1>" "key Return" &&
    shows Firefox 'heading "hello from hush ✓"' 20 &&
    h act Firefox "key ctrl+l" "type data:text/html;charset=utf-8,<h1>café ✓</h1>" "key Return" &&
    shows Firefox 'heading "café ✓"' 20 &&
    pictured Firefox firefox
}

# Chromium's family, the same way: load a page and read its heading.
check_chrome() {
  opened "Google Chrome" 60 && pictured "Google Chrome" chrome-start &&
    h act "Google Chrome" "key ctrl+l" "type data:text/html;charset=utf-8,<h1>hello from hush ✓</h1>" "key Return" &&
    shows "Google Chrome" 'heading "hello from hush ✓"' 20 &&
    pictured "Google Chrome" chrome
}

# Run these only in the disposable desktop after the app checks above.
check_split_bill() {
  h act Calculator "key Escape" "type 168/6" "key Return" &&
    shows Calculator '\b28\b' 10
}

check_correct_note() {
  h act Mousepad "key ctrl+a" "type Delivery on Tue" &&
    shows Mousepad 'Delivery on Tue' 10 &&
    h act Mousepad "key backspace x3" "type Fri" &&
    shows Mousepad 'Delivery on Fri' 10 &&
    ! grep -q 'Delivery on Tue' "$out/last.txt"
}

# One session keeps the source value across apps without the system clipboard.
check_transfer() {
  h act Mousepad "key ctrl+a" "type Order 4912" &&
    shows Mousepad 'Order 4912' 10 &&
    ref=$(grep -m1 -oE '\bt[0-9]+ (textarea|textfield|document)' "$out/last.txt" | cut -d' ' -f1) &&
    h act Mousepad "keep order $ref" &&
    h act FeatherPad "key ctrl+a" 'type "Received {order}"' &&
    shows FeatherPad 'Received Order 4912' 10 &&
    shows Mousepad 'Order 4912' 10
}

check_booking() {
  local page="$out/booking.html"
  cat >"$page" <<'HTML'
<!doctype html>
<title>Appointment</title>
<form>
  <label>Name <input required autofocus id="guest"></label>
  <label><input required type="checkbox"> Confirm time</label>
  <button>Book</button>
</form>
<h1>Choose appointment</h1>
<script>
document.querySelector('form').onsubmit = event => {
  event.preventDefault()
  document.querySelector('h1').textContent = 'Booked for ' + document.querySelector('#guest').value
}
</script>
HTML
  # Chrome can report only part of the typed path while its suggestions
  # open. Commit the navigation once the address bar holds the whole URL.
  h act "Google Chrome" "key Escape" "key ctrl+l" "type file://$page" \
    "wait field \"Address and search bar\" = \"file://$page\"" "key Return" &&
    shows "Google Chrome" 'heading "Choose appointment"' 15 &&
    h act "Google Chrome" "type Maya" "key tab" "key space" 'click button "Book"' &&
    shows "Google Chrome" 'heading "Booked for Maya"' 10
}

# Keep the same window leases from initial typing through the later edits.
export HUSH_SESSION="desktop-$$"
for app in "$@"; do
  run "$app"
done
# Calculator is under every app started after it now; it must still
# picture as itself.
if [[ " $* " == *" calculator "* ]]; then
  h see Calculator --out "$out/calculator-under.jpg" || failed+=(under)
fi
h apps
if h apps | grep -q "front"; then
  echo "FAIL an app on Hush's display is listed as the front app"
  failed+=(front)
fi
h end-session || failed+=(end-session)
pkill -x hush || true

if ((${#failed[@]})); then
  echo "failed: ${failed[*]}"
  exit 1
fi
