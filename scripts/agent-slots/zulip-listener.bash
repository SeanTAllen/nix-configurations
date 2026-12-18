export PATH="$HOME/.local/share/zulip-mention-listener/current/bin:$PATH"
if [[ $- == *i* ]]; then
    codex() {
        if [[ -t 0 && -t 1 && ( $# == 0 || ( $# == 2 && $1 == resume && $2 =~ ^[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}$ ) ) ]]; then
            command zulip-codex "$@"
        else
            command codex "$@"
        fi
    }

    claude() {
        local plugin="$HOME/.local/share/zulip-mention-listener/current"
        if [[ -t 0 && -t 1 ]]; then
            case "$#:${1-}" in
                0:|1:-c|1:--continue|1:-r|1:--resume)
                    env -u CODEX_THREAD_ID claude --plugin-dir "$plugin" "$@"
                    return $? ;;
                2:-r|2:--resume)
                    if [[ $2 != -* ]]; then
                        env -u CODEX_THREAD_ID claude --plugin-dir "$plugin" "$@"
                        return $?
                    fi ;;
            esac
        fi
        command claude "$@"
    }
fi
