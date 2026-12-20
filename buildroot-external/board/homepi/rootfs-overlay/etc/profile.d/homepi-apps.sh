# Load per-user store commands after the existing PATH entries.
# Do not add a user command directory to root's PATH on an identity mismatch.
if [ -n "${HOME:-}" ] && [ -d "$HOME" ] && [ -O "$HOME" ] && command -v listapps >/dev/null 2>&1; then
    case ":$PATH:" in
        *":$HOME/.local/share/homepi/commands:"*) ;;
        *) export PATH="$PATH:$HOME/.local/share/homepi/commands" ;;
    esac
    command listapps --sync
fi
