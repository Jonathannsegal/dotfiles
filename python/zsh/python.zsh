# Keep tools and libraries on the Python version managed by brew/Brewfile.
# Homebrew dependencies may install a newer generic python3 without those packages.
if command -v brew >/dev/null 2>&1; then
    DOTFILES_BREW_PREFIX="$(brew --prefix)"
    DOTFILES_PYTHON_PREFIX="$DOTFILES_BREW_PREFIX/opt/python@3.14"

    if [ -x "$DOTFILES_PYTHON_PREFIX/bin/python3.14" ]; then
        export PATH="$DOTFILES_PYTHON_PREFIX/libexec/bin:$PATH"
        if [ -n "${VIRTUAL_ENV:-}" ] && [ -d "$VIRTUAL_ENV/bin" ]; then
            export PATH="$VIRTUAL_ENV/bin:$PATH"
        fi
    fi

    # Homebrew installs Jupyter resources outside Python's framework prefix.
    if [ -d "$DOTFILES_BREW_PREFIX/share/jupyter" ]; then
        case ":${JUPYTER_PATH:-}:" in
            *":$DOTFILES_BREW_PREFIX/share/jupyter:"*) ;;
            *) export JUPYTER_PATH="${JUPYTER_PATH:+$JUPYTER_PATH:}$DOTFILES_BREW_PREFIX/share/jupyter" ;;
        esac
    fi
    if [ -d "$DOTFILES_BREW_PREFIX/etc/jupyter" ]; then
        case ":${JUPYTER_CONFIG_PATH:-}:" in
            *":$DOTFILES_BREW_PREFIX/etc/jupyter:"*) ;;
            *) export JUPYTER_CONFIG_PATH="${JUPYTER_CONFIG_PATH:+$JUPYTER_CONFIG_PATH:}$DOTFILES_BREW_PREFIX/etc/jupyter" ;;
        esac
    fi
fi
