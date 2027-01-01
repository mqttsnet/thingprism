#!/bin/sh
# ThingPrism @VERSION@ for a Linux computer without a screen: fetch the program, check it, put it into the
# user's own folder, and connect this computer to the server of a link.
#
#   curl -fsSL https://github.com/mqttsnet/thingprism/releases/download/v@VERSION@/connect.sh | sh -s -- '<link>'
#
#   --yes      connect without a question
#   --update   only put this version in the place of the one that is there (thingprism update does this)
#
# It needs no root, and writes only to ~/.thingprism and ~/.local/bin. thingprism uninstall removes both.
#
# THINGPRISM_MIRROR: where to fetch the program from instead of GitHub, as in https://mirror.example/v@VERSION@.
# What comes from there is checked against the checksums below. They are only as good as this script: take it
# from the address above, and from nowhere else.
#
# THINGPRISM_FROM: the folder that the program was copied to by hand, for a computer that cannot open GitHub:
#   THINGPRISM_FROM=. sh connect.sh '<link>'
# It is checked in the same way.
set -eu

VERSION='@VERSION@'
SHA256_X64='@SHA256_X64@'
SHA256_ARM64='@SHA256_ARM64@'
OFFICIAL="https://github.com/mqttsnet/thingprism/releases/download/v$VERSION"

# In the language of the terminal; Chinese where it says none.
say() {
  case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in
    zh* | '' | C | C.* | POSIX) printf '%s\n' "$1" >&2 ;;
    *) printf '%s\n' "$2" >&2 ;;
  esac
}

fail() {
  say "$1" "$2"
  exit 1
}

has() { command -v "$1" > /dev/null 2>&1; }

architecture() {
  [ "$(uname -s)" = Linux ] ||
    fail '这一行命令只给 Linux 用。在 Mac 和 Windows 上请安装桌面版。' \
      'This command is for Linux. On a Mac or on Windows, install the desktop app.'
  case "$(uname -m)" in
    x86_64 | amd64) ARCH=x64 SHA256="$SHA256_X64" ;;
    aarch64 | arm64) ARCH=arm64 SHA256="$SHA256_ARM64" ;;
    *) fail "还不支持这种处理器：$(uname -m)" "This kind of processor is not supported yet: $(uname -m)" ;;
  esac
}

# The program needs glibc 2.28: Debian 10, Ubuntu 20.04, RHEL 8 and later. Alpine has another C library.
c_library() {
  found="$( (getconf GNU_LIBC_VERSION || ldd --version) 2> /dev/null | head -n 1 | sed 's/.* //')"
  major="${found%%.*}"
  minor="${found#*.}"
  minor="${minor%%.*}"
  case "$major$minor" in
    '' | *[!0-9]*)
      fail '这个系统没有 glibc（例如 Alpine），还不支持。' \
        'This system has no glibc (Alpine, for example), which is not supported yet.'
      ;;
  esac
  if [ "$major" -lt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -lt 28 ]; }; then
    fail "这个系统太旧：需要 glibc 2.28 或更新，这里是 $found。" \
      "This system is too old: glibc 2.28 or later is needed, and here it is $found."
  fi
}

fetch() {
  if has curl; then
    curl -fL --retry 3 --connect-timeout 20 --proto '=https' --progress-bar -o "$2" "$1"
  elif has wget; then
    wget -q --tries=3 --timeout=60 -O "$2" "$1"
  else
    fail '需要 curl 或 wget。' 'This needs curl or wget.'
  fi
}

sum_of() {
  if has sha256sum; then
    sha256sum "$1" | cut -d ' ' -f 1
  elif has openssl; then
    openssl dgst -sha256 "$1" | sed 's/.* //'
  else
    fail '需要 sha256sum 或 openssl，用来核对下载的文件。' \
      'This needs sha256sum or openssl, to check what it fetches.'
  fi
}

# Every removal names a folder of ours, and stops when a name is empty.
install_program() {
  apps="${HOME:?}/.thingprism/app"
  there="$apps/${VERSION:?}"
  if [ "$("$there/thingprism/thingprism" --version 2> /dev/null || true)" != "$VERSION" ]; then
    mkdir -p "$apps"
    chmod 700 "$HOME/.thingprism"
    new="$apps/.new-$$"
    # The folders go as well when nothing came into them.
    trap 'rm -rf "${apps:?}/.new-$$"; rmdir "$apps" "$HOME/.thingprism" 2> /dev/null || true' EXIT
    trap 'exit 130' INT TERM HUP
    mkdir "$new"
    file="ThingPrism_${VERSION}_linux-$ARCH.tar.gz"
    if [ -n "${THINGPRISM_FROM:-}" ]; then
      [ -f "$THINGPRISM_FROM/$file" ] ||
        fail "文件夹 $THINGPRISM_FROM 里没有 ${file}。这台电脑需要的是这一个，名字不要改。" \
          "There is no $file in the folder $THINGPRISM_FROM. This computer needs that one, under that name."
      cp "$THINGPRISM_FROM/$file" "$new/program.tar.gz" ||
        fail "读不了 ${file}。" "$file cannot be read."
    else
      say "正在下载 ThingPrism $VERSION（约 50 MB）…" "Fetching ThingPrism $VERSION (about 50 MB) …"
      fetch "${THINGPRISM_MIRROR:-$OFFICIAL}/$file" "$new/program.tar.gz" ||
        fail "下载没有成功，请看看这台电脑能不能打开 github.com。
打不开的话，页面上「GitHub 打不开？」写着怎么手动安装。
有镜像时，也可以把命令里的 sh 换成 THINGPRISM_MIRROR=<镜像地址> sh，那个地址下面要有 ${file}。
从镜像来的文件一样会核对，不对就不安装。" \
          "It could not be fetched. Check that this computer can open github.com.
If it cannot, the page says under “GitHub cannot be opened?” how to install it by hand.
If you have a mirror, you can also write THINGPRISM_MIRROR=<its address> sh in the place of sh. ${file} has to be there.
What comes from a mirror is checked as well, and not installed when it is not the same."
    fi
    [ "$(sum_of "$new/program.tar.gz")" = "$SHA256" ] ||
      fail '这个文件和发布时的不一样，没有安装。请重新下载再试一次；还是这样就不要用它。' \
        'This file is not what was published, so it was not installed. Fetch it again and try once more, and if it is so again, do not use it.'
    mkdir "$new/put"
    tar -xzf "$new/program.tar.gz" -C "$new/put"
    [ "$("$new/put/thingprism/thingprism" --version 2> /dev/null || true)" = "$VERSION" ] ||
      fail "程序在 $apps 里运行不了，那个位置可能不允许运行程序。" \
        "The program does not run in $apps. Programs may not be allowed to run there."
    rm -rf "${apps:?}/${VERSION:?}"
    mv "$new/put" "$there"
  fi
  ln -sfn "$VERSION/thingprism" "$apps/current"
  NAMED="$HOME/.local/bin/thingprism"
  mkdir -p "$HOME/.local/bin"
  # Somebody may have a thingprism of their own there, from source for example. It stays.
  if [ -e "$NAMED" ] || [ -L "$NAMED" ]; then
    case "$(readlink "$NAMED" 2> /dev/null || true)" in
      "$apps"/*) ;;
      *)
        NAMED="$apps/current/thingprism"
        say "~/.local/bin/thingprism 是别的程序，没有动它。这一个在 $NAMED。" \
          "~/.local/bin/thingprism is another program and was left alone. This one is $NAMED."
        return
        ;;
    esac
  fi
  ln -sf "$apps/current/thingprism" "$NAMED"
}

main() {
  link='' ask='' update=''
  for word in "$@"; do
    case "$word" in
      --yes) ask=--yes ;;
      --update) update=1 ;;
      -*) fail "不认识的选项：$word" "Unknown option: $word" ;;
      *) link="$word" ;;
    esac
  done
  [ -n "$link$update" ] ||
    fail '后面要跟连接电脑的链接，请在页面上整行复制。' 'The link is missing. Copy the whole line from the page.'
  [ -n "${HOME:-}" ] || fail '没有设置 HOME。' 'HOME is not set.'
  architecture
  c_library
  install_program
  program="$HOME/.thingprism/app/current/thingprism"
  if [ -n "$update" ]; then
    "$program" update --done
    return
  fi
  # This script itself comes in by the standard input, so the question is asked at the terminal.
  # Tried in a shell of its own: where there is no terminal, dash would end this one without a word.
  if [ -z "$ask" ] && (: < /dev/tty) 2> /dev/null; then
    "$program" connect "$link" < /dev/tty || exit $?
  else
    "$program" connect "$link" $ask || exit $?
  fi
  case "$NAMED:$PATH:" in
    "$apps"/* | *":$HOME/.local/bin:"*) ;;
    *)
      # shellcheck disable=SC2016 # the person's own shell fills it in
      line='export PATH="$HOME/.local/bin:$PATH"'
      # Debian, Ubuntu and RHEL put the folder there at the next sign-in, now that it exists.
      if grep -qs '\.local/bin' "$HOME/.profile" "$HOME/.bash_profile" "$HOME/.bash_login" "$HOME/.zprofile"; then
        say "重新登录以后就能直接用 thingprism 这个名字。现在就要用，先运行这一行：" \
          "The name thingprism works after you have signed in again. To use it now, run this line:"
      else
        say "要直接用 thingprism 这个名字，运行这一行；把它也加到 ~/.profile 里，以后就一直能用：" \
          "To use the name thingprism by itself, run this line, and add it to ~/.profile to keep it:"
      fi
      say "  $line" "  $line"
      ;;
  esac
}

# At the very end, so that half a script does nothing.
main "$@"
