# Included by the hooks: which files must never end up on git (every .env except the example).
set -euo pipefail
ENV_FILES=(':(top,icase,glob)**/*.env' ':(top,icase,glob)**/.env*' ':(top,exclude,glob)**/.env.example')

block_if_any() {
  [ -z "$1" ] && return 0
  printf 'BLOCKED: .env files that may contain secrets:\n%s\n%s\n' "$(sort -u <<<"$1")" "$2" >&2
  exit 1
}
