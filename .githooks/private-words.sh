# Shared by the hooks. Fails closed: without the word list nothing can be committed.
root=$(git rev-parse --show-toplevel)
list="$root/.private-words"
words=$(mktemp)
trap 'rm -f "$words"' EXIT
[ -f "$list" ] && tr -d '\r' < "$list" | grep -v '^[[:space:]]*$' > "$words"
if [ ! -s "$words" ]; then
    echo "BLOCKED: .private-words is missing or empty." >&2
    exit 1
fi
has_private_word() { LC_ALL=C.UTF-8 grep -aiqF -f "$words"; }
