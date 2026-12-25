--- @since 26.8.15
--- @sync entry

local function entry(state, job)
    local ratio = rt.mgr.ratio
    state.normal_ratio = state.normal_ratio or { ratio[1], ratio[2], ratio[3] }

    local mode = state.mode or "normal"
    if job.args[1] == "expand" then
        mode = mode == "expanded" and "normal" or "expanded"
    elseif job.args[1] == "hide" then
        if mode == "hidden" then
            mode = state.visible_mode
        else
            state.visible_mode = mode
            mode = "hidden"
        end
    else
        return
    end

    local normal = state.normal_ratio
    if mode == "expanded" then
        rt.mgr.ratio = { 0, 1, 4 }
    elseif mode == "hidden" then
        rt.mgr.ratio = { normal[1], normal[2] + normal[3], 0 }
    else
        rt.mgr.ratio = { normal[1], normal[2], normal[3] }
    end

    state.mode = mode
    ya.emit("app:resize", {})
end

return { entry = entry }
