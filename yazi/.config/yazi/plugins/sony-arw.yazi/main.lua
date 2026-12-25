local M = {}

local extract_preview = [[
set -eu
temporary=$(mktemp -- "$2.XXXXXX")
trap 'rm -f -- "$temporary"' EXIT

# Extract one embedded JPEG. ExifTool can succeed with no output for an absent tag.
for tag in PreviewImage JpgFromRaw; do
    if exiftool -b "-$tag" -- "$1" > "$temporary" && [ -s "$temporary" ]; then
        orientation=$(exiftool -n -s3 -IFD0:Orientation -- "$1")
        case "$orientation" in
            2) orientation=TopRight ;;
            3) orientation=BottomRight ;;
            4) orientation=BottomLeft ;;
            5) orientation=LeftTop ;;
            6) orientation=RightTop ;;
            7) orientation=RightBottom ;;
            8) orientation=LeftBottom ;;
            *) orientation= ;;
        esac
        if [ -n "$orientation" ]; then
            magick "$temporary" -orient "$orientation" -auto-orient "jpeg:$temporary"
        fi
        mv -fT -- "$temporary" "$2"
        exit
    fi
done
exit 1
]]

function M:peek(job)
    local cache = ya.file_cache { file = job.file, skip = 0 }
    if not cache then
        return
    end

    local preview = Url(tostring(cache) .. ".arw.jpg")
    if not fs.cha(preview) then
        local status = Command("sh")
            :arg { "-c", extract_preview, "sony-arw-preview", tostring(job.file.url), tostring(preview) }
            :status()

        if not status or not status.success then
            ya.preview_widget(job, ui.Line("Aperçu JPEG indisponible pour ce RAW Sony."):area(job.area))
            return
        end
    end

    ya.image_show(preview, job.area)
end

function M:seek() end

return M
