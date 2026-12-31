-- agentic-desktop:begin
-- The dedicated workspace preserves the console until the terminal is closed.
hl.bind("SUPER + grave", function()
    local active = hl.get_active_special_workspace()
    if active and active.name == "special:agent" then
        hl.dispatch(hl.dsp.workspace.toggle_special("agent"))
        return
    end
    hl.dispatch(hl.dsp.focus({ workspace = "special:agent" }))
    local windows = hl.get_windows() or {}
    for _, win in ipairs(windows) do
        if win.class == "agent-desktop-console" then
            return
        end
    end
    hl.dispatch(hl.dsp.exec_cmd("agent-desktop console", { workspace = "special:agent" }))
end)

hl.bind("SUPER + CTRL + A", hl.dsp.exec_cmd("agent-desktop dashboard"))
hl.bind("SUPER + CTRL + X", hl.dsp.exec_cmd("agent-desktop diagnose"))
hl.bind("SUPER + CTRL + O", hl.dsp.exec_cmd("agent-desktop orchestration"))
-- agentic-desktop:end
