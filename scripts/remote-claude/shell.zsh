# Sourced last so existing "command claude -p" scripts still use the native binary.
unalias claude claude-local 2>/dev/null
# With no arguments, brings the newest conversation, files and commits to this Mac.
function claude-local {
    if [[ $# -ne 0 || ! -t 0 || ! -t 1 ]]; then
        command claude "$@"
        return
    fi
    "$HOME/Code/dotfiles/scripts/remote-claude/cloud" local
}
function claude {
    if [[ ! -t 0 || ! -t 1 || "$1" == (-p|--print|--help|-h|--version|-v|auth|update|doctor|install|mcp|plugin|remote-control) ]]; then
        claude-local "$@"
        return
    fi
    "$HOME/Code/dotfiles/scripts/remote-claude/cloud" attach "$@"
}
function claude-sync { "$HOME/Code/dotfiles/scripts/remote-claude/cloud" "$@"; }
# Continue this project's server conversation natively, with Chrome.
function claude-here { claude-sync here "$@"; }
function claude-preview { claude-sync preview "$@"; }

# Preserve local CLI subcommands, scripting and desktop integration.
function codex-local { command codex "$@"; }
function codex {
    if [[ ! -t 0 || ! -t 1 || $# -ne 0 ]]; then
        codex-local "$@"
        return
    fi
    "$HOME/Code/dotfiles/scripts/remote-claude/cloud" codex
}
function codex-phone { claude-sync phone; }
function claude-dashboard { claude-sync board; }
function sessions-cloud { /opt/homebrew/bin/python3 "$HOME/Code/dotfiles/scripts/remote-claude/companion.py" pick; }
function cloud-health { /opt/homebrew/bin/python3 "$HOME/Code/dotfiles/scripts/remote-claude/companion.py" health; }
alias c=claude cl=claude-local ch=claude-here cs=claude-sync cpv=claude-preview cdb=claude-dashboard
if [[ -o interactive && "$TERM_PROGRAM" == ghostty ]]; then
    function _cloud_picker { sessions-cloud; zle redisplay; }
    zle -N _cloud_picker
    bindkey $'\e[9973~' _cloud_picker
fi
