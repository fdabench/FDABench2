#!/usr/bin/env bash
set -uo pipefail
SPACE="$1"; WORK="$(cd "$2" && pwd)"; shift 2
source "$(dirname "${BASH_SOURCE[0]}")/limits.sh"
DATA_ROOT="${DATA_ROOT:-/data}"; PYBIN="$(dirname "$(readlink -f "$(command -v "${PYTHON_BIN:-python3}")")")"; PYROOT="$(dirname "$PYBIN")"
HOMEBOX="$WORK/.home"; RO=(); ENVS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --ro) RO+=(--ro-bind-try "$2" "$2"); shift 2;;
    --home) HOMEBOX="$2"; shift 2;;
    --env) ENVS+=(--setenv "${2%%=*}" "${2#*=}"); shift 2;;
    --) shift; break;;
    *) echo "sandbox.sh: unknown option $1" >&2; exit 2;;
  esac
done
mkdir -p "$HOMEBOX" "$WORK/.tmp" "$WORK/.pysite"
cat > "$WORK/.pysite/sitecustomize.py" <<'PYS'
try:
    import os
    import duckdb
    _orig = duckdb.connect
    def _connect(*a, **k):
        c = _orig(*a, **k)
        try: c.execute("SET threads TO " + os.environ.get("DUCKDB_THREADS", "4"))
        except Exception: pass
        return c
    duckdb.connect = _connect
except Exception:
    pass
PYS
printf '#!/bin/sh\nexec %s/python3 "$@"\n' "$PYBIN" > "$WORK/.pywrap"; chmod +x "$WORK/.pywrap"
printf '127.0.0.1 localhost\n' > "$WORK/.hosts"; printf 'nameserver 127.0.0.1\noptions timeout:1 attempts:1\n' > "$WORK/.resolv.conf"
for h in ${ALLOWED_HOSTS:-}; do ip=$(getent ahostsv4 "$h" | awk 'NR==1{print $1}'); [ -n "$ip" ] && printf '%s %s\n' "$ip" "$h" >> "$WORK/.hosts"; done
for l in "$DATA_ROOT/$SPACE"/*; do [ -L "$l" ] && { t=$(readlink -f "$l"); RO+=(--ro-bind "$t" "$t"); }; done
exec bwrap \
  --ro-bind /usr /usr --ro-bind /bin /bin --ro-bind /sbin /sbin --ro-bind /lib /lib --ro-bind-try /lib64 /lib64 \
  --ro-bind /etc /etc --ro-bind "$WORK/.hosts" /etc/hosts \
  --proc /proc --dev /dev --tmpfs /tmp --tmpfs "$HOME" --tmpfs /run --ro-bind-try "$WORK/.resolv.conf" /run/systemd/resolve/stub-resolv.conf \
  --bind "$HOMEBOX" "$HOME" --bind "$WORK" "$WORK" \
  --ro-bind "$PYROOT" "$PYROOT" "${RO[@]}" \
  --ro-bind "$DATA_ROOT/$SPACE" "/data/$SPACE" \
  --ro-bind "$WORK/.pywrap" /usr/bin/python3 --ro-bind-try "$WORK/.pywrap" /usr/bin/python \
  --setenv HOME "$HOME" --setenv TMPDIR /tmp --setenv DUCKDB_THREADS "$DUCKDB_THREADS" --setenv PYTHONPATH "$WORK/.pysite" --setenv PATH "$PYBIN:/usr/local/bin:/usr/bin:/bin" \
  --unsetenv http_proxy --unsetenv https_proxy --unsetenv HTTP_PROXY --unsetenv HTTPS_PROXY --unsetenv ALL_PROXY "${ENVS[@]}" \
  --chdir "$WORK" --die-with-parent "$@"
