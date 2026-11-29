-- Preserve the complete configured monitor rule when a runtime control first
-- specializes the shared catch-all. No files, GPU settings or lid hooks change.
local M = { version = 1 }
local configured = {}
local loaded = os.time()

local function copy(source)
    local result = {}
    for key, value in pairs(source or {}) do result[key] = value end
    return result
end

function M.configure(rule)
    local merged = copy(configured[rule.output])
    for key, value in pairs(rule) do merged[key] = value end
    configured[rule.output] = merged
    hl.monitor(rule)
end

function M.apply(name, patch)
    -- The caller also validates live topology and only emits this fixed API.
    assert(os.time() - loaded >= 10, "Display controls are settling. Wait ten seconds and review again.")
    local monitor
    for _, candidate in ipairs(hl.get_monitors({ all = true })) do
        if candidate.name == name then monitor = candidate end
    end
    assert(monitor, "Display disconnected. Review again.")
    local fields = { mode = "string", scale = "number", position = "string", disabled = "boolean" }
    for key, value in pairs(patch) do
        assert(fields[key] == type(value), "Unsupported display control.")
    end
    local rule = { output = name }
    if not configured[name] then
        -- hl.monitor only inherits an EXACT selector. Starting with just scale
        -- here would reset a catch-all's HDR/bit depth/ICC settings to defaults.
        rule = copy(assert(configured[""], "No managed monitor default."))
        rule.output = name
        rule.disabled = not monitor.enabled
        rule.transform = monitor.transform
        if monitor.enabled then
            rule.mode = string.format("%dx%d@%.5f", monitor.width, monitor.height, monitor.refresh_rate)
            rule.position = string.format("%dx%d", monitor.x, monitor.y)
            rule.scale = monitor.scale
        end
    end
    for key, value in pairs(patch) do rule[key] = value end
    M.configure(rule)
end

_G.atelier_display_controls = M
return M
