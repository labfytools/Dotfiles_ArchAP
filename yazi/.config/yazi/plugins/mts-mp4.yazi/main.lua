--- @since 26.9.1

-- Convertit en MP4 les vidéos MTS sélectionnées (ou celle survolée) avec
-- ~/.local/bin/mts-en-mp4. Yazi reste utilisable pendant la conversion.
local script = (os.getenv("HOME") or "") .. "/.local/bin/mts-en-mp4"

local function notify(content, level, timeout)
	ya.notify { title = "MTS vers MP4", content = content, level = level or "info", timeout = timeout or 5 }
end

local videos = ya.sync(function()
	local found = {}
	local function add(url)
		local path = tostring(url)
		local lower = path:lower()
		if path:sub(1, 1) == "/" and (lower:find("%.mts$") or lower:find("%.m2ts$")) then
			found[#found + 1] = path
		end
	end
	local any = false
	for _, file in pairs(cx.active.selected) do
		any = true
		add(file.url)
	end
	local h = cx.active.current.hovered
	if not any and h then add(h.url) end
	return found
end)

local function entry()
	local files = videos()
	if #files == 0 then
		return notify("Place-toi sur une vidéo .MTS, ou sélectionnes-en avec Espace.", "warn")
	end
	table.sort(files)
	local question = #files == 1 and "Voulez-vous convertir la vidéo en MP4 ?"
		or ("Voulez-vous convertir les " .. #files .. " vidéos en MP4 ?")
	local yes = ya.confirm {
		pos = { "center", w = 64, h = 7 },
		title = "MTS vers MP4",
		body = ui.Text {
			ui.Line(question),
			ui.Line(files[1]:match("([^/]+)$") .. (#files > 1 and " …" or "")):fg("#a6adc8"),
		},
	}
	if not yes then return end
	notify(#files == 1 and "Conversion en cours…" or ("Conversion de " .. #files .. " vidéos en cours…"))

	local output, err = Command(script):arg(files):output()
	if not output then
		return notify("Conversion impossible : " .. tostring(err), "error", 10)
	end
	local done, last = 0, nil
	for path in output.stdout:gmatch("[^\n]+") do
		done, last = done + 1, path
	end
	if done > 0 then
		notify((done == 1 and "MP4 créé : " or (done .. " MP4 créés, le dernier : ")) .. last, "info", 10)
	end
	if not output.status.success then
		notify(output.stderr:gsub("%s+$", ""):sub(-300), "error", 12)
	end
end

return { entry = entry }
