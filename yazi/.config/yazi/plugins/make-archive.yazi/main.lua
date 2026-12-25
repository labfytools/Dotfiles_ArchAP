--- @since 26.9.1

-- Crée une archive avec la sélection (ou l'élément survolé). Le format suit
-- l'extension saisie : zip, 7z, tar, tar.gz, tar.xz, tar.zst…
-- WHY: compress.yazi officiel exige Yazi nightly ; bsdtar vient avec pacman.
local function notify(content, level)
	ya.notify { title = "Archive", content = content, level = level or "info", timeout = 5 }
end

local state = ya.sync(function()
	local tab, items = cx.active, {}
	for _, file in pairs(tab.selected) do
		items[#items + 1] = { dir = tostring(file.url.parent), name = tostring(file.url.name) }
	end
	local h = tab.current.hovered
	if #items == 0 and h then
		items[1] = { dir = tostring(h.url.parent), name = tostring(h.url.name) }
	end
	return tostring(tab.current.cwd), items
end)

local FORMATS = { "%.zip$", "%.7z$", "%.tar$", "%.tar%.gz$", "%.tgz$", "%.tar%.xz$", "%.tar%.bz2$", "%.tar%.zst$" }

local function entry()
	local cwd, items = state()
	if #items == 0 then
		return notify("Rien à archiver.", "warn")
	end
	if cwd:sub(1, 1) ~= "/" then
		return notify("Archivage possible seulement dans un dossier local.", "warn")
	end

	local seen, args = {}, {}
	for _, item in ipairs(items) do
		if item.dir:sub(1, 1) ~= "/" then
			return notify("La sélection contient un élément non local.", "warn")
		end
		if seen[item.name] then
			return notify("Deux éléments portent le même nom : " .. item.name, "warn")
		end
		seen[item.name] = true
		-- WHY: « ./ » évite que bsdtar lise un nom commençant par - ou @ comme une option.
		args[#args + 1], args[#args + 2], args[#args + 3] = "-C", item.dir, "./" .. item.name
	end

	local name, event = ya.input {
		title = "Créer l’archive :",
		value = (#items == 1 and items[1].name or cwd:match("([^/]+)/*$") or "archive") .. ".zip",
		pos = { "top-center", y = 2, w = 60 },
	}
	if event ~= 1 or not name or name == "" then
		return
	end

	local known = false
	for _, pattern in ipairs(FORMATS) do
		known = known or name:lower():find(pattern) ~= nil
	end
	if not known or name:find("/", 1, true) then
		return notify("Nom invalide. Formats : zip, 7z, tar, tar.gz, tar.xz, tar.bz2, tar.zst.", "warn")
	end

	local target = Url(cwd):join(name)
	if fs.cha(target) then
		return notify("Ce fichier existe déjà : " .. name, "warn")
	end

	local command = Command("bsdtar"):arg { "-a", "-cf", tostring(target) }:arg(args)
	local output, err = command:output()
	if not output or not output.status.success then
		fs.remove("file", target)
		return notify("Échec : " .. (output and output.stderr or tostring(err)), "error")
	end
	notify("Archive créée : " .. name)
	ya.emit("reveal", { target })
end

return { entry = entry }
