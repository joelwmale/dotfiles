on run argv
    set deviceName to item 1 of argv
    set bindingAction to item 2 of argv
    tell application "Ghostty"
        repeat with surface in every terminal
            if tty of surface is deviceName then return perform action bindingAction on surface
        end repeat
    end tell
    return false
end run
