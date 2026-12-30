on run args
    tell application "Ghostty"
        set cfg to new surface configuration
        set initial working directory of cfg to item 1 of args
        set initial input of cfg to (item 2 of args) & return
        new tab in front window with configuration cfg
        activate
    end tell
end run
