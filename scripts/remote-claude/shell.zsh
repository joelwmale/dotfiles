# Sourced last so existing "command claude -p" scripts still use the native binary.
unalias claude claude-local 2>/dev/null
function claude-local { command claude "$@"; }
function claude {
    if [[ ! -t 0 || ! -t 1 || "$1" == (-p|--print|--help|-h|--version|-v|auth|update|doctor|install|mcp|plugin|remote-control) ]]; then
        claude-local "$@"
        return
    fi
    "$HOME/Code/dotfiles/scripts/remote-claude/cloud" attach "$@"
}
function claude-sync { "$HOME/Code/dotfiles/scripts/remote-claude/cloud" "$@"; }
function claude-preview { claude-sync preview "$@"; }
